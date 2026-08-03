"""Executor da esteira: roda os estágios declarados e coleta as evidências.

O runner não sabe nada sobre lint, testes ou segurança. Ele executa comandos e
normaliza a saída para `ResultadoEstagio`. É isso que torna o template
reutilizável por esteiras que usam outras ferramentas.
"""

from __future__ import annotations

import json
import os
import pathlib
import shlex
import subprocess
import time
import typing as t

from .config import Config
from .modelo import Execucao, ResultadoEstagio, StatusEstagio

RAIZ_REPO = pathlib.Path(__file__).resolve().parent.parent


class Runner:
    def __init__(
        self,
        config: Config,
        diretorio: pathlib.Path,
        ao_iniciar: t.Callable[[dict[str, t.Any]], None] | None = None,
        ao_terminar: t.Callable[[ResultadoEstagio], None] | None = None,
    ) -> None:
        self.config = config
        self.diretorio = pathlib.Path(diretorio).resolve()
        self.ao_iniciar = ao_iniciar
        self.ao_terminar = ao_terminar

    # ------------------------------------------------------------------ util

    def _ambiente(self) -> dict[str, str]:
        env = os.environ.copy()
        # Os estágios rodam com cwd no workdir; o pacote `esteira` mora no repo.
        caminho_py = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            f"{RAIZ_REPO}{os.pathsep}{caminho_py}" if caminho_py else str(RAIZ_REPO)
        )
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["ESTEIRA_DIR"] = str(self.diretorio)
        # Estado que sobrevive à recriação do workspace (usado, p.ex., pelo
        # cenário de teste instável para alternar entre execuções).
        estado = RAIZ_REPO / ".esteira" / "estado"
        estado.mkdir(parents=True, exist_ok=True)
        env["ESTEIRA_ESTADO"] = str(estado)
        for chave, valor in (self.config.get("variaveis", {}) or {}).items():
            env[str(chave)] = str(valor)
        return env

    @staticmethod
    def _extrair_payload(stdout: str) -> tuple[dict[str, t.Any] | None, str]:
        """Pega o último objeto JSON do stdout; o resto vira log.

        Tolerante de propósito: um comando que só imprime texto ainda vira um
        estágio válido — apenas sem métricas estruturadas.
        """
        linhas = stdout.strip().splitlines()
        for indice in range(len(linhas) - 1, -1, -1):
            linha = linhas[indice].strip()
            if not linha.startswith("{"):
                continue
            try:
                payload = json.loads(linha)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                restante = "\n".join(linhas[:indice] + linhas[indice + 1 :])
                return payload, restante
        return None, stdout

    # --------------------------------------------------------------- estágio

    def executar_estagio(self, spec: dict[str, t.Any]) -> ResultadoEstagio:
        nome = str(spec.get("nome", "sem-nome"))
        comando = str(spec.get("comando", "")).strip()
        bloqueante = bool(spec.get("bloqueante", True))
        timeout = float(spec.get("timeout_s", 300))

        if self.ao_iniciar:
            self.ao_iniciar(spec)

        if not comando:
            return ResultadoEstagio(
                nome=nome,
                status=StatusEstagio.PULADO,
                bloqueante=bloqueante,
                resumo="estágio sem comando",
            )

        inicio = time.perf_counter()
        try:
            processo = subprocess.run(
                shlex.split(comando),
                cwd=self.diretorio,
                env=self._ambiente(),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            stdout, stderr, codigo = processo.stdout, processo.stderr, processo.returncode
        except subprocess.TimeoutExpired:
            duracao = time.perf_counter() - inicio
            resultado = ResultadoEstagio(
                nome=nome,
                status=StatusEstagio.ERRO,
                duracao_s=round(duracao, 3),
                codigo_saida=124,
                bloqueante=bloqueante,
                resumo=f"estouro de tempo após {timeout:.0f}s",
                log=f"timeout ao executar: {comando}",
            )
            if self.ao_terminar:
                self.ao_terminar(resultado)
            return resultado
        except FileNotFoundError as exc:
            duracao = time.perf_counter() - inicio
            resultado = ResultadoEstagio(
                nome=nome,
                status=StatusEstagio.ERRO,
                duracao_s=round(duracao, 3),
                codigo_saida=127,
                bloqueante=bloqueante,
                resumo=f"comando não encontrado: {exc.filename}",
                log=str(exc),
            )
            if self.ao_terminar:
                self.ao_terminar(resultado)
            return resultado

        duracao = time.perf_counter() - inicio
        payload, sobra = self._extrair_payload(stdout)

        if payload is not None:
            status = StatusEstagio(payload.get("status", "sucesso" if codigo == 0 else "falha"))
            resumo = str(payload.get("resumo", ""))
            metricas = dict(payload.get("metricas", {}) or {})
            dados = dict(payload.get("dados", {}) or {})
        else:
            status = StatusEstagio.SUCESSO if codigo == 0 else StatusEstagio.FALHA
            resumo = (sobra.strip().splitlines() or [""])[-1][:200]
            metricas, dados = {}, {}

        resultado = ResultadoEstagio(
            nome=nome,
            status=status,
            duracao_s=round(duracao, 3),
            codigo_saida=codigo,
            bloqueante=bloqueante,
            resumo=resumo,
            metricas=metricas,
            dados=dados,
            log=(sobra + "\n" + stderr).strip()[-20000:],
        )
        if self.ao_terminar:
            self.ao_terminar(resultado)
        return resultado

    # --------------------------------------------------------------- esteira

    def executar(self, execucao: Execucao) -> Execucao:
        inicio = time.perf_counter()
        houve_falha_bloqueante = False

        for spec in self.config.estagios:
            quando = str(spec.get("quando", "sempre"))
            if quando == "se_tudo_ok" and houve_falha_bloqueante:
                execucao.estagios.append(
                    ResultadoEstagio(
                        nome=str(spec.get("nome", "sem-nome")),
                        status=StatusEstagio.PULADO,
                        bloqueante=bool(spec.get("bloqueante", True)),
                        resumo="pulado: estágio bloqueante anterior falhou",
                    )
                )
                continue

            resultado = self.executar_estagio(spec)
            execucao.estagios.append(resultado)

            if resultado.falhou and resultado.bloqueante:
                houve_falha_bloqueante = True
                if not bool(self.config.get("politicas.continuar_em_falha", True)):
                    break

        execucao.duracao_s = time.perf_counter() - inicio
        return execucao
