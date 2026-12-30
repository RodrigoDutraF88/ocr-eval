import random

import cv2
import numpy as np
import pytest

from ocr_eval.gerador import placa
from ocr_eval.gerador.conjunto import PALETAS, _posto, gerar


def _desenhar(estilo, itens, cores=PALETAS[2]):
    posto = {**_posto(1, 0), "estilo": estilo, "cores": cores}
    return placa.desenhar(random.Random(1), posto, itens)


@pytest.mark.parametrize("estilo", ["led", "impressa", "trocavel", "pintada", "lona"])
@pytest.mark.parametrize("cores", PALETAS)
def test_todo_digito_aparece_na_placa(estilo, cores):
    # preços iguais em produtos diferentes: cada um precisa ser desenhado na própria linha
    itens = [("gasolina_comum", {"nao_informada": "6.89"}), ("etanol", {"nao_informada": "4.17"}),
             ("etanol_aditivado", {"nao_informada": "6.89"})]
    p = _desenhar(estilo, itens, cores)
    img = np.asarray(p.imagem).astype(int)
    assert len({d[1] for preco in p.precos for d in preco.digitos}) >= 3
    for preco in p.precos:
        assert len(preco.digitos) == 3
        for x0, y0, x1, y1 in preco.digitos:
            regiao = img[int(y0):int(y1) + 1, int(x0):int(x1) + 1]
            contraste = np.percentile(regiao, 95, axis=(0, 1)) - np.percentile(regiao, 5, axis=(0, 1))
            assert contraste.max() > 80, (estilo, preco.preco)


def test_segmento_queimado():
    assert placa.leitura_unica("8", "g") is None        # 8 sem o meio é um 0 perfeito
    assert placa.leitura_unica("1", "b") is True
    assert placa.leitura_unica("5", "f") is False       # pode ser 5 ou 3


def test_mesma_semente_mesmo_conjunto_e_posto_em_uma_particao_so(tmp_path):
    a, b = gerar(16, 7, tmp_path / "a"), gerar(16, 7, tmp_path / "b")
    assert (tmp_path / "a/gabarito.csv").read_bytes() == (tmp_path / "b/gabarito.csv").read_bytes()
    for foto_id in a:
        assert a[foto_id].arquivo.read_bytes() == b[foto_id].arquivo.read_bytes()
        assert cv2.imdecode(np.fromfile(a[foto_id].arquivo, np.uint8), 1) is not None
    particoes = {}
    for f in a.values():
        particoes.setdefault(f.posto_id, set()).add(f.particao)
    assert all(len(p) == 1 for p in particoes.values())
