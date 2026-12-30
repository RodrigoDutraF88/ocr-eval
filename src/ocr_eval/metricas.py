"""Métricas de várias fotos: taxas com intervalo, teste pareado, dupla e cascata.

Toda taxa é soma(numerador) / soma(denominador) sobre as fotos. O bootstrap sorteia
FOTOS, não preços: preços da mesma foto erram juntos, e repetições da mesma foto
não são amostras novas.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from math import comb
from statistics import mean, median

import numpy as np

from . import pontuar as p
from .esquema import Foto, ler_preco
from .pontuar import PontuacaoFoto
from .validacao import ADMIN, Decisao

AMOSTRA_PEQUENA = 30
REAMOSTRAGENS = 2000


@dataclass
class Registro:
    """Uma leitura: um braço, uma foto, uma repetição."""
    braco: str
    foto: Foto
    repeticao: int
    pontuacao: PontuacaoFoto
    custo_usd: float | None = None       # custo da leitura, mesmo se veio do cache
    latencia_ms: float | None = None
    arquivo_bruto: str = ""


@dataclass
class Taxa:
    num: float
    den: float
    fotos: int
    baixo: float | None
    alto: float | None

    @property
    def valor(self) -> float | None:
        return self.num / self.den if self.den else None

    def como_dict(self) -> dict:
        return {"valor": self.valor, "ic95": [self.baixo, self.alto],
                "num": self.num, "den": self.den, "fotos": self.fotos}


def taxa(registros: list[Registro], num: Callable[[PontuacaoFoto], float],
         den: Callable[[PontuacaoFoto], float] = lambda _: 1) -> Taxa:
    por_foto: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for r in registros:
        por_foto[r.foto.foto_id][0] += num(r.pontuacao)
        por_foto[r.foto.foto_id][1] += den(r.pontuacao)
    valores = np.array([v for v in por_foto.values() if v[1] > 0]).reshape(-1, 2)
    n = len(valores)
    if n == 0:
        return Taxa(0, 0, 0, None, None)
    total_num, total_den = valores.sum(axis=0)
    # Sem nenhum erro (ou nenhum acerto), o bootstrap daria um intervalo de largura zero.
    # Usa o limite exato: zero erros em n fotos ainda admite até 1 - 0,05^(1/n).
    folga = 1 - 0.05 ** (1 / n)
    if total_num == 0:
        baixo, alto = 0.0, folga
    elif total_num == total_den:
        baixo, alto = 1 - folga, 1.0
    else:
        sorteio = np.random.default_rng(42).integers(0, n, size=(REAMOSTRAGENS, n))
        somas = valores[sorteio].sum(axis=1)
        baixo, alto = np.percentile(somas[:, 0] / somas[:, 1], [2.5, 97.5])
    return Taxa(float(total_num), float(total_den), n, float(baixo), float(alto))


# ------------------------------------------------------------------ resumo de um braço
def principais(rs: list[Registro]) -> dict[str, Taxa]:
    return {
        "erro_silencioso_foto": taxa(rs, lambda x: x.erros_silenciosos() > 0),
        "erro_silencioso_preco": taxa(rs, lambda x: x.erros_silenciosos(), lambda x: x.precos_entregues),
        "erro_silencioso_foto_sem_regras": taxa(rs, lambda x: x.erros_silenciosos(False) > 0),
        "erro_entre_aprovadas": taxa(rs, lambda x: x.erros_silenciosos() > 0, lambda x: x.decisao.aprovada),
        "placa_correta": taxa(rs, lambda x: x.placa_correta),
        "cobertura": taxa(rs, lambda x: x.decisao.aprovada),
        "cobertura_sem_regras": taxa(rs, lambda x: x.decisao_sem_regras.aprovada),
    }


def apoio(rs: list[Registro]) -> dict[str, Taxa]:
    def legiveis(x):
        return sum(i.real is not None and i.real.legivel for i in x.itens)

    def ilegiveis(x):
        return sum(i.real is not None and not i.real.legivel for i in x.itens)

    def digitos(x):
        certos = total = 0
        for i in x.itens:
            if i.real and i.real.legivel and i.lido and i.lido.entregue:
                lido = i.real.preco if i.classe != p.PRECO_ERRADO else i.lido.preco
                c, t, _ = p.comparar_digitos(i.real.preco, lido)
                certos, total = certos + c, total + t
        return certos, total

    return {
        "acerto_por_preco": taxa(rs, lambda x: x.contar(p.CERTO), legiveis),
        "acerto_por_digito": taxa(rs, lambda x: digitos(x)[0], lambda x: digitos(x)[1]),
        "preco_errado": taxa(rs, lambda x: x.contar(p.PRECO_ERRADO), legiveis),
        "combustivel_trocado": taxa(rs, lambda x: x.contar(p.COMBUSTIVEL_TROCADO), legiveis),
        "condicao_trocada": taxa(rs, lambda x: x.contar(p.CONDICAO_TROCADA), legiveis),
        "preco_omitido": taxa(rs, lambda x: x.contar(p.OMITIDO), legiveis),
        "preco_inventado": taxa(rs, lambda x: x.contar(p.INVENTADO), lambda x: x.precos_entregues),
        "recusa_indevida": taxa(rs, lambda x: x.contar(p.RECUSA_INDEVIDA), legiveis),
        "recusa_correta": taxa(rs, lambda x: x.contar(p.RECUSA_CORRETA), ilegiveis),
        "ilegivel_adivinhado": taxa(rs, lambda x: x.contar(p.ILEGIVEL_ADIVINHADO), ilegiveis),
        "aprovada_incompleta": taxa(rs, lambda x: x.aprovada_incompleta()),
        "json_invalido": taxa(rs, lambda x: x.situacao == p.JSON_INVALIDO),
        "falha_provedor": taxa(rs, lambda x: x.situacao == p.FALHA_PROVEDOR),
    }


def operacao(rs: list[Registro]) -> dict[str, float | None]:
    custos = [r.custo_usd for r in rs if r.custo_usd is not None]
    latencias = [r.latencia_ms for r in rs if r.latencia_ms is not None]
    corretas = sum(r.pontuacao.placa_correta for r in rs)
    diferencas = [abs(ler_preco(i.real.preco) - ler_preco(i.lido.preco))
                  for r in rs for i in r.pontuacao.itens
                  if i.classe == p.PRECO_ERRADO and ler_preco(i.lido.preco) is not None]
    return {
        "leituras": len(rs),
        "fotos": len({r.foto.foto_id for r in rs}),
        "custo_por_mil_fotos": mean(custos) * 1000 if custos else None,
        "custo_por_mil_corretas": sum(custos) / corretas * 1000 if custos and corretas else None,
        "latencia_mediana_ms": median(latencias) if latencias else None,
        "latencia_p95_ms": float(np.percentile(latencias, 95)) if latencias else None,
        "erro_medio_reais": float(mean(diferencas)) if diferencas else None,
    }


def confusoes(rs: list[Registro]) -> Counter:
    total: Counter = Counter()
    for r in rs:
        for i in r.pontuacao.itens:
            if i.classe == p.PRECO_ERRADO:
                total.update(p.comparar_digitos(i.real.preco, i.lido.preco)[2])
    return total


def por_grupo(rs: list[Registro]) -> dict[str, dict[str, dict]]:
    grupos: dict[str, dict[str, list[Registro]]] = {"tipo_placa": defaultdict(list), "dificuldade": defaultdict(list)}
    for r in rs:
        grupos["tipo_placa"][r.foto.tipo_placa].append(r)
        for nome in r.foto.nomes_dificuldades or ("nenhuma",):
            grupos["dificuldade"][nome].append(r)
    return {
        tipo: {
            nome: {"fotos": len({r.foto.foto_id for r in lista}),
                   "amostra_pequena": len({r.foto.foto_id for r in lista}) < AMOSTRA_PEQUENA,
                   "erro_silencioso_foto": taxa(lista, lambda x: x.erros_silenciosos() > 0),
                   "placa_correta": taxa(lista, lambda x: x.placa_correta)}
            for nome, lista in sorted(conjunto.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        } for tipo, conjunto in grupos.items()
    }


def consistencia(rs: list[Registro]) -> dict | None:
    """Parcela das fotos em que todas as repetições deram exatamente a mesma leitura."""
    por_foto = defaultdict(list)
    for r in rs:
        por_foto[r.foto.foto_id].append(r)
    if max(map(len, por_foto.values()), default=0) < 2:
        return None

    def assinatura(r: Registro):
        x = r.pontuacao
        return x.situacao if x.leitura is None else frozenset(_precos(x).items())

    iguais = sum(len({assinatura(r) for r in lista}) == 1 for lista in por_foto.values())
    return {"fotos": len(por_foto), "repeticoes": max(map(len, por_foto.values())), "fotos_iguais": iguais,
            "proporcao": iguais / len(por_foto)}


# --------------------------------------------------------------------- teste pareado
def mcnemar(so_a: int, so_b: int) -> float:
    """p bilateral exato, a partir dos pares discordantes."""
    n = so_a + so_b
    if n == 0:
        return 1.0
    cauda = sum(comb(n, k) for k in range(min(so_a, so_b) + 1)) / 2 ** n
    return min(1.0, 2 * cauda)


def comparar(a: list[Registro], b: list[Registro], evento: Callable[[PontuacaoFoto], bool]) -> dict:
    """Compara dois braços nas mesmas fotos (primeira repetição de cada uma)."""
    de_a = {r.foto.foto_id: evento(r.pontuacao) for r in a if r.repeticao == 0}
    de_b = {r.foto.foto_id: evento(r.pontuacao) for r in b if r.repeticao == 0}
    comuns = de_a.keys() & de_b.keys()
    so_a = sum(de_a[f] and not de_b[f] for f in comuns)
    so_b = sum(de_b[f] and not de_a[f] for f in comuns)
    return {"fotos": len(comuns), "so_a": so_a, "so_b": so_b, "p": mcnemar(so_a, so_b)}


def comparacoes(bracos: dict[str, list[Registro]], referencia: str | None, significancia: float) -> list[dict]:
    """Referência contra cada braço, ou todos os pares. Holm corrige as várias comparações."""
    nomes = list(bracos)
    if referencia:
        pares = [(referencia, n) for n in nomes if n != referencia]
    else:
        pares = [(a, b) for i, a in enumerate(nomes) for b in nomes[i + 1:]]
    eventos = {"placa_correta": lambda x: x.placa_correta,
               "erro_silencioso": lambda x: x.erros_silenciosos() > 0}
    saida = []
    for metrica, evento in eventos.items():
        bloco = [{"metrica": metrica, "a": a, "b": b, **comparar(bracos[a], bracos[b], evento)} for a, b in pares]
        maior = 0.0
        for ordem, item in enumerate(sorted(bloco, key=lambda d: d["p"])):
            maior = max(maior, min(1.0, item["p"] * (len(bloco) - ordem)))
            item["p_corrigido"] = maior
        for item in bloco:
            if item["p_corrigido"] >= significancia:
                item["veredito"] = "empate com esta amostra"
            else:
                mais = item["a"] if item["so_a"] > item["so_b"] else item["b"]
                item["veredito"] = f"{mais} {'acerta mais placas' if metrica == 'placa_correta' else 'erra mais em silêncio'}"
        saida += bloco
    return saida


# ----------------------------------------------- estratégias calculadas sem novas chamadas
def _precos(x: PontuacaoFoto) -> dict:
    leitura = x.leitura
    saida: Counter = Counter()
    for i in (leitura.precos if leitura else []):
        saida[(i.combustivel, i.condicao, ler_preco(i.preco) if i.entregue else None,
               i.preco if i.entregue and ler_preco(i.preco) is None else "")] += 1
    return saida


def _com_decisao(x: PontuacaoFoto, decisao: Decisao) -> PontuacaoFoto:
    return PontuacaoFoto(x.foto_id, x.situacao, x.itens, x.placa_correta, decisao, decisao, x.detalhe, x.leitura)


def _alinhar(a: list[Registro], b: list[Registro]) -> list[tuple[Registro, Registro]]:
    de_b = {r.foto.foto_id: r for r in b if r.repeticao == 0}
    return [(r, de_b[r.foto.foto_id]) for r in a if r.repeticao == 0 and r.foto.foto_id in de_b]


def _soma(*valores: float | None) -> float | None:
    return None if any(v is None for v in valores) else sum(valores)


def dupla(a: list[Registro], b: list[Registro]) -> list[Registro]:
    """Os dois leem. Aprova só se concordam em tudo e os dois passariam nas regras."""
    saida = []
    for ra, rb in _alinhar(a, b):
        x, y = ra.pontuacao, rb.pontuacao
        if x.decisao.aprovada and y.decisao.aprovada and _precos(x) == _precos(y):
            decisao = x.decisao
        else:
            decisao = Decisao(ADMIN, ("os modelos discordam ou algum foi barrado",))
        latencias = (ra.latencia_ms, rb.latencia_ms)
        saida.append(Registro(f"{ra.braco} + {rb.braco}", ra.foto, 0, _com_decisao(x, decisao),
                              _soma(ra.custo_usd, rb.custo_usd),
                              None if None in latencias else max(latencias)))  # em paralelo
    return saida


def cascata(barato: list[Registro], segundo: list[Registro]) -> list[Registro]:
    """O barato lê tudo; o segundo lê só o que as regras barraram no barato."""
    saida = []
    for ra, rb in _alinhar(barato, segundo):
        if ra.pontuacao.decisao.aprovada:
            x, custo, latencia = ra.pontuacao, ra.custo_usd, ra.latencia_ms
        else:
            x = rb.pontuacao
            custo, latencia = _soma(ra.custo_usd, rb.custo_usd), _soma(ra.latencia_ms, rb.latencia_ms)
        saida.append(Registro(f"{ra.braco} -> {rb.braco}", ra.foto, 0, x, custo, latencia))
    return saida
