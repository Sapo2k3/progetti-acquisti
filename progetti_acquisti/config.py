"""Configurazione: variabili d'ambiente (.env) e impostazioni di default."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class EnvConfig:
    access_key: str
    secret_key: str
    partner_tag: str
    host: str
    region: str
    marketplace: str
    provider: str  # "amazon" | "demo" | "auto"
    db_path: Path
    cache_hours: float
    request_timeout: float
    host_bind: str
    port: int

    @property
    def has_amazon_credentials(self) -> bool:
        return bool(self.access_key and self.secret_key and self.partner_tag)


def load_env() -> EnvConfig:
    db_path = Path(os.getenv("DB_PATH", str(BASE_DIR / "data" / "progetti.db")))
    return EnvConfig(
        access_key=os.getenv("AMAZON_ACCESS_KEY", "").strip(),
        secret_key=os.getenv("AMAZON_SECRET_KEY", "").strip(),
        partner_tag=os.getenv("AMAZON_PARTNER_TAG", "").strip(),
        host=os.getenv("AMAZON_HOST", "webservices.amazon.it"),
        region=os.getenv("AMAZON_REGION", "eu-west-1"),
        marketplace=os.getenv("AMAZON_MARKETPLACE", "www.amazon.it"),
        provider=os.getenv("SEARCH_PROVIDER", "auto").lower(),
        db_path=db_path,
        cache_hours=float(os.getenv("CACHE_HOURS", "24")),
        request_timeout=float(os.getenv("REQUEST_TIMEOUT", "10")),
        host_bind=os.getenv("APP_HOST", "127.0.0.1"),
        port=int(os.getenv("APP_PORT", "8000")),
    )


# Impostazioni modificabili dall'interfaccia (salvate in SQLite).
DEFAULT_SETTINGS: dict[str, float] = {
    "weight_rating": 0.5,        # peso della valutazione (bayesiana)
    "weight_price": 0.35,        # peso del prezzo rispetto alla mediana
    "weight_availability": 0.15,  # peso di disponibilità/consegna
    "prime_bonus": 3.0,          # punti bonus (su 100) per Prime
    "bayes_prior_rating": 4.0,   # media a priori delle valutazioni
    "bayes_min_reviews": 50.0,   # "recensioni fittizie" della correzione bayesiana
    "unavailable_penalty": 0.4,  # moltiplicatore dello score se non disponibile
    "max_results": 8.0,          # candidati per componente (5-10)
}
