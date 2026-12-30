"""Registro de gasto em arquivo com trava, compartilhado por todos os processos.

Antes de cada chamada, reserva o custo máximo possível; depois, ajusta para o custo
real. Uma reserva que nunca foi ajustada (processo caiu, tempo esgotado) continua
contando como gasto: não dá para saber se o provedor cobrou.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from pathlib import Path

from filelock import FileLock

from . import configuracao


class OrcamentoEsgotado(RuntimeError):
    pass


class Orcamento:
    def __init__(self, arquivo: Path | None = None, limite_usd: float | None = None):
        self.arquivo = arquivo or configuracao.pasta_estado() / "gasto.json"
        self.limite = limite_usd if limite_usd is not None else float(
            configuracao.variavel("ORCAMENTO_MAX_USD", "5"))
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        self._trava = FileLock(f"{self.arquivo}.lock")

    def _ler(self) -> dict[str, dict]:
        # um arquivo corrompido deve parar tudo, nunca zerar o gasto
        return json.loads(self.arquivo.read_text(encoding="utf-8")) if self.arquivo.exists() else {}

    def _gravar(self, dados: dict) -> None:
        temporario = self.arquivo.with_suffix(".tmp")
        temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temporario, self.arquivo)

    def gasto(self) -> float:
        with self._trava:
            return sum(x["usd"] for x in self._ler().values())

    def reservar(self, maximo_usd: float, descricao: str) -> str:
        with self._trava:
            dados = self._ler()
            gasto = sum(x["usd"] for x in dados.values())
            if gasto + maximo_usd > self.limite:
                raise OrcamentoEsgotado(
                    f"orçamento: US$ {gasto:.4f} já usados ou reservados + US$ {maximo_usd:.4f} "
                    f"passariam do limite de US$ {self.limite:.2f} (ORCAMENTO_MAX_USD)")
            chave = uuid.uuid4().hex
            dados[chave] = {"usd": maximo_usd, "situacao": "reservado", "descricao": descricao,
                            "quando": datetime.now().isoformat(timespec="seconds")}
            self._gravar(dados)
            return chave

    def ajustar(self, chave: str, real_usd: float) -> None:
        with self._trava:
            dados = self._ler()
            dados[chave].update(usd=real_usd, situacao="gasto")
            self._gravar(dados)
