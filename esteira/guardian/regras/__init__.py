"""Registro de regras do Guardian.

Adicionar uma regra é criar uma classe com `@registrar` num módulo aqui e
importá-la abaixo. Nada mais precisa mudar — nem o agente, nem o relatório.
"""

from __future__ import annotations

import typing as t

from .base import REGISTRO, Regra, registrar  # noqa: F401

# Importar registra as regras no REGISTRO (efeito colateral proposital).
from . import cobertura  # noqa: F401,E402
from . import dependencias  # noqa: F401,E402
from . import estagios  # noqa: F401,E402
from . import flaky  # noqa: F401,E402
from . import performance  # noqa: F401,E402
from . import politicas  # noqa: F401,E402
from . import qualidade  # noqa: F401,E402
from . import segredos  # noqa: F401,E402
from . import testes  # noqa: F401,E402


def todas() -> list[Regra]:
    """Instancia todas as regras registradas, em ordem determinística."""
    return [classe() for _, classe in sorted(REGISTRO.items())]


def por_nome(nomes: t.Iterable[str]) -> list[Regra]:
    desejadas = list(nomes)
    faltando = [n for n in desejadas if n not in REGISTRO]
    if faltando:
        raise KeyError(f"regra(s) desconhecida(s): {', '.join(faltando)}")
    return [REGISTRO[n]() for n in desejadas]
