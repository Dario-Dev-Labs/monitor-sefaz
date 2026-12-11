import json
import os
import re
import ssl
import threading
import time
import webbrowser
from datetime import datetime
import requests
import urllib3
from requests.adapters import HTTPAdapter
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont
import pystray

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

URL = "https://www.nfe.fazenda.gov.br/portal/disponibilidade.aspx?versao=0.00&tipoConteudo=P2c98tUpxrI="
INTERVALO_SEGUNDOS = 120  # Atualiza a cada 2 minutos
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

CORES = {
    "verde": "#2E7D32",
    "amarelo": "#F9A825",
    "vermelho": "#C62828",
    "erro": "#616161",
}

ESTADOS = {
    "AC": "Acre", "AL": "Alagoas", "AM": "Amazonas", "AP": "Amapá",
    "BA": "Bahia", "CE": "Ceará", "DF": "Distrito Federal", "ES": "Espírito Santo",
    "GO": "Goiás", "MA": "Maranhão", "MG": "Minas Gerais", "MS": "Mato Grosso do Sul",
    "MT": "Mato Grosso", "PA": "Pará", "PB": "Paraíba", "PE": "Pernambuco",
    "PI": "Piauí", "PR": "Paraná", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte",
    "RO": "Rondônia", "RR": "Roraima", "RS": "Rio Grande do Sul", "SC": "Santa Catarina",
    "SE": "Sergipe", "SP": "São Paulo", "TO": "Tocantins",
}

AUTORIZADOR_PROPRIO = {"AM", "BA", "GO", "MG", "MS", "MT", "PE", "PR", "RS", "SP"}
USA_SVC_RS = {"AM", "BA", "GO", "MA", "MS", "MT", "PE", "PR"}


def obter_autorizador(uf):
    if uf in AUTORIZADOR_PROPRIO:
        return uf
    if uf == "MA":
        return "SVAN"
    return "SVRS"


def obter_contingencia(uf):
    return "SVC-RS" if uf in USA_SVC_RS else "SVC-AN"


def carregar_uf():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            uf = json.load(f).get("uf", "SP").upper()
            if uf in ESTADOS:
                return uf
    except Exception:
        pass
    return "SP"


def salvar_uf(uf):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump({"uf": uf}, f)
    except Exception:
        pass


uf_atual = carregar_uf()
status_anterior = None
janela_aberta = False
lock_atualizacao = threading.Lock()


class GovSSLAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)


def criar_icone(cor_hex, uf):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle([(2, 2), (62, 62)], radius=14, fill=cor_hex)

    try:
        fonte = ImageFont.truetype("arialbd.ttf", 32)
    except Exception:
        fonte = ImageFont.load_default()

    bbox = draw.textbbox((0, 0), uf, font=fonte)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    draw.text(((64 - w) / 2, (64 - h) / 2 - 4), uf, fill="white", font=fonte)
    return img


def buscar_html():
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    try:
        resp = requests.get(URL, headers=headers, timeout=15)
        resp.raise_for_status()
        return resp.text
    except requests.exceptions.SSLError:
        session = requests.Session()
        session.mount("https://", GovSSLAdapter())
        resp = session.get(URL, headers=headers, timeout=15, verify=False)
        resp.raise_for_status()
        return resp.text


def ler_estados_linha(tds):
    nomes_servicos = [
        "Autorização", "Retorno", "Inutilização", "Protocolo",
        "Status", "Tempo", "Cadastro", "Evento"
    ]
    ok_list, inst_list, off_list = [], [], []

    for idx, td in enumerate(tds[1:]):
        img = td.find("img")
        if not img:
            continue
        info = (
            img.get("src", "") + " " +
            img.get("alt", "") + " " +
            img.get("title", "")
        ).lower()
        nome = nomes_servicos[idx] if idx < len(nomes_servicos) else f"S{idx}"
        if "vermelh" in info:
            off_list.append(nome)
        elif "amarel" in info:
            inst_list.append(nome)
        elif "verd" in info:
            ok_list.append(nome)

    return ok_list, inst_list, off_list


def consultar_sefaz(uf):
    try:
        html = buscar_html()
        soup = BeautifulSoup(html, "html.parser")

        texto_pagina = soup.get_text(" ", strip=True)
        match_hora = re.search(
            r"Última Verificação:\s*\d{2}/\d{2}/\d{4}\s+(\d{2}:\d{2})",
            texto_pagina,
        )
        hora_sefaz = match_hora.group(1) if match_hora else "--:--"
        hora_local = datetime.now().strftime("%H:%M")

        autorizador = obter_autorizador(uf)
        contingencia = obter_contingencia(uf)

        linha_uf = None
        linha_svc = None
        for tr in soup.find_all("tr"):
            tds = tr.find_all("td")
            if not tds:
                continue
            nome_linha = tds[0].get_text(strip=True)
            if nome_linha == autorizador:
                linha_uf = tds
            elif nome_linha == contingencia:
                linha_svc = tds

        if not linha_uf:
            return "erro", f"⚪ SEFAZ {uf}: Autorizador {autorizador} não encontrado"

        ok_list, inst_list, off_list = ler_estados_linha(linha_uf)
        total = len(ok_list) + len(inst_list) + len(off_list)

        svc_texto = "--"
        if linha_svc:
            s_ok, s_inst, s_off = ler_estados_linha(linha_svc)
            if s_off:
                svc_texto = "🔴 OFF"
            elif s_inst:
                svc_texto = "🟡 Instável"
            elif s_ok:
                svc_texto = "🟢 OK"

        titulo_uf = f"{uf} ({autorizador})" if autorizador != uf else uf

        if off_list and len(off_list) == total:
            status_geral = "vermelho"
            linha1 = f"🔴 SEFAZ {titulo_uf}: FORA DO AR ({total}/{total})"
            linha2 = f"Contingência {contingencia}: {svc_texto}"
        elif off_list:
            status_geral = "vermelho"
            offs = ", ".join(off_list[:2]) + ("+" if len(off_list) > 2 else "")
            linha1 = f"🔴 SEFAZ {titulo_uf}: PARCIALMENTE OFF"
            linha2 = f"OFF: {offs} | {contingencia}: {svc_texto}"
        elif inst_list:
            status_geral = "amarelo"
            insts = ", ".join(inst_list[:2]) + ("+" if len(inst_list) > 2 else "")
            linha1 = f"🟡 SEFAZ {titulo_uf}: INSTÁVEL"
            linha2 = f"Alerta: {insts}"
        elif ok_list:
            status_geral = "verde"
            linha1 = f"🟢 SEFAZ {titulo_uf}: TUDO ONLINE ({total}/{total})"
            linha2 = "Todos os serviços normais"
        else:
            status_geral = "erro"
            linha1 = f"⚪ SEFAZ {titulo_uf}: SEM DADOS"
            linha2 = "Não foi possível ler os ícones"

        linha3 = f"SEFAZ: {hora_sefaz} | Checado: {hora_local}"
        tooltip = f"{linha1}\n{linha2}\n{linha3}"
        return status_geral, tooltip[:120]

    except Exception as e:
        print(f"Erro ao consultar SEFAZ: {type(e).__name__}: {e}")
        return "erro", f"⚪ SEFAZ {uf}: Erro ({type(e).__name__})"[:120]


def atualizar(icon):
    global status_anterior
    with lock_atualizacao:
        uf = uf_atual
        status, tooltip = consultar_sefaz(uf)
        if uf != uf_atual:
            return
        icon.icon = criar_icone(CORES[status], uf)
        icon.title = tooltip

        if status_anterior is not None and status != status_anterior:
            try:
                if status == "verde":
                    icon.notify("Todos os serviços voltaram ao normal.", f"🟢 SEFAZ {uf} Online!")
                elif status == "vermelho":
                    icon.notify(f"Serviços de {uf} ficaram indisponíveis.", f"🔴 SEFAZ {uf} Fora do Ar")
                elif status == "amarelo":
                    icon.notify(f"SEFAZ {uf} apresentou instabilidade.", f"🟡 SEFAZ {uf} Instável")
            except Exception:
                pass

        if status != "erro":
            status_anterior = status


def selecionar_uf(icon, nova_uf):
    global uf_atual, status_anterior
    if nova_uf not in ESTADOS:
        return
    uf_atual = nova_uf
    status_anterior = None
    salvar_uf(nova_uf)
    icon.icon = criar_icone(CORES["erro"], nova_uf)
    icon.title = f"SEFAZ {nova_uf}: Atualizando..."
    threading.Thread(target=atualizar, args=(icon,), daemon=True).start()


def abrir_seletor_estado(icon, item):
    global janela_aberta
    if janela_aberta:
        return

    def _janela():
        global janela_aberta
        janela_aberta = True
        try:
            import tkinter as tk
            from tkinter import ttk

            root = tk.Tk()
            root.title("Monitor SEFAZ")
            root.resizable(False, False)
            root.attributes("-topmost", True)

            largura, altura = 320, 145
            x = root.winfo_screenwidth() - largura - 24
            y = root.winfo_screenheight() - altura - 70
            root.geometry(f"{largura}x{altura}+{x}+{y}")

            frame = ttk.Frame(root, padding=15)
            frame.pack(fill="both", expand=True)

            ttk.Label(
                frame,
                text="Qual estado (UF) você quer monitorar?",
                font=("Segoe UI", 10, "bold"),
            ).pack(anchor="w", pady=(0, 8))

            opcoes = [
                f"{uf} - {nome} ({obter_autorizador(uf)})"
                for uf, nome in sorted(ESTADOS.items())
            ]
            indice_atual = next(
                (i for i, op in enumerate(opcoes) if op.startswith(uf_atual + " -")),
                0,
            )

            combo = ttk.Combobox(frame, values=opcoes, state="readonly", width=36)
            combo.current(indice_atual)
            combo.pack(fill="x", pady=(0, 14))

            botoes = ttk.Frame(frame)
            botoes.pack(fill="x")

            def confirmar():
                nova_uf = combo.get()[:2]
                root.destroy()
                selecionar_uf(icon, nova_uf)

            ttk.Button(botoes, text="Cancelar", command=root.destroy).pack(side="right", padx=(6, 0))
            ttk.Button(botoes, text="Salvar e Monitorar", command=confirmar).pack(side="right")

            root.mainloop()
        except Exception as e:
            print(f"Erro ao abrir seletor: {e}")
        finally:
            janela_aberta = False

    threading.Thread(target=_janela, daemon=True).start()


def criar_item_estado(uf):
    def acao(icon, item):
        selecionar_uf(icon, uf)

    def marcado(item):
        return uf_atual == uf

    return pystray.MenuItem(f"{uf} - {ESTADOS[uf]}", acao, checked=marcado)


def criar_submenu_estados(lista_ufs):
    return pystray.Menu(*[criar_item_estado(uf) for uf in lista_ufs])


def loop_atualizacao(icon):
    while icon.visible:
        atualizar(icon)
        for _ in range(INTERVALO_SEGUNDOS):
            if not icon.visible:
                return
            time.sleep(1)


def ao_iniciar(icon):
    icon.visible = True
    t = threading.Thread(target=loop_atualizacao, args=(icon,), daemon=True)
    t.start()


ufs_ordenadas = sorted(ESTADOS.keys())

menu = pystray.Menu(
    pystray.MenuItem("Trocar Estado (UF)...", abrir_seletor_estado, default=True),
    pystray.MenuItem("Estados (A - G)", criar_submenu_estados(ufs_ordenadas[0:9])),
    pystray.MenuItem("Estados (M - P)", criar_submenu_estados(ufs_ordenadas[9:18])),
    pystray.MenuItem("Estados (R - T)", criar_submenu_estados(ufs_ordenadas[18:27])),
    pystray.Menu.SEPARATOR,
    pystray.MenuItem("Atualizar agora", lambda icon, item: threading.Thread(target=atualizar, args=(icon,), daemon=True).start()),
    pystray.MenuItem("Abrir Portal NF-e", lambda icon, item: webbrowser.open(URL)),
    pystray.MenuItem("Sair", lambda icon, item: icon.stop()),
)

icone = pystray.Icon(
    "MONITOR_SEFAZ",
    criar_icone(CORES["erro"], uf_atual),
    f"SEFAZ {uf_atual}: Carregando...",
    menu=menu,
)

icone.run(setup=ao_iniciar)