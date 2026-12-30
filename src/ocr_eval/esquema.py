"""Formatos do projeto: a resposta do modelo e o gabarito em CSV."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict

Combustivel = Literal[
    "gasolina_comum", "gasolina_aditivada", "gasolina_premium",
    "etanol", "etanol_aditivado",
    "diesel_s10", "diesel_s10_aditivado", "diesel_s500", "diesel_s500_aditivado",
    "gnv", "outro",
]
Condicao = Literal["a_vista", "credito", "debito", "app_ou_fidelidade", "prazo", "nao_informada"]
COMBUSTIVEIS = get_args(Combustivel)
CONDICOES = get_args(Condicao)
TIPOS_PLACA = ("led", "impressa", "pintada", "lona", "bomba")
PARTICOES = ("dev", "teste")
SEM_PRECO = "nenhum"

CAMPOS_GABARITO = [
    "foto_id", "arquivo", "posto_id", "combustivel", "condicao", "preco", "legivel",
    "tipo_placa", "dificuldades", "particao",
    # opcionais: podem faltar no CSV
    "data_foto",  # AAAA-MM-DD ou AAAA; sem ela, a regra de faixa de preço não se aplica
    "recorte",    # x;y;largura;altura da placa em pixels, para o experimento de recorte
]
CAMPOS_OPCIONAIS = {"data_foto", "recorte"}


# --------------------------------------------------------------- resposta do modelo
class PrecoLido(BaseModel):
    model_config = ConfigDict(extra="forbid")
    texto_produto: str
    combustivel: Combustivel
    condicao: Condicao
    preco: str | None
    legivel: bool

    @property
    def entregue(self) -> bool:
        """O modelo afirmou um preço. Sem valor ou com legivel=false, é recusa."""
        return self.legivel and self.preco is not None


class Leitura(BaseModel):
    model_config = ConfigDict(extra="forbid")
    placa_visivel: bool
    precos: list[PrecoLido]
    problemas_foto: list[str]
    refazer_foto: bool


def esquema_json() -> dict:
    """O mesmo formato, em JSON Schema simples, aceito pelas duas APIs."""
    def objeto(campos: dict) -> dict:
        return {"type": "object", "properties": campos, "required": list(campos), "additionalProperties": False}

    return objeto({
        "placa_visivel": {"type": "boolean"},
        "precos": {"type": "array", "items": objeto({
            "texto_produto": {"type": "string"},
            "combustivel": {"type": "string", "enum": list(COMBUSTIVEIS)},
            "condicao": {"type": "string", "enum": list(CONDICOES)},
            "preco": {"type": ["string", "null"]},
            "legivel": {"type": "boolean"},
        })},
        "problemas_foto": {"type": "array", "items": {"type": "string"}},
        "refazer_foto": {"type": "boolean"},
    })


# ------------------------------------------------------------------------- preços
_PRECO = re.compile(r"^\d{1,3}([.,]\d{1,4})?$")


def ler_preco(texto: str | None) -> Decimal | None:
    """Converte o texto em Decimal. None se vazio ou fora do formato.

    Regra de equivalência: vírgula e ponto são iguais, e a comparação é por valor.
    6,29 = 6.29 = 6.290. Mas 6.299 e 6.29 são preços diferentes. O prefixo R$ é aceito.
    """
    if texto is None:
        return None
    limpo = re.sub(r"^R\$", "", texto.strip()).strip()
    if not _PRECO.match(limpo):
        return None
    return Decimal(limpo.replace(",", "."))


def casas_decimais(texto: str) -> int:
    partes = re.split(r"[.,]", texto.strip())
    return len(partes[1]) if len(partes) == 2 else 0


def digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto)


# ----------------------------------------------------------------------- gabarito
@dataclass(frozen=True)
class PrecoReal:
    combustivel: str
    condicao: str
    preco: str
    legivel: bool


@dataclass
class Foto:
    foto_id: str
    arquivo: Path
    posto_id: str
    tipo_placa: str
    dificuldades: tuple[str, ...]  # "noite" ou "noite:forte"
    particao: str
    data_foto: str = ""
    recorte: tuple[int, int, int, int] | None = None
    precos: list[PrecoReal] = field(default_factory=list)

    @property
    def nomes_dificuldades(self) -> tuple[str, ...]:
        return tuple(d.split(":")[0] for d in self.dificuldades)


class ErroGabarito(ValueError):
    pass


def ler_gabarito(pasta: Path) -> dict[str, Foto]:
    """Lê gabarito.csv. Qualquer linha inválida interrompe: gabarito errado contamina tudo."""
    arquivo = pasta / "gabarito.csv"
    if not arquivo.exists():
        raise ErroGabarito(f"Não encontrei {arquivo}.")
    fotos: dict[str, Foto] = {}
    problemas: list[str] = []
    with arquivo.open(encoding="utf-8-sig", newline="") as f:
        leitor = csv.DictReader(f)
        faltam = [c for c in CAMPOS_GABARITO
                  if c not in (leitor.fieldnames or []) and c not in CAMPOS_OPCIONAIS]
        if faltam:
            raise ErroGabarito(f"Faltam colunas em {arquivo}: {', '.join(faltam)}.")
        for n, bruta in enumerate(leitor, start=2):
            linha = {c: (bruta.get(c) or "").strip() for c in CAMPOS_GABARITO}
            erros = _conferir_linha(linha)
            foto = _foto_da_linha(linha, pasta) if not erros else None
            if foto:
                anterior = fotos.setdefault(foto.foto_id, foto)
                if (anterior.arquivo, anterior.posto_id, anterior.tipo_placa,
                        anterior.dificuldades, anterior.particao) != (
                        foto.arquivo, foto.posto_id, foto.tipo_placa,
                        foto.dificuldades, foto.particao):
                    erros.append("dados da foto diferentes entre linhas da mesma foto")
                elif linha["combustivel"] != SEM_PRECO:
                    anterior.precos.append(PrecoReal(
                        linha["combustivel"], linha["condicao"], linha["preco"],
                        linha["legivel"] == "sim"))
            problemas += [f"linha {n}: {e}" for e in erros]
    particoes: dict[str, set[str]] = {}
    for foto in fotos.values():
        particoes.setdefault(foto.posto_id, set()).add(foto.particao)
    problemas += [f"posto {p} aparece em dev e em teste" for p, s in particoes.items() if len(s) > 1]
    if problemas:
        raise ErroGabarito(f"{arquivo} tem problemas:\n  " + "\n  ".join(problemas))
    return fotos


def _conferir_linha(linha: dict[str, str]) -> list[str]:
    erros = []
    for campo in ("foto_id", "arquivo", "posto_id"):
        if not linha[campo]:
            erros.append(f"{campo} vazio")
    if linha["tipo_placa"] not in TIPOS_PLACA and linha["combustivel"] != SEM_PRECO:
        erros.append(f"tipo_placa inválido: '{linha['tipo_placa']}'")
    if linha["particao"] not in PARTICOES:
        erros.append(f"particao inválida: '{linha['particao']}'")
    if linha["combustivel"] == SEM_PRECO:
        return erros
    if linha["combustivel"] not in COMBUSTIVEIS:
        erros.append(f"combustivel fora da lista: '{linha['combustivel']}'")
    if linha["condicao"] not in CONDICOES:
        erros.append(f"condicao fora da lista: '{linha['condicao']}'")
    if linha["legivel"] not in ("sim", "nao"):
        erros.append(f"legivel deve ser sim ou nao: '{linha['legivel']}'")
    if linha["legivel"] == "sim" and (ler_preco(linha["preco"]) is None or "," in linha["preco"]):
        erros.append(f"preco fora do formato (use ponto): '{linha['preco']}'")
    if linha["legivel"] == "nao" and linha["preco"]:
        erros.append("preco deve ficar vazio quando legivel = nao")
    return erros


def _foto_da_linha(linha: dict[str, str], pasta: Path) -> Foto:
    recorte = tuple(int(v) for v in linha["recorte"].split(";")) if linha["recorte"] else None
    return Foto(
        foto_id=linha["foto_id"], arquivo=pasta / linha["arquivo"], posto_id=linha["posto_id"],
        tipo_placa=linha["tipo_placa"] or "sem_placa",
        dificuldades=tuple(d.strip() for d in linha["dificuldades"].split(";") if d.strip()),
        particao=linha["particao"], data_foto=linha["data_foto"], recorte=recorte,
    )
