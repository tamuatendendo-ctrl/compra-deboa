"""Interfaces seguras para futuros coletores de marketplace.

Nenhum adaptador de rede é implementado ou habilitado por padrão.
Integrações reais devem ser adicionadas somente com fonte autorizada.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


MARKETPLACES = ("amazon", "mercado-livre", "shopee")


@dataclass(frozen=True)
class CollectionResult:
    marketplace: str
    status: str
    observations: list[dict[str, Any]] = field(default_factory=list)
    message: str = ""

    @property
    def items_seen(self) -> int:
        return len(self.observations)


class MarketplaceCollector(ABC):
    """Contrato mínimo: coletor não persiste nem publica dados."""

    marketplace: str

    @abstractmethod
    def collect(self) -> CollectionResult:
        """Obtém observações por uma fonte autorizada."""


class DisabledCollector(MarketplaceCollector):
    """Fallback explícito: não faz HTTP, scraping ou qualquer I/O."""

    def __init__(self, marketplace: str):
        if marketplace not in MARKETPLACES:
            raise ValueError(f"Marketplace não suportado: {marketplace}")
        self.marketplace = marketplace

    def collect(self) -> CollectionResult:
        return CollectionResult(
            marketplace=self.marketplace,
            status="disabled",
            message="Nenhuma fonte autorizada foi configurada para este marketplace.",
        )


class CollectorRegistry:
    """Registry fail-closed; adaptadores só entram por registro explícito."""

    def __init__(self) -> None:
        self._collectors: dict[str, MarketplaceCollector] = {}

    def register(self, collector: MarketplaceCollector) -> None:
        if collector.marketplace not in MARKETPLACES:
            raise ValueError(f"Marketplace não suportado: {collector.marketplace}")
        if collector.marketplace in self._collectors:
            raise ValueError(f"Já existe coletor registrado: {collector.marketplace}")
        self._collectors[collector.marketplace] = collector

    def get(self, marketplace: str) -> MarketplaceCollector:
        if marketplace not in MARKETPLACES:
            raise ValueError(f"Marketplace não suportado: {marketplace}")
        return self._collectors.get(marketplace) or DisabledCollector(marketplace)

    def collect_all(self) -> list[CollectionResult]:
        return [self.get(market).collect() for market in MARKETPLACES]


def default_registry() -> CollectorRegistry:
    """Retorna registry intencionalmente vazio; nenhuma coleta é ativada."""
    return CollectorRegistry()
