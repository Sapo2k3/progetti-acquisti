"""Interfaccia astratta per i provider di ricerca prodotti."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field


class SearchError(Exception):
    """Errore leggibile durante una ricerca (credenziali, timeout, limiti, ...)."""


@dataclass
class SearchResult:
    asin: str
    title: str
    url: str
    price: float | None = None
    currency: str = "EUR"
    rating: float | None = None          # media stelle 1-5
    review_count: int | None = None
    available: bool | None = None        # None = sconosciuto
    availability_text: str | None = None
    delivery_days: int | None = None     # stima giorni di consegna
    is_prime: bool = False
    image_url: str | None = None
    is_demo: bool = False
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "SearchResult":
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)


class SearchProvider(ABC):
    """Un provider restituisce al massimo `max_results` candidati per una query."""

    name: str = "base"
    is_demo: bool = False

    @abstractmethod
    def search(self, query: str, max_results: int = 8) -> list[SearchResult]:
        ...


_DAYS_RE = re.compile(r"(\d+)\s*(?:-|a|–)?\s*(\d+)?\s*(giorn|day|settiman|week)", re.IGNORECASE)


def parse_delivery_days(text: str | None) -> int | None:
    """Stima i giorni di consegna da un messaggio tipo 'Di solito spedito entro 1-2 giorni'."""
    if not text:
        return None
    t = text.lower()
    if "domani" in t or "tomorrow" in t:
        return 1
    if "oggi" in t or "today" in t:
        return 0
    m = _DAYS_RE.search(t)
    if not m:
        return None
    hi = int(m.group(2) or m.group(1))
    unit = m.group(3)
    return hi * 7 if unit.startswith(("settiman", "week")) else hi
