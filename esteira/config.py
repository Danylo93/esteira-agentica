"""Carregamento e mesclagem de configuração (`esteira.yml` + `guardian.yml`).

O ponto central do padrão de template: um projeto que consome a esteira só
declara o que muda. Tudo o mais vem do template, com `herda:` fazendo a fusão
recursiva.
"""

from __future__ import annotations

import copy
import pathlib
import typing as t

import yaml

RAIZ = pathlib.Path(__file__).resolve().parent.parent
ESTEIRA_PADRAO = RAIZ / "esteira.yml"
GUARDIAN_PADRAO = RAIZ / "guardian.yml"


def mesclar(base: t.Any, sobreposicao: t.Any) -> t.Any:
    """Mescla recursiva. Dicts fundem; listas e escalares são substituídos.

    Listas substituem em vez de concatenar: um projeto que declara `estagios:`
    quer *aquela* sequência, não a do template mais a dele.
    """
    if isinstance(base, dict) and isinstance(sobreposicao, dict):
        resultado = copy.deepcopy(base)
        for chave, valor in sobreposicao.items():
            if chave in resultado:
                resultado[chave] = mesclar(resultado[chave], valor)
            else:
                resultado[chave] = copy.deepcopy(valor)
        return resultado
    return copy.deepcopy(sobreposicao)


def _ler_yaml(caminho: pathlib.Path) -> dict[str, t.Any]:
    if not caminho.exists():
        raise FileNotFoundError(f"configuração não encontrada: {caminho}")
    dados = yaml.safe_load(caminho.read_text(encoding="utf-8")) or {}
    if not isinstance(dados, dict):
        raise ValueError(f"{caminho} deve conter um mapeamento no topo")
    return dados


def carregar_com_heranca(
    caminho: pathlib.Path, _visitados: set[pathlib.Path] | None = None
) -> dict[str, t.Any]:
    """Lê um YAML resolvendo `herda:` (caminho relativo ao próprio arquivo)."""
    caminho = caminho.resolve()
    visitados = _visitados or set()
    if caminho in visitados:
        cadeia = " -> ".join(str(p.name) for p in visitados)
        raise ValueError(f"herança circular detectada: {cadeia} -> {caminho.name}")
    visitados = visitados | {caminho}

    dados = _ler_yaml(caminho)
    pai = dados.pop("herda", None)
    if not pai:
        return dados

    caminho_pai = (caminho.parent / pai).resolve()
    base = carregar_com_heranca(caminho_pai, visitados)
    return mesclar(base, dados)


class Config:
    """Configuração efetiva da esteira, já mesclada."""

    def __init__(self, dados: dict[str, t.Any], origem: pathlib.Path) -> None:
        self.dados = dados
        self.origem = origem

    @classmethod
    def carregar(cls, caminho: pathlib.Path | str | None = None) -> "Config":
        alvo = pathlib.Path(caminho) if caminho else ESTEIRA_PADRAO
        return cls(carregar_com_heranca(alvo), alvo.resolve())

    def get(self, chave: str, padrao: t.Any = None) -> t.Any:
        """Acesso por caminho pontilhado: `config.get("guardian.gate.falhar_em")`."""
        atual: t.Any = self.dados
        for parte in chave.split("."):
            if not isinstance(atual, dict) or parte not in atual:
                return padrao
            atual = atual[parte]
        return atual

    @property
    def nome(self) -> str:
        return str(self.get("projeto.nome", "projeto-sem-nome"))

    @property
    def versao_template(self) -> str:
        return str(self.get("template.versao", "0.0.0"))

    @property
    def estagios(self) -> list[dict[str, t.Any]]:
        estagios = self.get("estagios", []) or []
        if not isinstance(estagios, list):
            raise ValueError("`estagios` deve ser uma lista")
        return [e for e in estagios if e.get("habilitado", True)]


class ConfigGuardian:
    """Políticas do agente: gate, pesos, limiares e waivers."""

    def __init__(self, dados: dict[str, t.Any], origem: pathlib.Path) -> None:
        self.dados = dados
        self.origem = origem

    @classmethod
    def carregar(cls, caminho: pathlib.Path | str | None = None) -> "ConfigGuardian":
        alvo = pathlib.Path(caminho) if caminho else GUARDIAN_PADRAO
        return cls(carregar_com_heranca(alvo), alvo.resolve())

    def get(self, chave: str, padrao: t.Any = None) -> t.Any:
        atual: t.Any = self.dados
        for parte in chave.split("."):
            if not isinstance(atual, dict) or parte not in atual:
                return padrao
            atual = atual[parte]
        return atual

    def regra(self, nome: str) -> dict[str, t.Any]:
        """Configuração de uma regra específica, com `habilitada` default True."""
        cfg = dict(self.get(f"regras.{nome}", {}) or {})
        cfg.setdefault("habilitada", True)
        return cfg

    @property
    def waivers(self) -> list[dict[str, t.Any]]:
        return list(self.get("waivers", []) or [])
