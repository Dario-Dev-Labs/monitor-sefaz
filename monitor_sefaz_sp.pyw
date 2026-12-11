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

CORES = {
    "verde": "#2E7D32",
    "amarelo": "#F9A825",
    "vermelho": "#C62828",
    "erro": "#616161",
}

status_anterior = None


class GovSSLAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)


def criar_icone(cor_hex):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle([(2, 2), (62, 62)], radius=14, fill=cor_hex)

    try:
        fonte = ImageFont.truetype("arialbd.ttf", 32)
    except Exception:
        fonte = ImageFont.load_default()

    bbox = draw.textbbox((0, 0), "SP", font=fonte)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    draw.text(((64 - w) / 2, (64 - h) / 2 - 4), "SP", fill="white", font=fonte)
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


def consultar_sefaz_sp():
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

        linha_sp = None
        linha_svcan = None
        for tr in soup.find_all("tr"):
            tds = tr.find_all("td")
            if not tds:
                continue
            uf = tds[0].get_text(strip=True)
            if uf == "SP":
                linha_sp = tds
            elif uf == "SVC-AN":
                linha_svcan = tds

        if not linha_sp:
            return "erro", "⚪ SEFAZ SP: Linha não encontrada"

        ok_list, inst_list, off_list = ler_estados_linha(linha_sp)
        total = len(ok_list) + len(inst_list) + len(off_list)

        # Checa contingência SVC-AN (usada por SP)
        svc_texto = "--"
        if linha_svcan:
            s_ok, s_inst, s_off = ler_estados_linha(linha_svcan)
            if s_off:
                svc_texto = "🔴 OFF"
            elif s_inst:
                svc_texto = "🟡 Instável"
            elif s_ok:
                svc_texto = "🟢 OK"

        if off_list and len(off_list) == total:
            status_geral = "vermelho"
            linha1 = f"🔴 SEFAZ SP: FORA DO AR ({total}/{total})"
            linha2 = f"Contingência SVC-AN: {svc_texto}"
        elif off_list:
            status_geral = "vermelho"
            offs = ", ".join(off_list[:2]) + ("+" if len(off_list) > 2 else "")
            linha1 = "🔴 SEFAZ SP: PARCIALMENTE OFF"
            linha2 = f"OFF: {offs} | SVC-AN: {svc_texto}"
        elif inst_list:
            status_geral = "amarelo"
            insts = ", ".join(inst_list[:2]) + ("+" if len(inst_list) > 2 else "")
            linha1 = "🟡 SEFAZ SP: INSTÁVEL"
            linha2 = f"Alerta: {insts}"
        elif ok_list:
            status_geral = "verde"
            linha1 = f"🟢 SEFAZ SP: TUDO ONLINE ({total}/{total})"
            linha2 = "Todos os serviços normais"
        else:
            status_geral = "erro"
            linha1 = "⚪ SEFAZ SP: SEM DADOS"
            linha2 = "Não foi possível ler os ícones"

        linha3 = f"SEFAZ: {hora_sefaz} | Checado: {hora_local}"
        tooltip = f"{linha1}\n{linha2}\n{linha3}"
        return status_geral, tooltip[:120]

    except Exception as e:
        print(f"Erro ao consultar SEFAZ: {type(e).__name__}: {e}")
        return "erro", f"⚪ SEFAZ SP: Erro ({type(e).__name__})"[:120]


def atualizar(icon):
    global status_anterior
    status, tooltip = consultar_sefaz_sp()
    icon.icon = criar_icone(CORES[status])
    icon.title = tooltip

    if status_anterior is not None and status != status_anterior:
        try:
            if status == "verde":
                icon.notify("Todos os serviços voltaram ao normal.", "🟢 SEFAZ SP Online!")
            elif status == "vermelho":
                icon.notify("Serviços de SP ficaram indisponíveis.", "🔴 SEFAZ SP Fora do Ar")
            elif status == "amarelo":
                icon.notify("SEFAZ SP apresentou instabilidade.", "🟡 SEFAZ SP Instável")
        except Exception:
            pass

    if status != "erro":
        status_anterior = status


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


menu = pystray.Menu(
    pystray.MenuItem("Atualizar agora", lambda icon, item: threading.Thread(target=atualizar, args=(icon,), daemon=True).start()),
    pystray.MenuItem("Abrir Portal NF-e", lambda icon, item: webbrowser.open(URL)),
    pystray.MenuItem("Sair", lambda icon, item: icon.stop()),
)

icone = pystray.Icon(
    "SEFAZ_SP",
    criar_icone(CORES["erro"]),
    "SEFAZ SP: Carregando...",
    menu=menu,
)

icone.run(setup=ao_iniciar)
