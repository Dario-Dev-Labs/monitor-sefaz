# Monitor SEFAZ

Monitor para a bandeja do Windows 10/11 com a disponibilidade dos webservices
da SEFAZ para **NF-e** e **CT-e** nos 27 estados, além dos **serviços gerais da SVRS**
(**NFC-e**, **MDF-e**, **BP-e**, **NF3-e** e **NFCom**).

O ícone na bandeja mostra o status do **estado principal**.
Clique nele para abrir o painel flutuante, que segue automaticamente o tema
claro ou escuro e a cor de destaque do Windows.

## Instalação

Abra o **PowerShell** (menu Iniciar > digite `powershell`) e cole esta linha:

```powershell
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; irm https://raw.githubusercontent.com/Dario-Dev-Labs/monitor-sefaz/main/install.ps1 | iex
```

O instalador:

1. Verifica o PowerShell (e atualiza/instala o PowerShell 7 se o `winget` estiver disponível).
2. Instala o Python mais recente (mínimo 3.9) pelo `winget`, ou baixa do python.org se necessário.
3. Baixa os arquivos para `%LOCALAPPDATA%\Monitor-SEFAZ` (preservando o `config.json` se já existir).
4. Instala as dependências Python.
5. Ativa a abertura com o Windows e inicia o monitor.

Não precisa de permissão de administrador. Para atualizar ou reinstalar manualmente, rode a mesma linha ou use o verificador de atualizações em **⚙** no painel.

## Desinstalação

- **Pelo painel:** clique em **⚙** > **Desinstalar o monitor**.
- **Pelo PowerShell:**

```powershell
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; irm https://raw.githubusercontent.com/Dario-Dev-Labs/monitor-sefaz/main/desinstalar.ps1 | iex
```

O desinstalador encerra o processo em execução, remove a entrada da inicialização do Windows (e atalhos antigos da pasta Inicializar) e apaga a pasta `%LOCALAPPDATA%\Monitor-SEFAZ`.

### Para desenvolvedores (rodar pelo código-fonte)

```powershell
python -m pip install -r requirements.txt
python monitor_sefaz.pyw
```

Os arquivos precisam estar na mesma pasta: `monitor_sefaz.pyw`, `sefaz.py`,
`painel.py`, `inicializacao.py`, `config.json`, `versao.json` e `requirements.txt`.

## Uso

| Ação | Como |
| --- | --- |
| Abrir ou fechar o painel | Clique esquerdo no ícone da bandeja |
| Fechar o painel | **✕**, `Esc` ou clique fora |
| Ver detalhes de NF-e, CT-e e autorizador | Passe o mouse sobre o cartão principal ou sobre um estado monitorado |
| Ver detalhes dos serviços gerais (SVRS) | Passe o mouse sobre `NFC-e`, `MDF-e`, `BP-e`, `NF3-e` ou `NFCom` |
| Monitorar ou remover um estado | Toque no chip da UF (fica colorido, com `✓`) |
| Marcar ou desmarcar por região / todos | Toque no nome da região ou no botão `Todos` |
| Definir o estado principal | **☆** na lista de monitorados (vira **★**) |
| Rolar estados monitorados | Roda do mouse ou barra lateral (aparece acima de 4 estados) |
| Atualizar agora | **↻** no painel |
| Configurar intervalo (1 a 30 min) | **⚙** no painel > **Atualizar a cada (minutos)** |
| Ativar ou desativar abertura com o Windows | **⚙** no painel > **Iniciar com o Windows** |
| Buscar atualizações no GitHub | **⚙** no painel > **Buscar atualizações** |
| Desinstalar pelo painel | **⚙** no painel > **Desinstalar o monitor** |
| Menu de contexto da bandeja | Clique direito no ícone da bandeja |

As alterações são salvas na hora. Sempre fica pelo menos um estado monitorado.

## Cores

- 🟢 Online (todos os serviços normais)
- 🟡 Instável (ao menos um serviço com alerta, nenhum fora)
- 🔴 Fora do ar ou parcialmente fora
- ⚪ Sem dados ou sem conexão

## Estrutura

| Arquivo | Função |
| --- | --- |
| `sefaz.py` | Consulta os portais da NF-e, CT-e e os 5 serviços gerais da SVRS (`NFC-e`, `MDF-e`, `BP-e`, `NF3-e`, `NFCom`), interpretando o HTML. |
| `painel.py` | Painel flutuante, cartões de status, balões de detalhes, regiões, lista com rolagem, tema do Windows, configurações, verificador de versão e desinstalação. |
| `monitor_sefaz.pyw` | Processo principal em segundo plano: ícone da bandeja, notificações e consultas periódicas. |
| `inicializacao.py` | Liga ou desliga a abertura com o Windows via Registro (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`). |
| `config.json` | Preferências do usuário (`estado_principal`, `acompanhados`, `intervalo_minutos`). |
| `versao.json` | Versão publicada e versão mínima do Python (`3.9`). |
| `requirements.txt` | Dependências Python (`requests`, `beautifulsoup4`, `pystray`, `pillow`). |
| `install.ps1` | Script de instalação e atualização via PowerShell. |
| `desinstalar.ps1` | Script de remoção completa via PowerShell. |

Para ajustar o visual, altere `PALETA_CLARO`, `PALETA_ESCURO`, `CORES_STATUS`
e `LARGURA` em `painel.py`. Para mudar as regiões, altere `REGIOES` no mesmo arquivo.

## Solução de problemas

- **Nada aparece:** veja `monitor.log` na pasta do programa (`%LOCALAPPDATA%\Monitor-SEFAZ`).
- **Erro sobre `tkinter`:** reinstale o Python marcando **tcl/tk and IDLE**.
- **Ícone escondido:** clique na seta `^` da bandeja e arraste o ícone para fora.
- **Painel não fecha ao clicar fora:** `Esc` e `✕` sempre funcionam.
- **Winget não encontrado:** instale o Python em https://www.python.org/downloads/ marcando **Add python.exe to PATH**, e rode a linha de instalação de novo.