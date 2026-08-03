"""Testes de contrato dos cenários do laboratório.

Cada cenário existe para demonstrar um comportamento específico do Guardian.
Estes testes garantem que ele continue demonstrando — se alguém mexer numa
regra e o cenário parar de produzir o achado que ilustra, quebra aqui.

Rode `python -m esteira lab todos` antes; sem os relatórios, os testes pulam.
"""

import json
import pathlib
import unittest

RELATORIOS = pathlib.Path(".esteira/relatorios")

# cenário → (veredito esperado, regras que precisam aparecer ativas)
CONTRATO = {
    "01-tudo-verde": ("aprovado", set()),
    "02-teste-quebrado": ("bloqueado", {"testes_quebrados"}),
    "03-segredo-vazado": ("bloqueado", {"segredos_expostos"}),
    "04-cobertura-caiu": ("bloqueado", {"queda_de_cobertura"}),
    "05-dependencia-vulneravel": ("bloqueado", {"dependencia_vulneravel"}),
    "06-teste-instavel": (None, {"teste_instavel"}),
    "07-gate-enfraquecido": (
        "bloqueado",
        {"estagio_obrigatorio_ausente", "gate_enfraquecido"},
    ),
    "08-waiver-vencido": ("bloqueado", {"waiver_expirado", "dependencia_vulneravel"}),
    "09-caos-total": ("bloqueado", {"testes_quebrados", "segredos_expostos"}),
}


def carregar(cenario: str) -> dict:
    caminho = RELATORIOS / cenario / "execucao.json"
    if not caminho.exists():
        raise FileNotFoundError(caminho)
    return json.loads(caminho.read_text(encoding="utf-8"))


class TestContratoDosCenarios(unittest.TestCase):
    def test_cada_cenario_produz_o_que_promete(self):
        for cenario, (veredito, regras) in CONTRATO.items():
            with self.subTest(cenario=cenario):
                try:
                    dados = carregar(cenario)
                except FileNotFoundError:
                    self.skipTest("rode `python -m esteira lab todos` primeiro")

                if veredito is not None:
                    self.assertEqual(
                        dados["veredito"],
                        veredito,
                        f"{cenario}: veredito inesperado",
                    )

                ativas = {
                    a["regra"] for a in dados["achados"] if not a.get("suprimido_por")
                }
                faltando = regras - ativas
                self.assertFalse(
                    faltando,
                    f"{cenario}: regras esperadas não dispararam: {sorted(faltando)}. "
                    f"Dispararam: {sorted(ativas)}",
                )

    def test_todo_achado_tem_titulo_e_severidade_valida(self):
        validas = {"info", "baixa", "media", "alta", "bloqueante"}
        for cenario in CONTRATO:
            try:
                dados = carregar(cenario)
            except FileNotFoundError:
                self.skipTest("rode `python -m esteira lab todos` primeiro")
            for achado in dados["achados"]:
                with self.subTest(cenario=cenario, regra=achado["regra"]):
                    self.assertTrue(achado["titulo"].strip())
                    self.assertIn(achado["severidade"], validas)

    def test_waiver_no_prazo_suprime_o_achado_certo(self):
        try:
            dados = carregar("08-waiver-vencido")
        except FileNotFoundError:
            self.skipTest("rode `python -m esteira lab todos` primeiro")

        suprimidos = [a for a in dados["achados"] if a.get("suprimido_por")]
        self.assertTrue(suprimidos, "o waiver no prazo deveria ter suprimido algo")
        self.assertTrue(
            any("pyyaml" in a["id"] for a in suprimidos),
            f"esperava pyyaml suprimido, veio: {[a['id'] for a in suprimidos]}",
        )

    def test_flaky_alterna_na_linha_do_tempo(self):
        try:
            dados = carregar("06-teste-instavel")
        except FileNotFoundError:
            self.skipTest("rode `python -m esteira lab todos` primeiro")

        achado = next(a for a in dados["achados"] if a["regra"] == "teste_instavel")
        linha = achado["evidencia"]["linha_do_tempo"]
        self.assertGreaterEqual(achado["evidencia"]["alternancias"], 2)
        self.assertIn("ok", linha)
        self.assertIn("nok", linha)


class TestRelatorios(unittest.TestCase):
    def test_os_tres_formatos_sao_gerados(self):
        for cenario in CONTRATO:
            pasta = RELATORIOS / cenario
            if not pasta.exists():
                self.skipTest("rode `python -m esteira lab todos` primeiro")
            for arquivo in ("execucao.json", "guardian.md", "guardian.html"):
                with self.subTest(cenario=cenario, arquivo=arquivo):
                    self.assertTrue((pasta / arquivo).exists())

    def test_html_e_autocontido(self):
        caminho = RELATORIOS / "09-caos-total" / "guardian.html"
        if not caminho.exists():
            self.skipTest("rode `python -m esteira lab todos` primeiro")
        html = caminho.read_text(encoding="utf-8")
        # Nenhum *recurso* carregado de fora: o relatório precisa abrir offline,
        # direto do artefato do CI. Links de referência em <a href> são ok —
        # eles não são buscados na renderização.
        for proibido in ("<script src=", "@import", "<link rel=", "url(http"):
            self.assertNotIn(proibido, html, f"recurso externo no HTML: {proibido}")


if __name__ == "__main__":
    unittest.main()
