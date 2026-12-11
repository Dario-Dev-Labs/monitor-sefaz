# Monitor SEFAZ

Monitor para a bandeja do Windows 10/11 com a disponibilidade dos webservices
da SEFAZ para NF-e, nos 27 estados.

O ícone na bandeja mostra o **estado principal**, com a cor do status.
Clique nele para abrir o painel, que segue o tema claro ou escuro do Windows.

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
| Abrir o portal oficial | Clique direito > Abrir portal da NF-e |
| Encerrar | Clique direito > Sair |

As alterações são salvas na hora. Sempre fica pelo menos um estado monitorado.

## Cores

- 🟢 Online
- 🟡 Instável
- 🔴 Fora do ar ou parcialmente fora
- ⚪ Sem dados ou sem conexão

## Instalação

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
| `painel.py` | Janela, regiões, cores, tema do Windows e tela de configurações. |
| `monitor_sefaz.pyw` | Ícone da bandeja, notificações, fila de eventos e consulta periódica. |
| `config.json` | Estado principal, estados monitorados e intervalo. |

Para ajustar o visual, altere `PALETA_CLARO`, `PALETA_ESCURO`, `CORES_STATUS`
e `LARGURA` em `painel.py`. Para mudar as regiões, altere `REGIOES` no mesmo arquivo.

## Solução de problemas

- **Nada aparece:** veja `monitor.log` na pasta do programa.
- **Erro sobre `tkinter`:** reinstale o Python marcando **tcl/tk and IDLE**.
- **Ícone escondido:** clique na seta `^` da bandeja e arraste o ícone para fora.
- **Painel não fecha ao clicar fora:** Esc e ✕ sempre funcionam.