"""Ponto de entrada do Monitor SEFAZ.

- Ícone na bandeja (pystray), em thread própria.
- Janela do painel (Tk), na thread principal, exigência do Tkinter no Windows.
- Consulta periódica em segundo plano (NF-e ou CT-e, conforme a configuração).
- As threads se comunicam pela fila. Só a thread principal mexe na interface.
"""
import ctypes
import json
import logging
import os
import queue
import sys
import threading
import tkinter as tk
import webbrowser
import winreg

import pystray
from PIL import Image, ImageDraw, ImageFont

import painel
import sefaz

PASTA = os.path.dirname(os.path.abspath(__file__))
ARQUIVO_CONFIG = os.path.join(PASTA, "config.json")
ARQUIVO_LOG = os.path.join(PASTA, "monitor.log")

APP_ID = "MonitorSEFAZ"
NOME_NOTIFICACOES = "Monitor SEFAZ"

CONFIG_PADRAO = {
    "estado_principal": "SP",
    "acompanhados": ["SP"],
    "intervalo_minutos": 2,
}

CORES_ICONE = {
    "verde": "#2E7D32",
    "amarelo": "#F9A825",
    "vermelho": "#C62828",
    "cinza": "#616161",
}

ORDEM_GRAVIDADE = {"vermelho": 4, "amarelo": 3, "cinza": 2, "verde": 1}


def pior_status(*estados):
    """Devolve o status mais grave entre os informados."""
    return max(estados, key=lambda status: ORDEM_GRAVIDADE[status])

logging.basicConfig(
    filename=ARQUIVO_LOG,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    encoding="utf-8",
)


# ---------- configuração ----------

def validar_config(cfg):
    principal = str(cfg.get("estado_principal", "SP")).upper()
    if principal not in sefaz.ESTADOS:
        principal = "SP"

    acompanhados = [uf for uf in cfg.get("acompanhados", []) if uf in sefaz.ESTADOS]
    acompanhados = list(dict.fromkeys(acompanhados))
    if principal not in acompanhados:
        acompanhados.insert(0, principal)

    try:
        intervalo = max(1, int(cfg.get("intervalo_minutos", 2)))
    except (TypeError, ValueError):
        intervalo = 2

    return {
        "estado_principal": principal,
        "acompanhados": acompanhados,
        "intervalo_minutos": intervalo,
    }


def carregar_config():
    try:
        with open(ARQUIVO_CONFIG, encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError):
        dados = {}

    # Migra o formato antigo ({"uf": "SP"}).
    if "uf" in dados and "estado_principal" not in dados:
        dados["estado_principal"] = dados["uf"]

    return validar_config({**CONFIG_PADRAO, **dados})


def salvar_config(cfg):
    with open(ARQUIVO_CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


# ---------- ícone ----------

def criar_imagem_icone(status, sigla):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([(2, 2), (62, 62)], radius=14, fill=CORES_ICONE[status])

    try:
        fonte = ImageFont.truetype("arialbd.ttf", 30)
    except OSError:
        fonte = ImageFont.load_default()

    x0, y0, x1, y1 = draw.textbbox((0, 0), sigla, font=fonte)
    largura, altura = x1 - x0, y1 - y0
    draw.text(((64 - largura) / 2 - x0, (64 - altura) / 2 - y0),
              sigla, fill="white", font=fonte)
    return img


# ---------- aplicação ----------

class MonitorApp:
    def __init__(self):
        self.cfg = carregar_config()
        self.resultado = None
        self.status_principal = {documento: None for documento in sefaz.DOCUMENTOS}
        self.fila = queue.Queue()
        self.forcar = threading.Event()

        self.root = tk.Tk()
        self.root.withdraw()

        self.painel = painel.Painel(self.root, {
            "atualizar": self.pedir_atualizacao,
            "salvar": self.salvar,
            "sair": self.sair,
        })

        self.icone = pystray.Icon(
            "MONITOR_SEFAZ",
            criar_imagem_icone("cinza", self.cfg["estado_principal"]),
            "Monitor SEFAZ: carregando...",
            menu=self._montar_menu(),
        )

    def _montar_menu(self):
        return pystray.Menu(
            # default=True faz o clique esquerdo abrir o painel.
            pystray.MenuItem("Abrir painel", lambda i, it: self.fila.put(("painel",)),
                             default=True, visible=False),
            pystray.MenuItem("Atualizar agora", lambda i, it: self.fila.put(("atualizar",))),
            pystray.MenuItem("Abrir portal da NF-e", lambda i, it: self.fila.put(("portal", "nfe"))),
            pystray.MenuItem("Abrir portal do CT-e", lambda i, it: self.fila.put(("portal", "cte"))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Sair", lambda i, it: self.fila.put(("sair",))),
        )

    # ----- fila de eventos (thread principal) -----

    def _processar_fila(self):
        try:
            while True:
                self._tratar(self.fila.get_nowait())
        except queue.Empty:
            pass
        self.root.after(100, self._processar_fila)

    def _tratar(self, evento):
        tipo = evento[0]
        if tipo == "dados":
            self._aplicar_dados(evento[1])
        elif tipo == "painel":
            self.painel.alternar(self.cfg, self.resultado)
        elif tipo == "atualizar":
            self.pedir_atualizacao()
        elif tipo == "portal":
            webbrowser.open(sefaz.DOCUMENTOS[evento[1]]["url"])
        elif tipo == "sair":
            self.sair()

    # ----- ações -----

    def pedir_atualizacao(self):
        self.forcar.set()

    def salvar(self, novo):
        antigo_principal = self.cfg["estado_principal"]
        self.cfg = validar_config(novo)
        salvar_config(self.cfg)
        logging.info("Configuração salva: %s", self.cfg)

        if self.cfg["estado_principal"] != antigo_principal:
            # Troca de principal não gera notificação.
            self.status_principal = {documento: None for documento in sefaz.DOCUMENTOS}
            self._atualizar_icone()

        self.forcar.set()
        return self.cfg

    def sair(self):
        self.icone.stop()
        self.root.quit()

    # ----- atualização da interface -----

    def _aplicar_dados(self, resultado):
        self.resultado = resultado
        uf = self.cfg["estado_principal"]

        for documento in sefaz.DOCUMENTOS:
            info = resultado[documento]["ufs"][uf]
            status = info["status"]
            anterior = self.status_principal[documento]

            if anterior is not None and status != anterior and status != "cinza":
                self._notificar(documento, uf, status, info)
            if status != "cinza":
                self.status_principal[documento] = status

        self._atualizar_icone()
        self.painel.atualizar(self.cfg, resultado)

    def _atualizar_icone(self):
        if self.resultado is None:
            return
        uf = self.cfg["estado_principal"]
        nfe = self.resultado["nfe"]["ufs"][uf]
        cte = self.resultado["cte"]["ufs"][uf]
        status = pior_status(nfe["status"], cte["status"])
        self.icone.icon = criar_imagem_icone(status, uf)
        self.icone.title = self._texto_tooltip(uf, nfe, cte)

    def _texto_tooltip(self, uf, nfe, cte):
        """Texto que aparece ao passar o mouse sobre o ícone (máx. 127 caracteres)."""
        partes = [
            f"SEFAZ {uf} · NF-e {nfe['rotulo']} · CT-e {cte['rotulo']}",
            f"checado {self.resultado['nfe']['consultado_em']:%H:%M}",
        ]
        return " · ".join(partes)[:127]

    def _notificar(self, documento, uf, status, info):
        acoes = {
            "verde": "voltou ao normal",
            "amarelo": "apresentou instabilidade",
            "vermelho": "está com serviços fora do ar",
        }
        if status not in acoes:
            return
        try:
            nome = sefaz.DOCUMENTOS[documento]["nome"]
            self.icone.notify(info["resumo"], f"{nome} {uf} {acoes[status]}")
        except Exception:
            logging.exception("Falha ao enviar notificação")

    # ----- threads -----

    def _ao_iniciar_icone(self, icone):
        icone.visible = True
        logging.info("Ícone da bandeja iniciado.")

    def _rodar_icone(self):
        try:
            self.icone.run(setup=self._ao_iniciar_icone)
        except Exception:
            logging.exception("Falha ao rodar o ícone da bandeja")

    def _loop_consulta(self):
        while True:
            try:
                resultado = {documento: sefaz.consultar(documento) for documento in sefaz.DOCUMENTOS}
                resultado["gerais"] = sefaz.consultar_gerais()
                self.fila.put(("dados", resultado))
            except Exception:
                logging.exception("Falha inesperada na consulta")
            # Espera o intervalo, ou acorda antes se o usuário pedir atualização.
            self.forcar.wait(self.cfg["intervalo_minutos"] * 60)
            self.forcar.clear()

    def executar(self):
        logging.info("Monitor SEFAZ iniciando.")
        threading.Thread(target=self._rodar_icone, daemon=True).start()
        threading.Thread(target=self._loop_consulta, daemon=True).start()
        self.root.after(100, self._processar_fila)
        self.root.mainloop()


def ajustar_dpi():
    """Evita janela borrada em telas com escala do Windows (125%, 150%...)."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def registrar_nome_notificacoes():
    """Faz as notificações do Windows mostrarem 'Monitor SEFAZ' em vez de 'Python'."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        logging.exception("Falha ao definir o AppUserModelID")
    try:
        caminho = rf"Software\Classes\AppUserModelId\{APP_ID}"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, caminho) as chave:
            winreg.SetValueEx(chave, "DisplayName", 0, winreg.REG_SZ, NOME_NOTIFICACOES)
    except OSError:
        logging.exception("Falha ao registrar o nome das notificações")


def instancia_unica():
    """False se outra cópia do monitor já estiver rodando.

    Evita duplicar o ícone quando o programa inicia com o Windows e,
    em seguida, o usuário abre o atalho de novo.
    """
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW(None, False, "MonitorSEFAZ_instancia_unica")
        return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return True


if __name__ == "__main__":
    ajustar_dpi()
    registrar_nome_notificacoes()
    if not instancia_unica():
        sys.exit(0)
    try:
        MonitorApp().executar()
    except Exception:
        logging.exception("Falha fatal ao iniciar o monitor")
        raise