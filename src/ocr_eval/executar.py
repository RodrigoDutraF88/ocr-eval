"""Planeja a execução, estima o custo e chama o Promptfoo, que faz as leituras."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import yaml

from . import configuracao, custo, provedores
from .esquema import Foto, ler_gabarito
from .leitura import gravar_json
from .orcamento import Orcamento
from .preprocessamento import preparar

PROMPTFOO_JS = configuracao.RAIZ / "node_modules" / "promptfoo" / "dist" / "src" / "entrypoint.js"
SIMULTANEAS = 2              # aumente só se não houver erro 429
SIMULTANEAS_SIMULADO = 6     # sem API, o limite é o processador
TEMPO_MAXIMO_MS = 600_000    # por leitura, com as novas tentativas


def hash_arquivo(arquivo: Path) -> str:
    return hashlib.sha256(arquivo.read_bytes()).hexdigest()[:16]


def escolher_fotos(conjunto: str, particao: str, maximo: int | None) -> list[Foto]:
    fotos = [f for f in ler_gabarito(configuracao.pasta_dados() / conjunto).values() if f.particao == particao]
    if not fotos:
        raise SystemExit(f"O conjunto '{conjunto}' não tem fotos na partição '{particao}'.")
    if maximo and maximo < len(fotos):
        # ordem pseudoaleatória e estável: não depende da ordem do CSV
        fotos = sorted(fotos, key=lambda f: hashlib.sha256(f.foto_id.encode()).hexdigest())[:maximo]
    return sorted(fotos, key=lambda f: f.foto_id)


def planejar(experimento: str, conjunto: str, particao: str = "dev", maximo: int | None = None) -> dict:
    """A matriz completa do que deve rodar. A contagem final parte daqui, não do que deu certo."""
    e = configuracao.experimento(experimento)
    simulados = {configuracao.eh_simulado(b["modelo"]) for b in e["bracos"]}
    if len(simulados) > 1:
        raise SystemExit("Um experimento não pode misturar modelo simulado com modelo real.")
    limites = [m for m in (maximo, e.get("max_fotos")) if m]
    fotos = escolher_fotos(conjunto, particao, min(limites) if limites else None)
    repeticoes = e.get("repeticoes", 1)
    return {
        "experimento": experimento, "descricao": e.get("descricao", ""), "conjunto": conjunto,
        "particao": particao, "simulado": simulados.pop(), "referencia": e.get("referencia"),
        "repeticoes": repeticoes,
        "sem_cache": bool(e.get("sem_cache")) or repeticoes > 1,   # repetição lida do cache não mede nada
        "bracos": e["bracos"], "fotos": [f.foto_id for f in fotos],
    }


# ------------------------------------------------------------------------- estimativa
def estimar(plano: dict) -> list[dict]:
    fotos = ler_gabarito(configuracao.pasta_dados() / plano["conjunto"])
    tamanhos: dict[str, list[tuple[int, int]]] = {}
    linhas = []
    for b in plano["bracos"]:
        modelo = configuracao.modelo(b["modelo"])
        chamadas = len(plano["fotos"]) * plano["repeticoes"]
        linha = {"braco": b["nome"], "modelo": b["modelo"], "fotos": len(plano["fotos"]),
                 "chamadas": chamadas, "tipico": None, "maximo": None}
        if "preco_entrada" in modelo:
            ajuste = json.dumps(b.get("preprocessamento"), sort_keys=True)
            if ajuste not in tamanhos:
                tamanhos[ajuste] = [preparar(fotos[f], b.get("preprocessamento"))[1:] for f in plano["fotos"]]
            prompt = configuracao.texto_prompt(b["prompt"])
            for campo, conta in (("tipico", custo.custo_tipico), ("maximo", custo.custo_maximo)):
                linha[campo] = plano["repeticoes"] * sum(conta(modelo, prompt, *t) for t in tamanhos[ajuste])
        linhas.append(linha)
    return linhas


def texto_estimativa(plano: dict) -> str:
    linhas = estimar(plano)
    por_mes = configuracao.regras()["decisao"]["fotos_por_mes"]

    def usd(v):
        return "não definido" if v is None else f"US$ {v:.4f}"

    saida = [f"{plano['experimento']} em {plano['conjunto']}/{plano['particao']}: {len(plano['fotos'])} fotos, "
             f"{len(plano['bracos'])} braços, {plano['repeticoes']} leitura(s) por foto",
             f"{'braço':<28}{'chamadas':>9}{'custo típico':>16}{'pior caso':>16}{'típico por mês':>18}"]
    for x in linhas:
        mes = "não definido" if x["tipico"] is None else f"US$ {x['tipico'] / x['chamadas'] * por_mes:.2f}"
        saida.append(f"{x['braco']:<28}{x['chamadas']:>9}{usd(x['tipico']):>16}{usd(x['maximo']):>16}{mes:>18}")
    tipico, maximo = (sum(x[c] or 0 for x in linhas) for c in ("tipico", "maximo"))
    saida.append(f"{'total':<28}{sum(x['chamadas'] for x in linhas):>9}{usd(tipico):>16}{usd(maximo):>16}")
    saida.append(f"Preços de {configuracao.data_precos()}. O pior caso supõe a resposta no tamanho máximo, sem novas tentativas.\n"
                 f"Por mês: {por_mes} fotos em produção, uma leitura por foto, no custo típico desta estimativa.")
    if plano["simulado"]:
        saida.append("Modelos simulados: os valores são fictícios e nada é cobrado.")
    else:
        o = Orcamento()
        saida.append(f"Orçamento: US$ {o.gasto():.4f} usados de US$ {o.limite:.2f} (ORCAMENTO_MAX_USD).")
    return "\n".join(saida)


# --------------------------------------------------------------------------- Promptfoo
def _node() -> str:
    candidatos = [shutil.which("node"), Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/nodejs/node.exe"]
    achado = next((str(c) for c in candidatos if c and Path(c).exists()), None)
    if not achado:
        raise SystemExit("Node.js não encontrado. Veja a instalação no README.md.")
    if not PROMPTFOO_JS.exists():
        raise SystemExit("Promptfoo não instalado. Rode: npm ci")
    return achado


def ambiente_promptfoo() -> dict[str, str]:
    estado = configuracao.pasta_estado() / "promptfoo"
    estado.mkdir(parents=True, exist_ok=True)
    return {
        **os.environ,
        "PROMPTFOO_CONFIG_DIR": str(estado), "PROMPTFOO_LOG_DIR": str(estado / "logs"),
        "PROMPTFOO_PYTHON": sys.executable, "PYTHONUTF8": "1",
        "PROMPTFOO_CACHE_ENABLED": "false",        # o único cache é o de leitura.py
        "PROMPTFOO_DISABLE_TELEMETRY": "1", "PROMPTFOO_DISABLE_UPDATE": "1",
        "PROMPTFOO_DISABLE_REMOTE_GENERATION": "true", "PROMPTFOO_DISABLE_SHARING": "true",
        "PROMPTFOO_FAILED_TEST_EXIT_CODE": "0",    # placa lida errado é resultado, não falha do programa
        "OCR_EVAL_DADOS": str(configuracao.pasta_dados()),
        "OCR_EVAL_RESULTADOS": str(configuracao.pasta_resultados()),
        "OCR_EVAL_ESTADO": str(configuracao.pasta_estado()),
    }


def configurar_promptfoo(plano: dict, pasta: Path) -> Path:
    def uri(caminho: Path) -> str:
        return f"file://{caminho.resolve().as_posix()}"

    nomes_prompts = sorted({b["prompt"] for b in plano["bracos"]})
    dados = {
        "description": f"{plano['id']}{' (SIMULADO)' if plano['simulado'] else ''}",
        "prompts": [{"id": uri(configuracao.PROMPTS / f"{p}.txt"), "label": p} for p in nomes_prompts],
        "providers": [{
            "id": uri(configuracao.PROMPTFOO / "provedor.py"), "label": b["nome"], "prompts": [b["prompt"]],
            "config": {"braco": b, "conjunto": plano["conjunto"], "sem_cache": plano["sem_cache"],
                       "pasta_execucao": str(pasta), "timeout": TEMPO_MAXIMO_MS},
        } for b in plano["bracos"]],
        "defaultTest": {"assert": [{
            "type": "python", "value": uri(configuracao.PROMPTFOO / "assercao.py"),
            "config": {"conjunto": plano["conjunto"]},
        }]},
        "tests": [{"description": f, "vars": {"foto": f}} for f in plano["fotos"]],
    }
    arquivo = pasta / "promptfoo.yaml"
    arquivo.write_text(yaml.safe_dump(dados, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return arquivo


def usos_do_teste(conjunto: str) -> list[str]:
    """Execuções reais que já olharam a partição de teste deste conjunto."""
    usos = []
    for arquivo in sorted(configuracao.pasta_resultados().glob("*/manifesto.json")):
        m = json.loads(arquivo.read_text(encoding="utf-8"))
        if m["conjunto"] == conjunto and m["particao"] == "teste" and not m["simulado"]:
            usos.append(m["id"])
    return usos


def executar(plano: dict, final: bool = False, autorizado: bool = False) -> str:
    """Roda e devolve o id da execução."""
    if plano["particao"] == "teste" and not final:
        raise SystemExit(
            "A partição de teste só roda com --final.\n"
            "Ela serve para confirmar, uma única vez, a escolha feita na partição dev. Se for usada para "
            "ajustar prompt ou regra, o resultado deixa de dizer como o sistema vai em fotos novas.")
    if not plano["simulado"]:
        try:
            for b in plano["bracos"]:
                provedores.obter(b["modelo"], configuracao.modelo(b["modelo"]))
        except provedores.ErroProvedor as e:
            raise SystemExit(f"Nada foi executado: {e}.") from e
        if not autorizado:
            raise SystemExit(f"{texto_estimativa(plano)}\n\nNada foi executado. Esta execução é paga: "
                             "confira a estimativa e repita com --autorizo-gasto.")
    node = _node()

    agora = datetime.now()
    plano = {
        "id": f"{agora:%Y%m%d-%H%M%S}-{plano['experimento']}-{plano['conjunto']}", **plano,
        "criado_em": agora.isoformat(timespec="seconds"),
        "usos_anteriores_do_teste": usos_do_teste(plano["conjunto"]) if plano["particao"] == "teste" else [],
        "modelos": {b["modelo"]: configuracao.modelo(b["modelo"]) for b in plano["bracos"]},
        "data_precos": configuracao.data_precos(),
        "prompts": {b["prompt"]: configuracao.texto_prompt(b["prompt"]) for b in plano["bracos"]},
        "hash_gabarito": hash_arquivo(configuracao.pasta_dados() / plano["conjunto"] / "gabarito.csv"),
        "hash_regras": hash_arquivo(configuracao.CONFIG / "regras.yaml"),
    }
    pasta = configuracao.pasta_resultados() / plano["id"]
    pasta.mkdir(parents=True)
    gravar_json(pasta / "manifesto.json", plano)

    comando = [node, str(PROMPTFOO_JS), "eval", "-c", str(configurar_promptfoo(plano, pasta)),
               "--no-cache", "--no-share", "--no-table", "--no-progress-bar", "-j",
               str(SIMULTANEAS_SIMULADO if plano["simulado"] else SIMULTANEAS),
               "--repeat", str(plano["repeticoes"]), "-o", str(pasta / "promptfoo.json")]
    total = len(plano["fotos"]) * len(plano["bracos"]) * plano["repeticoes"]
    print(f"Rodando {total} leituras pelo Promptfoo...", flush=True)
    # a pasta promptfoo/ não tem .env: assim o Promptfoo nunca carrega as chaves
    with (pasta / "promptfoo.log").open("w", encoding="utf-8") as log:
        codigo = subprocess.run(comando, cwd=configuracao.PROMPTFOO, env=ambiente_promptfoo(),
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT).returncode
    if codigo != 0:
        print(f"O Promptfoo terminou com código {codigo}. Veja {pasta / 'promptfoo.log'}.", file=sys.stderr)
    return plano["id"]


def ver() -> int:
    return subprocess.run([_node(), str(PROMPTFOO_JS), "view", "--yes"], cwd=configuracao.PROMPTFOO,
                          env=ambiente_promptfoo()).returncode
