"""Gateway routes for Phase 13 Household Profiles & Outbound PII Redaction preview."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from nadia.privacy import (
    HouseholdProfile,
    delete_profile,
    load_profiles,
    redact_outbound_text,
    save_profile,
    set_active_profile,
)


def register_privacy_routes(app: FastAPI, *, nadia_home: Path | None = None) -> None:
    @app.get("/nadia/ui/profiles")
    async def ui_profiles_list() -> dict[str, Any]:
        items = [p.model_dump(mode="json") for p in load_profiles(nadia_home)]
        return {"count": len(items), "profiles": items}

    @app.post("/nadia/ui/profiles")
    async def ui_profiles_save(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        try:
            prof = HouseholdProfile.model_validate(body)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid profile: {exc}") from exc
        save_profile(prof, nadia_home=nadia_home)
        return {"status": "saved", "profile": prof.model_dump(mode="json")}

    @app.post("/nadia/ui/profiles/{profile_id}/activate")
    async def ui_profiles_activate(profile_id: str) -> dict[str, Any]:
        hit = set_active_profile(profile_id, nadia_home=nadia_home)
        if hit is None:
            raise HTTPException(status_code=404, detail=f"Profile not found: {profile_id}")
        return {"status": "active", "profile": hit.model_dump(mode="json")}

    @app.delete("/nadia/ui/profiles/{profile_id}")
    async def ui_profiles_delete(profile_id: str) -> dict[str, Any]:
        if not delete_profile(profile_id, nadia_home=nadia_home):
            raise HTTPException(status_code=400, detail=f"Cannot delete profile: {profile_id}")
        return {"status": "deleted", "id": profile_id}

    @app.post("/nadia/ui/privacy/redact-preview")
    async def ui_privacy_redact_preview(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        text = str(body.get("text") or "")
        custom = body.get("custom_terms") if isinstance(body.get("custom_terms"), list) else None
        res = redact_outbound_text(text, custom_terms=custom)
        return res.model_dump(mode="json")
