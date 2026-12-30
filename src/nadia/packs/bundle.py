"""Phase 15 declarative zero-code-execution `.nadia-pack` ecosystem bundler."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from nadia.agents.schema import AgentManifest
from nadia.agents.store import save_agent
from nadia.state_io import atomic_write_json


class NadiaPack(BaseModel):
    """Portable, schema-validated bundle (Mascot + Theme + Agent + Safe Tools; no Python exec)."""

    format: str = "nadia-pack/v1"
    id: str
    name: str
    version: str = "1.0.0"
    description: str = ""
    author: str = "Community"
    theme: dict[str, Any] | None = None
    mascot: dict[str, Any] | None = None
    agent: dict[str, Any] | None = None
    connector_blueprint: dict[str, Any] | None = None
    safe_tools: list[dict[str, Any]] = Field(default_factory=list)


def validate_pack(pack_data: dict[str, Any]) -> NadiaPack:
    """Validate a `.nadia-pack` dict strictly refusing arbitrary executable keys."""
    if pack_data.get("format") not in (None, "nadia-pack/v1"):
        raise ValueError(f"Unsupported pack format: {pack_data.get('format')}")
    for forbidden in ("python_code", "script", "exec", "shell", "command"):
        if forbidden in pack_data:
            raise ValueError(f"Executable key '{forbidden}' is forbidden in .nadia-pack bundles.")
    pack = NadiaPack.model_validate(pack_data)
    if pack.agent is not None:
        AgentManifest.model_validate(pack.agent)
    for tool in pack.safe_tools:
        kind = str(tool.get("kind") or "").lower()
        if kind and kind not in {"formula", "http_get", "text_template"}:
            raise ValueError(
                f"Unsafe tool kind '{kind}' rejected (only formula/http_get/text_template)."
            )
    return pack


def export_pack(pack: NadiaPack, out_path: Path | str) -> Path:
    validated = validate_pack(pack.model_dump(mode="json"))
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(validated.model_dump_json(indent=2), encoding="utf-8")
    return target


def install_pack(pack_path: Path | str, *, nadia_home: Path | None = None) -> dict[str, Any]:
    """Validate and install declarative components from a `.nadia-pack` JSON file."""
    raw = json.loads(Path(pack_path).read_text(encoding="utf-8"))
    pack = validate_pack(raw)
    base = (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )
    installed: list[str] = []
    if pack.agent is not None:
        manifest = AgentManifest.model_validate(pack.agent)
        save_agent(manifest, nadia_home=base)
        installed.append(f"agent:{manifest.id}")
    if pack.mascot is not None and pack.mascot.get("id"):
        mid = str(pack.mascot["id"]).strip().lower()
        m_dir = base / "mascots" / mid
        m_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(m_dir / "mascot.json", pack.mascot)
        installed.append(f"mascot:{mid}")
    if pack.connector_blueprint is not None and pack.connector_blueprint.get("id"):
        cid = str(pack.connector_blueprint["id"]).strip().lower()
        c_dir = base / "connectors"
        c_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(c_dir / f"{cid}.blueprint.json", pack.connector_blueprint)
        installed.append(f"connector_blueprint:{cid}")
    return {"pack_id": pack.id, "installed": installed}
