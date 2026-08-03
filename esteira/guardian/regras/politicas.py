"""Regras de governança da própria esteira.

Estas são as regras que justificam o padrão de template: garantem que uma
esteira derivada não desligou silenciosamente o que a organização exige.
"""

from __future__ import annotations

import datetime as dt
import typing as t

from ...modelo import Achado, Severidade
from ..contexto import Contexto
from .base import Regra, registrar


def _versao(texto: str) -> tuple[int, ...]:
    partes: list[int] = []
    for pedaco in str(texto).split("."):
        digitos = "".join(c for c in pedaco if c.isdigit())
        partes.append(int(digitos) if digitos else 0)
    return tuple(partes) or (0,)


@registrar
class EstagioObrigatorioAusente(Regra):
    nome = "estagio_obrigatorio_ausente"
    titulo = "Estágio obrigatório não executado"
    descricao = "A esteira derivada removeu ou desabilitou um estágio exigido pelo template."

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        obrigatorios = list(ctx.opcao("estagios", ["testes", "seguranca"]))
        presentes = {e.nome for e in ctx.execucao.estagios}
        faltando = [nome for nome in obrigatorios if nome not in presentes]
        if not faltando:
            return

        yield self.achado(
            Severidade.BLOQUEANTE,
            f"Estágio(s) obrigatório(s) ausente(s): {', '.join(faltando)}",
            "O template exige estes estágios em toda esteira derivada. Sem eles a "
            "execução não é comparável às demais e o gate perde sentido.",
            sugestao="Reative os estágios em `esteira.yml` ou registre um waiver com prazo.",
            alvo=",".join(faltando),
            faltando=faltando,
            dono="plataforma",
        )


@registrar
class GateEnfraquecido(Regra):
    nome = "gate_enfraquecido"
    titulo = "Estágio crítico marcado como não bloqueante"
    descricao = "Rodar sem bloquear é o jeito mais silencioso de desligar um controle."

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        criticos = set(ctx.opcao("estagios_criticos", ["testes", "seguranca"]))
        for estagio in ctx.execucao.estagios:
            if estagio.nome not in criticos or estagio.bloqueante:
                continue
            yield self.achado(
                Severidade.ALTA,
                f"Estágio crítico `{estagio.nome}` está como não bloqueante",
                "A esteira executa o controle mas ignora o resultado — o pior dos "
                "dois mundos: custa tempo e não protege nada.",
                sugestao=f"Defina `bloqueante: true` no estágio `{estagio.nome}`.",
                estagio=estagio.nome,
                alvo=estagio.nome,
                dono="plataforma",
            )


@registrar
class TemplateDesatualizado(Regra):
    nome = "template_desatualizado"
    titulo = "Versão do template atrasada"
    descricao = "Esteiras presas em versões antigas não recebem novas regras nem correções."

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        minima = str(ctx.opcao("versao_minima", "") or "")
        if not minima:
            return
        atual = ctx.execucao.versao_template
        if _versao(atual) >= _versao(minima):
            return

        yield self.achado(
            Severidade.MEDIA,
            f"Template na versão {atual} (mínima suportada: {minima})",
            "Versões antigas do template não recebem regras novas do Guardian nem "
            "correções de segurança dos estágios.",
            sugestao=f"Atualize a referência do template para >= {minima}.",
            alvo="template",
            atual=atual,
            minima=minima,
            dono="plataforma",
        )


@registrar
class WaiverExpirado(Regra):
    nome = "waiver_expirado"
    titulo = "Waiver vencido ainda declarado"
    descricao = "Exceção com prazo vencido volta a valer — e precisa ser vista."

    def aplicavel(self, ctx: Contexto) -> bool:
        return ctx.config is not None

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        assert ctx.config is not None
        hoje = dt.date.today()

        for waiver in ctx.config.waivers:
            prazo = str(waiver.get("ate", "") or "")
            if not prazo:
                yield self.achado(
                    Severidade.MEDIA,
                    f"Waiver sem prazo para `{waiver.get('regra', '?')}`",
                    "Exceção sem data de validade vira permanente por inércia.",
                    sugestao="Adicione `ate: AAAA-MM-DD` ao waiver.",
                    alvo=str(waiver.get("regra", "?")),
                    dono=str(waiver.get("responsavel", "")),
                )
                continue

            try:
                vencimento = dt.date.fromisoformat(prazo)
            except ValueError:
                yield self.achado(
                    Severidade.BAIXA,
                    f"Waiver com data inválida: {prazo!r}",
                    "Use o formato ISO (AAAA-MM-DD).",
                    alvo=str(waiver.get("regra", "?")),
                )
                continue

            if vencimento < hoje:
                dias = (hoje - vencimento).days
                yield self.achado(
                    Severidade.MEDIA,
                    f"Waiver de `{waiver.get('regra')}` venceu há {dias} dia(s)",
                    f"Motivo registrado: {waiver.get('motivo', 'não informado')}\n"
                    "A supressão não está mais valendo — os achados dessa regra voltaram.",
                    sugestao="Resolva a causa ou renove o waiver conscientemente.",
                    alvo=str(waiver.get("regra", "?")),
                    dono=str(waiver.get("responsavel", "")),
                    venceu_em=prazo,
                )
