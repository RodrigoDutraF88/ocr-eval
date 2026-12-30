"""Estimativa de tokens e custo antes da chamada, e custo real depois dela."""

from __future__ import annotations

from math import ceil, floor

# margens da estimativa; o piloto da Fase 3 serve para corrigi-las
CARACTERES_POR_TOKEN = 2.8         # português, com folga
TOKENS_ESQUEMA = 600               # esquema JSON e instruções que a API acrescenta
TOKENS_SAIDA_TIPICOS = 600


def tokens_imagem(regra: dict, largura: int, altura: int) -> int:
    if regra["tipo"] == "fixo":
        return regra["valor"]
    if regra["tipo"] == "claude_patches":
        fator = min(1.0, regra["lado_max"] / max(largura, altura))
        patches = ceil(largura * fator / 28) * ceil(altura * fator / 28)
        return min(patches, regra["tokens_max"])
    if regra["tipo"] == "gemini_blocos":
        if max(largura, altura) <= 384:
            return 258
        corte = max(1, floor(min(largura, altura) / 1.5))
        return ceil(largura / corte) * ceil(altura / corte) * 258
    raise ValueError(f"tokens_imagem desconhecido: {regra['tipo']}")


def tokens_entrada(modelo: dict, prompt: str, largura: int, altura: int) -> int:
    return tokens_imagem(modelo["tokens_imagem"], largura, altura) + ceil(len(prompt) / CARACTERES_POR_TOKEN) + TOKENS_ESQUEMA


def custo_usd(modelo: dict, entrada: int, saida: int) -> float:
    """saida inclui os tokens de raciocínio."""
    return (entrada * modelo["preco_entrada"] + saida * modelo["preco_saida"]) / 1_000_000


def custo_maximo(modelo: dict, prompt: str, largura: int, altura: int) -> float:
    """Pior caso de uma chamada: entrada com 30% de folga e saída no teto."""
    return custo_usd(modelo, ceil(tokens_entrada(modelo, prompt, largura, altura) * 1.3), modelo["max_tokens_saida"])


def custo_tipico(modelo: dict, prompt: str, largura: int, altura: int) -> float:
    return custo_usd(modelo, tokens_entrada(modelo, prompt, largura, altura), TOKENS_SAIDA_TIPICOS)
