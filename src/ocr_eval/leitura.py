"""Uma leitura completa: imagem -> cache -> orçamento -> API -> resposta bruta gravada.

Não depende do Promptfoo. Toda leitura termina em um arquivo em resultados/<id>/brutas/,
inclusive as que falharam. pontuar e relatorio partem desses arquivos.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from filelock import FileLock

from . import configuracao, custo, provedores
from .esquema import Foto
from .orcamento import Orcamento, OrcamentoEsgotado
from .pontuar import interpretar
from .preprocessamento import preparar
from .provedores import Adaptador, ErroProvedor, ErroTransitorio, Pedido

VERSAO_CACHE = 1
TENTATIVAS_API = 5
ESPERA_BASE_S = 2.0


def nome_bruta(braco: str, foto_id: str, repeticao: int) -> str:
    return f"{braco}__{foto_id}__r{repeticao}.json"


def _hash(*partes: bytes | str) -> str:
    h = hashlib.sha256()
    for p in partes:
        dados = p.encode() if isinstance(p, str) else p
        h.update(len(dados).to_bytes(8, "big") + dados)
    return h.hexdigest()


def gravar_json(arquivo: Path, dados: dict) -> None:
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    temporario = arquivo.with_name(f"{arquivo.name}.{os.getpid()}.tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporario, arquivo)


def ler_foto(
    foto: Foto,
    braco: dict,
    conjunto: str,
    pasta_execucao: Path,
    repeticao: int = 0,
    sem_cache: bool = False,
    prompt: str | None = None,
    adaptador: Adaptador | None = None,
    orcamento: Orcamento | None = None,
    esperar: Callable[[float], None] = time.sleep,
) -> dict:
    """Devolve o registro gravado. Nunca levanta exceção por falha do provedor."""
    modelo = configuracao.modelo(braco["modelo"])
    prompt = prompt or configuracao.texto_prompt(braco["prompt"])
    registro = {
        "id": nome_bruta(braco["nome"], foto.foto_id, repeticao).removesuffix(".json"),
        "braco": braco["nome"], "modelo": braco["modelo"], "prompt": braco["prompt"],
        "preprocessamento": braco.get("preprocessamento") or {"tipo": "original"},
        "parametros": modelo.get("parametros", {}), "simulado": modelo["provedor"] == "simulado",
        "foto_id": foto.foto_id, "conjunto": conjunto, "repeticao": repeticao,
        "quando": datetime.now().isoformat(timespec="seconds"),
        "texto": None, "erro": None, "cache": False, "custo_usd": None, "custo_cobrado_usd": 0.0,
        "latencia_ms": None, "tokens_entrada": 0, "tokens_saida": 0, "tentativas": [],
    }
    try:
        imagem, largura, altura = preparar(foto, braco.get("preprocessamento"))
        registro.update(hash_imagem=hashlib.sha256(imagem).hexdigest(), hash_prompt=_hash(prompt)[:16],
                        largura=largura, altura=altura)
        pedido = Pedido(imagem, prompt, foto.foto_id, conjunto, repeticao)
        adaptador = adaptador or provedores.obter(braco["modelo"], modelo)
        if orcamento is None:
            # dinheiro fictício nunca entra no registro de gasto real
            orcamento = (Orcamento(pasta_execucao / "gasto_simulado.json", float("inf"))
                         if registro["simulado"] else Orcamento())

        def chamar() -> None:
            _chamar_api(registro, adaptador, pedido, modelo, orcamento,
                        custo.custo_maximo(modelo, prompt, largura, altura), esperar)

        if sem_cache:
            chamar()
        else:
            _com_cache(registro, chamar, _hash(
                str(VERSAO_CACHE), imagem, braco["modelo"], prompt,
                json.dumps([modelo.get("parametros", {}), modelo.get("erros"), modelo["max_tokens_saida"]], sort_keys=True),
                # o simulado olha o gabarito, então a mesma imagem em outra foto é outra resposta
                f"{conjunto}/{foto.foto_id}" if registro["simulado"] else ""))
    except (ErroProvedor, OrcamentoEsgotado) as e:
        registro["erro"] = f"{type(e).__name__}: {e}"
    except (OSError, ValueError) as e:
        registro["erro"] = f"foto: {e}"
    gravar_json(pasta_execucao / "brutas" / nome_bruta(braco["nome"], foto.foto_id, repeticao), registro)
    return registro


def _com_cache(registro: dict, chamar: Callable[[], None], chave: str) -> None:
    """A trava por chave impede que dois processos paguem pela mesma resposta."""
    arquivo = configuracao.pasta_estado() / "cache" / chave[:2] / f"{chave}.json"
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    campos = ("texto", "custo_usd", "latencia_ms", "tokens_entrada", "tokens_saida", "tentativas")
    with FileLock(f"{arquivo}.lock"):
        if arquivo.exists():
            guardado = json.loads(arquivo.read_text(encoding="utf-8"))
            # custo_usd e latência continuam os da chamada original; só a cobrança é zero
            registro.update({c: guardado[c] for c in campos}, cache=True, custo_cobrado_usd=0.0)
            return
        chamar()
        gravar_json(arquivo, {c: registro[c] for c in campos})


def _chamar_api(registro: dict, adaptador: Adaptador, pedido: Pedido, modelo: dict, orcamento: Orcamento,
                maximo_usd: float, esperar: Callable[[float], None]) -> None:
    """Uma chamada, mais uma nova tentativa se o JSON vier inválido. As duas são cobradas."""
    for _ in range(2):
        resposta = _com_novas_tentativas(registro, adaptador, pedido, modelo, orcamento, maximo_usd, esperar)
        registro["texto"] = resposta.texto
        try:
            interpretar(resposta.texto)
            return
        except ValueError as e:
            registro["tentativas"][-1]["json_invalido"] = str(e)


def _com_novas_tentativas(registro, adaptador, pedido, modelo, orcamento, maximo_usd, esperar):
    for tentativa in range(1, TENTATIVAS_API + 1):
        reserva = orcamento.reservar(maximo_usd, registro["id"])
        try:
            resposta = adaptador.ler(pedido)
        except ErroProvedor as e:
            if e.cobrado is False:
                orcamento.ajustar(reserva, 0.0)
            else:
                registro["custo_cobrado_usd"] += maximo_usd
            registro["tentativas"].append({"erro": str(e)})
            if not isinstance(e, ErroTransitorio) or tentativa == TENTATIVAS_API:
                raise
            esperar(ESPERA_BASE_S * 2 ** (tentativa - 1) * random.uniform(.8, 1.2))
            continue
        usd = custo.custo_usd(modelo, resposta.tokens_entrada, resposta.tokens_saida)
        orcamento.ajustar(reserva, usd)
        registro["custo_usd"] = (registro["custo_usd"] or 0) + usd
        registro["custo_cobrado_usd"] += usd
        registro["latencia_ms"] = (registro["latencia_ms"] or 0) + resposta.latencia_ms
        registro["tokens_entrada"] += resposta.tokens_entrada
        registro["tokens_saida"] += resposta.tokens_saida
        registro["tentativas"].append({"usd": usd, "latencia_ms": resposta.latencia_ms,
                                       **{k: v for k, v in asdict(resposta).items() if k != "latencia_ms"}})
        return resposta
    raise AssertionError("inalcançável")
