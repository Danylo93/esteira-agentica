"""Detecção de testes instáveis (flaky) a partir do histórico de execuções.

Um teste que alterna verde/vermelho sem que o código mude é pior que um teste
vermelho: ele treina o time a reexecutar a esteira em vez de investigar.
"""

from __future__ import annotations

import typing as t

from ...modelo import Achado, Severidade
from ..contexto import Contexto
from .base import Regra, registrar


@registrar
class TesteInstavel(Regra):
    nome = "teste_instavel"
    titulo = "Teste instável (flaky)"
    descricao = "Testes que alternam de status ao longo das últimas execuções."
    estagio_requerido = "testes"

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        janela = int(ctx.opcao("janela", 8))
        minimo_execucoes = int(ctx.opcao("minimo_execucoes", 3))
        minimo_alternancias = int(ctx.opcao("minimo_alternancias", 2))

        linha_do_tempo = ctx.historico_de_testes(janela=janela)

        for nome, status in sorted(linha_do_tempo.items()):
            relevantes = [s for s in status if s in ("passou", "falhou", "erro")]
            if len(relevantes) < minimo_execucoes:
                continue

            normalizados = ["ok" if s == "passou" else "nok" for s in relevantes]
            alternancias = sum(
                1 for a, b in zip(normalizados, normalizados[1:]) if a != b
            )
            if alternancias < minimo_alternancias:
                continue

            falhas = normalizados.count("nok")
            taxa = 100 * falhas / len(normalizados)

            yield self.achado(
                Severidade.ALTA if taxa >= 40 else Severidade.MEDIA,
                f"Teste instável: {nome.split('.')[-1]}",
                (
                    f"Alternou de resultado {alternancias}x nas últimas "
                    f"{len(normalizados)} execuções (falhou em {taxa:.0f}% delas).\n"
                    f"Linha do tempo (mais recente primeiro): "
                    + " ".join("✓" if s == "ok" else "✗" for s in normalizados)
                ),
                sugestao=(
                    "Causas comuns: dependência de relógio, ordem de execução, estado "
                    "compartilhado ou concorrência. Marque como quarentena enquanto "
                    "investiga — mas com prazo, senão vira permanente."
                ),
                alvo=nome,
                teste=nome,
                alternancias=alternancias,
                taxa_falha=round(taxa, 1),
                linha_do_tempo=normalizados,
            )
