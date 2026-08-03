"""Ferramentas executadas pelos estágios da esteira.

Contrato de todas elas:

* log humano vai para **stderr**;
* um único objeto JSON vai para **stdout**, no formato
  ``{"status", "resumo", "metricas", "dados"}``;
* código de saída 0 = estágio passou, 1 = estágio falhou.

O runner lê o JSON do stdout e o transforma em ``ResultadoEstagio``. Qualquer
comando shell que respeite esse contrato pode virar um estágio — não há nada
específico de Python no acoplamento.
"""

from __future__ import annotations

import json
import sys
import typing as t


def emitir(
    status: str,
    resumo: str,
    metricas: dict[str, t.Any] | None = None,
    dados: dict[str, t.Any] | None = None,
) -> int:
    """Escreve o payload no stdout e devolve o código de saída sugerido."""
    payload = {
        "status": status,
        "resumo": resumo,
        "metricas": metricas or {},
        "dados": dados or {},
    }
    json.dump(payload, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0 if status == "sucesso" else 1


def log(mensagem: str) -> None:
    print(mensagem, file=sys.stderr)
