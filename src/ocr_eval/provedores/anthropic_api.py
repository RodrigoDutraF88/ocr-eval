"""Adaptador dos modelos Claude (Messages API, saída estruturada).

Documentação: https://platform.claude.com/docs/en/build-with-claude/structured-outputs
"""

from __future__ import annotations

import base64
import time

import anthropic

from .. import configuracao
from ..esquema import esquema_json
from .base import TEMPO_LIMITE_S, ErroProvedor, Pedido, RespostaAPI, erro_http, exigir_chave, texto_ou_parada


class Anthropic:
    def __init__(self, id_modelo: str, modelo: dict):
        self.id, self.modelo = id_modelo, modelo
        self.cliente = anthropic.Anthropic(
            api_key=exigir_chave("ANTHROPIC_API_KEY"),
            base_url=configuracao.variavel("ANTHROPIC_BASE_URL", "https://api.anthropic.com"),
            timeout=TEMPO_LIMITE_S, max_retries=0)       # as novas tentativas ficam em leitura.py

    def ler(self, pedido: Pedido) -> RespostaAPI:
        p = self.modelo.get("parametros", {})
        extras = {"thinking": {"type": p["thinking"]}} if "thinking" in p else {}
        inicio = time.perf_counter()
        try:
            r = self.cliente.messages.create(
                model=self.id, max_tokens=self.modelo["max_tokens_saida"],
                messages=[{"role": "user", "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                 "data": base64.b64encode(pedido.imagem).decode()}},
                    {"type": "text", "text": pedido.prompt}]}],
                output_config={"effort": p["effort"], "format": {"type": "json_schema", "schema": esquema_json()}},
                **extras)
        except anthropic.APIStatusError as e:
            raise erro_http(e.status_code, str(e)) from e
        except anthropic.APIConnectionError as e:        # inclui tempo esgotado
            raise erro_http(None, str(e)) from e
        except anthropic.AnthropicError as e:
            raise ErroProvedor(str(e), cobrado=None) from e
        texto = "".join(b.text for b in r.content if b.type == "text")
        return RespostaAPI(
            texto=texto_ou_parada(texto, r.stop_reason, "end_turn"),
            tokens_entrada=r.usage.input_tokens, tokens_saida=r.usage.output_tokens,   # já inclui o raciocínio
            latencia_ms=round((time.perf_counter() - inicio) * 1000, 1),
            bruto=r.model_dump(mode="json"))
