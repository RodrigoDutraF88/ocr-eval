import csv

from ocr_eval import configuracao, provedores
from ocr_eval.esquema import CAMPOS_GABARITO, ler_gabarito
from ocr_eval.pontuar import pontuar_foto
from ocr_eval.provedores import ErroProvedor, Pedido


def test_erro_introduzido_sempre_derruba_a_placa():
    """Sem isto, a taxa de erro do simulado não serviria para conferir o relatório."""
    pasta = configuracao.pasta_dados() / "c"
    pasta.mkdir(parents=True)
    fotos = {"normal": ["6.29", "4.19", ""], "um_legivel": ["6.29", "", ""], "tudo_ilegivel": ["", ""], "sem_preco": []}
    with (pasta / "gabarito.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, CAMPOS_GABARITO, restval="")
        w.writeheader()
        for nome, precos in fotos.items():
            base = {"foto_id": nome, "arquivo": "x.jpg", "posto_id": nome, "tipo_placa": "led", "particao": "dev"}
            if not precos:
                w.writerow({**base, "combustivel": "nenhum"})
            for combustivel, preco in zip(("gasolina_comum", "etanol", "diesel_s10"), precos):
                w.writerow({**base, "combustivel": combustivel, "condicao": "nao_informada", "preco": preco,
                            "legivel": "sim" if preco else "nao"})
    gabarito = ler_gabarito(pasta)
    for id_modelo in ("simulado-perfeito", "simulado-barato", "simulado-cuidadoso"):
        adaptador = provedores.obter(id_modelo, configuracao.modelo(id_modelo))
        com_erro = 0
        for foto in gabarito.values():
            for k in range(400):
                try:
                    r = adaptador.ler(Pedido(b"", "prompt", foto.foto_id, "c", k))
                except ErroProvedor:
                    continue
                introduzidos = r.bruto["erros_injetados"]
                com_erro += bool(introduzidos)
                assert pontuar_foto(foto, r.texto).placa_correta is not bool(introduzidos), (foto.foto_id, k, introduzidos)
        assert (com_erro == 0) == (id_modelo == "simulado-perfeito")
