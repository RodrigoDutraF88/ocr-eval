"""Transforma as métricas em texto: critério de decisão, conclusão, cinco perguntas e limitações.

O critério foi fixado antes dos resultados e está em config/regras.yaml (decisao).
"""

from __future__ import annotations

from itertools import combinations

from . import configuracao, metricas
from .metricas import AMOSTRA_PEQUENA, Taxa
from .resultados import Execucao


# --------------------------------------------------------------------------- números
def numero(v: float | None, casas: int = 1) -> str:
    return "-" if v is None else f"{v:,.{casas}f}".replace(",", " ").replace(".", ",")


def pct(v: float | None) -> str:
    return "-" if v is None else f"{numero(v * 100)}%"


def intervalo(t: Taxa) -> str:
    return "-" if t.valor is None else f"{pct(t.baixo)} a {pct(t.alto)}"


def taxa_texto(t: Taxa, unidade: str = "fotos") -> str:
    """Zero erros nunca aparece como "0%" sozinho."""
    if t.valor is None:
        return "sem dados"
    if t.num == 0:
        return f"0 em {t.den:.0f} {unidade} (até {pct(t.alto)} ainda é possível)"
    return f"{pct(t.valor)} (IC 95%: {intervalo(t)})"


# -------------------------------------------------------------------------- critério
def avaliar_candidatos(resumo: dict, referencia: str | None) -> list[dict]:
    """Um candidato só substitui a referência se passar nas quatro condições."""
    if not referencia:
        return []
    d = configuracao.regras()["decisao"]
    comparado = {(c["metrica"], c["b"]): c for c in resumo["comparacoes"]}
    saida = []
    for nome, b in resumo["bracos"].items():
        if nome == referencia:
            continue
        silencioso, placa = comparado["erro_silencioso", nome], comparado["placa_correta", nome]
        custo, p95 = b["operacao"]["custo_por_mil_fotos"], b["operacao"]["latencia_p95_ms"]
        condicoes = {
            "reduz o erro silencioso com diferença clara":
                silencioso["p_corrigido"] < d["significancia"] and silencioso["so_a"] > silencioso["so_b"],
            "não piora a placa inteira correta":
                not (placa["p_corrigido"] < d["significancia"] and placa["so_a"] > placa["so_b"]),
            f"custa até US$ {d['custo_max_usd_por_mil_fotos']} por mil fotos":
                custo is not None and custo <= d["custo_max_usd_por_mil_fotos"],
            f"responde em até {d['latencia_p95_max_ms'] / 1000:.0f} s no p95":
                p95 is not None and p95 <= d["latencia_p95_max_ms"],
        }
        saida.append({"braco": nome, "condicoes": condicoes, "aprovado": all(condicoes.values())})
    return saida


def referencia_real(m: dict) -> str | None:
    """A referência só vale como "modelo atual" se for mesmo o modelo em produção."""
    atual = [b["nome"] for b in m["bracos"] if b["modelo"] == "modelo-atual"]
    return atual[0] if atual else None


# ------------------------------------------------------------------------- conclusão
def certeza(ex: Execucao) -> str:
    m, n = ex.manifesto, len(ex.manifesto["fotos"])
    if m["simulado"]:
        return "nenhuma sobre modelos reais, porque os modelos são simulados"
    if m["conjunto"] == "sintetico":
        return "baixa: placas sintéticas não representam as fotos da operação"
    if not m["conjunto"].startswith("operacao"):
        return f"baixa: {n} fotos que não são da operação"
    if m["particao"] != "teste":
        return f"média: {n} fotos da operação, mas da partição usada para ajustes"
    return f"{'alta' if n >= 300 else 'média'}: {n} fotos da operação na partição de teste"


def conclusao(ex: Execucao, resumo: dict) -> list[str]:
    """No máximo cinco linhas."""
    m = ex.manifesto
    linhas = []
    if m["simulado"]:
        linhas.append("Modelos simulados. Estes números testam o ambiente e não dizem nada sobre modelos reais.")
    candidatos = avaliar_candidatos(resumo, m["referencia"])
    aprovados = [c["braco"] for c in candidatos if c["aprovado"]]
    if not candidatos:
        linhas.append("Não há referência nesta execução, então não dá para dizer se algo melhorou.")
    elif aprovados:
        linhas.append(f"Cumpre o critério para substituir {m['referencia']}: {', '.join(aprovados)}.")
    else:
        linhas.append(f"Nenhum candidato cumpre o critério para substituir {m['referencia']}.")
    if not m["simulado"] and not referencia_real(m):
        linhas.append("O modelo em produção ainda não foi informado; a referência dele segue pendente.")
    # empate no erro silencioso: vale quem acerta mais placas
    melhor, b = min(resumo["bracos"].items(), key=lambda kv: (kv[1]["principais"]["erro_silencioso_foto"].valor,
                                                             -kv[1]["principais"]["placa_correta"].valor))
    linhas.append(f"Menor erro silencioso observado: {melhor}, {taxa_texto(b['principais']['erro_silencioso_foto'])}.")
    linhas.append(f"Grau de certeza: {certeza(ex)}.")
    return linhas[:5]


# ---------------------------------------------------------------- dupla e cascata
def _familia(m: dict, nome: str) -> str:
    modelo = m["modelos"][next(b["modelo"] for b in m["bracos"] if b["nome"] == nome)]
    return modelo.get("familia") or modelo["provedor"]


def estrategias(ex: Execucao) -> list[dict]:
    """Calculadas com as respostas já gravadas, sem novas chamadas."""
    m = ex.manifesto
    modelo_de = {b["nome"]: b["modelo"] for b in m["bracos"]}
    custos = {n: metricas.operacao(rs)["custo_por_mil_fotos"] or 0 for n, rs in ex.bracos.items()}
    saida = []
    for a, b in combinations(sorted(ex.bracos, key=custos.get), 2):
        if modelo_de[a] == modelo_de[b]:
            continue
        for tipo, conta in (("dupla", metricas.dupla), ("cascata", metricas.cascata)):
            rs = conta(ex.bracos[a], ex.bracos[b])
            saida.append({
                "tipo": tipo, "a": a, "b": b, "familias_diferentes": _familia(m, a) != _familia(m, b),
                "principais": metricas.principais(rs), "operacao": metricas.operacao(rs),
                "admin": sum(not r.pontuacao.decisao.aprovada for r in rs), "fotos": len(rs),
                "fotos_com_erro": sum(r.pontuacao.erros_silenciosos() > 0 for r in rs),
            })
    return saida


# ---------------------------------------------------------------- cinco perguntas
def perguntas(ex: Execucao, resumo: dict, combinadas: list[dict]) -> list[tuple[str, str]]:
    m = ex.manifesto
    atual = referencia_real(m)
    aviso = "Demonstração com modelo simulado. " if m["simulado"] else ""

    if atual:
        b = resumo["bracos"][atual]
        grupos = [(g["erro_silencioso_foto"].valor, nome) for tipo in b["por_grupo"].values()
                  for nome, g in tipo.items() if not g["amostra_pequena"]]
        r1 = f"Erro silencioso em {taxa_texto(b['principais']['erro_silencioso_foto'])}."
        r1 += f" Pior grupo com amostra suficiente: {max(grupos)[1]}." if grupos else " Nenhum grupo tem amostra suficiente."
    else:
        r1 = "Falta informar o modelo e o prompt em produção. Sem eles, não há como medir."

    candidatos = avaliar_candidatos(resumo, m["referencia"])
    if not atual:
        r2 = f"{aviso}Falta a referência do modelo atual."
        if candidatos:
            r2 += f" Contra {m['referencia']}: " + "; ".join(
                f"{c['braco']} {'cumpre' if c['aprovado'] else 'não cumpre'} o critério" for c in candidatos) + "."
    else:
        r2 = "; ".join(f"{c['braco']} {'cumpre' if c['aprovado'] else 'não cumpre'} o critério" for c in candidatos) + "."

    r3 = aviso + "; ".join(
        f"{n}: {b['principais']['erro_silencioso_foto'].num:.0f} de {b['principais']['erro_silencioso_foto'].den:.0f} leituras"
        for n, b in resumo["bracos"].items()) + " teriam erro aprovado sem revisão."

    duplas = [e for e in combinadas if e["tipo"] == "dupla"]
    if duplas:
        d = min(duplas, key=lambda e: (e["fotos_com_erro"], e["admin"]))
        r4 = (f"{aviso}{d['a']} com {d['b']}: {d['admin']} de {d['fotos']} fotos iriam para revisão e "
              f"{d['fotos_com_erro']} ainda seriam aprovadas com erro.")
    else:
        r4 = "Esta execução tem um modelo só. É preciso rodar pelo menos dois."

    ajustes = {(b["prompt"], str(b.get("preprocessamento"))) for b in m["bracos"]}
    r5 = ("Compare os braços do mesmo modelo na tabela de modelos." if len(ajustes) > 1 else
          "Não foi testado aqui. Depende dos experimentos de prompt, resolução e recorte (Fase 4).")
    return [
        ("Quanto o modelo atual erra, e em que tipo de foto?", r1),
        ("Algum modelo de custo parecido erra menos? Um mais caro compensa?", r2),
        ("Quantos erros passariam despercebidos na aprovação automática?", r3),
        ("Com dois modelos lendo a mesma foto, quantas iriam para o admin e quantos erros escapariam?", r4),
        ("Melhorar prompt, resolução ou recorte rende mais do que trocar de modelo?", r5),
    ]


# --------------------------------------------------------------------- limitações
def limitacoes(ex: Execucao) -> list[str]:
    m, n = ex.manifesto, len(ex.manifesto["fotos"])
    d = configuracao.regras()["decisao"]
    linhas = []
    if m["simulado"]:
        linhas.append("Modelo simulado: as respostas partem do gabarito e recebem erros sorteados. "
                      "Custo e latência são fictícios.")
    linhas += {
        "sintetico": ["Conjunto sintético: serve para testar o código e isolar dificuldades. "
                      "Ele não decide qual modelo é melhor.",
                      "Nas placas sintéticas, a legibilidade é estimada por limites fixos de tamanho, borrão, "
                      "contraste e cobertura. Confira a folha de contato."],
        "internet": ["Fotos da internet: tiradas por outros motivos, em outras épocas e com outras câmeras. "
                     "Ajudam a descartar modelos ruins, mas não medem o erro da operação."],
    }.get(m["conjunto"], ["Fotos da operação: confira se a amostra foi sorteada e se o gabarito foi feito "
                          "sem ver a leitura do modelo."])
    linhas.append(f"Este relatório cobre só o conjunto {m['conjunto']}, partição {m['particao']}, com {n} fotos. "
                  "Resultados de conjuntos diferentes nunca são somados.")
    if m["particao"] == "dev":
        linhas.append("A partição dev é usada para ajustes, então o resultado tende a ser otimista.")
    if m["usos_anteriores_do_teste"]:
        linhas.append(f"A partição de teste já tinha sido usada em {len(m['usos_anteriores_do_teste'])} execução(ões): "
                      f"{', '.join(m['usos_anteriores_do_teste'])}. Ela deixou de ser uma confirmação independente.")
    linhas.append(f"Grupos com menos de {AMOSTRA_PEQUENA} fotos aparecem como amostra pequena e não sustentam conclusão.")
    linhas.append("Sem histórico de preços do posto, a regra de variação brusca não atuou.")
    if d["provisorio"]:
        linhas.append(f"Os limites de custo (US$ {d['custo_max_usd_por_mil_fotos']} por mil fotos) e de latência "
                      f"({d['latencia_p95_max_ms'] / 1000:.0f} s no p95) são provisórios.")
    return linhas


FINE_TUNING = (
    "Fine-tuning ficou fora do projeto. Só valeria tentar se, com fotos da operação, o melhor modelo ainda errasse "
    "acima do aceitável depois dos testes de prompt, resolução, recorte e dupla; se os erros se concentrassem em um "
    "padrão repetido (por exemplo, um tipo de LED); e se houvesse alguns milhares de fotos conferidas por uma pessoa.")
