# ocr-eval

Avalia modelos de visão na leitura de placas de preço de postos. Um preço errado que parece certo é pior do que uma foto recusada. Uso completo no README.md.

## Comandos (PowerShell, com o .venv ativo)

- Testes: `python -m pytest -n 4`; sem o Promptfoo: `python -m pytest -n 4 -m "not e2e"`
- Fluxo: `python -m ocr_eval gerar | estimar | executar | pontuar | relatorio`

## Regras

1. Não gaste dinheiro sem autorização. Antes de execução paga, mostre fotos, modelos, chamadas e custo, e espere o "ok". Só então use `--autorizo-gasto`.
2. `ORCAMENTO_MAX_USD` é conferido em `leitura.py`, com reserva em `orcamento.py`. Nenhuma chamada paga pode contornar esse caminho.
3. Chaves só no `.env`. Nunca as imprima nem grave em log.
4. O repositório é público: não cite a empresa, pessoas nem dados internos em arquivo ou commit. Fotos e resultados brutos ficam fora do git; a exceção são as placas sintéticas de `docs/`.
5. Não invente dados, resultados nem gabaritos. Simulado nunca se mistura com real.
6. Nenhum modelo avaliado cria gabarito.
7. Confira modelos, preços e parâmetros na documentação oficial antes de mexer nos adaptadores, e atualize `consultado_em`.
8. Windows: use `pathlib` e mostre comandos para PowerShell.
9. Commits de uma linha, sem descrição e sem coautoria do Claude ou da Anthropic.
10. Código simples. Sem banco de dados, framework web, Docker ou LangChain. Tesseract e SSOCR já foram descartados.

## Convenções

- Conversa e documentação em português do Brasil. Nomes no código em português, sem acento.
- `pontuar.py` é a única fonte da pontuação. A asserção do Promptfoo só a chama.
- `provedores/` só traduz para cada API. Cache, orçamento e novas tentativas ficam em `leitura.py`.
- Resposta com parada anormal (recusa, corte, esquema não cumprido) é falha do modelo. Não use `fallbacks` da API: trocaria o modelo avaliado.
- As regras de `validacao.py` nunca alteram a leitura.
- Ajuste prompt e regras só na partição `dev`. A `teste` é usada uma vez, com `--final`.
- Trabalhe uma fase por vez e pare no fim para revisão. A Fase 1 está pronta. Os adaptadores da Fase 3 (Claude e Gemini) foram adiantados a pedido; falta o piloto pago. A Fase 2 não começou.
