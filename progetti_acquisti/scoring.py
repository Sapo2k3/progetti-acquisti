"""Calcolo dello score qualità/prezzo dei candidati di un componente.

score = 100 * (w_r * S_rating + w_p * S_prezzo + w_a * S_disponibilità) / (w_r + w_p + w_a)
        + bonus Prime
        (x penalità se il prodotto non è disponibile)

* S_rating: media bayesiana  (v·R + m·C) / (v + m)  riportata su 0..1 con (B - 1) / 4,
  dove v = n. recensioni, R = media del prodotto, C = media a priori, m = peso del priore.
* S_prezzo: 0.5 - 0.5·log2(prezzo / mediana), limitato a 0..1
  (alla mediana = 0.5, metà prezzo = 1, doppio prezzo = 0).
* S_disponibilità: in base ai giorni di consegna stimati (sconosciuto = 0.6, non disponibile = 0).
"""
from __future__ import annotations

import math
from statistics import median
from typing import Any


# ---------- formattazione italiana ----------
def fmt_int(n: int | float) -> str:
    return f"{int(n):,}".replace(",", ".")


def fmt_eur(x: float) -> str:
    s = f"{x:,.2f}"  # 1,234.50
    return s.replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def fmt_dec(x: float, digits: int = 1) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


# ---------- componenti dello score ----------
def bayesian_rating(rating: float | None, count: int | None, prior: float, m: float) -> float:
    v = max(0, int(count or 0))
    if rating is None or v == 0:
        return prior
    return (v * rating + m * prior) / (v + m)


def rating_score(rating: float | None, count: int | None, prior: float = 4.0, m: float = 50) -> float:
    b = bayesian_rating(rating, count, prior, m)
    return min(1.0, max(0.0, (b - 1.0) / 4.0))


def price_score(price: float | None, median_price: float | None) -> float:
    if price is None or price <= 0 or not median_price:
        return 0.0
    ratio = price / median_price
    return min(1.0, max(0.0, 0.5 - 0.5 * math.log2(ratio)))


def availability_score(available: bool | None, delivery_days: int | None) -> float:
    if available is False:
        return 0.0
    if delivery_days is None:
        return 0.6
    if delivery_days <= 2:
        return 1.0
    if delivery_days <= 5:
        return 0.8
    if delivery_days <= 10:
        return 0.5
    return 0.2


def candidate_median_price(candidates: list[dict]) -> float | None:
    prices = [c["price"] for c in candidates if c.get("price") and c["price"] > 0]
    return median(prices) if prices else None


# ---------- spiegazione ----------
def _label(score: float) -> str:
    if score >= 75:
        return "Ottimo rapporto"
    if score >= 60:
        return "Buon rapporto"
    if score >= 45:
        return "Discreto"
    return "Poco conveniente"


def explain(c: dict, score: float, median_price: float | None) -> str:
    parts: list[str] = []
    if c.get("rating") is not None and c.get("review_count"):
        parts.append(f"{fmt_dec(c['rating'])}★ su {fmt_int(c['review_count'])} recensioni")
    else:
        parts.append("nessuna recensione")
    price = c.get("price")
    if price:
        txt = f"a {fmt_eur(price)}"
        if median_price:
            diff = (price - median_price) / median_price * 100
            if abs(diff) < 3:
                txt += ", in linea con la mediana"
            else:
                txt += f", {abs(round(diff))}% {'sotto' if diff < 0 else 'sopra'} la mediana"
        parts.append(txt)
    else:
        parts.append("prezzo non disponibile")

    extra: list[str] = []
    if c.get("available") is False:
        extra.append("non disponibile")
    elif c.get("delivery_days") is not None:
        d = c["delivery_days"]
        extra.append("consegna in 1 giorno" if d == 1 else f"consegna in ~{d} giorni")
    if c.get("is_prime"):
        extra.insert(0, "Prime")
    head = f"{_label(score)}: {parts[0]} {parts[1]}"
    return head + (" · " + ", ".join(extra) if extra else "")


# ---------- API principale ----------
def score_candidate(c: dict, median_price: float | None, settings: dict[str, float]) -> dict[str, Any]:
    w_r = max(0.0, settings.get("weight_rating", 0.5))
    w_p = max(0.0, settings.get("weight_price", 0.35))
    w_a = max(0.0, settings.get("weight_availability", 0.15))
    total_w = (w_r + w_p + w_a) or 1.0

    s_r = rating_score(c.get("rating"), c.get("review_count"),
                       settings.get("bayes_prior_rating", 4.0), settings.get("bayes_min_reviews", 50))
    s_p = price_score(c.get("price"), median_price)
    s_a = availability_score(c.get("available"), c.get("delivery_days"))

    score = 100.0 * (w_r * s_r + w_p * s_p + w_a * s_a) / total_w
    if c.get("is_prime"):
        score += settings.get("prime_bonus", 3.0)
    if c.get("available") is False:
        score *= settings.get("unavailable_penalty", 0.4)
    score = round(max(0.0, score), 1)
    return {
        "score": score,
        "explanation": explain(c, score, median_price),
        "breakdown": {"rating": round(s_r, 3), "price": round(s_p, 3), "availability": round(s_a, 3)},
    }


def score_candidates(candidates: list[dict], settings: dict[str, float]) -> list[dict]:
    """Restituisce i candidati (copie) con score/explanation, ordinati per score decrescente."""
    med = candidate_median_price(candidates)
    out = []
    for c in candidates:
        scored = dict(c)
        scored.update(score_candidate(c, med, settings))
        out.append(scored)
    out.sort(key=lambda x: x["score"], reverse=True)
    return out
