"""Regras sobre o resultado dos testes."""

from __future__ import annotations

import typing as t

from ...modelo import Achado, Severidade
from ..contexto import Contexto
from .base import Regra, registrar


@registrar
class TestesQuebrados(Regra):
    nome = "testes_quebrados"
    titulo = "Testes falhando"
    descricao = "Qualquer teste vermelho é sinal de que a mudança não está pronta."
    estagio_requerido = "testes"

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        falhados = ctx.dados("testes", "falhados", []) or []
        if not falhados:
            return

        historico = ctx.historico_de_testes(janela=6)
        nomes = [str(f.get("nome", "?")) for f in falhados]

        # Um teste que já falhava antes é dívida conhecida; um que quebrou agora
        # é regressão desta mudança — separar isso muda quem age e com que pressa.
        novos = [
            n
            for n in nomes
            if len(historico.get(n, [])) < 2 or historico[n][1] == "passou"
        ]
        antigos = [n for n in nomes if n not in novos]

        severidade = Severidade.BLOQUEANTE if novos else Severidade.ALTA
        primeiro = falhados[0]
        detalhe_linhas = [f"{len(falhados)} teste(s) falhando."]
        if novos:
            detalhe_linhas.append(f"Regressões nesta execução: {', '.join(novos[:5])}")
        if antigos:
            detalhe_linhas.append(f"Já falhavam antes: {', '.join(antigos[:5])}")
        trecho = str(primeiro.get("detalhe", "")).strip().splitlines()
        if trecho:
            detalhe_linhas.append(f"Primeira falha — {primeiro.get('nome')}: {trecho[-1][:200]}")

        yield self.achado(
            severidade,
            f"{len(falhados)} teste(s) falhando"
            + (f" ({len(novos)} regressão(ões))" if novos else ""),
            "\n".join(detalhe_linhas),
            sugestao=(
                f"Reproduza local: `python -m unittest {novos[0] if novos else nomes[0]}`. "
                "Corrija ou reverta antes de seguir — não suba com teste vermelho."
            ),
            alvo=nomes[0],
            falhados=nomes[:20],
            regressoes=novos[:20],
        )


@registrar
class SuiteVazia(Regra):
    nome = "suite_vazia"
    titulo = "Suíte de testes vazia ou irrelevante"
    descricao = "Esteira verde sem testes é falso positivo — o pior tipo de verde."
    estagio_requerido = "testes"

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        total = int(ctx.metrica("testes", "total", 0) or 0)
        minimo = int(ctx.opcao("minimo_de_testes", 1))
        if total >= minimo:
            return

        yield self.achado(
            Severidade.ALTA,
            f"Apenas {total} teste(s) executado(s)",
            f"A esteira exige no mínimo {minimo}. Um pipeline que passa sem exercitar "
            "o código dá uma garantia que não existe.",
            sugestao="Verifique se a descoberta de testes está apontando para o diretório certo.",
            alvo="suite",
            total=total,
            minimo=minimo,
        )


@registrar
class TestesPulados(Regra):
    nome = "testes_pulados"
    titulo = "Testes desativados"
    descricao = "Testes pulados acumulam silenciosamente e viram cobertura fantasma."
    estagio_requerido = "testes"

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        pulados = int(ctx.metrica("testes", "pulados", 0) or 0)
        total = int(ctx.metrica("testes", "total", 0) or 0)
        limite = int(ctx.opcao("maximo_pulados", 0))
        if pulados <= limite:
            return

        proporcao = (100 * pulados / total) if total else 0
        nomes = [
            str(teste.get("nome"))
            for teste in (ctx.dados("testes", "testes", []) or [])
            if teste.get("status") == "pulado"
        ]
        yield self.achado(
            Severidade.BAIXA if proporcao < 20 else Severidade.MEDIA,
            f"{pulados} teste(s) pulado(s) ({proporcao:.0f}% da suíte)",
            "Pulados: " + ", ".join(nomes[:8]),
            sugestao="Reative ou remova. Um teste permanentemente pulado é código morto com custo de manutenção.",
            alvo="pulados",
            pulados=pulados,
            nomes=nomes[:20],
        )
