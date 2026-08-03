"""Empacotamento do artefato — mede tempo e tamanho para o Guardian comparar.

Uso: python -m esteira.ferramentas.build [--fonte app] [--saida .esteira/artefatos]
"""

from __future__ import annotations

import argparse
import hashlib
import pathlib
import sys
import tarfile
import time

from . import emitir, log


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="build do artefato")
    parser.add_argument("--fonte", default="app")
    parser.add_argument("--saida", default=".esteira/artefatos")
    parser.add_argument("--nome", default="artefato")
    args = parser.parse_args(argv)

    fonte = pathlib.Path(args.fonte)
    if not fonte.exists():
        return emitir("falha", f"diretório de origem ausente: {fonte}")

    destino = pathlib.Path(args.saida)
    destino.mkdir(parents=True, exist_ok=True)
    artefato = destino / f"{args.nome}.tar.gz"

    inicio = time.perf_counter()
    with tarfile.open(artefato, "w:gz") as tar:
        for arquivo in sorted(fonte.rglob("*")):
            if "__pycache__" in arquivo.parts or not arquivo.is_file():
                continue
            tar.add(arquivo, arcname=str(arquivo))
    duracao = time.perf_counter() - inicio

    tamanho = artefato.stat().st_size
    digest = hashlib.sha256(artefato.read_bytes()).hexdigest()
    arquivos = sum(
        1
        for f in fonte.rglob("*")
        if f.is_file() and "__pycache__" not in f.parts
    )

    log(f"build: {artefato} ({tamanho} bytes, {arquivos} arquivo(s)) em {duracao:.2f}s")

    return emitir(
        status="sucesso",
        resumo=f"artefato {artefato.name} · {tamanho / 1024:.1f} KiB",
        metricas={
            "tamanho_bytes": tamanho,
            "arquivos": arquivos,
            "duracao_s": round(duracao, 3),
        },
        dados={"artefato": str(artefato), "sha256": digest},
    )


if __name__ == "__main__":
    sys.exit(main())
