"""Do gerador ao relatório, pelo Promptfoo de verdade, com o modelo simulado.

O simulado anota em cada resposta bruta o erro que introduziu. O relatório precisa
mostrar exatamente essa quantidade.
"""

import json
import re
from collections import Counter

import pytest

from ocr_eval import configuracao, executar, relatorio, resultados
from ocr_eval.gerador.conjunto import gerar

pytestmark = pytest.mark.e2e


def _brutas(pasta, braco):
    return [json.loads(a.read_text(encoding="utf-8")) for a in (pasta / "brutas").glob(f"{braco}__*.json")]


def _introduzidos(bruta) -> list[str]:
    """Erros que o simulado colocou de propósito na última resposta (ou a falha da API)."""
    return ["falha_api"] if bruta["erro"] else bruta["tentativas"][-1]["bruto"]["erros_injetados"]


def test_erro_introduzido_aparece_no_relatorio():
    gerar(40, 5, configuracao.pasta_dados() / "sintetico")
    plano = executar.planejar("simulado", "sintetico")
    id_execucao = executar.executar(plano)
    pasta = configuracao.pasta_resultados() / id_execucao
    n = len(plano["fotos"])

    relatorio.gerar(id_execucao)
    dados = json.loads((pasta / "pontuacao.json").read_text(encoding="utf-8"))
    html = (pasta / "relatorio.html").read_text(encoding="utf-8")

    # nenhuma leitura some, e o Promptfoo concorda com pontuar.py em todas
    assert len(dados["leituras"]) == 3 * n
    assert not [a for a in dados["avisos"] if "Promptfoo" in a or "não têm resposta" in a]

    houve = Counter()
    for braco in dados["bracos"]:
        brutas = _brutas(pasta, braco)
        assert len(brutas) == n
        com_erro = {b["foto_id"] for b in brutas if _introduzidos(b)}
        houve.update(e for b in brutas for e in set(_introduzidos(b)))
        lidas_errado = {x["foto_id"] for x in dados["leituras"] if x["braco"] == braco and not x["placa_correta"]}
        assert lidas_errado == com_erro

        placa = dados["bracos"][braco]["principais"]["placa_correta"]
        assert placa["valor"] == pytest.approx(1 - len(com_erro) / n)
        linha = re.search(rf"<td class=modelo>{braco}(?:<small>referência</small>)?</td>(.*?)</tr>", html).group(1)
        assert f"{n - len(com_erro)} de {n}" in linha
        assert dados["bracos"][braco]["apoio"]["falha_provedor"]["num"] == sum(bool(b["erro"]) for b in brutas)
    assert houve["digito"] and houve["adivinha_ilegivel"]          # o teste só vale se houve erro
    assert dados["bracos"]["simulado-perfeito"]["principais"]["placa_correta"]["valor"] == 1

    # arquivo único, marcado como simulado e com caminho até a resposta bruta
    assert "DADOS SIMULADOS" in html
    assert not re.search(r"(src|href)=[\"']?(https?:)?//", html)
    for ligacao in set(re.findall(r"href='(brutas/[^']+)'", html)):
        assert (pasta / ligacao).exists()

    # uma resposta que some vira falha, e o total de fotos não muda
    next((pasta / "brutas").glob("simulado-perfeito__*.json")).unlink()
    _, resumo = resultados.pontuar(id_execucao)
    perfeito = resumo["bracos"]["simulado-perfeito"]
    assert perfeito["principais"]["placa_correta"].den == n and perfeito["principais"]["placa_correta"].num == n - 1
    assert any("não têm resposta gravada" in a for a in resumo["avisos"])


def test_repeticoes_sao_chamadas_de_verdade():
    gerar(8, 9, configuracao.pasta_dados() / "sintetico")
    plano = executar.planejar("simulado_consistencia", "sintetico", maximo=2)
    pasta = configuracao.pasta_resultados() / executar.executar(plano)
    brutas = _brutas(pasta, "simulado-barato")
    assert Counter(b["repeticao"] for b in brutas) == {k: 2 for k in range(5)}
    assert not any(b["cache"] for b in brutas)
