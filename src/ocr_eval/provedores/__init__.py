"""Adaptadores de modelos. Todos seguem a interface de base.Adaptador."""

from functools import lru_cache

from .. import configuracao
from .base import Adaptador, ErroProvedor, ErroTransitorio, Pedido, RespostaAPI


def obter(id_modelo: str, modelo: dict) -> Adaptador:
    if modelo["provedor"] == "simulado":
        from .simulado import Simulado
        return Simulado(id_modelo, modelo)
    if modelo["provedor"] == "pendente":
        raise ErroProvedor(f"{id_modelo} ainda não foi definido em config/modelos.yaml")
    return _real(id_modelo)


@lru_cache
def _real(id_modelo: str) -> Adaptador:
    """Um cliente por modelo: abrir conexão a cada foto inflaria a latência medida."""
    modelo = configuracao.modelo(id_modelo)
    if modelo["provedor"] == "anthropic":
        from .anthropic_api import Anthropic
        return Anthropic(id_modelo, modelo)
    if modelo["provedor"] == "gemini":
        from .gemini_api import Gemini
        return Gemini(id_modelo, modelo)
    raise ErroProvedor(f"provedor desconhecido: {modelo['provedor']}")


esquecer = _real.cache_clear

__all__ = ["Adaptador", "ErroProvedor", "ErroTransitorio", "Pedido", "RespostaAPI", "esquecer", "obter"]
