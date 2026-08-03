"""Contrato de uma regra do Guardian."""

from __future__ import annotations

import typing as t

from ...modelo import Achado, Severidade
from ..contexto import Contexto

REGISTRO: dict[str, type["Regra"]] = {}


class Regra:
    """Uma heurística que examina a execução e produz achados.

    Regras devem ser puras: mesma entrada, mesma saída. Elas não decidem se a
    esteira passa — só relatam. A decisão é do gate, em `agente.py`.
    """

    nome: str = "regra"
    titulo: str = ""
    descricao: str = ""
    estagio_requerido: str = ""

    def aplicavel(self, ctx: Contexto) -> bool:
        """Por padrão, a regra só roda se o estágio que ela lê existir."""
        if not self.estagio_requerido:
            return True
        return ctx.execucao.estagio(self.estagio_requerido) is not None

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        raise NotImplementedError

    # ---------------------------------------------------------------- util --

    def achado(
        self,
        severidade: Severidade | str,
        titulo: str,
        detalhe: str = "",
        *,
        sugestao: str = "",
        estagio: str = "",
        dono: str = "",
        referencia: str = "",
        **evidencia: t.Any,
    ) -> Achado:
        if isinstance(severidade, str):
            severidade = Severidade.de_texto(severidade)
        return Achado(
            regra=self.nome,
            severidade=severidade,
            titulo=titulo,
            detalhe=detalhe,
            estagio=estagio or self.estagio_requerido,
            sugestao=sugestao,
            dono=dono,
            referencia=referencia,
            evidencia=evidencia,
        )


def registrar(classe: type[Regra]) -> type[Regra]:
    if not getattr(classe, "nome", ""):
        raise ValueError(f"{classe.__name__} precisa de um atributo `nome`")
    if classe.nome in REGISTRO:
        raise ValueError(f"regra duplicada: {classe.nome}")
    REGISTRO[classe.nome] = classe
    return classe
