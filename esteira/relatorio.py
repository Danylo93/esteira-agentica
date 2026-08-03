"""Relatórios do Guardian: terminal, Markdown e HTML autocontido."""

from __future__ import annotations

import html
import os
import pathlib
import sys

from .modelo import Achado, Execucao, Severidade, StatusEstagio, Veredito

# --------------------------------------------------------------------- cores

_CORES = {
    "reset": "\033[0m",
    "negrito": "\033[1m",
    "fraco": "\033[2m",
    "vermelho": "\033[31m",
    "vermelho_forte": "\033[91m",
    "amarelo": "\033[33m",
    "verde": "\033[32m",
    "azul": "\033[34m",
    "ciano": "\033[36m",
    "magenta": "\033[35m",
}

COR_SEVERIDADE = {
    Severidade.BLOQUEANTE: "vermelho_forte",
    Severidade.ALTA: "vermelho",
    Severidade.MEDIA: "amarelo",
    Severidade.BAIXA: "ciano",
    Severidade.INFO: "fraco",
}

ICONE_SEVERIDADE = {
    Severidade.BLOQUEANTE: "⛔",
    Severidade.ALTA: "🔴",
    Severidade.MEDIA: "🟠",
    Severidade.BAIXA: "🔵",
    Severidade.INFO: "⚪",
}

ICONE_STATUS = {
    StatusEstagio.SUCESSO: "✅",
    StatusEstagio.FALHA: "❌",
    StatusEstagio.ERRO: "💥",
    StatusEstagio.PULADO: "⏭️",
}

ICONE_VEREDITO = {
    Veredito.APROVADO: "✅",
    Veredito.APROVADO_COM_RESSALVAS: "⚠️",
    Veredito.BLOQUEADO: "⛔",
}

ROTULO_VEREDITO = {
    Veredito.APROVADO: "APROVADO",
    Veredito.APROVADO_COM_RESSALVAS: "APROVADO COM RESSALVAS",
    Veredito.BLOQUEADO: "BLOQUEADO PELO GUARDIAN",
}


def _usar_cor() -> bool:
    forcar = os.environ.get("FORCE_COLOR", "")
    if forcar and forcar != "0":
        return True
    if os.environ.get("NO_COLOR") or forcar == "0":
        return False
    return sys.stdout.isatty()


def c(texto: str, *estilos: str) -> str:
    if not _usar_cor():
        return texto
    prefixo = "".join(_CORES.get(e, "") for e in estilos)
    return f"{prefixo}{texto}{_CORES['reset']}" if prefixo else texto


# ------------------------------------------------------------------ terminal


def terminal(execucao: Execucao, detalhado: bool = False) -> str:
    largura = 78
    linhas: list[str] = []

    linhas.append(c("═" * largura, "fraco"))
    linhas.append(c("  DEVOPS GUARDIAN", "negrito", "magenta") + c("  ·  relatório da esteira", "fraco"))
    linhas.append(c("═" * largura, "fraco"))
    linhas.append(
        f"  projeto {c(execucao.projeto, 'negrito')}   esteira {execucao.esteira}"
        f"   template v{execucao.versao_template}"
    )
    contexto = f"  ref {execucao.ref}   commit {execucao.commit[:8]}   duração {execucao.duracao_s:.1f}s"
    if execucao.cenario:
        contexto += f"\n  cenário {c(execucao.cenario, 'ciano')}"
    linhas.append(contexto)
    linhas.append("")

    # -- estágios
    linhas.append(c("  ESTÁGIOS", "negrito"))
    for estagio in execucao.estagios:
        icone = ICONE_STATUS.get(estagio.status, "•")
        marca = "" if estagio.bloqueante else c(" (não bloqueante)", "fraco")
        nome = estagio.nome.ljust(14)
        tempo = c(f"{estagio.duracao_s:6.2f}s", "fraco")
        linhas.append(f"   {icone} {nome} {tempo}  {estagio.resumo}{marca}")
    linhas.append("")

    # -- achados
    ativos = execucao.achados_ativos
    suprimidos = [a for a in execucao.achados if not a.ativo]

    if ativos:
        linhas.append(c(f"  ACHADOS ({len(ativos)})", "negrito"))
        linhas.append("")
        for indice, achado in enumerate(ativos, start=1):
            cor = COR_SEVERIDADE[achado.severidade]
            icone = ICONE_SEVERIDADE[achado.severidade]
            etiqueta = c(f"[{achado.severidade.rotulo.upper()}]", cor, "negrito")
            linhas.append(f"   {icone} {etiqueta} {c(achado.titulo, 'negrito')}")
            linhas.append(c(f"      regra: {achado.regra}", "fraco")
                          + (c(f"   estágio: {achado.estagio}", "fraco") if achado.estagio else ""))
            if achado.detalhe:
                for linha in achado.detalhe.splitlines():
                    linhas.append(f"      {linha}")
            if achado.sugestao:
                linhas.append(c("      → ", "verde") + achado.sugestao)
            if achado.referencia and detalhado:
                linhas.append(c(f"      ref: {achado.referencia}", "fraco"))
            if indice < len(ativos):
                linhas.append("")
    else:
        linhas.append(c("  ACHADOS", "negrito"))
        linhas.append(c("   Nenhum problema encontrado.", "verde"))

    if suprimidos:
        linhas.append("")
        linhas.append(c(f"  SUPRIMIDOS POR WAIVER ({len(suprimidos)})", "fraco"))
        for achado in suprimidos:
            linhas.append(c(f"   · {achado.titulo} — {achado.suprimido_por}", "fraco"))

    # -- plano
    if execucao.plano_acao:
        linhas.append("")
        linhas.append(c("  PLANO DE AÇÃO", "negrito"))
        for indice, passo in enumerate(execucao.plano_acao, start=1):
            linhas.append(f"   {indice}. {passo}")

    # -- veredito
    linhas.append("")
    linhas.append(c("─" * largura, "fraco"))
    cor_veredito = {
        Veredito.APROVADO: "verde",
        Veredito.APROVADO_COM_RESSALVAS: "amarelo",
        Veredito.BLOQUEADO: "vermelho_forte",
    }[execucao.veredito]
    linhas.append(
        f"  {ICONE_VEREDITO[execucao.veredito]} "
        + c(ROTULO_VEREDITO[execucao.veredito], cor_veredito, "negrito")
    )
    if execucao.resumo_guardian:
        for linha in execucao.resumo_guardian.splitlines():
            linhas.append(f"  {linha}")
    contagem = execucao.contagem_por_severidade()
    resumo_contagem = "  ".join(
        c(f"{rotulo}: {qtd}", COR_SEVERIDADE[Severidade.de_texto(rotulo)])
        for rotulo, qtd in contagem.items()
        if qtd
    )
    if resumo_contagem:
        linhas.append(f"  {resumo_contagem}")
    linhas.append(c("═" * largura, "fraco"))

    return "\n".join(linhas)


# ------------------------------------------------------------------ markdown


def markdown(execucao: Execucao) -> str:
    partes: list[str] = []
    partes.append(
        f"## {ICONE_VEREDITO[execucao.veredito]} DevOps Guardian — "
        f"{ROTULO_VEREDITO[execucao.veredito]}"
    )
    partes.append("")
    partes.append(
        f"**{execucao.projeto}** · esteira `{execucao.esteira}` · template `v{execucao.versao_template}` "
        f"· commit `{execucao.commit[:8]}` · {execucao.duracao_s:.1f}s"
    )
    if execucao.cenario:
        partes.append(f"> cenário do lab: `{execucao.cenario}`")
    partes.append("")

    if execucao.resumo_guardian:
        partes.append(f"> {execucao.resumo_guardian.replace(chr(10), chr(10) + '> ')}")
        partes.append("")

    partes.append("### Estágios")
    partes.append("")
    partes.append("| | Estágio | Duração | Resultado |")
    partes.append("|---|---|---:|---|")
    for estagio in execucao.estagios:
        icone = ICONE_STATUS.get(estagio.status, "•")
        nome = estagio.nome + ("" if estagio.bloqueante else " *(não bloqueante)*")
        partes.append(f"| {icone} | {nome} | {estagio.duracao_s:.2f}s | {estagio.resumo} |")
    partes.append("")

    ativos = execucao.achados_ativos
    partes.append(f"### Achados ({len(ativos)})")
    partes.append("")
    if not ativos:
        partes.append("Nenhum problema encontrado.")
    for achado in ativos:
        icone = ICONE_SEVERIDADE[achado.severidade]
        partes.append(
            f"<details><summary>{icone} <strong>[{achado.severidade.rotulo.upper()}]</strong> "
            f"{html.escape(achado.titulo)}</summary>"
        )
        partes.append("")
        partes.append(f"`regra: {achado.regra}`" + (f" · `estágio: {achado.estagio}`" if achado.estagio else ""))
        partes.append("")
        if achado.detalhe:
            partes.append("```")
            partes.append(achado.detalhe)
            partes.append("```")
        if achado.sugestao:
            partes.append(f"**Como resolver:** {achado.sugestao}")
        if achado.referencia:
            partes.append(f"[Referência]({achado.referencia})")
        partes.append("")
        partes.append("</details>")
        partes.append("")

    if execucao.plano_acao:
        partes.append("### Plano de ação")
        partes.append("")
        for indice, passo in enumerate(execucao.plano_acao, start=1):
            partes.append(f"{indice}. {passo}")
        partes.append("")

    suprimidos = [a for a in execucao.achados if not a.ativo]
    if suprimidos:
        partes.append(f"<sub>{len(suprimidos)} achado(s) suprimido(s) por waiver: "
                      + ", ".join(f"`{a.regra}`" for a in suprimidos) + "</sub>")
        partes.append("")

    return "\n".join(partes)


# ---------------------------------------------------------------------- html

_CSS = """
:root{--bg:#f7f7f8;--card:#fff;--txt:#1a1a1c;--fraco:#63636b;--linha:#e4e4e8;
--bloq:#c1121f;--alta:#e5484d;--media:#e08c00;--baixa:#0b7fd4;--info:#8a8a92;
--ok:#1a7f52;--acento:#6b47c9}
@media (prefers-color-scheme:dark){:root{--bg:#131316;--card:#1c1c21;--txt:#ececf0;
--fraco:#9b9ba4;--linha:#2c2c33;--bloq:#ff6369;--alta:#ff8085;--media:#ffb224;
--baixa:#52a9ff;--info:#8a8a92;--ok:#3dd68c;--acento:#a78bfa}}
:root[data-theme=dark]{--bg:#131316;--card:#1c1c21;--txt:#ececf0;--fraco:#9b9ba4;
--linha:#2c2c33;--bloq:#ff6369;--alta:#ff8085;--media:#ffb224;--baixa:#52a9ff;
--info:#8a8a92;--ok:#3dd68c;--acento:#a78bfa}
:root[data-theme=light]{--bg:#f7f7f8;--card:#fff;--txt:#1a1a1c;--fraco:#63636b;
--linha:#e4e4e8;--bloq:#c1121f;--alta:#e5484d;--media:#e08c00;--baixa:#0b7fd4;
--info:#8a8a92;--ok:#1a7f52;--acento:#6b47c9}
*{box-sizing:border-box}
body{margin:0;padding:2rem 1rem 4rem;background:var(--bg);color:var(--txt);
font:15px/1.6 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}
.wrap{max-width:940px;margin:0 auto}
h1{font-size:1.5rem;margin:0 0 .25rem;letter-spacing:-.02em}
h2{font-size:1.05rem;margin:2.2rem 0 .8rem;letter-spacing:-.01em}
.sub{color:var(--fraco);font-size:.86rem;margin-bottom:1.5rem}
.sub code{background:var(--linha);padding:.1rem .35rem;border-radius:4px}
.veredito{border-radius:12px;padding:1.1rem 1.3rem;margin-bottom:1.6rem;
border:1px solid var(--linha);background:var(--card);border-left:5px solid var(--cor)}
.veredito .t{font-weight:650;font-size:1.05rem;color:var(--cor)}
.veredito p{margin:.5rem 0 0;color:var(--fraco);white-space:pre-wrap}
.pills{display:flex;flex-wrap:wrap;gap:.4rem;margin-top:.85rem}
.pill{font-size:.75rem;padding:.16rem .55rem;border-radius:999px;
border:1px solid currentColor;font-weight:600}
table{width:100%;border-collapse:collapse;background:var(--card);
border:1px solid var(--linha);border-radius:10px;overflow:hidden;font-size:.9rem}
.tabela-wrap{overflow-x:auto}
th,td{text-align:left;padding:.55rem .75rem;border-bottom:1px solid var(--linha)}
th{font-size:.74rem;text-transform:uppercase;letter-spacing:.06em;color:var(--fraco);font-weight:600}
tr:last-child td{border-bottom:none}
td.num{text-align:right;font-variant-numeric:tabular-nums;color:var(--fraco)}
.achado{background:var(--card);border:1px solid var(--linha);border-left:4px solid var(--cor);
border-radius:10px;padding:.9rem 1.1rem;margin-bottom:.7rem}
.achado.suprimido{opacity:.55;border-left-style:dashed}
.achado h3{margin:0;font-size:.97rem;font-weight:620;display:flex;gap:.5rem;align-items:baseline}
.sev{color:var(--cor);font-size:.7rem;font-weight:700;letter-spacing:.06em;
text-transform:uppercase;white-space:nowrap}
.meta{color:var(--fraco);font-size:.76rem;margin:.3rem 0 .55rem;font-family:ui-monospace,monospace}
.det{white-space:pre-wrap;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;
font-size:.8rem;background:var(--bg);border:1px solid var(--linha);border-radius:7px;
padding:.6rem .75rem;overflow-x:auto;margin:0 0 .55rem}
.sug{font-size:.87rem;border-left:3px solid var(--ok);padding-left:.7rem;color:var(--txt)}
.sug b{color:var(--ok)}
ol.plano{padding-left:1.3rem;margin:0}
ol.plano li{margin-bottom:.4rem;background:var(--card);padding:.5rem .7rem;
border:1px solid var(--linha);border-radius:8px}
.vazio{background:var(--card);border:1px solid var(--linha);border-radius:10px;
padding:1.4rem;text-align:center;color:var(--ok);font-weight:600}
footer{margin-top:3rem;color:var(--fraco);font-size:.76rem;text-align:center}
"""

_COR_HTML = {
    Severidade.BLOQUEANTE: "var(--bloq)",
    Severidade.ALTA: "var(--alta)",
    Severidade.MEDIA: "var(--media)",
    Severidade.BAIXA: "var(--baixa)",
    Severidade.INFO: "var(--info)",
}


def _achado_html(achado: Achado) -> str:
    cor = _COR_HTML[achado.severidade]
    classe = "achado suprimido" if not achado.ativo else "achado"
    partes = [
        f'<div class="{classe}" style="--cor:{cor}">',
        f'<h3><span class="sev">{ICONE_SEVERIDADE[achado.severidade]} '
        f'{achado.severidade.rotulo}</span>{html.escape(achado.titulo)}</h3>',
        f'<div class="meta">regra: {html.escape(achado.regra)}'
        + (f" · estágio: {html.escape(achado.estagio)}" if achado.estagio else "")
        + (f" · dono: {html.escape(achado.dono)}" if achado.dono else "")
        + "</div>",
    ]
    if achado.detalhe:
        partes.append(f'<pre class="det">{html.escape(achado.detalhe)}</pre>')
    if achado.sugestao:
        partes.append(
            f'<p class="sug"><b>Como resolver:</b> {html.escape(achado.sugestao)}</p>'
        )
    if achado.referencia:
        ref = html.escape(achado.referencia)
        partes.append(f'<p class="meta"><a href="{ref}">{ref}</a></p>')
    if not achado.ativo:
        partes.append(f'<p class="meta">suprimido: {html.escape(achado.suprimido_por)}</p>')
    partes.append("</div>")
    return "\n".join(partes)


def html_relatorio(execucao: Execucao) -> str:
    cor_veredito = {
        Veredito.APROVADO: "var(--ok)",
        Veredito.APROVADO_COM_RESSALVAS: "var(--media)",
        Veredito.BLOQUEADO: "var(--bloq)",
    }[execucao.veredito]

    linhas_estagios = "\n".join(
        "<tr>"
        f"<td>{ICONE_STATUS.get(e.status, '•')}</td>"
        f"<td><strong>{html.escape(e.nome)}</strong>"
        + ("" if e.bloqueante else ' <span class="meta">não bloqueante</span>')
        + "</td>"
        f'<td class="num">{e.duracao_s:.2f}s</td>'
        f"<td>{html.escape(e.resumo)}</td>"
        "</tr>"
        for e in execucao.estagios
    )

    contagem = execucao.contagem_por_severidade()
    pills = "\n".join(
        f'<span class="pill" style="color:{_COR_HTML[Severidade.de_texto(rotulo)]}">'
        f"{qtd} {rotulo}</span>"
        for rotulo, qtd in contagem.items()
        if qtd
    )

    ativos = execucao.achados_ativos
    suprimidos = [a for a in execucao.achados if not a.ativo]
    corpo_achados = (
        "\n".join(_achado_html(a) for a in ativos)
        if ativos
        else '<div class="vazio">Nenhum problema encontrado nesta execução.</div>'
    )

    bloco_plano = ""
    if execucao.plano_acao:
        itens = "\n".join(f"<li>{html.escape(p)}</li>" for p in execucao.plano_acao)
        bloco_plano = f"<h2>Plano de ação</h2>\n<ol class='plano'>{itens}</ol>"

    bloco_suprimidos = ""
    if suprimidos:
        bloco_suprimidos = (
            f"<h2>Suprimidos por waiver ({len(suprimidos)})</h2>\n"
            + "\n".join(_achado_html(a) for a in suprimidos)
        )

    cenario = (
        f" · cenário <code>{html.escape(execucao.cenario)}</code>" if execucao.cenario else ""
    )

    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Guardian · {html.escape(execucao.projeto)}</title>
<style>{_CSS}</style></head><body><div class="wrap">
<h1>🛡️ DevOps Guardian</h1>
<p class="sub"><strong>{html.escape(execucao.projeto)}</strong> · esteira
<code>{html.escape(execucao.esteira)}</code> · template
<code>v{html.escape(execucao.versao_template)}</code> · commit
<code>{html.escape(execucao.commit[:8])}</code> · {execucao.duracao_s:.1f}s ·
{html.escape(execucao.iniciado_em)}{cenario}</p>

<div class="veredito" style="--cor:{cor_veredito}">
<div class="t">{ICONE_VEREDITO[execucao.veredito]} {ROTULO_VEREDITO[execucao.veredito]}</div>
<p>{html.escape(execucao.resumo_guardian)}</p>
<div class="pills">{pills}</div>
</div>

<h2>Estágios</h2>
<div class="tabela-wrap"><table>
<thead><tr><th></th><th>Estágio</th><th>Duração</th><th>Resultado</th></tr></thead>
<tbody>{linhas_estagios}</tbody></table></div>

<h2>Achados ({len(ativos)})</h2>
{corpo_achados}

{bloco_plano}
{bloco_suprimidos}

<footer>Gerado pelo DevOps Guardian · template de esteira v{html.escape(execucao.versao_template)}</footer>
</div></body></html>"""


# ------------------------------------------------------------------ escrita


def escrever(execucao: Execucao, destino: pathlib.Path) -> dict[str, pathlib.Path]:
    """Grava os três formatos e devolve os caminhos."""
    destino.mkdir(parents=True, exist_ok=True)
    caminhos = {
        "json": destino / "execucao.json",
        "markdown": destino / "guardian.md",
        "html": destino / "guardian.html",
    }
    execucao.salvar(caminhos["json"])
    caminhos["markdown"].write_text(markdown(execucao), encoding="utf-8")
    caminhos["html"].write_text(html_relatorio(execucao), encoding="utf-8")
    return caminhos
