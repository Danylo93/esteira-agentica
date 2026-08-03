"""Regras de dependências: vulnerabilidades conhecidas e versões não fixadas."""

from __future__ import annotations

import typing as t

from ...modelo import Achado, Severidade
from ..contexto import Contexto
from .base import Regra, registrar

MAPA_SEVERIDADE = {
    "critica": Severidade.BLOQUEANTE,
    "alta": Severidade.ALTA,
    "media": Severidade.MEDIA,
    "baixa": Severidade.BAIXA,
}


@registrar
class DependenciaVulneravel(Regra):
    nome = "dependencia_vulneravel"
    titulo = "Dependência com vulnerabilidade conhecida"
    descricao = "Cruza o manifesto com o catálogo de vulnerabilidades."
    estagio_requerido = "seguranca"

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        vulns = ctx.dados("seguranca", "vulnerabilidades", []) or []
        if not vulns:
            return

        minima = str(ctx.opcao("severidade_minima", "media"))
        piso = MAPA_SEVERIDADE.get(minima, Severidade.MEDIA)

        for vuln in vulns:
            severidade = MAPA_SEVERIDADE.get(str(vuln.get("severidade", "media")), Severidade.MEDIA)
            if severidade < piso:
                continue

            # Exploração ativa muda a urgência, não a gravidade técnica.
            if vuln.get("explorada_ativamente") and severidade < Severidade.BLOQUEANTE:
                severidade = Severidade.BLOQUEANTE

            pacote = str(vuln.get("pacote"))
            instalada = str(vuln.get("versao_instalada"))
            corrigida = str(vuln.get("corrigida_em"))
            # Mostra a linha do manifesto: `flask>=2.0` não é `flask==2.0`, e
            # apresentar como pin fixo mentiria sobre o que está declarado.
            especificacao = str(vuln.get("especificacao") or f"{pacote}=={instalada}")

            yield self.achado(
                severidade,
                f"{especificacao} — {vuln.get('id')} ({vuln.get('severidade')})",
                (
                    f"{vuln.get('titulo')}\n"
                    f"CVSS {vuln.get('cvss', 'n/d')}"
                    + (" · exploração ativa registrada" if vuln.get("explorada_ativamente") else "")
                ),
                sugestao=f"Atualize para `{pacote}>={corrigida}` e rode a suíte de regressão.",
                referencia=str(
                    vuln.get("referencia") or f"https://osv.dev/vulnerability/{vuln.get('id')}"
                ),
                alvo=pacote,
                pacote=pacote,
                versao_instalada=instalada,
                corrigida_em=corrigida,
            )


@registrar
class DependenciaSemPin(Regra):
    nome = "dependencia_sem_pin"
    titulo = "Dependência sem versão fixa"
    descricao = "Build não reprodutível: o mesmo commit pode gerar artefatos diferentes."
    estagio_requerido = "seguranca"

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        sem_pin = ctx.dados("seguranca", "sem_pin", []) or []
        if not sem_pin:
            return
        limite = int(ctx.opcao("maximo_tolerado", 0))
        if len(sem_pin) <= limite:
            return

        yield self.achado(
            Severidade.BAIXA,
            f"{len(sem_pin)} dependência(s) sem versão fixada",
            "Sem pin: " + ", ".join(str(p) for p in sem_pin[:10]),
            sugestao="Fixe com `==` e mantenha um arquivo de lock; sem isso o build não é reprodutível.",
            alvo="manifesto",
            pacotes=list(sem_pin)[:20],
        )
