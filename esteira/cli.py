"""CLI da esteira agêntica.

    esteira lab listar                 lista os cenários do laboratório
    esteira lab rodar 03               roda um cenário e mostra o Guardian
    esteira lab todos                  roda todos os cenários (matriz)
    esteira executar                   roda a esteira no diretório atual (modo CI)
    esteira guardian --execucao X.json reanalisa uma execução já gravada
    esteira regras                     lista as regras do Guardian
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys
import typing as t

from . import lab, relatorio
from .config import Config, ConfigGuardian
from .guardian import Guardian
from .guardian import regras as catalogo
from .modelo import Execucao, ResultadoEstagio, Veredito
from .runner import Runner

CODIGO_BLOQUEADO = 2


# --------------------------------------------------------------------- util


def _git(*args: str) -> str:
    try:
        saida = subprocess.run(
            ["git", *args], capture_output=True, text=True, timeout=5, check=False
        )
        # Repositório sem commits devolve "HEAD" com código != 0 — não serve.
        return saida.stdout.strip() if saida.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _contexto_git() -> dict[str, str]:
    return {
        "ref": os.environ.get("GITHUB_REF_NAME") or _git("rev-parse", "--abbrev-ref", "HEAD") or "local",
        "commit": os.environ.get("GITHUB_SHA") or _git("rev-parse", "HEAD") or "0000000",
        "autor": os.environ.get("GITHUB_ACTOR") or _git("config", "user.name") or "local",
    }


def _linha_progresso(spec: dict[str, t.Any]) -> None:
    nome = str(spec.get("nome", "?"))
    print(relatorio.c(f"  ▶ {nome} …", "fraco"), flush=True)


def _linha_resultado(resultado: ResultadoEstagio) -> None:
    icone = relatorio.ICONE_STATUS.get(resultado.status, "•")
    print(
        f"  {icone} {resultado.nome.ljust(14)} "
        + relatorio.c(f"{resultado.duracao_s:6.2f}s", "fraco")
        + f"  {resultado.resumo}",
        flush=True,
    )


def _publicar_no_github(execucao: Execucao, caminhos: dict[str, pathlib.Path]) -> None:
    """Escreve o resumo no job summary do Actions, quando disponível."""
    resumo = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumo:
        with open(resumo, "a", encoding="utf-8") as arquivo:
            arquivo.write(relatorio.markdown(execucao) + "\n")

    saida = os.environ.get("GITHUB_OUTPUT")
    if saida:
        with open(saida, "a", encoding="utf-8") as arquivo:
            arquivo.write(f"veredito={execucao.veredito.value}\n")
            arquivo.write(f"achados={len(execucao.achados_ativos)}\n")
            arquivo.write(f"severidade_maxima={execucao.severidade_maxima.rotulo}\n")
            arquivo.write(f"relatorio_html={caminhos['html']}\n")


def _executar_esteira(
    config: Config,
    cfg_guardian: ConfigGuardian,
    diretorio: pathlib.Path,
    cenario_id: str = "",
    usar_historico: bool = True,
    com_llm: bool = False,
    silencioso: bool = False,
    linha_de_base: str = "",
) -> Execucao:
    contexto = _contexto_git()
    execucao = Execucao(
        projeto=config.nome,
        esteira=str(config.get("template.nome", "template")),
        versao_template=config.versao_template,
        cenario=cenario_id,
        **contexto,
    )

    runner = Runner(
        config,
        diretorio,
        ao_iniciar=None if silencioso else _linha_progresso,
        ao_terminar=None if silencioso else _linha_resultado,
    )
    runner.executar(execucao)

    historico = (
        lab.carregar_historico(execucao.esteira, linha_de_base or cenario_id, limite=10)
        if usar_historico
        else []
    )
    guardian = Guardian(cfg_guardian, historico=historico, diretorio=diretorio)
    guardian.analisar(execucao)

    if com_llm:
        ok, mensagem = guardian.enriquecer_com_llm(execucao)
        if not silencioso:
            cor = "verde" if ok else "amarelo"
            prefixo = "🤖 síntese do Claude" if ok else "🤖 síntese indisponível"
            print(relatorio.c(f"  {prefixo}: {mensagem}", cor), flush=True)

    if usar_historico:
        lab.salvar_historico(execucao)

    return execucao


def _codigo_saida(execucao: Execucao) -> int:
    return CODIGO_BLOQUEADO if execucao.veredito is Veredito.BLOQUEADO else 0


# ------------------------------------------------------------------ comandos


def cmd_lab_listar(args: argparse.Namespace) -> int:
    cenarios = lab.listar_cenarios()
    if not cenarios:
        print("Nenhum cenário em lab/cenarios/.")
        return 1

    print(relatorio.c("\n  CENÁRIOS DO LABORATÓRIO\n", "negrito"))
    for cenario in cenarios:
        print(f"  {relatorio.c(cenario.id.ljust(26), 'ciano')} {cenario.nome}")
        if cenario.descricao:
            print(f"  {' ' * 26} {relatorio.c(cenario.descricao.strip(), 'fraco')}")
        if cenario.esperado:
            primeira = cenario.esperado.strip().splitlines()[0]
            print(f"  {' ' * 26} {relatorio.c('espera-se: ' + primeira, 'fraco')}")
        if cenario.repeticoes > 1:
            print(f"  {' ' * 26} {relatorio.c(f'roda {cenario.repeticoes}x (precisa de histórico)', 'fraco')}")
        print()
    print(relatorio.c("  Rode um deles:  make lab CENARIO=<id>\n", "fraco"))
    return 0


def cmd_lab_rodar(args: argparse.Namespace) -> int:
    cenario = lab.encontrar_cenario(args.cenario)
    repeticoes = args.repeticoes or cenario.repeticoes

    print(relatorio.c(f"\n  🧪 {cenario.nome}", "negrito", "magenta"))
    if cenario.descricao:
        print(f"     {relatorio.c(cenario.descricao.strip(), 'fraco')}")

    if args.limpar_historico:
        lab.limpar_historico(
            str(lab.config_do_cenario(cenario).get("template.nome", "template")), cenario.id
        )

    execucao: Execucao | None = None
    for volta in range(1, repeticoes + 1):
        if repeticoes > 1:
            print(relatorio.c(f"\n  execução {volta}/{repeticoes}", "fraco"))

        diretorio, mudancas = lab.preparar_workspace(cenario)
        if volta == 1 and mudancas:
            for mudanca in mudancas:
                print(relatorio.c(f"     · {mudanca}", "fraco"))
            print()

        execucao = _executar_esteira(
            config=lab.config_do_cenario(cenario),
            cfg_guardian=lab.guardian_do_cenario(cenario),
            diretorio=diretorio,
            cenario_id=cenario.id,
            usar_historico=not args.sem_historico,
            com_llm=args.llm,
            silencioso=(repeticoes > 1 and volta < repeticoes),
            linha_de_base=cenario.linha_de_base,
        )

    assert execucao is not None
    print()
    print(relatorio.terminal(execucao, detalhado=args.detalhado))

    destino = lab.DIR_RELATORIOS / cenario.id
    caminhos = relatorio.escrever(execucao, destino)
    print(relatorio.c(f"\n  relatório html: {caminhos['html']}", "fraco"))
    if cenario.esperado:
        print(relatorio.c(f"  esperado neste cenário: {cenario.esperado.strip()}", "fraco"))
    print()

    return _codigo_saida(execucao) if args.gate else 0


def cmd_lab_todos(args: argparse.Namespace) -> int:
    cenarios = lab.listar_cenarios()
    if not cenarios:
        print("Nenhum cenário encontrado.")
        return 1

    resultados: list[tuple[lab.Cenario, Execucao]] = []
    for cenario in cenarios:
        print(relatorio.c(f"\n  🧪 {cenario.id} — {cenario.nome}", "negrito"))
        execucao: Execucao | None = None
        for volta in range(cenario.repeticoes):
            diretorio, _ = lab.preparar_workspace(cenario)
            execucao = _executar_esteira(
                config=lab.config_do_cenario(cenario),
                cfg_guardian=lab.guardian_do_cenario(cenario),
                diretorio=diretorio,
                cenario_id=cenario.id,
                usar_historico=True,
                com_llm=False,
                silencioso=volta < cenario.repeticoes - 1,
                linha_de_base=cenario.linha_de_base,
            )
        assert execucao is not None
        relatorio.escrever(execucao, lab.DIR_RELATORIOS / cenario.id)
        resultados.append((cenario, execucao))

    print(relatorio.c("\n\n  MATRIZ DE CENÁRIOS\n", "negrito"))
    cabecalho = f"  {'cenário'.ljust(26)} {'veredito'.ljust(24)} achados"
    print(relatorio.c(cabecalho, "fraco"))
    print(relatorio.c("  " + "─" * 68, "fraco"))
    for cenario, execucao in resultados:
        cor = {
            Veredito.APROVADO: "verde",
            Veredito.APROVADO_COM_RESSALVAS: "amarelo",
            Veredito.BLOQUEADO: "vermelho_forte",
        }[execucao.veredito]
        icone = relatorio.ICONE_VEREDITO[execucao.veredito]
        veredito = relatorio.ROTULO_VEREDITO[execucao.veredito]
        contagem = execucao.contagem_por_severidade()
        detalhe = " ".join(f"{r[:4]}:{q}" for r, q in contagem.items() if q) or "—"
        print(
            f"  {cenario.id.ljust(26)} {icone} "
            + relatorio.c(veredito.ljust(22), cor)
            + f" {detalhe}"
        )
    print(relatorio.c(f"\n  relatórios em {lab.DIR_RELATORIOS}\n", "fraco"))
    return 0


def cmd_executar(args: argparse.Namespace) -> int:
    """Modo CI: roda a esteira no diretório atual."""
    config = Config.carregar(args.config)
    cfg_guardian = ConfigGuardian.carregar(args.guardian_config)
    diretorio = pathlib.Path(args.dir).resolve()

    print(relatorio.c(f"\n  esteira `{config.get('template.nome')}` em {diretorio}\n", "fraco"))
    execucao = _executar_esteira(
        config=config,
        cfg_guardian=cfg_guardian,
        diretorio=diretorio,
        usar_historico=not args.sem_historico,
        com_llm=args.llm,
    )

    print()
    print(relatorio.terminal(execucao, detalhado=args.detalhado))

    caminhos = relatorio.escrever(execucao, pathlib.Path(args.saida))
    print(relatorio.c(f"\n  relatórios: {pathlib.Path(args.saida)}\n", "fraco"))
    _publicar_no_github(execucao, caminhos)

    return _codigo_saida(execucao) if args.gate else 0


def cmd_guardian(args: argparse.Namespace) -> int:
    """Reanalisa uma execução gravada — útil para testar mudanças de política."""
    execucao = Execucao.carregar(pathlib.Path(args.execucao))
    cfg_guardian = ConfigGuardian.carregar(args.guardian_config)
    historico = lab.carregar_historico(execucao.esteira, execucao.cenario, limite=10)
    historico = [e for e in historico if e.id != execucao.id]

    guardian = Guardian(cfg_guardian, historico=historico)
    guardian.analisar(execucao)
    if args.llm:
        ok, mensagem = guardian.enriquecer_com_llm(execucao)
        print(relatorio.c(f"  🤖 {mensagem}", "verde" if ok else "amarelo"))

    if args.formato == "markdown":
        print(relatorio.markdown(execucao))
    elif args.formato == "html":
        print(relatorio.html_relatorio(execucao))
    elif args.formato == "json":
        import json

        print(json.dumps(execucao.para_dict(), indent=2, ensure_ascii=False))
    else:
        print(relatorio.terminal(execucao, detalhado=args.detalhado))

    return _codigo_saida(execucao) if args.gate else 0


def cmd_regras(args: argparse.Namespace) -> int:
    cfg = ConfigGuardian.carregar(args.guardian_config)
    print(relatorio.c("\n  REGRAS DO DEVOPS GUARDIAN\n", "negrito"))
    for regra in catalogo.todas():
        opcoes = cfg.regra(regra.nome)
        ligada = opcoes.pop("habilitada", True)
        estado = relatorio.c("ativa", "verde") if ligada else relatorio.c("desligada", "fraco")
        print(f"  {relatorio.c(regra.nome.ljust(30), 'ciano')} {estado}")
        print(f"  {' ' * 30} {regra.descricao}")
        if regra.estagio_requerido:
            print(f"  {' ' * 30} {relatorio.c(f'lê o estágio `{regra.estagio_requerido}`', 'fraco')}")
        if opcoes:
            itens = ", ".join(f"{k}={v}" for k, v in opcoes.items())
            print(f"  {' ' * 30} {relatorio.c('config: ' + itens, 'fraco')}")
        print()
    return 0


def cmd_limpar(args: argparse.Namespace) -> int:
    import shutil

    alvo = lab.RAIZ / ".esteira"
    if alvo.exists():
        shutil.rmtree(alvo)
        print(f"removido: {alvo}")
    else:
        print("nada a limpar")
    return 0


# ----------------------------------------------------------------- argparse


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="esteira",
        description="Template de esteira CI/CD com o agente DevOps Guardian.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="comando", required=True)

    def comuns(p: argparse.ArgumentParser) -> None:
        p.add_argument("--guardian-config", default=None, help="caminho de guardian.yml")
        p.add_argument("--llm", action="store_true", help="enriquece o relatório com o Claude")
        p.add_argument("--detalhado", action="store_true")
        p.add_argument(
            "--gate",
            action="store_true",
            help=f"devolve código {CODIGO_BLOQUEADO} quando o Guardian bloqueia",
        )

    # -- lab
    p_lab = sub.add_parser("lab", help="laboratório de cenários")
    sub_lab = p_lab.add_subparsers(dest="subcomando", required=True)

    p_listar = sub_lab.add_parser("listar", help="lista os cenários disponíveis")
    p_listar.set_defaults(func=cmd_lab_listar)

    p_rodar = sub_lab.add_parser("rodar", help="roda um cenário")
    p_rodar.add_argument("cenario", help="id do cenário (ou prefixo, ex.: 03)")
    p_rodar.add_argument("--repeticoes", type=int, default=0)
    p_rodar.add_argument("--sem-historico", action="store_true")
    p_rodar.add_argument("--limpar-historico", action="store_true")
    comuns(p_rodar)
    p_rodar.set_defaults(func=cmd_lab_rodar)

    p_todos = sub_lab.add_parser("todos", help="roda todos os cenários")
    comuns(p_todos)
    p_todos.set_defaults(func=cmd_lab_todos)

    # -- executar
    p_exec = sub.add_parser("executar", help="roda a esteira no diretório atual (modo CI)")
    p_exec.add_argument("--dir", default=".", help="diretório de trabalho")
    p_exec.add_argument("--config", default=None, help="caminho de esteira.yml")
    p_exec.add_argument("--saida", default=".esteira/relatorios", help="destino dos relatórios")
    p_exec.add_argument("--sem-historico", action="store_true")
    comuns(p_exec)
    p_exec.set_defaults(func=cmd_executar)

    # -- guardian
    p_guardian = sub.add_parser("guardian", help="reanalisa uma execução gravada")
    p_guardian.add_argument("--execucao", required=True, help="caminho de execucao.json")
    p_guardian.add_argument(
        "--formato", choices=["terminal", "markdown", "html", "json"], default="terminal"
    )
    comuns(p_guardian)
    p_guardian.set_defaults(func=cmd_guardian)

    # -- regras
    p_regras = sub.add_parser("regras", help="lista as regras do Guardian")
    p_regras.add_argument("--guardian-config", default=None)
    p_regras.set_defaults(func=cmd_regras)

    # -- limpar
    p_limpar = sub.add_parser("limpar", help="apaga .esteira/ (workspaces, histórico, relatórios)")
    p_limpar.set_defaults(func=cmd_limpar)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = construir_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, FileNotFoundError, KeyError) as exc:
        print(relatorio.c(f"\n  erro: {exc}\n", "vermelho"), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ninterrompido", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
