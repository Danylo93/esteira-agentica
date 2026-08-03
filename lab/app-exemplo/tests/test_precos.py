import unittest
from decimal import Decimal

from app import precos


class TestFaixaDeDesconto(unittest.TestCase):
    def test_sem_desconto_abaixo_do_piso(self):
        self.assertEqual(precos.faixa_de_desconto(Decimal("199.99")), Decimal("0"))

    def test_faixas_progressivas(self):
        casos = [
            (Decimal("200.00"), Decimal("0.05")),
            (Decimal("500.00"), Decimal("0.10")),
            (Decimal("1000.00"), Decimal("0.15")),
            (Decimal("5000.00"), Decimal("0.15")),
        ]
        for subtotal, esperado in casos:
            with self.subTest(subtotal=subtotal):
                self.assertEqual(precos.faixa_de_desconto(subtotal), esperado)

    def test_subtotal_negativo_recusado(self):
        with self.assertRaises(ValueError):
            precos.faixa_de_desconto(Decimal("-1"))


class TestCupom(unittest.TestCase):
    def test_cupom_conhecido(self):
        self.assertEqual(precos.percentual_do_cupom("blackfriday"), Decimal("0.30"))

    def test_cupom_com_espacos_e_caixa_mista(self):
        self.assertEqual(precos.percentual_do_cupom("  VoltAmos  "), Decimal("0.20"))

    def test_cupom_desconhecido_vale_zero(self):
        self.assertEqual(precos.percentual_do_cupom("NAOEXISTE"), Decimal("0"))


class TestAplicarDesconto(unittest.TestCase):
    def test_usa_a_faixa_quando_maior_que_o_cupom(self):
        # faixa 15% > cupom 10%
        self.assertEqual(
            precos.aplicar_desconto(Decimal("1000.00"), "PRIMEIRACOMPRA"),
            Decimal("850.00"),
        )

    def test_usa_o_cupom_quando_maior_que_a_faixa(self):
        # cupom 30% > faixa 5%
        self.assertEqual(
            precos.aplicar_desconto(Decimal("200.00"), "BLACKFRIDAY"),
            Decimal("140.00"),
        )

    def test_nao_acumula_faixa_e_cupom(self):
        total = precos.aplicar_desconto(Decimal("1000.00"), "BLACKFRIDAY")
        self.assertEqual(total, Decimal("700.00"))


class TestFrete(unittest.TestCase):
    def test_gratis_acima_do_piso(self):
        self.assertEqual(
            precos.calcular_frete(Decimal("199.00"), Decimal("3")), Decimal("0.00")
        )

    def test_base_para_ate_um_quilo(self):
        self.assertEqual(
            precos.calcular_frete(Decimal("50.00"), Decimal("1")), Decimal("12.90")
        )

    def test_adicional_por_peso(self):
        self.assertEqual(
            precos.calcular_frete(Decimal("50.00"), Decimal("3")), Decimal("17.90")
        )

    def test_multiplicador_fora_do_sudeste(self):
        self.assertEqual(
            precos.calcular_frete(Decimal("50.00"), Decimal("1"), "BA"), Decimal("20.64")
        )

    def test_peso_negativo_recusado(self):
        with self.assertRaises(ValueError):
            precos.calcular_frete(Decimal("50.00"), Decimal("-1"))


class TestImpostos(unittest.TestCase):
    def test_aliquota_padrao(self):
        self.assertEqual(precos.total_com_impostos(Decimal("100.00")), Decimal("118.00"))

    def test_aliquota_customizada(self):
        self.assertEqual(
            precos.total_com_impostos(Decimal("100.00"), Decimal("0.05")),
            Decimal("105.00"),
        )

    def test_aliquota_fora_do_intervalo(self):
        with self.assertRaises(ValueError):
            precos.total_com_impostos(Decimal("100.00"), Decimal("1.5"))


if __name__ == "__main__":
    unittest.main()
