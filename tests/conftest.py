from __future__ import annotations

import json
from pathlib import Path

import pytest

from ocr_eval.esquema import Foto, PrecoReal


@pytest.fixture(autouse=True)
def pastas_isoladas(tmp_path, monkeypatch):
    """Nenhum teste toca nos dados, resultados, cache ou orçamento de verdade."""
    monkeypatch.setenv("OCR_EVAL_DADOS", str(tmp_path / "dados"))
    monkeypatch.setenv("OCR_EVAL_RESULTADOS", str(tmp_path / "resultados"))
    monkeypatch.setenv("OCR_EVAL_ESTADO", str(tmp_path / "estado"))


def real(combustivel: str, preco: str | None, condicao: str = "nao_informada") -> PrecoReal:
    return PrecoReal(combustivel, condicao, preco or "", preco is not None)


def lido(combustivel: str, preco: str | None, condicao: str = "nao_informada", legivel: bool | None = None) -> dict:
    return {"texto_produto": combustivel.upper(), "combustivel": combustivel, "condicao": condicao,
            "preco": preco, "legivel": preco is not None if legivel is None else legivel}


def foto(*precos: PrecoReal, foto_id: str = "f1", **extras) -> Foto:
    dados = dict(arquivo=Path("f1.jpg"), posto_id="p1", tipo_placa="led", dificuldades=(),
                 particao="dev", data_foto="2026")
    return Foto(foto_id=foto_id, precos=list(precos), **{**dados, **extras})


def resposta(*precos: dict, placa: bool = True, refazer: bool = False) -> str:
    return json.dumps({"placa_visivel": placa, "precos": list(precos), "problemas_foto": [], "refazer_foto": refazer})
