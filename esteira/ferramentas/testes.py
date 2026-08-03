"""Executor de testes com cobertura de linhas — só stdlib (`unittest` + `trace`).

Produz o detalhe por teste (nome, status, duração) de que o Guardian precisa
para detectar testes lentos e instáveis (flaky) ao longo do histórico.

Uso: python -m esteira.ferramentas.testes [--testes tests] [--fonte app]
"""

from __future__ import annotations

import argparse
import ast
import io
import pathlib
import sys
import time
import trace
import typing as t
import unittest

from . import emitir, log


def _linhas_executaveis(arquivo: pathlib.Path) -> set[int]:
    """Linhas que contam para cobertura: statements, exceto docstrings."""
    try:
        arvore = ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo))
    except SyntaxError:
        return set()

    linhas: set[int] = set()
    for no in ast.walk(arvore):
        if not isinstance(no, ast.stmt):
            continue
        # Docstrings e literais soltos não são código executável relevante.
        if isinstance(no, ast.Expr) and isinstance(no.value, ast.Constant):
            if isinstance(no.value.value, str):
                continue
        linhas.add(no.lineno)
    return linhas


class ResultadoDetalhado(unittest.TextTestResult):
    """Captura status e duração de cada teste individualmente."""

    def __init__(self, *args: t.Any, **kwargs: t.Any) -> None:
        super().__init__(*args, **kwargs)
        self.detalhes: list[dict[str, t.Any]] = []
        self._inicio: float = 0.0

    def startTest(self, test: unittest.TestCase) -> None:  # noqa: N802 (API do unittest)
        self._inicio = time.perf_counter()
        super().startTest(test)

    def _registrar(self, test: unittest.TestCase, status: str, detalhe: str = "") -> None:
        self.detalhes.append(
            {
                "nome": test.id(),
                "status": status,
                "duracao_s": round(time.perf_counter() - self._inicio, 4),
                "detalhe": detalhe.strip()[:2000],
            }
        )

    def addSuccess(self, test: unittest.TestCase) -> None:  # noqa: N802
        super().addSuccess(test)
        self._registrar(test, "passou")

    def addFailure(self, test: unittest.TestCase, err: t.Any) -> None:  # noqa: N802
        super().addFailure(test, err)
        self._registrar(test, "falhou", self._exc_info_to_string(err, test))

    def addError(self, test: unittest.TestCase, err: t.Any) -> None:  # noqa: N802
        super().addError(test, err)
        self._registrar(test, "erro", self._exc_info_to_string(err, test))

    def addSkip(self, test: unittest.TestCase, reason: str) -> None:  # noqa: N802
        super().addSkip(test, reason)
        self._registrar(test, "pulado", reason)

    def addSubTest(  # noqa: N802
        self, test: unittest.TestCase, subtest: unittest.TestCase, err: t.Any
    ) -> None:
        # Sem isto, uma falha dentro de `subTest` reprova o estágio mas não
        # aparece na lista de testes — o Guardian veria "0 falhas" num run vermelho.
        super().addSubTest(test, subtest, err)
        if err is None:
            return
        self.detalhes.append(
            {
                "nome": subtest.id(),
                "status": "falhou",
                "duracao_s": round(time.perf_counter() - self._inicio, 4),
                "detalhe": self._exc_info_to_string(err, test).strip()[:2000],
            }
        )


def _rodar_testes(dir_testes: str) -> tuple[ResultadoDetalhado, str]:
    carregador = unittest.TestLoader()
    suite = carregador.discover(dir_testes, top_level_dir=".")
    saida = io.StringIO()
    runner = unittest.TextTestRunner(
        stream=saida, verbosity=2, resultclass=ResultadoDetalhado
    )
    resultado = t.cast(ResultadoDetalhado, runner.run(suite))
    return resultado, saida.getvalue()


def _cobertura(contagens: dict[tuple[str, int], int], dir_fonte: str) -> dict[str, t.Any]:
    raiz = pathlib.Path(dir_fonte).resolve()
    arquivos = [
        f for f in sorted(raiz.rglob("*.py")) if "__pycache__" not in f.parts
    ]

    executadas_por_arquivo: dict[str, set[int]] = {}
    for (nome_arquivo, linha), contagem in contagens.items():
        if contagem <= 0:
            continue
        try:
            resolvido = pathlib.Path(nome_arquivo).resolve()
        except OSError:
            continue
        executadas_por_arquivo.setdefault(str(resolvido), set()).add(linha)

    detalhe: list[dict[str, t.Any]] = []
    total_exec, total_cob = 0, 0
    for arquivo in arquivos:
        executaveis = _linhas_executaveis(arquivo)
        if not executaveis:
            continue
        cobertas = executaveis & executadas_por_arquivo.get(str(arquivo), set())
        total_exec += len(executaveis)
        total_cob += len(cobertas)
        detalhe.append(
            {
                "arquivo": str(arquivo.relative_to(pathlib.Path.cwd())),
                "linhas": len(executaveis),
                "cobertas": len(cobertas),
                "percentual": round(100 * len(cobertas) / len(executaveis), 2),
                "descobertas": sorted(executaveis - cobertas)[:50],
            }
        )

    percentual = round(100 * total_cob / total_exec, 2) if total_exec else 0.0
    return {
        "percentual": percentual,
        "linhas_totais": total_exec,
        "linhas_cobertas": total_cob,
        "por_arquivo": sorted(detalhe, key=lambda d: d["percentual"]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="testes + cobertura da esteira")
    parser.add_argument("--testes", default="tests", help="diretório de testes")
    parser.add_argument("--fonte", default="app", help="diretório medido pela cobertura")
    parser.add_argument("--sem-cobertura", action="store_true")
    args = parser.parse_args(argv)

    if not pathlib.Path(args.testes).is_dir():
        log(f"diretório de testes inexistente: {args.testes}")
        return emitir("falha", f"diretório de testes ausente: {args.testes}")

    inicio = time.perf_counter()
    if args.sem_cobertura:
        resultado, texto = _rodar_testes(args.testes)
        cobertura = {"percentual": 0.0, "linhas_totais": 0, "linhas_cobertas": 0, "por_arquivo": []}
    else:
        rastreador = trace.Trace(
            count=1, trace=0, ignoredirs=[sys.prefix, sys.exec_prefix]
        )
        capturado: dict[str, t.Any] = {}

        def _executar() -> None:
            capturado["resultado"], capturado["texto"] = _rodar_testes(args.testes)

        rastreador.runfunc(_executar)
        resultado = capturado["resultado"]
        texto = capturado["texto"]
        cobertura = _cobertura(rastreador.results().counts, args.fonte)

    duracao = time.perf_counter() - inicio
    detalhes = resultado.detalhes
    falhados = [d for d in detalhes if d["status"] in ("falhou", "erro")]
    lentos = sorted(detalhes, key=lambda d: d["duracao_s"], reverse=True)[:5]

    status = "sucesso" if resultado.wasSuccessful() else "falha"
    log(texto[-4000:])
    log(
        f"testes: {len(detalhes)} executado(s), {len(falhados)} falha(s), "
        f"cobertura {cobertura['percentual']}%"
    )

    return emitir(
        status=status,
        resumo=(
            f"{len(detalhes) - len(falhados)}/{len(detalhes)} teste(s) passaram · "
            f"cobertura {cobertura['percentual']}%"
        ),
        metricas={
            "total": len(detalhes),
            "falhados": len(falhados),
            "pulados": sum(1 for d in detalhes if d["status"] == "pulado"),
            "duracao_s": round(duracao, 3),
            "cobertura_percentual": cobertura["percentual"],
            "cobertura_linhas": cobertura["linhas_totais"],
            "teste_mais_lento_s": lentos[0]["duracao_s"] if lentos else 0.0,
        },
        dados={
            "testes": detalhes,
            "falhados": falhados,
            "mais_lentos": lentos,
            "cobertura": cobertura,
        },
    )


if __name__ == "__main__":
    sys.exit(main())
