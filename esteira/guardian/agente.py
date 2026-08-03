"""O agente DevOps Guardian.

Ciclo do agente, em quatro passos:

1. **Percebe**  — carrega evidências da execução atual e o histórico da esteira.
2. **Analisa**  — aplica as regras registradas, cada uma um sensor independente.
3. **Filtra**   — aplica waivers, deduplica e ordena por severidade.
4. **Decide**   — emite o veredito do gate e, opcionalmente, chama o LLM para
   sintetizar um plano de ação priorizado.

Os passos 1–4 funcionam sem rede e sem chave de API. O LLM é enriquecimento,
nunca dependência: se falhar, o veredito continua o mesmo.
"""

from __future__ import annotations

import fnmatch
import pathlib
import typing as t

from ..config import ConfigGuardian
from ..modelo import Achado, Execucao, Severidade, Veredito
from . import regras as catalogo
from .contexto import Contexto


class Guardian:
    def __init__(
        self,
        config: ConfigGuardian | None = None,
        historico: list[Execucao] | None = None,
        diretorio: pathlib.Path | None = None,
    ) -> None:
        self.config = config or ConfigGuardian.carregar()
        self.historico = historico or []
        self.diretorio = diretorio or pathlib.Path.cwd()

    # ------------------------------------------------------------- análise --

    def analisar(self, execucao: Execucao) -> Execucao:
        achados: list[Achado] = []

        for regra in catalogo.todas():
            cfg = self.config.regra(regra.nome)
            if not cfg.get("habilitada", True):
                continue

            ctx = Contexto(
                execucao=execucao,
                historico=self.historico,
                config=self.config,
                diretorio=self.diretorio,
                _cfg_regra=cfg,
            )
            if not regra.aplicavel(ctx):
                continue

            try:
                produzidos = list(regra.avaliar(ctx))
            except Exception as exc:  # uma regra quebrada não derruba o agente
                produzidos = [
                    Achado(
                        regra="guardian_interno",
                        severidade=Severidade.BAIXA,
                        titulo=f"Regra `{regra.nome}` falhou ao avaliar",
                        detalhe=f"{type(exc).__name__}: {exc}",
                        sugestao="Abra um chamado para o time de plataforma da esteira.",
                        dono="plataforma",
                        evidencia={"alvo": regra.nome},
                    )
                ]

            # Severidade pode ser sobrescrita por projeto sem tocar no código da regra.
            if "severidade" in cfg:
                forcada = Severidade.de_texto(str(cfg["severidade"]))
                for achado in produzidos:
                    achado.severidade = forcada

            achados.extend(produzidos)

        achados = self._aplicar_waivers(achados)
        achados.sort(key=lambda a: (-a.severidade, a.regra, a.titulo))

        execucao.achados = achados
        execucao.veredito = self.decidir(execucao)
        execucao.resumo_guardian = self._resumo_deterministico(execucao)
        execucao.plano_acao = self._plano_deterministico(execucao)
        return execucao

    # -------------------------------------------------------------- waivers --

    def _aplicar_waivers(self, achados: list[Achado]) -> list[Achado]:
        import datetime as dt

        hoje = dt.date.today()
        for waiver in self.config.waivers:
            regra = str(waiver.get("regra", ""))
            alvo = str(waiver.get("alvo", "*"))
            prazo = str(waiver.get("ate", "") or "")

            if prazo:
                try:
                    if dt.date.fromisoformat(prazo) < hoje:
                        continue  # vencido: não suprime (e vira achado próprio)
                except ValueError:
                    continue

            for achado in achados:
                if achado.regra != regra or achado.suprimido_por:
                    continue
                alvo_achado = str(achado.evidencia.get("alvo", ""))
                if alvo in ("*", "") or fnmatch.fnmatch(alvo_achado, alvo):
                    achado.suprimido_por = (
                        f"waiver de {waiver.get('responsavel', 'desconhecido')}"
                        + (f" até {prazo}" if prazo else " (sem prazo)")
                    )
        return achados

    # ---------------------------------------------------------------- gate --

    def decidir(self, execucao: Execucao) -> Veredito:
        falhar_em = Severidade.de_texto(str(self.config.get("gate.falhar_em", "alta")))
        maximos: dict[str, int] = self.config.get("gate.maximo_por_severidade", {}) or {}

        contagem = execucao.contagem_por_severidade()
        if execucao.severidade_maxima >= falhar_em:
            return Veredito.BLOQUEADO

        for rotulo, limite in maximos.items():
            if contagem.get(rotulo, 0) > int(limite):
                return Veredito.BLOQUEADO

        if bool(self.config.get("gate.bloquear_em_estagio_bloqueante", True)):
            if any(e.falhou and e.bloqueante for e in execucao.estagios):
                return Veredito.BLOQUEADO

        if execucao.achados_ativos:
            return Veredito.APROVADO_COM_RESSALVAS
        return Veredito.APROVADO

    # ------------------------------------------------------------- síntese --

    def _resumo_deterministico(self, execucao: Execucao) -> str:
        contagem = execucao.contagem_por_severidade()
        ativos = execucao.achados_ativos
        suprimidos = len(execucao.achados) - len(ativos)

        if not ativos:
            base = "Nenhum problema encontrado. Todos os controles da esteira passaram."
        else:
            partes = [
                f"{qtd} {rotulo}"
                for rotulo, qtd in contagem.items()
                if qtd and rotulo != "info"
            ]
            topo = ativos[0]
            base = (
                f"{len(ativos)} achado(s)"
                + (f" ({', '.join(partes)})" if partes else "")
                + f". O mais grave: {topo.titulo}."
            )
        if suprimidos:
            base += f" {suprimidos} achado(s) suprimido(s) por waiver."
        return base

    def _plano_deterministico(self, execucao: Execucao) -> list[str]:
        """Plano de ação por severidade — o fallback quando não há LLM."""
        passos: list[str] = []
        for achado in execucao.achados_ativos:
            if achado.severidade < Severidade.MEDIA:
                continue
            acao = achado.sugestao or achado.titulo
            passos.append(f"[{achado.severidade.rotulo}] {achado.titulo} → {acao}")
            if len(passos) >= 7:
                break
        return passos

    # ------------------------------------------------- enriquecimento (LLM) --

    def enriquecer_com_llm(
        self, execucao: Execucao, modelo: str | None = None
    ) -> tuple[bool, str]:
        """Pede ao Claude uma síntese executiva e um plano priorizado.

        Devolve `(sucesso, mensagem)`. Em qualquer falha o veredito determinístico
        permanece intacto — o LLM só reescreve `resumo_guardian` e `plano_acao`.
        """
        from .llm import sintetizar

        return sintetizar(
            execucao,
            modelo=modelo or str(self.config.get("llm.modelo", "claude-opus-5")),
            esforco=str(self.config.get("llm.esforco", "medium")),
        )
