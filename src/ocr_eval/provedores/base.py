"""Interface comum. O adaptador só traduz: orçamento, cache e novas tentativas ficam em leitura.py."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from .. import configuracao

TEMPO_LIMITE_S = 120


@dataclass(frozen=True)
class Pedido:
    imagem: bytes            # JPEG
    prompt: str
    foto_id: str
    conjunto: str
    repeticao: int = 0


@dataclass
class RespostaAPI:
    texto: str               # o que o modelo escreveu, sem alteração
    tokens_entrada: int
    tokens_saida: int        # inclui raciocínio
    latencia_ms: float
    tokens_raciocinio: int = 0
    bruto: dict = field(default_factory=dict)


class ErroProvedor(RuntimeError):
    """Falha definitiva. cobrado=None quando não dá para saber se houve cobrança."""

    def __init__(self, mensagem: str, cobrado: bool | None = False):
        super().__init__(mensagem)
        self.cobrado = cobrado


class ErroTransitorio(ErroProvedor):
    """429 ou 5xx: vale tentar de novo."""


def erro_http(status: int | None, mensagem: str) -> ErroProvedor:
    """status None = a resposta não chegou (conexão ou tempo esgotado)."""
    texto = f"HTTP {status}: {mensagem}"[:500] if status else f"sem resposta: {mensagem}"[:500]
    if status is None or status in (408, 429) or status >= 500:
        # em limite de uso e sobrecarga a API nem chega a gerar; nos outros casos, não dá para saber
        return ErroTransitorio(texto, cobrado=False if status in (429, 503, 529) else None)
    # 4xx é pedido recusado, sem cobrança; um 200 que o SDK não conseguiu ler pode ter sido cobrado
    return ErroProvedor(texto, cobrado=False if status >= 400 else None)


def exigir_chave(nome: str) -> str:
    chave = configuracao.variavel(nome)
    if not chave:
        raise ErroProvedor(f"falta {nome} no arquivo .env")
    return chave


def texto_ou_parada(texto: str, parada: str | None, normal: str) -> str:
    """Parada anormal (recusa, corte, falha de esquema) invalida a resposta, mesmo que pareça completa."""
    return texto if parada == normal else f"[parada: {parada}] {texto}"


class Adaptador(Protocol):
    def ler(self, pedido: Pedido) -> RespostaAPI: ...
