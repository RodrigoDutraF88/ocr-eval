"""Monta o conjunto sintético: sorteia postos e fotos, grava imagens, gabarito e folhas de contato."""

from __future__ import annotations

import csv
import random
import shutil
from concurrent.futures import ProcessPoolExecutor
from decimal import Decimal
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from .. import configuracao
from ..esquema import CAMPOS_GABARITO, SEM_PRECO, Foto, ler_gabarito
from . import cena, placa

FOTOS_POR_POSTO = 4
ANO_FICTICIO = "2026"      # liga a regra de faixa de preço; não é a data de uma foto real
PALETAS = [  # fundo, faixa, texto, número
    ((245, 245, 240), (20, 60, 140), (20, 20, 30), (15, 15, 20)),
    ((250, 215, 40), (150, 25, 25), (25, 25, 25), (160, 15, 15)),
    ((25, 95, 60), (240, 240, 235), (250, 250, 245), (255, 255, 255)),
    ((30, 40, 75), (235, 130, 30), (245, 245, 250), (255, 235, 90)),
    ((235, 235, 235), (200, 40, 40), (30, 30, 30), (10, 60, 150)),
]
CONDICOES = [(["nao_informada"], .52), (["a_vista"], .12), (["a_vista", "credito"], .24),
             (["nao_informada", "app_ou_fidelidade"], .12)]


def _posto(semente: int, n: int) -> dict:
    rng = random.Random(f"{semente}-posto-{n}")
    estilo = rng.choices(["led", "impressa", "trocavel", "pintada", "lona"], [.42, .2, .16, .12, .1])[0]
    cores = rng.choice(PALETAS if estilo != "led" else PALETAS[2:4] + [((35, 35, 40), (180, 30, 30), (245, 245, 245), 0)])
    claro = sum(cores[1]) > 380
    comuns = ["gasolina_comum", "gasolina_aditivada", "etanol", "diesel_s10"]
    outros = [c for c in placa.NOMES if c not in comuns]
    qtd = rng.choices([2, 3, 4, 5, 6], [.12, .25, .3, .2, .13])[0]
    produtos = rng.sample(comuns, min(qtd, 4)) if qtd < 4 else comuns + rng.sample(outros, qtd - 4)
    if qtd == 3 and rng.random() < .35:
        produtos[-1] = rng.choice(outros)
    return {
        "estilo": estilo, "marca": rng.choice(placa.MARCAS), "cores": cores,
        "cor_marca": (25, 25, 30) if claro else (255, 255, 255),
        "cor_led": rng.choice(list(placa.CORES_LED)),
        "fonte_texto": rng.choice(placa.FONTE_TEXTO),
        "fonte_numero": rng.choice(placa.FONTE_PINTADA if estilo == "pintada" else placa.FONTE_IMPRESSA),
        "nomes": {c: rng.choice(v) for c, v in placa.NOMES.items()},
        "titulos": {c: rng.choice(v) for c, v in placa.TITULOS_CONDICAO.items()},
        "produtos": sorted(produtos, key=list(placa.NOMES).index),
        "condicoes": rng.choices([c for c, _ in CONDICOES], [p for _, p in CONDICOES])[0],
        "particao": "dev" if n % 5 < 3 else "teste",       # divide por posto, não por foto
    }


def _sortear_precos(rng: random.Random, posto: dict) -> list[tuple[str, dict[str, str]]]:
    regras = configuracao.regras()
    g = regras["gerador"]
    tres_casas = rng.random() < g["proporcao_tres_casas"]

    def centavos(valor: float) -> Decimal:
        if rng.random() < g["proporcao_confundiveis"]:
            return Decimal(int(valor)) + Decimal(rng.choice(g["centavos_confundiveis"])) / 100
        return Decimal(f"{valor:.2f}")

    def texto(v: Decimal) -> str:
        return f"{v:.2f}" + (str(rng.choice([9, 9, 7])) if tres_casas else "")

    bases: dict[str, Decimal] = {}
    for comb in posto["produtos"]:
        minimo, maximo = (float(v) for v in regras["faixas"][comb])
        # meio da faixa: sobra espaço para o preço no crédito
        bases[comb] = centavos(rng.uniform(minimo + (maximo - minimo) * .25, minimo + (maximo - minimo) * .7))
    for maior, menor in regras["relacoes_combustivel"]:     # em geral o aditivado custa mais
        if maior in bases and menor in bases and bases[maior] < bases[menor] and rng.random() < .97:
            bases[maior] = bases[menor] + Decimal(rng.choice([10, 20, 30, 15])) / 100

    itens = []
    for comb, base in bases.items():
        por_condicao = {}
        for cond in posto["condicoes"]:
            ajuste = {"credito": rng.choice([10, 20, 30]), "app_ou_fidelidade": -rng.choice([10, 15, 20])}.get(cond, 0)
            por_condicao[cond] = texto(base + Decimal(ajuste) / 100)
        itens.append((comb, por_condicao))
    return itens


def _sortear_niveis(rng: random.Random, estilo: str | None) -> dict[str, str]:
    opcoes = [d for d in cena.DEGRADACOES if estilo == "led" or d not in cena.SO_LED]
    if estilo is None:
        opcoes = ["noite", "chuva", "desfoque", "compressao"]
    qtd = rng.choices([0, 1, 2, 3], [.2, .45, .25, .1])[0]
    niveis = {d: rng.choices(cena.NIVEIS, [.4, .35, .25])[0] for d in rng.sample(opcoes, qtd)}
    return {d: niveis[d] for d in cena.DEGRADACOES if d in niveis}


def _gerar_foto(args: tuple[int, int, str]) -> list[dict]:
    semente, n, pasta = args
    rng = random.Random(f"{semente}-foto-{n}")
    n_posto = n // FOTOS_POR_POSTO
    posto = _posto(semente, n_posto)
    sorteio = rng.random()
    sem_placa, so_armadilha = sorteio < .04, .04 <= sorteio < .08
    niveis = _sortear_niveis(rng, None if sem_placa else posto["estilo"])

    if sem_placa:
        desenhada = None
    else:
        itens = [] if so_armadilha else _sortear_precos(rng, posto)
        queimados = cena.QUEIMADOS.get(niveis.get("segmento_apagado"), 0)
        desenhada = placa.desenhar(rng, posto, itens, queimados)
    resultado = cena.compor(rng, desenhada, niveis)

    foto_id = f"sint_{n + 1:04d}"
    qualidade = {None: 92, "leve": 45, "media": 22, "forte": 9}[niveis.get("compressao")]
    ok, dados = cv2.imencode(".jpg", resultado["imagem"], [cv2.IMWRITE_JPEG_QUALITY, qualidade])
    if not ok:
        raise RuntimeError(f"não consegui gravar {foto_id}")
    (Path(pasta) / "fotos" / f"{foto_id}.jpg").write_bytes(dados.tobytes())

    comum = {
        "foto_id": foto_id, "arquivo": f"fotos/{foto_id}.jpg", "posto_id": f"posto_{n_posto + 1:03d}",
        "tipo_placa": desenhada.tipo if desenhada else "",
        "dificuldades": ";".join(f"{d}:{nivel}" for d, nivel in niveis.items()),
        "particao": posto["particao"], "data_foto": ANO_FICTICIO,
        "recorte": ";".join(map(str, resultado["recorte"])) if resultado["recorte"] else "",
    }
    linhas = [{**comum, "combustivel": p.combustivel, "condicao": p.condicao,
               "preco": p.preco if legivel else "", "legivel": "sim" if legivel else "nao"}
              for p, legivel in resultado["precos"]]
    return linhas or [{**comum, "combustivel": SEM_PRECO, "condicao": "", "preco": "", "legivel": ""}]


def gerar(n: int, semente: int, pasta: Path) -> dict[str, Foto]:
    """Substitui o conjunto sintético anterior. A mesma semente dá o mesmo resultado."""
    if (pasta / "fotos").exists():
        shutil.rmtree(pasta / "fotos")
    (pasta / "fotos").mkdir(parents=True)
    tarefas = [(semente, i, str(pasta)) for i in range(n)]
    if n < 24:
        blocos = list(map(_gerar_foto, tarefas))
    else:
        with ProcessPoolExecutor(max_workers=4) as processos:
            blocos = list(processos.map(_gerar_foto, tarefas, chunksize=8))
    with (pasta / "gabarito.csv").open("w", encoding="utf-8", newline="") as f:
        escritor = csv.DictWriter(f, CAMPOS_GABARITO)
        escritor.writeheader()
        escritor.writerows(linha for bloco in blocos for linha in bloco)
    fotos = ler_gabarito(pasta)
    folhas_de_contato(fotos, pasta)
    return fotos


def folhas_de_contato(fotos: dict[str, Foto], pasta: Path, maximo: int = 60, por_folha: int = 12) -> list[Path]:
    """Fotos com preço ilegível primeiro, depois as de degradação forte, depois as demais."""
    for antiga in pasta.glob("folha_contato_*.jpg"):
        antiga.unlink()

    def prioridade(f: Foto):
        return (all(p.legivel for p in f.precos), not any("forte" in d for d in f.dificuldades), f.foto_id)

    escolhidas = sorted(fotos.values(), key=prioridade)[:maximo]
    cw, ch, texto_h = 620, 430, 150
    f_texto = placa.fonte("consola.ttf", 17)
    arquivos = []
    for inicio in range(0, len(escolhidas), por_folha):
        folha = Image.new("RGB", (cw * 3, (ch + texto_h) * 4), "white")
        d = ImageDraw.Draw(folha)
        for k, foto in enumerate(escolhidas[inicio:inicio + por_folha]):
            x, y = (k % 3) * cw, (k // 3) * (ch + texto_h)
            img = cv2.imdecode(np.fromfile(foto.arquivo, np.uint8), cv2.IMREAD_COLOR)
            if foto.recorte:                              # aproxima, com margem em volta da placa
                rx, ry, rw, rh = foto.recorte
                m = int(max(rw, rh) * .08) + 5
                img = img[max(0, ry - m):ry + rh + m, max(0, rx - m):rx + rw + m]
            im = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
            fator = min((cw - 10) / im.width, (ch - 10) / im.height)
            im = im.resize((round(im.width * fator), round(im.height * fator)), Image.Resampling.LANCZOS)
            folha.paste(im, (x + (cw - im.width) // 2, y + 5))
            linhas = [f"{foto.foto_id}  {' '.join(foto.dificuldades) or 'sem dificuldade'}"]
            precos = [f"{p.combustivel[:14]}/{p.condicao[:7]}={p.preco or 'ILEGÍVEL'}" for p in foto.precos] or ["sem preço"]
            linhas += ["  ".join(precos[i:i + 2]) for i in range(0, len(precos), 2)]
            for j, linha in enumerate(linhas[:7]):
                d.text((x + 8, y + ch + 2 + j * 20), linha, font=f_texto, fill=(180, 0, 0) if "ILEG" in linha else "black")
        arquivos.append(pasta / f"folha_contato_{inicio // por_folha + 1:02d}.jpg")
        folha.save(arquivos[-1], quality=88)
    return arquivos
