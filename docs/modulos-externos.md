# Módulos externos (carregar por .zip)

Um **módulo externo** é um agente empacotado num `.zip` que você instala direto no painel,
**fora do catálogo** (os módulos que aparecem prontos na aba **Módulos**) e **fora das releases**
do programa. Ele fica **só neste PC**: nada é enviado para a internet, e o painel não publica
nem compartilha o que você carrega.

Serve para distribuir um agente para outra pessoa sem passar pelo catálogo, ou para usar um
agente privado que você não quer tornar público.

---

## Como carregar um módulo externo

1. Abra a aba **Módulos**.
2. Clique em **Carregar módulo externo (.zip)**.
3. No seletor, navegue até a pasta (dá para colar o caminho e teclar Enter) e escolha o `.zip`.
4. O painel valida o zip, extrai os arquivos e **cadastra o agente**. Um aviso confirma
   *"Módulo … carregado"* e ele passa a aparecer na lista de agentes.

Depois de carregado:

- **Instalar bibliotecas** — se o módulo traz um `requirements.txt`, abra o agente e clique em
  **Instalar bibliotecas**. O painel cria um ambiente `.venv` só dele e instala o que o arquivo pede.
  Sem `requirements.txt`, o agente roda com o Python do painel.
- **Configuração do módulo** — alguns módulos pedem seus próprios arquivos de configuração antes de
  rodar (por exemplo, o módulo *Pentest PTES* exige um `escopo.json` com o alvo autorizado). Isso é
  por conta de cada módulo; o painel só executa o script.
- **Iniciar** — na página do agente, clique em **Iniciar**. A saída aparece no log ao vivo.
- **Remover** — no card do módulo (aba **Módulos**), clique em **Remover**. Isso tira o agente da lista
  **e apaga a pasta do módulo deste PC**.

### Onde os arquivos ficam

- **Programa para Windows:** `%LOCALAPPDATA%\AgentsDashboard\modulos\<id>`
- **Modo navegador (este repositório):** `backend/modulos/<id>`

---

## Como fazer um módulo externo

Um módulo é uma pasta com um agente Python, compactada num `.zip`. O **único arquivo obrigatório**,
além do seu script, é um `modulo.json` **na raiz do zip**.

### Estrutura do zip

O `modulo.json` e o script principal ficam **na raiz** (não dentro de uma subpasta):

```
meu-modulo.zip
├── modulo.json          (obrigatório, na raiz)
├── meu_agente.py        (o script que o "script" aponta)
├── requirements.txt     (opcional — habilita "Instalar bibliotecas")
└── ...                  (quaisquer outros arquivos que o seu agente use)
```

### O arquivo `modulo.json`

```json
{
  "id": "meu-modulo",
  "nome": "Meu Módulo",
  "script": "meu_agente.py",
  "versao": "1.0.0",
  "rota": ""
}
```

| Campo     | Obrigatório | Regra |
|-----------|-------------|-------|
| `id`      | sim | Só **letras minúsculas, números e hífen** (`a-z`, `0-9`, `-`). Vira o nome da pasta e identifica o módulo. Não pode repetir um `id` do catálogo do painel nem de um módulo já instalado. |
| `nome`    | sim | Texto não vazio. É o nome que o agente recebe na lista. |
| `script`  | sim | Precisa **terminar em `.py`** e **existir dentro do zip**. É o arquivo executado quando você dá **Iniciar**. |
| `versao`  | não | Texto livre (ex.: `"1.0.0"`). Aparece no card do módulo. |
| `rota`    | não | Reservado para módulos com tela própria. Hoje o módulo externo roda como agente na lista. |

Campos extras no `modulo.json` são ignorados pelo carregamento externo.

### O script do agente

O `script` é um programa Python comum. Ele é iniciado como um processo filho pelo painel, com a
**pasta do módulo como diretório de trabalho**, e tudo que ele imprime em `stdout`/`stderr` aparece no
log ao vivo. Boas práticas:

- Escreva resultados/relatórios dentro da própria pasta do módulo (ex.: uma subpasta `saida/`).
- Faça o programa terminar (código de saída `0`) quando a tarefa acabar, ou rodar em laço se for um
  serviço contínuo — os dois modos funcionam.
- Se depender de bibliotecas, liste-as no `requirements.txt` para o usuário instalar com um clique.

### Dependências (`requirements.txt`)

Opcional, na raiz do zip. Quando existe, a página do agente mostra **Instalar bibliotecas**, que cria um
`.venv` dentro da pasta do módulo e instala o que o arquivo pede. A partir daí o agente roda nesse venv.

---

## Segurança

- **Zip protegido contra "zip-slip":** se algum arquivo do zip tentar escapar da pasta de destino
  (caminho absoluto ou com `..`), o zip é recusado e **nada é instalado**.
- **`id` único:** não dá para instalar por cima de um módulo do catálogo ou de um já instalado —
  remova o antigo antes.
- **Carregue só módulos em que você confia.** Um módulo externo é código que roda no seu PC com as suas
  permissões, igual a qualquer agente. O painel valida a estrutura do zip, **não** o que o script faz.
