"""Generazione dei link "Aggiungi al carrello" di Amazon.

La PA-API 5.0 non offre più le operazioni Cart* (CartCreate esisteva solo nella PA-API 4),
quindi si usa il modulo HTML documentato da Amazon per gli Associates:

  https://www.amazon.it/gp/aws/cart/add.html?ASIN.1=...&Quantity.1=...&AssociateTag=...

Aprendo il link, Amazon mostra una pagina di conferma: l'utente aggiunge gli articoli al
proprio carrello e completa l'acquisto manualmente. L'app non acquista MAI nulla da sola.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode

# Limite prudenziale di articoli per singolo link.
MAX_ITEMS_PER_LINK = 20


@dataclass
class CartItem:
    asin: str
    quantity: int
    title: str = ""
    price: float | None = None
    url: str = ""
    is_demo: bool = False


def add_to_cart_urls(items: list[CartItem], marketplace: str = "www.amazon.it",
                     associate_tag: str | None = None) -> list[str]:
    """Uno o più link (a blocchi di MAX_ITEMS_PER_LINK) che aggiungono gli ASIN al carrello."""
    real = [i for i in items if not i.is_demo and i.asin]
    urls = []
    for start in range(0, len(real), MAX_ITEMS_PER_LINK):
        chunk = real[start:start + MAX_ITEMS_PER_LINK]
        params: list[tuple[str, str]] = []
        for n, item in enumerate(chunk, start=1):
            params.append((f"ASIN.{n}", item.asin))
            params.append((f"Quantity.{n}", str(max(1, int(item.quantity)))))
        if associate_tag:
            params.append(("AssociateTag", associate_tag))
        urls.append(f"https://{marketplace}/gp/aws/cart/add.html?{urlencode(params)}")
    return urls


def single_item_url(item: CartItem, marketplace: str = "www.amazon.it",
                    associate_tag: str | None = None) -> str:
    if item.is_demo:
        return item.url
    return add_to_cart_urls([item], marketplace, associate_tag)[0]


def cart_summary(items: list[CartItem]) -> dict:
    total = round(sum((i.price or 0) * i.quantity for i in items), 2)
    return {"count": len(items), "pieces": sum(i.quantity for i in items), "total": total}
