"""Modelo de mentira, com erros controlados. Parte do gabarito e estraga a resposta.

Serve para testar o caminho inteiro sem chave e sem custo. Cada foto recebe no máximo um
erro sorteado de "erros" (config/modelos.yaml), registrado em bruto["erros_injetados"]:
o teste de ponta a ponta confere se eles aparecem no relatório.
"""

from __future__ import annotations

import json
import random

from .. import configuracao
from ..esquema import PrecoReal, ler_gabarito
from .base import ErroProvedor, Pedido, RespostaAPI

PARECIDOS = {"0": "8", "1": "7", "2": "7", "3": "8", "4": "9", "5": "6", "6": "8", "7": "1", "8": "6", "9": "8"}
ERROS = ("digito", "troca_combustivel", "troca_condicao", "omissao", "invencao", "recusa_indevida",
         "json_invalido", "falha_api")


class Simulado:
    def __init__(self, id_modelo: str, modelo: dict):
        self.id, self.modelo, self.erros = id_modelo, modelo, modelo.get("erros", {})
        self._gabaritos: dict[str, dict] = {}

    def ler(self, pedido: Pedido) -> RespostaAPI:
        if pedido.conjunto not in self._gabaritos:
            self._gabaritos[pedido.conjunto] = ler_gabarito(configuracao.pasta_dados() / pedido.conjunto)
        foto = self._gabaritos[pedido.conjunto][pedido.foto_id]
        rng = random.Random(f"{self.id}|{pedido.conjunto}|{pedido.foto_id}|{pedido.repeticao}")

        precos = [_ler(p) for p in foto.precos]
        injetados: list[str] = []
        certos = [p for p in precos if p["legivel"]]    # antes dos chutes: um erro não pode desfazer o outro
        for p, real in zip(precos, foto.precos):
            if not real.legivel and rng.random() < self.erros.get("adivinha_ilegivel", 0):
                p.update(preco=f"{rng.randint(4, 6)}.{rng.randint(10, 99)}", legivel=True)
                injetados.append("adivinha_ilegivel")
        erro = self._sortear(rng)
        if erro and _aplicar(erro, precos, certos, rng):
            injetados.append(erro)
        if "falha_api" in injetados:
            raise ErroProvedor("falha simulada da API (HTTP 503 persistente)")

        tem_placa = bool(foto.precos)
        texto = json.dumps({
            "placa_visivel": tem_placa or bool(precos), "precos": precos,
            "problemas_foto": list(foto.nomes_dificuldades), "refazer_foto": not tem_placa and not precos,
        }, ensure_ascii=False)
        if "json_invalido" in injetados:
            texto = texto[: len(texto) // 2]
        saida = 60 + 55 * len(precos)
        return RespostaAPI(
            texto=texto, tokens_entrada=self.modelo["tokens_imagem"]["valor"] + len(pedido.prompt) // 4,
            tokens_saida=saida, latencia_ms=round(self.modelo["latencia_ms"] * rng.uniform(.7, 1.6), 1),
            bruto={"simulado": True, "erros_injetados": injetados},
        )

    def _sortear(self, rng: random.Random) -> str | None:
        sorteio, acumulado = rng.random(), 0.0
        for erro in ERROS:
            acumulado += self.erros.get(erro, 0)
            if sorteio < acumulado:
                return erro
        return None


def _ler(p: PrecoReal) -> dict:
    return {"texto_produto": p.combustivel.replace("_", " ").upper(), "combustivel": p.combustivel,
            "condicao": p.condicao, "preco": p.preco or None, "legivel": p.legivel}


def _aplicar(erro: str, precos: list[dict], certos: list[dict], rng: random.Random) -> bool:
    """False quando a foto não permite o erro (por exemplo, trocar combustível sem preço)."""
    if erro in ("json_invalido", "falha_api"):
        return True
    if erro == "invencao":
        usados = {p["combustivel"] for p in precos}
        novo = next(c for c in ("gnv", "diesel_s500", "etanol_aditivado", "gasolina_premium", "outro") if c not in usados)
        precos.append({"texto_produto": "", "combustivel": novo, "condicao": "nao_informada", "preco": "4.99", "legivel": True})
        return True
    if not certos:
        return False
    alvo = rng.choice(certos)
    if erro == "digito":
        posicao = rng.choice([0, 2, 3])
        t = alvo["preco"]
        alvo["preco"] = t[:posicao] + PARECIDOS[t[posicao]] + t[posicao + 1:]
    elif erro == "troca_combustivel":
        usados = {p["combustivel"] for p in precos}
        alvo["combustivel"] = next(c for c in ("diesel_s500", "diesel_s10", "gnv", "outro") if c not in usados)
    elif erro == "troca_condicao":
        alvo["condicao"] = "debito"
    elif erro == "omissao":
        precos.remove(alvo)
    elif erro == "recusa_indevida":
        alvo.update(preco=None, legivel=False)
    return True
