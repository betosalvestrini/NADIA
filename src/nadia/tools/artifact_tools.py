"""Durable, sandboxed artifact & research report tools for autonomous persona agents.

Stores structured Markdown research reports and code/config/text artifacts strictly inside
`<nadia_home>/agent_artifacts/` with an atomic JSON index (zero extra dependencies).
"""

from __future__ import annotations

import datetime as dt
import os
import re
import uuid
from pathlib import Path
from typing import Any

from nadia.state_io import atomic_write_json, read_json_file
from nadia.tools.personal_tools import ToolExecutionResult

MAX_ARTIFACT_BYTES = 256 * 1024

_SAFE_ARTIFACT_EXTS: set[str] = {
    ".md",
    ".txt",
    ".py",
    ".js",
    ".ts",
    ".json",
    ".yaml",
    ".yml",
    ".sh",
    ".sql",
    ".css",
    ".html",
    ".toml",
    ".ini",
    ".container",
}

_KIND_DEFAULT_EXT: dict[str, str] = {
    "report": ".md",
    "markdown": ".md",
    "code": ".py",
    "config": ".yaml",
    "yaml": ".yaml",
    "json": ".json",
    "text": ".txt",
}

_EXT_MIME: dict[str, str] = {
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".py": "text/x-python",
    ".js": "application/javascript",
    ".ts": "text/typescript",
    ".json": "application/json",
    ".yaml": "application/yaml",
    ".yml": "application/yaml",
    ".sh": "text/x-shellscript",
    ".sql": "application/sql",
    ".css": "text/css",
    ".html": "text/html",
    ".toml": "application/toml",
    ".ini": "text/plain",
    ".container": "text/plain",
}


def _artifacts_root(state_dir: Path | None = None) -> Path:
    if state_dir is not None:
        return Path(state_dir) / "agent_artifacts"
    override = os.environ.get("NADIA_STATE_DIR")
    if override:
        return Path(override) / "agent_artifacts"
    home = os.environ.get("NADIA_HOME")
    base = Path(home) if home else (Path.home() / ".nadia")
    return base / "agent_artifacts"


def _index_path(state_dir: Path | None = None) -> Path:
    return _artifacts_root(state_dir) / "index.json"


def _slugify(value: str, fallback: str = "artifact") -> str:
    clean = re.sub(r"[^a-z0-9_-]+", "-", str(value or "").strip().lower()).strip("-_")
    return clean[:48] or fallback


def _ensure_within_root(target: Path, root: Path) -> Path:
    resolved_root = root.resolve()
    resolved_target = target.resolve()
    if resolved_target == resolved_root or resolved_root not in resolved_target.parents:
        raise PermissionError("Artifact path escapes the agent_artifacts sandbox directory.")
    return resolved_target


def _load_index(state_dir: Path | None = None) -> list[dict[str, Any]]:
    raw = read_json_file(_index_path(state_dir), [])
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _save_index(items: list[dict[str, Any]], state_dir: Path | None = None) -> None:
    root = _artifacts_root(state_dir)
    root.mkdir(parents=True, exist_ok=True)
    # Keep newest 200 entries
    trimmed = sorted(items, key=lambda r: str(r.get("created_at", "")), reverse=True)[:200]
    atomic_write_json(_index_path(state_dir), trimmed)


def _format_sources_markdown(sources: str | list[str]) -> str:
    if isinstance(sources, list):
        lines = [str(s).strip() for s in sources if str(s).strip()]
    else:
        raw = str(sources or "").strip()
        if not raw:
            return "- No external sources recorded."
        lines = [ln.strip().lstrip("-*").strip() for ln in raw.splitlines() if ln.strip()]
    if not lines:
        return "- No external sources recorded."
    return "\n".join(f"- {ln}" for ln in lines)


def list_artifact_records(
    *,
    agent_id: str = "",
    kind: str = "",
    limit: int = 50,
    state_dir: Path | None = None,
) -> list[dict[str, Any]]:
    items = _load_index(state_dir)
    a_filter = agent_id.strip().lower()
    k_filter = kind.strip().lower()
    out: list[dict[str, Any]] = []
    for item in items:
        if a_filter and str(item.get("agent_id", "")).lower() != a_filter:
            continue
        if k_filter and str(item.get("kind", "")).lower() != k_filter:
            continue
        out.append(item)
    out.sort(key=lambda r: str(r.get("created_at", "")), reverse=True)
    return out[: max(1, min(int(limit), 200))]


def get_artifact_record(
    artifact_id: str, *, state_dir: Path | None = None
) -> dict[str, Any] | None:
    clean_id = str(artifact_id or "").strip()
    if not clean_id:
        return None
    for item in _load_index(state_dir):
        if str(item.get("id", "")) == clean_id:
            return item
    return None


def _record_and_write(
    *,
    subdir: str,
    filename: str,
    title: str,
    kind: str,
    content: str,
    summary: str,
    agent_id: str,
    task_id: str,
    state_dir: Path | None = None,
) -> dict[str, Any]:
    encoded = content.encode("utf-8")
    if len(encoded) > MAX_ARTIFACT_BYTES:
        raise ValueError(
            f"Artifact exceeds maximum size ({len(encoded)} > {MAX_ARTIFACT_BYTES} bytes)."
        )
    root = _artifacts_root(state_dir)
    folder = root / subdir
    folder.mkdir(parents=True, exist_ok=True)
    target = _ensure_within_root(folder / filename, root)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(encoded)
    os.replace(tmp, target)

    ext = target.suffix.lower()
    art_id = f"art-{uuid.uuid4().hex[:10]}"
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    meta: dict[str, Any] = {
        "id": art_id,
        "title": title.strip() or filename,
        "kind": kind.strip().lower() or "markdown",
        "filename": target.name,
        "rel_path": f"{subdir}/{target.name}",
        "path": str(target),
        "mime_type": _EXT_MIME.get(ext, "text/plain"),
        "size_bytes": len(encoded),
        "agent_id": agent_id.strip().lower(),
        "task_id": task_id.strip(),
        "created_at": now_iso,
        "summary": summary.strip()[:300],
    }
    items = _load_index(state_dir)
    items.insert(0, meta)
    _save_index(items, state_dir=state_dir)
    return meta


def save_research_report(
    title: str,
    summary: str,
    sections_markdown: str = "",
    sources: str = "",
    open_questions: str = "",
    agent_id: str = "research-expert",
    task_id: str = "",
    *,
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """Generate and save a structured cited Markdown research report artifact."""
    clean_title = str(title or "").strip()
    clean_summary = str(summary or "").strip()
    if not clean_title:
        return ToolExecutionResult(
            tool="save_research_report",
            ok=False,
            summary="Provide a non-empty 'title' for the research report.",
        )
    if not clean_summary:
        return ToolExecutionResult(
            tool="save_research_report",
            ok=False,
            summary="Provide a non-empty 'summary' for the research report.",
        )

    now_local = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    short = uuid.uuid4().hex[:6]
    filename = f"{_slugify(clean_title, 'report')}_{stamp}_{short}.md"

    parts = [
        f"# {clean_title}",
        "",
        f"> **Generated by:** `{agent_id or 'research-expert'}`  ",
        f"> **Date:** {now_local}"
        + (f"  \n> **Task ID:** `{task_id}`" if task_id else ""),
        "",
        "## Executive Summary",
        "",
        clean_summary,
        "",
    ]
    if sections_markdown.strip():
        parts.extend(["## Findings & Analysis", "", sections_markdown.strip(), ""])
    parts.extend(["## Sources & Citations", "", _format_sources_markdown(sources), ""])
    if open_questions.strip():
        parts.extend(["## Open Questions & Limitations", "", open_questions.strip(), ""])

    body = "\n".join(parts).strip() + "\n"
    try:
        meta = _record_and_write(
            subdir="reports",
            filename=filename,
            title=clean_title,
            kind="report",
            content=body,
            summary=clean_summary,
            agent_id=agent_id or "research-expert",
            task_id=task_id,
            state_dir=state_dir,
        )
    except (OSError, ValueError, PermissionError) as exc:
        return ToolExecutionResult(
            tool="save_research_report",
            ok=False,
            summary=f"Could not save research report: {exc}",
        )

    a2ui_card = {
        "protocol": "a2ui/v1",
        "id": f"report-{meta['id']}",
        "title": "Research Report Ready",
        "subtitle": f"{meta['filename']} · {meta['size_bytes']} bytes",
        "components": [
            {"type": "text", "text": f"{clean_title}: {clean_summary[:220]}"},
        ],
        "actions": [],
    }
    return ToolExecutionResult(
        tool="save_research_report",
        ok=True,
        summary=(
            f"Saved research report '{clean_title}' (`{meta['id']}`, "
            f"{meta['size_bytes']} bytes) to {meta['path']}."
        ),
        data={"artifact": meta, "a2ui": a2ui_card},
    )


def save_agent_artifact(
    title: str,
    content: str,
    kind: str = "markdown",
    filename: str = "",
    agent_id: str = "",
    task_id: str = "",
    *,
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """Save a sandboxed code, YAML, JSON, Markdown, or text artifact to agent_artifacts."""
    clean_title = str(title or "").strip()
    clean_content = str(content or "")
    if not clean_title:
        return ToolExecutionResult(
            tool="save_agent_artifact",
            ok=False,
            summary="Provide a non-empty 'title' for the artifact.",
        )
    if not clean_content.strip():
        return ToolExecutionResult(
            tool="save_agent_artifact",
            ok=False,
            summary="Provide non-empty 'content' for the artifact.",
        )

    clean_kind = str(kind or "markdown").strip().lower()
    raw_name = str(filename or "").strip()
    if raw_name:
        if "/" in raw_name or "\\" in raw_name or ".." in raw_name:
            return ToolExecutionResult(
                tool="save_agent_artifact",
                ok=False,
                summary="Invalid filename: path separators and '..' are not allowed.",
            )
        p = Path(raw_name)
        ext = p.suffix.lower() or _KIND_DEFAULT_EXT.get(clean_kind, ".md")
        stem = _slugify(p.stem, "artifact")
    else:
        ext = _KIND_DEFAULT_EXT.get(clean_kind, ".md")
        stem = _slugify(clean_title, "artifact")

    if ext not in _SAFE_ARTIFACT_EXTS:
        allowed = ", ".join(sorted(_SAFE_ARTIFACT_EXTS))
        return ToolExecutionResult(
            tool="save_agent_artifact",
            ok=False,
            summary=f"Extension '{ext}' is not allowed. Allowed: {allowed}.",
        )

    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name = f"{stem}_{stamp}_{uuid.uuid4().hex[:6]}{ext}"
    try:
        meta = _record_and_write(
            subdir="files",
            filename=safe_name,
            title=clean_title,
            kind=clean_kind,
            content=clean_content,
            summary=clean_content.strip().splitlines()[0][:200],
            agent_id=agent_id,
            task_id=task_id,
            state_dir=state_dir,
        )
    except (OSError, ValueError, PermissionError) as exc:
        return ToolExecutionResult(
            tool="save_agent_artifact",
            ok=False,
            summary=f"Could not save artifact: {exc}",
        )

    return ToolExecutionResult(
        tool="save_agent_artifact",
        ok=True,
        summary=(
            f"Saved artifact '{clean_title}' (`{meta['id']}`, {meta['filename']}, "
            f"{meta['size_bytes']} bytes) to {meta['path']}."
        ),
        data={"artifact": meta},
    )


def list_agent_artifacts(
    agent_id: str = "",
    kind: str = "",
    limit: int = 20,
    *,
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """List saved agent reports and artifacts."""
    rows = list_artifact_records(agent_id=agent_id, kind=kind, limit=limit, state_dir=state_dir)
    if not rows:
        return ToolExecutionResult(
            tool="list_agent_artifacts",
            ok=True,
            summary="No agent artifacts or reports saved yet.",
            data={"artifacts": []},
        )
    lines = [
        f"- [{r['id']}] {r['title']} ({r['kind']}, {r['size_bytes']} B, "
        f"agent={r.get('agent_id') or 'default'})"
        for r in rows
    ]
    return ToolExecutionResult(
        tool="list_agent_artifacts",
        ok=True,
        summary=f"{len(rows)} artifact(s):\n" + "\n".join(lines),
        data={"artifacts": rows},
    )


def read_agent_artifact(
    artifact_id: str,
    max_chars: int = 4000,
    *,
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """Read text contents of a saved agent artifact by ID."""
    meta = get_artifact_record(artifact_id, state_dir=state_dir)
    if meta is None:
        return ToolExecutionResult(
            tool="read_agent_artifact",
            ok=False,
            summary=f"Artifact '{artifact_id}' was not found.",
        )
    root = _artifacts_root(state_dir)
    try:
        target = _ensure_within_root(Path(meta["path"]), root)
        if not target.is_file():
            return ToolExecutionResult(
                tool="read_agent_artifact",
                ok=False,
                summary=f"Artifact file '{meta['filename']}' is missing on disk.",
            )
        content = target.read_text(encoding="utf-8", errors="replace")
    except (OSError, PermissionError) as exc:
        return ToolExecutionResult(
            tool="read_agent_artifact",
            ok=False,
            summary=f"Could not read artifact '{artifact_id}': {exc}",
        )
    cap = max(200, min(int(max_chars), 16000))
    excerpt = content[:cap]
    return ToolExecutionResult(
        tool="read_agent_artifact",
        ok=True,
        summary=f"Artifact '{meta['title']}' ({meta['filename']}):\n{excerpt}",
        data={"artifact": meta, "content": excerpt, "truncated": len(content) > cap},
    )
