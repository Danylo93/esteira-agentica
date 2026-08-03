"""Regras de cobertura: piso absoluto e queda relativa ao histórico."""

from __future__ import annotations

import typing as t

from ...modelo import Achado, Severidade
from ..contexto import Contexto
from .base import Regra, registrar


@registrar
class CoberturaMinima(Regra):
    nome = "cobertura_minima"
    titulo = "Cobertura abaixo do piso"
    descricao = "Piso absoluto de cobertura de linhas definido pela política."
    estagio_requerido = "testes"

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        atual = ctx.metrica("testes", "cobertura_percentual")
        if atual is None:
            return
        minimo = float(ctx.opcao("minimo", 70.0))
        if float(atual) >= minimo:
            return

        distancia = minimo - float(atual)
        piores = (ctx.dados("testes", "cobertura", {}) or {}).get("por_arquivo", [])[:3]
        detalhe = [f"Cobertura em {atual}%, {distancia:.1f} ponto(s) abaixo do piso de {minimo}%."]
        if piores:
            detalhe.append("Arquivos com menor cobertura:")
            detalhe.extend(
                f"  · {p['arquivo']} — {p['percentual']}% ({p['linhas'] - p['cobertas']} linha(s) sem teste)"
                for p in piores
            )

        yield self.achado(
            Severidade.ALTA if distancia > 15 else Severidade.MEDIA,
            f"Cobertura de {atual}% (piso: {minimo}%)",
            "\n".join(detalhe),
            sugestao=(
                f"Comece por `{piores[0]['arquivo']}`: é o arquivo com mais linha sem "
                "teste e provavelmente o de maior retorno."
                if piores
                else "Adicione testes nos caminhos sem cobertura."
            ),
            alvo="global",
            atual=float(atual),
            minimo=minimo,
        )


@registrar
class QuedaDeCobertura(Regra):
    nome = "queda_de_cobertura"
    titulo = "Cobertura caiu em relação ao histórico"
    descricao = "Compara com a mediana das execuções anteriores desta esteira."
    estagio_requerido = "testes"

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        atual = ctx.metrica("testes", "cobertura_percentual")
        base = ctx.baseline("testes", "cobertura_percentual")
        if atual is None or base is None:
            return

        queda = float(base) - float(atual)
        tolerancia = float(ctx.opcao("queda_tolerada", 2.0))
        if queda <= tolerancia:
            return

        yield self.achado(
            Severidade.ALTA if queda > 10 else Severidade.MEDIA,
            f"Cobertura caiu {queda:.1f} ponto(s): {base:.1f}% → {atual}%",
            f"A mediana das últimas execuções era {base:.1f}%. Queda acima da "
            f"tolerância de {tolerancia} ponto(s) costuma significar código novo sem teste.",
            sugestao="Cubra o que entrou nesta mudança antes de mexer no resto.",
            alvo="tendencia",
            atual=float(atual),
            baseline=float(base),
            queda=round(queda, 2),
        )
