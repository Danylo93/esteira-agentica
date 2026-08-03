"""Carrinho de compras — agregação de itens e fechamento do pedido."""

from __future__ import annotations

import dataclasses
from decimal import Decimal

from . import precos


@dataclasses.dataclass(frozen=True)
class Item:
    sku: str
    descricao: str
    preco_unitario: Decimal
    quantidade: int = 1
    peso_kg: Decimal = Decimal("0.5")

    def __post_init__(self) -> None:
        if self.quantidade < 1:
            raise ValueError(f"quantidade inválida para {self.sku}: {self.quantidade}")
        if self.preco_unitario < 0:
            raise ValueError(f"preço negativo para {self.sku}")

    @property
    def total(self) -> Decimal:
        return self.preco_unitario * self.quantidade

    @property
    def peso_total(self) -> Decimal:
        return self.peso_kg * self.quantidade


class Carrinho:
    """Coleção de itens com as regras de fechamento do pedido."""

    LIMITE_DE_ITENS = 50

    def __init__(self, uf: str = "SP") -> None:
        self.uf = uf.upper()
        self._itens: dict[str, Item] = {}

    def __len__(self) -> int:
        return sum(item.quantidade for item in self._itens.values())

    def __contains__(self, sku: object) -> bool:
        return sku in self._itens

    @property
    def itens(self) -> list[Item]:
        return list(self._itens.values())

    def adicionar(self, item: Item) -> None:
        """Adiciona um item; SKU repetido soma a quantidade."""
        if len(self) + item.quantidade > self.LIMITE_DE_ITENS:
            raise ValueError(f"carrinho excede o limite de {self.LIMITE_DE_ITENS} itens")

        existente = self._itens.get(item.sku)
        if existente is None:
            self._itens[item.sku] = item
            return
        self._itens[item.sku] = dataclasses.replace(
            existente, quantidade=existente.quantidade + item.quantidade
        )

    def remover(self, sku: str, quantidade: int = 1) -> None:
        """Remove `quantidade` unidades; zera o SKU quando chega a zero."""
        existente = self._itens.get(sku)
        if existente is None:
            raise KeyError(f"SKU não está no carrinho: {sku}")

        restante = existente.quantidade - quantidade
        if restante <= 0:
            del self._itens[sku]
        else:
            self._itens[sku] = dataclasses.replace(existente, quantidade=restante)

    def limpar(self) -> None:
        self._itens.clear()

    @property
    def subtotal(self) -> Decimal:
        return precos.arredondar(sum((i.total for i in self._itens.values()), Decimal("0")))

    @property
    def peso_total(self) -> Decimal:
        return sum((i.peso_total for i in self._itens.values()), Decimal("0"))

    def fechar(self, cupom: str = "") -> dict[str, Decimal]:
        """Fecha o pedido e devolve a composição do valor final."""
        if not self._itens:
            raise ValueError("não é possível fechar um carrinho vazio")

        subtotal = self.subtotal
        com_desconto = precos.aplicar_desconto(subtotal, cupom)
        frete = precos.calcular_frete(com_desconto, self.peso_total, self.uf)
        impostos = precos.total_com_impostos(com_desconto) - com_desconto

        return {
            "subtotal": subtotal,
            "desconto": precos.arredondar(subtotal - com_desconto),
            "frete": frete,
            "impostos": precos.arredondar(impostos),
            "total": precos.arredondar(com_desconto + frete + impostos),
        }
