# Agents Dashboard

Painel para cadastrar, iniciar, parar e monitorar agentes Python (scripts `.py`). Dá para usar de dois
jeitos, com as mesmas telas:

- **Programa para Windows:** um instalador, uma janela própria. Não precisa ter Python.
- **Modo navegador:** o código deste repositório, em **http://localhost:51555**.

---

## Programa para Windows

1. Baixe o `AgentsDashboard-Setup` mais recente em
   [Releases](https://github.com/Delwser/AgentsDashboard/releases) e abra. Funciona no Windows 10 e 11 de
   64 bits, instala só para o seu usuário e não pede administrador.
2. O Windows pode mostrar **"O Windows protegeu o computador"**. Isso aparece porque o instalador não tem
   uma assinatura digital, que é paga. Para continuar: **Mais informações → Executar assim mesmo**.
3. Já usava o modo navegador? Na primeira abertura, escolha **Trazer dados** e aponte a pasta do painel.
   Ela não é alterada. A opção também fica em **Personalizar**.

O que já vem junto: Python e o agente de e-mail. O reconhecimento de voz é opcional: um botão na página **Voz** baixa o que falta (486 MB).

**Perto do relógio.** O **X** só esconde a janela: agentes, lembretes e a escuta por voz continuam. Clique
no ícone para abrir de novo. No botão direito ficam **Abrir**, **Escuta por voz** e **Sair**. O ícone muda
quando o microfone está aberto.

**Instalar bibliotecas.** Se a pasta do agente tem um `requirements.txt`, o cadastro e a página dele mostram
**Instalar bibliotecas**. O painel cria um ambiente `.venv` ali e instala o que o arquivo pede.

**E-mails.** Na aba **E-mails**, use **Adicionar conta** com uma senha de app do Gmail. Para ter notas e
resumos, clique em **Instalar a IA** (Ollama e um modelo de cerca de 2 GB).

**Atualizar.** Quando sai uma versão nova, aparece um aviso com o botão **Atualizar**. Um clique basta: o
programa baixa, confere, se instala e abre de novo sozinho, com os seus dados como estavam. O aviso diz antes
quais agentes vão ser interrompidos. Em **Personalizar** ficam o botão **Verificar agora** e o interruptor da
verificação automática. Se algo falhar, a versão atual continua e a tela diz o motivo.

**Desinstalar.** Pelas Configurações do Windows. Ele pergunta se é para apagar também os seus dados; a
resposta padrão é não.

**Onde ficam os dados:** `%LOCALAPPDATA%\AgentsDashboard`. As senhas de e-mail ficam no Cofre de Credenciais
do Windows, nunca em arquivo.

**O que usa a internet:**

| Quando | Para onde |
|---|---|
| Uma vez por dia, para saber se há versão nova (dá para desligar em **Personalizar**), e em **Verificar agora** | GitHub. Nenhum dado seu é enviado |
| **Atualizar** | GitHub (cerca de 90 MB) |
| **Instalar bibliotecas** | PyPI, ou o que o `requirements.txt` mandar |
| **Instalar a IA** | winget e Ollama |
| **Baixar a voz** e **Baixar vozes naturais** | Hugging Face |
| E-mails, se você cadastrar uma conta | Gmail |
| **Instalar** um módulo | GitHub |
| Finanças, se você instalar o módulo | B3 e Yahoo Finance. Só o código do ativo é enviado; as cotas ficam no seu PC (e só vão para a IA se você perguntar dela na Conversa) |
| Conversa, se você instalar o módulo | A empresa da IA que você usa (no Claude Code, a Anthropic): o que você escreve e o que ela consulta para responder |
| Google Agenda, se você conectar | Google |

A voz, as notas e os resumos funcionam no próprio PC; na Conversa, o áudio vira texto no PC e só o texto sai. O que os seus agentes acessam depende deles.

O programa e o modo navegador usam a mesma porta, então só um roda por vez. Para montar o instalador, veja
[docs/programa.md](docs/programa.md).

---

## Modo navegador

Os agentes, os e-mails e os seus dados ficam na pasta do painel, que abre no navegador.

### Requisitos

- **Windows 10 ou 11**
- **Python 3.14** (o instalador oferece instalar pelo `winget` se faltar)
- **Ollama** com o modelo `qwen2.5:3b` (~2 GB), só para a aba E-mails. O instalador também
  oferece instalar.
- Para ler o Gmail: verificação em duas etapas ligada e uma **senha de app** por conta
  (Conta Google → Segurança → Senhas de app).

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

Ou, sem sair do painel, use **Adicionar conta** na aba **E-mails**. No `configurar.py`,
escolha **Adicionar conta** e informe o e-mail e a senha de app. A senha é testada e guardada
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

## Voz

Cuide dos agentes, dos e-mails e das tarefas falando: "Iniciar o email" → "Executando Email-agent". É opcional e vem desligada.

1. No modo navegador, depois do `INSTALAR.bat`, dê dois cliques em `instalar_voz.bat` (cerca de 500 MB, uma vez só) e recarregue o
   painel. No programa, clique em **Baixar a voz** (486 MB, uma vez só) na página **Voz**.
2. Clique na engrenagem ao lado do microfone, no topo, e ligue **Usar voz**.
3. Clique no microfone e fale. Pelo botão não precisa dizer o nome do assistente.

Na página **Voz** ficam:

- **Ativação por voz:** deixa o microfone sempre ligado, esperando o nome ("Alan, iniciar o email").
  Funciona com o navegador fechado. O nome é configurável.
- **Apelido** e **Pedir confirmação** de cada agente. Vale ligar a confirmação nos agentes sensíveis:
  o assistente não reconhece quem está falando, e o som de um vídeo também pode acioná-lo.
- **Rotinas:** uma frase sua que faz várias coisas em sequência, também em um horário. Já vem com "bom dia".
- **Avisos falados:** agente que falhou e lembrete de tarefa, com horário de silêncio.
- **O que dá para falar:** a lista completa de comandos.
- **Testar:** mostra o que uma frase faria, sem fazer nada.

| Assunto | Exemplos |
|---|---|
| Agentes | "Visão geral", "Listar agentes com erro", "Por que o scanner falhou?", "Iniciar todos os agentes", "Iniciar todos os agentes avançados", "Parar o email", "Parar tudo" |
| E-mails | "Resumo de e-mail", "E-mails de prioridade", "E-mail total" |
| Tarefas | "Tarefas de hoje", "Criar tarefa pagar a luz amanhã às 15h, prioridade alta", "Mudar a tarefa pagar a luz para sexta às 10h", "Adiar a tarefa pagar a luz uma hora", "Concluir tarefa pagar a luz" |
| Outros | "Mudar para escritório", "Que horas são?", "Repete", "O que você sabe fazer?" |

A frase não precisa ser igual. Em dúvida, o assistente pergunta "Você quis dizer…?", e iniciar ou parar todos
sempre pede confirmação. Ler os e-mails leva alguns minutos: ele avisa que começou e fala quando termina
(uma leitura de menos de 5 minutos é reaproveitada). Para interromper uma fala, clique no microfone.

**Quem responde** (com o módulo Conversa instalado):

| Modo | O que faz |
|---|---|
| **Só este PC** (padrão) | Só os comandos da lista. O mais rápido, e nada sai do PC |
| **Híbrido** | Os comandos da lista são feitos aqui, na hora; o resto vai para a IA |
| **Só a IA** | Tudo vai para a IA, menos as rotinas. Entende qualquer jeito de pedir, mas demora alguns segundos |

Para uma pergunta longa, diga só o nome, espere o bipe e fale: aí as pausas não cortam a frase. "Cancela" interrompe a IA.

Chamar pelo nome serve para **uma** pergunta ou um comando por vez, de qualquer aba. Para uma conversa contínua, em que ela
responde e volta a ouvir sozinha, use **Ligar** na aba Conversa.

**Privacidade:** o reconhecimento roda no próprio PC. Nenhum áudio é gravado nem enviado, em nenhum modo, e o que for dito
sem chamar o assistente é descartado. Nos modos com IA, o texto do que você diz depois do nome vai para a empresa dela e
gasta o seu plano. Fora isso, a internet só é usada para instalar a voz e fazer os downloads que você pedir.

**Modelo e onde processar:** medido num Ryzen 5 3600 com RTX 3060 Ti; em outro PC muda.

| Modelo | No processador | Na placa NVIDIA | Download |
|---|---|---|---|
| **Leve** (padrão) | 0,6 s por frase, 0,3 GB de memória | 0,2 s, 0,4 GB da placa | 486 MB |
| **Preciso** | 9 s por frase, 0,8 GB de memória | 0,2 s, 1 GB da placa | 1,6 GB |

O preciso erra menos em conversa e longe do microfone (com a voz bem longe, 1 em cada 10 palavras, contra 1 em cada 3 do leve,
em vozes simuladas); nos comandos curtos, o leve foi um pouco melhor nos testes. Para usar a placa, o painel
baixa mais 553 MB da NVIDIA, uma vez só. Ele verifica se o PC tem a placa e, se ela falhar, volta ao leve no processador e avisa.

**Limites:** o reconhecimento erra às vezes, mais ainda com barulho: nos testes com voz de gente, cerca de 1 em cada 8 frases precisou ser repetida. O reconhecimento
usa, com o modelo leve no processador, menos de 1 s a cada frase ouvida e cerca de 400 MB de memória.

**Vozes naturais:** a resposta falada usa as vozes do Windows em português. Para uma voz mais parecida com gente,
clique em **Baixar vozes naturais** na página Voz (cerca de 400 MB, uma vez só). São duas, uma masculina e uma
feminina, geradas por IA no próprio PC com o [Supertonic 3](https://huggingface.co/Supertone/supertonic-3). Cada
resposta demora cerca de 0,6 s a mais e a voz ocupa mais uns 600 MB de memória. Se elas falharem, o assistente usa a voz do Windows.

Testes: `node --test frontend/tests/voice.test.mjs`.

---

## Seus dados ficam só no seu PC

No programa, tudo fica em `%LOCALAPPDATA%\AgentsDashboard`. No modo navegador, fica na pasta do
painel, nos arquivos abaixo. Eles são criados no primeiro uso e nenhum vai para o Git (estão no `.gitignore`):

| Arquivo | Conteúdo |
|---|---|
| `backend/agents.json`, `tasks.json`, `commands.json`, `email.json` | Agentes, tarefas, comandos e ligação da aba E-mails |
| `backend/google_client.json`, `google_token.json` | Credencial e login do Google Agenda |
| `backend/voice.json` | Configuração da voz |
| `backend/office.json` | Visual dos bonecos da aba Escritório |
| `logs/` | Saída dos agentes |
| `modules/Email-Agent/accounts.json` | Apelido, e-mail e cor de cada conta (sem senha) |
| `modules/Email-Agent/filtros.json`, `perfil.txt` | Seus filtros e seu perfil |
| `modules/Email-Agent/dados/` | Resultado de cada dia (apagado após 7 dias) |

As senhas de app ficam no Cofre de Credenciais do Windows.

---

## Módulos

Aba **Módulos**: funções à parte, que só aparecem para quem instala. **Instalar** baixa o módulo do GitHub, confere o
arquivo, cadastra o agente dele e mostra a aba nova. Quando uma versão do painel traz um módulo mais novo, aparece
**Atualizar**. **Remover** tira o agente e a aba, mas guarda o que você cadastrou, para o caso de instalar de novo.
A Conversa é a exceção: não tem agente, só a aba.

### Módulos externos (.zip)

Além do catálogo, dá para **carregar um módulo próprio por `.zip`**, fora do catálogo e das releases: o
botão **Carregar módulo externo (.zip)** na aba Módulos instala um agente empacotado, só neste PC. Como
carregar e, principalmente, **como empacotar o seu** (estrutura do zip, o `modulo.json` e o
`requirements.txt`): [docs/modulos-externos.md](docs/modulos-externos.md).

### Finanças

Acompanha os ativos da B3 que você escolher (ex.: `MXRF11`).

- **Preço**, variação contra o fechamento anterior e variação de 30 dias com gráfico, do que mais subiu ao que mais
  caiu. No topo, quantos subiram, caíram ou ficaram iguais.
- **Adicionar ativo** e a lixeira mudam a lista. Ela fica no `ativos.json` da pasta do agente e pode ser editada à mão.
- O agente busca a cada 1 hora no horário do pregão. Para mudar, edite `intervalo_minutos` no `ativos.json`. **Atualizar** busca na hora, mesmo com ele parado.
- Sem internet, ficam os últimos valores com um aviso.
- Quem já tem o Finance-Agent numa pasta própria pode cadastrá-lo à mão: vale como módulo instalado.

Preencha a coluna **Cotas** para ver quanto você tem, o último provento de cada ativo e a soma de 12 meses. Os
proventos são aproximados: o que cada cota pagou × as cotas de hoje, em valor bruto.

Só mostra números: não recomenda comprar nem vender. Testes: `node --test frontend/tests/finance.test.mjs`.

### Conversa

Converse com uma IA por texto ou voz, dentro do painel. **O módulo usa a sua própria conta**: ele abre a ferramenta
oficial que você já tem instalada no PC e conversa por ela. Não vem com conta, não pede chave de API e o que você usar
conta no seu plano. Quem não quiser não instala, e a voz do painel continua funcionando no próprio PC.

| Ferramenta | Conta | Só consultar | Mexer nas pastas |
|---|---|---|---|
| [Claude Code](https://code.claude.com/docs) 2.1 ou mais novo | Claude, com plano que inclua o Claude Code | sim | sim |

- **Login:** é o da ferramenta. O painel só pergunta a ela se você entrou; não vê, não pede e não guarda senha nem token.
  Se venceu, **Entrar** abre o login oficial numa janela à parte.
- **Configurações** (botão com o nome da IA, no alto): qual IA responde, o que está instalado neste PC e o que ela pode fazer.
- **Só consultar** (padrão): vê os agentes, os registros deles, as tarefas, a aba Finanças (com as suas cotas) e o uso do PC
  (processador, memória, discos e placa NVIDIA). Não abre arquivo.
- **Pedidos ao painel:** em qualquer nível, você pode pedir para iniciar, parar ou reiniciar agentes, abrir abas e cuidar das
  tarefas. O painel confere se foi você que pediu, nas suas duas últimas mensagens: o que a IA lê num registro não basta.
- **Mexer nas pastas:** lê as pastas que você escolher. Para mudar um arquivo, mostra a mudança e espera **Permitir**;
  sem resposta em 5 minutos, vale **Negar**. Não executa comandos.
- **Senhas:** arquivos de senha, chave e token (`.env`, `*.pem`, `.ssh`, `senhas.xlsx`, `token.json` e outros) ficam bloqueados
  pelo nome, em qualquer nível, e não há como liberar. Uma senha escrita num arquivo comum pode ser lida: não libere pastas assim.
- **Voz:** o microfone ouve até você fazer uma pausa e envia; a resposta é falada com a voz escolhida na página Voz.
  Escolha entre **Resposta inteira** e **Só o resumo**. Código, tabelas e caminhos ficam só na tela.
- **Ligar:** uma conversa sem clicar a cada fala. Uma barra fica visível em todas as abas, com **Interromper** (ou Espaço) e
  **Desligar**. Termina também ao dizer "encerrar a chamada", com 2 minutos de silêncio ou ao fechar a janela. Tudo o que o
  microfone entender durante a ligação vai para a IA.
- As mensagens ficam só na memória do painel e somem ao fechá-lo. A ferramenta guarda o histórico dela, do jeito dela.

Testes: `backend/tests/test_chat*.py` e `node --test frontend/tests/chat.test.mjs`. Nenhum usa uma IA de verdade.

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
| POST | `/api/app/update/check` | Pergunta agora ao GitHub: `{state: new \| latest \| error, version, url, error}` |
| GET / POST / DELETE | `/api/app/update` | Andamento da atualização `{state, step, percent, error}` / começa / "já vi o resultado" |
| GET / PUT | `/api/voice` | Estado e configuração da voz: `enabled`, `wake`, `name`, `mic`, `voice`, `volume`, `alerts` |
| PUT | `/api/voice/agents/{id}` | Apelido e confirmação: `nick`, `confirm` |
| GET | `/api/voice/commands` | O que dá para falar e usar nas rotinas |
| PUT | `/api/voice/routines` | Troca a lista de rotinas (`routines`) |
| POST | `/api/voice/listen` | Ouve uma frase (`{"test": true}` só mostra o que faria) |
| POST | `/api/voice/cancel` | Para de ouvir |
| POST | `/api/voice/sample` | Fala uma frase de exemplo |
| GET | `/api/modules` | Módulos: `{id, name, version, state, step, percent, error, agent_id, installed, own, update}` |
| POST / DELETE | `/api/modules/{id}` | Instala ou atualiza / remove, guardando o que é da pessoa |
| GET | `/api/finance` | Ativos, preços e variações; `agent_id` nulo se não há agente de finanças |
| POST / DELETE | `/api/finance/assets`, `/api/finance/assets/{código}` | Põe (`codigo`) / tira um ativo da lista |
| PUT | `/api/finance/assets/{código}` | Guarda as cotas do ativo (`quantidade`; 0 tira) |
| POST | `/api/finance/refresh` | Busca as cotações agora |
| GET | `/api/chat` | Conversa: IA em uso, ferramentas do PC, login, mensagens e pedido de permissão aberto |
| POST | `/api/chat/send`, `/dictate`, `/stop`, `/new` | Envia (`text`) / ouve e envia / para / começa outra |
| POST | `/api/chat/check`, `/api/chat/login` | Verifica o PC de novo / abre o login da ferramenta (`provider`) |
| PUT | `/api/chat/config` | `provider`, `level` (`consultar` ou `pastas`), `folders`, `speak` |
| POST | `/api/chat/ask/{id}` | Responde a um pedido de permissão: `{"allow": true}` |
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
painel, já que um shell dá controle total do computador. As rotas da Conversa recusam outros sites até
para ler, e os pedidos de permissão só entram com um código que muda a cada vez que a IA é aberta. Nada disso protege de um
programa mal-intencionado que já esteja rodando na sua conta do Windows.

---

## Estrutura

```
AgentsDashboard/
├── INSTALAR.bat          # Instala o modo navegador (painel + Email-Agent)
├── instalar_voz.bat      # Voz no modo navegador (opcional)
├── construir.bat         # Gera o instalador do programa
├── abrir.bat, start.bat, stop.bat
├── backend/              # FastAPI: agentes, terminal, comandos, tarefas, e-mails, voz e Conversa
│   └── tests/
├── frontend/             # HTML + JS puro (sem build)
├── extension/            # Extensão do Chrome (opcional)
├── desktop/              # Janela, ícone do relógio e iniciador do programa
├── installer/            # Montagem do programa e cadastro do Email-Agent
├── docs/                 # Google Agenda e montagem do programa
└── modules/
    ├── Email-Agent/      # Leitura do Gmail + notas e resumo com IA local
    ├── Finance-Agent/    # Módulo Finanças: vai em um arquivo à parte da release
    └── Conversa/         # Módulo Conversa: idem
```

## Testes

```powershell
venv\Scripts\python -m pip install -r requirements-dev.txt
venv\Scripts\python -m pytest backend\tests desktop\tests -q
node --test frontend/tests/
```

```powershell
cd modules\Email-Agent
venv\Scripts\python -m pip install -r requirements-dev.txt
venv\Scripts\python -m pytest -q
```

## Licença

[MIT](LICENSE). O xterm.js em `frontend/static/vendor/xterm` tem a sua própria licença MIT.
