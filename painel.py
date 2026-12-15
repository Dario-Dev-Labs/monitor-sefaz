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
LIMITE_VISIVEL_MONITORADOS = 4
ALTURA_LINHA_MONITORADO_PADRAO = 30
LARGURA_SCROLL = 10
ALTURA_MINIMA_SCROLL = 20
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
UFS_POR_REGIAO = dict(REGIOES)
TODAS_UFS = [uf for _, ufs in REGIOES for uf in ufs]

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
    "scroll_trilha": "#F0F0F0", "scroll_barra": "#B8B8B8", "scroll_barra_hover": "#8E8E8E",
}
PALETA_ESCURO = {
    "fundo": "#202020", "cartao": "#2B2B2B", "chip": "#3A3A3A",
    "texto": "#FFFFFF", "secundario": "#A0A0A0", "borda": "#3C3C3C",
    "scroll_trilha": "#232323", "scroll_barra": "#585858", "scroll_barra_hover": "#757575",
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
    try:
        with open(ARQUIVO_VERSAO, encoding="utf-8") as f:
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
        self.ocultado_em = 0.0
        self.p = paleta()
        self._tela_montada = None
        self._paleta_montada = None
        self._widgets_principal = {}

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
        self._posicionar()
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
            _, topo, direita, base = area
        else:
            topo = 0
            direita = self.janela.winfo_screenwidth()
            base = self.janela.winfo_screenheight() - 48
        x = direita - LARGURA - 12
        y = max(topo + 8, base - altura - 12)
        self.janela.geometry(f"{LARGURA}x{altura}+{x}+{y}")

    def _ao_perder_foco(self, evento=None):
        if self.visivel and not self.renderizando:
            self.janela.after(ATRASO_FOCO_MS, self._fechar_se_sem_foco)

    def _fechar_se_sem_foco(self):
        if not self.visivel or self.renderizando:
            return
        try:
            com_foco = self.janela.focus_get()
        except Exception:
            com_foco = None
        if com_foco is None:
            self.ocultar()

    def _renderizar(self):
        self._cancelar_dica()
        nova_paleta = paleta()
        if (
            self._tela_montada == self.tela
            and self.tela == "principal"
            and self._paleta_montada == nova_paleta
        ):
            self.p = nova_paleta
            self._atualizar_tela_principal()
            return

        self.renderizando = True
        try:
            self.p = nova_paleta
            self.janela.configure(bg=self.p["fundo"])
            self.quadro.configure(bg=self.p["fundo"],
                                  highlightbackground=self.p["borda"],
                                  highlightcolor=self.p["borda"])
            for widget in self.quadro.winfo_children():
                widget.destroy()
            self._widgets_principal = {}
            if self.tela == "config":
                self._montar_config()
            else:
                self._montar_principal()
            self._tela_montada = self.tela
            self._paleta_montada = dict(self.p)
        finally:
            self.renderizando = False
        self._posicionar()
        if self.visivel:
            self.janela.focus_force()

    # ----- balão de detalhes ao passar o mouse -----

    def _vincular_dica(self, widget, uf=None):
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
        uf_resolvido = uf if uf is not None else self.cfg["estado_principal"]
        chave_dica = ("uf", uf_resolvido)
        self._cancelar_job("esconder")
        if self._dica is not None and self._uf_dica == chave_dica:
            return
        self._cancelar_job("mostrar")
        self._job_mostrar = self.janela.after(
            ATRASO_DICA_MS, lambda: self._mostrar_dica(ref, uf_resolvido))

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

        dica = tk.Toplevel(self.janela)
        dica.withdraw()
        dica.overrideredirect(True)
        dica.attributes("-topmost", True)

        quadro = tk.Frame(dica, bg=self.p["cartao"], highlightthickness=1,
                          highlightbackground=self.p["borda"])
        quadro.pack()

        self._texto(quadro, f"{uf}  ·  {sefaz.ESTADOS[uf]}", (FONTE, 9, "bold")).pack(
            anchor="w", padx=12, pady=(8, 2))

        for documento in sefaz.DOCUMENTOS:
            info = self._info(uf, documento)
            nome = sefaz.DOCUMENTOS[documento]["nome"]
            autorizador = info.get("autorizador") or sefaz.DOCUMENTOS[documento]["autorizador"](uf)
            self._texto(quadro, f"{nome}  ·  {info['rotulo']}  ·  via {autorizador}",
                        (FONTE, 9, "bold")).pack(anchor="w", padx=12, pady=(8, 0))

            detalhe = info.get("detalhe", [])
            if detalhe:
                for nome_servico, estado in detalhe:
                    cor_chave, texto_estado = ESTADO_SERVICO[estado]
                    linha = tk.Frame(quadro, bg=self.p["cartao"])
                    linha.pack(fill="x", padx=12, pady=1)
                    tk.Label(linha, text="●", font=(FONTE_SIMBOLO, 9), bg=self.p["cartao"],
                             fg=CORES_STATUS[cor_chave]).pack(side="left")
                    self._texto(linha, nome_servico, (FONTE, 9)).pack(side="left", padx=(6, 0))
                    self._texto(linha, texto_estado, (FONTE, 8), self.p["secundario"]).pack(
                        side="right")
            else:
                self._texto(quadro, "Sem detalhes disponíveis", (FONTE, 9),
                            self.p["secundario"]).pack(anchor="w", padx=12, pady=2)

            self._texto(quadro, f"{info.get('ok_count', 0)} de {info.get('total', 0)} serviços normais",
                        (FONTE, 9)).pack(anchor="w", padx=12, pady=(2, 0))

        if self.resultado is not None:
            checado = self.resultado["nfe"]["consultado_em"].strftime("%H:%M")
            hora_nfe = self.resultado["nfe"]["hora_sefaz"]
            hora_cte = self.resultado["cte"]["hora_sefaz"]
        else:
            checado, hora_nfe, hora_cte = "--:--", "--:--", "--:--"
        self._texto(quadro, f"Checado às {checado}  ·  SEFAZ NF-e {hora_nfe}  ·  CT-e {hora_cte}",
                    (FONTE, 8), self.p["secundario"]).pack(anchor="w", padx=12, pady=(8, 8))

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
        self._uf_dica = ("uf", uf)

    def _vincular_dica_geral(self, widget, chave):
        """Liga o balão de detalhes de um serviço geral ao widget e aos filhos dele."""
        for w in _com_filhos(widget):
            w.bind("<Enter>", lambda e, ref=widget, c=chave: self._entrar_dica_geral(ref, c), add="+")
            w.bind("<Leave>", lambda e: self._sair_dica(), add="+")

    def _entrar_dica_geral(self, ref, chave):
        chave_dica = ("geral", chave)
        self._cancelar_job("esconder")
        if self._dica is not None and self._uf_dica == chave_dica:
            return
        self._cancelar_job("mostrar")
        self._job_mostrar = self.janela.after(
            ATRASO_DICA_MS, lambda: self._mostrar_dica_geral(ref, chave))

    def _mostrar_dica_geral(self, ref, chave):
        self._job_mostrar = None
        if not self.visivel:
            return
        self._esconder_dica()
        try:
            x0, y0 = ref.winfo_rootx(), ref.winfo_rooty()
            altura_ref = ref.winfo_height()
        except tk.TclError:
            return

        info = self._info_geral(chave)

        dica = tk.Toplevel(self.janela)
        dica.withdraw()
        dica.overrideredirect(True)
        dica.attributes("-topmost", True)

        quadro = tk.Frame(dica, bg=self.p["cartao"], highlightthickness=1,
                          highlightbackground=self.p["borda"])
        quadro.pack()

        self._texto(quadro, f"{info['nome']}  ·  {info['rotulo']}  ·  via SVRS",
                    (FONTE, 9, "bold")).pack(anchor="w", padx=12, pady=(8, 4))

        detalhe = info.get("detalhe", [])
        if detalhe:
            for nome_servico, estado in detalhe:
                cor_chave, texto_estado = ESTADO_SERVICO[estado]
                linha = tk.Frame(quadro, bg=self.p["cartao"])
                linha.pack(fill="x", padx=12, pady=1)
                tk.Label(linha, text="●", font=(FONTE_SIMBOLO, 9), bg=self.p["cartao"],
                         fg=CORES_STATUS[cor_chave]).pack(side="left")
                self._texto(linha, nome_servico, (FONTE, 9)).pack(side="left", padx=(6, 0))
                self._texto(linha, texto_estado, (FONTE, 8), self.p["secundario"]).pack(
                    side="right", padx=(12, 0))
        else:
            self._texto(quadro, "Sem detalhes disponíveis", (FONTE, 9),
                        self.p["secundario"]).pack(anchor="w", padx=12, pady=2)

        self._texto(quadro, f"{info.get('ok_count', 0)} de {info.get('total', 0)} serviços normais",
                    (FONTE, 9)).pack(anchor="w", padx=12, pady=(4, 0))

        self._texto(quadro, f"SVRS  ·  Último registro às {info.get('hora', '--:--')}",
                    (FONTE, 8), self.p["secundario"]).pack(anchor="w", padx=12, pady=(6, 8))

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
        self._uf_dica = ("geral", chave)

    # ----- helpers de widget -----

    def _info(self, uf, documento):
        if self.resultado is None:
            return {"status": "cinza", "rotulo": "Consultando…", "resumo": "",
                    "autorizador": sefaz.DOCUMENTOS[documento]["autorizador"](uf),
                    "hora": "--:--", "detalhe": [], "ok_count": 0, "total": 0}
        return self.resultado[documento]["ufs"][uf]

    def _info_geral(self, chave):
        nome = sefaz.SERVICOS_GERAIS[chave]["nome"]
        if self.resultado is None:
            return {"chave": chave, "nome": nome, "status": "cinza",
                    "rotulo": "Consultando…", "resumo": "",
                    "hora": "--:--", "detalhe": [], "ok_count": 0, "total": 0}
        gerais = self.resultado.get("gerais") or {}
        return gerais.get(
            chave,
            {"chave": chave, "nome": nome, "status": "cinza",
             "rotulo": "Sem dados", "resumo": "",
             "hora": "--:--", "detalhe": [], "ok_count": 0, "total": 0},
        )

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
        p = self.p
        self._cabecalho(
            "Monitor SEFAZ",
            direita=[("↻", self.acoes["atualizar"]), ("⚙", self._ir_config), ("✕", self.ocultar)],
        )
        self._cartao_principal()
        self._cartao_gerais()

        linha_estados = tk.Frame(self.quadro, bg=p["fundo"])
        linha_estados.pack(fill="x", padx=16, pady=(12, 4))
        self._texto(linha_estados, "ESTADOS", (FONTE, 8, "bold"), p["secundario"]).pack(
            side="left")
        self._texto(linha_estados, "·  toque para monitorar", (FONTE, 8), p["secundario"]).pack(
            side="left", padx=(6, 0))
        btn_todos = tk.Button(
            linha_estados, text="Todos", command=self._alternar_todos,
            font=(FONTE, 8, "bold"), bg=p["chip"], fg=p["secundario"],
            activebackground=p["chip"], activeforeground=p["secundario"],
            relief="flat", bd=0, highlightthickness=0, padx=8, pady=2, cursor="hand2",
        )
        btn_todos.pack(side="right")
        self._widgets_principal["btn_todos"] = btn_todos

        self._grade_regioes()
        self._secao("MONITORADOS", "★ = principal")
        self._lista_monitorados()
        self._rodape()
        self._atualizar_tela_principal()

    def _cartao_principal(self):
        p = self.p
        cartao = self._caixa()

        self._texto(cartao, "PRINCIPAL", (FONTE, 8, "bold"), p["secundario"]).pack(
            anchor="w", padx=16, pady=(12, 0))
        lbl_uf = self._texto(cartao, "", (FONTE, 15, "bold"))
        lbl_uf.pack(anchor="w", padx=16, pady=(2, 0))

        linhas = {}
        for documento in sefaz.DOCUMENTOS:
            linha = tk.Frame(cartao, bg=p["cartao"])
            linha.pack(anchor="w", padx=16, pady=(6, 0))
            lbl_ponto = tk.Label(linha, text="●", font=(FONTE_SIMBOLO, 10), bg=p["cartao"])
            lbl_ponto.pack(side="left")
            lbl_nome = self._texto(linha, sefaz.DOCUMENTOS[documento]["nome"],
                                   (FONTE, 9, "bold"), p["secundario"])
            lbl_nome.pack(side="left", padx=(6, 0))
            lbl_rotulo = self._texto(linha, "", (FONTE, 10, "bold"))
            lbl_rotulo.pack(side="left", padx=(8, 0))
            lbl_contagem = self._texto(linha, "", (FONTE, 9), p["secundario"])
            lbl_contagem.pack(side="left", padx=(8, 0))
            linhas[documento] = {"ponto": lbl_ponto, "rotulo": lbl_rotulo,
                                 "contagem": lbl_contagem}

        tk.Frame(cartao, bg=p["cartao"], height=10).pack()

        self._widgets_principal["lbl_principal_uf"] = lbl_uf
        self._widgets_principal["lbl_principal_linhas"] = linhas

        self._vincular_dica(cartao)

    def _cartao_gerais(self):
        p = self.p
        cartao = self._caixa()

        self._texto(cartao, "SERVIÇOS GERAIS  ·  SVRS", (FONTE, 7, "bold"), p["secundario"]).pack(
            anchor="w", padx=12, pady=(8, 4))

        linha = tk.Frame(cartao, bg=p["cartao"])
        linha.pack(fill="x", padx=8, pady=(0, 8))

        pontos = {}
        for chave, dados in sefaz.SERVICOS_GERAIS.items():
            item = tk.Frame(linha, bg=p["cartao"])
            item.pack(side="left", expand=True, fill="x", padx=2)
            conteudo = tk.Frame(item, bg=p["cartao"])
            conteudo.pack(anchor="center")
            lbl_ponto = tk.Label(conteudo, text="●", font=(FONTE_SIMBOLO, 9), bg=p["cartao"],
                                 fg=CORES_STATUS["cinza"])
            lbl_ponto.pack(side="left")
            self._texto(conteudo, dados["nome"], (FONTE, 8, "bold")).pack(
                side="left", padx=(3, 0))
            pontos[chave] = lbl_ponto
            self._vincular_dica_geral(item, chave)

        self._widgets_principal["gerais_pontos"] = pontos

    def _grade_regioes(self):
        p = self.p
        corpo = self._caixa()
        btns_regiao = {}
        chips_uf = {}
        for nome, ufs in REGIOES:
            cab_regiao = tk.Frame(corpo, bg=p["cartao"])
            cab_regiao.pack(fill="x", padx=12, pady=(8, 2))
            lbl_regiao = self._texto(
                cab_regiao, nome.upper(), (FONTE, 7, "bold"), p["secundario"],
                cursor="hand2",
            )
            lbl_regiao.pack(side="left")
            lbl_regiao.bind("<Button-1>", lambda e, n=nome: self._alternar_regiao(n))
            btn_regiao = tk.Button(
                cab_regiao, text="Todos",
                command=lambda n=nome: self._alternar_regiao(n),
                font=(FONTE, 7, "bold"), bg=p["chip"], fg=p["secundario"],
                activebackground=p["chip"], activeforeground=p["secundario"],
                relief="flat", bd=0, highlightthickness=0, padx=6, pady=1, cursor="hand2",
            )
            btn_regiao.pack(side="right")
            btns_regiao[nome] = btn_regiao

            grade = tk.Frame(corpo, bg=p["cartao"])
            grade.pack(fill="x", padx=8)
            for coluna in range(COLUNAS):
                grade.grid_columnconfigure(coluna, weight=1, uniform="chips")
            for indice, uf in enumerate(ufs):
                chip = self._chip(grade, uf)
                chip.grid(
                    row=indice // COLUNAS, column=indice % COLUNAS,
                    sticky="ew", padx=3, pady=3)
                chips_uf[uf] = chip
        tk.Frame(corpo, bg=p["cartao"], height=6).pack()
        self._widgets_principal["btns_regiao"] = btns_regiao
        self._widgets_principal["chips_uf"] = chips_uf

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
        altura_inicial = ALTURA_LINHA_MONITORADO_PADRAO * LIMITE_VISIVEL_MONITORADOS + 4
        corpo_lista = tk.Frame(caixa, bg=p["cartao"], height=altura_inicial)
        corpo_lista.pack(fill="x", padx=4, pady=4)
        corpo_lista.pack_propagate(False)

        canvas = tk.Canvas(corpo_lista, bg=p["cartao"], highlightthickness=0, bd=0)
        scrollbar = tk.Canvas(
            corpo_lista, width=LARGURA_SCROLL, bg=p["scroll_trilha"],
            highlightthickness=0, bd=0, cursor="hand2",
        )
        scrollbar.create_rectangle(
            2, 0, LARGURA_SCROLL - 2, 0,
            fill=p["scroll_barra"], outline="", tags="thumb",
        )
        canvas.configure(yscrollcommand=self._atualizar_scroll_monitorados)
        canvas.pack(side="left", fill="both", expand=True)

        frame_lista = tk.Frame(canvas, bg=p["cartao"])
        janela_lista_id = canvas.create_window((0, 0), window=frame_lista, anchor="nw")

        frame_lista.bind(
            "<Configure>",
            lambda e, c=canvas: c.configure(scrollregion=c.bbox("all")),
        )
        canvas.bind(
            "<Configure>",
            lambda e, c=canvas, wid=janela_lista_id: c.itemconfigure(wid, width=e.width),
        )
        canvas.bind("<MouseWheel>", self._rolar_monitorados)
        frame_lista.bind("<MouseWheel>", self._rolar_monitorados)

        scrollbar.bind("<Configure>", lambda e: self._desenhar_scroll_monitorados())
        scrollbar.bind("<ButtonPress-1>", self._iniciar_arraste_scroll)
        scrollbar.bind("<B1-Motion>", self._mover_arraste_scroll)
        scrollbar.bind("<ButtonRelease-1>", self._finalizar_arraste_scroll)
        scrollbar.bind("<Enter>", lambda e: self._hover_scroll_monitorados(True))
        scrollbar.bind("<Leave>", lambda e: self._hover_scroll_monitorados(False))
        scrollbar.bind("<MouseWheel>", self._rolar_monitorados)

        self._widgets_principal["corpo_monitorados"] = corpo_lista
        self._widgets_principal["canvas_monitorados"] = canvas
        self._widgets_principal["scrollbar_monitorados"] = scrollbar
        self._widgets_principal["frame_lista_monitorados"] = frame_lista
        self._widgets_principal["linhas_monitorados"] = {}
        self._widgets_principal["ordem_monitorados"] = None
        self._widgets_principal["altura_lista_fixada"] = False
        self._widgets_principal["scroll_fracao"] = (0.0, 1.0)
        self._widgets_principal["scroll_arraste"] = None

    def _criar_linha_monitorado(self, frame_lista, uf):
        p = self.p
        linha = tk.Frame(frame_lista, bg=p["cartao"])
        btn_estrela = self._botao_icone(
            linha, "☆", lambda u=uf: self._definir_principal(u),
        )
        btn_estrela.pack(side="left")
        lbl_uf = self._texto(linha, uf, (FONTE, 10, "bold"))
        lbl_uf.pack(side="left", padx=(4, 0))

        # Empacotado da direita para a esquerda: hora, depois CT-e e por último NF-e.
        lbl_hora = self._texto(linha, "", (FONTE, 8), p["secundario"])
        lbl_hora.pack(side="right", padx=(0, 2))
        documentos = {}
        for documento in reversed(list(sefaz.DOCUMENTOS)):
            lbl_contagem = self._texto(linha, "", (FONTE, 9, "bold"))
            lbl_contagem.pack(side="right", padx=(0, 8))
            lbl_ponto = tk.Label(linha, text="●", font=(FONTE_SIMBOLO, 10), bg=p["cartao"])
            lbl_ponto.pack(side="right", padx=(0, 3))
            lbl_nome = self._texto(linha, sefaz.DOCUMENTOS[documento]["nome"],
                                   (FONTE, 8), p["secundario"])
            lbl_nome.pack(side="right", padx=(0, 4))
            documentos[documento] = {"ponto": lbl_ponto, "contagem": lbl_contagem}

        self._vincular_dica(linha, uf)
        for widget in _com_filhos(linha):
            widget.bind("<MouseWheel>", self._rolar_monitorados, add="+")

        return {
            "frame": linha,
            "btn_estrela": btn_estrela,
            "lbl_uf": lbl_uf,
            "lbl_hora": lbl_hora,
            "documentos": documentos,
        }

    def _rolar_monitorados(self, evento):
        canvas = self._widgets_principal.get("canvas_monitorados")
        if not canvas:
            return
        if len(self.cfg["acompanhados"]) <= LIMITE_VISIVEL_MONITORADOS:
            return
        self._cancelar_dica()
        canvas.yview_scroll(int(-1 * (evento.delta / 120)), "units")

    def _atualizar_scroll_monitorados(self, primeiro, ultimo):
        self._widgets_principal["scroll_fracao"] = (float(primeiro), float(ultimo))
        self._desenhar_scroll_monitorados()

    def _metricas_scroll_monitorados(self):
        scrollbar = self._widgets_principal.get("scrollbar_monitorados")
        if not scrollbar:
            return None
        altura = scrollbar.winfo_height()
        if altura <= 4:
            return None
        primeiro_f, ultimo_f = self._widgets_principal.get("scroll_fracao", (0.0, 1.0))
        visivel = max(ultimo_f - primeiro_f, 0.0)
        margem_y = 2
        area_util = max(altura - 2 * margem_y, 1)
        altura_thumb = max(int(round(visivel * area_util)), ALTURA_MINIMA_SCROLL)
        altura_thumb = min(altura_thumb, area_util)
        deslocamento_max = max(area_util - altura_thumb, 0)
        faixa_rolagem = max(1.0 - visivel, 1e-6)
        proporcao_topo = min(max(primeiro_f / faixa_rolagem, 0.0), 1.0)
        y1 = margem_y + int(round(proporcao_topo * deslocamento_max))
        y2 = y1 + altura_thumb
        return (scrollbar, margem_y, visivel, altura_thumb, deslocamento_max, y1, y2)

    def _desenhar_scroll_monitorados(self):
        metricas = self._metricas_scroll_monitorados()
        if not metricas:
            return
        scrollbar, _, visivel, _, _, y1, y2 = metricas
        if visivel >= 0.999:
            scrollbar.coords("thumb", 2, 0, LARGURA_SCROLL - 2, 0)
            return
        scrollbar.coords("thumb", 2, y1, LARGURA_SCROLL - 2, y2)

    def _hover_scroll_monitorados(self, ativo):
        scrollbar = self._widgets_principal.get("scrollbar_monitorados")
        if not scrollbar:
            return
        if not ativo and self._widgets_principal.get("scroll_arraste") is not None:
            return
        cor = self.p["scroll_barra_hover"] if ativo else self.p["scroll_barra"]
        scrollbar.itemconfigure("thumb", fill=cor)

    def _iniciar_arraste_scroll(self, evento):
        canvas = self._widgets_principal.get("canvas_monitorados")
        metricas = self._metricas_scroll_monitorados()
        if not canvas or not metricas:
            return
        self._cancelar_dica()
        _, margem_y, visivel, altura_thumb, deslocamento_max, y1, y2 = metricas
        primeiro_f, _ = self._widgets_principal.get("scroll_fracao", (0.0, 1.0))
        if y1 <= evento.y <= y2:
            self._widgets_principal["scroll_arraste"] = (evento.y, primeiro_f)
        else:
            proporcao = (evento.y - margem_y - altura_thumb / 2) / max(deslocamento_max, 1)
            proporcao = min(max(proporcao, 0.0), 1.0)
            nova_fracao = proporcao * max(1.0 - visivel, 0.0)
            canvas.yview_moveto(nova_fracao)
            self._widgets_principal["scroll_arraste"] = (evento.y, nova_fracao)
        self._hover_scroll_monitorados(True)

    def _mover_arraste_scroll(self, evento):
        canvas = self._widgets_principal.get("canvas_monitorados")
        arraste = self._widgets_principal.get("scroll_arraste")
        metricas = self._metricas_scroll_monitorados()
        if not canvas or not arraste or not metricas:
            return
        y_inicial, fracao_inicial = arraste
        _, _, visivel, _, deslocamento_max, _, _ = metricas
        delta_y = evento.y - y_inicial
        limite_fracao = max(1.0 - visivel, 0.0)
        nova_fracao = fracao_inicial + (delta_y / max(deslocamento_max, 1)) * limite_fracao
        nova_fracao = min(max(nova_fracao, 0.0), limite_fracao)
        canvas.yview_moveto(nova_fracao)

    def _finalizar_arraste_scroll(self, evento):
        self._widgets_principal["scroll_arraste"] = None
        scrollbar = self._widgets_principal.get("scrollbar_monitorados")
        if not scrollbar:
            return
        dentro = 0 <= evento.x <= scrollbar.winfo_width() and 0 <= evento.y <= scrollbar.winfo_height()
        self._hover_scroll_monitorados(dentro)

    def _atualizar_lista_monitorados(self):
        p = self.p
        uf_principal = self.cfg["estado_principal"]
        ordem = [uf_principal] + sorted(
            u for u in self.cfg["acompanhados"] if u != uf_principal
        )

        frame_lista = self._widgets_principal["frame_lista_monitorados"]
        canvas = self._widgets_principal["canvas_monitorados"]
        scrollbar = self._widgets_principal["scrollbar_monitorados"]
        linhas = self._widgets_principal["linhas_monitorados"]
        ordem_anterior = self._widgets_principal.get("ordem_monitorados")

        if ordem != ordem_anterior:
            for dados_linha in linhas.values():
                dados_linha["frame"].pack_forget()
            for uf in ordem:
                if uf not in linhas:
                    linhas[uf] = self._criar_linha_monitorado(frame_lista, uf)
                linhas[uf]["frame"].pack(fill="x", padx=4, pady=2)
            self._widgets_principal["ordem_monitorados"] = list(ordem)

        for uf in ordem:
            dados_linha = linhas[uf]
            eh_principal = uf == uf_principal
            cor_estrela = p["destaque"] if eh_principal else p["secundario"]
            texto_estrela = "★" if eh_principal else "☆"
            if dados_linha["btn_estrela"].cget("text") != texto_estrela or dados_linha["btn_estrela"].cget("fg") != cor_estrela:
                dados_linha["btn_estrela"].configure(text=texto_estrela, fg=cor_estrela)
            dados_linha["lbl_hora"].configure(text=self._info(uf, "nfe")["hora"])
            for documento in sefaz.DOCUMENTOS:
                info_doc = self._info(uf, documento)
                celula = dados_linha["documentos"][documento]
                celula["ponto"].configure(fg=CORES_STATUS[info_doc["status"]])
                texto_contagem = (f"{info_doc['ok_count']}/{info_doc['total']}"
                                  if info_doc.get("total") else "")
                celula["contagem"].configure(text=texto_contagem)

        if not self._widgets_principal.get("altura_lista_fixada"):
            frame_lista.update_idletasks()
            primeira_linha = linhas[ordem[0]]["frame"]
            altura_linha = max(
                primeira_linha.winfo_reqheight() + 4,
                ALTURA_LINHA_MONITORADO_PADRAO,
            )
            altura_container = altura_linha * LIMITE_VISIVEL_MONITORADOS + 4
            self._widgets_principal["corpo_monitorados"].configure(height=altura_container)
            self._widgets_principal["altura_lista_fixada"] = True

        if ordem != ordem_anterior:
            frame_lista.update_idletasks()
            canvas.configure(scrollregion=canvas.bbox("all"))

        precisa_scroll = len(ordem) > LIMITE_VISIVEL_MONITORADOS
        if precisa_scroll:
            if not scrollbar.winfo_ismapped():
                scrollbar.pack(side="right", fill="y", padx=(0, 4), pady=2, before=canvas)
            scrollbar.after_idle(self._desenhar_scroll_monitorados)
        else:
            if scrollbar.winfo_ismapped():
                scrollbar.pack_forget()
            canvas.yview_moveto(0)

    def _atualizar_tela_principal(self):
        p = self.p
        uf_principal = self.cfg["estado_principal"]

        self._widgets_principal["lbl_principal_uf"].configure(
            text=f"{uf_principal}  ·  {sefaz.ESTADOS[uf_principal]}"
        )
        for documento in sefaz.DOCUMENTOS:
            info = self._info(uf_principal, documento)
            linha = self._widgets_principal["lbl_principal_linhas"][documento]
            linha["ponto"].configure(fg=CORES_STATUS[info["status"]])
            linha["rotulo"].configure(text=info["rotulo"])
            texto = f"{info['ok_count']} de {info['total']} normais" if info.get("total") else ""
            linha["contagem"].configure(text=texto)

        for chave, lbl_ponto in self._widgets_principal.get("gerais_pontos", {}).items():
            info_geral = self._info_geral(chave)
            lbl_ponto.configure(fg=CORES_STATUS[info_geral["status"]])

        acompanhados_set = set(self.cfg["acompanhados"])
        todos_marcados = set(TODAS_UFS).issubset(acompanhados_set)
        btn_todos = self._widgets_principal["btn_todos"]
        bg_todos = p["destaque"] if todos_marcados else p["chip"]
        fg_todos = p["texto_destaque"] if todos_marcados else p["secundario"]
        texto_todos = "✓ Todos" if todos_marcados else "Todos"
        if btn_todos.cget("text") != texto_todos or btn_todos.cget("bg") != bg_todos:
            btn_todos.configure(
                text=texto_todos, bg=bg_todos, fg=fg_todos,
                activebackground=bg_todos, activeforeground=fg_todos,
            )

        for nome_regiao, ufs_regiao in REGIOES:
            regiao_marcada = set(ufs_regiao).issubset(acompanhados_set)
            btn_regiao = self._widgets_principal["btns_regiao"][nome_regiao]
            bg_reg = p["destaque"] if regiao_marcada else p["chip"]
            fg_reg = p["texto_destaque"] if regiao_marcada else p["secundario"]
            texto_reg = "✓ Todos" if regiao_marcada else "Todos"
            if btn_regiao.cget("text") != texto_reg or btn_regiao.cget("bg") != bg_reg:
                btn_regiao.configure(
                    text=texto_reg, bg=bg_reg, fg=fg_reg,
                    activebackground=bg_reg, activeforeground=fg_reg,
                )

        for uf, chip in self._widgets_principal["chips_uf"].items():
            selecionado = uf in acompanhados_set
            bg_chip = p["destaque"] if selecionado else p["chip"]
            fg_chip = p["texto_destaque"] if selecionado else p["secundario"]
            texto_chip = f"✓ {uf}" if selecionado else uf
            if chip.cget("text") != texto_chip or chip.cget("bg") != bg_chip or chip.cget("fg") != fg_chip:
                chip.configure(
                    text=texto_chip, bg=bg_chip, fg=fg_chip,
                    activebackground=bg_chip, activeforeground=fg_chip,
                )

        self._atualizar_lista_monitorados()

        if self.resultado is None:
            texto_rodape = "Consultando o portal…"
        else:
            hora = self.resultado["nfe"]["consultado_em"].strftime("%H:%M")
            falhas = [sefaz.DOCUMENTOS[d]["nome"] for d in sefaz.DOCUMENTOS
                      if not self.resultado[d]["ok"]]
            if falhas:
                texto_rodape = f"Falha na consulta de {' e '.join(falhas)} às {hora}"
            else:
                texto_rodape = (f"Atualizado às {hora}  ·  NF-e {self.resultado['nfe']['hora_sefaz']}"
                                f"  ·  CT-e {self.resultado['cte']['hora_sefaz']}")
        self._widgets_principal["lbl_rodape"].configure(text=texto_rodape)

    def _rodape(self):
        lbl_rodape = self._texto(self.quadro, "", (FONTE, 8), self.p["secundario"])
        lbl_rodape.pack(anchor="w", padx=16, pady=(10, 12))
        self._widgets_principal["lbl_rodape"] = lbl_rodape

    # ----- ações do usuário -----

    def _alternar_monitoramento(self, uf):
        acompanhados = list(self.cfg["acompanhados"])
        principal = self.cfg["estado_principal"]
        if uf == principal:
            return  # o estado principal sempre permanece monitorado
        if uf in acompanhados:
            if len(acompanhados) == 1:
                return  # sempre precisa haver ao menos um estado
            acompanhados.remove(uf)
        else:
            acompanhados.append(uf)
        ordenados = [principal] + sorted(u for u in acompanhados if u != principal)
        self._salvar_alteracoes({"acompanhados": ordenados, "estado_principal": principal})

    def _alternar_todos(self):
        principal = self.cfg["estado_principal"]
        acompanhados = set(self.cfg["acompanhados"])
        if set(TODAS_UFS).issubset(acompanhados):
            ordenados = [principal]
        else:
            ordenados = [principal] + sorted(u for u in TODAS_UFS if u != principal)
        self._salvar_alteracoes({"acompanhados": ordenados, "estado_principal": principal})

    def _alternar_regiao(self, nome_regiao):
        ufs_regiao = UFS_POR_REGIAO.get(nome_regiao, [])
        if not ufs_regiao:
            return
        principal = self.cfg["estado_principal"]
        acompanhados = set(self.cfg["acompanhados"])
        if set(ufs_regiao).issubset(acompanhados):
            acompanhados.difference_update(ufs_regiao)
            acompanhados.add(principal)
        else:
            acompanhados.update(ufs_regiao)
        ordenados = [principal] + sorted(u for u in acompanhados if u != principal)
        self._salvar_alteracoes({"acompanhados": ordenados, "estado_principal": principal})

    def _definir_principal(self, uf):
        acompanhados = list(self.cfg["acompanhados"])
        if uf not in acompanhados:
            acompanhados.append(uf)
        ordenados = [uf] + sorted(u for u in acompanhados if u != uf)
        self._salvar_alteracoes({"acompanhados": ordenados, "estado_principal": uf})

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
        if not messagebox.askyesno(
            "Desinstalar Monitor SEFAZ",
            "Isso remove o monitor, a abertura com o Windows e a pasta do programa.\n\nContinuar?",
            parent=self.janela,
        ):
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