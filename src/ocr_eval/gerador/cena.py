"""Coloca a placa em uma cena, aplica as degradações e decide o que continua legível.

A legibilidade é estimada na imagem final, dígito por dígito: tamanho, borrão, contraste,
parte coberta e parte fora da foto. Um preço também fica ilegível se o nome do
produto ou o título da coluna não puder ser lido, porque ninguém saberia de quem é o preço.
Os limites foram ajustados olhando as folhas de contato; confira-as antes de confiar.
"""

from __future__ import annotations

import random

import cv2
import numpy as np

from .placa import LARGURA, Placa

NIVEIS = ("leve", "media", "forte")
DEGRADACOES = ("noite", "brilho_led", "segmento_apagado", "reflexo", "chuva", "desfoque", "angulo",
               "distancia", "placa_cortada", "compressao", "oclusao")
SO_LED = {"brilho_led", "segmento_apagado"}
QUEIMADOS = {"leve": 1, "media": 2, "forte": 4}

# limites de legibilidade, na imagem final
ALTURA_MIN_DIGITO, ALTURA_MIN_ROTULO = 10.0, 6.0   # pixels
BORRAO_MAX = 0.45           # comprimento do borrão / altura do dígito
CONTRASTE_MIN = 26           # diferença entre claro e escuro na caixa (0 a 255)
COBERTO_MAX = 0.25           # parte do dígito coberta
FORA_MAX = 0.10              # parte do dígito fora da foto


def fundo(rng: random.Random, w: int, h: int) -> np.ndarray:
    npr = np.random.default_rng(rng.randrange(2 ** 32))
    alto, baixo = np.array(rng.choice([(205, 160, 95), (225, 205, 185), (200, 185, 175)])), np.array((235, 225, 215))
    t = np.linspace(0, 1, h)[:, None, None]
    img = np.broadcast_to(alto * (1 - t) + baixo * t, (h, w, 3)).astype(np.float32).copy()
    horizonte = int(h * rng.uniform(.62, .78))
    x = 0
    while x < w:                                       # prédios ao fundo
        larg, alt = rng.randint(w // 14, w // 6), rng.randint(h // 12, h // 3)
        img[horizonte - alt:horizonte, x:x + larg] = np.array([rng.randint(95, 200)] * 3) + npr.integers(-15, 15, 3)
        x += larg + rng.randint(0, w // 20)
    img[horizonte:] = rng.randint(85, 125)             # rua
    y = horizonte - int(h * rng.uniform(.10, .2))      # cobertura do posto
    x = rng.randint(0, w // 2)
    img[y:y + h // 28, x:x + w // 2] = rng.choice([(60, 60, 200), (170, 90, 40), (90, 160, 60), (230, 230, 230)])
    for px in (x + w // 12, x + w // 3):
        img[y:horizonte + h // 40, px:px + w // 90] = 215
    img += npr.normal(0, 5, (h, w, 1))
    return cv2.GaussianBlur(np.clip(img, 0, 255).astype(np.uint8), (0, 0), 2.2)


def compor(rng: random.Random, placa: Placa | None, niveis: dict[str, str]) -> dict:
    """Devolve {imagem BGR, precos com legivel, recorte}. A imagem ainda não passou pelo JPEG."""
    w, h = rng.choice([(1600, 1200), (1600, 1200), (1200, 1600), (1920, 1080)])
    img = fundo(rng, w, h)
    if placa is None:
        img, _ = _ambiente(rng, img, None, niveis, h)
        return {"imagem": img, "precos": [], "recorte": None}

    quina, escala = _posicao(rng, placa, niveis, w, h)
    altura = placa.imagem.height
    origem = np.float32([[0, 0], [LARGURA, 0], [LARGURA, altura], [0, altura]])
    # reduz antes de projetar, para não serrilhar
    fator = min(1.0, escala * 1.15)
    tamanho = (max(1, round(LARGURA * fator)), max(1, round(altura * fator)))
    reduzir = lambda im: cv2.resize(cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR), tamanho, interpolation=cv2.INTER_AREA)
    matriz = cv2.getPerspectiveTransform(origem, quina)
    da_reduzida = cv2.getPerspectiveTransform(origem * np.float32([tamanho[0] / LARGURA, tamanho[1] / altura]), quina)

    # poste da placa
    cx, base = int(quina[:, 0].mean()), int(quina[2:, 1].min())
    cv2.rectangle(img, (cx - w // 70, max(0, base - 5)), (cx + w // 70, h), (120, 120, 125), -1)
    projetada = cv2.warpPerspective(reduzir(placa.imagem), da_reduzida, (w, h))
    mascara = cv2.warpPerspective(np.full(tamanho[::-1], 255, np.uint8), da_reduzida, (w, h))[..., None] / 255.0
    img = (img * (1 - mascara) + projetada * mascara).astype(np.uint8)
    luz = cv2.warpPerspective(reduzir(placa.brilho), da_reduzida, (w, h)) if placa.brilho else None

    def caixa_final(c):
        pontos = np.float32([[[c[0], c[1]], [c[2], c[1]], [c[2], c[3]], [c[0], c[3]]]])
        p = cv2.perspectiveTransform(pontos, matriz)[0]
        return (*p.min(axis=0), *p.max(axis=0))

    digitos = [[caixa_final(c) for c in p.digitos] for p in placa.precos]
    rotulos = [[caixa_final(c) for c in p.rotulos] for p in placa.precos]

    coberto = np.zeros((h, w), np.uint8)
    if "oclusao" in niveis:
        _ocluir(rng, img, luz, coberto, digitos, niveis["oclusao"])
    img, borrao = _ambiente(rng, img, luz, niveis, h, quina)

    precos = []
    for p, ds, rs in zip(placa.precos, digitos, rotulos):
        dentro = [_parte_dentro(c, w, h) for c in ds]
        if sum(dentro) / len(dentro) < 0.15:
            continue                                     # o preço não aparece na foto
        ok = p.legivel and all(1 - f <= FORA_MAX for f in dentro)
        ok = ok and all(_legivel(img, coberto, c, borrao, ALTURA_MIN_DIGITO, COBERTO_MAX) for c in ds)
        ok = ok and all(_legivel(img, coberto, c, borrao, ALTURA_MIN_ROTULO, .45, 1.5) for c in rs)
        if niveis.get("compressao") == "forte" and min(c[3] - c[1] for c in ds) < 20:
            ok = False
        precos.append((p, ok))

    x0, y0 = np.clip(quina.min(axis=0), 0, [w - 1, h - 1])
    x1, y1 = np.clip(quina.max(axis=0), 0, [w - 1, h - 1])
    return {"imagem": img, "precos": precos, "recorte": tuple(int(v) for v in (x0, y0, x1 - x0, y1 - y0))}


def _posicao(rng, placa: Placa, niveis, w, h) -> tuple[np.ndarray, float]:
    parte = {None: rng.uniform(.46, .66), "leve": .34, "media": .21, "forte": .12}[niveis.get("distancia")]
    escala = min(parte * w / LARGURA, 0.86 * h / placa.imagem.height)
    pw, ph = LARGURA * escala, placa.imagem.height * escala
    x, y = rng.uniform(.04, .96) * (w - pw), rng.uniform(.03, .6) * (h - ph)
    if "placa_cortada" in niveis:
        fora = {"leve": .10, "media": .20, "forte": .32}[niveis["placa_cortada"]]
        if rng.random() < .6:
            x = w - pw * (1 - fora)       # corta os preços; cortar à esquerda esconderia os nomes
        else:
            y = h - ph * (1 - fora)
    q = np.float32([[x, y], [x + pw, y], [x + pw, y + ph], [x, y + ph]])
    if "angulo" in niveis:
        k = {"leve": .10, "media": .22, "forte": .36}[niveis["angulo"]]
        aperto, sobe = pw * k * .9, ph * k * .32
        if rng.random() < .5:
            q += np.float32([[aperto, sobe], [0, 0], [0, 0], [aperto, -sobe]])
        else:
            q += np.float32([[0, 0], [-aperto, sobe], [-aperto, -sobe], [0, 0]])
    centro, giro = q.mean(axis=0), np.deg2rad(rng.uniform(-2.5, 2.5))
    rot = np.float32([[np.cos(giro), -np.sin(giro)], [np.sin(giro), np.cos(giro)]])
    return ((q - centro) @ rot.T + centro).astype(np.float32), escala


def _ocluir(rng, img, luz, coberto, digitos, nivel) -> None:
    """Poste ou galho na região dos preços (nunca sobre os nomes dos produtos)."""
    todos = [c for ds in digitos for c in ds]
    if not todos:
        return
    h, w = coberto.shape
    alvo = rng.choice(todos)
    dig_w, dig_h = alvo[2] - alvo[0], alvo[3] - alvo[1]
    x, y = (alvo[0] + alvo[2]) / 2, (alvo[1] + alvo[3]) / 2
    grossura = max(2, int(dig_w * {"leve": .28, "media": .75, "forte": 1.6}[nivel]))
    if rng.random() < .5:
        incl = rng.uniform(-.06, .06) * h
        cv2.line(coberto, (int(x - incl), 0), (int(x + incl), h), 255, grossura)
        cor = (70, 75, 80)
    else:
        for _ in range({"leve": 3, "media": 6, "forte": 12}[nivel]):
            px, py = x + rng.uniform(-1.2, 1.2) * dig_w, y + rng.uniform(-1, 1) * dig_h
            eixos = (max(2, int(dig_w * rng.uniform(.25, .5))), max(2, int(dig_h * rng.uniform(.08, .16))))
            cv2.ellipse(coberto, (int(px), int(py)), eixos, rng.uniform(0, 180), 0, 360, 255, -1)
        cv2.line(coberto, (int(x), int(y)), (int(x + dig_w * 2), int(y - dig_h * 3)), 255, max(2, grossura // 5))
        cor = (45, 95, 50)
    img[coberto > 0] = cor
    if luz is not None:
        luz[coberto > 0] = 0


def _ambiente(rng, img, luz, niveis, h, quina=None) -> tuple[np.ndarray, float]:
    """Luz, chuva e borrão. Devolve a imagem e o comprimento do borrão em pixels."""
    npr = np.random.default_rng(rng.randrange(2 ** 32))
    a = img.astype(np.float32)
    borrao = 0.0
    if "noite" in niveis:
        ganho, ruido = {"leve": (.45, 5), "media": (.24, 9), "forte": (.11, 13)}[niveis["noite"]]
        a = a * ganho * np.float32([1.1, 1.0, .92])
        if luz is not None:
            a = np.maximum(a, luz.astype(np.float32) * .97)
        a += npr.normal(0, ruido, a.shape)
    if "brilho_led" in niveis and luz is not None and quina is not None:
        k, forca = {"leve": (.006, .9), "media": (.010, 1.5), "forte": (.016, 2.2)}[niveis["brilho_led"]]
        largura = np.linalg.norm(quina[1] - quina[0])
        base = luz.astype(np.float32)
        a += cv2.GaussianBlur(base, (0, 0), max(.8, largura * k)) * forca
        a += _borrar_muito(base, max(1.5, largura * k * 4)) * forca * .5
    if "reflexo" in niveis and quina is not None:
        tam, forca = {"leve": (.16, 130), "media": (.24, 215), "forte": (.36, 330)}[niveis["reflexo"]]
        largura = np.linalg.norm(quina[1] - quina[0])
        alvo = quina[0] + (quina[2] - quina[0]) * np.float32([rng.uniform(.45, .9), rng.uniform(.25, .85)])
        mancha = np.zeros(a.shape[:2], np.float32)
        cv2.ellipse(mancha, (int(alvo[0]), int(alvo[1])), (int(largura * tam), int(largura * tam * .45)),
                    rng.uniform(-35, 35), 0, 360, 1.0, -1)
        a += _borrar_muito(mancha, max(2, largura * tam * .35))[..., None] * forca
    a = np.clip(a, 0, 255)
    if "chuva" in niveis:
        gotas, sigma = {"leve": (250, .6), "media": (700, 1.1), "forte": (1500, 1.8)}[niveis["chuva"]]
        riscos = np.zeros(a.shape[:2], np.float32)
        for _ in range(gotas):
            x, y, c = rng.randrange(a.shape[1]), rng.randrange(h), rng.randint(12, 40)
            cv2.line(riscos, (x, y), (x + c // 5, y + c), rng.uniform(.2, .55), 1)
        a = cv2.GaussianBlur(a, (0, 0), sigma) * .92 + riscos[..., None] * 170 + 8
        borrao = max(borrao, sigma * 2.4)
    if "desfoque" in niveis:
        tam = {"leve": 7, "media": 15, "forte": 27}[niveis["desfoque"]]
        nucleo = np.zeros((tam, tam), np.float32)
        ang = np.deg2rad(rng.uniform(-30, 30))
        dx, dy = np.cos(ang) * tam / 2, np.sin(ang) * tam / 2
        cv2.line(nucleo, (int(tam / 2 - dx), int(tam / 2 - dy)), (int(tam / 2 + dx), int(tam / 2 + dy)), 1.0, 1)
        a = cv2.filter2D(a, -1, nucleo / nucleo.sum())
        borrao = max(borrao, tam)
    return np.clip(a, 0, 255).astype(np.uint8), borrao


def _borrar_muito(a: np.ndarray, sigma: float) -> np.ndarray:
    """Borrão largo em resolução reduzida: visualmente igual e bem mais rápido."""
    f = max(1, int(sigma / 4))
    if f == 1:
        return cv2.GaussianBlur(a, (0, 0), sigma)
    h, w = a.shape[:2]
    menor = cv2.resize(a, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(menor, (0, 0), sigma / f), (w, h), interpolation=cv2.INTER_LINEAR)


def _parte_dentro(c, w, h) -> float:
    area = max(1e-6, (c[2] - c[0]) * (c[3] - c[1]))
    return max(0, min(c[2], w) - max(c[0], 0)) * max(0, min(c[3], h) - max(c[1], 0)) / area


def _legivel(img, coberto, c, borrao, altura_min, coberto_max, folga=1.0) -> bool:
    h, w = coberto.shape
    altura = c[3] - c[1]
    if altura < altura_min or borrao > BORRAO_MAX * folga * altura or _parte_dentro(c, w, h) < 1 - FORA_MAX:
        return False
    x0, y0, x1, y1 = (int(max(0, v)) for v in c)
    regiao = img[y0:y1 + 1, x0:x1 + 1]
    if regiao.size == 0 or (coberto[y0:y1 + 1, x0:x1 + 1] > 0).mean() > coberto_max:
        return False
    # suaviza antes de medir, para o ruído não passar por contraste
    regiao = cv2.GaussianBlur(regiao, (0, 0), max(.6, altura * .035))
    # canal a canal: azul claro sobre branco só tem contraste no vermelho
    faixa = np.percentile(regiao, 95, axis=(0, 1)) - np.percentile(regiao, 5, axis=(0, 1))
    return float(faixa.max()) >= CONTRASTE_MIN
