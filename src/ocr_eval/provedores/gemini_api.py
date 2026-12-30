"""Adaptador dos modelos Gemini (Interactions API, saída estruturada).

Documentação: https://aistudio.google.com/docs/interactions
"""

from __future__ import annotations

import base64
import time

from google import genai
from google.genai import types
from google.genai._interactions_errors import APIConnectionError, APIError   # a API pública não expõe estas classes

from .. import configuracao
from ..esquema import esquema_json
from .base import TEMPO_LIMITE_S, ErroProvedor, Pedido, RespostaAPI, erro_http, exigir_chave, texto_ou_parada


class Gemini:
    def __init__(self, id_modelo: str, modelo: dict):
        self.id, self.modelo = id_modelo, modelo
        self.cliente = genai.Client(
            api_key=exigir_chave("GEMINI_API_KEY"), vertexai=False,
            http_options=types.HttpOptions(
                base_url=configuracao.variavel("GEMINI_BASE_URL"), timeout=TEMPO_LIMITE_S * 1000,
                retry_options=types.HttpRetryOptions(attempts=1)))   # as novas tentativas ficam em leitura.py

    def ler(self, pedido: Pedido) -> RespostaAPI:
        inicio = time.perf_counter()
        try:
            r = self.cliente.interactions.create(
                model=self.id,
                input=[{"type": "image", "data": base64.b64encode(pedido.imagem).decode(), "mime_type": "image/jpeg"},
                       {"type": "text", "text": pedido.prompt}],
                response_format={"type": "text", "mime_type": "application/json", "schema": esquema_json()},
                generation_config={"max_output_tokens": self.modelo["max_tokens_saida"],
                                   **self.modelo.get("parametros", {})},
                store=False)                             # por padrão, o Google guardaria a foto por 55 dias
        except APIConnectionError as e:                  # inclui tempo esgotado
            raise erro_http(None, str(e)) from e
        except APIError as e:
            raise erro_http(e.status_code, str(e)) from e
        if r.usage is None:
            raise ErroProvedor(f"resposta sem contagem de tokens (status {r.status})", cobrado=None)
        raciocinio = r.usage.total_thought_tokens or 0
        return RespostaAPI(
            texto=texto_ou_parada(r.output_text or "", r.status, "completed"),
            tokens_entrada=r.usage.total_input_tokens or 0,
            tokens_saida=(r.usage.total_output_tokens or 0) + raciocinio,   # vêm separados e são cobrados juntos
            tokens_raciocinio=raciocinio,
            latencia_ms=round((time.perf_counter() - inicio) * 1000, 1),
            bruto=r.model_dump(mode="json", exclude_none=True))
