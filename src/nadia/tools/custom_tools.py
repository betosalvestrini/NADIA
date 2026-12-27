"""Safe user-defined & AI-drafted custom tools (zero exec/eval, COLD lazy-loaded)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field, field_validator

from nadia.tools.personal_tools import ToolExecutionResult
from nadia.tools.sandbox_tools import validate_public_url

_SAFE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,36}$")


class CustomToolDef(BaseModel):
    """Sandboxed custom tool definition persisted in custom_tools.json."""

    name: str
    description: str
    kind: Literal["formula", "http_get", "text_template"] = "formula"
    params: list[str] = Field(default_factory=list)
    expression: str = ""
    url_template: str = ""
    template: str = ""
    keywords: list[str] = Field(default_factory=list)
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: str) -> str:
        clean = v.strip().lower().replace("-", "_").replace(" ", "_")
        if not _SAFE_NAME_RE.match(clean):
            raise ValueError(
                "Tool name must start with a letter and contain only lowercase letters, "
                "digits, and underscores (2-37 chars)."
            )
        return clean

    @field_validator("params")
    @classmethod
    def _clean_params(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for p in v:
            cp = re.sub(r"[^a-z0-9_]", "_", p.strip().lower()).strip("_")
            if cp and cp not in out:
                out.append(cp)
        return out[:8]


def _custom_tools_path(state_dir: Path | None = None) -> Path:
    if state_dir is not None:
        return Path(state_dir) / "custom_tools.json"
    override = os.environ.get("NADIA_STATE_DIR")
    if override:
        return Path(override) / "custom_tools.json"
    return Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "custom_tools.json"


def load_custom_tools(state_dir: Path | None = None) -> list[CustomToolDef]:
    path = _custom_tools_path(state_dir)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return []
        out: list[CustomToolDef] = []
        for item in raw:
            try:
                out.append(CustomToolDef.model_validate(item))
            except Exception:
                continue
        return out
    except (OSError, ValueError):
        return []


def _save_all(items: list[CustomToolDef], state_dir: Path | None = None) -> Path:
    path = _custom_tools_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps([i.model_dump(mode="json") for i in items], indent=2),
        encoding="utf-8",
    )
    os.replace(tmp, path)
    return path


def save_custom_tool(spec: CustomToolDef, state_dir: Path | None = None) -> CustomToolDef:
    existing = [t for t in load_custom_tools(state_dir) if t.name != spec.name]
    existing.append(spec)
    _save_all(existing, state_dir)
    return spec


def delete_custom_tool(name: str, state_dir: Path | None = None) -> bool:
    clean = name.strip().lower()
    existing = load_custom_tools(state_dir)
    kept = [t for t in existing if t.name != clean]
    if len(kept) == len(existing):
        return False
    _save_all(kept, state_dir)
    return True


def run_custom_tool(spec: CustomToolDef, args: dict[str, Any] | None = None) -> ToolExecutionResult:
    """Execute a sandboxed custom tool (AST math, SSRF-guarded GET, or safe template)."""
    values = dict(args or {})
    if spec.kind == "formula":
        import ast

        from nadia.tools.web_tools import _eval_ast

        expr = spec.expression.strip()
        if not expr:
            return ToolExecutionResult(
                tool=spec.name, ok=False, summary="Custom formula tool has an empty expression."
            )
        # Substitute numeric parameter values cleanly by word boundary.
        for p in spec.params:
            if p not in values:
                return ToolExecutionResult(
                    tool=spec.name, ok=False, summary=f"Missing required parameter '{p}'."
                )
            num = float(values[p])
            expr = re.sub(rf"\b{re.escape(p)}\b", f"({num!r})", expr)
        try:
            tree = ast.parse(expr, mode="eval")
            result = _eval_ast(tree.body)
            rounded = round(float(result), 4)
            summary = (
                spec.template.format_map({**values, "result": rounded})
                if spec.template.strip()
                else f"{spec.name} result: {rounded:g}"
            )
            return ToolExecutionResult(
                tool=spec.name,
                summary=summary,
                data={"result": rounded, "expression": expr, "args": values},
            )
        except Exception as exc:
            return ToolExecutionResult(
                tool=spec.name, ok=False, summary=f"Formula error in '{spec.name}': {exc}"
            )

    if spec.kind == "http_get":
        from urllib.parse import quote_plus

        safe_vals = {k: quote_plus(str(v)) for k, v in values.items()}
        try:
            url = spec.url_template.format_map(safe_vals)
            validate_public_url(url)
            with httpx.Client(timeout=10.0, follow_redirects=True) as client:
                resp = client.get(url)
                resp.raise_for_status()
            snippet = resp.text.strip()[:900]
            return ToolExecutionResult(
                tool=spec.name,
                summary=snippet or "(empty response)",
                data={"url": url, "status": resp.status_code},
            )
        except Exception as exc:
            return ToolExecutionResult(
                tool=spec.name, ok=False, summary=f"HTTP custom tool error: {exc}"
            )

    # text_template
    try:
        rendered = spec.template.format_map(values)
    except Exception as exc:
        return ToolExecutionResult(
            tool=spec.name, ok=False, summary=f"Template error in '{spec.name}': {exc}"
        )
    return ToolExecutionResult(tool=spec.name, summary=rendered, data={"args": values})


def make_custom_tool_callable(spec: CustomToolDef):
    """Create a callable compatible with ToolLifecycleManager."""

    def _invoke(**kwargs: Any) -> ToolExecutionResult:
        return run_custom_tool(spec, kwargs)

    return _invoke


def build_tool_generation_prompt(idea: str) -> str:
    """Build a compact JSON-only prompt so local LLMs draft safe CustomToolDef specs."""
    return (
        "Design a safe N.A.D.I.A. custom tool JSON specification for the user's idea. "
        "Return ONLY valid JSON with these exact keys:\n"
        '- "name": lowercase snake_case identifier (e.g. "bmi_calculator")\n'
        '- "description": short 1-sentence description\n'
        '- "kind": one of "formula", "http_get", "text_template"\n'
        '- "params": array of lowercase snake_case parameter names\n'
        '- "expression": math formula using params and +, -, *, /, ** (only if kind="formula")\n'
        '- "url_template": public https URL with {param} placeholders (only if kind="http_get")\n'
        '- "template": friendly output template using {param} and {result}\n'
        '- "keywords": array of 2-4 trigger keywords\n'
        "No markdown fences, no commentary.\n\n"
        f"User idea: {idea.strip()}"
    )
