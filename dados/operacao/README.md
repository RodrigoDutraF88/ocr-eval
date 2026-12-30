# Fotos da operação

Coloque as imagens em `fotos\` e o gabarito em `gabarito.csv`, nesta pasta. Depois, use `--conjunto operacao` nos comandos. Nada aqui vai para o git, só este arquivo.

## Formato do gabarito.csv

UTF-8, separado por vírgula, uma linha por preço:

```csv
foto_id,arquivo,posto_id,combustivel,condicao,preco,legivel,tipo_placa,dificuldades,particao,data_foto,recorte
sr_0001,fotos/sr_0001.jpg,posto_017,gasolina_comum,a_vista,6.29,sim,led,noite;reflexo,dev,2026-11-03,
sr_0001,fotos/sr_0001.jpg,posto_017,etanol,a_vista,,nao,led,noite;reflexo,dev,2026-11-03,
sr_0002,fotos/sr_0002.jpg,posto_022,nenhum,,,,,,teste,2026-11-04,
```

| Campo | Como preencher |
|---|---|
| foto_id | único por foto, repetido em todas as linhas dela |
| arquivo | caminho a partir desta pasta |
| posto_id | o mesmo posto fica sempre na mesma partição |
| combustivel | gasolina_comum, gasolina_aditivada, gasolina_premium, etanol, etanol_aditivado, diesel_s10, diesel_s10_aditivado, diesel_s500, diesel_s500_aditivado, gnv, outro. Foto sem preço: `nenhum` |
| condicao | a_vista, credito, debito, app_ou_fidelidade, prazo, nao_informada |
| preco | com ponto e com as casas que aparecem na placa; vazio se ilegível |
| legivel | sim ou nao, na opinião de uma pessoa |
| tipo_placa | led, impressa, pintada, lona, bomba |
| dificuldades | noite, brilho_led, segmento_apagado, reflexo, chuva, desfoque, angulo, distancia, placa_cortada, compressao, oclusao; várias separadas por `;` |
| particao | dev ou teste |
| data_foto | opcional, AAAA-MM-DD ou AAAA. Sem ela, a regra de faixa de preço não se aplica |
| recorte | opcional, `x;y;largura;altura` da placa em pixels |

O programa recusa o arquivo inteiro se houver linha inválida e mostra quais são.

## Cuidados

- **Use fotos conferidas por uma pessoa.** As aprovadas automaticamente não servem: são leituras do próprio modelo atual.
- **Reanote uma amostra sem ver a leitura do modelo.** Mesmo as fotos conferidas pelo admin podem ter viés, porque ele já tinha visto a resposta.
- **Separe dois grupos em pastas diferentes.** Esta pasta recebe a amostra **aleatória**, que mede o erro real da operação. Os **casos difíceis**, que servem para comparar modelos, vão para `dados\operacao_dificeis\`. Assim os dois nunca entram no mesmo percentual.
- **Busque cerca de 500 fotos**, variando unidade, cidade, horário e tipo de placa.
- **Metadados:** a cópia enviada à API já sai sem GPS e sem os outros metadados. Se precisar deles, guarde em separado.
- **Rostos e placas de carro:** desfoque antes de colocar a foto aqui. O programa ainda não faz isso.
- **Use somente API paga.** No plano gratuito do Gemini, o Google pode usar os dados para melhorar os produtos dele.
