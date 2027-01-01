# Finance-Agent

Acompanha os ativos da B3 que você escolher e guarda preço, variação do dia e dos últimos 30 dias. O resultado
aparece na aba **Finanças** do AgentsDashboard. Só mostra números: não recomenda comprar nem vender.

## Instalação

Não precisa instalar nada: usa só o que vem com o Python. No painel, cadastre este agente (script
`finance_agent.py`) com **"Iniciar junto com o painel"** ligado. A aba **Finanças** o encontra sozinha.

## A lista de ativos

Pela página, em **Adicionar ativo**, ou à mão no `ativos.json` (o agente percebe a mudança em segundos):

```json
{
  "ativos": ["PETR4", {"codigo": "MXRF11", "quantidade": 100}],
  "intervalo_minutos": 60
}
```

`quantidade` é quantas cotas ou ações você tem, sempre um número inteiro. Com ela a página mostra quanto você tem e os
proventos aproximados. Ela fica só neste arquivo: não vai para o log nem para as fontes.

Se o arquivo ficar com um erro de escrita, a página avisa a linha e nada é gravado por cima.

## Quando busca

De segunda a sexta, das 10h às 18h30 (Brasília), a cada `intervalo_minutos` (1 hora por padrão; 10 minutos depois de uma falha); uma vez depois do fechamento; ao
iniciar; e quando a lista muda. `python finance_agent.py --uma-vez` busca agora, mostra e termina.

## De onde vêm os números

| O quê | Fonte |
|---|---|
| Preço e variação do dia (contra o fechamento anterior) | B3, a mesma consulta do site dela. Pode ter alguns minutos de atraso |
| Histórico de 30 dias | Yahoo Finance |
| Proventos por cota nos últimos 12 meses | Yahoo Finance |
| Preço, quando a B3 não tem cotação do ativo | Yahoo Finance |

Os proventos são uma estimativa: o que cada cota pagou × a quantidade de hoje, em valor bruto. A data é a "ex" (quem
compra a partir dela não recebe aquele provento), não a do pagamento.

São consultas públicas, sem cadastro e sem garantia: podem mudar ou parar. Só o código do ativo é enviado.

## Testes

```bat
python -m pytest -q
```
