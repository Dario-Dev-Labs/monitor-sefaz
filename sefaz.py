"""Consulta a disponibilidade dos webservices da SEFAZ (NF-e e CT-e).

Não conhece interface. Baixa a página do Portal da NF-e ou do CT-e e devolve
um dicionário com o estado de cada UF. Se o portal mudar o HTML, só este
arquivo precisa ser ajustado.
"""
import logging
import re
import ssl
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urlparse

import requests
import urllib3
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter

logger = logging.getLogger(__name__)

URL_NFE = "https://www.nfe.fazenda.gov.br/portal/disponibilidade.aspx?versao=0.00&tipoConteudo=P2c98tUpxrI="
# Confirmar o endereço completo na barra do navegador.
URL_CTE = "https://www.cte.fazenda.gov.br/portal/disponibilidade.aspx"
HOSTS_COMPATIVEIS = {"www.nfe.fazenda.gov.br", "www.cte.fazenda.gov.br"}
# Portal da SVRS: só conexão normal, sem o modo de compatibilidade.
HOSTS_SVRS = {"dfe-portal.svrs.rs.gov.br"}
TIMEOUT = 15
CABECALHOS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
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

# ----- NF-e -----
# UFs com autorizador próprio. As demais usam SVRS, exceto MA (SVAN).
AUTORIZADOR_PROPRIO_NFE = {"AM", "BA", "GO", "MG", "MS", "MT", "PE", "PR", "RS", "SP"}
# UFs cuja contingência é SVC-RS. As demais usam SVC-AN.
USA_SVC_RS = {"AM", "BA", "GO", "MA", "MS", "MT", "PE", "PR"}
SERVICOS_NFE = ["Autorização", "Retorno", "Inutilização", "Protocolo",
                "Status", "Tempo", "Cadastro", "Evento"]
LINHAS_NFE = AUTORIZADOR_PROPRIO_NFE | {"SVRS", "SVAN", "SVC-AN", "SVC-RS"}

# ----- CT-e -----
# UFs com autorizador próprio. Das demais, AP, PE e RR usam SVSP e as outras usam SVRS.
AUTORIZADOR_PROPRIO_CTE = {"MT", "MS", "MG", "PR", "RS", "SP"}
UFS_SVSP_CTE = {"AP", "PE", "RR"}
SERVICOS_CTE = ["Recepção Sinc", "Status Serviço", "Recepção CT-e OS",
                "Recepção GTVE", "Recepção Evento", "Consulta Cadastro"]
LINHAS_CTE = AUTORIZADOR_PROPRIO_CTE | {"SVRS", "SVSP"}

# ----- Serviços gerais (SVRS) -----
# Não dependem do estado: aparecem só no cartão principal do painel.
# "bloco" escolhe a tabela quando a página tem mais de uma (NFC-e: SEFAZ-RS e SVRS).
_SVRS = "https://dfe-portal.svrs.rs.gov.br"
SERVICOS_GERAIS = {
    "nfce": {"nome": "NFC-e", "url": f"{_SVRS}/Nfce/Disponibilidade",
             "bloco": "SEFAZ Virtual do RS"},
    "mdfe": {"nome": "MDF-e", "url": f"{_SVRS}/Mdfe/Disponibilidade", "bloco": None},
    "bpe": {"nome": "BP-e", "url": f"{_SVRS}/Bpe/Disponibilidade", "bloco": None},
    "nf3e": {"nome": "NF3-e", "url": f"{_SVRS}/Nf3e/Disponibilidade", "bloco": None},
    "nfcom": {"nome": "NFCom", "url": f"{_SVRS}/Nfcom/Disponibilidade", "bloco": None},
}


class _AdaptadorSSLLegado(HTTPAdapter):
    """Usado só quando a verificação normal falha por certificado mal
    configurado no portal. Só é aplicado às URLs de HOSTS_COMPATIVEIS."""

    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)


def obter_autorizador_nfe(uf):
    if uf in AUTORIZADOR_PROPRIO_NFE:
        return uf
    if uf == "MA":
        return "SVAN"
    return "SVRS"


def obter_contingencia(uf):
    return "SVC-RS" if uf in USA_SVC_RS else "SVC-AN"


def obter_autorizador_cte(uf):
    if uf in AUTORIZADOR_PROPRIO_CTE:
        return uf
    if uf in UFS_SVSP_CTE:
        return "SVSP"
    return "SVRS"


DOCUMENTOS = {
    "nfe": {
        "nome": "NF-e",
        "url": URL_NFE,
        "servicos": SERVICOS_NFE,
        "linhas": LINHAS_NFE,
        "autorizador": obter_autorizador_nfe,
    },
    "cte": {
        "nome": "CT-e",
        "url": URL_CTE,
        "servicos": SERVICOS_CTE,
        "linhas": LINHAS_CTE,
        "autorizador": obter_autorizador_cte,
    },
}


def _baixar_html(url):
    host = urlparse(url).hostname
    if host not in HOSTS_COMPATIVEIS and host not in HOSTS_SVRS:
        raise ValueError(f"Host não permitido: {url}")
    try:
        resp = requests.get(url, headers=CABECALHOS, timeout=TIMEOUT)
        resp.raise_for_status()
        return resp.text
    except requests.exceptions.SSLError:
        if host not in HOSTS_COMPATIVEIS:
            raise  # o modo de compatibilidade só vale para os portais da NF-e e do CT-e
        logger.info("Certificado do portal recusado; usando modo de compatibilidade.")
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        sessao = requests.Session()
        sessao.mount("https://", _AdaptadorSSLLegado())
        resp = sessao.get(url, headers=CABECALHOS, timeout=TIMEOUT, verify=False)
        resp.raise_for_status()
        return resp.text


def _ler_servicos(tds, servicos):
    """Lê os semáforos de uma linha da tabela do portal.

    Devolve as listas por estado e também 'detalhe': uma lista de
    (nome_do_serviço, estado) na ordem em que aparecem no portal.
    """
    grupos = {"ok": [], "instavel": [], "fora": []}
    detalhe = []
    for indice, td in enumerate(tds[1:]):
        img = td.find("img")
        if not img:
            continue
        info = " ".join([img.get("src", ""), img.get("alt", ""), img.get("title", "")]).lower()
        nome = servicos[indice] if indice < len(servicos) else f"Serviço {indice + 1}"
        if "vermelh" in info:
            estado = "fora"
        elif "amarel" in info:
            estado = "instavel"
        elif "verd" in info:
            estado = "ok"
        else:
            continue
        grupos[estado].append(nome)
        detalhe.append((nome, estado))
    grupos["detalhe"] = detalhe
    return grupos


def _ler_tabela(soup, doc):
    """Devolve {nome_da_linha: {'ok', 'instavel', 'fora', 'detalhe'}}."""
    tabela = {}
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        nome = tds[0].get_text(strip=True)
        if nome in doc["linhas"]:
            tabela[nome] = _ler_servicos(tds, doc["servicos"])
    return tabela


def _hora_sefaz(soup):
    texto = soup.get_text(" ", strip=True)
    achado = re.search(r"Última Verificação:\s*\d{2}/\d{2}/\d{4}\s+(\d{2}:\d{2})", texto)
    return achado.group(1) if achado else "--:--"


def _texto_contingencia(linha):
    if not linha:
        return "--"
    if linha["fora"]:
        return "Fora"
    if linha["instavel"]:
        return "Instável"
    if linha["ok"]:
        return "OK"
    return "--"


def _info_base(uf, documento, hora, tabela):
    doc = DOCUMENTOS[documento]
    info = {
        "uf": uf,
        "nome": ESTADOS[uf],
        "documento": documento,
        "autorizador": doc["autorizador"](uf),
        "hora": hora,
        "detalhe": [],
        "ok_count": 0,
        "total": 0,
    }
    if documento == "nfe":
        contingencia = obter_contingencia(uf)
        info["contingencia"] = contingencia
        info["contingencia_texto"] = _texto_contingencia(tabela.get(contingencia))
    return info


def _preencher(info, status, rotulo, resumo):
    return {**info, "status": status, "rotulo": rotulo, "resumo": resumo}


def _calcular_uf(uf, documento, tabela, hora):
    doc = DOCUMENTOS[documento]
    autorizador = doc["autorizador"](uf)
    linha = tabela.get(autorizador, {"ok": [], "instavel": [], "fora": [], "detalhe": []})
    ok, instavel, fora = linha["ok"], linha["instavel"], linha["fora"]
    total = len(ok) + len(instavel) + len(fora)

    info = _info_base(uf, documento, hora, tabela)
    info["detalhe"] = linha["detalhe"]
    info["ok_count"] = len(ok)
    info["total"] = total

    if total == 0:
        return _preencher(info, "cinza", "Sem dados",
                          f"Não foi possível ler {autorizador} na página.")
    if fora and len(fora) == total:
        return _preencher(info, "vermelho", "Fora do ar",
                          f"0 de {total} serviços disponíveis.")
    if fora:
        disponiveis = len(ok) + len(instavel)
        return _preencher(info, "vermelho", "Parcialmente fora",
                          f"{disponiveis} de {total} disponíveis. Fora: " + ", ".join(fora))
    if instavel:
        return _preencher(info, "amarelo", "Instável",
                          f"{len(ok)} de {total} normais. Alerta: " + ", ".join(instavel))
    return _preencher(info, "verde", "Online",
                      f"{total} de {total} serviços normais.")


def consultar(documento="nfe"):
    """Consulta o portal do documento ('nfe' ou 'cte') e devolve o estado das UFs.

    Sempre devolve a mesma estrutura, mesmo em caso de falha, para a
    interface não precisar tratar erro de forma diferente.
    """
    doc = DOCUMENTOS[documento]
    agora = datetime.now()
    try:
        soup = BeautifulSoup(_baixar_html(doc["url"]), "html.parser")
        hora = _hora_sefaz(soup)
        tabela = _ler_tabela(soup, doc)
        ufs = {uf: _calcular_uf(uf, documento, tabela, hora) for uf in ESTADOS}
        return {"documento": documento, "ok": True, "erro": None, "hora_sefaz": hora,
                "consultado_em": agora, "ufs": ufs}
    except Exception as erro:
        logger.exception("Falha ao consultar o portal da %s", doc["nome"])
        ufs = {
            uf: _preencher(_info_base(uf, documento, "--:--", {}), "cinza", "Sem conexão",
                           "Não foi possível consultar o portal.")
            for uf in ESTADOS
        }
        return {"documento": documento, "ok": False, "erro": type(erro).__name__,
                "hora_sefaz": "--:--", "consultado_em": agora, "ufs": ufs}


# ---------- serviços gerais (SVRS) ----------

def _limpar_nome_ws(nome):
    nome = re.sub(r"^WS\s+", "", nome.strip())
    return re.sub(r"\s*\(URL\)", "", nome).strip()


def _classificar_ws(celula_icone, texto):
    """'ok', 'instavel' ou 'fora' para uma linha do portal da SVRS."""
    texto = texto.lower()
    if "status normal" in texto:
        return "ok"
    marcas = texto + " " + str(celula_icone).lower()
    if any(m in marcas for m in ("indispon", "paralis", "fora", "vermelh", "danger")):
        return "fora"
    return "instavel"


def _ler_ws_svrs(soup, bloco):
    """Lê as linhas 'WS ...' da página de disponibilidade da SVRS.

    Devolve (detalhe, horas): detalhe é uma lista de (nome, estado).
    Linhas de homologação (HMLE) são ignoradas.
    """
    linhas = []
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        partes = [p for p in tds[1].get_text("\n", strip=True).split("\n") if p]
        if len(partes) < 2 or not partes[0].upper().startswith("WS"):
            continue
        if "HMLE" in partes[0].upper():
            continue
        cabecalho = tr.find_previous("h4")
        nome_bloco = cabecalho.get_text(strip=True) if cabecalho else ""
        linhas.append((nome_bloco, tds[0], partes[0], " ".join(partes[1:])))

    if bloco:
        do_bloco = [l for l in linhas if l[0] == bloco]
        if do_bloco:
            linhas = do_bloco
        elif linhas:
            logger.warning("Bloco '%s' não encontrado; usando todas as linhas da página.", bloco)

    detalhe, horas = [], []
    for _, icone, nome, texto in linhas:
        estado = _classificar_ws(icone, texto)
        if estado != "ok":
            logger.warning("Serviço fora do normal na SVRS: %s | %s", nome, texto)
        detalhe.append((_limpar_nome_ws(nome), estado))
        achado = re.search(r"(\d{2}:\d{2})", texto)
        if achado:
            horas.append(achado.group(1))
    return detalhe, horas


def _resumir_geral(chave, detalhe, horas):
    nome = SERVICOS_GERAIS[chave]["nome"]
    ok = [n for n, e in detalhe if e == "ok"]
    instavel = [n for n, e in detalhe if e == "instavel"]
    fora = [n for n, e in detalhe if e == "fora"]
    total = len(detalhe)
    info = {"chave": chave, "nome": nome, "detalhe": detalhe, "ok_count": len(ok),
            "total": total, "hora": max(horas) if horas else "--:--", "ok": True}
    if total == 0:
        return _preencher(info, "cinza", "Sem dados", f"Não foi possível ler o {nome} na página.")
    if len(fora) == total:
        return _preencher(info, "vermelho", "Fora do ar", f"0 de {total} serviços disponíveis.")
    if fora:
        return _preencher(info, "vermelho", "Parcialmente fora",
                          f"{total - len(fora)} de {total} disponíveis. Fora: " + ", ".join(fora))
    if instavel:
        return _preencher(info, "amarelo", "Instável",
                          f"{len(ok)} de {total} normais. Alerta: " + ", ".join(instavel))
    return _preencher(info, "verde", "Online", f"{total} de {total} serviços normais.")


def _consultar_um_geral(chave):
    servico = SERVICOS_GERAIS[chave]
    try:
        soup = BeautifulSoup(_baixar_html(servico["url"]), "html.parser")
        detalhe, horas = _ler_ws_svrs(soup, servico["bloco"])
        return _resumir_geral(chave, detalhe, horas)
    except Exception:
        logger.exception("Falha ao consultar o portal da %s", servico["nome"])
        info = {"chave": chave, "nome": servico["nome"], "detalhe": [], "ok_count": 0,
                "total": 0, "hora": "--:--", "ok": False}
        return _preencher(info, "cinza", "Sem conexão", "Não foi possível consultar o portal.")


def consultar_gerais():
    """Consulta os serviços gerais da SVRS e devolve {chave: info}.

    Cada serviço é independente: se um portal falhar, só ele fica cinza.
    """
    chaves = list(SERVICOS_GERAIS)
    with ThreadPoolExecutor(max_workers=len(chaves)) as pool:
        return dict(zip(chaves, pool.map(_consultar_um_geral, chaves)))
