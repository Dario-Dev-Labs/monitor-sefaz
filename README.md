# Monitor SEFAZ

Monitor leve para a barra de tarefas do Windows 10/11 que acompanha em tempo real a disponibilidade dos serviços de **NF-e da SEFAZ** (todos os **27 estados brasileiros**) diretamente pelo [Portal da Nota Fiscal Eletrônica](https://www.nfe.fazenda.gov.br/portal/disponibilidade.aspx?versao=0.00&tipoConteudo=P2c98tUpxrI=).

## Recursos

- **Suporte a todos os 27 estados (AC ao TO):** clique no ícone para escolher qual UF deseja monitorar. A escolha fica salva para as próximas inicializações.
- **Mapeamento automático de autorizadores e contingências:** identifica automaticamente estados com autorizador próprio (`SP`, `MG`, `PR`, `RS`, `BA`, `GO`, `AM`, `MS`, `MT`, `PE`), estados atendidos por **SVRS** ou **SVAN**, além da respectiva contingência (**SVC-AN** ou **SVC-RS**).
- **Ícone dinâmico com a sigla da UF** ao lado do relógio:
  - 🟢 **Verde:** Todos os serviços online
  - 🟡 **Amarelo:** Instabilidade em algum serviço
  - 🔴 **Vermelho:** Serviços indisponíveis (parcial ou totalmente)
  - ⚪ **Cinza:** Falha de conexão ao consultar o portal
- **Resumo detalhado ao passar o mouse**, incluindo status da contingência e horário da última verificação da SEFAZ.
- **Notificações do Windows** automáticas sempre que o status mudar (ex.: quando voltar ao normal).
- **Execução silenciosa** em segundo plano (`.pyw`), sem janelas de terminal abertas.

---

## Instalação Rápida (1 comando no PowerShell)

Para baixar do GitHub, instalar as dependências, configurar a inicialização automática com o Windows e iniciar agora mesmo, abra o **PowerShell** e rode:

```powershell
irm https://raw.githubusercontent.com/Dario-Dev-Labs/monitor-sefaz/main/install.ps1 | iex
```

> **Requisito:** Windows 10 ou 11 (caso não tenha o Python instalado, o instalador tenta instalar automaticamente via `winget`).

---

## Como usar

1. **Trocar de estado:** dê um clique com o botão esquerdo no ícone perto do relógio (ou clique com o botão direito > **Trocar Estado (UF)...**) e escolha a UF desejada.
2. **Fixar visível na barra (Windows 11):** caso o ícone fique escondido na setinha **`^`**, clique nela, **arraste o ícone** para o espaço entre o `^` e o ícone de rede (ou ative em *Configurações > Personalização > Barra de tarefas > Outros ícones da bandeja do sistema*).

---

## Instalação Manual (opcional)

```powershell
git clone https://github.com/Dario-Dev-Labs/monitor-sefaz.git
cd monitor-sefaz
pip install -r requirements.txt
pythonw monitor_sefaz.pyw
```

Para iniciar junto com o Windows manualmente, aperte `Win + R`, digite `shell:startup` e crie um atalho apontando para o `pythonw.exe` passando o caminho do `monitor_sefaz.pyw` como argumento.

---

## Desinstalação

1. Clique com o botão direito no ícone perto do relógio e clique em **Sair**.
2. Aperte `Win + R`, digite `shell:startup` e apague o atalho **Monitor SEFAZ**.
3. Apague a pasta `%LOCALAPPDATA%\Monitor-SEFAZ`.