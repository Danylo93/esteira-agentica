"""Regras de performance da própria esteira e do artefato produzido.

Esteira lenta é problema de produto: é o tempo de ciclo do time.
"""

from __future__ import annotations

import typing as t

from ...modelo import Achado, Severidade
from ..contexto import Contexto
from .base import Regra, registrar


@registrar
class EsteiraLenta(Regra):
    nome = "esteira_lenta"
    titulo = "Duração total acima do orçamento"
    descricao = "Compara a duração da execução com o orçamento de tempo da esteira."

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        orcamento = float(ctx.opcao("orcamento_s", 300))
        duracao = float(ctx.execucao.duracao_s)
        if duracao <= orcamento:
            return

        mais_lentos = sorted(
            ctx.execucao.estagios, key=lambda e: e.duracao_s, reverse=True
        )[:3]
        detalhe = [
            f"A esteira levou {duracao:.1f}s (orçamento: {orcamento:.0f}s).",
            "Estágios mais caros:",
        ]
        detalhe.extend(
            f"  · {e.nome} — {e.duracao_s:.1f}s ({100 * e.duracao_s / duracao:.0f}% do total)"
            for e in mais_lentos
        )

        yield self.achado(
            Severidade.MEDIA if duracao < orcamento * 2 else Severidade.ALTA,
            f"Esteira levou {duracao:.0f}s (orçamento {orcamento:.0f}s)",
            "\n".join(detalhe),
            sugestao=(
                f"Ataque `{mais_lentos[0].nome}` primeiro — paralelizar ou cachear esse "
                "estágio devolve a maior fatia do tempo."
                if mais_lentos
                else "Paralelize os estágios independentes."
            ),
            alvo="duracao_total",
            duracao=round(duracao, 2),
            orcamento=orcamento,
        )


@registrar
class TesteLento(Regra):
    nome = "teste_lento"
    titulo = "Teste individual muito lento"
    descricao = "Um único teste dominando a suíte costuma ser I/O real disfarçado."
    estagio_requerido = "testes"

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        limite = float(ctx.opcao("limite_s", 1.0))
        lentos = [
            teste
            for teste in (ctx.dados("testes", "mais_lentos", []) or [])
            if float(teste.get("duracao_s", 0)) > limite
        ]
        if not lentos:
            return

        pior = lentos[0]
        yield self.achado(
            Severidade.BAIXA if len(lentos) < 3 else Severidade.MEDIA,
            f"{len(lentos)} teste(s) acima de {limite}s",
            "\n".join(
                f"  · {teste['nome'].split('.')[-1]} — {teste['duracao_s']}s"
                for teste in lentos[:5]
            ),
            sugestao=(
                f"`{pior['nome'].split('.')[-1]}` é o mais caro. Verifique se há sleep, "
                "chamada de rede ou banco real onde caberia um dublê."
            ),
            alvo=str(pior.get("nome")),
            lentos=[str(teste.get("nome")) for teste in lentos[:10]],
        )


@registrar
class ArtefatoInchado(Regra):
    nome = "artefato_inchado"
    titulo = "Artefato cresceu além do esperado"
    descricao = "Crescimento súbito do artefato costuma ser arquivo que não deveria estar lá."
    estagio_requerido = "build"

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        atual = ctx.metrica("build", "tamanho_bytes")
        base = ctx.baseline("build", "tamanho_bytes")
        if atual is None or base is None or base <= 0:
            return

        crescimento = 100 * (float(atual) - float(base)) / float(base)
        limite = float(ctx.opcao("crescimento_percentual_tolerado", 25.0))
        if crescimento <= limite:
            return

        yield self.achado(
            Severidade.MEDIA,
            f"Artefato cresceu {crescimento:.0f}% ({base / 1024:.1f} → {float(atual) / 1024:.1f} KiB)",
            f"Crescimento acima da tolerância de {limite:.0f}%.",
            sugestao="Confira se entraram dependências, dados de teste ou binários no pacote.",
            alvo="artefato",
            atual=float(atual),
            baseline=float(base),
            crescimento=round(crescimento, 1),
        )
