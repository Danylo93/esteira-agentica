"""Scanner de segredos por padrão + entropia.

Deliberadamente simples e auditável: cada detector tem nome, regex e confiança.
Num contexto real isto seria gitleaks/trufflehog — o contrato de evidência é o
mesmo.

Uso: python -m esteira.ferramentas.segredos [diretorio...]
"""

from __future__ import annotations

import argparse
import math
import pathlib
import re
import sys

from . import emitir, log

# (nome, regex, confiança, severidade)
DETECTORES: list[tuple[str, re.Pattern[str], str, str]] = [
    (
        "aws_access_key_id",
        re.compile(r"\b((?:AKIA|ASIA)[0-9A-Z]{16})\b"),
        "alta",
        "bloqueante",
    ),
    (
        "aws_secret_access_key",
        re.compile(r"(?i)aws.{0,20}?(?:secret|key).{0,5}[:=]\s*['\"]([A-Za-z0-9/+=]{40})['\"]"),
        "alta",
        "bloqueante",
    ),
    (
        "chave_privada",
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----"),
        "alta",
        "bloqueante",
    ),
    (
        "token_github",
        re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{36,255})\b"),
        "alta",
        "bloqueante",
    ),
    (
        "token_slack",
        re.compile(r"\b(xox[abposr]-[A-Za-z0-9-]{10,})\b"),
        "alta",
        "alta",
    ),
    (
        "chave_anthropic",
        re.compile(r"\b(sk-ant-[A-Za-z0-9_\-]{20,})\b"),
        "alta",
        "bloqueante",
    ),
    (
        "url_com_credencial",
        re.compile(r"\b[a-z][a-z0-9+.\-]*://[^\s:/@]+:([^\s@/]{4,})@"),
        "media",
        "alta",
    ),
    (
        "senha_hardcoded",
        re.compile(r"(?i)\b(?:password|senha|passwd|pwd)\s*[:=]\s*['\"]([^'\"\s]{6,})['\"]"),
        "media",
        "alta",
    ),
    (
        "jwt",
        re.compile(r"\b(eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})\b"),
        "media",
        "alta",
    ),
]

PLACEHOLDERS = re.compile(
    r"(?i)(exemplo|example|placeholder|changeme|troque|dummy|xxx+|<[^>]+>|\$\{[^}]+\}|"
    r"os\.environ|getenv|secrets?\.|redacted|fake)"
)

EXTENSOES_IGNORADAS = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip", ".tar", ".gz", ".ico"}
DIRS_IGNORADOS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".esteira", "dist"}


def _entropia(texto: str) -> float:
    """Entropia de Shannon — separa segredo real de string comum."""
    if not texto:
        return 0.0
    frequencias = {c: texto.count(c) for c in set(texto)}
    total = len(texto)
    return -sum((f / total) * math.log2(f / total) for f in frequencias.values())


def _mascarar(valor: str) -> str:
    if len(valor) <= 8:
        return "*" * len(valor)
    return f"{valor[:4]}{'*' * (len(valor) - 8)}{valor[-4:]}"


def _arquivos(alvos: list[str]) -> list[pathlib.Path]:
    encontrados: list[pathlib.Path] = []
    for alvo in alvos:
        p = pathlib.Path(alvo)
        if p.is_file():
            encontrados.append(p)
            continue
        for arquivo in sorted(p.rglob("*")):
            if not arquivo.is_file():
                continue
            if DIRS_IGNORADOS & set(arquivo.parts):
                continue
            if arquivo.suffix.lower() in EXTENSOES_IGNORADAS:
                continue
            encontrados.append(arquivo)
    return encontrados


def _escanear(arquivo: pathlib.Path) -> list[dict[str, object]]:
    try:
        texto = arquivo.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []

    achados: list[dict[str, object]] = []
    for numero, linha in enumerate(texto.splitlines(), start=1):
        if len(linha) > 4000:
            continue
        for nome, padrao, confianca, severidade in DETECTORES:
            correspondencia = padrao.search(linha)
            if not correspondencia:
                continue
            valor = (
                correspondencia.group(1)
                if correspondencia.groups()
                else correspondencia.group(0)
            )
            if PLACEHOLDERS.search(linha):
                continue  # provável exemplo/documentação
            achados.append(
                {
                    "detector": nome,
                    "arquivo": str(arquivo),
                    "linha": numero,
                    "confianca": confianca,
                    "severidade": severidade,
                    "valor_mascarado": _mascarar(valor),
                    "entropia": round(_entropia(valor), 2),
                    "trecho": linha.strip()[:120],
                }
            )
            break  # um achado por linha basta
    return achados


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="scanner de segredos da esteira")
    parser.add_argument("alvos", nargs="*", default=["."])
    args = parser.parse_args(argv)

    arquivos = _arquivos(args.alvos or ["."])
    achados: list[dict[str, object]] = []
    for arquivo in arquivos:
        achados.extend(_escanear(arquivo))

    bloqueantes = [a for a in achados if a["severidade"] == "bloqueante"]
    status = "falha" if achados else "sucesso"

    log(f"segredos: {len(arquivos)} arquivo(s) varrido(s), {len(achados)} achado(s)")
    for a in achados:
        log(f"  {a['arquivo']}:{a['linha']} [{a['detector']}] {a['valor_mascarado']}")

    return emitir(
        status=status,
        resumo=f"{len(achados)} possível(is) segredo(s) exposto(s)",
        metricas={
            "arquivos_varridos": len(arquivos),
            "segredos_total": len(achados),
            "segredos_bloqueantes": len(bloqueantes),
        },
        dados={"segredos": achados},
    )


if __name__ == "__main__":
    sys.exit(main())
