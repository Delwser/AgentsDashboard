# O programa para Windows por dentro

Para quem vai montar uma versão ou mexer no código. Para usar, veja o [README](../README.md).

## Montar

Precisa de Windows 10 ou 11, Git, o painel instalado (`INSTALAR.bat`) e cerca de 5 GB livres.

```bat
construir.bat
```

Sai `dist\AgentsDashboard-Setup-<versão>.exe`. A primeira vez baixa o Python portátil, as bibliotecas, o
modelo de voz, o Inno Setup e o instalador do WebView2 (cerca de 700 MB) para `build\`. Nada é instalado
no seu PC. As próximas aproveitam o que já foi baixado.

- Só entra o que está no **último commit**. Se houver mudança sem commit, o script avisa e pergunta.
- O agente de e-mail vem de `modules\Email-Agent`, se existir, ou do agente ligado à aba E-mails.
- Cada download é conferido por impressão digital (SHA-256). O do WebView2, que a Microsoft troca sem
  avisar, é conferido pela assinatura dela.
- Antes de valer, a pasta pronta é vasculhada, texto e binário. Se houver um arquivo de dados
  (`agents.json`, `accounts.json`…), o caminho do seu usuário, a pasta do projeto ou o e-mail do git, nada
  é gerado.
- `construir.bat --so-pasta` para em `build\programa`, que já abre pelo `AgentsDashboard.exe`.

## Lançar uma versão

1. Mude `VERSION` em `backend\version.py` e faça o commit.
2. Rode os testes (`venv\Scripts\python -m pytest backend\tests desktop\tests` e
   `node --test frontend/tests/*.test.mjs`) e o `construir.bat`.
3. Instale por cima da versão anterior e confira se os dados continuam lá.
4. No GitHub, crie uma *release* com a etiqueta `v<versão>` (ex.: `v2.1.0`) e anexe o `Setup.exe`. É por
   essa etiqueta que os programas instalados ficam sabendo da versão nova.

## Trocar uma biblioteca

`installer\requisitos-programa.txt` tem a versão e a impressão digital exatas de tudo que vai junto, para
Python 3.14 em Windows 64 bits. As que também estão em `backend\requirements*.txt` precisam ter a mesma
versão; um teste confere. Ficam de fora de propósito:

- `av`: traz os codificadores x264 e x265, de licença GPL. A voz só o importa, e um módulo vazio fica no lugar.
- `hf-xet`: só serve para baixar modelos.

Toda biblioteca leva a licença junto. Se uma não trouxer o texto no pacote, a montagem para e pede
`installer\licencas\<nome>.txt`.

## Como funciona

| Parte | Papel |
|---|---|
| `AgentsDashboard.exe` (`desktop\iniciador.cs`) | Abre o Python incluído, sem janela preta |
| `desktop\programa.py` | Roda o servidor e a janela (pywebview, com o WebView2) no mesmo processo |
| `desktop\bandeja.py` | Ícone perto do relógio |
| `desktop\porta.py` | Descobre quem está na porta 51555 antes de abrir |
| `backend\paths.py` | Único lugar que decide as pastas. O arquivo `PROGRAMA` na raiz liga o modo programa |

O programa fica em `%LOCALAPPDATA%\Programs\AgentsDashboard` e não escreve nada ali. Os dados ficam em
`%LOCALAPPDATA%\AgentsDashboard`; o que deu errado ao abrir está no `programa.log` dessa pasta.

Opções do `AgentsDashboard.exe`: `--relogio` abre só perto do relógio; `--sair` fecha o programa e os
agentes que usam o Python incluído; `--apagar-dados` apaga os dados e tira do Cofre do Windows as senhas
das contas do programa. O instalador usa as três.

Para provar o instalador sem fechar o programa de verdade, compile o `installer\programa.iss` com
`/DTeste`: sai com outro nome, na porta 51666 e com os dados em `%LOCALAPPDATA%\AgentsDashboardProva`.
