"""Provider DEMO: genera risultati fittizi ma deterministici, per provare l'app senza credenziali.

I prodotti NON esistono: l'interfaccia li segnala come "DEMO" e i link puntano alla
normale pagina di ricerca di Amazon.it per la stessa query.
"""
from __future__ import annotations

import hashlib
import random
from urllib.parse import quote_plus

from .base import SearchProvider, SearchResult

BRANDS = ["Elegoo", "AZDelivery", "Bosch", "Wera", "Ugreen", "Anker", "Generico", "Fischer", "Makita", "KINGSO"]
VARIANTS = ["Pro", "Base", "Kit completo", "Confezione da 2", "Edizione 2026", "Professionale",
            "Compatto", "XL", "Economico", "Premium"]


class DemoProvider(SearchProvider):
    name = "demo"
    is_demo = True

    def search(self, query: str, max_results: int = 8) -> list[SearchResult]:
        seed = int(hashlib.sha256(query.lower().encode("utf-8")).hexdigest()[:12], 16)
        rnd = random.Random(seed)
        base_price = rnd.choice([2.5, 6, 9.9, 15, 24, 39, 59, 89])
        search_url = f"https://www.amazon.it/s?k={quote_plus(query)}"
        results = []
        for i in range(max(1, min(10, max_results))):
            price = round(base_price * rnd.uniform(0.55, 1.9), 2)
            reviews = int(rnd.choice([0, 3, 12, 80, 350, 1200, 5400]) * rnd.uniform(0.7, 1.3))
            rating = round(rnd.uniform(3.4, 5.0), 1) if reviews else None
            available = rnd.random() > 0.1
            days = rnd.choice([1, 1, 2, 3, 5, 12, 21]) if available else None
            prime = available and days is not None and days <= 2 and rnd.random() > 0.3
            text = ("Non disponibile" if not available
                    else "Consegna domani" if days == 1
                    else f"Di solito spedito entro {days} giorni")
            results.append(SearchResult(
                asin=f"DEMO{seed % 100000:05d}{i}",
                title=f"{query} – {rnd.choice(BRANDS)} {rnd.choice(VARIANTS)}",
                url=search_url,
                price=price,
                rating=rating,
                review_count=reviews,
                available=available,
                availability_text=text,
                delivery_days=days,
                is_prime=prime,
                is_demo=True,
            ))
        return results
