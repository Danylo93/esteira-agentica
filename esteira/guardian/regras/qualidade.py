"""Regras de qualidade estática vindas do estágio de lint."""

from __future__ import annotations

import collections
import typing as t

from ...modelo import Achado, Severidade
from ..contexto import Contexto
from .base import Regra, registrar


@registrar
class ProblemasDeLint(Regra):
    nome = "problemas_de_lint"
    titulo = "Problemas de qualidade estática"
    descricao = "Agrega os achados do linter por código, para não gerar ruído."
    estagio_requerido = "lint"

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        problemas = ctx.dados("lint", "problemas", []) or []
        if not problemas:
            return

        limite_por_codigo = int(ctx.opcao("limite_por_codigo", 5))
        ignorar = set(ctx.opcao("ignorar_codigos", []) or [])
        mapa = {"alta": Severidade.ALTA, "media": Severidade.MEDIA, "baixa": Severidade.BAIXA}

        grupos: dict[str, list[dict[str, t.Any]]] = collections.defaultdict(list)
        for problema in problemas:
            codigo = str(problema.get("codigo", "?"))
            if codigo in ignorar:
                continue
            grupos[codigo].append(problema)

        for codigo, ocorrencias in sorted(grupos.items()):
            severidade_texto = str(ocorrencias[0].get("severidade", "baixa"))
            severidade = mapa.get(severidade_texto, Severidade.INFO)

            # Só reporta severidade baixa/info quando o volume já incomoda.
            if severidade <= Severidade.BAIXA and len(ocorrencias) < limite_por_codigo:
                continue

            arquivos = sorted({str(o.get("arquivo")) for o in ocorrencias})
            yield self.achado(
                severidade,
                f"[{codigo}] {ocorrencias[0].get('mensagem')} — {len(ocorrencias)} ocorrência(s)",
                "\n".join(
                    f"  · {o['arquivo']}:{o['linha']} — {o['mensagem']}"
                    for o in ocorrencias[:6]
                )
                + (f"\n  ... e mais {len(ocorrencias) - 6}" if len(ocorrencias) > 6 else ""),
                sugestao="Rode o formatador/linter local antes de abrir o PR.",
                alvo=codigo,
                codigo=codigo,
                ocorrencias=len(ocorrencias),
                arquivos=arquivos[:10],
            )


@registrar
class DividaTecnicaMarcada(Regra):
    nome = "divida_tecnica_marcada"
    titulo = "Marcadores de dívida acumulados"
    descricao = "TODO/FIXME que nunca viram tarefa somem de vista — o Guardian conta."
    estagio_requerido = "lint"

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        problemas = ctx.dados("lint", "problemas", []) or []
        marcadores = [p for p in problemas if str(p.get("codigo")) == "W0511"]
        limite = int(ctx.opcao("limite", 10))
        if len(marcadores) <= limite:
            return

        yield self.achado(
            Severidade.INFO,
            f"{len(marcadores)} marcador(es) TODO/FIXME no código",
            "\n".join(f"  · {m['arquivo']}:{m['linha']}" for m in marcadores[:8]),
            sugestao="Converta os relevantes em issues com dono e prazo; apague o resto.",
            alvo="marcadores",
            total=len(marcadores),
        )
