"""Consulta a disponibilidade dos webservices da SEFAZ.

Não conhece interface. Baixa a página do Portal da NF-e e devolve um
dicionário com o estado de cada UF. Se o portal mudar o HTML, só este
arquivo precisa ser ajustado.
"""
import logging
import re
import ssl
from datetime import datetime

import requests
import urllib3
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter

logger = logging.getLogger(__name__)

URL = "https://www.nfe.fazenda.gov.br/portal/disponibilidade.aspx?versao=0.00&tipoConteudo=P2c98tUpxrI="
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

# UFs com autorizador próprio. As demais usam SVRS, exceto MA (SVAN).
AUTORIZADOR_PROPRIO = {"AM", "BA", "GO", "MG", "MS", "MT", "PE", "PR", "RS", "SP"}
# UFs cuja contingência é SVC-RS. As demais usam SVC-AN.
USA_SVC_RS = {"AM", "BA", "GO", "MA", "MS", "MT", "PE", "PR"}
AUTORIZADORES_VIRTUAIS = {"SVRS", "SVAN", "SVC-AN", "SVC-RS"}

# Ordem das colunas de serviços na tabela do portal, depois da coluna "Autorizador".
# A coluna "Tempo Médio" não tem semáforo, então não aparece na lista de serviços monitorados.
SERVICOS = ["Autorização", "Retorno", "Inutilização", "Protocolo",
            "Status", "Tempo", "Cadastro", "Evento"]


class _AdaptadorSSLLegado(HTTPAdapter):
    """Usado só quando a verificação normal falha, por certificado mal
    configurado no portal. Aplica-se apenas à URL fixa deste módulo."""

    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)


def obter_autorizador(uf):
    if uf in AUTORIZADOR_PROPRIO:
        return uf
    if uf == "MA":
        return "SVAN"
    return "SVRS"


def obter_contingencia(uf):
    return "SVC-RS" if uf in USA_SVC_RS else "SVC-AN"


def _baixar_html():
    try:
        resp = requests.get(URL, headers=CABECALHOS, timeout=TIMEOUT)
        resp.raise_for_status()
        return resp.text
    except requests.exceptions.SSLError:
        logger.info("Certificado do portal recusado; usando modo de compatibilidade.")
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        sessao = requests.Session()
        sessao.mount("https://", _AdaptadorSSLLegado())
        resp = sessao.get(URL, headers=CABECALHOS, timeout=TIMEOUT, verify=False)
        resp.raise_for_status()
        return resp.text


def _ler_servicos(tds):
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
        nome = SERVICOS[indice] if indice < len(SERVICOS) else f"Serviço {indice + 1}"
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


def _ler_tabela(soup):
    """Devolve {nome_da_linha: {'ok', 'instavel', 'fora', 'detalhe'}}."""
    tabela = {}
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        nome = tds[0].get_text(strip=True)
        if nome in AUTORIZADOR_PROPRIO or nome in AUTORIZADORES_VIRTUAIS:
            tabela[nome] = _ler_servicos(tds)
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


def _info_base(uf, hora, tabela):
    contingencia = obter_contingencia(uf)
    return {
        "uf": uf,
        "nome": ESTADOS[uf],
        "autorizador": obter_autorizador(uf),
        "contingencia": contingencia,
        "contingencia_texto": _texto_contingencia(tabela.get(contingencia)),
        "hora": hora,
        "detalhe": [],
        "ok_count": 0,
        "total": 0,
    }


def _preencher(info, status, rotulo, resumo):
    return {**info, "status": status, "rotulo": rotulo, "resumo": resumo}


def _calcular_uf(uf, tabela, hora):
    autorizador = obter_autorizador(uf)
    linha = tabela.get(autorizador, {"ok": [], "instavel": [], "fora": [], "detalhe": []})
    ok, instavel, fora = linha["ok"], linha["instavel"], linha["fora"]
    total = len(ok) + len(instavel) + len(fora)

    info = _info_base(uf, hora, tabela)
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


def consultar():
    """Consulta o portal e devolve o estado de todas as UFs.

    Sempre devolve a mesma estrutura, mesmo em caso de falha, para a
    interface não precisar tratar erro de forma diferente.
    """
    agora = datetime.now()
    try:
        soup = BeautifulSoup(_baixar_html(), "html.parser")
        hora = _hora_sefaz(soup)
        tabela = _ler_tabela(soup)
        ufs = {uf: _calcular_uf(uf, tabela, hora) for uf in ESTADOS}
        return {"ok": True, "erro": None, "hora_sefaz": hora,
                "consultado_em": agora, "ufs": ufs}
    except Exception as erro:
        logger.exception("Falha ao consultar o portal da SEFAZ")
        ufs = {
            uf: _preencher(_info_base(uf, "--:--", {}), "cinza", "Sem conexão",
                           "Não foi possível consultar o portal.")
            for uf in ESTADOS
        }
        return {"ok": False, "erro": type(erro).__name__, "hora_sefaz": "--:--",
                "consultado_em": agora, "ufs": ufs}