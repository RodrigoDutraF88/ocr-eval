# ocr-eval

Compara modelos de visão na leitura de placas de preço de postos brasileiros. O foco é o **erro silencioso**: o preço errado que parece certo e seria aprovado sem revisão.

**Estado atual:** o fluxo completo roda com placas sintéticas e modelos simulados, sem chave e sem custo. Os adaptadores do Claude e do Gemini estão prontos e testados contra um servidor local, mas ainda não chamaram as APIs de verdade. A coleta de fotos e o anotador (Fase 2) não começaram.

## Primeiros resultados

Prévia com o Claude Sonnet 5.6 em 10 placas sintéticas: **29 de 29 preços legíveis certos**, nenhum erro silencioso e 9 de 10 placas inteiras corretas.

<table>
<tr>
<td width="33%"><img src="docs/previa-sonnet/fotos/sint_0105.jpg" alt="Placa sintética sint_0105"><br><b>LED com brilho:</b> 3 de 3 preços certos</td>
<td width="33%"><img src="docs/previa-sonnet/fotos/sint_0190.jpg" alt="Placa sintética sint_0190"><br><b>Desfoque médio:</b> 6 de 6 preços certos</td>
<td width="33%"><img src="docs/previa-sonnet/fotos/sint_0188.jpg" alt="Placa sintética sint_0188"><br><b>Desfoque forte:</b> recusou os 3 preços e pediu outra foto</td>
</tr>
</table>

É só um primeiro sinal: são poucas fotos, geradas por computador, e a leitura não passou pela API. [Ver as 10 fotos, preço por preço](docs/previa-sonnet/README.md).

## Instalação (Windows, PowerShell)

Você precisa de Python 3.11 ou mais novo, Node.js 22.22, 24.15 ou 26 em diante, e Git. Confira o que já existe:

```powershell
python --version; node --version; git --version
```

O que faltar pode ser instalado assim:

```powershell
winget install Python.Python.3.13
```

```powershell
winget install OpenJS.NodeJS
```

```powershell
winget install Git.Git
```

O instalador do Node.js pede senha de administrador. Sem ela, baixe o ZIP em https://nodejs.org/en/download, extraia em `%LOCALAPPDATA%\Programs\nodejs` e acrescente essa pasta ao PATH do usuário. Depois de instalar, abra uma janela nova do PowerShell.

Dentro da pasta do projeto:

```powershell
python -m venv .venv
```

```powershell
Set-ExecutionPolicy -Scope Process RemoteSigned; .\.venv\Scripts\Activate.ps1
```

```powershell
python -m pip install -e ".[dev]" -c versoes.txt
```

```powershell
npm ci
```

A segunda linha ativa o ambiente e vale só para a janela atual. Repita-a sempre que abrir outra janela.

Para conferir a instalação, rode os testes (menos de um minuto):

```powershell
python -m pytest -n 4
```

## Do zero ao relatório

1. Gere as placas sintéticas e abra `dados\sintetico\folha_contato_01.jpg`. Confira se os preços marcados como ilegíveis são mesmo ilegíveis para você.

   ```powershell
   python -m ocr_eval gerar --n 200 --semente 42
   ```

2. Veja quantas chamadas a execução faria. Este comando não chama modelo nenhum.

   ```powershell
   python -m ocr_eval estimar --experimento simulado --conjunto sintetico
   ```

3. Execute. No fim aparecem as métricas principais e o id da execução.

   ```powershell
   python -m ocr_eval executar --experimento simulado --conjunto sintetico
   ```

4. Gere o relatório, trocando `<id>` pelo id mostrado no passo 3.

   ```powershell
   python -m ocr_eval relatorio --execucao <id>
   ```

5. Abra `resultados\<id>\relatorio.html`.

## Testar o Sonnet e o Gemini

O experimento `sonnet_gemini` lê as mesmas 10 fotos com `claude-sonnet-5-6`, `gemini-4-hydrogen` e `gemini-3.5-flash-lite`. **Ele é pago.**

1. Crie o `.env` e abra-o. Preencha `ANTHROPIC_API_KEY` e `GEMINI_API_KEY`, sem aspas, e salve. No Gemini, use a chave de um projeto com cobrança ativada: no plano gratuito, o Google pode usar as fotos para melhorar os produtos dele.

   ```powershell
   Copy-Item .env.example .env; notepad .env
   ```

2. Veja o custo antes. Este comando não chama modelo nenhum.

   ```powershell
   python -m ocr_eval estimar --experimento sonnet_gemini --conjunto sintetico
   ```

3. Execute. Sem `--autorizo-gasto`, o comando só repete a estimativa e para.

   ```powershell
   python -m ocr_eval executar --experimento sonnet_gemini --conjunto sintetico --autorizo-gasto
   ```

4. Compare as respostas na tela do Promptfoo. `Ctrl+C` no terminal encerra a tela.

   ```powershell
   python -m ocr_eval ver
   ```

Como ler a tela:

- Cada linha é uma foto, e cada coluna é um modelo. A foto está em `dados\sintetico\fotos`, com o mesmo nome da linha.
- **PASS** é placa inteira correta. Em **FAIL**, o texto vermelho mostra o preço certo (`gabarito`) e o que o modelo leu (`leitura`).
- **Different** mostra só as fotos em que os modelos responderam diferente. **Failures** mostra só as erradas.
- No topo da coluna, `erros_silenciosos 200%` quer dizer 2 por foto, em média. Já desconta as fotos que as regras de validação mandariam para revisão.
- Em cada resposta aparecem tokens, tempo e custo. A lupa abre o texto completo.
- Não rode avaliações pelos botões da tela (**New**, **Edit and re-run**): eles pulam a estimativa e o `--autorizo-gasto`. O limite `ORCAMENTO_MAX_USD` continua valendo.

Placa sintética serve para conferir se tudo funciona e quanto custa. Ela não decide qual modelo é melhor: para isso são necessárias fotos reais.

## Comandos

| Comando | O que faz |
|---|---|
| `gerar --n 200 --semente 42` | cria o conjunto sintético; apaga e refaz o anterior |
| `estimar --experimento X --conjunto Y` | mostra fotos, chamadas e custo, sem executar |
| `executar --experimento X --conjunto Y` | roda o experimento pelo Promptfoo e pontua |
| `ver` | abre a tela local do Promptfoo, para comparar respostas lado a lado |
| `pontuar --execucao <id>` | recalcula as métricas a partir das respostas gravadas |
| `relatorio --execucao <id>` | gera `relatorio.html` e `resumo.md` |
| `coletar`, `anotar`, `verificar` | entram na Fase 2 |

Opções de `estimar` e `executar`: `--max 20` limita as fotos, e `--particao teste` usa a partição de teste.

- **Partição de teste:** exige `--final`. Use uma vez só, com modelo, prompt e regras já escolhidos em `dev`.
- **Execução paga:** sem `--autorizo-gasto`, o comando só mostra a estimativa e para.
- **Trocar de fotos:** mude só `--conjunto`. Qualquer pasta em `dados\` com `gabarito.csv` serve, no formato de [dados/operacao/README.md](dados/operacao/README.md).

## Custo e chaves

- `fotos_por_mes`, em `config\regras.yaml`, define o custo mensal mostrado na estimativa e no relatório.
- As chaves ficam só no `.env`, que não vai para o git. Copie de `.env.example`.
- `ORCAMENTO_MAX_USD` limita o gasto **somado de todas as execuções pagas**. Antes de cada chamada, o programa reserva o custo máximo dela; se não couber, a chamada não acontece. Vale também para quem roda o Promptfoo direto.
- O gasto fica em `.estado\gasto.json`. Uma chamada interrompida continua contando pelo valor máximo, porque o provedor pode ter cobrado.
- A mesma imagem com o mesmo modelo, prompt e parâmetros não é paga duas vezes: a resposta vem de `.estado\cache`.

## Como a pontuação funciona

- **Erro silencioso:** preço errado, no combustível errado, na condição errada, inventado ou "adivinhado", em uma foto que as regras aprovariam.
- **Placa inteira correta:** todos os preços, combustíveis e condições certos, sem faltar nem sobrar. Recusar um preço ilegível é acerto.
- **Cobertura:** parte das fotos aprovada sem ajuda humana.
- **Equivalência de preços:** vírgula e ponto são iguais, e a comparação é por valor. `6,29`, `6.29` e `6.290` são o mesmo preço; `6.299` é outro. A diferença de casas decimais fica registrada.
- **Preço certo no combustível errado** conta como uma troca, não como um omitido e um inventado.
- **Falha do provedor e JSON inválido** contam contra o modelo. A contagem parte da lista planejada de fotos, então uma leitura que não aconteceu aparece como falha.

Os números oficiais vêm de `pontuar.py`. A tela do Promptfoo usa a mesma função, e o relatório avisa se houver qualquer divergência.

## Onde fica cada coisa

```txt
config/        modelos e preços, experimentos, regras e critério de decisão
prompts/       um arquivo por versão
dados/         um conjunto por pasta: fotos/ e gabarito.csv
promptfoo/     pontes entre o Promptfoo e o Python
src/ocr_eval/  o programa
resultados/    uma pasta por execução
.estado/       cache, registro de gasto e histórico do Promptfoo
```

Em `resultados\<id>\`: `manifesto.json` (o que foi planejado), `promptfoo.yaml` (configuração gerada), `brutas\` (uma resposta por arquivo), `pontuacao.json` (todos os cálculos), `relatorio.html` e `resumo.md`. Fotos, resultados e `.estado` ficam fora do git.

## Problemas comuns

- **"Node.js não encontrado":** abra uma janela nova do PowerShell depois de instalar.
- **"Promptfoo não instalado":** rode `npm ci`.
- **O Promptfoo terminou com erro:** veja `resultados\<id>\promptfoo.log`.
