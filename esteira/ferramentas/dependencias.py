"""Auditoria de dependências contra um catálogo local de vulnerabilidades.

O catálogo (`lab/base-vulns.json`) é fictício e vive no repositório de propósito:
o lab precisa ser determinístico e funcionar sem rede. Trocar por OSV/Snyk é
substituir `_carregar_catalogo`.

Uso: python -m esteira.ferramentas.dependencias [--manifesto requirements.txt]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

from . import emitir, log

CATALOGO_PADRAO = pathlib.Path(__file__).resolve().parents[2] / "lab" / "base-vulns.json"

LINHA_REQUISITO = re.compile(
    r"^\s*(?P<nome>[A-Za-z0-9._\-]+)\s*(?P<op>==|>=|<=|~=|>|<)?\s*(?P<versao>[0-9][0-9A-Za-z.\-]*)?"
)


def _versao_tupla(versao: str) -> tuple[int, ...]:
    partes: list[int] = []
    for pedaco in re.split(r"[.\-]", versao):
        if pedaco.isdigit():
            partes.append(int(pedaco))
        else:
            numero = re.match(r"(\d+)", pedaco)
            partes.append(int(numero.group(1)) if numero else 0)
            break
    return tuple(partes) or (0,)


def _menor_que(a: str, b: str) -> bool:
    va, vb = _versao_tupla(a), _versao_tupla(b)
    tamanho = max(len(va), len(vb))
    return va + (0,) * (tamanho - len(va)) < vb + (0,) * (tamanho - len(vb))


def _ler_manifesto(caminho: pathlib.Path) -> list[dict[str, str]]:
    pacotes: list[dict[str, str]] = []
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.split("#", 1)[0].strip()
        if not linha or linha.startswith("-"):
            continue
        m = LINHA_REQUISITO.match(linha)
        if not m or not m.group("nome"):
            continue
        pacotes.append(
            {
                "nome": m.group("nome").lower(),
                "versao": m.group("versao") or "",
                "operador": m.group("op") or "",
                "linha": linha,
            }
        )
    return pacotes


def _carregar_catalogo(caminho: pathlib.Path) -> dict[str, list[dict[str, str]]]:
    if not caminho.exists():
        return {}
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    catalogo: dict[str, list[dict[str, str]]] = {}
    for vuln in dados.get("vulnerabilidades", []):
        catalogo.setdefault(vuln["pacote"].lower(), []).append(vuln)
    return catalogo


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="auditoria de dependências")
    parser.add_argument("--manifesto", default="requirements.txt")
    parser.add_argument("--catalogo", default=str(CATALOGO_PADRAO))
    args = parser.parse_args(argv)

    manifesto = pathlib.Path(args.manifesto)
    if not manifesto.exists():
        log(f"manifesto ausente: {manifesto} — nada a auditar")
        return emitir(
            "sucesso",
            "sem manifesto de dependências",
            metricas={"pacotes": 0, "vulneraveis": 0, "vulns_criticas": 0},
        )

    pacotes = _ler_manifesto(manifesto)
    catalogo = _carregar_catalogo(pathlib.Path(args.catalogo))

    vulneraveis: list[dict[str, object]] = []
    sem_pin: list[str] = []

    for pacote in pacotes:
        if pacote["operador"] != "==" or not pacote["versao"]:
            sem_pin.append(pacote["nome"])
        for vuln in catalogo.get(pacote["nome"], []):
            versao_atual = pacote["versao"]
            if not versao_atual:
                continue
            afetada = _menor_que(versao_atual, vuln["corrigida_em"])
            if not afetada:
                continue
            vulneraveis.append(
                {
                    "pacote": pacote["nome"],
                    "versao_instalada": versao_atual,
                    "especificacao": pacote["linha"],
                    "corrigida_em": vuln["corrigida_em"],
                    "id": vuln["id"],
                    "severidade": vuln["severidade"],
                    "titulo": vuln["titulo"],
                    "cvss": vuln.get("cvss", 0.0),
                    "explorada_ativamente": vuln.get("explorada_ativamente", False),
                    "referencia": vuln.get("referencia", ""),
                }
            )

    criticas = [v for v in vulneraveis if v["severidade"] in ("critica", "alta")]
    status = "falha" if criticas else "sucesso"

    log(f"dependências: {len(pacotes)} pacote(s), {len(vulneraveis)} vulnerável(is)")
    for v in vulneraveis:
        log(f"  {v['pacote']}=={v['versao_instalada']} → {v['id']} ({v['severidade']})")

    return emitir(
        status=status,
        resumo=f"{len(vulneraveis)} dependência(s) vulnerável(is) de {len(pacotes)}",
        metricas={
            "pacotes": len(pacotes),
            "vulneraveis": len(vulneraveis),
            "vulns_criticas": len(criticas),
            "sem_pin": len(sem_pin),
        },
        dados={"vulnerabilidades": vulneraveis, "sem_pin": sem_pin, "pacotes": pacotes},
    )


if __name__ == "__main__":
    sys.exit(main())
