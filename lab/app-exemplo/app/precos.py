"""Regras de precificação: desconto, frete e impostos."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

ALIQUOTA_PADRAO = Decimal("0.18")
FRETE_BASE = Decimal("12.90")
FRETE_GRATIS_ACIMA_DE = Decimal("199.00")

FAIXAS_DE_DESCONTO = (
    (Decimal("1000.00"), Decimal("0.15")),
    (Decimal("500.00"), Decimal("0.10")),
    (Decimal("200.00"), Decimal("0.05")),
)


def arredondar(valor: Decimal) -> Decimal:
    """Arredonda para centavos no modo bancário usado pelo financeiro."""
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def faixa_de_desconto(subtotal: Decimal) -> Decimal:
    """Percentual de desconto aplicável ao subtotal."""
    if subtotal < 0:
        raise ValueError("subtotal não pode ser negativo")
    for piso, percentual in FAIXAS_DE_DESCONTO:
        if subtotal >= piso:
            return percentual
    return Decimal("0")


def aplicar_desconto(subtotal: Decimal, cupom: str = "") -> Decimal:
    """Aplica desconto por faixa e, se houver, o cupom promocional.

    Cupom e faixa não acumulam: vale o maior dos dois, que é a regra combinada
    com o time comercial.
    """
    percentual_faixa = faixa_de_desconto(subtotal)
    percentual_cupom = percentual_do_cupom(cupom)
    percentual = max(percentual_faixa, percentual_cupom)
    return arredondar(subtotal * (Decimal("1") - percentual))


def percentual_do_cupom(cupom: str) -> Decimal:
    """Traduz o código do cupom em percentual. Cupom inválido vale zero."""
    catalogo = {
        "PRIMEIRACOMPRA": Decimal("0.10"),
        "VOLTAMOS": Decimal("0.20"),
        "BLACKFRIDAY": Decimal("0.30"),
    }
    return catalogo.get(cupom.strip().upper(), Decimal("0"))


def calcular_frete(subtotal: Decimal, peso_kg: Decimal, uf: str = "SP") -> Decimal:
    """Frete por peso e região, com isenção acima do piso promocional."""
    if peso_kg < 0:
        raise ValueError("peso não pode ser negativo")
    if subtotal >= FRETE_GRATIS_ACIMA_DE:
        return Decimal("0.00")

    adicional_peso = Decimal("2.50") * max(Decimal("0"), peso_kg - Decimal("1"))
    multiplicador = Decimal("1.6") if uf.upper() not in {"SP", "RJ", "MG", "ES"} else Decimal("1")
    return arredondar((FRETE_BASE + adicional_peso) * multiplicador)


def total_com_impostos(subtotal: Decimal, aliquota: Decimal = ALIQUOTA_PADRAO) -> Decimal:
    """Total com imposto embutido sobre o subtotal já descontado."""
    if aliquota < 0 or aliquota > 1:
        raise ValueError("alíquota deve estar entre 0 e 1")
    return arredondar(subtotal * (Decimal("1") + aliquota))
