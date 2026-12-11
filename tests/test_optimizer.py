from progetti_acquisti.optimizer import ComponentInput, optimize_budget, select_best


def c(id, price, score, title=None):
    return {"id": id, "price": price, "score": score, "title": title or f"cand {id}"}


def components():
    return [
        ComponentInput(1, "saldatore", 1, [c(11, 30, 80), c(12, 18, 65), c(13, 12, 40)]),
        ComponentInput(2, "viti M4", 3, [c(21, 2, 70), c(22, 1, 60)]),           # costo x3
        ComponentInput(3, "kit Arduino", 1, [c(31, 45, 85), c(32, 28, 72)]),
    ]


def test_best_mode_picks_highest_score():
    res = select_best(components())
    assert {k: v["id"] for k, v in res.selections.items()} == {1: 11, 2: 21, 3: 31}
    assert res.total == 30 + 6 + 45


def test_budget_sufficient_keeps_best_choices():
    res = optimize_budget(components(), budget=100)
    assert {k: v["id"] for k, v in res.selections.items()} == {1: 11, 2: 21, 3: 31}
    assert res.total == 81
    assert res.difference == 19
    assert res.within_budget
    assert not res.excluded_for_budget and not res.substitutions


def test_budget_tight_substitutes_cheaper_alternatives():
    res = optimize_budget(components(), budget=60)
    chosen = {k: v["id"] for k, v in res.selections.items()}
    assert all(v is not None for v in res.selections.values())  # tutti i componenti inclusi
    assert res.total <= 60
    # ottimo: 18 + 6 + 28 = 52 (score 207) batte 12 + 6 + 28 = 46 (score 182) ecc.
    assert chosen == {1: 12, 2: 21, 3: 32}
    assert {s["component"] for s in res.substitutions} == {"saldatore", "kit Arduino"}


def test_budget_insufficient_excludes_components_and_reports_gap():
    res = optimize_budget(components(), budget=35)
    assert res.total <= 35
    assert res.excluded_for_budget  # almeno un componente escluso
    min_needed = 12 + 3 + 28
    assert res.min_total_needed == min_needed
    assert any("Budget insufficiente" in m for m in res.messages)
    # con 35 € si coprono al massimo 2 componenti
    assert sum(1 for v in res.selections.values() if v) == 2


def test_budget_zero_excludes_everything():
    res = optimize_budget(components(), budget=0)
    assert res.total == 0
    assert all(v is None for v in res.selections.values())
    assert len(res.excluded_for_budget) == 3


def test_component_without_results_is_reported():
    comps = components() + [ComponentInput(4, "pezzo introvabile", 1, [])]
    res = optimize_budget(comps, budget=100)
    assert res.selections[4] is None
    assert "pezzo introvabile" in res.no_results
    assert "pezzo introvabile" not in res.excluded_for_budget
    assert res.total == 81


def test_candidates_without_price_are_ignored():
    comps = [ComponentInput(1, "x", 1, [c(11, None, 99), c(12, 10, 50)])]
    assert optimize_budget(comps, 50).selections[1]["id"] == 12
    assert select_best(comps).selections[1]["id"] == 12


def test_locked_candidate_is_respected():
    comps = components()
    comps[0].locked_candidate_id = 13
    res = optimize_budget(comps, budget=100)
    assert res.selections[1]["id"] == 13


def test_no_budget_falls_back_to_best():
    res = optimize_budget(components(), budget=None)
    assert res.total == 81
    assert "Nessun budget" in res.messages[0]


def test_optimizer_is_exact_against_brute_force():
    import itertools
    import random

    rnd = random.Random(42)
    for _ in range(30):
        comps = [ComponentInput(i, f"c{i}", rnd.randint(1, 3),
                                [c(i * 10 + j, round(rnd.uniform(1, 40), 2), round(rnd.uniform(20, 95), 1))
                                 for j in range(rnd.randint(1, 4))]) for i in range(1, 5)]
        budget = rnd.uniform(10, 150)
        res = optimize_budget(comps, budget)
        best = None
        for combo in itertools.product(*[[None] + comp.candidates for comp in comps]):
            cost = sum(comp.cost(x) for comp, x in zip(comps, combo) if x)
            if cost > budget + 1e-9:
                continue
            val = (sum(1 for x in combo if x), round(sum(x["score"] for x in combo if x), 6))
            best = val if best is None or val > best else best
        got = (sum(1 for v in res.selections.values() if v),
               round(sum(v["score"] for v in res.selections.values() if v), 6))
        assert got == best
