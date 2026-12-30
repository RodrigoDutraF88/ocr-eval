"""Desenha a placa de frente, sem degradação, e devolve onde está cada texto."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

LARGURA = 900
Caixa = tuple[float, float, float, float]

MARCAS = ["POSTO IPÊ AZUL", "REDE CAPIVARA", "POSTO TRÊS LAGOAS", "AUTO POSTO JATOBÁ", "REDE SERIEMA",
          "POSTO LUA CHEIA", "POSTO PEDRA ALTA", "REDE TUIUIÚ", "POSTO BOA SOMBRA", "POSTO VENTANIA"]
NOMES = {
    "gasolina_comum": ["GASOLINA C", "GASOLINA COMUM", "GASOLINA", "GAS. COMUM"],
    "gasolina_aditivada": ["GASOL. ADIT.", "GASOLINA ADITIVADA", "G. ADITIVADA"],
    "gasolina_premium": ["GASOLINA PREMIUM", "GASOL. PREMIUM"],
    "etanol": ["ETANOL", "ETANOL COMUM"],
    "etanol_aditivado": ["ETANOL ADIT.", "ETANOL ADITIVADO"],
    "diesel_s10": ["DIESEL S-10", "S-10", "DIESEL S10"],
    "diesel_s10_aditivado": ["S-10 ADITIVADO", "DIESEL S10 ADIT."],
    "diesel_s500": ["DIESEL S500", "S-500"],
    "diesel_s500_aditivado": ["S500 ADITIVADO", "DIESEL S500 ADIT."],
    "gnv": ["GNV"],
}
TITULOS_CONDICAO = {
    "a_vista": ["À VISTA", "DINHEIRO/PIX"], "credito": ["CRÉDITO", "CARTÃO CRÉD."],
    "debito": ["DÉBITO"], "app_ou_fidelidade": ["NO APP", "CLIENTE APP"], "nao_informada": ["PREÇO"],
}
# números fictícios de propósito
ARMADILHAS = ["TEL (00) 3555-0134", "CNPJ 00.000.000/0001-00", "ABERTO 24H", "SEG A SÁB 06:00 ÀS 22:00",
              "TROCA DE ÓLEO R$ 89,90", "CAFÉ + PÃO R$ 7,99", "DUCHA GRÁTIS", "WHATS (00) 95555-0178"]

FONTES = Path("C:/Windows/Fonts")
FONTE_TEXTO = ["arialbd.ttf", "bahnschrift.ttf", "tahomabd.ttf", "verdanab.ttf"]
FONTE_IMPRESSA = ["arialbd.ttf", "bahnschrift.ttf", "impact.ttf", "ARIALNB.TTF"]
FONTE_PINTADA = ["segoeprb.ttf", "comicbd.ttf", "Inkfree.ttf"]

SEGMENTOS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd",
             "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg"}
CORES_LED = {"vermelho": (255, 45, 30), "verde": (60, 255, 90), "ambar": (255, 170, 20), "branco": (240, 245, 255)}


@dataclass
class PrecoDesenhado:
    combustivel: str
    condicao: str
    preco: str                      # com ponto
    digitos: list[Caixa]            # caixa de cada dígito na placa
    rotulos: list[Caixa]            # nome do produto e título da coluna
    legivel: bool = True


@dataclass
class Placa:
    imagem: Image.Image
    tipo: str
    precos: list[PrecoDesenhado] = field(default_factory=list)
    brilho: Image.Image | None = None   # só a luz dos LEDs, para a noite e o brilho


def fonte(nome: str, tamanho: int) -> ImageFont.FreeTypeFont:
    arquivo = FONTES / nome
    return ImageFont.truetype(str(arquivo), tamanho) if arquivo.exists() else ImageFont.load_default(tamanho)


def fonte_que_cabe(texto: str, nome: str, tamanho: int, largura: float) -> ImageFont.FreeTypeFont:
    while tamanho > 12 and fonte(nome, tamanho).getlength(texto) > largura:
        tamanho -= 2
    return fonte(nome, tamanho)


def leitura_unica(digito: str, apagado: str) -> bool | None:
    """Dígito com um segmento queimado ainda é legível? None se virou outro dígito válido."""
    aceso = set(SEGMENTOS[digito]) - {apagado}
    if any(set(s) == aceso for s in SEGMENTOS.values()):
        return None
    return sum(aceso < set(s) and len(s) == len(aceso) + 1 for s in SEGMENTOS.values()) == 1


def _digito_led(d: ImageDraw.ImageDraw, valor: str, x: float, y: float, w: float, h: float, cor, apagado="") -> None:
    e = w * 0.20                      # espessura do segmento
    g = e * 0.12                      # folga entre segmentos
    x0, x1 = x + e / 2, x + w - e / 2
    ys = (y + e / 2, y + h / 2, y + h - e / 2)

    def deitado(yc):
        a, b = x0 + g, x1 - g
        return [(a, yc), (a + e / 2, yc - e / 2), (b - e / 2, yc - e / 2), (b, yc), (b - e / 2, yc + e / 2), (a + e / 2, yc + e / 2)]

    def em_pe(xc, ya, yb):
        a, b = ya + g, yb - g
        return [(xc, a), (xc + e / 2, a + e / 2), (xc + e / 2, b - e / 2), (xc, b), (xc - e / 2, b - e / 2), (xc - e / 2, a + e / 2)]

    formas = {"a": deitado(ys[0]), "g": deitado(ys[1]), "d": deitado(ys[2]),
              "f": em_pe(x0, ys[0], ys[1]), "b": em_pe(x1, ys[0], ys[1]),
              "e": em_pe(x0, ys[1], ys[2]), "c": em_pe(x1, ys[1], ys[2])}
    for s in SEGMENTOS[valor]:
        if s != apagado:
            d.polygon(formas[s], fill=cor)


def desenhar(rng: random.Random, posto: dict, itens: list[tuple[str, dict[str, str]]], queimados: int = 0) -> Placa:
    """itens: [(combustivel, {condicao: preco})]. queimados: dígitos de LED com segmento apagado."""
    estilo = posto["estilo"]
    condicoes = list(itens[0][1]) if itens else []
    com_titulo = condicoes not in ([], ["nao_informada"])
    linha_h, topo = 128, 135
    titulo_h = 62 if com_titulo else 0
    rodape = 0 if rng.random() < 0.35 and itens else 96
    altura = topo + titulo_h + linha_h * max(len(itens), 1) + rodape + 18

    fundo, faixa, tinta, cor_num = posto["cores"]
    img = Image.new("RGB", (LARGURA, altura), fundo)
    luz = Image.new("RGB", img.size, 0) if estilo == "led" else None
    d = ImageDraw.Draw(img)
    f_texto = posto["fonte_texto"]

    d.rectangle([0, 0, LARGURA, topo - 12], fill=faixa)
    f = fonte_que_cabe(posto["marca"], f_texto, 74, LARGURA - 80)
    d.text((LARGURA / 2, (topo - 12) / 2), posto["marca"], font=f, fill=posto["cor_marca"], anchor="mm")

    x_precos = 440 if len(condicoes) < 2 else 372
    largura_col = (LARGURA - x_precos - 20) / max(len(condicoes), 1)
    titulos: dict[str, Caixa] = {}
    if com_titulo:
        for c, cond in enumerate(condicoes):
            texto = posto["titulos"][cond]
            centro = (x_precos + largura_col * (c + .5), topo + titulo_h / 2)
            ft = fonte_que_cabe(texto, f_texto, 46, largura_col - 24)
            d.text(centro, texto, font=ft, fill=tinta, anchor="mm")
            titulos[cond] = d.textbbox(centro, texto, font=ft, anchor="mm")

    precos: list[PrecoDesenhado] = []
    for n, (comb, por_condicao) in enumerate(itens):
        y = topo + titulo_h + n * linha_h
        if n:
            d.line([20, y, LARGURA - 20, y], fill=faixa, width=3)
        nome = posto["nomes"][comb]
        fn = fonte_que_cabe(nome, f_texto, 56, x_precos - 45)
        d.text((26, y + linha_h / 2), nome, font=fn, fill=tinta, anchor="lm")
        caixa_nome = d.textbbox((26, y + linha_h / 2), nome, font=fn, anchor="lm")
        for c, (cond, preco) in enumerate(por_condicao.items()):
            area = (x_precos + largura_col * c + 8, y + 10, x_precos + largura_col * (c + 1) - 8, y + linha_h - 10)
            rotulos = [caixa_nome] + ([titulos[cond]] if cond in titulos else [])
            precos.append(PrecoDesenhado(comb, cond, preco, [], rotulos))
            if estilo != "led":
                precos[-1].digitos = _numero_impresso(d, rng, posto, preco, area, cor_num)

    if estilo == "led":
        alvos = [(i, k) for i, p in enumerate(precos) for k in range(len(p.preco.replace(".", "")))]
        queimar = set(rng.sample(alvos, min(queimados, len(alvos))))
        dl = ImageDraw.Draw(luz)
        for i, p in enumerate(precos):
            n = [comb for comb, _ in itens].index(p.combustivel)
            c = condicoes.index(p.condicao)
            y = topo + titulo_h + n * linha_h
            area = (x_precos + largura_col * c + 8, y + 10, x_precos + largura_col * (c + 1) - 8, y + linha_h - 10)
            d.rectangle(area, fill=(12, 12, 14))
            _numero_led(dl, rng, p, area, CORES_LED[posto["cor_led"]], {k for j, k in queimar if j == i})
        img.paste(luz, mask=luz.convert("L").point(lambda v: 255 if v else 0))

    if rodape:
        textos = rng.sample(ARMADILHAS, 2)
        y = altura - rodape + 28
        for t, x, ancora in ((textos[0], 26, "lm"), (textos[1], LARGURA - 26, "rm")):
            d.text((x, y + 12), t, font=fonte_que_cabe(t, f_texto, 40, LARGURA / 2 - 45), fill=tinta, anchor=ancora)

    if estilo == "lona":
        img = _ondular(img, rng)
    tipo = "impressa" if estilo == "trocavel" else estilo
    return Placa(img, tipo, precos, luz)


def _numero_led(d, rng, p: PrecoDesenhado, area: Caixa, cor, queimar: set[int]) -> None:
    x0, y0, x1, y1 = area
    digitos = p.preco.replace(".", "")
    h = (y1 - y0) * 0.80
    passo = min(h * 0.68, (x1 - x0 - 16) / (len(digitos) + 0.35))
    w = passo * 0.76
    h = min(h, w * 2.0)
    x = x0 + (x1 - x0 - passo * (len(digitos) + .3)) / 2
    y = y0 + (y1 - y0 - h) / 2
    for k, valor in enumerate(digitos):
        apagado = ""
        if k in queimar:
            opcoes = [s for s in SEGMENTOS[valor] if leitura_unica(valor, s) is not None]
            if opcoes:
                apagado = rng.choice(opcoes)
                p.legivel = p.legivel and bool(leitura_unica(valor, apagado))
        _digito_led(d, valor, x, y, w, h, cor, apagado)
        p.digitos.append((x, y, x + w, y + h))
        x += passo
        if k == p.preco.index(".") - 1:   # vírgula
            r = h * 0.075
            d.polygon([(x - passo * .16, y + h - r), (x + r * 1.5 - passo * .16, y + h - r),
                       (x + r - passo * .16, y + h + r * 1.6), (x - passo * .16, y + h + r)], fill=cor)
            x += passo * 0.3


def _numero_impresso(d, rng, posto, preco: str, area: Caixa, cor) -> list[Caixa]:
    x0, y0, x1, y1 = area
    texto = preco.replace(".", ",")
    f = fonte_que_cabe(texto, posto["fonte_numero"], 104, x1 - x0 - 24)
    trocavel = posto["estilo"] == "trocavel"
    if trocavel and sum(cor) > 380:
        cor = (20, 20, 25)            # a peça é branca: número claro sumiria
    espaco = 5 if trocavel else 0
    total = sum(f.getlength(c) + espaco for c in texto)
    x, meio = x0 + (x1 - x0 - total) / 2, (y0 + y1) / 2
    caixas = []
    for c in texto:
        larg = f.getlength(c)
        dy = rng.uniform(-5, 5) if trocavel else (rng.uniform(-3, 3) if posto["estilo"] == "pintada" else 0)
        if trocavel and c != ",":
            d.rectangle([x - 1, y0 + 2 + dy, x + larg + 1, y1 - 2 + dy], fill=(248, 248, 244), outline=(150, 150, 150))
        pos = (x, meio + dy)
        d.text(pos, c, font=f, fill=cor, anchor="lm")
        if c != ",":
            caixas.append(d.textbbox(pos, c, font=f, anchor="lm"))
        x += larg + espaco
    return caixas


def _ondular(img: Image.Image, rng: random.Random) -> Image.Image:
    """Dobras de lona: faixas claras e escuras suaves."""
    a = np.asarray(img).astype(np.float32)
    x = np.arange(a.shape[1])
    onda = 1 + 0.10 * np.sin(x / rng.uniform(35, 70) + rng.uniform(0, 6)) + 0.05 * np.sin(x / rng.uniform(12, 25))
    return Image.fromarray(np.clip(a * onda[None, :, None], 0, 255).astype(np.uint8))
