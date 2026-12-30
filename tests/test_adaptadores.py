"""Adaptadores reais contra um servidor falso local: o SDK oficial roda, a internet não."""

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import lido, resposta

from ocr_eval import configuracao, provedores
from ocr_eval.esquema import Leitura, esquema_json
from ocr_eval.pontuar import interpretar
from ocr_eval.provedores import ErroProvedor, ErroTransitorio, Pedido
from ocr_eval.provedores.base import erro_http

CERTA = resposta(lido("etanol", "4.19"), lido("gnv", None))
SONNET, GEMINI = "claude-sonnet-5-6", "gemini-4-hydrogen"


def corpo_sonnet(texto=CERTA, parada="end_turn"):
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": SONNET, "stop_reason": parada, "stop_sequence": None,
            "content": [{"type": "thinking", "thinking": "", "signature": "x"}, {"type": "text", "text": texto}],
            "usage": {"input_tokens": 1500, "output_tokens": 300}}


def corpo_gemini(texto=CERTA, parada="completed"):
    return {"id": "int_1", "model": GEMINI, "status": parada, "created": "2026-12-30T12:00:00Z",
            "steps": [{"type": "thought", "signature": "x"},
                      {"type": "model_output", "content": [{"type": "text", "text": texto}]}],
            "usage": {"total_input_tokens": 1500, "total_output_tokens": 200, "total_thought_tokens": 100, "total_tokens": 1800}}


CASOS = {SONNET: corpo_sonnet, GEMINI: corpo_gemini}


@pytest.fixture
def servidor(monkeypatch):
    """Responde sempre (status, corpo) e guarda os pedidos recebidos."""
    class Falso(BaseHTTPRequestHandler):
        status, corpo, recebidos = 200, {}, []

        def do_POST(self):
            dados = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            Falso.recebidos.append((self.path, dict(self.headers), dados))
            saida = json.dumps(Falso.corpo).encode()
            self.send_response(Falso.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(saida)))
            self.end_headers()
            self.wfile.write(saida)

        def log_message(self, *a):
            pass

    s = ThreadingHTTPServer(("127.0.0.1", 0), Falso)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{s.server_port}"
    for nome in ("ANTHROPIC", "GEMINI"):
        monkeypatch.setenv(f"{nome}_API_KEY", "chave-falsa")
        monkeypatch.setenv(f"{nome}_BASE_URL", url)
    provedores.esquecer()
    yield Falso
    provedores.esquecer()
    s.shutdown()


def ler(id_modelo):
    return provedores.obter(id_modelo, configuracao.modelo(id_modelo)).ler(Pedido(b"\xff\xd8foto", "o prompt", "f1", "c"))


@pytest.mark.parametrize("modelo", CASOS)
def test_leitura_certa(servidor, modelo):
    servidor.corpo = CASOS[modelo]()
    r = ler(modelo)
    assert interpretar(r.texto).precos[0].preco == "4.19"
    assert (r.tokens_entrada, r.tokens_saida) == (1500, 300)      # o raciocínio entra no custo dos dois
    assert r.latencia_ms > 0 and "chave-falsa" not in json.dumps(r.bruto)


def test_pedido_do_sonnet(servidor):
    servidor.corpo = corpo_sonnet()
    ler(SONNET)
    [(caminho, cabecalhos, d)] = servidor.recebidos
    assert caminho == "/v1/messages" and d["model"] == SONNET and d["max_tokens"] == 4000
    imagem, texto = d["messages"][0]["content"]
    assert base64.b64decode(imagem["source"]["data"]) == b"\xff\xd8foto" and texto["text"] == "o prompt"
    assert d["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": esquema_json()}}
    assert not {"temperature", "top_p", "top_k", "thinking"} & d.keys()      # o Sonnet 5.6 recusa


def test_pedido_do_gemini(servidor):
    servidor.corpo = corpo_gemini()
    ler(GEMINI)
    [(caminho, cabecalhos, d)] = servidor.recebidos
    assert caminho.endswith("/interactions") and d["model"] == GEMINI
    assert d["store"] is False
    imagem, texto = d["input"][0]["content"]            # o SDK embrulha a lista em um "user_input"
    assert base64.b64decode(imagem["data"]) == b"\xff\xd8foto" and texto["text"] == "o prompt"
    assert d["response_format"]["schema"] == esquema_json()
    assert d["generation_config"] == {"max_output_tokens": 4000, "thinking_level": "low"}


@pytest.mark.parametrize("modelo", CASOS)
@pytest.mark.parametrize("status,tipo,cobrado", [
    (429, ErroTransitorio, False), (503, ErroTransitorio, False), (500, ErroTransitorio, None),
    (400, ErroProvedor, False), (401, ErroProvedor, False)])
def test_erros_http(servidor, modelo, status, tipo, cobrado):
    servidor.status = status
    servidor.corpo = {"error": {"type": "x", "code": "x", "message": "deu errado"}}
    with pytest.raises(ErroProvedor) as e:
        ler(modelo)
    assert type(e.value) is tipo and e.value.cobrado is cobrado and str(status) in str(e.value)
    assert len(servidor.recebidos) == 1                 # o SDK não tenta de novo por conta própria
    assert "chave-falsa" not in str(e.value)


@pytest.mark.parametrize("modelo,parada", [(SONNET, "schema_enforcement_failed"), (SONNET, "refusal"),
                                           (SONNET, "max_tokens"), (GEMINI, "incomplete"), (GEMINI, "failed")])
def test_parada_anormal_nunca_vira_leitura(servidor, modelo, parada):
    servidor.corpo = CASOS[modelo](parada=parada)       # mesmo que o texto pareça um JSON bom
    r = ler(modelo)
    assert parada in r.texto and r.tokens_saida == 300
    with pytest.raises(ValueError):
        interpretar(r.texto)


def test_gemini_sem_contagem_de_tokens_mantem_a_reserva(servidor):
    servidor.corpo = {k: v for k, v in corpo_gemini().items() if k != "usage"}
    with pytest.raises(ErroProvedor) as e:
        ler(GEMINI)
    assert e.value.cobrado is None


def test_resposta_200_ilegivel_mantem_a_reserva():
    assert erro_http(200, "corpo inválido").cobrado is None


@pytest.mark.parametrize("modelo", CASOS)
def test_servidor_fora_do_ar(servidor, modelo, monkeypatch):
    for nome in ("ANTHROPIC", "GEMINI"):
        monkeypatch.setenv(f"{nome}_BASE_URL", "http://127.0.0.1:9")
    provedores.esquecer()
    with pytest.raises(ErroTransitorio) as e:
        ler(modelo)
    assert e.value.cobrado is None                      # sem resposta, não dá para saber


@pytest.mark.parametrize("modelo,chave", [(SONNET, "ANTHROPIC_API_KEY"), (GEMINI, "GEMINI_API_KEY")])
def test_sem_chave_avisa_antes_de_executar(modelo, chave, monkeypatch):
    monkeypatch.setattr(configuracao, "variavel", lambda nome, padrao=None: padrao)
    provedores.esquecer()
    with pytest.raises(ErroProvedor, match=chave):
        provedores.obter(modelo, configuracao.modelo(modelo))


def test_esquema_enviado_combina_com_a_validacao():
    e = esquema_json()
    item = e["properties"]["precos"]["items"]
    assert set(e["properties"]) == set(e["required"]) == set(Leitura.model_fields)
    assert e["additionalProperties"] is item["additionalProperties"] is False
    assert set(item["properties"]) == set(item["required"]) == set(json.loads(CERTA)["precos"][0])
