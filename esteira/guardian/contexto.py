"""Contexto de análise entregue a cada regra do Guardian.

Uma regra não conversa com o disco nem com a rede: recebe a execução atual, o
histórico e a sua própria configuração. Isso mantém as regras testáveis
isoladamente e torna a ordem de avaliação irrelevante.
"""

from __future__ import annotations

import dataclasses
import pathlib
import typing as t

from ..config import ConfigGuardian
from ..modelo import Execucao


@dataclasses.dataclass
class Contexto:
    execucao: Execucao
    historico: list[Execucao] = dataclasses.field(default_factory=list)
    config: ConfigGuardian | None = None
    diretorio: pathlib.Path = dataclasses.field(default_factory=pathlib.Path.cwd)
    _cfg_regra: dict[str, t.Any] = dataclasses.field(default_factory=dict)

    # ------------------------------------------------------------ atalhos ---

    def opcao(self, chave: str, padrao: t.Any = None) -> t.Any:
        """Opção da regra em avaliação (definida em `guardian.yml`)."""
        return self._cfg_regra.get(chave, padrao)

    def metrica(self, estagio: str, chave: str, padrao: t.Any = None) -> t.Any:
        return self.execucao.metrica(estagio, chave, padrao)

    def dados(self, estagio: str, chave: str, padrao: t.Any = None) -> t.Any:
        e = self.execucao.estagio(estagio)
        if e is None:
            return padrao
        return e.dados.get(chave, padrao)

    # ---------------------------------------------------------- histórico ---

    @property
    def execucao_anterior(self) -> Execucao | None:
        return self.historico[0] if self.historico else None

    def serie(self, estagio: str, chave: str, janela: int = 10) -> list[float]:
        """Série temporal de uma métrica (mais recente primeiro), incluindo o agora."""
        valores: list[float] = []
        atual = self.execucao.metrica(estagio, chave)
        if isinstance(atual, (int, float)):
            valores.append(float(atual))
        for execucao in self.historico[: janela - 1]:
            valor = execucao.metrica(estagio, chave)
            if isinstance(valor, (int, float)):
                valores.append(float(valor))
        return valores

    def baseline(self, estagio: str, chave: str, janela: int = 5) -> float | None:
        """Mediana das execuções anteriores — resistente a um outlier."""
        valores = [
            float(e.metrica(estagio, chave))
            for e in self.historico[:janela]
            if isinstance(e.metrica(estagio, chave), (int, float))
        ]
        if not valores:
            return None
        ordenados = sorted(valores)
        meio = len(ordenados) // 2
        if len(ordenados) % 2:
            return ordenados[meio]
        return (ordenados[meio - 1] + ordenados[meio]) / 2

    def historico_de_testes(self, janela: int = 10) -> dict[str, list[str]]:
        """`{nome_do_teste: [status_mais_recente, ...]}` incluindo a execução atual."""
        linha: dict[str, list[str]] = {}
        execucoes = [self.execucao, *self.historico[: janela - 1]]
        for execucao in execucoes:
            estagio = execucao.estagio("testes")
            if estagio is None:
                continue
            for teste in estagio.dados.get("testes", []) or []:
                linha.setdefault(str(teste.get("nome", "?")), []).append(
                    str(teste.get("status", "?"))
                )
        return linha
