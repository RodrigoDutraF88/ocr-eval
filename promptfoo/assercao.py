"""Asserção do Promptfoo. Não calcula nada: mostra o resultado de ocr_eval.pontuar.

O Promptfoo abre um processo por asserção, então este arquivo evita importar coisas pesadas.
"""

import json

from ocr_eval import configuracao
from ocr_eval.esquema import ler_gabarito
from ocr_eval.pontuar import INVENTADO, OMITIDO, pontuar_foto


def get_assert(output, context):
    conjunto = context["config"]["conjunto"]
    foto = ler_gabarito(configuracao.pasta_dados() / conjunto)[context["vars"]["foto"]]
    texto = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)
    x = pontuar_foto(foto, texto)
    return {
        "pass": x.placa_correta,
        "score": 1.0 if x.placa_correta else 0.0,
        "reason": x.resumo(),
        "named_scores": {
            "placa_correta": float(x.placa_correta),
            "erros_silenciosos": float(x.erros_silenciosos()),
            "precos_omitidos": float(x.contar(OMITIDO)),
            "precos_inventados": float(x.contar(INVENTADO)),
        },
    }
