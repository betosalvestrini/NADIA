"""Dedicated Recipes Hub & Household Budgeting Tracker (Phase 5)."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

from nadia.tools.daily_skills import manage_checklist
from nadia.tools.personal_tools import ToolExecutionResult

_NUM_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*(.*)$")


def _state_dir(override: Path | None = None) -> Path:
    if override is not None:
        return override
    env = os.environ.get("NADIA_STATE_DIR", "").strip()
    return Path(env) if env else (Path.home() / ".nadia")


def _load_json_list(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else []
    except (OSError, ValueError):
        return []


def _save_json_list(path: Path, items: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _scale_ingredient(line: str, factor: float) -> str:
    txt = line.strip()
    m = _NUM_RE.match(txt)
    if not m:
        return txt
    num = float(m.group(1)) * factor
    rest = m.group(2)
    fmt = (
        f"{int(round(num))}"
        if abs(num - round(num)) < 0.02
        else f"{num:.2f}".rstrip("0").rstrip(".")
    )
    return f"{fmt} {rest}".strip()


# --- Recipes Hub ---


def load_recipes(state_dir: Path | None = None) -> list[dict[str, Any]]:
    return _load_json_list(_state_dir(state_dir) / "recipes.json")


def save_structured_recipe(
    title: str,
    ingredients: list[str] | str,
    instructions: list[str] | str,
    *,
    servings: int = 2,
    prep_time: str = "",
    tags: list[str] | None = None,
    state_dir: Path | None = None,
) -> dict[str, Any]:
    ing_list = (
        [x.strip() for x in re.split(r"[\n;]+", ingredients) if x.strip()]
        if isinstance(ingredients, str)
        else [str(x).strip() for x in ingredients if str(x).strip()]
    )
    inst_list = (
        [x.strip() for x in re.split(r"[\n]+", instructions) if x.strip()]
        if isinstance(instructions, str)
        else [str(x).strip() for x in instructions if str(x).strip()]
    )
    item = {
        "id": uuid.uuid4().hex[:8],
        "title": title.strip(),
        "servings": max(1, int(servings)),
        "prep_time": prep_time.strip(),
        "ingredients": ing_list,
        "instructions": inst_list,
        "tags": [t.strip().lower() for t in (tags or []) if t.strip()],
        "created_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    path = _state_dir(state_dir) / "recipes.json"
    items = _load_json_list(path)
    items.append(item)
    _save_json_list(path, items)
    return item


def _find_recipe(ref: str, state_dir: Path | None = None) -> dict[str, Any] | None:
    needle = ref.strip().lower()
    items = load_recipes(state_dir)
    for r in items:
        if str(r.get("id", "")).lower() == needle:
            return r
    for r in items:
        if needle and needle in str(r.get("title", "")).lower():
            return r
    return None


def delete_recipe(recipe_id: str, state_dir: Path | None = None) -> bool:
    path = _state_dir(state_dir) / "recipes.json"
    items = _load_json_list(path)
    kept = [r for r in items if str(r.get("id")) != recipe_id.strip()]
    if len(kept) == len(items):
        return False
    _save_json_list(path, kept)
    return True


def scale_recipe(
    recipe_ref: str, target_servings: int, state_dir: Path | None = None
) -> dict[str, Any] | None:
    rec = _find_recipe(recipe_ref, state_dir)
    if rec is None:
        return None
    base = max(1, int(rec.get("servings") or 1))
    target = max(1, int(target_servings))
    factor = target / base
    return {
        **rec,
        "servings": target,
        "scale_factor": round(factor, 2),
        "ingredients": [_scale_ingredient(line, factor) for line in (rec.get("ingredients") or [])],
    }


def list_recipes_tool(state_dir: Path | None = None) -> ToolExecutionResult:
    items = load_recipes(state_dir)
    if not items:
        return ToolExecutionResult(
            tool="list_recipes", ok=True, summary="No saved recipes yet.", data={"recipes": []}
        )
    titles = ", ".join(r["title"] for r in items[:10])
    return ToolExecutionResult(
        tool="list_recipes",
        ok=True,
        summary=f"{len(items)} saved recipe(s): {titles}.",
        data={"recipes": items},
    )


def scale_recipe_tool(
    recipe_ref: str, target_servings: int, state_dir: Path | None = None
) -> ToolExecutionResult:
    scaled = scale_recipe(recipe_ref, target_servings, state_dir)
    if scaled is None:
        return ToolExecutionResult(
            tool="scale_recipe", ok=False, summary=f"Recipe '{recipe_ref}' not found."
        )
    return ToolExecutionResult(
        tool="scale_recipe",
        ok=True,
        summary=(
            f"Scaled '{scaled['title']}' to {scaled['servings']} servings: "
            + ", ".join(scaled["ingredients"])
        ),
        data={"recipe": scaled},
    )


def add_recipe_to_shopping_list(
    recipe_ref: str, servings: int | None = None, state_dir: Path | None = None
) -> ToolExecutionResult:
    rec = (
        scale_recipe(recipe_ref, servings, state_dir)
        if servings is not None
        else _find_recipe(recipe_ref, state_dir)
    )
    if rec is None:
        return ToolExecutionResult(
            tool="add_recipe_to_shopping_list",
            ok=False,
            summary=f"Recipe '{recipe_ref}' not found.",
        )
    added = []
    for ing in rec.get("ingredients") or []:
        manage_checklist(action="add", list_name="shopping", item=ing)
        added.append(ing)
    return ToolExecutionResult(
        tool="add_recipe_to_shopping_list",
        ok=True,
        summary=f"Added {len(added)} ingredient(s) from '{rec['title']}' to your shopping list.",
        data={"added": added, "recipe_id": rec["id"]},
    )


# --- Household Budgeting & Expense Ledger ---


def load_expenses(month: str = "", state_dir: Path | None = None) -> list[dict[str, Any]]:
    items = _load_json_list(_state_dir(state_dir) / "budget.json")
    if month.strip():
        prefix = month.strip()[:7]
        return [e for e in items if str(e.get("date", "")).startswith(prefix)]
    return items


def add_expense(
    amount: float,
    category: str = "general",
    description: str = "",
    *,
    date: str = "",
    currency: str = "EUR",
    recurring: bool = False,
    state_dir: Path | None = None,
) -> dict[str, Any]:
    day = date.strip()[:10] if date.strip() else dt.date.today().isoformat()
    entry = {
        "id": uuid.uuid4().hex[:8],
        "amount": round(float(amount), 2),
        "currency": currency.strip().upper() or "EUR",
        "category": category.strip().lower() or "general",
        "description": description.strip(),
        "date": day,
        "recurring": bool(recurring),
    }
    path = _state_dir(state_dir) / "budget.json"
    items = _load_json_list(path)
    items.append(entry)
    _save_json_list(path, items)
    return entry


def delete_expense(expense_id: str, state_dir: Path | None = None) -> bool:
    path = _state_dir(state_dir) / "budget.json"
    items = _load_json_list(path)
    kept = [e for e in items if str(e.get("id")) != expense_id.strip()]
    if len(kept) == len(items):
        return False
    _save_json_list(path, kept)
    return True


def budget_summary(month: str = "", state_dir: Path | None = None) -> dict[str, Any]:
    target_month = month.strip()[:7] if month.strip() else dt.date.today().strftime("%Y-%m")
    items = load_expenses(target_month, state_dir)
    by_cat: dict[str, float] = {}
    total = 0.0
    recurring_total = 0.0
    currency = "EUR"
    for e in items:
        amt = float(e.get("amount") or 0.0)
        cat = str(e.get("category") or "general")
        currency = str(e.get("currency") or currency)
        by_cat[cat] = round(by_cat.get(cat, 0.0) + amt, 2)
        total += amt
        if e.get("recurring"):
            recurring_total += amt
    return {
        "month": target_month,
        "currency": currency,
        "total": round(total, 2),
        "recurring_total": round(recurring_total, 2),
        "count": len(items),
        "by_category": dict(sorted(by_cat.items(), key=lambda kv: -kv[1])),
    }


def import_receipt_text(
    text: str, category: str = "groceries", state_dir: Path | None = None
) -> dict[str, Any] | None:
    """Extract the likely total amount from OCR receipt text into a budget entry."""
    pat = r"(?:total|amount|sum|importe)\s*[:$]?\s*[€$£]?\s*(\d+[.,]\d{2})"
    matches = re.findall(pat, text, re.I)
    if not matches:
        matches = re.findall(r"[€$£]\s*(\d+[.,]\d{2})", text)
    if not matches:
        return None
    amt = float(matches[-1].replace(",", "."))
    first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "Receipt")
    return add_expense(amt, category=category, description=first_line[:60], state_dir=state_dir)


def add_expense_tool(
    amount: float,
    category: str = "general",
    description: str = "",
    recurring: bool = False,
) -> ToolExecutionResult:
    entry = add_expense(amount, category=category, description=description, recurring=recurring)
    return ToolExecutionResult(
        tool="add_expense",
        ok=True,
        summary=(
            f"Recorded {entry['amount']:.2f} {entry['currency']} under '{entry['category']}'"
            + (f" ({entry['description']})" if entry["description"] else "")
            + "."
        ),
        data={"expense": entry},
    )


def budget_summary_tool(month: str = "") -> ToolExecutionResult:
    s = budget_summary(month)
    cats = ", ".join(f"{k}: {v:.2f}" for k, v in s["by_category"].items()) or "no expenses"
    return ToolExecutionResult(
        tool="budget_summary",
        ok=True,
        summary=(
            f"Budget {s['month']}: {s['total']:.2f} {s['currency']} total "
            f"({s['recurring_total']:.2f} recurring) — {cats}."
        ),
        data=s,
    )
