"""Gateway routes for Recipes Hub, Household Budget & Cloud Providers (Phase 5)."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import anyio
from fastapi import FastAPI, HTTPException, Request

from nadia.server.cloud_providers import (
    delete_cloud_provider,
    list_cloud_providers,
    save_cloud_provider,
)
from nadia.tools.household_tools import (
    add_expense,
    add_recipe_to_shopping_list,
    budget_summary,
    delete_expense,
    delete_recipe,
    import_receipt_text,
    load_expenses,
    load_recipes,
    save_structured_recipe,
    scale_recipe,
)


def register_household_routes(app: FastAPI) -> None:
    # --- Recipes Hub ---
    @app.get("/nadia/ui/recipes")
    async def recipes_list() -> dict[str, Any]:
        items = load_recipes()
        return {"count": len(items), "recipes": items}

    @app.post("/nadia/ui/recipes")
    async def recipes_create(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        title = str(body.get("title") or "").strip()
        if not title:
            raise HTTPException(status_code=400, detail="Provide 'title'.")
        item = save_structured_recipe(
            title=title,
            ingredients=body.get("ingredients") or [],
            instructions=body.get("instructions") or [],
            servings=int(body.get("servings") or 2),
            prep_time=str(body.get("prep_time") or ""),
            tags=body.get("tags") or [],
        )
        return {"status": "saved", "recipe": item}

    @app.delete("/nadia/ui/recipes/{recipe_id}")
    async def recipes_delete(recipe_id: str) -> dict[str, Any]:
        if not delete_recipe(recipe_id):
            raise HTTPException(status_code=404, detail="Recipe not found.")
        return {"status": "deleted", "id": recipe_id}

    @app.post("/nadia/ui/recipes/{recipe_id}/scale")
    async def recipes_scale(recipe_id: str, request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        scaled = scale_recipe(recipe_id, int(body.get("servings") or 2))
        if scaled is None:
            raise HTTPException(status_code=404, detail="Recipe not found.")
        return {"recipe": scaled}

    @app.post("/nadia/ui/recipes/{recipe_id}/to-shopping")
    async def recipes_to_shopping(recipe_id: str, request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        servings = int(body["servings"]) if body.get("servings") else None
        res = add_recipe_to_shopping_list(recipe_id, servings=servings)
        if not res.ok:
            raise HTTPException(status_code=404, detail=res.summary)
        return {"status": "added", "summary": res.summary, "data": res.data}

    # --- Household Budgeting ---
    @app.get("/nadia/ui/budget")
    async def budget_list(month: str = "") -> dict[str, Any]:
        items = load_expenses(month)
        return {"count": len(items), "expenses": items, "summary": budget_summary(month)}

    @app.get("/nadia/ui/budget/summary")
    async def budget_summary_route(month: str = "") -> dict[str, Any]:
        return budget_summary(month)

    @app.post("/nadia/ui/budget")
    async def budget_create(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        try:
            amount = float(body["amount"])
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Provide numeric 'amount'.") from exc
        entry = add_expense(
            amount=amount,
            category=str(body.get("category") or "general"),
            description=str(body.get("description") or ""),
            date=str(body.get("date") or ""),
            currency=str(body.get("currency") or "EUR"),
            recurring=bool(body.get("recurring", False)),
        )
        return {"status": "saved", "expense": entry}

    @app.delete("/nadia/ui/budget/{expense_id}")
    async def budget_delete(expense_id: str) -> dict[str, Any]:
        if not delete_expense(expense_id):
            raise HTTPException(status_code=404, detail="Expense not found.")
        return {"status": "deleted", "id": expense_id}

    @app.post("/nadia/ui/budget/receipt")
    async def budget_receipt_import(request: Request) -> dict[str, Any]:
        ct = (request.headers.get("content-type") or "").lower()
        category = "groceries"
        if "application/json" in ct:
            body: dict[str, Any] = await request.json()
            ocr_text = str(body.get("text") or "").strip()
            category = str(body.get("category") or "groceries").strip() or "groceries"
        else:
            raw = await request.body()
            if not raw:
                raise HTTPException(status_code=400, detail="Provide receipt JSON text or image.")
            suffix = ".png" if "png" in ct else (".webp" if "webp" in ct else ".jpg")
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
                tf.write(raw)
                tmp_path = Path(tf.name)
            try:
                from nadia_vision import SubprocessOcrWorker

                ocr_res = await anyio.to_thread.run_sync(
                    lambda: SubprocessOcrWorker().extract_text(tmp_path)
                )
                ocr_text = str(getattr(ocr_res, "text", ocr_res) or "").strip()
            except Exception as exc:
                raise HTTPException(status_code=500, detail=f"Receipt OCR failed: {exc}") from exc
            finally:
                tmp_path.unlink(missing_ok=True)
        entry = import_receipt_text(ocr_text, category=category)
        if entry is None:
            return {"status": "no_amount_found", "expense": None, "ocr_text": ocr_text[:400]}
        return {"status": "saved", "expense": entry, "ocr_text": ocr_text[:400]}

    # --- Opt-In Cloud Frontier LLM Providers ---
    @app.get("/nadia/ui/cloud-providers")
    async def cloud_list() -> dict[str, Any]:
        return {"providers": list_cloud_providers()}

    @app.post("/nadia/ui/cloud-providers")
    async def cloud_save(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        try:
            item = save_cloud_provider(
                str(body.get("id") or ""),
                base_url=str(body.get("base_url") or ""),
                default_model=str(body.get("default_model") or ""),
                api_key=str(body.get("api_key") or ""),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"status": "saved", "provider": item}

    @app.delete("/nadia/ui/cloud-providers/{provider_id}")
    async def cloud_delete(provider_id: str) -> dict[str, Any]:
        if not delete_cloud_provider(provider_id):
            raise HTTPException(status_code=404, detail="Provider not found.")
        return {"status": "deleted", "id": provider_id}
