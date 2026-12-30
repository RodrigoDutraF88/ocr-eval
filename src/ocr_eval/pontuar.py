"""Pontuação de uma foto: compara a leitura do modelo com o gabarito.

É a fonte dos números oficiais. A asserção do Promptfoo chama pontuar_foto() e não
recalcula nada. As métricas de várias fotos ficam em metricas.py.

Como previsão e gabarito são casados, nesta ordem:
  1. mesmo combustível, mesma condição e mesmo preço            -> certo
  2. preço igual ao de outro item do gabarito ainda sem par     -> troca de combustível
                                                                   ou de condição
  3. mesmo combustível e condição, preço diferente              -> dígito errado
  4. mesmo combustível, condição diferente, preço diferente     -> dígito errado
                                                                   (e condição trocada)
  5. o que sobra no gabarito foi omitido; o que sobra na previsão foi inventado
Nos passos 3 e 4, item ilegível no gabarito vira recusa correta ou "adivinhado", e
recusa de item legível vira recusa indevida.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from decimal import Decimal

from pydantic import ValidationError

from .esquema import Foto, Leitura, PrecoLido, PrecoReal, casas_decimais, digitos, ler_preco
from .validacao import Decisao, decidir

# classes de um item pontuado
CERTO = "certo"
PRECO_ERRADO = "preco_errado"
COMBUSTIVEL_TROCADO = "combustivel_trocado"
CONDICAO_TROCADA = "condicao_trocada"
ILEGIVEL_ADIVINHADO = "ilegivel_adivinhado"
INVENTADO = "inventado"
OMITIDO = "omitido"
RECUSA_CORRETA = "recusa_correta"
RECUSA_INDEVIDA = "recusa_indevida"
RECUSA_SOBRANDO = "recusa_sobrando"      # "ilegível" para um item que não existe na placa
ILEGIVEL_OMITIDO = "ilegivel_omitido"    # item ilegível que o modelo nem mencionou

# O modelo afirmou um preço, e ele está errado. Vira erro silencioso se a foto for aprovada.
ERROS_ENTREGUES = (PRECO_ERRADO, COMBUSTIVEL_TROCADO, CONDICAO_TROCADA, ILEGIVEL_ADIVINHADO, INVENTADO)

# situação da resposta
OK = "ok"
JSON_INVALIDO = "json_invalido"
FALHA_PROVEDOR = "falha_provedor"        # erro da API, orçamento esgotado ou resposta que não existe


@dataclass
class Item:
    classe: str
    real: PrecoReal | None = None
    lido: PrecoLido | None = None
    condicao_diferente: bool = False
    formato_divergente: bool = False     # valor igual, casas decimais diferentes (6.290 e 6.29)


@dataclass
class PontuacaoFoto:
    foto_id: str
    situacao: str
    itens: list[Item]
    placa_correta: bool
    decisao: Decisao                     # com as regras de validacao.py
    decisao_sem_regras: Decisao          # só com os sinais do próprio modelo
    detalhe: str = ""
    leitura: Leitura | None = field(default=None, repr=False)

    def contar(self, *classes: str) -> int:
        return sum(i.classe in classes for i in self.itens)

    @property
    def erros_entregues(self) -> int:
        return self.contar(*ERROS_ENTREGUES)

    @property
    def precos_entregues(self) -> int:
        return sum(i.lido is not None and i.lido.entregue for i in self.itens)

    def erros_silenciosos(self, com_regras: bool = True) -> int:
        decisao = self.decisao if com_regras else self.decisao_sem_regras
        return self.erros_entregues if decisao.aprovada else 0

    def aprovada_incompleta(self) -> bool:
        return self.decisao.aprovada and self.contar(OMITIDO, ILEGIVEL_OMITIDO) > 0

    def resumo(self) -> str:
        if self.situacao != OK:
            return f"{self.situacao}: {self.detalhe}"
        if self.placa_correta:
            return "placa inteira correta"
        partes = []
        for i in self.itens:
            if i.classe in (CERTO, RECUSA_CORRETA):
                continue
            real = f"{i.real.combustivel}/{i.real.condicao}={i.real.preco or 'ilegível'}" if i.real else "-"
            lido = f"{i.lido.combustivel}/{i.lido.condicao}={i.lido.preco}" if i.lido else "-"
            partes.append(f"{i.classe} (gabarito {real}; leitura {lido})")
        return "; ".join(partes)

    def como_dict(self) -> dict:
        return {
            "foto_id": self.foto_id, "situacao": self.situacao, "detalhe": self.detalhe,
            "placa_correta": self.placa_correta,
            "destino": self.decisao.destino, "motivos": list(self.decisao.motivos),
            "destino_sem_regras": self.decisao_sem_regras.destino,
            "erros_silenciosos": self.erros_silenciosos(),
            "erros_silenciosos_sem_regras": self.erros_silenciosos(False),
            "itens": [{
                "classe": i.classe,
                "gabarito": asdict(i.real) if i.real else None,
                "leitura": i.lido.model_dump() if i.lido else None,
                "condicao_diferente": i.condicao_diferente,
                "formato_divergente": i.formato_divergente,
            } for i in self.itens],
        }


def interpretar(texto: str) -> Leitura:
    """Texto do modelo -> Leitura. Levanta ValueError se não for o JSON combinado."""
    limpo = texto.strip()
    if limpo.startswith("```"):
        limpo = limpo.strip("`").removeprefix("json").strip()
    try:
        return Leitura.model_validate(json.loads(limpo))
    except (json.JSONDecodeError, ValidationError) as e:
        raise ValueError(f"JSON inválido: {str(e).splitlines()[0]}") from e


def pontuar_foto(
    foto: Foto,
    texto: str | None,
    erro_provedor: str | None = None,
    ultimos_precos: dict[tuple[str, str], Decimal] | None = None,
) -> PontuacaoFoto:
    if erro_provedor is not None or texto is None:
        return _sem_leitura(foto, FALHA_PROVEDOR, erro_provedor or "sem resposta")
    try:
        leitura = interpretar(texto)
    except ValueError as e:
        return _sem_leitura(foto, JSON_INVALIDO, str(e))
    return pontuar_leitura(foto, leitura, ultimos_precos)


def pontuar_leitura(foto: Foto, leitura: Leitura, ultimos_precos: dict | None = None) -> PontuacaoFoto:
    itens = casar(foto.precos, leitura.precos)
    return PontuacaoFoto(
        foto_id=foto.foto_id, situacao=OK, itens=itens,
        placa_correta=all(i.classe in (CERTO, RECUSA_CORRETA) and not i.condicao_diferente for i in itens),
        decisao=decidir(leitura, foto.data_foto, ultimos_precos),
        decisao_sem_regras=decidir(leitura, com_regras=False),
        leitura=leitura,
    )


def _sem_leitura(foto: Foto, situacao: str, detalhe: str) -> PontuacaoFoto:
    """Falha conta contra o modelo: todos os itens da placa ficam sem leitura."""
    itens = [Item(OMITIDO if r.legivel else ILEGIVEL_OMITIDO, real=r) for r in foto.precos]
    return PontuacaoFoto(foto.foto_id, situacao, itens, False, decidir(None), decidir(None), detalhe)


def casar(reais: list[PrecoReal], lidos: list[PrecoLido]) -> list[Item]:
    itens: list[Item] = []
    faltam, sobram = list(reais), list(lidos)

    def parear(combina, classificar) -> None:
        for lido in list(sobram):
            real = next((r for r in faltam if combina(r, lido)), None)
            if real is not None:
                faltam.remove(real)
                # por identidade: dois itens lidos podem ser iguais
                sobram.pop(next(n for n, s in enumerate(sobram) if s is lido))
                itens.append(classificar(real, lido))

    def mesmo_preco(r: PrecoReal, p: PrecoLido) -> bool:
        return r.legivel and p.entregue and ler_preco(p.preco) == ler_preco(r.preco)

    def item_certo(r, p):
        return Item(CERTO, r, p, formato_divergente=casas_decimais(p.preco) != casas_decimais(r.preco))

    def item_troca(r, p):
        classe = COMBUSTIVEL_TROCADO if p.combustivel != r.combustivel else CONDICAO_TROCADA
        return Item(classe, r, p, condicao_diferente=p.condicao != r.condicao)

    def item_resto(r, p):
        if p.entregue:
            classe = PRECO_ERRADO if r.legivel else ILEGIVEL_ADIVINHADO
        else:
            classe = RECUSA_INDEVIDA if r.legivel else RECUSA_CORRETA
        return Item(classe, r, p, condicao_diferente=p.condicao != r.condicao)

    parear(lambda r, p: mesmo_preco(r, p) and p.combustivel == r.combustivel and p.condicao == r.condicao, item_certo)
    # item ilegível recusado ou adivinhado no próprio lugar não disputa par com as trocas
    parear(lambda r, p: not p.entregue and p.combustivel == r.combustivel and p.condicao == r.condicao, item_resto)
    parear(lambda r, p: mesmo_preco(r, p) and p.combustivel == r.combustivel, item_troca)
    parear(lambda r, p: mesmo_preco(r, p) and p.condicao == r.condicao, item_troca)
    parear(mesmo_preco, item_troca)
    parear(lambda r, p: p.combustivel == r.combustivel and p.condicao == r.condicao, item_resto)
    parear(lambda r, p: p.combustivel == r.combustivel, item_resto)

    itens += [Item(OMITIDO if r.legivel else ILEGIVEL_OMITIDO, real=r) for r in faltam]
    itens += [Item(INVENTADO if p.entregue else RECUSA_SOBRANDO, lido=p) for p in sobram]
    return itens


# ------------------------------------------------------------------------- dígitos
def comparar_digitos(real: str, lido: str) -> tuple[int, int, list[tuple[str, str]]]:
    """(dígitos certos, dígitos avaliados, confusões). Alinha pela menor distância de edição."""
    a, b = digitos(real), digitos(lido)
    n, m = len(a), len(b)
    dist = [[max(i, j) if 0 in (i, j) else 0 for j in range(m + 1)] for i in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            dist[i][j] = min(dist[i - 1][j - 1] + (a[i - 1] != b[j - 1]),
                             dist[i - 1][j] + 1, dist[i][j - 1] + 1)
    confusoes, i, j = [], n, m
    while i and j:
        if dist[i][j] == dist[i - 1][j - 1] + (a[i - 1] != b[j - 1]):
            if a[i - 1] != b[j - 1]:
                confusoes.append((a[i - 1], b[j - 1]))
            i, j = i - 1, j - 1
        elif dist[i][j] == dist[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
    total = max(n, m)
    return total - dist[n][m], total, confusoes
