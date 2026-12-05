"""Web app and JSON API."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib import resources
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field

from . import config, dsl, llm, render, textparse
from .db import RecipeStore, StoredRecipe

STATIC = Path(str(resources.files("recipe_formatter") / "static"))


class RecipeIn(BaseModel):
    source_text: str = ""
    structure: str = ""


class RecipePatch(BaseModel):
    source_text: str | None = None
    structure: str | None = None


class ParseIn(BaseModel):
    text: str
    method: str = "heuristic"  # "heuristic" | "llm"
    model: str | None = Field(None, max_length=200)  # Ollama model; None uses the default


class PreviewIn(BaseModel):
    structure: str


def _parse_structure(structure: str):
    try:
        return dsl.parse(structure)
    except dsl.DSLError as e:
        raise HTTPException(422, f"structure: {e}") from e


def _title_of(structure: str) -> str:
    return _parse_structure(structure).title or "Untitled recipe"


def _safe_name(title: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower() or "recipe"


def _out(r: StoredRecipe) -> dict:
    return r.__dict__


def create_app(db_path: str | Path | None = None, allowed_hosts: list[str] | None = None) -> FastAPI:
    store = RecipeStore(db_path if db_path is not None else config.db_path())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        store.close()

    app = FastAPI(title="Recipe Formatter", lifespan=lifespan)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=allowed_hosts if allowed_hosts is not None else config.allowed_hosts(),
    )
    app.state.store = store

    def get_or_404(recipe_id: int) -> StoredRecipe:
        r = store.get(recipe_id)
        if r is None:
            raise HTTPException(404, "recipe not found")
        return r

    # --- CRUD ---------------------------------------------------------------

    @app.get("/api/recipes")
    def list_recipes(q: str = ""):
        return [
            {"id": r.id, "title": r.title, "updated_at": r.updated_at}
            for r in store.list(q)
        ]

    @app.post("/api/recipes", status_code=201)
    def create_recipe(body: RecipeIn):
        structure = body.structure
        if not structure.strip():
            if not body.source_text.strip():
                raise HTTPException(422, "provide source_text or structure")
            structure = dsl.dump(textparse.parse_text(body.source_text))
        return _out(store.create(_title_of(structure), body.source_text, structure))

    @app.get("/api/recipes/{recipe_id}")
    def read_recipe(recipe_id: int):
        return _out(get_or_404(recipe_id))

    @app.put("/api/recipes/{recipe_id}")
    def update_recipe(recipe_id: int, body: RecipePatch):
        get_or_404(recipe_id)
        title = _title_of(body.structure) if body.structure is not None else None
        r = store.update(recipe_id, title=title, source_text=body.source_text,
                         structure=body.structure)
        return _out(r)  # type: ignore[arg-type]

    @app.delete("/api/recipes/{recipe_id}", status_code=204)
    def delete_recipe(recipe_id: int):
        if not store.delete(recipe_id):
            raise HTTPException(404, "recipe not found")
        return Response(status_code=204)

    # --- parsing and preview --------------------------------------------------

    @app.post("/api/parse")
    def parse(body: ParseIn):
        if body.method == "llm":
            try:
                _, structure = llm.parse_with_llm(body.text, model=body.model)
                return {"structure": structure, "method": "llm"}
            except llm.LLMError as e:
                structure = dsl.dump(textparse.parse_text(body.text))
                return {"structure": structure, "method": "heuristic", "warning": str(e)}
        return {"structure": dsl.dump(textparse.parse_text(body.text)), "method": "heuristic"}

    @app.post("/api/preview")
    def preview(body: PreviewIn):
        svg = render.render_svg(_parse_structure(body.structure))
        return Response(svg, media_type="image/svg+xml")

    @app.get("/api/config")
    def get_config():
        return {"llm_enabled": bool(config.ollama_url()), "llm_model": config.ollama_model()}

    @app.get("/api/models")
    def list_models():
        """Models the AI button can use; an empty list (with the reason) if Ollama can't say."""
        try:
            return {"models": llm.list_models()}
        except llm.LLMError as e:
            return {"models": [], "error": str(e)}

    # --- exports ----------------------------------------------------------------

    def _download(data: bytes, fmt: str, name: str, inline: bool) -> Response:
        disp = "inline" if inline else "attachment"
        return Response(
            data,
            media_type=render.MEDIA_TYPES[fmt],
            headers={"Content-Disposition": f'{disp}; filename="{name}.{fmt}"'},
        )

    @app.get("/api/recipes/{recipe_id}/card.{fmt}")
    def export_card(recipe_id: int, fmt: str, scale: float = Query(2.0, gt=0, le=8),
                    inline: bool = False):
        if fmt not in render.FORMATS:
            raise HTTPException(404, f"format must be one of {render.FORMATS}")
        r = get_or_404(recipe_id)
        svg = render.render_svg(_parse_structure(r.structure))
        return _download(render.export(svg, fmt, scale), fmt, _safe_name(r.title), inline)

    def _sheet_pages(ids: str, per_page: int, paper: str, landscape: bool, cut_lines: bool):
        try:
            id_list = [int(x) for x in ids.split(",") if x.strip()]
        except ValueError as e:
            raise HTTPException(422, "ids must be comma-separated integers") from e
        if not id_list:
            raise HTTPException(422, "no recipes selected")
        recipes = [_parse_structure(get_or_404(i).structure) for i in id_list]
        try:
            return render.render_sheets(recipes, per_page, paper, landscape, cut_lines)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @app.get("/api/sheet.{fmt}")
    def export_sheet(
        fmt: str,
        ids: str,
        per_page: int = 4,
        paper: str = "letter",
        landscape: bool = False,
        cut_lines: bool = True,
        page: int = Query(1, ge=1, description="page number for svg/png/jpg"),
        inline: bool = False,
    ):
        if fmt not in render.FORMATS:
            raise HTTPException(404, f"format must be one of {render.FORMATS}")
        pages = _sheet_pages(ids, per_page, paper, landscape, cut_lines)
        if fmt == "pdf":
            return _download(render.sheets_pdf(pages), fmt, "recipe-cards", inline)
        if page > len(pages):
            raise HTTPException(404, f"sheet has {len(pages)} page(s)")
        data = render.export(pages[page - 1], fmt, scale=1.0 if fmt == "svg" else 2.0)
        return _download(data, fmt, f"recipe-cards-p{page}", inline)

    @app.get("/print", response_class=HTMLResponse)
    def print_view(ids: str, per_page: int = 4, paper: str = "letter",
                   landscape: bool = False, cut_lines: bool = True):
        pages = _sheet_pages(ids, per_page, paper, landscape, cut_lines)
        size = f"{paper} {'landscape' if landscape else 'portrait'}"
        body = "\n".join(f'<div class="page">{p}</div>' for p in pages)
        return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Recipe cards</title>
<style>
@page {{ size: {size}; margin: 0; }}
body {{ margin: 0; background: #888; }}
.page {{ background: white; margin: 16px auto; width: fit-content; box-shadow: 0 2px 8px #0005; }}
.page svg {{ display: block; }}
@media print {{ body {{ background: none; }} .page {{ margin: 0; box-shadow: none; break-after: page; }} }}
</style></head><body onload="window.print()">{body}</body></html>"""

    # --- frontend ------------------------------------------------------------

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
