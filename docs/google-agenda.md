# Ligar a aba Tarefas ao Google Agenda

A sincronização é de mão única: o painel cria e atualiza eventos numa agenda
própria, **"Tarefas do painel"**, e nunca mexe nas suas outras agendas. O painel
pede só a permissão `calendar.app.created` (agendas criadas por ele).

Você faz isto uma vez só. Leva uns 10 minutos.

## 1. Criar o projeto no Google Cloud

1. Abra <https://console.cloud.google.com/> com a sua conta Google.
2. No seletor de projetos (topo da página), clique em **Novo projeto**. Nome:
   `AgentsDashboard`. Crie e selecione o projeto.

## 2. Ativar a API do Google Agenda

1. Menu ☰ → **APIs e serviços** → **Biblioteca**.
2. Procure **Google Calendar API** e clique em **Ativar**.

## 3. Tela de consentimento

1. Menu ☰ → **APIs e serviços** → **Tela de permissão OAuth**
   (em versões novas: **Google Auth Platform** → **Branding**).
2. Tipo de usuário: **Externo**. Nome do app: `AgentsDashboard`. E-mail de
   suporte e de contato: o seu.
3. Em **Usuários de teste** (ou **Público-alvo**), adicione o seu próprio e-mail.

## 4. Criar a credencial

1. **APIs e serviços** → **Credenciais** → **Criar credenciais** →
   **ID do cliente OAuth**.
2. Tipo de aplicativo: **App para computador**. Nome: `Painel`.
3. Clique em **Baixar JSON**.
4. Salve o arquivo como `backend/google_client.json` dentro da pasta do painel. No programa para Windows, o lugar é
   `%LOCALAPPDATA%\AgentsDashboard\google_client.json`.
   Ele já está no `.gitignore`: nunca vai para o git.

## 5. Publicar o app (importante)

Ainda na tela de consentimento (**Público-alvo**), clique em **Publicar app**
→ **Em produção**.

Se o app ficar em **Teste**, o Google desconecta a sua conta a cada 7 dias.
Publicar não deixa o app público: só quem tem o arquivo do passo 4 consegue usá-lo.

## 6. Conectar no painel

1. Abra o painel → **Tarefas** → ⚙ ao lado de "Google Agenda" → **Conectar**.
2. O navegador abre o login do Google. Ele vai avisar **"O Google não verificou
   este app"**: é esperado, porque o app é seu. Clique em **Avançado** →
   **Acessar AgentsDashboard (não seguro)** → **Continuar**.
3. Pronto: a sincronização liga sozinha e as tarefas com data aparecem na agenda
   "Tarefas do painel" (no celular também, pelo app do Google Agenda).

## Se algo der errado

- **"Reconectar conta Google"**: o login expirou ou foi revogado. Clique em
  Reconectar. Se acontecer toda semana, o app ainda está em "Teste" (passo 5).
- **Apagar tudo do Google**: ⚙ → **Limpar agenda do painel**. Apaga a agenda
  "Tarefas do painel" e desliga a sincronização; as tarefas continuam no painel.
- **Desconectar de vez**: apague `backend/google_token.json` e remova o acesso em
  <https://myaccount.google.com/permissions>.
