"""Gera relatorio.html (arquivo único, abre sem internet) e resumo.md."""

from __future__ import annotations

import base64
import io
import json
from html import escape as h
from math import ceil, floor, log10
from pathlib import Path

from PIL import Image, ImageOps

from . import configuracao, pontuar as p
from .conclusao import (FINE_TUNING, avaliar_candidatos, conclusao, estrategias, intervalo, limitacoes, numero, pct,
                        perguntas, referencia_real, taxa_texto)
from .esquema import Foto
from .metricas import Registro, Taxa
from .resultados import Execucao, pontuar

LARGURA_FOTO = 1000

ACENTOS = {"a_vista": "à vista", "credito": "crédito", "debito": "débito", "app_ou_fidelidade": "app ou fidelidade",
           "angulo": "ângulo", "distancia": "distância", "compressao": "compressão", "oclusao": "oclusão",
           "media": "média", "diesel_s10": "diesel S10", "diesel_s500": "diesel S500", "gnv": "GNV", "led": "LED",
           "diesel_s10_aditivado": "diesel S10 aditivado", "diesel_s500_aditivado": "diesel S500 aditivado"}

CLASSES = {
    p.CERTO: "certo", p.PRECO_ERRADO: "preço errado", p.COMBUSTIVEL_TROCADO: "combustível trocado",
    p.CONDICAO_TROCADA: "condição trocada", p.ILEGIVEL_ADIVINHADO: "ilegível adivinhado",
    p.INVENTADO: "preço inventado", p.OMITIDO: "preço omitido", p.RECUSA_CORRETA: "recusa correta",
    p.RECUSA_INDEVIDA: "recusa indevida", p.RECUSA_SOBRANDO: "recusa de item que não existe",
    p.ILEGIVEL_OMITIDO: "ilegível não mencionado",
    p.JSON_INVALIDO: "JSON inválido", p.FALHA_PROVEDOR: "falha do provedor",
}
APOIO = {
    "acerto_por_preco": "Acerto por preço", "acerto_por_digito": "Acerto por dígito", "preco_errado": "Preço errado",
    "combustivel_trocado": "Combustível trocado", "condicao_trocada": "Condição trocada",
    "preco_omitido": "Preço omitido", "preco_inventado": "Preço inventado (dos entregues)",
    "recusa_correta": "Recusa correta (dos ilegíveis)", "ilegivel_adivinhado": "Ilegível adivinhado (dos ilegíveis)",
    "recusa_indevida": "Recusa indevida", "erro_entre_aprovadas": "Fotos com erro entre as aprovadas",
    "aprovada_incompleta": "Foto aprovada com preço faltando", "json_invalido": "JSON inválido",
    "falha_provedor": "Falha do provedor",
}


def gerar(id_execucao: str) -> str:
    ex, resumo = pontuar(id_execucao)
    m, pasta = ex.manifesto, configuracao.pasta_resultados() / id_execucao
    combinadas = estrategias(ex)
    erros = _erros(ex)
    corpo = "\n".join([
        _cabecalho(ex, resumo), _modelos(ex, resumo), _grafico(resumo), _grupos(resumo), _digitos(resumo),
        _estrategias(combinadas), _galeria(ex, erros), _perguntas(ex, resumo, combinadas), _limitacoes(ex),
        _leituras(ex)])
    modelo = (Path(__file__).parent / "relatorio_modelo.html").read_text(encoding="utf-8")
    fotos = {f: _miniatura(ex.fotos[f]) for f in sorted({r.foto.foto_id for r in erros})}
    trocas = {
        "titulo": h(f"{'SIMULADO: ' if m['simulado'] else ''}{m['id']}"),
        "faixa_simulado": '<div class="simulado">DADOS SIMULADOS: nenhum modelo real foi chamado</div>' if m["simulado"] else "",
        "corpo": corpo, "fotos": json.dumps(fotos),
    }
    for chave, valor in trocas.items():
        modelo = modelo.replace(f"@@{chave}@@", valor, 1)
    (pasta / "relatorio.html").write_text(modelo, encoding="utf-8")
    (pasta / "resumo.md").write_text(_resumo_md(ex, resumo, combinadas), encoding="utf-8")
    return f"{pasta / 'relatorio.html'}\n{pasta / 'resumo.md'}"


def _legivel(termo: str) -> str:
    return ACENTOS.get(termo, termo.replace("_", " "))


def _miniatura(foto: Foto) -> str:
    """A placa de perto, quando o gabarito diz onde ela está; senão, a foto inteira."""
    try:
        with Image.open(foto.arquivo) as original:
            img = ImageOps.exif_transpose(original).convert("RGB")
    except OSError:
        return ""
    if foto.recorte:
        x, y, w, a = foto.recorte
        folga = round(max(w, a) * .15)
        img = img.crop((max(0, x - folga), max(0, y - folga), min(img.width, x + w + folga), min(img.height, y + a + folga)))
    img.thumbnail((LARGURA_FOTO, LARGURA_FOTO))
    saida = io.BytesIO()
    img.save(saida, "JPEG", quality=72, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(saida.getvalue()).decode()


# ------------------------------------------------------------------------- peças
def _tabela(cabecalho: list[str], linhas: list[list[str]]) -> str:
    """Células já em HTML. A primeira coluna é o nome da linha."""
    topo = "".join(f"<th scope=col>{c}</th>" for c in cabecalho)
    corpo = "".join(f"<tr><td class=modelo>{x[0]}</td>{''.join(f'<td>{c}</td>' for c in x[1:])}</tr>" for x in linhas)
    return f"<div class=rolagem><table><thead><tr>{topo}</tr></thead><tbody>{corpo}</tbody></table></div>"


def _contagem(t: Taxa) -> str:
    return f"{t.num:.0f} de {t.den:.0f}"


def _celula(t: Taxa, barra: bool = False) -> str:
    if t.valor is None:
        return "sem casos"
    texto = (f"<strong>{_contagem(t)}</strong>" if t.num == 0
             else f"<strong>{pct(t.valor)}</strong> <span class=nota>{_contagem(t)}</span>")
    ic = f"até {pct(t.alto)} é possível" if t.num == 0 else f"IC 95%: {intervalo(t)}"
    desenho = ""
    if barra:
        desenho = (f'<div class=barra aria-hidden=true><i style="left:{t.baixo:.1%};width:{t.alto - t.baixo:.1%}"></i>'
                   f'<b style="left:{t.valor:.1%}"></b></div>')
    return f"{texto}{desenho}<small>{ic}</small>"


def _segundos(ms: float | None) -> str:
    return "-" if ms is None else f"{numero(ms / 1000)} s"


def _dolar(v: float | None) -> str:
    return "-" if v is None else f"US$ {numero(v, 2)}"


def _mensal(operacao: dict) -> float | None:
    por_mil = operacao["custo_por_mil_fotos"]
    return None if por_mil is None else por_mil * configuracao.regras()["decisao"]["fotos_por_mes"] / 1000


# ------------------------------------------------------------------------ seções
def _cabecalho(ex: Execucao, resumo: dict) -> str:
    m = ex.manifesto
    leituras = f", {m['repeticoes']} leituras por foto" if m["repeticoes"] > 1 else ""
    avisos = "".join(f"<li>{h(a)}</li>" for a in ex.avisos)
    return f"""<h1>Leitura de placas de preço: {h(m['experimento'])}</h1>
<p class=nota>Conjunto {h(m['conjunto'])}, partição {h(m['particao'])}, {len(m['fotos'])} fotos{leituras}.
Execução {h(m['id'])}. Preços das APIs consultados em {h(m['data_precos'])}.</p>
<h2>Conclusão</h2>
<ul class=conclusao>{''.join(f'<li>{h(x)}</li>' for x in conclusao(ex, resumo))}</ul>
{f'<h3>Avisos desta execução</h3><ul>{avisos}</ul>' if avisos else ''}"""


def _modelos(ex: Execucao, resumo: dict) -> str:
    m, linhas, regras, apoio = ex.manifesto, [], [], []
    fotos_por_mes = configuracao.regras()["decisao"]["fotos_por_mes"]
    for nome, b in resumo["bracos"].items():
        t, o = b["principais"], b["operacao"]
        marca = "<small>referência</small>" if nome == m["referencia"] else ""
        linhas.append([h(nome) + marca, _celula(t["erro_silencioso_foto"], True), _celula(t["erro_silencioso_preco"]),
                       _celula(t["placa_correta"], True), _celula(t["cobertura"], True),
                       f"{_dolar(o['custo_por_mil_fotos'])}<small>{_dolar(o['custo_por_mil_corretas'])} por mil corretas</small>",
                       _dolar(_mensal(o)),
                       f"{_segundos(o['latencia_mediana_ms'])}<small>p95: {_segundos(o['latencia_p95_ms'])}</small>"])
        barradas = t["erro_silencioso_foto_sem_regras"].num - t["erro_silencioso_foto"].num
        regras.append([h(nome), _celula(t["erro_silencioso_foto_sem_regras"]), _celula(t["erro_silencioso_foto"]),
                       f"{barradas:.0f}", _celula(t["cobertura_sem_regras"]), _celula(t["cobertura"])])
        apoio.append({**b["apoio"], "erro_entre_aprovadas": t["erro_entre_aprovadas"]})

    nomes = list(map(h, resumo["bracos"]))
    linhas_apoio = [[rotulo, *(_celula(a[chave]) for a in apoio)] for chave, rotulo in APOIO.items()]
    linhas_apoio.append(["Erro médio, quando erra o preço", *(
        "-" if b["operacao"]["erro_medio_reais"] is None else f"R$ {numero(b['operacao']['erro_medio_reais'], 2)}"
        for b in resumo["bracos"].values())])
    partes = ["<h2>Modelos</h2>",
              "<p>Erro silencioso é o preço errado que o modelo entregou como certo e que as regras aprovariam. "
              "Placa inteira correta exige todos os preços, combustíveis e condições certos. "
              "Cobertura é a parte das fotos aprovada sem ajuda humana.</p>",
              _tabela(["Modelo", "Erro silencioso, por foto", "Erro silencioso, por preço", "Placa inteira correta",
                       "Cobertura", "Custo por mil fotos", f"Custo por mês ({fotos_por_mes} fotos)", "Latência mediana"], linhas),
              "<h3>Com e sem as regras de validação</h3>",
              "<p>Sem regras, vale só o que o próprio modelo sinalizou. A diferença é o mérito da validação.</p>",
              _tabela(["Modelo", "Erro silencioso sem regras", "Erro silencioso com regras", "Fotos com erro barradas",
                       "Cobertura sem regras", "Cobertura com regras"], regras)]
    candidatos = avaliar_candidatos(resumo, m["referencia"])
    if candidatos:
        partes += [f"<h3>Critério para substituir {h(m['referencia'])}</h3>",
                   "<p>Fixado antes de ver os resultados. O candidato precisa cumprir as quatro condições.</p>",
                   _tabela(["Candidato", *map(h, candidatos[0]["condicoes"]), "Resultado"], [
                       [h(c["braco"]), *(f"<span class='sinal {'sim' if v else 'nao'}'>{'sim' if v else 'não'}</span>"
                                         for v in c["condicoes"].values()),
                        "cumpre" if c["aprovado"] else "não cumpre"] for c in candidatos])]
    if resumo["comparacoes"]:
        partes += ["<h3>Comparação nas mesmas fotos</h3>",
                   "<p>Teste de McNemar, com correção de Holm para várias comparações. Para o erro silencioso, "
                   "conta-se a foto com pelo menos um erro aprovado.</p>",
                   _tabela(["Comparação", "Medida", "Só no primeiro", "Só no segundo", "p corrigido", "Leitura"], [
                       [f"{h(c['a'])} × {h(c['b'])}", "placa correta" if c["metrica"] == "placa_correta" else "erro silencioso",
                        str(c["so_a"]), str(c["so_b"]),
                        "&lt; 0,001" if c["p_corrigido"] < .001 else numero(c["p_corrigido"], 3), h(c["veredito"])]
                       for c in resumo["comparacoes"]])]
    consistencia = [(n, b["consistencia"]) for n, b in resumo["bracos"].items() if b["consistencia"]]
    if consistencia:
        partes += ["<h3>Consistência</h3>",
                   _tabela(["Modelo", "Fotos com leitura idêntica em todas as repetições"], [
                       [h(n), f"{c['fotos_iguais']} de {c['fotos']} ({c['repeticoes']} leituras por foto)"]
                       for n, c in consistencia])]
    partes.append(f"<details><summary>Métricas de apoio</summary>{_tabela(['Medida', *nomes], linhas_apoio)}</details>")
    return "\n".join(partes)


def _grafico(resumo: dict) -> str:
    """Custo (escala log) contra placa inteira correta, com intervalo de 95%."""
    pontos = [(n, b["operacao"]["custo_por_mil_fotos"], b["principais"]["placa_correta"], b["operacao"])
              for n, b in resumo["bracos"].items() if b["operacao"]["custo_por_mil_fotos"]]
    titulo = "<h2>Custo e placa inteira correta</h2>"
    if not pontos:
        return f"{titulo}<p>Nenhuma leitura tem custo registrado.</p>"
    limite = configuracao.regras()["decisao"]["custo_max_usd_por_mil_fotos"]
    largura, altura, esq, dir_, topo, base = 760, 380, 52, 24, 28, 48
    custos = [c for _, c, _, _ in pontos] + [limite]
    x0, x1 = log10(min(custos)) - .25, log10(max(custos)) + .25

    def px(c):
        return esq + (log10(c) - x0) / (x1 - x0) * (largura - esq - dir_)

    def py(v):
        return topo + (1 - v) * (altura - topo - base)

    s = [f'<svg viewBox="0 0 {largura} {altura}" role="img" '
         'aria-label="Custo por mil fotos contra placa inteira correta. Os valores estão na tabela de modelos.">']
    for v in (0, .25, .5, .75, 1):
        s.append(f'<line class=grade x1={esq} x2={largura - dir_} y1={py(v):.1f} y2={py(v):.1f} />'
                 f'<text class=eixo x={esq - 8} y={py(v) + 4:.1f} text-anchor=end>{v:.0%}</text>')
    for e in range(floor(x0), ceil(x1) + 1):
        for k in (1, 2, 5):
            c = k * 10.0 ** e
            if x0 <= log10(c) <= x1:
                s.append(f'<text class=eixo x={px(c):.1f} y={altura - base + 20} text-anchor=middle>'
                         f'{numero(c, 0 if c >= 1 else -e)}</text>')
    s.append(f'<text class=eixo x={(esq + largura - dir_) / 2} y={altura - 6} text-anchor=middle>'
             'US$ por mil fotos (escala logarítmica)</text>')
    s.append(f'<line class=limite x1={px(limite):.1f} x2={px(limite):.1f} y1={topo} y2={altura - base} />'
             f'<text class=eixo x={px(limite):.1f} y={topo - 10} text-anchor=middle>limite provisório</text>')
    rotulos: list[tuple[float, float]] = []
    for nome, c, t, o in sorted(pontos, key=lambda q: -q[2].valor):
        x, y = px(c), py(t.valor)
        a_esquerda = x > largura * .72
        yr = y + 4
        while any(abs(yr - b) < 16 and abs(x - a) < 180 for a, b in rotulos):
            yr += 16
        rotulos.append((x, yr))
        dica = (f"{nome}\nPlaca correta: {pct(t.valor)} ({_contagem(t)})\nIC 95%: {intervalo(t)}\n"
                f"Custo: {_dolar(c)} por mil fotos\nLatência p95: {_segundos(o['latencia_p95_ms'])}")
        s.append(f'<line class=ic x1={x:.1f} x2={x:.1f} y1={py(t.alto):.1f} y2={py(t.baixo):.1f} />'
                 f'<circle class=ponto cx={x:.1f} cy={y:.1f} r=7 />'
                 f'<text x={x + (-14 if a_esquerda else 14):.1f} y={yr:.1f} text-anchor={"end" if a_esquerda else "start"}>{h(nome)}</text>'
                 f'<circle class=alvo cx={x:.1f} cy={y:.1f} r=16 tabindex=0 data-dica="{h(dica)}" />')
    s.append("</svg>")
    return f"{titulo}<p>Mais alto e mais à esquerda é melhor. O traço vertical é o intervalo de 95%.</p>{''.join(s)}"


def _grupos(resumo: dict) -> str:
    partes = ["<h2>Por dificuldade e tipo de placa</h2>",
              "<p>Em cada célula, placa inteira correta e, abaixo, fotos com erro silencioso. "
              "Uma foto pode ter mais de uma dificuldade.</p>"]
    for tipo, titulo in (("dificuldade", "Dificuldade"), ("tipo_placa", "Tipo de placa")):
        grupos = [b["por_grupo"][tipo] for b in resumo["bracos"].values()]
        linhas = []
        for nome, g in grupos[0].items():
            pequena = " <span class=pequena>amostra pequena</span>" if g["amostra_pequena"] else ""
            linhas.append([h(_legivel(nome)), f"{g['fotos']}{pequena}", *(
                f"{pct(x[nome]['placa_correta'].valor)}<small>erro silencioso: {_contagem(x[nome]['erro_silencioso_foto'])}</small>"
                for x in grupos)])
        partes.append(_tabela([titulo, "Fotos", *map(h, resumo["bracos"])], linhas))
    return "\n".join(partes)


def _digitos(resumo: dict) -> str:
    total: dict[tuple[str, str], dict[str, int]] = {}
    for nome, b in resumo["bracos"].items():
        for a, c, n in b["confusoes"]:
            total.setdefault((a, c), {})[nome] = n
    if not total:
        return "<h2>Dígitos mais confundidos</h2><p>Nenhuma troca de dígito nesta execução.</p>"
    ordenados = sorted(total.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))
    linhas = [[f"{a} lido como {c}", *(str(por.get(n, 0)) for n in resumo["bracos"])] for (a, c), por in ordenados[:12]]
    resto = f"<p class=nota>Mais {len(ordenados) - 12} pares em pontuacao.json.</p>" if len(ordenados) > 12 else ""
    return ("<h2>Dígitos mais confundidos</h2><p>Só preços errados no combustível certo.</p>"
            + _tabela(["Troca", *map(h, resumo["bracos"])], linhas) + resto)


def _estrategias(combinadas: list[dict]) -> str:
    partes = ["<h2>Dois modelos e cascata</h2>"]
    if not combinadas:
        return partes[0] + "<p>Esta execução tem um modelo só, então não há o que combinar.</p>"
    textos = {
        "dupla": ("Dupla", "Os dois leem tudo. Só aprova se concordam em todos os preços e se as regras aprovam as duas leituras. "
                  "Todo erro restante é um caso em que os dois concordam no valor errado."),
        "cascata": ("Cascata", "O mais barato lê tudo. O outro lê só o que as regras barraram, e a leitura dele passa a valer."),
    }
    for tipo, (titulo, texto) in textos.items():
        linhas = []
        for e in (x for x in combinadas if x["tipo"] == tipo):
            sinal = " + " if tipo == "dupla" else " → "
            aviso = "" if e["familias_diferentes"] else "<small>mesmo provedor: erros podem ser parecidos</small>"
            t, o = e["principais"], e["operacao"]
            linhas.append([h(e["a"]) + sinal + h(e["b"]) + aviso, _celula(t["erro_silencioso_foto"]), _celula(t["cobertura"]),
                           f"{e['admin']} de {e['fotos']}", _celula(t["placa_correta"]) if tipo == "cascata" else None,
                           _dolar(o["custo_por_mil_fotos"]), _segundos(o["latencia_p95_ms"])])
        cab = ["Combinação", "Erro silencioso", "Cobertura", "Fotos para revisão", "Placa inteira correta",
               "Custo por mil fotos", "Latência p95"]
        if tipo == "dupla":
            cab.pop(4)
            linhas = [[c for c in x if c is not None] for x in linhas]
        partes += [f"<h3>{titulo}</h3><p>{texto}</p>", _tabela(cab, linhas)]
    partes.append("<p class=nota>Calculado com as respostas gravadas, sem novas chamadas. Custo e latência já somam as duas leituras; "
                  "na dupla, as leituras são simultâneas e vale a mais lenta.</p>")
    return "\n".join(partes)


def _erros(ex: Execucao) -> list[Registro]:
    lista = [r for rs in ex.bracos.values() for r in rs if not r.pontuacao.placa_correta]
    return sorted(lista, key=lambda r: (-r.pontuacao.erros_silenciosos(), -r.pontuacao.erros_entregues,
                                        r.foto.foto_id, r.braco, r.repeticao))


def _galeria(ex: Execucao, erros: list[Registro]) -> str:
    if not erros:
        return "<h2>Galeria de erros</h2><p>Nenhuma leitura com erro nesta execução.</p>"
    tipos = sorted({t for r in erros for t in _tipos(r)}, key=lambda t: CLASSES[t])
    opcoes_modelo = "".join(f"<option>{h(n)}</option>" for n in ex.bracos)
    opcoes_tipo = "".join(f"<option value={t}>{h(CLASSES[t])}</option>" for t in tipos)
    return f"""<h2>Galeria de erros</h2>
<p>Começa pelos erros silenciosos. A imagem mostra a placa de perto quando o gabarito informa a posição dela. Clique para ampliar.</p>
<div class=filtros>
<label>Modelo<select id=f-modelo><option value="">todos</option>{opcoes_modelo}</select></label>
<label>Tipo de erro<select id=f-tipo><option value="">todos</option>{opcoes_tipo}</select></label>
<label class=caixa><input type=checkbox id=f-silencioso> só erros silenciosos</label>
<span id=contagem class=nota role=status></span></div>
{''.join(_cartao(r, ex.manifesto['repeticoes'] > 1) for r in erros)}"""


def _tipos(r: Registro) -> list[str]:
    x = r.pontuacao
    if x.situacao != p.OK:
        return [x.situacao]
    tipos = {i.classe for i in x.itens} - {p.CERTO, p.RECUSA_CORRETA}
    if any(i.condicao_diferente for i in x.itens):
        tipos.add(p.CONDICAO_TROCADA)
    return sorted(tipos)


def _nome(combustivel: str, condicao: str) -> str:
    base = _legivel(combustivel)
    return h(base if condicao == "nao_informada" else f"{base}, {_legivel(condicao)}")


def _cartao(r: Registro, mostrar_repeticao: bool) -> str:
    x = r.pontuacao
    silencioso = x.erros_silenciosos() > 0
    if silencioso:
        selo = "<span class='sinal critico'>erro silencioso: seria aprovado</span>"
    else:
        motivos = f" ({'; '.join(x.decisao.motivos)})" if x.decisao.motivos else ""
        destino = {"admin": "iria para revisão", "nova_foto": "pediria nova foto", "aprovar": "aprovada, mas incompleta"}
        selo = f"<span class='sinal barrado'></span>{h(destino[x.decisao.destino] + motivos)}"
    if x.situacao == p.OK:
        linhas = []
        for i in x.itens:
            real = "não existe na placa" if not i.real else (
                f"{_nome(i.real.combustivel, i.real.condicao)}: {h(i.real.preco or 'ilegível')}")
            lido = "não leu" if not i.lido else (
                f"{_nome(i.lido.combustivel, i.lido.condicao)}: {h(i.lido.preco) if i.lido.entregue else 'ilegível'}")
            bom = i.classe in (p.CERTO, p.RECUSA_CORRETA) and not i.condicao_diferente
            classe = CLASSES[i.classe] + (" (condição diferente)" if i.condicao_diferente and i.classe != p.CONDICAO_TROCADA else "")
            linhas.append(f"<tr{'' if bom else ' class=errado'}><td>{real}</td><td>{lido}</td>"
                          f"<td><span class='sinal {'sim' if bom else 'nao'}'>{h(classe)}</span></td></tr>")
        detalhe = ("<div class=rolagem><table><thead><tr><th scope=col>Gabarito</th><th scope=col>Leitura</th>"
                   f"<th scope=col>Resultado</th></tr></thead><tbody>{''.join(linhas)}</tbody></table></div>")
    else:
        detalhe = f"<p>{h(CLASSES[x.situacao])}: {h(x.detalhe)}</p>"
    repeticao = f", leitura {r.repeticao + 1}" if mostrar_repeticao else ""
    bruta = f"<a href='{h(r.arquivo_bruto)}'>resposta bruta</a>" if r.arquivo_bruto else "sem resposta gravada"
    dificuldades = ", ".join(" ".join(map(_legivel, d.split(":"))) for d in r.foto.dificuldades) or "sem dificuldade marcada"
    return f"""<article class=erro data-modelo="{h(r.braco)}" data-tipos="{' '.join(_tipos(r))}" data-silencioso={int(silencioso)}>
<button type=button aria-label="Ampliar {h(r.foto.foto_id)}"><img data-foto="{h(r.foto.foto_id)}" alt="Foto {h(r.foto.foto_id)}"></button>
<div><h3>{h(r.braco)}</h3><p>{selo}</p>{detalhe}
<p class=nota>{h(r.foto.foto_id)}{repeticao}. {h(_legivel(r.foto.tipo_placa))}; {h(dificuldades)}. {bruta}</p></div></article>"""


def _perguntas(ex: Execucao, resumo: dict, combinadas: list[dict]) -> str:
    itens = "".join(f"<h3>{i}. {h(q)}</h3><p>{h(r)}</p>" for i, (q, r) in enumerate(perguntas(ex, resumo, combinadas), 1))
    return f"<h2>As cinco perguntas do projeto</h2>{itens}"


def _limitacoes(ex: Execucao) -> str:
    return (f"<h2>Limitações</h2><ul>{''.join(f'<li>{h(x)}</li>' for x in limitacoes(ex))}</ul>"
            f"<h3>Quando pensar em fine-tuning</h3><p>{h(FINE_TUNING)}</p>")


def _leituras(ex: Execucao) -> str:
    """De qualquer número até a resposta bruta."""
    linhas = [[h(r.foto.foto_id), h(r.braco), str(r.repeticao + 1), "sim" if r.pontuacao.placa_correta else "não",
               str(r.pontuacao.erros_silenciosos()), h(r.pontuacao.decisao.destino.replace("_", " ")), h(r.pontuacao.situacao),
               f"<a href='{h(r.arquivo_bruto)}'>abrir</a>" if r.arquivo_bruto else "não existe"]
              for rs in ex.bracos.values() for r in rs]
    return ("<h2>De onde vem cada número</h2><p>Cada linha é uma leitura e leva à resposta bruta do modelo. "
            "O cálculo completo está em <a href='pontuacao.json'>pontuacao.json</a>, e a configuração, em "
            "<a href='manifesto.json'>manifesto.json</a>. Os links funcionam dentro da pasta da execução.</p>"
            f"<details><summary>Todas as {len(linhas)} leituras</summary>"
            + _tabela(["Foto", "Modelo", "Leitura", "Placa correta", "Erros silenciosos", "Destino", "Situação", "Bruta"], linhas)
            + "</details>")


def _resumo_md(ex: Execucao, resumo: dict, combinadas: list[dict]) -> str:
    m = ex.manifesto
    linhas = [f"# {'[SIMULADO] ' if m['simulado'] else ''}{m['id']}", "",
              f"Conjunto {m['conjunto']}, partição {m['particao']}, {len(m['fotos'])} fotos.", "",
              *(f"- {x}" for x in conclusao(ex, resumo)), "",
              "| Modelo | Erro silencioso (fotos) | Placa inteira correta | Cobertura | US$ por mil fotos | US$ por mês | p95 |",
              "|---|---|---|---|---|---|---|"]
    for nome, b in resumo["bracos"].items():
        t, o = b["principais"], b["operacao"]
        linhas.append(f"| {nome} | {taxa_texto(t['erro_silencioso_foto'])} | {taxa_texto(t['placa_correta'])} | "
                      f"{taxa_texto(t['cobertura'])} | {numero(o['custo_por_mil_fotos'], 2)} | {numero(_mensal(o), 2)} | {_segundos(o['latencia_p95_ms'])} |")
    linhas += ["", "## Perguntas do projeto", ""]
    linhas += [f"{i}. **{q}** {r}" for i, (q, r) in enumerate(perguntas(ex, resumo, combinadas), 1)]
    if ex.avisos:
        linhas += ["", "## Avisos", "", *(f"- {a}" for a in ex.avisos)]
    linhas += ["", "## Limitações", "", *(f"- {x}" for x in limitacoes(ex))]
    if not m["simulado"] and not referencia_real(m):
        linhas.append("- Referência do modelo atual pendente: ainda não dá para dizer se algo melhorou.")
    return "\n".join(linhas) + "\n"
