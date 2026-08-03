"""Regra de segredos expostos — a única que bloqueia por padrão sem exceção."""

from __future__ import annotations

import typing as t

from ...modelo import Achado, Severidade
from ..contexto import Contexto
from .base import Regra, registrar


@registrar
class SegredosExpostos(Regra):
    nome = "segredos_expostos"
    titulo = "Credencial exposta no repositório"
    descricao = "Credencial versionada deve ser tratada como já vazada."
    estagio_requerido = "seguranca"

    def avaliar(self, ctx: Contexto) -> t.Iterable[Achado]:
        segredos = ctx.dados("seguranca", "segredos", []) or []
        if not segredos:
            return

        # Um achado por arquivo: agrupar evita 40 alertas do mesmo `.env`.
        por_arquivo: dict[str, list[dict[str, t.Any]]] = {}
        for segredo in segredos:
            por_arquivo.setdefault(str(segredo.get("arquivo", "?")), []).append(segredo)

        for arquivo, ocorrencias in sorted(por_arquivo.items()):
            severidades = {str(o.get("severidade", "alta")) for o in ocorrencias}
            severidade = (
                Severidade.BLOQUEANTE if "bloqueante" in severidades else Severidade.ALTA
            )
            linhas = ", ".join(str(o.get("linha")) for o in ocorrencias[:10])
            tipos = sorted({str(o.get("detector")) for o in ocorrencias})

            yield self.achado(
                severidade,
                f"Credencial em `{arquivo}` (linha {linhas})",
                "Detector(es): "
                + ", ".join(tipos)
                + ".\nValor mascarado: "
                + ", ".join(str(o.get("valor_mascarado")) for o in ocorrencias[:3])
                + "\nRemover do código não basta: o valor continua no histórico do Git.",
                sugestao=(
                    "1) Rotacione a credencial agora, no provedor. "
                    "2) Remova do código e leia de variável de ambiente ou cofre. "
                    "3) Limpe o histórico (git filter-repo) se o commit já foi publicado."
                ),
                referencia="https://docs.github.com/code-security/secret-scanning",
                alvo=arquivo,
                arquivo=arquivo,
                ocorrencias=len(ocorrencias),
                detectores=tipos,
            )
