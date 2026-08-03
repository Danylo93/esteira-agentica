"""Estágio de segurança: agrega scanner de segredos + auditoria de dependências.

Um único estágio produz as duas evidências porque, para quem lê o relatório,
"segurança" é uma coisa só — mas as regras do Guardian tratam cada sinal
separadamente.

Uso: python -m esteira.ferramentas.seguranca [--fonte .] [--manifesto requirements.txt]
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys

from . import emitir, log
from . import dependencias as mod_dependencias
from . import segredos as mod_segredos


def _rodar(modulo, argv: list[str]) -> dict:
    """Executa uma ferramenta capturando o JSON que ela escreve no stdout."""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        modulo.main(argv)
    saida = buffer.getvalue().strip().splitlines()
    for linha in reversed(saida):
        if linha.strip().startswith("{"):
            return json.loads(linha)
    return {"status": "erro", "resumo": "sem payload", "metricas": {}, "dados": {}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="estágio de segurança")
    parser.add_argument("--fonte", default=".")
    parser.add_argument("--manifesto", default="requirements.txt")
    args = parser.parse_args(argv)

    log("— varrendo segredos —")
    resultado_segredos = _rodar(mod_segredos, [args.fonte])

    log("— auditando dependências —")
    resultado_deps = _rodar(mod_dependencias, ["--manifesto", args.manifesto])

    metricas = {**resultado_segredos["metricas"], **resultado_deps["metricas"]}
    dados = {**resultado_segredos["dados"], **resultado_deps["dados"]}

    status = (
        "falha"
        if "falha" in (resultado_segredos["status"], resultado_deps["status"])
        else "sucesso"
    )
    resumo = f"{resultado_segredos['resumo']} · {resultado_deps['resumo']}"

    return emitir(status=status, resumo=resumo, metricas=metricas, dados=dados)


if __name__ == "__main__":
    sys.exit(main())
