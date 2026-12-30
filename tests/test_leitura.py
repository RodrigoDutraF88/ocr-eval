"""Orçamento, cache, novas tentativas e falhas do provedor."""

import json
import multiprocessing
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import foto, lido, real, resposta
from PIL import Image

from ocr_eval import configuracao, custo
from ocr_eval.leitura import ler_foto
from ocr_eval.orcamento import Orcamento, OrcamentoEsgotado
from ocr_eval.provedores import ErroProvedor, ErroTransitorio, RespostaAPI

CERTA = resposta(lido("etanol", "4.19"))
BRACO = {"nome": "b", "modelo": "gemini-2.5-flash-lite", "prompt": "v1_baseline"}


class Falso:
    """Devolve (ou levanta) os itens da fila, um por chamada; o último se repete."""

    def __init__(self, *fila):
        self.fila, self.chamadas = list(fila), 0

    def ler(self, pedido):
        item = self.fila[min(self.chamadas, len(self.fila) - 1)]
        self.chamadas += 1
        if isinstance(item, Exception):
            raise item
        return RespostaAPI(item, tokens_entrada=1000, tokens_saida=200, latencia_ms=500)


@pytest.fixture
def uma_foto(tmp_path):
    arquivo = tmp_path / "f1.jpg"
    Image.new("RGB", (640, 480), "white").save(arquivo)
    return foto(real("etanol", "4.19"), arquivo=arquivo)


def ler(f, falso, tmp_path, **extras):
    return ler_foto(f, BRACO, "teste", tmp_path / "exec", adaptador=falso, esperar=lambda s: None, **extras)


def test_cache_nao_cobra_duas_vezes(uma_foto, tmp_path):
    falso = Falso(CERTA)
    a, b = ler(uma_foto, falso, tmp_path), ler(uma_foto, falso, tmp_path)
    assert falso.chamadas == 1
    assert not a["cache"] and b["cache"]
    assert b["custo_cobrado_usd"] == 0 and b["custo_usd"] == a["custo_usd"] > 0
    assert Orcamento().gasto() == pytest.approx(a["custo_usd"])


def test_cache_com_chamadas_simultaneas_cobra_uma(uma_foto, tmp_path):
    falso = Falso(CERTA)
    with ThreadPoolExecutor(4) as t:
        rs = list(t.map(lambda _: ler(uma_foto, falso, tmp_path), range(4)))
    assert falso.chamadas == 1 and sum(not r["cache"] for r in rs) == 1


def test_sem_cache_chama_toda_vez(uma_foto, tmp_path):
    falso = Falso(CERTA)
    for k in range(5):
        ler(uma_foto, falso, tmp_path, repeticao=k, sem_cache=True)
    assert falso.chamadas == 5
    assert len(list((tmp_path / "exec/brutas").glob("*.json"))) == 5


def test_prompt_diferente_nao_usa_o_mesmo_cache(uma_foto, tmp_path):
    falso = Falso(CERTA)
    ler(uma_foto, falso, tmp_path, prompt="a")
    ler(uma_foto, falso, tmp_path, prompt="b")
    assert falso.chamadas == 2


def test_para_antes_de_passar_do_orcamento(uma_foto, tmp_path):
    maximo = custo.custo_maximo(configuracao.modelo(BRACO["modelo"]), configuracao.texto_prompt("v1_baseline"), 640, 480)
    falso = Falso(CERTA)
    r = ler(uma_foto, falso, tmp_path, orcamento=Orcamento(tmp_path / "g.json", maximo * .99))
    assert falso.chamadas == 0
    assert "OrcamentoEsgotado" in r["erro"]
    assert (tmp_path / "exec/brutas/b__f1__r0.json").exists()   # a recusa também fica registrada


def _disputar(args):
    arquivo, limite = args
    try:
        Orcamento(arquivo, limite).reservar(0.10, "x")
        return 1
    except OrcamentoEsgotado:
        return 0


def test_orcamento_com_processos_simultaneos(tmp_path):
    """Cabem 5 reservas de 0,10 em 0,55. Vinte tentativas em quatro processos: passam só 5."""
    arquivo = tmp_path / "g.json"
    with multiprocessing.get_context("spawn").Pool(4) as p:
        aceitas = sum(p.map(_disputar, [(arquivo, 0.55)] * 20, chunksize=1))
    assert aceitas == 5
    assert Orcamento(arquivo, 0.55).gasto() == pytest.approx(0.50)


def test_reserva_sem_ajuste_conta_como_gasto(tmp_path):
    o = Orcamento(tmp_path / "g.json", 1)
    chave = o.reservar(0.6, "caiu no meio")
    with pytest.raises(OrcamentoEsgotado):
        o.reservar(0.6, "outra")
    o.ajustar(chave, 0.1)
    o.reservar(0.6, "agora cabe")


def test_erro_429_tenta_de_novo_com_espera_crescente(uma_foto, tmp_path):
    esperas = []
    falso = Falso(ErroTransitorio("429"), ErroTransitorio("503"), CERTA)
    r = ler_foto(uma_foto, BRACO, "teste", tmp_path / "exec", adaptador=falso, esperar=esperas.append)
    assert r["erro"] is None and r["texto"] == CERTA
    assert falso.chamadas == 3 and esperas[1] > esperas[0]
    assert Orcamento().gasto() == pytest.approx(r["custo_usd"])   # tentativas não cobradas liberam a reserva


def test_falha_definitiva_vira_registro_com_erro_e_nao_vai_para_o_cache(uma_foto, tmp_path):
    r = ler(uma_foto, Falso(ErroProvedor("chave inválida")), tmp_path)
    assert "chave inválida" in r["erro"] and r["texto"] is None
    assert ler(uma_foto, Falso(CERTA), tmp_path)["erro"] is None


def test_cobranca_incerta_mantem_a_reserva(uma_foto, tmp_path):
    ler(uma_foto, Falso(ErroProvedor("tempo esgotado", cobrado=None)), tmp_path)
    assert Orcamento().gasto() > 0


def test_json_invalido_tenta_mais_uma_vez_e_cobra_as_duas(uma_foto, tmp_path):
    falso = Falso("não sei", CERTA)
    r = ler(uma_foto, falso, tmp_path)
    assert falso.chamadas == 2 and r["texto"] == CERTA
    assert "json_invalido" in r["tentativas"][0]
    assert r["custo_usd"] == pytest.approx(2 * r["tentativas"][0]["usd"]) and r["latencia_ms"] == 1000
    teimoso = Falso("não sei")
    assert ler(uma_foto, teimoso, tmp_path, prompt="outro")["texto"] == "não sei" and teimoso.chamadas == 2


def test_foto_corrompida_vira_erro(tmp_path):
    (tmp_path / "ruim.jpg").write_bytes(b"isto nao e uma imagem")
    r = ler(foto(arquivo=tmp_path / "ruim.jpg"), Falso(CERTA), tmp_path)
    assert r["erro"].startswith("foto:")


def test_metadados_nao_sao_enviados(tmp_path):
    from ocr_eval.preprocessamento import preparar
    exif = Image.Exif()
    exif[0x010F] = "CameraDoFulano"
    Image.new("RGB", (50, 50)).save(tmp_path / "e.jpg", exif=exif)
    assert b"CameraDoFulano" in (tmp_path / "e.jpg").read_bytes()
    assert b"CameraDoFulano" not in preparar(foto(arquivo=tmp_path / "e.jpg"), None)[0]


def test_registro_nao_guarda_chave(uma_foto, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "segredo-123")
    assert "segredo-123" not in json.dumps(ler(uma_foto, Falso(CERTA), tmp_path))


def test_tokens_de_imagem():
    claude = {"tipo": "claude_patches", "lado_max": 2576, "tokens_max": 4784}
    assert custo.tokens_imagem(claude, 1000, 1000) == 1296        # exemplo da documentação da Anthropic
    assert custo.tokens_imagem(claude, 1920, 1080) == 2691
    assert custo.tokens_imagem(claude, 3840, 2160) == 4784
    assert custo.tokens_imagem({"tipo": "gemini_blocos"}, 960, 540) == 1548   # exemplo do Google
