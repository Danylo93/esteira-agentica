import unittest

from app import validacao


class TestEmail(unittest.TestCase):
    def test_emails_validos(self):
        for email in ("ana@exemplo.com", "joao.silva@empresa.com.br", "x@y.io"):
            with self.subTest(email=email):
                self.assertTrue(validacao.validar_email(email))

    def test_emails_invalidos(self):
        for email in ("", "sem-arroba.com", "a@b", "a@@b.com", "com espaco@x.com"):
            with self.subTest(email=email):
                self.assertFalse(validacao.validar_email(email))

    def test_email_longo_demais(self):
        self.assertFalse(validacao.validar_email("a" * 250 + "@exemplo.com"))


class TestCPF(unittest.TestCase):
    def test_cpf_valido_com_mascara(self):
        self.assertTrue(validacao.validar_cpf("529.982.247-25"))

    def test_cpf_valido_sem_mascara(self):
        self.assertTrue(validacao.validar_cpf("52998224725"))

    def test_digito_verificador_errado(self):
        self.assertFalse(validacao.validar_cpf("529.982.247-26"))

    def test_todos_os_digitos_iguais(self):
        self.assertFalse(validacao.validar_cpf("111.111.111-11"))

    def test_tamanho_errado(self):
        self.assertFalse(validacao.validar_cpf("1234"))


class TestTelefone(unittest.TestCase):
    def test_celular_com_mascara(self):
        self.assertEqual(validacao.normalizar_telefone("(11) 98765-4321"), "+5511987654321")

    def test_fixo(self):
        self.assertEqual(validacao.normalizar_telefone("1133334444"), "+551133334444")

    def test_com_prefixo_pais(self):
        self.assertEqual(validacao.normalizar_telefone("+55 21 99999-8888"), "+5521999998888")

    def test_tamanho_invalido(self):
        with self.assertRaises(ValueError):
            validacao.normalizar_telefone("12345")

    def test_ddd_inexistente(self):
        with self.assertRaises(ValueError):
            validacao.normalizar_telefone("(00) 98765-4321")

    def test_celular_sem_nove(self):
        with self.assertRaises(ValueError):
            validacao.normalizar_telefone("11887654321")


if __name__ == "__main__":
    unittest.main()
