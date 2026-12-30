# Prévia: Claude Sonnet 5.6 em 10 placas sintéticas

Feita em 30/12/2026. O modelo leu certo os **29 preços legíveis**, sem nenhum erro silencioso, e acertou **9 de 10 placas inteiras**.

| Destino pelas regras do projeto | Fotos |
|---|---|
| Aprovadas, todas corretas | 7 |
| Pedir nova foto | 2 |
| Revisão humana | 1 |

**Como ler este resultado:**

- As placas são geradas por computador e mais fáceis que fotos reais. Postos e preços são fictícios.
- São só 10 fotos. Mesmo com zero erros silenciosos, a taxa real ainda poderia chegar a cerca de 26%.
- A leitura foi feita por agentes do Claude Code, com 5 fotos na mesma conversa, e não pela API do experimento. Por isso não mede custo nem tempo e não se compara com uma execução oficial.
- O modelo recebeu só as fotos, o [prompt](../../prompts/v1_baseline.txt) e o formato de saída. As respostas originais estão em [leituras.json](leituras.json).

## sint_0009

<img src="fotos/sint_0009.jpg" width="480" alt="Placa sintética sint_0009">

**Placa inteira correta.** Destino: aprovada.

| Combustível | Na placa | Sonnet leu |
|---|---|---|
| gasolina comum | 5,89 | 5,89 |
| etanol | 3,86 | 3,86 |

## sint_0068

<img src="fotos/sint_0068.jpg" width="480" alt="Placa sintética sint_0068">

**Placa inteira correta.** Destino: aprovada.

| Combustível | Na placa | Sonnet leu |
|---|---|---|
| gasolina aditivada | 6,89 | 6,89 |
| etanol | 3,93 | 3,93 |
| diesel S10 | 6,11 | 6,11 |

## sint_0071

<img src="fotos/sint_0071.jpg" width="480" alt="Placa sintética sint_0071">

**Placa inteira correta.** Destino: revisão humana.

| Combustível | Na placa | Sonnet leu |
|---|---|---|
| gasolina comum à vista | 6,89 | 6,89 |
| gasolina comum no crédito | 7,09 | 7,09 |
| gasolina premium à vista | 6,89 | 6,89 |
| gasolina premium no crédito | 6,99 | 6,99 |
| etanol à vista | 3,78 | 3,78 |
| etanol no crédito | 3,88 | 3,88 |

Leitura certa. Uma regra de validação estranhou a gasolina premium mais barata que a comum no crédito.

## sint_0090

<img src="fotos/sint_0090.jpg" width="480" alt="Placa sintética sint_0090">

**Placa inteira correta.** Destino: aprovada.

| Combustível | Na placa | Sonnet leu |
|---|---|---|
| gasolina aditivada | 7,21 | 7,21 |
| etanol | 4,70 | 4,70 |
| diesel S500 | 5,78 | 5,78 |

## sint_0104

<img src="fotos/sint_0104.jpg" width="480" alt="Placa sintética sint_0104">

**Placa inteira correta.** Destino: aprovada.

| Combustível | Na placa | Sonnet leu |
|---|---|---|
| gasolina comum | 6,69 | 6,69 |
| etanol | 4,59 | 4,59 |

## sint_0105

<img src="fotos/sint_0105.jpg" width="480" alt="Placa sintética sint_0105">

**Placa inteira correta.** Destino: aprovada.

| Combustível | Na placa | Sonnet leu |
|---|---|---|
| gasolina aditivada | 6,83 | 6,83 |
| diesel S10 | 6,38 | 6,38 |
| diesel S500 aditivado | 6,88 | 6,88 |

## sint_0164

<img src="fotos/sint_0164.jpg" width="480" alt="Placa sintética sint_0164">

**Placa inteira correta.** Destino: aprovada.

| Combustível | Na placa | Sonnet leu |
|---|---|---|
| gasolina comum | 6,28 | 6,28 |
| gasolina aditivada | 6,43 | 6,43 |
| etanol | 4,24 | 4,24 |
| diesel S10 | 6,06 | 6,06 |

## sint_0169

<img src="fotos/sint_0169.jpg" width="480" alt="Placa sintética sint_0169">

**Placa inteira correta.** Destino: pedir nova foto.

Sem preços na placa e nenhum preço lido.

A placa não tem preços, e o modelo não inventou nenhum.

## sint_0188

<img src="fotos/sint_0188.jpg" width="480" alt="Placa sintética sint_0188">

**Contada como erro.** Destino: pedir nova foto.

| Combustível | Na placa | Sonnet leu |
|---|---|---|
| gasolina aditivada | ilegível | - |
| etanol aditivado | ilegível | - |
| diesel S10 | ilegível | - |
| não identificado | - | ilegível |
| não identificado | - | ilegível |
| não identificado | - | ilegível |

Os 3 preços estão ilegíveis, e o modelo recusou todos. A pontuação conta como erro porque ele não identificou os combustíveis, mas os nomes também estão ilegíveis. É uma limitação da pontuação.

## sint_0190

<img src="fotos/sint_0190.jpg" width="480" alt="Placa sintética sint_0190">

**Placa inteira correta.** Destino: aprovada.

| Combustível | Na placa | Sonnet leu |
|---|---|---|
| gasolina comum à vista | 7,14 | 7,14 |
| gasolina comum no crédito | 7,44 | 7,44 |
| gasolina aditivada à vista | 7,93 | 7,93 |
| gasolina aditivada no crédito | 8,03 | 8,03 |
| etanol à vista | 4,40 | 4,40 |
| etanol no crédito | 4,50 | 4,50 |
