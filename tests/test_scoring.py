import math

from progetti_acquisti.config import DEFAULT_SETTINGS
from progetti_acquisti.scoring import (
    availability_score,
    bayesian_rating,
    fmt_eur,
    fmt_int,
    price_score,
    rating_score,
    score_candidates,
)

S = dict(DEFAULT_SETTINGS)


def cand(id, price=10.0, rating=4.5, reviews=500, available=True, days=2, prime=False):
    return {"id": id, "asin": f"A{id}", "title": f"Prodotto {id}", "price": price, "rating": rating,
            "review_count": reviews, "available": available, "delivery_days": days, "is_prime": prime}


def test_bayes_few_perfect_reviews_lose_to_many_good_ones():
    few = rating_score(5.0, 5, prior=4.0, m=50)
    many = rating_score(4.6, 5000, prior=4.0, m=50)
    assert many > few


def test_bayes_no_reviews_equals_prior():
    assert bayesian_rating(None, 0, 4.0, 50) == 4.0
    assert bayesian_rating(5.0, 0, 4.0, 50) == 4.0


def test_bayes_converges_to_real_rating_with_many_reviews():
    assert math.isclose(bayesian_rating(4.8, 100000, 4.0, 50), 4.8, abs_tol=0.01)


def test_price_score_relative_to_median():
    assert price_score(10, 10) == 0.5
    assert price_score(5, 10) == 1.0
    assert price_score(20, 10) == 0.0
    assert price_score(7, 10) > price_score(13, 10)
    assert price_score(None, 10) == 0.0


def test_availability_score_penalises_slow_or_unavailable():
    assert availability_score(True, 1) == 1.0
    assert availability_score(True, 1) > availability_score(True, 7) > availability_score(True, 20)
    assert availability_score(False, None) == 0.0
    assert availability_score(None, None) == 0.6


def test_ranking_prefers_reliable_cheaper_product():
    cands = [
        cand(1, price=9, rating=4.7, reviews=1200, prime=True, days=1),
        cand(2, price=9, rating=5.0, reviews=5),
        cand(3, price=25, rating=4.7, reviews=1200),
        cand(4, price=12, rating=4.4, reviews=300),
    ]
    ranked = score_candidates(cands, S)
    assert ranked[0]["id"] == 1
    assert [c["score"] for c in ranked] == sorted([c["score"] for c in ranked], reverse=True)


def test_unavailable_is_penalised():
    a = score_candidates([cand(1), cand(2, available=False, days=None)], S)
    by_id = {c["id"]: c for c in a}
    assert by_id[2]["score"] < by_id[1]["score"] * 0.6


def test_explanation_is_readable_italian():
    ranked = score_candidates([cand(1, price=9, rating=4.7, reviews=1200, prime=True, days=1),
                               cand(2, price=13), cand(3, price=15)], S)
    text = next(c for c in ranked if c["id"] == 1)["explanation"]
    assert "4,7★ su 1.200 recensioni" in text
    assert "9,00 €" in text
    assert "31% sotto la mediana" in text
    assert "Prime" in text


def test_weights_are_configurable():
    cheap_bad = cand(1, price=5, rating=3.5, reviews=400)
    pricey_good = cand(2, price=20, rating=4.9, reviews=4000)
    price_heavy = dict(S, weight_rating=0.05, weight_price=1.0, weight_availability=0)
    rating_heavy = dict(S, weight_rating=1.0, weight_price=0.05, weight_availability=0)
    assert score_candidates([cheap_bad, pricey_good], price_heavy)[0]["id"] == 1
    assert score_candidates([cheap_bad, pricey_good], rating_heavy)[0]["id"] == 2


def test_italian_formatting():
    assert fmt_int(1200) == "1.200"
    assert fmt_eur(1234.5) == "1.234,50 €"
