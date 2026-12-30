import pytest
from conftest import foto, lido, real, resposta

from ocr_eval import metricas as m
from ocr_eval import pontuar as p
from ocr_eval.validacao import decidir


def registros(braco, leituras, custo=0.001, latencia=1000):
    """leituras: preço lido do etanol em cada foto (o certo é 4.19); None = falha do provedor."""
    saida = []
    for n, preco in enumerate(leituras):
        f = foto(real("etanol", "4.19"), foto_id=f"f{n}")
        texto = None if preco is None else resposta(lido("etanol", preco if preco != "recusa" else None))
        saida.append(m.Registro(braco, f, 0, p.pontuar_foto(f, texto), custo, latencia))
    return saida


def test_taxas_principais():
    r = m.principais(registros("a", ["4.19"] * 6 + ["4.79"] * 2 + ["recusa"] + [None]))
    assert r["placa_correta"].valor == 0.6
    assert r["erro_silencioso_foto"].valor == 0.2
    assert r["cobertura"].valor == 0.8
    assert r["erro_entre_aprovadas"].valor == 0.25
    assert r["placa_correta"].fotos == 10  # recusa e falha continuam na conta
    assert r["placa_correta"].baixo < 0.6 < r["placa_correta"].alto


def test_zero_erros_em_300_fotos_ainda_admite_um_por_cento():
    t = m.principais(registros("a", ["4.19"] * 300))["erro_silencioso_foto"]
    assert t.valor == 0 and t.alto == pytest.approx(0.01, abs=0.0005)


def test_repeticoes_nao_encolhem_o_intervalo():
    base = registros("a", ["4.19"] * 10 + ["4.79"] * 10)
    repetidos = [m.Registro(r.braco, r.foto, k, r.pontuacao) for r in base for k in range(5)]
    uma, cinco = (m.principais(x)["placa_correta"] for x in (base, repetidos))
    assert (uma.baixo, uma.alto) == (cinco.baixo, cinco.alto)
    assert m.consistencia(repetidos)["proporcao"] == 1


def test_mcnemar_exato():
    assert m.mcnemar(0, 0) == 1
    assert m.mcnemar(5, 5) == 1
    assert m.mcnemar(0, 6) == pytest.approx(0.03125)
    assert m.mcnemar(1, 9) == pytest.approx(0.021484375)


def test_diferenca_pequena_e_empate_e_grande_nao():
    base = registros("ref", ["4.79"] * 12 + ["4.19"] * 28)
    igual = registros("quase", ["4.79"] * 11 + ["4.19"] * 29)
    melhor = registros("melhor", ["4.19"] * 40)
    vereditos = {(c["b"], c["metrica"]): c["veredito"]
                 for c in m.comparacoes({"ref": base, "quase": igual, "melhor": melhor}, "ref", 0.05)}
    assert vereditos["quase", "placa_correta"] == "empate com esta amostra"
    assert vereditos["melhor", "placa_correta"] == "melhor acerta mais placas"
    assert vereditos["melhor", "erro_silencioso"] == "ref erra mais em silêncio"


def test_dupla_so_deixa_passar_erro_quando_os_dois_erram_igual():
    a = registros("a", ["4.19", "4.79", "4.79", "4.19"])
    b = registros("b", ["4.19", "4.79", "4.69", None])
    r = m.principais(m.dupla(a, b))
    assert r["cobertura"].valor == 0.5
    assert r["erro_silencioso_foto"].valor == 0.25


def test_cascata_soma_custo_e_latencia_so_quando_chama_o_segundo():
    barato = registros("barato", ["4.19", "4.79", "recusa"], custo=0.001, latencia=1000)
    caro = registros("caro", ["4.19", "4.19", "4.19"], custo=0.01, latencia=4000)
    r = m.cascata(barato, caro)
    assert [x.custo_usd for x in r] == pytest.approx([0.001, 0.001, 0.011])
    assert [x.latencia_ms for x in r] == [1000, 1000, 5000]
    # o erro que as regras não barram no barato continua escapando
    assert m.principais(r)["erro_silencioso_foto"].num == 1


def test_acerto_por_digito_e_maior_que_por_placa():
    a = m.apoio(registros("a", ["4.79", "4.19"]))
    assert a["acerto_por_digito"].valor == pytest.approx(5 / 6)
    assert a["acerto_por_preco"].valor == 0.5


def test_confusoes():
    assert m.confusoes(registros("a", ["4.79", "4.79", "4.18"])) == {("1", "7"): 2, ("9", "8"): 1}


def leitura(*precos):
    return p.interpretar(resposta(*precos))


def test_regras_faixa_so_vale_com_data_recente():
    antiga = leitura(lido("gasolina_comum", "2.49"))
    assert decidir(antiga, "2026-05-01").destino == "admin"
    assert decidir(antiga, "2007").aprovada
    assert decidir(antiga, "").aprovada


def test_regras_casas_historico_e_relacoes():
    assert decidir(leitura(lido("etanol", "4.199")), "2026").destino == "admin"
    assert decidir(leitura(lido("etanol", "4.190")), "2026").aprovada
    ultimo = {("etanol", "nao_informada"): m.ler_preco("3.19")}
    assert decidir(leitura(lido("etanol", "4.19")), "2026", ultimo).destino == "admin"
    d = decidir(leitura(lido("gasolina_comum", "6.29"), lido("gasolina_aditivada", "6.19")), "2026")
    assert "aditivada" in d.motivos[0]
    assert decidir(leitura(lido("etanol", "9.99")), "2026", com_regras=False).aprovada
