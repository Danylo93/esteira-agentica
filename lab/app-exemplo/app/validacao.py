"""Validação de dados de cadastro do cliente."""

from __future__ import annotations

import re

PADRAO_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$")
SOMENTE_DIGITOS = re.compile(r"\D")

DDDS_VALIDOS = frozenset(
    [11, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 24, 27, 28, 31, 32, 33, 34,
     35, 37, 38, 41, 42, 43, 44, 45, 46, 47, 48, 49, 51, 53, 54, 55, 61, 62,
     63, 64, 65, 66, 67, 68, 69, 71, 73, 74, 75, 77, 79, 81, 82, 83, 84, 85,
     86, 87, 88, 89, 91, 92, 93, 94, 95, 96, 97, 98, 99]
)


def apenas_digitos(texto: str) -> str:
    return SOMENTE_DIGITOS.sub("", texto or "")


def validar_email(email: str) -> bool:
    """Validação pragmática: pega o erro de digitação, não a RFC 5322 inteira."""
    if not email or len(email) > 254:
        return False
    return bool(PADRAO_EMAIL.match(email.strip()))


def _digito_verificador(digitos: str, peso_inicial: int) -> int:
    soma = sum(int(d) * (peso_inicial - i) for i, d in enumerate(digitos))
    resto = (soma * 10) % 11
    return 0 if resto == 10 else resto


def validar_cpf(cpf: str) -> bool:
    """Valida CPF pelos dois dígitos verificadores."""
    numeros = apenas_digitos(cpf)
    if len(numeros) != 11:
        return False
    if numeros == numeros[0] * 11:
        return False

    primeiro = _digito_verificador(numeros[:9], 10)
    if primeiro != int(numeros[9]):
        return False
    segundo = _digito_verificador(numeros[:10], 11)
    return segundo == int(numeros[10])


def normalizar_telefone(telefone: str) -> str:
    """Normaliza para +55DDNNNNNNNNN. Levanta ValueError se não der.

    Aceita com ou sem +55, com ou sem máscara, fixo (8 dígitos) ou móvel (9).
    """
    numeros = apenas_digitos(telefone)
    if numeros.startswith("55") and len(numeros) in (12, 13):
        numeros = numeros[2:]
    if len(numeros) not in (10, 11):
        raise ValueError(f"telefone com tamanho inválido: {telefone!r}")

    ddd = int(numeros[:2])
    if ddd not in DDDS_VALIDOS:
        raise ValueError(f"DDD inexistente: {ddd}")
    if len(numeros) == 11 and numeros[2] != "9":
        raise ValueError("celular de 9 dígitos deve começar com 9")

    return f"+55{numeros}"
