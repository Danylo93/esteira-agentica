import unittest
from decimal import Decimal

from app.carrinho import Carrinho, Item


def item(sku="SKU-1", preco="100.00", quantidade=1, peso="0.5"):
    return Item(
        sku=sku,
        descricao=f"Produto {sku}",
        preco_unitario=Decimal(preco),
        quantidade=quantidade,
        peso_kg=Decimal(peso),
    )


class TestItem(unittest.TestCase):
    def test_total_multiplica_quantidade(self):
        self.assertEqual(item(preco="10.00", quantidade=3).total, Decimal("30.00"))

    def test_peso_total_multiplica_quantidade(self):
        self.assertEqual(item(peso="1.5", quantidade=2).peso_total, Decimal("3.0"))

    def test_quantidade_invalida(self):
        with self.assertRaises(ValueError):
            item(quantidade=0)

    def test_preco_negativo(self):
        with self.assertRaises(ValueError):
            item(preco="-1.00")


class TestCarrinho(unittest.TestCase):
    def setUp(self):
        self.carrinho = Carrinho(uf="sp")

    def test_uf_normalizada(self):
        self.assertEqual(self.carrinho.uf, "SP")

    def test_adicionar_soma_sku_repetido(self):
        self.carrinho.adicionar(item(quantidade=2))
        self.carrinho.adicionar(item(quantidade=3))
        self.assertEqual(len(self.carrinho), 5)
        self.assertEqual(len(self.carrinho.itens), 1)

    def test_contains(self):
        self.carrinho.adicionar(item(sku="ABC"))
        self.assertIn("ABC", self.carrinho)
        self.assertNotIn("XYZ", self.carrinho)

    def test_limite_de_itens(self):
        with self.assertRaises(ValueError):
            self.carrinho.adicionar(item(quantidade=51))

    def test_remover_parcial(self):
        self.carrinho.adicionar(item(quantidade=5))
        self.carrinho.remover("SKU-1", 2)
        self.assertEqual(len(self.carrinho), 3)

    def test_remover_zera_o_sku(self):
        self.carrinho.adicionar(item(quantidade=2))
        self.carrinho.remover("SKU-1", 5)
        self.assertNotIn("SKU-1", self.carrinho)

    def test_remover_sku_ausente(self):
        with self.assertRaises(KeyError):
            self.carrinho.remover("NAO-EXISTE")

    def test_limpar(self):
        self.carrinho.adicionar(item())
        self.carrinho.limpar()
        self.assertEqual(len(self.carrinho), 0)

    def test_subtotal_e_peso(self):
        self.carrinho.adicionar(item(sku="A", preco="10.00", quantidade=2, peso="1.0"))
        self.carrinho.adicionar(item(sku="B", preco="5.50", quantidade=1, peso="0.5"))
        self.assertEqual(self.carrinho.subtotal, Decimal("25.50"))
        self.assertEqual(self.carrinho.peso_total, Decimal("2.5"))


class TestFechamento(unittest.TestCase):
    def test_carrinho_vazio_nao_fecha(self):
        with self.assertRaises(ValueError):
            Carrinho().fechar()

    def test_composicao_do_total(self):
        carrinho = Carrinho(uf="SP")
        carrinho.adicionar(item(sku="A", preco="100.00", quantidade=1, peso="1.0"))
        resultado = carrinho.fechar()

        self.assertEqual(resultado["subtotal"], Decimal("100.00"))
        self.assertEqual(resultado["desconto"], Decimal("0.00"))
        self.assertEqual(resultado["frete"], Decimal("12.90"))
        self.assertEqual(resultado["impostos"], Decimal("18.00"))
        self.assertEqual(resultado["total"], Decimal("130.90"))

    def test_frete_gratis_em_pedido_grande(self):
        carrinho = Carrinho(uf="SP")
        carrinho.adicionar(item(sku="A", preco="300.00", quantidade=1, peso="2.0"))
        resultado = carrinho.fechar()
        self.assertEqual(resultado["frete"], Decimal("0.00"))
        self.assertEqual(resultado["desconto"], Decimal("15.00"))

    def test_cupom_altera_o_total(self):
        carrinho = Carrinho(uf="SP")
        carrinho.adicionar(item(sku="A", preco="100.00", quantidade=1))
        sem_cupom = carrinho.fechar()
        com_cupom = carrinho.fechar("BLACKFRIDAY")
        self.assertLess(com_cupom["total"], sem_cupom["total"])


if __name__ == "__main__":
    unittest.main()
