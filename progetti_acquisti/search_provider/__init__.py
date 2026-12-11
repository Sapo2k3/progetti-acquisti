"""Provider di ricerca: interfaccia astratta, implementazione Amazon PA-API, demo e cache."""
from __future__ import annotations

import logging

from ..config import EnvConfig
from ..db import Database
from .amazon_paapi import AmazonPAAPIProvider
from .base import SearchError, SearchProvider, SearchResult, parse_delivery_days
from .demo import DemoProvider

log = logging.getLogger(__name__)

__all__ = ["SearchError", "SearchProvider", "SearchResult", "AmazonPAAPIProvider", "DemoProvider",
           "CachedSearchProvider", "build_provider", "parse_delivery_days"]


class CachedSearchProvider(SearchProvider):
    """Decora un provider salvando i risultati in SQLite per `ttl_hours` ore."""

    def __init__(self, inner: SearchProvider, db: Database, ttl_hours: float = 24):
        self.inner = inner
        self.db = db
        self.ttl_hours = ttl_hours
        self.name = inner.name
        self.is_demo = inner.is_demo

    def search(self, query: str, max_results: int = 8, force: bool = False) -> list[SearchResult]:
        key = f"{query.strip().lower()}|{max_results}"
        if not force:
            cached = self.db.cache_get(self.inner.name, key, self.ttl_hours)
            if cached is not None:
                log.info("Cache HIT per '%s' (%d risultati)", query, len(cached))
                return [SearchResult.from_dict(d) for d in cached]
        log.info("Ricerca '%s' con provider %s", query, self.inner.name)
        results = self.inner.search(query, max_results)
        self.db.cache_put(self.inner.name, key, [r.to_dict() for r in results])
        return results


def build_provider(env: EnvConfig, db: Database) -> CachedSearchProvider:
    choice = env.provider
    if choice == "amazon" or (choice == "auto" and env.has_amazon_credentials):
        inner: SearchProvider = AmazonPAAPIProvider(
            env.access_key, env.secret_key, env.partner_tag,
            host=env.host, region=env.region, marketplace=env.marketplace, timeout=env.request_timeout,
        )
    else:
        if choice == "auto":
            log.warning("Credenziali Amazon assenti: uso il provider DEMO (dati fittizi)")
        inner = DemoProvider()
    return CachedSearchProvider(inner, db, env.cache_hours)
