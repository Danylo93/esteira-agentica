"""Regras genéricas sobre a saúde dos estágios.

Rede de segurança: garante que nenhuma falha passe despercebida só porque
ainda não existe uma regra específica para aquele estágio.
"""

from __future__ import annotations

import typing as t

from ...modelo import Achado, Severidade, StatusEstagio
from ..contexto import Contexto
from .base import Regra, registrar

# Estágios que já têm regra dedicada — o achado genérico seria duplicata.
COBERTOS_POR_REGRA_ESPECIFICA = {"testes", "lint", "seguranca"}


@registrar
class EstagioFalhou(Regra):
    nome = "estagio_falhou"
    titulo = "Estágio da esteira falhou"
    descricao = "Captura falhas de estágios sem regra dedicada."

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        for estagio in ctx.execucao.estagios:
            if not estagio.falhou:
                continue
            if estagio.nome in COBERTOS_POR_REGRA_ESPECIFICA:
                continue

            severidade = Severidade.BLOQUEANTE if estagio.bloqueante else Severidade.MEDIA
            ultimas_linhas = "\n".join(estagio.log.strip().splitlines()[-8:])

            yield self.achado(
                severidade,
                f"Estágio `{estagio.nome}` falhou (código {estagio.codigo_saida})",
                (estagio.resumo or "sem resumo")
                + (f"\n\nÚltimas linhas do log:\n{ultimas_linhas}" if ultimas_linhas else ""),
                sugestao="Reproduza o comando do estágio localmente com o mesmo diretório de trabalho.",
                estagio=estagio.nome,
                alvo=estagio.nome,
                codigo_saida=estagio.codigo_saida,
            )


@registrar
class EstagioComErro(Regra):
    nome = "estagio_com_erro"
    titulo = "Estágio não pôde ser executado"
    descricao = "Timeout, comando inexistente ou ambiente quebrado — problema da esteira, não do código."

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        for estagio in ctx.execucao.estagios:
            if estagio.status is not StatusEstagio.ERRO:
                continue
            yield self.achado(
                Severidade.ALTA,
                f"Estágio `{estagio.nome}` não executou: {estagio.resumo}",
                "Isto é uma falha de infraestrutura da esteira. O resultado desta "
                "execução não diz nada sobre a qualidade do código.",
                sugestao="Verifique a imagem/ambiente do runner e o timeout configurado.",
                estagio=estagio.nome,
                alvo=estagio.nome,
                dono="plataforma",
            )


@registrar
class EstagioPulado(Regra):
    nome = "estagio_pulado"
    titulo = "Estágio pulado"
    descricao = "Verde parcial: parte da esteira nem chegou a rodar."

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        pulados = [
            e for e in ctx.execucao.estagios if e.status is StatusEstagio.PULADO
        ]
        if not pulados:
            return

        yield self.achado(
            Severidade.BAIXA,
            f"{len(pulados)} estágio(s) não executado(s)",
            "\n".join(f"  · {e.nome} — {e.resumo}" for e in pulados),
            sugestao="Ao ler este resultado, lembre que a esteira não foi executada por inteiro.",
            alvo="pulados",
            estagios=[e.nome for e in pulados],
        )
