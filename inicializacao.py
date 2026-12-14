"""Iniciar o Monitor SEFAZ junto com o Windows.

Usa a chave Run do registro do usuário (HKCU). Ela é a mesma que aparece em
Configurações > Aplicativos > Inicializar e no Gerenciador de Tarefas.
Não exige administrador.
"""
import logging
import os
import sys
import winreg

logger = logging.getLogger(__name__)

CHAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NOME_VALOR = "MonitorSEFAZ"
PASTA = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(PASTA, "monitor_sefaz.pyw")


def _caminho_pythonw():
    """Prefere pythonw.exe (sem janela de console) ao lado do python.exe atual."""
    exe = sys.executable
    pasta, nome = os.path.split(exe)
    if nome.lower() == "python.exe":
        candidato = os.path.join(pasta, "pythonw.exe")
        if os.path.exists(candidato):
            return candidato
    return exe


def comando_inicializacao():
    return f'"{_caminho_pythonw()}" "{SCRIPT}"'


def esta_ativada():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_RUN) as chave:
            valor, _ = winreg.QueryValueEx(chave, NOME_VALOR)
            return bool(valor)
    except OSError:
        return False


def ativar():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_RUN, 0,
                            winreg.KEY_SET_VALUE) as chave:
            winreg.SetValueEx(chave, NOME_VALOR, 0, winreg.REG_SZ,
                              comando_inicializacao())
        return True
    except OSError:
        logger.exception("Falha ao ativar a inicialização com o Windows")
        return False


def desativar():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_RUN, 0,
                            winreg.KEY_SET_VALUE) as chave:
            winreg.DeleteValue(chave, NOME_VALOR)
        return True
    except FileNotFoundError:
        return True  # já estava desativada
    except OSError:
        logger.exception("Falha ao desativar a inicialização com o Windows")
        return False
