"""Gateway routes for Phase 16A adaptive learning, 16B web cache & A2UI action callbacks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from nadia.knowledge import NadiaHandbookIndex
from nadia.memory_learn import (
    LearnedMemoryStore,
    record_local_feedback,
    run_idle_consolidation,
)
from nadia.tools.web_knowledge_cache import get_web_knowledge_cache
from nadia.ui.a2ui import A2UIActionEvent, build_setup_concierge_surface
from nadia.ui.mascots import load_ui_prefs, save_ui_prefs


def _active_profile_id(request: Request | None = None, body: dict[str, Any] | None = None) -> str:
    if body and body.get("profile_id"):
        return str(body["profile_id"]).strip().lower() or "admin"
    if request is not None:
        qp = request.query_params.get("profile_id")
        if qp:
            return qp.strip().lower() or "admin"
    return "admin"


def register_memory_learn_routes(app: FastAPI, *, nadia_home: Path | None = None) -> None:
    """Register Phase 16 adaptive memory, correction rules, web cache, feedback & A2UI routes."""

    @app.get("/nadia/ui/core-card")
    async def ui_core_card_get(request: Request) -> dict[str, Any]:
        pid = _active_profile_id(request)
        card = LearnedMemoryStore(nadia_home=nadia_home).get_core_card(pid)
        return card.model_dump(mode="json")

    @app.post("/nadia/ui/core-card")
    async def ui_core_card_set(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        pid = _active_profile_id(request, body)
        try:
            card = LearnedMemoryStore(nadia_home=nadia_home).set_core_card(
                str(body.get("text") or ""), profile_id=pid
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"status": "saved", "core_card": card.model_dump(mode="json")}

    @app.get("/nadia/ui/learned-memory")
    async def ui_learned_memory_list(request: Request) -> dict[str, Any]:
        pid = _active_profile_id(request)
        store = LearnedMemoryStore(nadia_home=nadia_home)
        items = [m.model_dump(mode="json") for m in store.list_memories(profile_id=pid)]
        rules = [r.model_dump(mode="json") for r in store.list_correction_rules(profile_id=pid)]
        prefs = load_ui_prefs(nadia_home=nadia_home)
        return {
            "count": len(items),
            "memories": items,
            "rules": rules,
            "core_card": store.get_core_card(pid).model_dump(mode="json"),
            "learning_mode": prefs.learning_mode,
            "capture_local_feedback": prefs.capture_local_feedback,
            "adaptive_tool_promotion": prefs.adaptive_tool_promotion,
            "allow_idle_consolidation": prefs.allow_idle_consolidation,
            "web_cache_enabled": prefs.web_cache_enabled,
            "stats": store.stats(pid),
        }

    @app.post("/nadia/ui/learned-memory")
    async def ui_learned_memory_add(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        pid = _active_profile_id(request, body)
        try:
            mem = LearnedMemoryStore(nadia_home=nadia_home).add_memory(
                str(body.get("text") or ""),
                kind=str(body.get("kind") or "preference"),
                profile_id=pid,
                agent_id=str(body.get("agent_id") or ""),
                ttl_days=int(body["ttl_days"]) if body.get("ttl_days") else None,
                pinned=bool(body.get("pinned", False)),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"status": "saved", "memory": mem.model_dump(mode="json")}

    @app.put("/nadia/ui/learned-memory/{memory_id}")
    async def ui_learned_memory_update(memory_id: str, request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        updated = LearnedMemoryStore(nadia_home=nadia_home).update_memory(
            memory_id,
            text=str(body["text"]) if "text" in body else None,
            pinned=bool(body["pinned"]) if "pinned" in body else None,
            kind=str(body["kind"]) if "kind" in body else None,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Memory not found: {memory_id}")
        return {"status": "updated", "memory": updated.model_dump(mode="json")}

    @app.delete("/nadia/ui/learned-memory/{memory_id}")
    async def ui_learned_memory_delete(memory_id: str) -> dict[str, Any]:
        if not LearnedMemoryStore(nadia_home=nadia_home).delete_memory(memory_id):
            raise HTTPException(status_code=404, detail=f"Memory not found: {memory_id}")
        return {"status": "deleted", "id": memory_id}

    @app.post("/nadia/ui/learned-memory/consolidate")
    async def ui_learned_memory_consolidate() -> dict[str, Any]:
        store = LearnedMemoryStore(nadia_home=nadia_home)
        prefs = load_ui_prefs(nadia_home=nadia_home)
        return run_idle_consolidation(store, prefs)

    @app.get("/nadia/ui/correction-rules")
    async def ui_correction_rules_list(request: Request) -> dict[str, Any]:
        pid = _active_profile_id(request)
        rules = [
            r.model_dump(mode="json")
            for r in LearnedMemoryStore(nadia_home=nadia_home).list_correction_rules(pid)
        ]
        return {"count": len(rules), "rules": rules}

    @app.post("/nadia/ui/correction-rules")
    async def ui_correction_rules_add(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        pid = _active_profile_id(request, body)
        try:
            rule = LearnedMemoryStore(nadia_home=nadia_home).add_correction_rule(
                str(body.get("trigger_phrase") or ""),
                str(body.get("replacement") or ""),
                rule_type=str(body.get("rule_type") or "entity_alias"),
                target=str(body.get("target") or ""),
                profile_id=pid,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"status": "saved", "rule": rule.model_dump(mode="json")}

    @app.delete("/nadia/ui/correction-rules/{rule_id}")
    async def ui_correction_rules_delete(rule_id: str) -> dict[str, Any]:
        if not LearnedMemoryStore(nadia_home=nadia_home).delete_correction_rule(rule_id):
            raise HTTPException(status_code=404, detail=f"Rule not found: {rule_id}")
        return {"status": "deleted", "id": rule_id}

    @app.post("/nadia/ui/feedback")
    async def ui_local_feedback(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        prefs = load_ui_prefs(nadia_home=nadia_home)
        try:
            return record_local_feedback(
                str(body.get("rating") or ""),
                prompt_tag=str(body.get("prompt_tag") or ""),
                model_id=str(body.get("model_id") or ""),
                note=str(body.get("note") or ""),
                enabled=prefs.capture_local_feedback,
                nadia_home=nadia_home,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/nadia/ui/web-cache")
    async def ui_web_cache_stats() -> dict[str, Any]:
        cache = get_web_knowledge_cache()
        return {"stats": cache.stats(), "entries": cache.list_entries(limit=40)}

    @app.delete("/nadia/ui/web-cache")
    async def ui_web_cache_clear() -> dict[str, Any]:
        removed = get_web_knowledge_cache().clear()
        return {"status": "cleared", "removed": removed}

    @app.delete("/nadia/ui/web-cache/{entry_id}")
    async def ui_web_cache_delete(entry_id: str) -> dict[str, Any]:
        if not get_web_knowledge_cache().delete_entry(entry_id):
            raise HTTPException(status_code=404, detail=f"Cache entry not found: {entry_id}")
        return {"status": "deleted", "entry_id": entry_id}

    @app.get("/nadia/ui/handbook/search")
    async def ui_handbook_search(q: str = "", limit: int = 3) -> dict[str, Any]:
        hits = NadiaHandbookIndex().search(q, limit=max(1, min(limit, 5)))
        return {"query": q, "count": len(hits), "hits": [h.model_dump() for h in hits]}

    @app.post("/nadia/ui/a2ui/action")
    async def ui_a2ui_action(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        try:
            ev = A2UIActionEvent.model_validate(body)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid A2UI action: {exc}") from exc

        name = ev.action_name.strip().lower()
        p = ev.payload
        store = LearnedMemoryStore(nadia_home=nadia_home)
        prefs = load_ui_prefs(nadia_home=nadia_home)

        if name == "memory.accept_suggestion":
            if p.get("rule_type") and p.get("trigger_phrase") and p.get("replacement"):
                store.add_correction_rule(
                    str(p["trigger_phrase"]),
                    str(p["replacement"]),
                    rule_type=str(p["rule_type"]),
                )
                return {
                    "ok": True,
                    "message": f"Saved alias: '{p['trigger_phrase']}' -> '{p['replacement']}'",
                }
            text = str(p.get("text") or "").strip()
            if not text:
                raise HTTPException(status_code=400, detail="Missing memory text.")
            mem = store.add_memory(text, kind=str(p.get("kind") or "preference"))
            return {"ok": True, "message": f"Saved to Mochi's memory: {mem.text}"}

        if name == "memory.dismiss_suggestion":
            return {"ok": True, "message": "Dismissed — nothing was saved."}

        if name == "prefs.set_learning_mode":
            mode = str(p.get("mode") or "ask").strip().lower()
            if mode not in {"ask", "auto", "off"}:
                raise HTTPException(status_code=400, detail="Invalid learning_mode.")
            save_ui_prefs(prefs.model_copy(update={"learning_mode": mode}), nadia_home=nadia_home)
            if p.get("text"):
                store.add_memory(str(p["text"]), kind=str(p.get("kind") or "preference"))
            return {"ok": True, "message": f"Learning mode set to '{mode}'."}

        if name == "prefs.toggle_web_cache":
            enabled = bool(p.get("enabled", not prefs.web_cache_enabled))
            updated = prefs.model_copy(update={"web_cache_enabled": enabled})
            save_ui_prefs(updated, nadia_home=nadia_home)
            surf = build_setup_concierge_surface(
                web_cache_enabled=updated.web_cache_enabled,
                learning_mode=updated.learning_mode,
                surface_id=ev.surface_id,
            )
            return {
                "ok": True,
                "web_cache_enabled": updated.web_cache_enabled,
                "surface": surf.model_dump(mode="json"),
            }

        if name == "setup.open_tab":
            tab = str(p.get("tab") or "chat").strip().lower()
            return {"ok": True, "open_tab": tab}

        if name == "setup.show_qr":
            return {
                "ok": True,
                "open_qr": True,
                "message": "Opening phone pairing QR code…",
            }

        if name == "question.submit":
            ans = ev.inputs.get("answer")
            if isinstance(ans, list):
                ans_text = ", ".join(str(x) for x in ans if str(x).strip())
            else:
                ans_text = str(ans or "").strip()
            if not ans_text:
                return {"ok": False, "message": "Please select an option first."}
            return {
                "ok": True,
                "message": f"Answered: {ans_text}",
                "send_prompt": ans_text,
            }

        raise HTTPException(status_code=400, detail=f"Unsupported A2UI action: {name}")
