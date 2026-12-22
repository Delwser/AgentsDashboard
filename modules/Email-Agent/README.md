# Email-Agent

Lê, uma vez por dia, os últimos 100 e-mails da Caixa de entrada de cada conta Gmail por
**IMAP em modo somente leitura** (nada é marcado como lido, movido ou apagado), dá a cada um
uma nota de relevância com uma **IA local** (Ollama, `qwen2.5:3b`) e grava o resultado em
`dados\AAAA-MM-DD.json`. Os arquivos com mais de 7 dias são apagados. O resultado aparece na
aba **E-mails** do AgentsDashboard.

## Instalação (uma vez)

1. Ollama instalado e `ollama pull qwen2.5:3b`.
2. Em cada conta Gmail: ative a verificação em duas etapas e crie uma **senha de app**
   (Conta Google → Segurança → Senhas de app).
3. Ambiente:
   ```bat
   py -3.14 -m venv venv
   venv\Scripts\python -m pip install -r requirements.txt
   ```
4. Contas: na aba **E-mails** do painel, ou com `venv\Scripts\python configurar.py` → "Adicionar conta". A senha de app é testada
   e guardada no **Cofre de Credenciais do Windows** (nunca em arquivo).
5. No AgentsDashboard: o `INSTALAR.bat` da raiz já cadastra este agente e liga ele à aba
   E-mails. Depois, abra a aba E-mails e escreva o seu perfil.

## Uso

| Comando | O que faz |
|---|---|
| `python email_agent.py` | Leitura automática. Se hoje já foi lido, não faz nada. |
| `python email_agent.py --forcar` | Lê de novo agora (botão **Atualizar**). |
| `python email_agent.py --reavaliar todas` | Refaz as notas do dia sem ler o Gmail. |
| `python email_agent.py --reavaliar sem-nota` | Dá nota só aos e-mails que ainda não têm. |
| `python email_agent.py --resumo` | Lê (ou usa a leitura de hoje) e mostra na saída os destaques e o resumo da IA. Use no **Início avançado** do painel. |
| `python resumo.py --conta <apelido\|todas>` | Resumo curto (até ~10 linhas) escrito pela IA. |

E-mails já lidos no Gmail não recebem nota nem entram no resumo. Cada resumo guarda quais e-mails
cobriu, e o próximo só fala dos que ainda não foram reportados.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `accounts.json` | Apelido, e-mail e cor de cada conta (sem senha) |
| `filtros.json` | Regras de prioridade e bloqueio, nota mínima (editado pelo painel) |
| `perfil.txt` | O que importa para você (editado pelo painel) |
| `config.json` | Opcional: `modelo`, `ollama_url`, `max_emails`, `dias_retencao`, `espera_max_s` |
| `dados\AAAA-MM-DD.json` | Resultado do dia; apagado após 7 dias |

## Testes

```bat
venv\Scripts\python -m pip install -r requirements-dev.txt
venv\Scripts\python -m pytest -q
```
