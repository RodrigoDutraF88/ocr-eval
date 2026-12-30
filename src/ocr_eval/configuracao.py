"""Caminhos do projeto e leitura dos arquivos de config/."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import dotenv_values

RAIZ = Path(__file__).resolve().parents[2]
CONFIG = RAIZ / "config"
PROMPTS = RAIZ / "prompts"
PROMPTFOO = RAIZ / "promptfoo"


def pasta_dados() -> Path:
    return Path(os.environ.get("OCR_EVAL_DADOS", RAIZ / "dados"))


def pasta_resultados() -> Path:
    return Path(os.environ.get("OCR_EVAL_RESULTADOS", RAIZ / "resultados"))


def pasta_estado() -> Path:
    """Cache de respostas, registro de gasto e histórico do Promptfoo. Fora do git."""
    return Path(os.environ.get("OCR_EVAL_ESTADO", RAIZ / ".estado"))


@lru_cache
def _yaml(nome: str) -> dict:
    return yaml.safe_load((CONFIG / nome).read_text(encoding="utf-8"))


def modelos() -> dict[str, dict]:
    return _yaml("modelos.yaml")["modelos"]


def modelo(id_modelo: str) -> dict:
    if id_modelo not in modelos():
        raise SystemExit(f"Modelo '{id_modelo}' não está em config/modelos.yaml.")
    return modelos()[id_modelo]


def eh_simulado(id_modelo: str) -> bool:
    return modelo(id_modelo)["provedor"] == "simulado"


def data_precos() -> str:
    return _yaml("modelos.yaml")["consultado_em"]


def experimento(nome: str) -> dict:
    todos = _yaml("experimentos.yaml")["experimentos"]
    if nome not in todos:
        raise SystemExit(f"Experimento '{nome}' não existe. Opções: {', '.join(todos)}.")
    return todos[nome]


def regras() -> dict:
    return _yaml("regras.yaml")


def texto_prompt(versao: str) -> str:
    arquivo = PROMPTS / f"{versao}.txt"
    if not arquivo.exists():
        raise SystemExit(f"Prompt '{versao}' não existe em prompts/.")
    return arquivo.read_text(encoding="utf-8").strip()


def variavel(nome: str, padrao: str | None = None) -> str | None:
    """Variável do ambiente ou, na falta dela, do .env. Nunca imprima o retorno."""
    return os.environ.get(nome) or dotenv_values(RAIZ / ".env").get(nome) or padrao
