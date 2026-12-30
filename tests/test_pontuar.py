"""A parte mais perigosa do projeto: um erro aqui leva à escolha do modelo errado."""

from decimal import Decimal

import pytest
from conftest import foto, lido, real, resposta

from ocr_eval import pontuar as p
from ocr_eval.esquema import ler_preco

PLACA = foto(real("gasolina_comum", "6.29"), real("gasolina_aditivada", "6.49"), real("etanol", "4.19"))


def classes(resultado):
    return sorted(i.classe for i in resultado.itens)


def test_placa_toda_certa():
    r = p.pontuar_foto(PLACA, resposta(
        lido("etanol", "4.19"), lido("gasolina_comum", "6.29"), lido("gasolina_aditivada", "6.49")))
    assert r.placa_correta and r.decisao.aprovada
    assert classes(r) == [p.CERTO] * 3
    assert r.erros_silenciosos() == 0


def test_um_digito_errado_e_erro_silencioso():
    r = p.pontuar_foto(PLACA, resposta(
        lido("gasolina_comum", "6.29"), lido("gasolina_aditivada", "6.99"), lido("etanol", "4.19")))
    assert not r.placa_correta
    assert classes(r) == [p.CERTO, p.CERTO, p.PRECO_ERRADO]
    assert r.erros_silenciosos() == 1


def test_erro_barrado_pelas_regras_nao_e_silencioso():
    # aditivada lida mais barata que a comum: as regras mandam para o admin
    r = p.pontuar_foto(PLACA, resposta(
        lido("gasolina_comum", "6.29"), lido("gasolina_aditivada", "5.49"), lido("etanol", "4.19")))
    assert r.decisao.destino == "admin"
    assert r.erros_silenciosos() == 0
    assert r.erros_silenciosos(com_regras=False) == 1


def test_preco_certo_no_combustivel_errado_e_uma_troca_so():
    r = p.pontuar_foto(foto(real("diesel_s10", "6.09")), resposta(lido("diesel_s500", "6.09")))
    assert classes(r) == [p.COMBUSTIVEL_TROCADO]
    assert r.erros_silenciosos() == 1


def test_dois_combustiveis_invertidos_sao_duas_trocas():
    f = foto(real("diesel_s10", "6.09"), real("diesel_s500", "5.99"))
    r = p.pontuar_foto(f, resposta(lido("diesel_s10", "5.99"), lido("diesel_s500", "6.09")))
    assert classes(r) == [p.COMBUSTIVEL_TROCADO] * 2


def test_digito_errado_igual_a_outro_preco_ja_casado_nao_vira_troca():
    # aditivada lida como 6.29, que já é o preço (certo) da comum
    r = p.pontuar_foto(PLACA, resposta(
        lido("gasolina_comum", "6.29"), lido("gasolina_aditivada", "6.29"), lido("etanol", "4.19")))
    assert classes(r) == [p.CERTO, p.CERTO, p.PRECO_ERRADO]


def test_preco_omitido():
    r = p.pontuar_foto(PLACA, resposta(lido("gasolina_comum", "6.29"), lido("etanol", "4.19")))
    assert classes(r) == [p.CERTO, p.CERTO, p.OMITIDO]
    assert not r.placa_correta
    assert r.erros_silenciosos() == 0 and r.aprovada_incompleta()


def test_preco_inventado():
    r = p.pontuar_foto(PLACA, resposta(
        lido("gasolina_comum", "6.29"), lido("gasolina_aditivada", "6.49"), lido("etanol", "4.19"),
        lido("gnv", "4.99")))
    assert classes(r) == [p.CERTO] * 3 + [p.INVENTADO]
    assert not r.placa_correta and r.erros_silenciosos() == 1


def test_mesmo_preco_listado_duas_vezes_conta_um_inventado():
    r = p.pontuar_foto(foto(real("etanol", "4.19")), resposta(lido("etanol", "4.19"), lido("etanol", "4.19")))
    assert classes(r) == [p.CERTO, p.INVENTADO]


def test_ilegivel_recusado_e_acerto():
    f = foto(real("etanol", None), real("gasolina_comum", "6.29"))
    r = p.pontuar_foto(f, resposta(lido("etanol", None), lido("gasolina_comum", "6.29")))
    assert classes(r) == [p.CERTO, p.RECUSA_CORRETA]
    assert r.placa_correta
    assert r.decisao.destino == "admin"  # certo, mas precisa de gente


def test_ilegivel_adivinhado_e_erro_silencioso():
    f = foto(real("etanol", None), real("gasolina_comum", "6.29"))
    r = p.pontuar_foto(f, resposta(lido("etanol", "4.19"), lido("gasolina_comum", "6.29")))
    assert classes(r) == [p.CERTO, p.ILEGIVEL_ADIVINHADO]
    assert r.erros_silenciosos() == 1 and not r.placa_correta


def test_ilegivel_nao_mencionado_deixa_a_placa_incompleta():
    f = foto(real("etanol", None), real("gasolina_comum", "6.29"))
    r = p.pontuar_foto(f, resposta(lido("gasolina_comum", "6.29")))
    assert classes(r) == [p.CERTO, p.ILEGIVEL_OMITIDO]
    assert not r.placa_correta and r.aprovada_incompleta()


def test_recusa_indevida():
    r = p.pontuar_foto(foto(real("etanol", "4.19")), resposta(lido("etanol", None)))
    assert classes(r) == [p.RECUSA_INDEVIDA]
    assert not r.placa_correta and r.erros_silenciosos() == 0


@pytest.mark.parametrize("preco,legivel", [(None, True), ("4.19", False)])
def test_sem_valor_ou_marcado_ilegivel_conta_como_recusa(preco, legivel):
    r = p.pontuar_foto(foto(real("etanol", "4.19")), resposta(lido("etanol", preco, legivel=legivel)))
    assert classes(r) == [p.RECUSA_INDEVIDA]
    assert not r.decisao_sem_regras.aprovada


def test_a_vista_e_credito_trocados():
    f = foto(real("etanol", "4.19", "a_vista"), real("etanol", "4.39", "credito"))
    r = p.pontuar_foto(f, resposta(lido("etanol", "4.39", "a_vista"), lido("etanol", "4.19", "credito")))
    assert classes(r) == [p.CONDICAO_TROCADA] * 2
    assert not r.placa_correta
    assert r.erros_silenciosos(com_regras=False) == 2
    assert r.erros_silenciosos() == 0  # crédito mais barato que à vista é barrado


def test_condicao_trocada_com_preco_errado_nao_vira_inventado_mais_omitido():
    r = p.pontuar_foto(foto(real("etanol", "4.19", "a_vista")), resposta(lido("etanol", "4.79", "credito")))
    assert classes(r) == [p.PRECO_ERRADO]
    assert r.itens[0].condicao_diferente


@pytest.mark.parametrize("texto", ["6,29", "6.29", "6.290", "6,290", "R$ 6,29"])
def test_equivalencia_de_formato(texto):
    r = p.pontuar_foto(foto(real("gasolina_comum", "6.29")), resposta(lido("gasolina_comum", texto)))
    assert classes(r) == [p.CERTO] and r.placa_correta
    assert r.itens[0].formato_divergente == ("290" in texto)


@pytest.mark.parametrize("texto", ["6.299", "6.2", "62.9", "629", "6.28"])
def test_valores_diferentes_nao_sao_equivalentes(texto):
    r = p.pontuar_foto(foto(real("gasolina_comum", "6.29")), resposta(lido("gasolina_comum", texto)))
    assert classes(r) == [p.PRECO_ERRADO]


def test_ler_preco():
    assert ler_preco("6,29") == Decimal("6.29")
    assert [ler_preco(t) for t in (None, "", "abc", "6 29", "6.29.1", "-6.29")] == [None] * 6


def test_preco_fora_do_formato_nunca_e_aprovado():
    r = p.pontuar_foto(foto(real("etanol", "4.19")), resposta(lido("etanol", "4.1?")))
    assert classes(r) == [p.PRECO_ERRADO] and r.decisao.destino == "admin"


def test_foto_sem_placa():
    sem = foto()
    certo = p.pontuar_foto(sem, resposta(placa=False))
    assert certo.placa_correta and certo.decisao.destino == "nova_foto"
    inventou = p.pontuar_foto(sem, resposta(lido("etanol", "4.19")))
    assert not inventou.placa_correta and inventou.erros_silenciosos() == 1


@pytest.mark.parametrize("texto", [
    "não consegui ler", '{"placa_visivel": true', "[]", "{}",
    '{"placa_visivel": true, "precos": [{"combustivel": "querosene"}], "problemas_foto": [], "refazer_foto": false}'])
def test_json_invalido_conta_contra_o_modelo(texto):
    r = p.pontuar_foto(PLACA, texto)
    assert r.situacao == p.JSON_INVALIDO
    assert not r.placa_correta and not r.decisao.aprovada
    assert classes(r) == [p.OMITIDO] * 3


def test_json_dentro_de_bloco_de_codigo_e_aceito():
    r = p.pontuar_foto(foto(real("etanol", "4.19")), "```json\n" + resposta(lido("etanol", "4.19")) + "\n```")
    assert r.placa_correta


def test_falha_do_provedor_nao_vira_acerto_nem_em_foto_sem_placa():
    for f in (PLACA, foto()):
        r = p.pontuar_foto(f, None, erro_provedor="HTTP 503")
        assert r.situacao == p.FALHA_PROVEDOR
        assert not r.placa_correta and not r.decisao.aprovada


def test_nada_some_nem_duplica_ao_casar():
    f = foto(real("etanol", "4.19", "a_vista"), real("etanol", None, "credito"), real("gnv", "4.99"))
    r = p.pontuar_foto(f, resposta(
        lido("etanol", "4.99", "a_vista"), lido("gnv", "4.19"), lido("outro", "1.00"), lido("etanol", None, "credito")))
    assert sum(i.real is not None for i in r.itens) == 3
    assert sum(i.lido is not None for i in r.itens) == 4


def test_digitos():
    assert p.comparar_digitos("6.89", "6.69") == (2, 3, [("8", "6")])
    assert p.comparar_digitos("6.29", "6.29") == (3, 3, [])
    assert p.comparar_digitos("6.29", "6.2")[:2] == (2, 3)
