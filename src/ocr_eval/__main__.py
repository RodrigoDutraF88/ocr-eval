"""Linha de comando: python -m ocr_eval <comando>."""

from __future__ import annotations

import argparse
import sys

from . import configuracao
from .esquema import PARTICOES, ErroGabarito


def main(argumentos: list[str] | None = None) -> int:
    for saida in (sys.stdout, sys.stderr):
        saida.reconfigure(encoding="utf-8")
    raiz = argparse.ArgumentParser(prog="ocr_eval", description="Avalia modelos na leitura de placas de preço.")
    comandos = raiz.add_subparsers(dest="comando", required=True)

    c = comandos.add_parser("gerar", help="cria o conjunto sintético com gabarito")
    c.add_argument("--n", type=int, default=200)
    c.add_argument("--semente", type=int, default=42)
    for nome, ajuda in (("coletar", "baixa fotos de licença aberta (Fase 2)"),
                        ("anotar", "abre o anotador (Fase 2)"), ("verificar", "confere o gabarito (Fase 2)")):
        c = comandos.add_parser(nome, help=ajuda)
        c.add_argument("--max", type=int)
        c.add_argument("--conjunto")
    for nome, ajuda in (("estimar", "mostra chamadas e custo, sem executar"), ("executar", "roda um experimento")):
        c = comandos.add_parser(nome, help=ajuda)
        c.add_argument("--experimento", required=True)
        c.add_argument("--conjunto", required=True)
        c.add_argument("--particao", choices=PARTICOES, default="dev")
        c.add_argument("--max", type=int, help="limita o número de fotos")
    c.add_argument("--final", action="store_true", help="libera a partição de teste")
    c.add_argument("--autorizo-gasto", action="store_true", help="libera uma execução paga")
    comandos.add_parser("ver", help="abre a tela local do Promptfoo")
    for nome, ajuda in (("pontuar", "calcula as métricas de uma execução"), ("relatorio", "gera relatorio.html e resumo.md")):
        c = comandos.add_parser(nome, help=ajuda)
        c.add_argument("--execucao", required=True)

    a = raiz.parse_args(argumentos)
    try:
        return _rodar(a)
    except ErroGabarito as e:
        raise SystemExit(str(e)) from e


def _rodar(a: argparse.Namespace) -> int:
    if a.comando == "gerar":
        from .gerador.conjunto import gerar
        pasta = configuracao.pasta_dados() / "sintetico"
        fotos = gerar(a.n, a.semente, pasta)
        precos = [p for f in fotos.values() for p in f.precos]
        print(f"{len(fotos)} fotos e {len(precos)} preços ({sum(not p.legivel for p in precos)} ilegíveis) em {pasta}")
        print("Confira as folhas de contato: folha_contato_*.jpg")
    elif a.comando in ("coletar", "anotar", "verificar"):
        raise SystemExit(f"'{a.comando}' entra na Fase 2 e ainda não existe.")
    elif a.comando in ("estimar", "executar"):
        from . import executar
        plano = executar.planejar(a.experimento, a.conjunto, a.particao, a.max)
        if a.comando == "estimar":
            print(executar.texto_estimativa(plano))
            return 0
        id_execucao = executar.executar(plano, a.final, a.autorizo_gasto)
        from .resultados import pontuar, texto_pontuacao
        print(texto_pontuacao(pontuar(id_execucao)[1]))
        print(f"\nPróximo passo: python -m ocr_eval relatorio --execucao {id_execucao}")
    elif a.comando == "ver":
        from .executar import ver
        return ver()
    elif a.comando == "pontuar":
        from .resultados import pontuar, texto_pontuacao
        print(texto_pontuacao(pontuar(a.execucao)[1]))
    elif a.comando == "relatorio":
        from .relatorio import gerar as gerar_relatorio
        print(gerar_relatorio(a.execucao))
    return 0


if __name__ == "__main__":
    sys.exit(main())
