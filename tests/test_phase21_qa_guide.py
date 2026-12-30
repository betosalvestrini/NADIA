"""Automated integrity checks for Phase 21 docs/QA_GUIDE.md (zero dead routes/CLIs/links)."""

from __future__ import annotations

import re
from pathlib import Path

from nadia.cli import app as cli_app
from nadia.server.app import create_app

REPO_ROOT = Path(__file__).resolve().parent.parent
QA_GUIDE = REPO_ROOT / "docs" / "QA_GUIDE.md"


def _normalize_route_pattern(route: str) -> str:
    # Convert FastAPI path params like {agent_id} to wildcard segment matching
    return re.sub(r"\{[^}]+\}", "*", route.strip().rstrip("/") or "/")


def test_qa_guide_covers_all_modes_and_sections() -> None:
    assert QA_GUIDE.is_file()
    text = QA_GUIDE.read_text(encoding="utf-8")

    for section in (
        "## Section 0",
        "## Section 1",
        "## Section 2",
        "## Section 3",
        "## Section 4",
        "## Section 5",
        "## Section 6",
        "## Section 7",
        "## Section 8",
    ):
        assert section in text, f"Missing {section} in QA_GUIDE.md"

    for mode in (
        "Mode 1:",
        "Mode 2:",
        "Mode 3:",
        "Mode 4:",
        "Mode 5:",
        "Mode 6:",
        "Mode 7:",
        "Mode 8:",
    ):
        assert mode in text, f"Missing {mode} in QA_GUIDE.md"

    assert text.count("- [ ]") >= 30


def test_qa_guide_routes_cli_commands_and_links_are_real() -> None:
    text = QA_GUIDE.read_text(encoding="utf-8")

    # 1. Verify every cited /nadia/... or /v1/... endpoint exists in create_app()
    app = create_app()
    real_routes = {
        _normalize_route_pattern(r.path)
        for r in app.routes
        if hasattr(r, "path")
    }
    cited_routes = set(re.findall(r"/(?:nadia|v1)/[A-Za-z0-9_{}/-]+", text))
    missing_routes = []
    for route in sorted(cited_routes):
        norm = _normalize_route_pattern(route.split("?")[0].rstrip("/.,);:`'\""))
        if norm not in real_routes:
            missing_routes.append(route)
    assert not missing_routes, f"Dead routes in QA_GUIDE.md: {missing_routes}"

    # 2. Verify every cited `nadia <cmd>` exists in Typer CLI
    valid_top_cmds = {
        c.name or c.callback.__name__ for c in cli_app.registered_commands if c.callback
    }
    valid_groups = {g.name for g in cli_app.registered_groups if g.name}
    all_valid_cli = valid_top_cmds | valid_groups

    cited_cli = set(re.findall(r"`nadia\s+([a-z][a-z0-9-]+)", text))
    cited_cli |= set(re.findall(r"(?m)^nadia\s+([a-z][a-z0-9-]+)", text))
    missing_cli = sorted(cited_cli - all_valid_cli)
    assert not missing_cli, f"Unknown CLI commands in QA_GUIDE.md: {missing_cli}"

    # 3. Verify all relative markdown links resolve to existing files
    links = re.findall(r"\]\((?!https?://|#|mailto:)([^)]+)\)", text)
    broken_links = []
    for rel in links:
        target = (QA_GUIDE.parent / rel.split("#")[0]).resolve()
        if not target.exists():
            broken_links.append(rel)
    assert not broken_links, f"Broken links in QA_GUIDE.md: {broken_links}"
