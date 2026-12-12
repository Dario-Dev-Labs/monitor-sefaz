# Monitor SEFAZ

Monitor de disponibilidade dos webservices da SEFAZ para NF-e nos 27 estados.
Há suporte ao Windows 10/11 e uma versão compatível com Ubuntu 24.04 e GNOME.

O ícone na bandeja mostra o **estado principal**, com a cor do status. No
Ubuntu/GNOME, use o menu do ícone e escolha **Abrir painel**. O painel acompanha
o esquema claro ou escuro do GNOME.

## Uso

| Ação | Como |
| --- | --- |
| Abrir ou fechar o painel | Windows: clique esquerdo no ícone. GNOME: menu do ícone > Abrir painel |
| Fechar o painel | ✕, Esc ou clique fora |
| Monitorar um estado | Toque no chip (fica colorido, com ✓) |
| Parar de monitorar | Toque de novo no chip marcado |
| Definir o estado principal | ☆ na lista de monitorados (vira ★) |
| Atualizar agora | ↻ no painel |
| Configurar o intervalo | ⚙ no painel |
| Abrir o portal oficial | Clique direito > Abrir portal da NF-e |
| Encerrar | Clique direito > Sair |

As alterações são salvas na hora. Sempre fica pelo menos um estado monitorado.

## Cores

- 🟢 Online
- 🟡 Instável
- 🔴 Fora do ar ou parcialmente fora
- ⚪ Sem dados ou sem conexão

## Instalação no Ubuntu 24.04 (GNOME)

Na pasta do projeto, rode:

```bash
chmod +x install-ubuntu.sh
./install-ubuntu.sh
```

O instalador adiciona os pacotes do sistema, cria `.venv`, instala as
dependências Python e configura a inicialização automática na próxima sessão.
Para iniciar imediatamente:

```bash
.venv/bin/python monitor_sefaz.pyw
```

O ícone usa o protocolo AppIndicator. Se ele não aparecer, confira em
**Extensões** se a extensão **Ubuntu AppIndicators** está habilitada. O painel
pode ser aberto pelo menu de contexto do ícone.

## Instalação no Windows

Pelo código deste projeto, rode a partir da pasta:

```powershell
python -m pip install -r requirements.txt
python monitor_sefaz.pyw
```

Os arquivos são `monitor_sefaz.pyw`, `sefaz.py`, `painel.py`, `config.json` e
`requirements.txt`. Eles precisam estar na mesma pasta.

## Estrutura

| Arquivo | Função |
| --- | --- |
| `sefaz.py` | Consulta o portal e interpreta o HTML. Se a SEFAZ mudar a página, mexa só aqui. |
| `painel.py` | Janela, regiões, cores, tema do sistema e tela de configurações. |
| `monitor_sefaz.pyw` | Ícone da bandeja, notificações, fila de eventos e consulta periódica. |
| `config.json` | Estado principal, estados monitorados e intervalo. |
| `install-ubuntu.sh` | Dependências e inicialização automática no Ubuntu 24.04. |

Para ajustar o visual, altere `PALETA_CLARO`, `PALETA_ESCURO`, `CORES_STATUS`
e `LARGURA` em `painel.py`. Para mudar as regiões, altere `REGIOES` no mesmo arquivo.

## Solução de problemas

- **Nada aparece:** veja `monitor.log` na pasta do programa.
- **Erro sobre `tkinter`:** reinstale o Python marcando **tcl/tk and IDLE**.
- **Ícone não aparece no GNOME:** confira se Ubuntu AppIndicators está habilitada em Extensões.
- **Painel não fecha ao clicar fora:** Esc e ✕ sempre funcionam.
