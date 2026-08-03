"""Laboratório: prepara um workspace descartável e injeta defeitos controlados.

Um cenário é um arquivo YAML que descreve *mutações* sobre a aplicação de
exemplo. Cada execução parte de uma cópia limpa, aplica as mutações e roda a
esteira inteira em cima — então o que o Guardian encontra é consequência real
do código, não texto inventado para o relatório.
"""

from __future__ import annotations

import dataclasses
import pathlib
import re
import shutil
import typing as t

import yaml

from .config import Config, ConfigGuardian, mesclar
from .modelo import Execucao

RAIZ = pathlib.Path(__file__).resolve().parent.parent
DIR_LAB = RAIZ / "lab"
DIR_APP = DIR_LAB / "app-exemplo"
DIR_CENARIOS = DIR_LAB / "cenarios"
DIR_TRABALHO = RAIZ / ".esteira" / "trabalho"
DIR_HISTORICO = RAIZ / ".esteira" / "historico"
DIR_RELATORIOS = RAIZ / ".esteira" / "relatorios"


def _slug(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", texto.lower()).strip("-") or "sem-nome"


@dataclasses.dataclass
class Cenario:
    id: str
    nome: str
    descricao: str = ""
    esperado: str = ""
    repeticoes: int = 1
    # Contra qual histórico o Guardian compara as métricas de tendência.
    # É o análogo de "este PR contra a main": vazio = o próprio histórico.
    linha_de_base: str = ""
    mutacoes: list[dict[str, t.Any]] = dataclasses.field(default_factory=list)
    config: dict[str, t.Any] = dataclasses.field(default_factory=dict)
    guardian: dict[str, t.Any] = dataclasses.field(default_factory=dict)
    caminho: pathlib.Path | None = None

    @classmethod
    def carregar(cls, caminho: pathlib.Path) -> "Cenario":
        dados = yaml.safe_load(caminho.read_text(encoding="utf-8")) or {}
        return cls(
            id=caminho.stem,
            nome=str(dados.get("nome", caminho.stem)),
            descricao=str(dados.get("descricao", "")),
            esperado=str(dados.get("esperado", "")),
            repeticoes=int(dados.get("repeticoes", 1)),
            linha_de_base=str(dados.get("linha_de_base", "")),
            mutacoes=list(dados.get("mutacoes", []) or []),
            config=dict(dados.get("config", {}) or {}),
            guardian=dict(dados.get("guardian", {}) or {}),
            caminho=caminho,
        )


def listar_cenarios() -> list[Cenario]:
    if not DIR_CENARIOS.is_dir():
        return []
    return [Cenario.carregar(p) for p in sorted(DIR_CENARIOS.glob("*.yml"))]


def encontrar_cenario(referencia: str) -> Cenario:
    """Aceita id exato, prefixo (`03`) ou caminho de arquivo."""
    caminho = pathlib.Path(referencia)
    if caminho.is_file():
        return Cenario.carregar(caminho)

    cenarios = listar_cenarios()
    exatos = [c for c in cenarios if c.id == referencia]
    if exatos:
        return exatos[0]
    parciais = [c for c in cenarios if c.id.startswith(referencia)]
    if len(parciais) == 1:
        return parciais[0]
    if len(parciais) > 1:
        opcoes = ", ".join(c.id for c in parciais)
        raise ValueError(f"referência ambígua {referencia!r}: {opcoes}")

    disponiveis = ", ".join(c.id for c in cenarios) or "nenhum"
    raise ValueError(f"cenário não encontrado: {referencia!r}. Disponíveis: {disponiveis}")


# ------------------------------------------------------------------ mutações


def aplicar_mutacoes(destino: pathlib.Path, mutacoes: list[dict[str, t.Any]]) -> list[str]:
    """Aplica as mutações e devolve a descrição do que mudou."""
    registro: list[str] = []

    for mutacao in mutacoes:
        tipo = str(mutacao.get("tipo", ""))
        caminho_rel = str(mutacao.get("caminho", ""))
        alvo = destino / caminho_rel

        if tipo == "criar_arquivo":
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_text(str(mutacao.get("conteudo", "")), encoding="utf-8")
            registro.append(f"criou {caminho_rel}")

        elif tipo == "acrescentar":
            alvo.parent.mkdir(parents=True, exist_ok=True)
            with alvo.open("a", encoding="utf-8") as arquivo:
                arquivo.write(str(mutacao.get("conteudo", "")))
            registro.append(f"acrescentou em {caminho_rel}")

        elif tipo == "substituir":
            if not alvo.exists():
                raise FileNotFoundError(f"mutação `substituir` em arquivo inexistente: {alvo}")
            texto = alvo.read_text(encoding="utf-8")
            de, para = str(mutacao.get("de", "")), str(mutacao.get("para", ""))
            if de not in texto:
                raise ValueError(f"trecho não encontrado em {caminho_rel}: {de!r}")
            alvo.write_text(texto.replace(de, para, 1), encoding="utf-8")
            registro.append(f"substituiu trecho em {caminho_rel}")

        elif tipo == "remover":
            if alvo.is_dir():
                shutil.rmtree(alvo)
            elif alvo.exists():
                alvo.unlink()
            registro.append(f"removeu {caminho_rel}")

        else:
            raise ValueError(
                f"tipo de mutação desconhecido: {tipo!r} "
                "(use: criar_arquivo, acrescentar, substituir, remover)"
            )

    return registro


def preparar_workspace(cenario: Cenario, limpar: bool = True) -> tuple[pathlib.Path, list[str]]:
    """Copia a app de exemplo para um diretório de trabalho e aplica o cenário."""
    if not DIR_APP.is_dir():
        raise FileNotFoundError(f"aplicação de exemplo ausente: {DIR_APP}")

    destino = DIR_TRABALHO / _slug(cenario.id)
    if limpar and destino.exists():
        shutil.rmtree(destino)
    if not destino.exists():
        shutil.copytree(
            DIR_APP, destino, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".esteira")
        )

    registro = aplicar_mutacoes(destino, cenario.mutacoes)
    return destino, registro


# ----------------------------------------------------------------- histórico


def dir_historico(esteira: str, cenario: str = "") -> pathlib.Path:
    return DIR_HISTORICO / _slug(esteira) / (_slug(cenario) if cenario else "padrao")


def carregar_historico(esteira: str, cenario: str = "", limite: int = 10) -> list[Execucao]:
    """Execuções anteriores, mais recente primeiro."""
    pasta = dir_historico(esteira, cenario)
    if not pasta.is_dir():
        return []
    arquivos = sorted(pasta.glob("*.json"), reverse=True)[:limite]
    execucoes: list[Execucao] = []
    for arquivo in arquivos:
        try:
            execucoes.append(Execucao.carregar(arquivo))
        except (ValueError, KeyError, OSError):
            continue  # histórico corrompido não deve derrubar a execução atual
    return execucoes


def salvar_historico(execucao: Execucao) -> pathlib.Path:
    pasta = dir_historico(execucao.esteira, execucao.cenario)
    return execucao.salvar(pasta / f"{execucao.id}.json")


def limpar_historico(esteira: str = "", cenario: str = "") -> None:
    alvo = dir_historico(esteira, cenario) if esteira else DIR_HISTORICO
    if alvo.exists():
        shutil.rmtree(alvo)


# ------------------------------------------------------- config do cenário


def config_do_cenario(cenario: Cenario, base: pathlib.Path | None = None) -> Config:
    """Config da esteira com as sobreposições declaradas no cenário."""
    config = Config.carregar(base)
    if cenario.config:
        config.dados = mesclar(config.dados, cenario.config)
    return config


def guardian_do_cenario(
    cenario: Cenario, base: pathlib.Path | None = None
) -> ConfigGuardian:
    config = ConfigGuardian.carregar(base)
    if cenario.guardian:
        config.dados = mesclar(config.dados, cenario.guardian)
    return config
