"""Provedor Python do Promptfoo. Só traduz: a leitura inteira acontece em ocr_eval.leitura.

O limite de gasto é conferido lá dentro, então vale mesmo para quem roda o Promptfoo direto.
"""

from functools import lru_cache
from pathlib import Path

from ocr_eval import configuracao
from ocr_eval.esquema import ler_gabarito
from ocr_eval.leitura import ler_foto


@lru_cache
def _fotos(conjunto: str):
    return ler_gabarito(configuracao.pasta_dados() / conjunto)


def call_api(prompt, options, context):
    c = options["config"]
    foto = _fotos(c["conjunto"])[context["vars"]["foto"]]
    prompt = prompt.replace("\r\n", "\n").strip()      # o git no Windows pode trocar a quebra de linha
    if prompt != configuracao.texto_prompt(c["braco"]["prompt"]):
        return {"error": f"o prompt recebido não é igual ao arquivo prompts/{c['braco']['prompt']}.txt"}

    r = ler_foto(foto, c["braco"], c["conjunto"], Path(c["pasta_execucao"]),
                 repeticao=context.get("repeatIndex") or 0, sem_cache=c["sem_cache"], prompt=prompt)

    resposta = {
        "cost": r["custo_cobrado_usd"], "cached": r["cache"], "latencyMs": r["latencia_ms"],
        "tokenUsage": {"prompt": r["tokens_entrada"], "completion": r["tokens_saida"],
                       "total": r["tokens_entrada"] + r["tokens_saida"], "numRequests": len(r["tentativas"])},
        "metadata": {"hash_imagem": r.get("hash_imagem"), "prompt": r["prompt"], "resposta_bruta": r["id"],
                     "repeticao": r["repeticao"], "simulado": r["simulado"]},
    }
    if r["erro"]:
        return {"error": r["erro"], **resposta}
    return {"output": r["texto"], **resposta}
