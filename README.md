# Monitor SEFAZ SP

Monitor leve para a barra de tarefas do Windows 10/11 que acompanha em tempo real a disponibilidade dos serviços de **NF-e da SEFAZ-SP** diretamente pelo [Portal da Nota Fiscal Eletrônica](https://www.nfe.fazenda.gov.br/portal/disponibilidade.aspx?versao=0.00&tipoConteudo=P2c98tUpxrI=).

## Recursos

- **Ícone dinâmico `SP`** ao lado do relógio na barra de tarefas:
  - 🟢 **Verde:** Todos os serviços online
  - 🟡 **Amarelo:** Instabilidade em algum serviço
  - 🔴 **Vermelho:** Serviços indisponíveis (parcial ou totalmente)
  - ⚪ **Cinza:** Falha de conexão ao consultar o portal
- **Resumo detalhado ao passar o mouse**, incluindo status da contingência **SVC-AN** (usada por SP) e horário da última verificação da SEFAZ.
- **Notificações do Windows** automáticas sempre que o status mudar (ex.: quando voltar ao normal).
- **Execução silenciosa** em segundo plano (`.pyw`), sem janelas de terminal abertas.
- Atualização automática a cada **2 minutos** (ou manual pelo menu do ícone).

---

## Instalação Rápida (1 comando no PowerShell)

Para baixar do GitHub, instalar as dependências, configurar a inicialização automática com o Windows e iniciar agora mesmo, abra o **PowerShell** e rode:

```powershell
irm https://raw.githubusercontent.com/Dario-Dev-Labs/monitor-sefaz-sp/main/install.ps1 | iex
```

> **Requisito:** Windows 10 ou 11 (caso não tenha o Python instalado, o instalador tenta instalar automaticamente via `winget`).

---

## Fixar o ícone visível na barra de tarefas (Windows 11)

Por padrão, o Windows 11 esconde ícones novos dentro da setinha `^`:

1. Clique na setinha **`^`** ao lado do ícone de rede/som.
2. **Clique e arraste** o ícone **`SP`** para fora da caixinha (entre a setinha `^` e o ícone de rede), **ou**:
3. Vá em **Configurações > Personalização > Barra de tarefas > Outros ícones da bandeja do sistema** e ative a chave correspondente ao `Python`.

---

## Instalação Manual (opcional)

```powershell
git clone https://github.com/Dario-Dev-Labs/monitor-sefaz-sp.git
cd monitor-sefaz-sp
pip install -r requirements.txt
pythonw monitor_sefaz_sp.pyw
```

Para iniciar junto com o Windows manualmente, aperte `Win + R`, digite `shell:startup` e crie um atalho apontando para o `pythonw.exe` passando o caminho do `monitor_sefaz_sp.pyw` como argumento.

---

## Desinstalação

1. Clique com o botão direito no ícone **`SP`** perto do relógio e clique em **Sair**.
2. Aperte `Win + R`, digite `shell:startup` e apague o atalho **Monitor SEFAZ SP**.
3. Apague a pasta `%LOCALAPPDATA%\Monitor-SEFAZ-SP`.