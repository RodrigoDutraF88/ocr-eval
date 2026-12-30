"""Prepara os bytes enviados ao modelo. Todo braço com o mesmo ajuste envia bytes idênticos."""

from __future__ import annotations

import io

import cv2
import numpy as np
from PIL import Image, ImageOps

from .esquema import Foto

QUALIDADE = 95


def preparar(foto: Foto, ajuste: dict | None) -> tuple[bytes, int, int]:
    """Devolve (JPEG, largura, altura). Regravar remove GPS e os outros metadados."""
    ajuste = ajuste or {"tipo": "original"}
    with Image.open(foto.arquivo) as original:
        img = ImageOps.exif_transpose(original).convert("RGB")
    tipo = ajuste["tipo"]
    if tipo == "redimensionar":
        img.thumbnail((ajuste["lado_max"], ajuste["lado_max"]), Image.Resampling.LANCZOS)
    elif tipo == "clahe":
        lab = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2LAB)
        lab[..., 0] = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(lab[..., 0])
        img = Image.fromarray(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB))
    elif tipo == "recorte":
        if not foto.recorte:
            raise ValueError(f"{foto.foto_id} não tem a coluna recorte preenchida")
        x, y, w, h = foto.recorte
        folga = round(max(w, h) * 0.04)
        img = img.crop((max(0, x - folga), max(0, y - folga),
                        min(img.width, x + w + folga), min(img.height, y + h + folga)))
    elif tipo != "original":
        raise ValueError(f"pré-processamento desconhecido: {tipo}")
    saida = io.BytesIO()
    img.save(saida, "JPEG", quality=QUALIDADE)
    return saida.getvalue(), img.width, img.height
