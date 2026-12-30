"""Planejamento, travas de segurança, pontes do Promptfoo e critério de decisão."""

import csv
import importlib.util
import json

import pytest
from conftest import foto, lido, real, resposta
from PIL import Image

from ocr_eval import configuracao, executar, provedores
from ocr_eval.__main__ import main
from ocr_eval.conclusao import avaliar_candidatos, taxa_texto
from ocr_eval.esquema import CAMPOS_GABARITO, ler_gabarito
from ocr_eval.metricas import Registro, comparacoes, operacao, principais, taxa
from ocr_eval.pontuar import INVENTADO, OMITIDO, pontuar_foto
from ocr_eval.provedores import RespostaAPI


def ponte(nome):
    spec = importlib.util.spec_from_file_location(nome, configuracao.PROMPTFOO / f"{nome}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture
def conjunto(tmp_path):
    """Três fotos em dev e uma em teste, no conjunto "operacao"."""
    pasta = tmp_path / "dados" / "operacao"
    (pasta / "fotos").mkdir(parents=True)
    with (pasta / "gabarito.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, CAMPOS_GABARITO, restval="")
        w.writeheader()
        for i, particao in enumerate(["dev", "dev", "dev", "teste"]):
            Image.new("RGB", (320, 240), (i * 40, 90, 90)).save(pasta / f"fotos/f{i}.jpg")
            for combustivel, preco in (("gasolina_comum", "6.29"), ("etanol", "4.19"), ("gnv", "")):
                w.writerow({"foto_id": f"f{i}", "arquivo": f"fotos/f{i}.jpg", "posto_id": f"p{i}", "combustivel": combustivel,
                            "condicao": "nao_informada", "preco": preco, "legivel": "sim" if preco else "nao",
                            "tipo_placa": "led", "particao": particao, "data_foto": "2026"})
    return "operacao"


# -------------------------------------------------------------------- asserção = pontuar.py
@pytest.mark.parametrize("texto", [
    resposta(lido("gasolina_comum", "6.29"), lido("etanol", "4.19"), lido("gnv", None)),   # tudo certo
    resposta(lido("gasolina_comum", "6.29"), lido("etanol", "4.79"), lido("gnv", None)),   # dígito errado
    resposta(lido("gasolina_comum", "4.19"), lido("etanol", "6.29"), lido("gnv", "4.99")),  # troca e chute
    resposta(lido("gasolina_comum", "6.29"), lido("diesel_s10", "5.99")),                  # omitido e inventado
    resposta(placa=False, refazer=True),
    "não consegui ler", "", '{"precos": []}',
])
def test_assercao_igual_a_pontuar(conjunto, texto):
    a = ponte("assercao").get_assert(texto, {"config": {"conjunto": conjunto}, "vars": {"foto": "f0"}})
    x = pontuar_foto(ler_gabarito(configuracao.pasta_dados() / conjunto)["f0"], texto)
    assert a["pass"] is x.placa_correta and a["score"] == float(x.placa_correta) and a["reason"] == x.resumo()
    assert a["named_scores"] == {
        "placa_correta": float(x.placa_correta), "erros_silenciosos": x.erros_silenciosos(),
        "precos_omitidos": x.contar(OMITIDO), "precos_inventados": x.contar(INVENTADO)}


def test_assercao_aceita_saida_ja_convertida_em_objeto(conjunto):
    texto = resposta(lido("gasolina_comum", "6.29"), lido("etanol", "4.19"), lido("gnv", None))
    a = ponte("assercao").get_assert(json.loads(texto), {"config": {"conjunto": conjunto}, "vars": {"foto": "f0"}})
    assert a["pass"] is True


# ------------------------------------------------------------------------- provedor
class Contador:
    chamadas = 0

    def ler(self, pedido):
        self.chamadas += 1
        return RespostaAPI(resposta(lido("etanol", "4.19")), 1000, 200, 500)


def _chamar(conjunto, tmp_path, prompt=None):
    braco = {"nome": "b", "modelo": "claude-haiku-5-5", "prompt": "v1_baseline"}
    opcoes = {"config": {"braco": braco, "conjunto": conjunto, "pasta_execucao": str(tmp_path / "x"), "sem_cache": True}}
    return ponte("provedor").call_api(prompt or configuracao.texto_prompt("v1_baseline"), opcoes,
                                      {"vars": {"foto": "f0"}, "repeatIndex": 2})


def test_limite_de_gasto_vale_para_quem_roda_o_promptfoo_direto(conjunto, tmp_path, monkeypatch):
    falso = Contador()
    monkeypatch.setattr(provedores, "obter", lambda *a: falso)
    monkeypatch.setenv("ORCAMENTO_MAX_USD", "0.000001")
    assert "OrcamentoEsgotado" in _chamar(conjunto, tmp_path)["error"] and falso.chamadas == 0
    monkeypatch.setenv("ORCAMENTO_MAX_USD", "5")
    r = _chamar(conjunto, tmp_path)
    assert falso.chamadas == 1 and r["cost"] > 0 and r["cached"] is False
    assert r["tokenUsage"]["total"] == 1200 and r["metadata"]["repeticao"] == 2


def test_quebra_de_linha_do_windows_nao_muda_o_prompt(conjunto, tmp_path, monkeypatch):
    monkeypatch.setattr(provedores, "obter", lambda *a: Contador())
    assert "output" in _chamar(conjunto, tmp_path, configuracao.texto_prompt("v1_baseline").replace("\n", "\r\n") + "\r\n")


def test_prompt_diferente_do_arquivo_e_recusado(conjunto, tmp_path):
    assert "não é igual" in _chamar(conjunto, tmp_path, prompt="outro texto")["error"]


# --------------------------------------------------------------------------- travas
def test_trocar_de_conjunto_so_muda_o_argumento(conjunto):
    plano = executar.planejar("simulado", conjunto)
    assert plano["fotos"] == ["f0", "f1", "f2"] and plano["simulado"]


def test_particao_de_teste_exige_final(conjunto, capsys):
    with pytest.raises(SystemExit, match="--final"):
        main(["executar", "--experimento", "simulado", "--conjunto", conjunto, "--particao", "teste"])
    assert "Rodando" not in capsys.readouterr().out


def test_execucao_paga_nao_roda_sem_autorizacao(conjunto, monkeypatch):
    monkeypatch.setattr(provedores, "obter", lambda *a: Contador())
    with pytest.raises(SystemExit, match="autorizo-gasto"):
        executar.executar(executar.planejar("piloto", conjunto))
    assert not configuracao.pasta_resultados().exists()


def test_nao_mistura_simulado_com_real(conjunto, monkeypatch):
    monkeypatch.setattr(configuracao, "experimento", lambda _: {"bracos": [
        {"nome": "a", "modelo": "simulado-barato", "prompt": "v1_baseline"},
        {"nome": "b", "modelo": "claude-haiku-5-5", "prompt": "v1_baseline"}]})
    with pytest.raises(SystemExit, match="misturar"):
        executar.planejar("qualquer", conjunto)


def test_repeticao_desliga_o_cache(conjunto):
    plano = executar.planejar("simulado_consistencia", conjunto)
    assert plano["repeticoes"] == 5 and plano["sem_cache"]


def test_estimativa_soma_fotos_e_repeticoes(conjunto):
    linhas = executar.estimar(executar.planejar("comparacao_modelos", conjunto))
    assert all(x["chamadas"] == 3 and 0 < x["tipico"] < x["maximo"] for x in linhas)


# ------------------------------------------------------------------ critério de decisão
def _resumo(erros_ref, erros_novo, custo=0.001, latencia=2000, n=60):
    """Cada foto em erros_* tem um dígito errado que passa pelas regras."""
    def registros(nome, erros):
        fs = [foto(real("etanol", "4.19"), foto_id=f"f{i}") for i in range(n)]
        return [Registro(nome, f, 0, pontuar_foto(f, resposta(lido("etanol", "4.79" if i in erros else "4.19"))), custo, latencia)
                for i, f in enumerate(fs)]
    bracos = {"ref": registros("ref", erros_ref), "novo": registros("novo", erros_novo)}
    return {"comparacoes": comparacoes(bracos, "ref", 0.05),
            "bracos": {k: {"principais": principais(v), "operacao": operacao(v)} for k, v in bracos.items()}}


@pytest.mark.parametrize("ref,novo,extras,passa", [
    (range(12), [], {}, True),
    (range(3), [], {}, False),                        # melhora pequena: empate com esta amostra
    ([], range(12), {}, False),                       # piora
    (range(12), [], {"custo": 0.02}, False),          # US$ 20 por mil fotos
    (range(12), [], {"latencia": 15000}, False),
])
def test_criterio_de_decisao(ref, novo, extras, passa):
    [c] = avaliar_candidatos(_resumo(set(ref), set(novo), **extras), "ref")
    assert c["aprovado"] is passa


def test_zero_erros_nunca_aparece_sozinho():
    rs = [Registro("a", foto(foto_id=f"f{i}"), 0, pontuar_foto(foto(), resposta(placa=False))) for i in range(300)]
    texto = taxa_texto(taxa(rs, lambda x: x.erros_silenciosos() > 0))
    assert texto == "0 em 300 fotos (até 1,0% ainda é possível)"
