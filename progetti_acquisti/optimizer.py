"""Selezione dei candidati: modalità "Migliore qualità/prezzo" e modalità "Budget".

La modalità budget è un *knapsack a scelta multipla*: per ogni componente si sceglie al più
un candidato (costo = prezzo x quantità, valore = score). Obiettivo, in ordine lessicografico:
  1. includere il maggior numero possibile di componenti;
  2. a parità, massimizzare lo score totale;
  3. a parità, spendere meno.
Si risolve in modo esatto con una programmazione dinamica sulla frontiera di Pareto
(costo, valore): dopo ogni componente si tengono solo gli stati non dominati, quindi le
dimensioni restano piccole anche con budget alti (pochi componenti x <=10 candidati).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .scoring import fmt_eur


@dataclass
class ComponentInput:
    id: int
    name: str
    quantity: int
    candidates: list[dict]           # ogni candidato: almeno id, price, score
    locked_candidate_id: int | None = None

    def priced(self) -> list[dict]:
        cands = [c for c in self.candidates if c.get("price") is not None and c["price"] > 0]
        if self.locked_candidate_id is not None:
            locked = [c for c in cands if c["id"] == self.locked_candidate_id]
            if locked:
                return locked
        return cands

    def best(self) -> dict | None:
        cands = self.priced()
        return max(cands, key=lambda c: c["score"]) if cands else None

    def cheapest(self) -> dict | None:
        cands = self.priced()
        return min(cands, key=lambda c: c["price"]) if cands else None

    def cost(self, cand: dict) -> float:
        return round(cand["price"] * self.quantity, 2)


@dataclass
class PlanResult:
    mode: str
    selections: dict[int, dict | None]
    total: float
    budget: float | None
    score_total: float
    no_results: list[str] = field(default_factory=list)
    excluded_for_budget: list[str] = field(default_factory=list)
    substitutions: list[dict] = field(default_factory=list)
    min_total_needed: float | None = None
    messages: list[str] = field(default_factory=list)

    @property
    def difference(self) -> float | None:
        return None if self.budget is None else round(self.budget - self.total, 2)

    @property
    def within_budget(self) -> bool | None:
        return None if self.budget is None else self.total <= self.budget + 1e-9

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "selections": {str(k): (v["id"] if v else None) for k, v in self.selections.items()},
            "total": self.total,
            "budget": self.budget,
            "difference": self.difference,
            "within_budget": self.within_budget,
            "score_total": round(self.score_total, 1),
            "no_results": self.no_results,
            "excluded_for_budget": self.excluded_for_budget,
            "substitutions": self.substitutions,
            "min_total_needed": self.min_total_needed,
            "messages": self.messages,
        }


def _min_total(components: list[ComponentInput]) -> float:
    return round(sum(c.cost(c.cheapest()) for c in components if c.cheapest()), 2)


def select_best(components: list[ComponentInput], budget: float | None = None) -> PlanResult:
    """Per ogni componente prende il candidato con lo score più alto (o quello bloccato)."""
    selections: dict[int, dict | None] = {}
    no_results: list[str] = []
    total = 0.0
    score_total = 0.0
    for comp in components:
        best = comp.best()
        selections[comp.id] = best
        if best is None:
            no_results.append(comp.name)
            continue
        total += comp.cost(best)
        score_total += best["score"]
    total = round(total, 2)
    res = PlanResult("best", selections, total, budget, score_total, no_results=no_results,
                     min_total_needed=_min_total(components))
    if no_results:
        res.messages.append("Nessun risultato con prezzo per: " + ", ".join(no_results))
    if budget is not None and total > budget:
        res.messages.append(
            f"Il totale supera il budget di {fmt_eur(total - budget)}: prova la modalità Budget."
        )
    return res


def optimize_budget(components: list[ComponentInput], budget: float | None) -> PlanResult:
    """Massimizza (componenti inclusi, score totale) senza superare il budget."""
    if budget is None:
        res = select_best(components)
        res.mode = "budget"
        res.messages.insert(0, "Nessun budget impostato: uso la modalità Migliore qualità/prezzo.")
        return res

    budget_c = int(round(budget * 100))
    # Stato: (costo_cent, n_inclusi, score_tot, scelte)
    states: list[tuple[int, int, float, tuple]] = [(0, 0, 0.0, ())]
    no_results: list[str] = []
    active: list[ComponentInput] = []

    for comp in components:
        options = comp.priced()
        if not options:
            no_results.append(comp.name)
            continue
        active.append(comp)
        new_states = []
        for cost, n, sc, choices in states:
            new_states.append((cost, n, sc, choices + (None,)))  # componente escluso
            for cand in options:
                c_cost = int(round(comp.cost(cand) * 100))
                if cost + c_cost <= budget_c:
                    new_states.append((cost + c_cost, n + 1, sc + cand["score"], choices + (cand,)))
        # frontiera di Pareto: costo crescente, si tiene solo chi migliora il valore
        new_states.sort(key=lambda s: (s[0], -s[1], -s[2]))
        pruned, best_val = [], None
        for s in new_states:
            val = (s[1], round(s[2], 6))
            if best_val is None or val > best_val:
                pruned.append(s)
                best_val = val
        states = pruned

    best_state = max(states, key=lambda s: (s[1], round(s[2], 6), -s[0]))
    cost_c, _, score_total, choices = best_state

    selections: dict[int, dict | None] = {c.id: None for c in components}
    excluded: list[str] = []
    substitutions: list[dict] = []
    for comp, chosen in zip(active, choices):
        selections[comp.id] = chosen
        if chosen is None:
            excluded.append(comp.name)
            continue
        top = comp.best()
        if top and top["id"] != chosen["id"]:
            substitutions.append({
                "component": comp.name,
                "best_title": top.get("title", ""),
                "chosen_title": chosen.get("title", ""),
                "saving": round(comp.cost(top) - comp.cost(chosen), 2),
            })

    min_needed = _min_total(components)
    res = PlanResult("budget", selections, round(cost_c / 100, 2), budget, score_total,
                     no_results=no_results, excluded_for_budget=excluded, substitutions=substitutions,
                     min_total_needed=min_needed)
    if excluded:
        res.messages.append(
            f"Budget insufficiente: servono almeno {fmt_eur(min_needed)} per includere tutti i componenti "
            f"(mancano {fmt_eur(min_needed - budget)}). Esclusi: " + ", ".join(excluded) + "."
        )
    if substitutions:
        res.messages.append(
            "Sostituiti con alternative più economiche: " + ", ".join(s["component"] for s in substitutions) + "."
        )
    if no_results:
        res.messages.append("Nessun risultato con prezzo per: " + ", ".join(no_results))
    if not excluded and not substitutions and not no_results:
        res.messages.append("Il budget è sufficiente per la scelta migliore di ogni componente.")
    return res


def plan(components: list[ComponentInput], mode: str, budget: float | None) -> PlanResult:
    return optimize_budget(components, budget) if mode == "budget" else select_best(components, budget)
