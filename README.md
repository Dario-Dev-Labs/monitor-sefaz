# Monitor SEFAZ

Monitor para a bandeja do Windows 10/11 com a disponibilidade dos webservices
da SEFAZ para NF-e, nos 27 estados.

O ícone na bandeja mostra o **estado principal**, com a cor do status.
Clique nele para abrir o painel, que segue o tema claro ou escuro do Windows.

## Instalação

Abra o **PowerShell** (menu Iniciar > digite `powershell`) e cole esta linha:

```powershell
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; irm https://raw.githubusercontent.com/Dario-Dev-Labs/monitor-sefaz/main/install.ps1 | iex
```

O instalador:

1. Verifica o PowerShell.
2. Instala o Python mais recente pelo winget, ou atualiza o que já existe.
3. Baixa os arquivos para `%LOCALAPPDATA%\Monitor-SEFAZ`.
4. Instala as dependências.
5. Ativa a abertura com o Windows e inicia o monitor.

Não precisa de permissão de administrador. Para rodar de novo, cole a mesma linha.

**Desinstalar:** no painel, ⚙ > Iniciar com o Windows > Desligado. Depois apague a pasta `%LOCALAPPDATA%\Monitor-SEFAZ`.

### Para desenvolvedores (rodar pelo código-fonte)

```powershell
python -m pip install -r requirements.txt
python monitor_sefaz.pyw
```

Os arquivos precisam estar na mesma pasta: `monitor_sefaz.pyw`, `sefaz.py`,
`painel.py`, `inicializacao.py`, `config.json` e `requirements.txt`.

## Uso

| Ação | Como |
| --- | --- |
| Abrir ou fechar o painel | Clique esquerdo no ícone |
| Fechar o painel | ✕, Esc ou clique fora |
| Monitorar um estado | Toque no chip (fica colorido, com ✓) |
| Parar de monitorar | Toque de novo no chip marcado |
| Definir o estado principal | ☆ na lista de monitorados (vira ★) |
| Atualizar agora | ↻ no painel |
| Configurar o intervalo | ⚙ no painel |
| Ativar ou desativar a abertura com o Windows | ⚙ no painel > Iniciar com o Windows |
| Abrir o portal oficial | Clique direito > Abrir portal da NF-e |
| Encerrar | Clique direito > Sair |

As alterações são salvas na hora. Sempre fica pelo menos um estado monitorado.
Só é possível uma cópia aberta por vez.

## Cores

- 🟢 Online
- 🟡 Instável
- 🔴 Fora do ar ou parcialmente fora
- ⚪ Sem dados ou sem conexão

## Estrutura

| Arquivo | Função |
| --- | --- |
| `sefaz.py` | Consulta o portal e interpreta o HTML. Se a SEFAZ mudar a página, mexa só aqui. |
| `painel.py` | Janela, regiões, cores, tema do Windows e tela de configurações. |
| `inicializacao.py` | Liga ou desliga a abertura com o Windows (chave `Run` do usuário). |
| `monitor_sefaz.pyw` | Ícone da bandeja, notificações, fila de eventos e consulta periódica. |
| `config.json` | Estado principal, estados monitorados e intervalo. |
| `install.ps1` | Instalador usado pela linha de comando da seção Instalação. |

Para ajustar o visual, altere `PALETA_CLARO`, `PALETA_ESCURO`, `CORES_STATUS`
e `LARGURA` em `painel.py`. Para mudar as regiões, altere `REGIOES` no mesmo arquivo.

## Solução de problemas

- **Nada aparece:** veja `monitor.log` na pasta do programa (`%LOCALAPPDATA%\Monitor-SEFAZ`).
- **Erro sobre `tkinter`:** reinstale o Python marcando **tcl/tk and IDLE**.
- **Ícone escondido:** clique na seta `^` da bandeja e arraste o ícone para fora.
- **Painel não fecha ao clicar fora:** Esc e ✕ sempre funcionam.
- **Winget não encontrado:** instale o Python em https://www.python.org/downloads/ marcando **Add python.exe to PATH**, e rode a linha de instalação de novo.
