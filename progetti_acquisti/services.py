"""Logica applicativa: collega database, provider di ricerca, scoring, ottimizzatore e carrello."""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor

from . import scoring
from .cart import CartItem, add_to_cart_urls, cart_summary, single_item_url
from .config import EnvConfig
from .db import Database, now_iso
from .optimizer import ComponentInput, plan
from .search_provider import CachedSearchProvider, SearchError

log = logging.getLogger(__name__)

_QTY_PREFIX = re.compile(r"^\s*(\d{1,4})\s*(?:x|pz\.?|pezzi|pcs)?\s+(.+)$", re.IGNORECASE)
_QTY_SUFFIX = re.compile(r"^(.+?)\s+(?:x\s*(\d{1,4})|(\d{1,4})\s*(?:pz\.?|pezzi|pcs))\s*$", re.IGNORECASE)


def parse_component_line(line: str) -> tuple[str, int]:
    """'3 viti M4 da 20 mm' -> ('viti M4 da 20 mm', 3); 'kit Arduino Uno' -> ('kit Arduino Uno', 1)."""
    text = line.strip().lstrip("-*•").strip()
    m = _QTY_PREFIX.match(text)
    if m:
        return m.group(2).strip(), max(1, int(m.group(1)))
    m = _QTY_SUFFIX.match(text)
    if m:
        return m.group(1).strip(), max(1, int(m.group(2) or m.group(3)))
    return text, 1


class AppService:
    def __init__(self, db: Database, provider: CachedSearchProvider, env: EnvConfig):
        self.db = db
        self.provider = provider
        self.env = env

    # ---------- componenti ----------
    def add_components(self, project_id: int, text: str) -> list[dict]:
        added = []
        for line in text.splitlines():
            if not line.strip():
                continue
            query, qty = parse_component_line(line)
            if query:
                added.append(self.db.add_component(project_id, query, qty))
        return added

    # ---------- ricerca ----------
    def search_component(self, component_id: int, force: bool = False) -> dict:
        comp = self.db.get_component(component_id)
        if not comp:
            raise KeyError(component_id)
        settings = self.db.get_settings()
        max_results = int(min(10, max(5, settings.get("max_results", 8))))
        try:
            results = self.provider.search(comp["query"], max_results, force=force)
        except SearchError as exc:
            log.error("Ricerca fallita per '%s': %s", comp["query"], exc)
            return self.db.update_component(component_id, last_error=str(exc))  # type: ignore[return-value]
        except Exception as exc:  # noqa: BLE001 - errore imprevisto: lo mostriamo senza crash
            log.exception("Errore imprevisto nella ricerca di '%s'", comp["query"])
            return self.db.update_component(component_id, last_error=f"Errore imprevisto: {exc}")  # type: ignore[return-value]

        scored = scoring.score_candidates([r.to_dict() for r in results][:max_results], settings)
        self.db.replace_candidates(component_id, scored)
        status = comp["status"]
        if status == "da_cercare" and scored:
            status = "trovato"
        self.db.update_component(component_id, status=status, last_error=None if scored else
                                 "Nessun risultato trovato", searched_at=now_iso())
        self.db.touch_project(comp["project_id"])
        return self.db.get_component(component_id)  # type: ignore[return-value]

    def search_project(self, project_id: int, only_missing: bool = True, force: bool = False) -> int:
        comps = [c for c in self.db.list_components(project_id)
                 if not only_missing or c["status"] == "da_cercare" or not self.db.list_candidates(c["id"])]
        # Il provider Amazon si autolimita a ~1 req/s; con il demo il parallelismo accelera.
        workers = 1 if not self.provider.is_demo else 4
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(lambda c: self.search_component(c["id"], force), comps))
        return len(comps)

    def rescore_all(self) -> None:
        settings = self.db.get_settings()
        for project in self.db.list_projects():
            for comp in self.db.list_components(project["id"]):
                cands = self.db.list_candidates(comp["id"])
                for c in scoring.score_candidates(cands, settings):
                    self.db.update_candidate_score(c["id"], c["score"], c["explanation"])

    # ---------- piano / vista progetto ----------
    def _component_inputs(self, comps: list[dict], cands_by_comp: dict[int, list[dict]]) -> list[ComponentInput]:
        return [
            ComponentInput(id=c["id"], name=c["query"], quantity=c["quantity"],
                           candidates=cands_by_comp[c["id"]], locked_candidate_id=c["locked_candidate_id"])
            for c in comps if not c["excluded"] and c["status"] != "acquistato" and cands_by_comp[c["id"]]
        ]

    def project_view(self, project_id: int) -> dict | None:
        project = self.db.get_project(project_id)
        if not project:
            return None
        comps = self.db.list_components(project_id)
        cands_by_comp = {c["id"]: self.db.list_candidates(c["id"]) for c in comps}
        result = plan(self._component_inputs(comps, cands_by_comp), project["mode"], project["budget"])

        # componenti cercati ma senza risultati: li segnaliamo comunque
        for c in comps:
            if not c["excluded"] and c["searched_at"] and not cands_by_comp[c["id"]] \
                    and c["query"] not in result.no_results:
                result.no_results.append(c["query"])

        items = []
        for c in comps:
            chosen = result.selections.get(c["id"])
            chosen_id = chosen["id"] if chosen else None
            if c["selected_candidate_id"] != chosen_id and c["status"] != "acquistato":
                self.db.update_component(c["id"], selected_candidate_id=chosen_id)
                c["selected_candidate_id"] = chosen_id
            c["candidates"] = cands_by_comp[c["id"]]
            if chosen:
                item = CartItem(chosen["asin"], c["quantity"], chosen["title"], chosen["price"],
                                chosen["url"], chosen["is_demo"])
                c["line_total"] = round(chosen["price"] * c["quantity"], 2)
                c["cart_url"] = single_item_url(item, self.env.marketplace, self.env.partner_tag or None)
                items.append(item)
            else:
                c["line_total"] = None
                c["cart_url"] = None

        return {
            "project": project,
            "components": comps,
            "plan": result.to_dict(),
            "cart": cart_summary(items),
        }

    # ---------- carrello ----------
    def build_cart(self, project_id: int) -> dict:
        view = self.project_view(project_id)
        if view is None:
            raise KeyError(project_id)
        items, comp_ids = [], []
        for c in view["components"]:
            if c["excluded"] or c["status"] == "acquistato" or not c["selected_candidate_id"]:
                continue
            cand = next(x for x in c["candidates"] if x["id"] == c["selected_candidate_id"])
            items.append(CartItem(cand["asin"], c["quantity"], cand["title"], cand["price"],
                                  cand["url"], cand["is_demo"]))
            comp_ids.append(c["id"])
        urls = add_to_cart_urls(items, self.env.marketplace, self.env.partner_tag or None)
        demo_items = [i.title for i in items if i.is_demo]
        for cid in comp_ids:
            self.db.update_component(cid, status="nel_carrello")
        return {
            "urls": urls,
            "items": [{"asin": i.asin, "title": i.title, "quantity": i.quantity, "price": i.price,
                       "url": i.url, "is_demo": i.is_demo} for i in items],
            "demo_items": demo_items,
            "summary": cart_summary(items),
        }
