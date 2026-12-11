"""API REST (FastAPI) e pagina web statica."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import DEFAULT_SETTINGS, EnvConfig, load_env
from .db import STATUSES, Database
from .search_provider import build_provider
from .services import AppService

log = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent / "static"


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    budget: Optional[float] = Field(default=None, ge=0)
    notes: str = ""
    mode: Literal["best", "budget"] = "best"


class ProjectPatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = None
    budget: Optional[float] = Field(default=None, ge=0)
    clear_budget: bool = False
    notes: Optional[str] = None
    mode: Optional[Literal["best", "budget"]] = None


class ComponentsIn(BaseModel):
    text: str = Field(min_length=1)
    search_now: bool = True


class ComponentPatch(BaseModel):
    query: Optional[str] = Field(default=None, min_length=1)
    quantity: Optional[int] = Field(default=None, ge=1, le=9999)
    status: Optional[str] = None
    excluded: Optional[bool] = None


class SelectIn(BaseModel):
    candidate_id: Optional[int] = None  # None = torna alla scelta automatica


def create_app(env: EnvConfig | None = None, db: Database | None = None) -> FastAPI:
    env = env or load_env()
    db = db or Database(env.db_path)
    provider = build_provider(env, db)
    svc = AppService(db, provider, env)

    app = FastAPI(title="Progetti & Acquisti")
    app.state.svc = svc
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    def view_or_404(project_id: int) -> dict:
        view = svc.project_view(project_id)
        if view is None:
            raise HTTPException(404, "Progetto non trovato")
        return view

    def component_or_404(component_id: int) -> dict:
        comp = db.get_component(component_id)
        if not comp:
            raise HTTPException(404, "Componente non trovato")
        return comp

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/status")
    def status() -> dict:
        return {"provider": provider.name, "demo": provider.is_demo, "marketplace": env.marketplace,
                "cache_hours": env.cache_hours, "statuses": STATUSES}

    # ----- progetti -----
    @app.get("/api/projects")
    def list_projects() -> list[dict]:
        return db.list_projects()

    @app.post("/api/projects")
    def create_project(body: ProjectIn) -> dict:
        p = db.create_project(body.name.strip(), body.description, body.budget, body.notes, body.mode)
        log.info("Creato progetto %s '%s'", p["id"], p["name"])
        return p

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: int) -> dict:
        return view_or_404(project_id)

    @app.put("/api/projects/{project_id}")
    def update_project(project_id: int, body: ProjectPatch) -> dict:
        view_or_404(project_id)
        fields = body.model_dump(exclude_none=True, exclude={"clear_budget"})
        if body.clear_budget:
            fields["budget"] = None
        db.update_project(project_id, **fields)
        return view_or_404(project_id)

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: int) -> dict:
        view_or_404(project_id)
        db.delete_project(project_id)
        return {"ok": True}

    # ----- componenti -----
    @app.post("/api/projects/{project_id}/components")
    def add_components(project_id: int, body: ComponentsIn) -> dict:
        view_or_404(project_id)
        added = svc.add_components(project_id, body.text)
        if body.search_now:
            for c in added:
                svc.search_component(c["id"])
        return view_or_404(project_id)

    @app.post("/api/projects/{project_id}/search")
    def search_project(project_id: int, force: bool = False) -> dict:
        view_or_404(project_id)
        svc.search_project(project_id, only_missing=not force, force=force)
        return view_or_404(project_id)

    @app.put("/api/components/{component_id}")
    def update_component(component_id: int, body: ComponentPatch) -> dict:
        comp = component_or_404(component_id)
        fields = body.model_dump(exclude_none=True)
        if "status" in fields and fields["status"] not in STATUSES:
            raise HTTPException(422, "Stato non valido")
        if "excluded" in fields:
            fields["excluded"] = int(fields["excluded"])
        query_changed = "query" in fields and fields["query"] != comp["query"]
        if query_changed:
            fields["status"] = "da_cercare"
        db.update_component(component_id, **fields)
        if query_changed:
            svc.search_component(component_id)
        return view_or_404(comp["project_id"])

    @app.delete("/api/components/{component_id}")
    def delete_component(component_id: int) -> dict:
        comp = component_or_404(component_id)
        db.delete_component(component_id)
        return view_or_404(comp["project_id"])

    @app.post("/api/components/{component_id}/search")
    def search_component(component_id: int, force: bool = True) -> dict:
        comp = component_or_404(component_id)
        svc.search_component(component_id, force=force)
        return view_or_404(comp["project_id"])

    @app.post("/api/components/{component_id}/select")
    def select_candidate(component_id: int, body: SelectIn) -> dict:
        comp = component_or_404(component_id)
        if body.candidate_id is not None:
            cand = db.get_candidate(body.candidate_id)
            if not cand or cand["component_id"] != component_id:
                raise HTTPException(404, "Candidato non trovato per questo componente")
        db.update_component(component_id, locked_candidate_id=body.candidate_id)
        return view_or_404(comp["project_id"])

    # ----- carrello -----
    @app.post("/api/projects/{project_id}/cart")
    def build_cart(project_id: int) -> dict:
        view_or_404(project_id)
        cart = svc.build_cart(project_id)
        return {"cart": cart, "view": view_or_404(project_id)}

    # ----- impostazioni -----
    @app.get("/api/settings")
    def get_settings() -> dict:
        return {"values": db.get_settings(), "defaults": DEFAULT_SETTINGS}

    @app.put("/api/settings")
    def save_settings(body: dict[str, float]) -> dict:
        unknown = set(body) - set(DEFAULT_SETTINGS)
        if unknown:
            raise HTTPException(422, f"Impostazioni sconosciute: {', '.join(sorted(unknown))}")
        if any(v < 0 for v in body.values()):
            raise HTTPException(422, "I valori non possono essere negativi")
        db.save_settings(body)
        svc.rescore_all()
        return {"values": db.get_settings(), "defaults": DEFAULT_SETTINGS}

    @app.post("/api/cache/clear")
    def clear_cache() -> dict:
        return {"removed": db.cache_clear()}

    return app
