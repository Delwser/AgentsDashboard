# Agents Dashboard

Painel web local para Windows que cadastra, inicia, para e monitora agentes Python
(scripts `.py`), com terminal embutido, comandos salvos, tarefas e uma aba de **E-mails**
alimentada pelo módulo [Email-Agent](modules/Email-Agent), que lê suas contas Gmail e
dá uma nota de relevância a cada e-mail com uma IA que roda no seu próprio PC (Ollama).

Tudo roda em **http://localhost:51555** e só aceita conexões da própria máquina.

---

## Requisitos

- **Windows 10 ou 11**
- **Python 3.14** (o instalador oferece instalar pelo `winget` se faltar)
- **Ollama** com o modelo `qwen2.5:3b` (~2 GB), só para a aba E-mails. O instalador também
  oferece instalar.
- Para ler o Gmail: verificação em duas etapas ligada e uma **senha de app** por conta
  (Conta Google → Segurança → Senhas de app).

---

## Instalação

### 1. Baixar

Com Git:

```powershell
git clone https://github.com/Delwser/AgentsDashboard.git
cd AgentsDashboard
```

Sem Git: no GitHub, clique em **Code → Download ZIP** e descompacte numa pasta sua
(por exemplo `C:\Projetos\AgentsDashboard`).

### 2. Rodar o instalador

Dê dois cliques em **`INSTALAR.bat`** (ou rode `.\INSTALAR.bat` no PowerShell). Ele:

1. Confere o Python 3.14 (e oferece instalar pelo `winget` se faltar).
2. Cria o ambiente do painel (`venv\`) e instala as dependências.
3. Cria o ambiente do Email-Agent (`modules\Email-Agent\venv\`).
4. Confere o Ollama e oferece baixar o modelo `qwen2.5:3b`.
5. Cadastra o Email-Agent no painel e liga ele à aba E-mails.
6. Abre a configuração das contas Gmail (opcional: dá para fazer depois).
7. Pergunta se o painel deve iniciar junto com o Windows e cria o atalho
   **Agents Dashboard** na área de trabalho.
8. Abre o painel no navegador.

Rodar o `INSTALAR.bat` de novo conserta a instalação sem apagar nada.

### 3. Configurar as contas Gmail (se pulou no passo 6)

```powershell
cd modules\Email-Agent
venv\Scripts\python configurar.py
```

Escolha **Adicionar conta**, informe o e-mail e a senha de app. A senha é testada e guardada
no **Cofre de Credenciais do Windows**: nunca fica em arquivo.

### 4. Primeiro uso

Abra a aba **E-mails**, escreva no **Perfil** o que importa para você (ex.: "cobranças,
prazos, faculdade; newsletters não") e clique em **Atualizar**.

---

## Uso no dia a dia

| Arquivo | O que faz |
|---|---|
| `abrir.bat` | Abre o painel (liga antes, se estiver desligado). É o que o atalho usa. |
| `start.bat` | Liga o painel e abre o navegador. |
| `stop.bat` | Desliga o painel. Os agentes que estiverem rodando continuam. |
| `instalar_tarefa.bat` | (Como administrador) Liga o painel sozinho 1 minuto após o logon. |
| `remover_tarefa.bat` | Desfaz o item acima. |

Agentes com **"Iniciar junto com o painel"** ligado iniciam sozinhos sempre que o painel sobe.
O botão **Início avançado** roda o script com outros parâmetros salvos no agente
(ex.: `--resumo`).

### Aba E-mails

- Seções **Prioridade**, **Mais relevantes** (nota ≥ limite), **Outros**, **Já lidos** e
  **Bloqueados**.
- **Filtros** de prioridade e bloqueio por remetente (`ana@x.com` ou `@dominio.com`) ou
  palavra, para todas as contas ou uma só.
- **Perfil**: diz à IA o que importa. **Reavaliar notas** refaz as notas sem ler o Gmail.
- **Resumo**: a IA escreve uma frase para cada e-mail importante, mostrada em cards enquanto
  é escrita, com link para abrir cada um no Gmail.

O Email-Agent lê o Gmail por IMAP em **modo somente leitura**: nada é marcado como lido,
movido ou apagado. Detalhes em [modules/Email-Agent/README.md](modules/Email-Agent/README.md).

### Aba Escritório

Cada agente é um bonequinho num escritório em pixel art.

- **Rodando:** senta na mesa e digita; o balão mostra a última linha útil do log.
- **Parado:** passeia, toma café, senta no sofá; o balão diz há quanto tempo terminou.
- **Com erro:** fica na mesa com o notebook soltando fumaça; o balão mostra o erro.
- Clique no boneco (ou no balão) para iniciar, parar, ver o log ou **Personalizar**: pele, cabelo,
  roupa, óculos, chapéu, acessório e cores, com o botão **Randomizar**.

### Google Agenda (opcional)

A aba Tarefas pode enviar as tarefas com data para uma agenda própria no Google Agenda.
Passo a passo em [docs/google-agenda.md](docs/google-agenda.md).

---

## Seus dados ficam só no seu PC

Nenhum destes arquivos vai para o Git (estão no `.gitignore`), e são criados na primeira vez
que você usa o painel:

| Arquivo | Conteúdo |
|---|---|
| `backend/agents.json`, `tasks.json`, `commands.json`, `email.json` | Agentes, tarefas, comandos e ligação da aba E-mails |
| `backend/google_client.json`, `google_token.json` | Credencial e login do Google Agenda |
| `backend/office.json` | Visual dos bonecos da aba Escritório |
| `logs/` | Saída dos agentes |
| `modules/Email-Agent/accounts.json` | Apelido, e-mail e cor de cada conta (sem senha) |
| `modules/Email-Agent/filtros.json`, `perfil.txt` | Seus filtros e seu perfil |
| `modules/Email-Agent/dados/` | Resultado de cada dia (apagado após 7 dias) |

As senhas de app ficam no Cofre de Credenciais do Windows.

---

## Funcionalidades

| Recurso | Descrição |
|---|---|
| Visão geral | Cards de todos os agentes com status, CPU, memória, tempo ativo e gráfico de CPU |
| Cadastro | Navegue até a pasta (ou cole o caminho), escolha o `.py`, defina argumentos |
| Iniciar / Parar / Reiniciar | Por agente, ou **Iniciar todos / Parar todos** |
| Status ao vivo | Atualização a cada 2 s via WebSocket, sem recarregar a página |
| Erro x parado | Se o script cai sozinho com erro, o agente fica como **Erro** com o código de saída |
| Reinício automático | Opcional: reinicia ao cair, até 5 vezes seguidas, com espera crescente |
| Log ao vivo | Saída do agente em tempo real, com filtro, cores para erro/aviso, copiar e baixar |
| Venv por agente | Usa o venv que estiver dentro da pasta do agente; se não houver (ou estiver quebrado), usa o Python do painel e avisa no log |
| Busca e filtros | Busca por nome/script e filtro por status na barra lateral (atalho: `/`) |

### Como o agente é executado

- Pasta de trabalho: a pasta do agente.
- Python: o primeiro venv válido dentro da pasta (`venv`, `.venv`, `env` ou qualquer
  subpasta com `pyvenv.cfg`). Um venv copiado de outra máquina, cujo Python base não
  existe mais, é ignorado.
- A saída (stdout + stderr) vai para `logs/<id>.log`. A execução anterior fica em
  `logs/<id>.prev.log`.
- Se o painel for fechado, os agentes **continuam rodando**. Ao abrir de novo, o painel
  os reconhece pelo PID e volta a monitorá-los.
- Parar encerra o agente e todos os subprocessos dele.

---

## Terminal

Aba **Terminal** no topo do painel: shells de verdade (PowerShell, Prompt de Comando,
Git Bash e Python) rodando dentro do navegador, com cores, `input()`, Ctrl+C e programas
interativos.

- **Abas:** vários terminais ao mesmo tempo. Duplo clique renomeia, clique do meio fecha.
- **Continuam abertos:** sair da tela ou recarregar a página não fecha os terminais; ao voltar,
  a saída recente reaparece. Eles fecham quando você clica no ✕ ou quando o painel é encerrado.
- **Na pasta de um agente:** no menu *Novo terminal* ou na página do agente (botão
  **Terminal**). O terminal abre na pasta do agente com o mesmo Python que o painel usa
  para ele (o venv do agente, se houver), então `python` e `pip` já apontam para o lugar certo.
- **Rodar no terminal** (▶ na página do agente): digita `python <script> <argumentos>` num
  terminal novo. Use para scripts que pedem entrada do usuário.
- **Atalhos:** Ctrl+C interrompe (ou copia, se houver texto selecionado), Ctrl+V cola,
  botão direito copia a seleção ou cola.

### Comandos salvos

Painel **Comandos** à direita do terminal (botão *Comandos* mostra/oculta). Guarde os
comandos que você usa sempre e rode com um clique:

- **Rodar** abre um terminal novo, com o nome do comando, e executa.
- **Aqui** digita o comando no terminal que está aberto.
- **Parâmetros:** escreva `{{nome}}` ou `{{nome:padrão}}` no comando. Antes de rodar, o
  painel pede os valores e mostra como vai ficar. Ele também lembra os últimos valores usados.
  Exemplo: `python scan.py -u {{url}} -p {{portas:80,443}}`.
- **Várias linhas** rodam uma após a outra.
- **Rodar como agente:** escolha um agente e o comando roda na pasta dele, com o Python dele.
- Os comandos ficam em `backend/commands.json`, criado na primeira vez com 3 exemplos.

Usa [pywinpty](https://pypi.org/project/pywinpty/) (pseudoconsole do Windows) e
[xterm.js](https://xtermjs.org/) (em `frontend/static/vendor/xterm`, funciona offline).
Ambos têm licença MIT.

---

## Extensão do Chrome

Mostra um **selo** com o status e uma janelinha com a lista de agentes.

1. Abra `chrome://extensions`
2. Ative o **Modo do desenvolvedor**
3. Clique em **Carregar sem compactação** e selecione a pasta `extension/`

Cor do selo: 🔴 vermelho = agentes com erro · 🟢 verde = agentes rodando ·
⚫ cinza = todos parados · `?` = painel desligado. Atualiza a cada 15 s.

---

## API (REST)

| Método | Rota | Descrição |
|---|---|---|
| GET | `/api/agents` | Lista os agentes (com CPU/memória) |
| POST | `/api/agents` | Cadastra: `name`, `folder`, `script`, `description`, `args`, `auto_restart` |
| PATCH | `/api/agents/{id}` | Altera qualquer um dos campos acima |
| DELETE | `/api/agents/{id}` | Para (se estiver rodando) e remove o agente e os logs |
| POST | `/api/agents/{id}/action` | `{"action": "start" \| "start_advanced" \| "stop" \| "restart"}` |
| POST | `/api/agents/bulk` | `{"action": "start" \| "stop"}` para todos |
| GET | `/api/agents/{id}/logs?offset=N` | Saída nova a partir do byte `N` |
| GET | `/api/agents/{id}/logs/download` | Baixa o log completo |
| GET | `/api/status` | Resumo (usado pela extensão) |
| GET | `/api/browse?path=` | Navegador de pastas |
| GET | `/api/inspect?folder=` | Qual Python será usado para a pasta |
| WS | `/ws` | Atualizações ao vivo |
| GET | `/api/shells` | Shells disponíveis nesta máquina |
| GET | `/api/terminals` | Terminais abertos |
| POST | `/api/terminals` | Abre: `shell`, `cwd`, `agent_id`, `command`, `run_agent` |
| PATCH | `/api/terminals/{id}` | Renomeia (`title`) |
| DELETE | `/api/terminals/{id}` | Fecha o terminal e o que estiver rodando nele |
| WS | `/ws/term/{id}` | Entrada e saída do terminal |
| GET | `/api/commands` | Comandos salvos (com os parâmetros encontrados) |
| POST | `/api/commands` | Salva: `name`, `command`, `shell`, `description`, `cwd`, `agent_id` |
| PATCH / DELETE | `/api/commands/{id}` | Edita / exclui |
| GET | `/api/office` | Visuais salvos dos bonecos |
| PUT | `/api/office/{id}` | Salva o visual do boneco de um agente |

### Segurança

O painel inicia processos nesta máquina, então só aceita conexões locais: escuta em
`127.0.0.1`, recusa outros nomes de host (proteção contra DNS rebinding) e os WebSockets
recusam páginas de outras origens. O WebSocket do terminal só aceita a própria página do
painel, já que um shell dá controle total do computador.

---

## Estrutura

```
AgentsDashboard/
├── INSTALAR.bat          # Instalador completo (painel + Email-Agent)
├── abrir.bat, start.bat, stop.bat
├── backend/              # FastAPI: agentes, terminal, comandos, tarefas, e-mails
│   └── tests/
├── frontend/             # HTML + JS puro (sem build)
├── extension/            # Extensão do Chrome (opcional)
├── installer/            # Cadastro do Email-Agent no painel
├── docs/                 # Guia do Google Agenda
└── modules/
    └── Email-Agent/      # Leitura do Gmail + notas e resumo com IA local
```

## Testes

```powershell
venv\Scripts\python -m pip install -r requirements-dev.txt
venv\Scripts\python -m pytest backend\tests -q
node --test frontend/tests/office.test.mjs
```

```powershell
cd modules\Email-Agent
venv\Scripts\python -m pip install -r requirements-dev.txt
venv\Scripts\python -m pytest -q
```

## Licença

[MIT](LICENSE). O xterm.js em `frontend/static/vendor/xterm` tem a sua própria licença MIT.
