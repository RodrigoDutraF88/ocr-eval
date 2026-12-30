"""Lê uma execução gravada e calcula os números oficiais, sem chamar modelo nenhum."""

from __future__ import annotations

import json
from dataclasses import dataclass

from . import configuracao, metricas
from .esquema import Foto, ler_gabarito
from .executar import hash_arquivo
from .leitura import gravar_json, nome_bruta
from .metricas import Registro, Taxa
from .pontuar import FALHA_PROVEDOR, pontuar_foto

NAO_EXECUTADO = "não executado: sem resposta gravada"


@dataclass
class Execucao:
    manifesto: dict
    fotos: dict[str, Foto]
    bracos: dict[str, list[Registro]]      # na ordem do experimento
    avisos: list[str]


def carregar(id_execucao: str) -> Execucao:
    pasta = configuracao.pasta_resultados() / id_execucao
    if not (pasta / "manifesto.json").exists():
        raise SystemExit(f"Execução '{id_execucao}' não encontrada em {configuracao.pasta_resultados()}.")
    m = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    origem = configuracao.pasta_dados() / m["conjunto"]
    fotos = ler_gabarito(origem)
    avisos = []
    if hash_arquivo(origem / "gabarito.csv") != m["hash_gabarito"]:
        avisos.append("O gabarito mudou depois desta execução. Os números usam o gabarito de agora.")
    if hash_arquivo(configuracao.CONFIG / "regras.yaml") != m["hash_regras"]:
        avisos.append("As regras mudaram depois desta execução. Os números usam as regras de agora.")
    sumidas = [f for f in m["fotos"] if f not in fotos]
    if sumidas:
        raise SystemExit(f"{len(sumidas)} fotos desta execução não estão mais no gabarito (ex.: {sumidas[0]}).")

    bracos: dict[str, list[Registro]] = {}
    for b in m["bracos"]:
        bracos[b["nome"]] = [
            _registro(pasta, b["nome"], fotos[f], k) for f in m["fotos"] for k in range(m["repeticoes"])]
    faltam = sum(r.pontuacao.detalhe == NAO_EXECUTADO for rs in bracos.values() for r in rs)
    if faltam:
        avisos.append(f"{faltam} leituras previstas não têm resposta gravada e contam como falha.")
    falhas = sum(r.pontuacao.situacao == FALHA_PROVEDOR for rs in bracos.values() for r in rs) - faltam
    if falhas:
        avisos.append(f"{falhas} leituras falharam no provedor e contam contra o modelo.")
    return Execucao(m, fotos, bracos, avisos + conferir_promptfoo(pasta, bracos))


def _registro(pasta, braco: str, foto: Foto, repeticao: int) -> Registro:
    nome = nome_bruta(braco, foto.foto_id, repeticao)
    arquivo = pasta / "brutas" / nome
    if not arquivo.exists():
        return Registro(braco, foto, repeticao, pontuar_foto(foto, None, NAO_EXECUTADO))
    r = json.loads(arquivo.read_text(encoding="utf-8"))
    return Registro(braco, foto, repeticao, pontuar_foto(foto, r["texto"], r["erro"]),
                    r["custo_usd"], r["latencia_ms"], f"brutas/{nome}")


def conferir_promptfoo(pasta, bracos: dict[str, list[Registro]]) -> list[str]:
    """O que o Promptfoo mostrou na tela tem de ser igual ao número oficial."""
    arquivo = pasta / "promptfoo.json"
    if not arquivo.exists():
        return ["O arquivo de saída do Promptfoo não existe: a execução foi interrompida."]
    oficiais = {r.arquivo_bruto: r.pontuacao.placa_correta for rs in bracos.values() for r in rs if r.arquivo_bruto}
    vistos = divergentes = 0
    for linha in json.loads(arquivo.read_text(encoding="utf-8"))["results"]["results"]:
        meta = (linha.get("response") or {}).get("metadata") or linha.get("metadata") or {}
        nome = f"brutas/{meta.get('resposta_bruta')}.json"
        if nome in oficiais:
            vistos += 1
            divergentes += bool(linha["success"]) != oficiais[nome]
    avisos = []
    if divergentes:
        avisos.append(f"{divergentes} leituras têm resultado diferente no Promptfoo e em pontuar.py.")
    if vistos != len(oficiais):
        avisos.append(f"O Promptfoo registrou {vistos} de {len(oficiais)} leituras.")
    return avisos


def _simples(valor):
    if isinstance(valor, Taxa):
        return valor.como_dict()
    if isinstance(valor, dict):
        return {k: _simples(v) for k, v in valor.items()}
    return valor


def pontuar(id_execucao: str) -> tuple[Execucao, dict]:
    """Calcula tudo e grava pontuacao.json."""
    ex = carregar(id_execucao)
    m = ex.manifesto
    resumo = {
        "id": m["id"], "simulado": m["simulado"], "conjunto": m["conjunto"], "particao": m["particao"],
        "avisos": ex.avisos,
        "bracos": {nome: {
            "principais": metricas.principais(rs), "apoio": metricas.apoio(rs),
            "operacao": metricas.operacao(rs), "consistencia": metricas.consistencia(rs),
            "confusoes": [[a, b, n] for (a, b), n in metricas.confusoes(rs).most_common()],
            "por_grupo": metricas.por_grupo(rs),
        } for nome, rs in ex.bracos.items()},
        "comparacoes": metricas.comparacoes(ex.bracos, m["referencia"], configuracao.regras()["decisao"]["significancia"]),
    }
    gravar_json(configuracao.pasta_resultados() / id_execucao / "pontuacao.json", {
        **_simples(resumo),
        "leituras": [{"braco": r.braco, "repeticao": r.repeticao, "arquivo_bruto": r.arquivo_bruto,
                      **r.pontuacao.como_dict()} for rs in ex.bracos.values() for r in rs]})
    return ex, resumo


def texto_pontuacao(resumo: dict) -> str:
    def pct(t: Taxa) -> str:
        return "-" if t.valor is None else f"{t.valor:6.1%} [{t.baixo:.1%} a {t.alto:.1%}]"

    linhas = [f"{'SIMULADO  ' if resumo['simulado'] else ''}{resumo['id']}",
              f"{'braço':<26}{'erro silencioso (fotos)':<28}{'placa inteira correta':<28}{'cobertura':<28}"]
    for nome, b in resumo["bracos"].items():
        p = b["principais"]
        linhas.append(f"{nome:<26}{pct(p['erro_silencioso_foto']):<28}{pct(p['placa_correta']):<28}{pct(p['cobertura']):<28}")
    return "\n".join(linhas + [f"Aviso: {a}" for a in resumo["avisos"]])
