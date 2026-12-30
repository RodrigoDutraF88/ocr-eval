"""Regras de negócio aplicadas depois da leitura.

Nunca alteram o que o modelo leu. Só decidem o destino da foto:
aprovar, admin (revisão humana) ou nova_foto.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from . import configuracao
from .esquema import Leitura, casas_decimais, ler_preco

APROVAR, ADMIN, NOVA_FOTO = "aprovar", "admin", "nova_foto"


@dataclass(frozen=True)
class Decisao:
    destino: str
    motivos: tuple[str, ...] = field(default=())

    @property
    def aprovada(self) -> bool:
        return self.destino == APROVAR


def decidir(
    leitura: Leitura | None,
    data_foto: str = "",
    ultimos_precos: dict[tuple[str, str], Decimal] | None = None,
    com_regras: bool = True,
    regras: dict | None = None,
) -> Decisao:
    """Com com_regras=False, vale só o que o próprio modelo sinalizou."""
    if leitura is None:
        return Decisao(ADMIN, ("sem leitura válida",))
    if leitura.refazer_foto:
        return Decisao(NOVA_FOTO, ("o modelo pediu nova foto",))
    entregues = [p for p in leitura.precos if p.entregue]
    if len(entregues) < len(leitura.precos):
        return Decisao(ADMIN, ("há preço marcado como ilegível",))
    if not entregues:
        return Decisao(NOVA_FOTO, ("nenhum preço lido",))
    if not com_regras:
        return Decisao(APROVAR)
    motivos = alertas(leitura, data_foto, ultimos_precos, regras or configuracao.regras())
    return Decisao(ADMIN, tuple(motivos)) if motivos else Decisao(APROVAR)


def alertas(leitura: Leitura, data_foto: str, ultimos_precos: dict | None, regras: dict) -> list[str]:
    motivos: list[str] = []
    valores: dict[tuple[str, str], Decimal] = {}
    ano = int(data_foto[:4]) if data_foto[:4].isdigit() else None
    usar_faixas = ano is not None and ano >= regras["faixas_validas_desde"]

    for p in leitura.precos:
        if not p.entregue:
            continue
        nome = f"{p.combustivel}/{p.condicao}"
        valor = ler_preco(p.preco)
        if valor is None:
            motivos.append(f"formato inesperado: {nome} = '{p.preco}'")
            continue
        casas = casas_decimais(p.preco)
        # três casas com a última zerada equivalem a duas
        if casas != regras["casas_decimais"] and not (casas == 3 and p.preco.strip().endswith("0")):
            motivos.append(f"casas decimais: {nome} = {p.preco}")
        faixa = regras["faixas"].get(p.combustivel)
        if usar_faixas and faixa and not Decimal(faixa[0]) <= valor <= Decimal(faixa[1]):
            motivos.append(f"fora da faixa: {nome} = {p.preco}")
        ultimo = (ultimos_precos or {}).get((p.combustivel, p.condicao))
        if ultimo:
            variacao = abs(valor - ultimo) / ultimo * 100
            if variacao > Decimal(str(regras["variacao_maxima_percentual"])):
                motivos.append(f"variação brusca: {nome} de {ultimo} para {valor}")
        if p.combustivel != "outro" and valores.setdefault((p.combustivel, p.condicao), valor) != valor:
            motivos.append(f"dois preços diferentes para {nome}")

    for (comb, cond), valor in valores.items():
        for maior, menor in regras["relacoes_combustivel"]:
            outro = valores.get((menor, cond))
            if comb == maior and outro is not None and valor < outro:
                motivos.append(f"relação incomum: {maior} mais barato que {menor}")
        for maior, menor in regras["relacoes_condicao"]:
            outro = valores.get((comb, menor))
            if cond == maior and outro is not None and valor < outro:
                motivos.append(f"relação incomum: {comb} no {maior} mais barato que {menor}")
    return motivos
