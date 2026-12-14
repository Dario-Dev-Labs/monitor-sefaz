"""Painel flutuante do Monitor SEFAZ.

Abre ao clicar no ícone da bandeja e segue o tema e a cor de destaque do
Windows. Não faz consultas à SEFAZ: só mostra os dados que recebe e grava
as alterações feitas pelo usuário. A única consulta de rede feita aqui é a
verificação de versão no GitHub, em thread separada.
"""
import ctypes
import json
import os
import subprocess
import threading
import time
import tkinter as tk
import urllib.request
import winreg
from tkinter import messagebox

import inicializacao
import sefaz

LARGURA = 372
COLUNAS = 7
INTERVALOS = [1, 2, 5, 10, 15, 30]
FONTE = "Segoe UI"
FONTE_SIMBOLO = "Segoe UI Symbol"
ATRASO_FOCO_MS = 150
PAUSA_REABRIR_S = 0.5    # evita reabrir o painel no mesmo clique que o fechou
ATRASO_DICA_MS = 350     # tempo com o mouse parado até o balão aparecer
ATRASO_SAIDA_DICA_MS = 150

REPO_RAW = "https://raw.githubusercontent.com/Dario-Dev-Labs/monitor-sefaz/main"
URL_VERSAO = f"{REPO_RAW}/versao.json"
URL_INSTALADOR = f"{REPO_RAW}/install.ps1"
URL_DESINSTALAR = f"{REPO_RAW}/desinstalar.ps1"
ARQUIVO_VERSAO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "versao.json")

REGIOES = [
    ("Norte", ["AC", "AM", "AP", "PA", "RO", "RR", "TO"]),
    ("Nordeste", ["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"]),
    ("Centro-Oeste", ["DF", "GO", "MS", "MT"]),
    ("Sudeste", ["ES", "MG", "RJ", "SP"]),
    ("Sul", ["PR", "RS", "SC"]),
]

CORES_STATUS = {
    "verde": "#3FA34D",
    "amarelo": "#F2B01E",
    "vermelho": "#E0463C",
    "cinza": "#8A8A8A",
}

# Cor e texto de cada estado de um serviço individual.
ESTADO_SERVICO = {
    "ok": ("verde", "normal"),
    "instavel": ("amarelo", "instável"),
    "fora": ("vermelho", "fora"),
}

# Para ajustar o visual, altere só as paletas abaixo.
PALETA_CLARO = {
    "fundo": "#F3F3F3", "cartao": "#FFFFFF", "chip": "#EBEBEB",
    "texto": "#1A1A1A", "secundario": "#666666", "borda": "#DADADA",
}
PALETA_ESCURO = {
    "fundo": "#202020", "cartao": "#2B2B2B", "chip": "#3A3A3A",
    "texto": "#FFFFFF", "secundario": "#A0A0A0", "borda": "#3C3C3C",
}

CAMINHO_TEMA = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
CAMINHO_DWM = r"Software\Microsoft\Windows\DWM"


# ---------- tema do Windows ----------

def _ler_registro(caminho, nome, padrao=None):
    try:
        chave = winreg.OpenKey(winreg.HKEY_CURRENT_USER, caminho)
        try:
            valor, _ = winreg.QueryValueEx(chave, nome)
            return valor
        finally:
            winreg.CloseKey(chave)
    except OSError:
        return padrao


def tema_escuro():
    # AppsUseLightTheme = 0 significa modo escuro de aplicativos.
    return _ler_registro(CAMINHO_TEMA, "AppsUseLightTheme", 1) == 0


def cor_destaque():
    # O Windows guarda a cor como DWORD no formato ABGR.
    valor = _ler_registro(CAMINHO_DWM, "AccentColor")
    if valor is None:
        return "#0067C0"
    return f"#{valor & 0xFF:02X}{(valor >> 8) & 0xFF:02X}{(valor >> 16) & 0xFF:02X}"


def _texto_sobre(cor_hex):
    r, g, b = (int(cor_hex[i:i + 2], 16) for i in (1, 3, 5))
    luminancia = (r * 299 + g * 587 + b * 114) / 1000
    return "#1A1A1A" if luminancia > 160 else "#FFFFFF"


def paleta():
    base = dict(PALETA_ESCURO if tema_escuro() else PALETA_CLARO)
    base["destaque"] = cor_destaque()
    base["texto_destaque"] = _texto_sobre(base["destaque"])
    return base


# ---------- versão ----------

def versao_local():
    # utf-8-sig aceita arquivos com ou sem BOM (o PowerShell 5.1 grava com BOM).
    try:
        with open(ARQUIVO_VERSAO, encoding="utf-8-sig") as f:
            return json.load(f)["versao"]
    except (OSError, ValueError, KeyError):
        return "0.0.0"


def _tupla_versao(texto):
    return tuple(int(parte) for parte in texto.split("."))


def tem_versao_nova(remota, local):
    try:
        return _tupla_versao(remota) > _tupla_versao(local)
    except ValueError:
        return False


# ---------- posicionamento ----------

class _Rect(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def area_de_trabalho():
    """Área útil da tela, sem a barra de tarefas. None se não conseguir."""
    try:
        rect = _Rect()
        ok = ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
        return (rect.left, rect.top, rect.right, rect.bottom) if ok else None
    except Exception:
        return None


def _com_filhos(widget):
    """O widget e todos os widgets dentro dele."""
    lista = [widget]
    for filho in widget.winfo_children():
        lista.extend(_com_filhos(filho))
    return lista


# ---------- painel ----------

class Painel:
    def __init__(self, root, acoes):
        """acoes = {'atualizar', 'salvar', 'sair'}"""
        self.acoes = acoes
        self.cfg = None
        self.resultado = None
        self.tela = "principal"
        self.visivel = False
        self.renderizando = False
        self.em_dialogo = False       # True enquanto uma caixa de mensagem está aberta
        self.ocultado_em = 0.0
        self.p = paleta()

        self._dica = None
        self._uf_dica = None
        self._job_mostrar = None
        self._job_esconder = None

        self._busca = None            # None | "buscando" | dict com o resultado
        self._resultado_busca = None  # preenchido pela thread de consulta

        self.janela = tk.Toplevel(root)
        self.janela.withdraw()
        self.janela.overrideredirect(True)
        self.janela.attributes("-topmost", True)
        self.janela.bind("<Escape>", lambda e: self.ocultar())
        self.janela.bind("<FocusOut>", self._ao_perder_foco)

        self.quadro = tk.Frame(self.janela, highlightthickness=1)
        self.quadro.pack(fill="both", expand=True)

    # ----- controle da janela -----

    def alternar(self, cfg, resultado):
        if self.visivel:
            self.ocultar()
        elif time.monotonic() - self.ocultado_em > PAUSA_REABRIR_S:
            self.mostrar(cfg, resultado)

    def mostrar(self, cfg, resultado):
        self.cfg = cfg
        self.resultado = resultado
        self.tela = "principal"
        self.visivel = True
        self._renderizar()
        self.janela.deiconify()
        self.janela.lift()
        self._cantos_arredondados()
        self.janela.focus_force()

    def ocultar(self):
        if not self.visivel:
            return
        self._cancelar_dica()
        self.visivel = False
        self.ocultado_em = time.monotonic()
        self.janela.withdraw()

    def atualizar(self, cfg, resultado):
        self.cfg = cfg
        self.resultado = resultado
        if self.visivel and self.tela == "principal":
            self._renderizar()

    def _cantos_arredondados(self):
        """Cantos arredondados no Windows 11. No Windows 10 é ignorado."""
        try:
            self.janela.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.janela.winfo_id())
            preferencia = ctypes.c_int(2)  # DWMWCP_ROUND
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 33, ctypes.byref(preferencia), ctypes.sizeof(preferencia))
        except Exception:
            pass

    def _posicionar(self):
        self.janela.update_idletasks()
        altura = self.janela.winfo_reqheight()
        area = area_de_trabalho()
        if area:
            _, _, direita, base = area
        else:
            direita = self.janela.winfo_screenwidth()
            base = self.janela.winfo_screenheight() - 48
        x = direita - LARGURA - 12
        y = base - altura - 12
        self.janela.geometry(f"{LARGURA}x{altura}+{x}+{y}")

    def _ao_perder_foco(self, evento=None):
        if self.visivel and not self.renderizando and not self.em_dialogo:
            self.janela.after(ATRASO_FOCO_MS, self._fechar_se_sem_foco)

    def _fechar_se_sem_foco(self):
        if not self.visivel or self.renderizando or self.em_dialogo:
            return
        try:
            com_foco = self.janela.focus_get()
        except Exception:
            com_foco = None
        if com_foco is None:
            self.ocultar()

    def _renderizar(self):
        self._cancelar_dica()
        self.renderizando = True
        try:
            self.p = paleta()
            self.janela.configure(bg=self.p["fundo"])
            self.quadro.configure(bg=self.p["fundo"],
                                  highlightbackground=self.p["borda"],
                                  highlightcolor=self.p["borda"])
            for widget in self.quadro.winfo_children():
                widget.destroy()
            if self.tela == "config":
                self._montar_config()
            else:
                self._montar_principal()
        finally:
            self.renderizando = False
        self._posicionar()
        if self.visivel:
            self.janela.focus_force()

    # ----- balão de detalhes ao passar o mouse -----

    def _vincular_dica(self, widget, uf):
        """Liga o balão de detalhes ao widget e a todos os filhos dele."""
        for w in _com_filhos(widget):
            w.bind("<Enter>", lambda e, ref=widget, u=uf: self._entrar_dica(ref, u), add="+")
            w.bind("<Leave>", lambda e: self._sair_dica(), add="+")

    def _cancelar_job(self, nome):
        atributo = f"_job_{nome}"
        job = getattr(self, atributo)
        if job is not None:
            try:
                self.janela.after_cancel(job)
            except tk.TclError:
                pass
            setattr(self, atributo, None)

    def _entrar_dica(self, ref, uf):
        self._cancelar_job("esconder")
        if self._dica is not None and self._uf_dica == uf:
            return
        self._cancelar_job("mostrar")
        self._job_mostrar = self.janela.after(
            ATRASO_DICA_MS, lambda: self._mostrar_dica(ref, uf))

    def _sair_dica(self):
        self._cancelar_job("mostrar")
        self._cancelar_job("esconder")
        self._job_esconder = self.janela.after(ATRASO_SAIDA_DICA_MS, self._esconder_dica)

    def _esconder_dica(self):
        self._job_esconder = None
        if self._dica is not None:
            try:
                self._dica.destroy()
            except tk.TclError:
                pass
            self._dica = None
            self._uf_dica = None

    def _cancelar_dica(self):
        self._cancelar_job("mostrar")
        self._cancelar_job("esconder")
        self._esconder_dica()

    def _mostrar_dica(self, ref, uf):
        self._job_mostrar = None
        if not self.visivel:
            return
        self._esconder_dica()
        try:
            x0, y0 = ref.winfo_rootx(), ref.winfo_rooty()
            altura_ref = ref.winfo_height()
        except tk.TclError:
            return

        info = self._info(uf)
        dica = tk.Toplevel(self.janela)
        dica.withdraw()
        dica.overrideredirect(True)
        dica.attributes("-topmost", True)

        quadro = tk.Frame(dica, bg=self.p["cartao"], highlightthickness=1,
                          highlightbackground=self.p["borda"])
        quadro.pack()

        self._texto(quadro, f"{uf}  ·  {sefaz.ESTADOS[uf]}", (FONTE, 9, "bold")).pack(
            anchor="w", padx=12, pady=(8, 4))

        detalhe = info.get("detalhe", [])
        if detalhe:
            for nome, estado in detalhe:
                cor_chave, texto_estado = ESTADO_SERVICO[estado]
                linha = tk.Frame(quadro, bg=self.p["cartao"])
                linha.pack(fill="x", padx=12, pady=1)
                tk.Label(linha, text="●", font=(FONTE_SIMBOLO, 9), bg=self.p["cartao"],
                         fg=CORES_STATUS[cor_chave]).pack(side="left")
                self._texto(linha, nome, (FONTE, 9)).pack(side="left", padx=(6, 0))
                self._texto(linha, texto_estado, (FONTE, 8), self.p["secundario"]).pack(
                    side="right")
        else:
            self._texto(quadro, "Sem detalhes disponíveis", (FONTE, 9),
                        self.p["secundario"]).pack(anchor="w", padx=12, pady=2)

        self._texto(quadro, f"{info.get('ok_count', 0)} de {info.get('total', 0)} serviços normais",
                    (FONTE, 9, "bold")).pack(anchor="w", padx=12, pady=(6, 0))

        if self.resultado is not None:
            checado = self.resultado["consultado_em"].strftime("%H:%M")
            sefaz_hora = self.resultado["hora_sefaz"]
        else:
            checado, sefaz_hora = "--:--", "--:--"
        self._texto(quadro, f"Checado às {checado}  ·  SEFAZ {sefaz_hora}",
                    (FONTE, 8), self.p["secundario"]).pack(anchor="w", padx=12, pady=(2, 8))

        dica.update_idletasks()
        largura = dica.winfo_reqwidth()
        altura = dica.winfo_reqheight()
        x = min(x0, self.janela.winfo_screenwidth() - largura - 8)
        y = y0 - altura - 6
        if y < 0:
            y = y0 + altura_ref + 6
        dica.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        dica.deiconify()

        self._dica = dica
        self._uf_dica = uf

    # ----- helpers de widget -----

    def _info(self, uf):
        if self.resultado is None:
            return {"status": "cinza", "rotulo": "Consultando…", "resumo": "",
                    "hora": "--:--", "detalhe": [], "ok_count": 0, "total": 0}
        return self.resultado["ufs"][uf]

    def _caixa(self):
        frame = tk.Frame(self.quadro, bg=self.p["cartao"])
        frame.pack(fill="x", padx=14, pady=(8, 0))
        return frame

    def _texto(self, pai, texto, fonte, cor=None, **kw):
        return tk.Label(pai, text=texto, font=fonte, bg=pai["bg"],
                        fg=cor or self.p["texto"], **kw)

    def _botao_icone(self, pai, simbolo, comando, cor=None, tamanho=12):
        return tk.Button(
            pai, text=simbolo, command=comando,
            font=(FONTE_SIMBOLO, tamanho), bg=pai["bg"],
            fg=cor or self.p["secundario"],
            activebackground=self.p["chip"], activeforeground=self.p["texto"],
            relief="flat", bd=0, highlightthickness=0, padx=6, pady=0,
            cursor="hand2",
        )

    def _cabecalho(self, titulo, esquerda=(), direita=()):
        cab = tk.Frame(self.quadro, bg=self.p["fundo"])
        cab.pack(fill="x", padx=14, pady=(10, 4))
        for simbolo, comando in esquerda:
            self._botao_icone(cab, simbolo, comando).pack(side="left", padx=(0, 2))
        self._texto(cab, titulo, (FONTE, 11, "bold")).pack(
            side="left", padx=(4 if esquerda else 0, 0))
        for simbolo, comando in reversed(direita):
            self._botao_icone(cab, simbolo, comando).pack(side="right")

    def _secao(self, titulo, dica=None):
        linha = tk.Frame(self.quadro, bg=self.p["fundo"])
        linha.pack(fill="x", padx=16, pady=(12, 4))
        self._texto(linha, titulo, (FONTE, 8, "bold"), self.p["secundario"]).pack(side="left")
        if dica:
            self._texto(linha, dica, (FONTE, 8), self.p["secundario"]).pack(side="right")

    # ----- tela principal -----

    def _montar_principal(self):
        self._cabecalho(
            "Monitor SEFAZ",
            direita=[("↻", self.acoes["atualizar"]), ("⚙", self._ir_config), ("✕", self.ocultar)],
        )
        self._cartao_principal()
        self._secao("ESTADOS", "toque para monitorar")
        self._grade_regioes()
        self._secao("MONITORADOS", "★ = principal")
        self._lista_monitorados()
        self._rodape()

    def _cartao_principal(self):
        p = self.p
        uf = self.cfg["estado_principal"]
        info = self._info(uf)
        cartao = self._caixa()

        self._texto(cartao, "PRINCIPAL", (FONTE, 8, "bold"), p["secundario"]).pack(
            anchor="w", padx=16, pady=(14, 0))
        self._texto(cartao, f"{uf}  ·  {sefaz.ESTADOS[uf]}", (FONTE, 15, "bold")).pack(
            anchor="w", padx=16, pady=(2, 0))

        linha = tk.Frame(cartao, bg=p["cartao"])
        linha.pack(anchor="w", padx=16, pady=(8, 0))
        tk.Label(linha, text="●", font=(FONTE_SIMBOLO, 10), bg=p["cartao"],
                 fg=CORES_STATUS[info["status"]]).pack(side="left")
        self._texto(linha, info["rotulo"], (FONTE, 10, "bold")).pack(side="left", padx=(6, 0))

        self._texto(cartao, info["resumo"], (FONTE, 9), p["secundario"],
                    wraplength=LARGURA - 60, justify="left").pack(
            anchor="w", padx=16, pady=(4, 14))

        self._vincular_dica(cartao, uf)

    def _grade_regioes(self):
        p = self.p
        corpo = self._caixa()
        for nome, ufs in REGIOES:
            self._texto(corpo, nome.upper(), (FONTE, 7, "bold"), p["secundario"]).pack(
                anchor="w", padx=12, pady=(8, 2))
            grade = tk.Frame(corpo, bg=p["cartao"])
            grade.pack(fill="x", padx=8)
            for coluna in range(COLUNAS):
                grade.grid_columnconfigure(coluna, weight=1, uniform="chips")
            for indice, uf in enumerate(ufs):
                self._chip(grade, uf).grid(
                    row=indice // COLUNAS, column=indice % COLUNAS,
                    sticky="ew", padx=3, pady=3)
        tk.Frame(corpo, bg=p["cartao"], height=6).pack()

    def _chip(self, pai, uf):
        p = self.p
        if uf in self.cfg["acompanhados"]:
            bg, fg, texto = p["destaque"], p["texto_destaque"], f"✓ {uf}"
        else:
            bg, fg, texto = p["chip"], p["secundario"], uf
        return tk.Button(
            pai, text=texto, command=lambda u=uf: self._alternar_monitoramento(u),
            font=(FONTE, 9, "bold"), bg=bg, fg=fg,
            activebackground=bg, activeforeground=fg,
            relief="flat", bd=0, highlightthickness=0, pady=4, cursor="hand2",
        )

    def _lista_monitorados(self):
        p = self.p
        caixa = self._caixa()
        principal = self.cfg["estado_principal"]
        ordem = [principal] + [u for u in self.cfg["acompanhados"] if u != principal]

        for uf in ordem:
            info = self._info(uf)
            eh_principal = uf == principal
            linha = tk.Frame(caixa, bg=p["cartao"])
            linha.pack(fill="x", padx=8, pady=2)

            self._botao_icone(
                linha, "★" if eh_principal else "☆",
                lambda u=uf: self._definir_principal(u),
                cor=p["destaque"] if eh_principal else None,
            ).pack(side="left")
            self._texto(linha, uf, (FONTE, 10, "bold")).pack(side="left", padx=(4, 0))
            self._texto(linha, info["rotulo"], (FONTE, 9), p["secundario"]).pack(
                side="left", padx=8)

            tk.Label(linha, text="●", font=(FONTE_SIMBOLO, 10), bg=p["cartao"],
                     fg=CORES_STATUS[info["status"]]).pack(side="right")
            self._texto(linha, info["hora"], (FONTE, 9), p["secundario"]).pack(
                side="right", padx=(0, 6))
            if info.get("total"):
                self._texto(linha, f"{info['ok_count']}/{info['total']}",
                            (FONTE, 9, "bold")).pack(side="right", padx=(0, 6))

            self._vincular_dica(linha, uf)

        tk.Frame(caixa, bg=p["cartao"], height=4).pack()

    def _rodape(self):
        if self.resultado is None:
            texto = "Consultando o portal…"
        else:
            hora = self.resultado["consultado_em"].strftime("%H:%M")
            if self.resultado["ok"]:
                texto = f"Atualizado às {hora}  ·  SEFAZ {self.resultado['hora_sefaz']}"
            else:
                texto = f"Falha na consulta às {hora}"
        self._texto(self.quadro, texto, (FONTE, 8), self.p["secundario"]).pack(
            anchor="w", padx=16, pady=(10, 12))

    # ----- ações do usuário -----

    def _alternar_monitoramento(self, uf):
        acompanhados = list(self.cfg["acompanhados"])
        principal = self.cfg["estado_principal"]
        if uf in acompanhados:
            if len(acompanhados) == 1:
                return  # sempre precisa haver ao menos um estado
            acompanhados.remove(uf)
            if uf == principal:
                principal = acompanhados[0]
        else:
            acompanhados.append(uf)
        self._salvar_alteracoes({"acompanhados": acompanhados, "estado_principal": principal})

    def _definir_principal(self, uf):
        self._salvar_alteracoes({"estado_principal": uf})

    def _salvar_alteracoes(self, alteracoes):
        self.cfg = self.acoes["salvar"]({**self.cfg, **alteracoes})
        self._renderizar()

    def _ir_config(self):
        self.tela = "config"
        self._renderizar()

    def _voltar(self):
        self.tela = "principal"
        self._renderizar()

    # ----- instalação, atualização e desinstalação -----

    def _abrir_powershell(self, url):
        comando = (f"[Net.ServicePointManager]::SecurityProtocol = "
                   f"[Net.SecurityProtocolType]::Tls12; irm {url} | iex")
        subprocess.Popen(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", comando],
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )

    def _desinstalar(self):
        # Marca o diálogo como aberto: sem isso, o painel fecha ao perder o foco
        # para a caixa de confirmação.
        self.em_dialogo = True
        try:
            confirmou = messagebox.askyesno(
                "Desinstalar Monitor SEFAZ",
                "Isso remove o monitor, a abertura com o Windows e a pasta do programa.\n\nContinuar?",
                parent=self.janela,
            )
        finally:
            self.em_dialogo = False
        if not confirmou:
            return
        self._abrir_powershell(URL_DESINSTALAR)
        self.acoes["sair"]()

    def _atualizar_agora(self):
        self._abrir_powershell(URL_INSTALADOR)
        self.acoes["sair"]()

    def _buscar_atualizacoes(self):
        if self._busca == "buscando":
            return
        self._busca = "buscando"
        self._renderizar()
        threading.Thread(target=self._consultar_github, daemon=True).start()
        self.janela.after(200, self._verificar_busca)

    def _consultar_github(self):
        # Roda em thread separada: não mexe em widgets, só guarda o resultado.
        try:
            with urllib.request.urlopen(f"{URL_VERSAO}?t={int(time.time())}", timeout=10) as r:
                remota = json.loads(r.read().decode("utf-8"))["versao"]
            self._resultado_busca = ("ok", remota)
        except Exception:
            self._resultado_busca = ("erro", None)

    def _verificar_busca(self):
        # Roda na thread principal, verificando o resultado a cada 200 ms.
        if self._resultado_busca is None:
            self.janela.after(200, self._verificar_busca)
            return
        status, remota = self._resultado_busca
        self._resultado_busca = None
        self._busca = {"status": status, "remota": remota, "local": versao_local()}
        if self.visivel and self.tela == "config":
            self._renderizar()

    # ----- tela de configurações -----

    def _definir_inicializacao(self, ativar):
        if ativar:
            inicializacao.ativar()
        else:
            inicializacao.desativar()
        self._renderizar()

    def _montar_config(self):
        p = self.p
        self._cabecalho(
            "Configurações",
            esquerda=[("←", self._voltar)],
            direita=[("✕", self.ocultar)],
        )
        self._secao("ATUALIZAR A CADA (MINUTOS)")

        caixa = self._caixa()
        linha = tk.Frame(caixa, bg=p["cartao"])
        linha.pack(fill="x", padx=12, pady=12)
        for minutos in INTERVALOS:
            ativo = minutos == self.cfg["intervalo_minutos"]
            bg = p["destaque"] if ativo else p["chip"]
            fg = p["texto_destaque"] if ativo else p["texto"]
            tk.Button(
                linha, text=str(minutos),
                command=lambda m=minutos: self._salvar_alteracoes({"intervalo_minutos": m}),
                font=(FONTE, 9, "bold"), bg=bg, fg=fg,
                activebackground=bg, activeforeground=fg,
                relief="flat", bd=0, highlightthickness=0, pady=6, cursor="hand2",
            ).pack(side="left", expand=True, fill="x", padx=2)

        self._secao("INICIAR COM O WINDOWS")
        caixa2 = self._caixa()
        linha2 = tk.Frame(caixa2, bg=p["cartao"])
        linha2.pack(fill="x", padx=12, pady=12)
        ligado = inicializacao.esta_ativada()
        for texto, valor in (("Ligado", True), ("Desligado", False)):
            ativo = valor == ligado
            bg = p["destaque"] if ativo else p["chip"]
            fg = p["texto_destaque"] if ativo else p["texto"]
            tk.Button(
                linha2, text=texto,
                command=lambda v=valor: self._definir_inicializacao(v),
                font=(FONTE, 9, "bold"), bg=bg, fg=fg,
                activebackground=bg, activeforeground=fg,
                relief="flat", bd=0, highlightthickness=0, pady=6, cursor="hand2",
            ).pack(side="left", expand=True, fill="x", padx=2)

        self._secao("ATUALIZAÇÕES")
        caixa_upd = self._caixa()
        bloco = tk.Frame(caixa_upd, bg=p["cartao"])
        bloco.pack(fill="x", padx=12, pady=12)

        busca = self._busca
        if busca == "buscando":
            texto = "Verificando no GitHub…"
            botao_texto, botao_cmd, botao_ativo = "Buscar atualizações", None, False
        elif isinstance(busca, dict) and busca["status"] == "erro":
            texto = "Não foi possível verificar. Confira a conexão."
            botao_texto, botao_cmd, botao_ativo = "Buscar atualizações", self._buscar_atualizacoes, True
        elif isinstance(busca, dict) and tem_versao_nova(busca["remota"], busca["local"]):
            texto = f"Nova versão disponível: {busca['remota']} (você tem {busca['local']})."
            botao_texto, botao_cmd, botao_ativo = "Atualizar agora", self._atualizar_agora, True
        elif isinstance(busca, dict):
            texto = f"Você está na versão mais recente ({busca['local']})."
            botao_texto, botao_cmd, botao_ativo = "Buscar atualizações", self._buscar_atualizacoes, True
        else:
            texto = f"Versão instalada: {versao_local()}"
            botao_texto, botao_cmd, botao_ativo = "Buscar atualizações", self._buscar_atualizacoes, True

        self._texto(bloco, texto, (FONTE, 9), p["texto"], wraplength=LARGURA - 60,
                    justify="left").pack(anchor="w")
        tk.Button(
            bloco, text=botao_texto, command=botao_cmd or (lambda: None),
            font=(FONTE, 9, "bold"),
            bg=p["destaque"] if botao_ativo else p["chip"],
            fg=p["texto_destaque"] if botao_ativo else p["secundario"],
            activebackground=p["destaque"], activeforeground=p["texto_destaque"],
            relief="flat", bd=0, highlightthickness=0, pady=6, cursor="hand2",
            state="normal" if botao_cmd else "disabled",
        ).pack(fill="x", pady=(8, 0))

        self._secao("DESINSTALAR")
        caixa3 = self._caixa()
        tk.Button(
            caixa3, text="Desinstalar o monitor",
            command=self._desinstalar,
            font=(FONTE, 9, "bold"), bg="#C42B1C", fg="#FFFFFF",
            activebackground="#A52314", activeforeground="#FFFFFF",
            relief="flat", bd=0, highlightthickness=0, pady=8, cursor="hand2",
        ).pack(fill="x", padx=12, pady=12)

        self._texto(self.quadro,
                    "As alterações são salvas na hora.",
                    (FONTE, 8), p["secundario"]).pack(anchor="w", padx=16, pady=(10, 12))