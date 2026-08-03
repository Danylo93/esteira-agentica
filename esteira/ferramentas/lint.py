"""Linter mínimo, sem dependências — o suficiente para o Guardian ter sinal.

Num projeto real este estágio chamaria ruff/eslint/golangci-lint. O que importa
para a esteira é o *formato* da evidência, não a ferramenta.

Uso: python -m esteira.ferramentas.lint [diretorio...] [--max-linha N]
"""

from __future__ import annotations

import argparse
import ast
import pathlib
import sys

from . import emitir, log

MAX_LINHA_PADRAO = 100


def _arquivos(alvos: list[str]) -> list[pathlib.Path]:
    encontrados: list[pathlib.Path] = []
    for alvo in alvos:
        p = pathlib.Path(alvo)
        if p.is_file() and p.suffix == ".py":
            encontrados.append(p)
        elif p.is_dir():
            encontrados.extend(sorted(p.rglob("*.py")))
    return [f for f in encontrados if "__pycache__" not in f.parts]


def _analisar(arquivo: pathlib.Path, max_linha: int) -> list[dict[str, object]]:
    problemas: list[dict[str, object]] = []
    texto = arquivo.read_text(encoding="utf-8", errors="replace")
    linhas = texto.splitlines()

    for numero, linha in enumerate(linhas, start=1):
        if len(linha) > max_linha:
            problemas.append(
                {
                    "arquivo": str(arquivo),
                    "linha": numero,
                    "codigo": "E501",
                    "severidade": "baixa",
                    "mensagem": f"linha com {len(linha)} caracteres (máx {max_linha})",
                }
            )
        marcador = next((m for m in ("TODO", "FIXME", "XXX", "HACK") if m in linha), None)
        if marcador:
            problemas.append(
                {
                    "arquivo": str(arquivo),
                    "linha": numero,
                    "codigo": "W0511",
                    "severidade": "info",
                    "mensagem": f"marcador {marcador} pendente no código",
                }
            )

    try:
        arvore = ast.parse(texto, filename=str(arquivo))
    except SyntaxError as exc:
        problemas.append(
            {
                "arquivo": str(arquivo),
                "linha": exc.lineno or 0,
                "codigo": "E999",
                "severidade": "alta",
                "mensagem": f"erro de sintaxe: {exc.msg}",
            }
        )
        return problemas

    for no in ast.walk(arvore):
        if isinstance(no, ast.ExceptHandler) and no.type is None:
            problemas.append(
                {
                    "arquivo": str(arquivo),
                    "linha": no.lineno,
                    "codigo": "E722",
                    "severidade": "media",
                    "mensagem": "`except:` nu engole qualquer erro, inclusive KeyboardInterrupt",
                }
            )
        if isinstance(no, ast.Call) and isinstance(no.func, ast.Name) and no.func.id == "print":
            problemas.append(
                {
                    "arquivo": str(arquivo),
                    "linha": no.lineno,
                    "codigo": "T201",
                    "severidade": "baixa",
                    "mensagem": "`print` em código de aplicação — use logging",
                }
            )
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fim = getattr(no, "end_lineno", no.lineno) or no.lineno
            tamanho = fim - no.lineno
            if tamanho > 50:
                problemas.append(
                    {
                        "arquivo": str(arquivo),
                        "linha": no.lineno,
                        "codigo": "C901",
                        "severidade": "media",
                        "mensagem": f"função `{no.name}` com {tamanho} linhas (máx 50)",
                    }
                )

    return problemas


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="linter mínimo da esteira")
    parser.add_argument("alvos", nargs="*", default=["app"])
    parser.add_argument("--max-linha", type=int, default=MAX_LINHA_PADRAO)
    parser.add_argument(
        "--falhar-em",
        default="alta",
        help="severidade mínima que reprova o estágio (padrão: alta)",
    )
    args = parser.parse_args(argv)

    ordem = {"info": 0, "baixa": 1, "media": 2, "alta": 3}
    limite = ordem.get(args.falhar_em, 3)

    arquivos = _arquivos(args.alvos or ["app"])
    problemas: list[dict[str, object]] = []
    for arquivo in arquivos:
        problemas.extend(_analisar(arquivo, args.max_linha))

    por_severidade = {chave: 0 for chave in ordem}
    for p in problemas:
        por_severidade[str(p["severidade"])] += 1

    graves = [p for p in problemas if ordem.get(str(p["severidade"]), 0) >= limite]
    status = "falha" if graves else "sucesso"

    log(f"lint: {len(arquivos)} arquivo(s), {len(problemas)} problema(s)")
    for p in problemas[:20]:
        log(f"  {p['arquivo']}:{p['linha']} [{p['codigo']}] {p['mensagem']}")
    if len(problemas) > 20:
        log(f"  ... e mais {len(problemas) - 20}")

    return emitir(
        status=status,
        resumo=f"{len(problemas)} problema(s) de lint em {len(arquivos)} arquivo(s)",
        metricas={
            "arquivos_analisados": len(arquivos),
            "problemas_total": len(problemas),
            "problemas_por_severidade": por_severidade,
            "problemas_graves": len(graves),
        },
        dados={"problemas": problemas},
    )


if __name__ == "__main__":
    sys.exit(main())
