"""Testes unitários do agente: regras, gate, waivers e herança de configuração."""

import datetime as dt
import pathlib
import tempfile
import unittest

from esteira.config import Config, ConfigGuardian, mesclar
from esteira.guardian import Guardian
from esteira.guardian import regras as catalogo
from esteira.guardian.contexto import Contexto
from esteira.modelo import (
    Execucao,
    ResultadoEstagio,
    Severidade,
    StatusEstagio,
    Veredito,
)


def execucao_com(**estagios) -> Execucao:
    """Monta uma execução sintética: `nome=(metricas, dados, status)`."""
    execucao = Execucao(projeto="teste", esteira="esteira-teste")
    for nome, spec in estagios.items():
        metricas, dados, status = spec
        execucao.estagios.append(
            ResultadoEstagio(
                nome=nome,
                status=StatusEstagio(status),
                metricas=metricas,
                dados=dados,
                resumo=f"{nome} sintético",
            )
        )
    return execucao


def guardian_com(**politica) -> Guardian:
    base = {
        "gate": {"falhar_em": "alta", "bloquear_em_estagio_bloqueante": True},
        "regras": {},
        "waivers": [],
    }
    return Guardian(ConfigGuardian(mesclar(base, politica), pathlib.Path("memoria")))


# ─────────────────────────────────────────────────────────── configuração ───


class TestMesclagem(unittest.TestCase):
    def test_dicionarios_fundem_recursivamente(self):
        base = {"a": {"b": 1, "c": 2}, "d": 3}
        resultado = mesclar(base, {"a": {"c": 99}})
        self.assertEqual(resultado, {"a": {"b": 1, "c": 99}, "d": 3})

    def test_listas_substituem_em_vez_de_concatenar(self):
        resultado = mesclar({"x": [1, 2, 3]}, {"x": [9]})
        self.assertEqual(resultado["x"], [9])

    def test_base_nao_e_mutada(self):
        base = {"a": {"b": 1}}
        mesclar(base, {"a": {"b": 2}})
        self.assertEqual(base["a"]["b"], 1)


class TestHeranca(unittest.TestCase):
    def test_consumidor_herda_o_template(self):
        caminho = pathlib.Path("lab/consumidor-exemplo/esteira.yml")
        if not caminho.exists():
            self.skipTest("exemplo de consumidor ausente")
        config = Config.carregar(caminho)
        # Veio do próprio arquivo...
        self.assertEqual(config.nome, "checkout-api")
        # ...e isto veio do template, sem ser redeclarado.
        self.assertEqual(config.get("template.mantenedor"), "plataforma-devops")
        self.assertTrue(config.get("politicas.continuar_em_falha"))

    def test_guardian_do_consumidor_aperta_o_gate(self):
        caminho = pathlib.Path("lab/consumidor-exemplo/guardian.yml")
        if not caminho.exists():
            self.skipTest("exemplo de consumidor ausente")
        cfg = ConfigGuardian.carregar(caminho)
        self.assertEqual(cfg.get("gate.falhar_em"), "media")
        self.assertEqual(cfg.regra("cobertura_minima")["minimo"], 85.0)
        # Regra não sobrescrita mantém o valor do template.
        self.assertEqual(cfg.regra("queda_de_cobertura")["queda_tolerada"], 2.0)

    def test_heranca_circular_e_detectada(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = pathlib.Path(tmp) / "a.yml", pathlib.Path(tmp) / "b.yml"
            a.write_text("herda: b.yml\nx: 1\n", encoding="utf-8")
            b.write_text("herda: a.yml\ny: 2\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                Config.carregar(a)


# ─────────────────────────────────────────────────────────────── regras ────


class TestRegistroDeRegras(unittest.TestCase):
    def test_todas_as_regras_tem_nome_e_descricao(self):
        for regra in catalogo.todas():
            self.assertTrue(regra.nome, f"{type(regra).__name__} sem nome")
            self.assertTrue(regra.descricao, f"{regra.nome} sem descrição")

    def test_regra_desconhecida_levanta(self):
        with self.assertRaises(KeyError):
            catalogo.por_nome(["nao_existe"])


class TestRegrasDeTestes(unittest.TestCase):
    def test_falha_nova_e_bloqueante(self):
        execucao = execucao_com(
            testes=(
                {"total": 10, "falhados": 1},
                {
                    "falhados": [{"nome": "t.A", "detalhe": "assert falhou"}],
                    "testes": [{"nome": "t.A", "status": "falhou"}],
                },
                "falha",
            )
        )
        guardian_com().analisar(execucao)
        achado = next(a for a in execucao.achados if a.regra == "testes_quebrados")
        self.assertEqual(achado.severidade, Severidade.BLOQUEANTE)

    def test_falha_preexistente_e_alta_e_nao_bloqueante(self):
        anterior = execucao_com(
            testes=({"total": 10}, {"testes": [{"nome": "t.A", "status": "falhou"}]}, "falha")
        )
        execucao = execucao_com(
            testes=(
                {"total": 10, "falhados": 1},
                {
                    "falhados": [{"nome": "t.A", "detalhe": ""}],
                    "testes": [{"nome": "t.A", "status": "falhou"}],
                },
                "falha",
            )
        )
        guardian = guardian_com()
        guardian.historico = [anterior]
        guardian.analisar(execucao)
        achado = next(a for a in execucao.achados if a.regra == "testes_quebrados")
        self.assertEqual(achado.severidade, Severidade.ALTA)


class TestRegraDeCobertura(unittest.TestCase):
    def test_piso_absoluto(self):
        execucao = execucao_com(
            testes=({"total": 5, "cobertura_percentual": 40.0}, {}, "sucesso")
        )
        guardian_com(regras={"cobertura_minima": {"minimo": 70.0}}).analisar(execucao)
        self.assertTrue(any(a.regra == "cobertura_minima" for a in execucao.achados))

    def test_queda_relativa_usa_a_mediana_do_historico(self):
        historico = [
            execucao_com(testes=({"cobertura_percentual": v}, {}, "sucesso"))
            for v in (90.0, 91.0, 89.0)
        ]
        execucao = execucao_com(
            testes=({"total": 5, "cobertura_percentual": 70.0}, {}, "sucesso")
        )
        guardian = guardian_com(regras={"cobertura_minima": {"minimo": 10.0}})
        guardian.historico = historico
        guardian.analisar(execucao)
        achado = next(a for a in execucao.achados if a.regra == "queda_de_cobertura")
        self.assertEqual(achado.evidencia["baseline"], 90.0)
        self.assertEqual(achado.evidencia["queda"], 20.0)

    def test_sem_historico_nao_ha_queda(self):
        execucao = execucao_com(
            testes=({"total": 5, "cobertura_percentual": 70.0}, {}, "sucesso")
        )
        guardian_com(regras={"cobertura_minima": {"minimo": 10.0}}).analisar(execucao)
        self.assertFalse(any(a.regra == "queda_de_cobertura" for a in execucao.achados))


class TestRegraDeFlaky(unittest.TestCase):
    def _historico(self, statuses):
        return [
            execucao_com(testes=({}, {"testes": [{"nome": "t.X", "status": s}]}, "sucesso"))
            for s in statuses
        ]

    def test_alternancia_vira_achado(self):
        execucao = execucao_com(
            testes=({"total": 1}, {"testes": [{"nome": "t.X", "status": "passou"}]}, "sucesso")
        )
        guardian = guardian_com()
        guardian.historico = self._historico(["falhou", "passou", "falhou"])
        guardian.analisar(execucao)
        achado = next(a for a in execucao.achados if a.regra == "teste_instavel")
        self.assertEqual(achado.evidencia["alternancias"], 3)

    def test_sempre_verde_nao_e_flaky(self):
        execucao = execucao_com(
            testes=({"total": 1}, {"testes": [{"nome": "t.X", "status": "passou"}]}, "sucesso")
        )
        guardian = guardian_com()
        guardian.historico = self._historico(["passou"] * 5)
        guardian.analisar(execucao)
        self.assertFalse(any(a.regra == "teste_instavel" for a in execucao.achados))


class TestRegrasDeGovernanca(unittest.TestCase):
    def test_estagio_obrigatorio_ausente(self):
        execucao = execucao_com(lint=({}, {}, "sucesso"))
        guardian_com(
            regras={"estagio_obrigatorio_ausente": {"estagios": ["testes", "seguranca"]}}
        ).analisar(execucao)
        achado = next(
            a for a in execucao.achados if a.regra == "estagio_obrigatorio_ausente"
        )
        self.assertEqual(achado.severidade, Severidade.BLOQUEANTE)
        self.assertEqual(sorted(achado.evidencia["faltando"]), ["seguranca", "testes"])

    def test_estagio_critico_nao_bloqueante(self):
        execucao = Execucao(projeto="t", esteira="e")
        execucao.estagios = [
            ResultadoEstagio(nome="testes", bloqueante=False, metricas={"total": 5}),
            ResultadoEstagio(nome="seguranca", bloqueante=True),
        ]
        guardian_com().analisar(execucao)
        achado = next(a for a in execucao.achados if a.regra == "gate_enfraquecido")
        self.assertEqual(achado.evidencia["alvo"], "testes")

    def test_template_desatualizado(self):
        execucao = execucao_com(testes=({"total": 5}, {}, "sucesso"))
        execucao.versao_template = "0.9.0"
        guardian_com(
            regras={
                "template_desatualizado": {"versao_minima": "1.0.0"},
                "estagio_obrigatorio_ausente": {"estagios": []},
            }
        ).analisar(execucao)
        self.assertTrue(any(a.regra == "template_desatualizado" for a in execucao.achados))


# ─────────────────────────────────────────────────────────── gate/waiver ────


class TestGate(unittest.TestCase):
    def test_sem_achados_aprova(self):
        execucao = execucao_com(testes=({"total": 5}, {}, "sucesso"))
        guardian_com(regras={"estagio_obrigatorio_ausente": {"estagios": []}}).analisar(
            execucao
        )
        self.assertIs(execucao.veredito, Veredito.APROVADO)

    def test_severidade_abaixo_do_gate_aprova_com_ressalvas(self):
        execucao = execucao_com(
            testes=({"total": 5, "pulados": 2}, {"testes": []}, "sucesso")
        )
        guardian_com(
            gate={"falhar_em": "alta"},
            regras={"estagio_obrigatorio_ausente": {"estagios": []}},
        ).analisar(execucao)
        self.assertIs(execucao.veredito, Veredito.APROVADO_COM_RESSALVAS)

    def test_teto_por_severidade_bloqueia(self):
        execucao = execucao_com(
            testes=({"total": 5, "pulados": 2}, {"testes": []}, "sucesso")
        )
        guardian_com(
            # 2 pulados de 5 = 40% da suíte → a regra classifica como média.
            gate={"falhar_em": "bloqueante", "maximo_por_severidade": {"media": 0}},
            regras={"estagio_obrigatorio_ausente": {"estagios": []}},
        ).analisar(execucao)
        self.assertIs(execucao.veredito, Veredito.BLOQUEADO)

    def test_estagio_bloqueante_falho_derruba(self):
        execucao = Execucao(projeto="t", esteira="e")
        execucao.estagios = [
            ResultadoEstagio(nome="testes", status=StatusEstagio.SUCESSO, metricas={"total": 5}),
            ResultadoEstagio(nome="seguranca", status=StatusEstagio.SUCESSO),
            ResultadoEstagio(nome="deploy", status=StatusEstagio.FALHA, bloqueante=True),
        ]
        guardian_com(gate={"falhar_em": "bloqueante"}).analisar(execucao)
        self.assertIs(execucao.veredito, Veredito.BLOQUEADO)


class TestWaivers(unittest.TestCase):
    def _execucao_com_vuln(self):
        return execucao_com(
            seguranca=(
                {"vulneraveis": 1},
                {
                    "vulnerabilidades": [
                        {
                            "pacote": "requests",
                            "versao_instalada": "2.20.0",
                            "corrigida_em": "2.32.0",
                            "id": "LAB-1",
                            "severidade": "alta",
                            "titulo": "x",
                        }
                    ]
                },
                "falha",
            )
        )

    def test_waiver_no_prazo_suprime(self):
        futuro = (dt.date.today() + dt.timedelta(days=30)).isoformat()
        execucao = self._execucao_com_vuln()
        guardian_com(
            waivers=[{"regra": "dependencia_vulneravel", "alvo": "requests",
                      "responsavel": "@squad", "ate": futuro}],
            regras={"estagio_obrigatorio_ausente": {"estagios": []}},
        ).analisar(execucao)
        achado = next(a for a in execucao.achados if a.regra == "dependencia_vulneravel")
        self.assertFalse(achado.ativo)
        self.assertIn("@squad", achado.suprimido_por)

    def test_waiver_vencido_nao_suprime_e_vira_achado(self):
        passado = (dt.date.today() - dt.timedelta(days=1)).isoformat()
        execucao = self._execucao_com_vuln()
        guardian_com(
            waivers=[{"regra": "dependencia_vulneravel", "alvo": "requests",
                      "responsavel": "@squad", "ate": passado}],
            regras={"estagio_obrigatorio_ausente": {"estagios": []}},
        ).analisar(execucao)
        achado = next(a for a in execucao.achados if a.regra == "dependencia_vulneravel")
        self.assertTrue(achado.ativo)
        self.assertTrue(any(a.regra == "waiver_expirado" for a in execucao.achados))

    def test_glob_no_alvo(self):
        futuro = (dt.date.today() + dt.timedelta(days=30)).isoformat()
        execucao = self._execucao_com_vuln()
        guardian_com(
            waivers=[{"regra": "dependencia_vulneravel", "alvo": "req*", "ate": futuro}],
            regras={"estagio_obrigatorio_ausente": {"estagios": []}},
        ).analisar(execucao)
        achado = next(a for a in execucao.achados if a.regra == "dependencia_vulneravel")
        self.assertFalse(achado.ativo)


class TestRobustez(unittest.TestCase):
    def test_regra_que_explode_nao_derruba_o_agente(self):
        class RegraQuebrada:
            nome = "quebrada"
            titulo = "t"
            descricao = "d"
            estagio_requerido = ""

            def aplicavel(self, ctx):
                return True

            def avaliar(self, ctx):
                raise RuntimeError("boom")

        original = catalogo.todas
        catalogo.todas = lambda: [RegraQuebrada()]
        try:
            execucao = execucao_com(testes=({"total": 5}, {}, "sucesso"))
            guardian_com().analisar(execucao)
        finally:
            catalogo.todas = original

        achado = next(a for a in execucao.achados if a.regra == "guardian_interno")
        self.assertIn("RuntimeError", achado.detalhe)


class TestContexto(unittest.TestCase):
    def test_baseline_e_a_mediana(self):
        ctx = Contexto(
            execucao=execucao_com(testes=({"x": 100.0}, {}, "sucesso")),
            historico=[
                execucao_com(testes=({"x": v}, {}, "sucesso")) for v in (10.0, 30.0, 20.0)
            ],
        )
        self.assertEqual(ctx.baseline("testes", "x"), 20.0)

    def test_serie_inclui_a_execucao_atual(self):
        ctx = Contexto(
            execucao=execucao_com(testes=({"x": 1.0}, {}, "sucesso")),
            historico=[execucao_com(testes=({"x": 2.0}, {}, "sucesso"))],
        )
        self.assertEqual(ctx.serie("testes", "x"), [1.0, 2.0])


class TestSerializacao(unittest.TestCase):
    def test_ida_e_volta(self):
        execucao = execucao_com(
            testes=({"total": 3, "falhados": 1}, {"falhados": [{"nome": "a"}]}, "falha")
        )
        guardian_com().analisar(execucao)
        copia = Execucao.de_dict(execucao.para_dict())
        self.assertEqual(copia.veredito, execucao.veredito)
        self.assertEqual(len(copia.achados), len(execucao.achados))
        self.assertEqual(copia.achados[0].severidade, execucao.achados[0].severidade)

    def test_severidade_invalida_e_erro_claro(self):
        with self.assertRaises(ValueError) as ctx:
            Severidade.de_texto("urgentissimo")
        self.assertIn("bloqueante", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
