"""Safe chat-callable builder COLD tools for custom tools, widgets & connector drafts.

All tools use strict Pydantic validation, zero exec/eval, zero plaintext secrets, and
atomic JSON writes under the user's N.A.D.I.A. state directory.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from nadia.connectors.schema import (
    ConnectorAction,
    ConnectorAuth,
    ConnectorWidgetSpec,
    ServiceConnectorManifest,
)
from nadia.connectors.store import load_connectors, save_connector
from nadia.tools.custom_tools import (
    CustomToolDef,
    delete_custom_tool,
    load_custom_tools,
    make_custom_tool_callable,
    save_custom_tool,
)
from nadia.tools.personal_tools import ToolExecutionResult
from nadia.tools.sandbox_tools import ToolRiskTier, validate_public_url
from nadia.ui.mascots import load_ui_prefs, save_ui_prefs

# Mirrors WIDGET_CATALOG in src/nadia/ui/static/app.js
BUILTIN_WIDGET_SPECS: dict[str, dict[str, Any]] = {
    "model_speed": {
        "name": "Model & Speed",
        "default_size": "1x1",
        "allowed_sizes": ["1x1"],
    },
    "ram": {
        "name": "RAM Free",
        "default_size": "1x1",
        "allowed_sizes": ["1x1"],
    },
    "cpu": {
        "name": "CPU Usage",
        "default_size": "1x1",
        "allowed_sizes": ["1x1"],
    },
    "tools_status": {
        "name": "Hot/Cold Tools",
        "default_size": "2x1",
        "allowed_sizes": ["2x1"],
    },
    "weather": {
        "name": "Weather",
        "default_size": "2x1",
        "allowed_sizes": ["2x1", "2x2"],
    },
    "location": {
        "name": "Location & Clock",
        "default_size": "1x1",
        "allowed_sizes": ["1x1"],
    },
    "calendar_next": {
        "name": "Next Events",
        "default_size": "2x1",
        "allowed_sizes": ["2x1", "2x2"],
    },
    "tasks": {
        "name": "Tasks & Notes",
        "default_size": "2x1",
        "allowed_sizes": ["2x1", "2x2"],
    },
}


def _split_csv_or_list(value: str | list[str] | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [part.strip() for part in str(value).split(",") if part.strip()]


def _register_live_custom_tool(spec: CustomToolDef) -> None:
    from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER
    from nadia.tools.lifecycle import LazyToolSpec, ToolTemperature

    sig_params = ", ".join(spec.params)
    lazy = LazyToolSpec(
        name=spec.name,
        risk_tier=ToolRiskTier.READ_ONLY,
        temperature=ToolTemperature.COLD,
        module_path="nadia.tools.custom_tools",
        attr_name="run_custom_tool",
        signature=f"{spec.name}({sig_params})",
        description=spec.description,
        keywords=spec.keywords or [spec.name.replace("_", " ")],
        idle_ttl_s=90.0,
    )
    DEFAULT_TOOL_MANAGER.register_custom_spec(lazy, make_custom_tool_callable(spec))


def create_custom_tool(
    name: str,
    description: str,
    kind: str = "formula",
    params: str | list[str] = "",
    expression: str = "",
    url_template: str = "",
    template: str = "",
    keywords: str | list[str] = "",
    *,
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """Create, validate, persist, and immediately register a sandboxed custom tool."""
    clean_kind = kind.strip().lower()
    if clean_kind not in {"formula", "http_get", "text_template"}:
        return ToolExecutionResult(
            tool="create_custom_tool",
            ok=False,
            summary=(
                f"Unsupported tool kind '{kind}'. Use 'formula', 'http_get', or 'text_template'."
            ),
        )

    param_list = _split_csv_or_list(params)
    kw_list = _split_csv_or_list(keywords)

    if clean_kind == "http_get":
        if not url_template.strip():
            return ToolExecutionResult(
                tool="create_custom_tool",
                ok=False,
                summary="http_get custom tools require a public https 'url_template'.",
            )
        sample_url = re.sub(r"\{[a-zA-Z0-9_]+\}", "test", url_template.strip())
        try:
            validate_public_url(sample_url)
        except Exception as exc:
            return ToolExecutionResult(
                tool="create_custom_tool",
                ok=False,
                summary=f"Rejected url_template '{url_template}': {exc}",
            )
    elif clean_kind == "formula" and not expression.strip():
        return ToolExecutionResult(
            tool="create_custom_tool",
            ok=False,
            summary="formula custom tools require a safe math 'expression'.",
        )
    elif clean_kind == "text_template" and not template.strip():
        return ToolExecutionResult(
            tool="create_custom_tool",
            ok=False,
            summary="text_template custom tools require a 'template' string.",
        )

    try:
        spec = CustomToolDef(
            name=name,
            description=description.strip(),
            kind=clean_kind,  # type: ignore[arg-type]
            params=param_list,
            expression=expression.strip(),
            url_template=url_template.strip(),
            template=template.strip(),
            keywords=kw_list or [name.strip().lower().replace("_", " ")],
            enabled=True,
        )
    except Exception as exc:
        return ToolExecutionResult(
            tool="create_custom_tool",
            ok=False,
            summary=f"Invalid custom tool definition: {exc}",
        )

    saved = save_custom_tool(spec, state_dir=state_dir)
    if state_dir is None:
        _register_live_custom_tool(saved)

    sig = f"{saved.name}({', '.join(saved.params)})"
    return ToolExecutionResult(
        tool="create_custom_tool",
        ok=True,
        summary=(
            f"Created and registered custom tool `{sig}` ({saved.kind}) in custom_tools.json. "
            "It is ready to call immediately on the next turn."
        ),
        data={"tool": saved.model_dump(mode="json"), "signature": sig},
    )


def list_custom_tools(*, state_dir: Path | None = None) -> ToolExecutionResult:
    """List all saved sandboxed custom tools."""
    items = load_custom_tools(state_dir=state_dir)
    if not items:
        return ToolExecutionResult(
            tool="list_custom_tools",
            ok=True,
            summary="No custom tools saved yet. Use create_custom_tool to add one.",
            data={"tools": []},
        )
    lines = [
        f"- {t.name}({', '.join(t.params)}) [{t.kind}] "
        f"{'enabled' if t.enabled else 'disabled'}: {t.description}"
        for t in items
    ]
    return ToolExecutionResult(
        tool="list_custom_tools",
        ok=True,
        summary="Saved custom tools:\n" + "\n".join(lines),
        data={"tools": [t.model_dump(mode="json") for t in items]},
    )


def delete_custom_tool_entry(name: str, *, state_dir: Path | None = None) -> ToolExecutionResult:
    """Delete a saved custom tool and unregister it live."""
    clean = name.strip().lower()
    deleted = delete_custom_tool(clean, state_dir=state_dir)
    if not deleted:
        return ToolExecutionResult(
            tool="delete_custom_tool",
            ok=False,
            summary=f"Custom tool '{clean}' was not found.",
        )
    if state_dir is None:
        from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER

        DEFAULT_TOOL_MANAGER.unregister_spec(clean)
    return ToolExecutionResult(
        tool="delete_custom_tool",
        ok=True,
        summary=f"Deleted custom tool '{clean}'.",
        data={"deleted": clean},
    )


def list_dashboard_widgets(*, nadia_home: Path | None = None) -> ToolExecutionResult:
    """List built-in and connector-backed dashboard widgets with enabled status & size."""
    prefs = load_ui_prefs(nadia_home=nadia_home)
    enabled_set = set(prefs.widgets)
    rows: list[dict[str, Any]] = []
    lines: list[str] = []
    for wid, meta in BUILTIN_WIDGET_SPECS.items():
        cur_size = str((prefs.widget_sizes.get(wid) or {}).get("size") or meta["default_size"])
        is_on = wid in enabled_set
        rows.append(
            {
                "id": wid,
                "name": meta["name"],
                "enabled": is_on,
                "size": cur_size,
                "allowed_sizes": meta["allowed_sizes"],
            }
        )
        lines.append(
            f"- {wid} ({meta['name']}): {'ON' if is_on else 'OFF'}, "
            f"size={cur_size}, allowed={'/'.join(meta['allowed_sizes'])}"
        )

    conn_widgets = [
        f"- connector:{c.id} ({c.widget.title or c.name}): "
        f"{'ON' if (c.enabled and c.widget.enabled) else 'OFF'}"
        for c in load_connectors(state_dir=nadia_home)
        if c.widget is not None
    ]
    if conn_widgets:
        lines.append("Connector widgets:")
        lines.extend(conn_widgets)

    return ToolExecutionResult(
        tool="list_dashboard_widgets",
        ok=True,
        summary="Dashboard widgets:\n" + "\n".join(lines),
        data={"widgets": rows, "enabled": list(prefs.widgets)},
    )


def configure_dashboard_widget(
    widget_id: str,
    action: str = "enable",
    size: str = "",
    *,
    nadia_home: Path | None = None,
) -> ToolExecutionResult:
    """Enable, disable, or resize a built-in dashboard widget and persist ui_prefs.json."""
    wid = widget_id.strip().lower()
    if wid not in BUILTIN_WIDGET_SPECS:
        valid = ", ".join(sorted(BUILTIN_WIDGET_SPECS))
        return ToolExecutionResult(
            tool="configure_dashboard_widget",
            ok=False,
            summary=f"Unknown widget_id '{widget_id}'. Valid built-in IDs: {valid}.",
        )

    act = action.strip().lower()
    if act == "add":
        act = "enable"
    elif act == "remove":
        act = "disable"
    if act not in {"enable", "disable", "resize"}:
        return ToolExecutionResult(
            tool="configure_dashboard_widget",
            ok=False,
            summary=f"Unsupported action '{action}'. Use 'enable', 'disable', or 'resize'.",
        )

    meta = BUILTIN_WIDGET_SPECS[wid]
    prefs = load_ui_prefs(nadia_home=nadia_home)
    widgets = list(prefs.widgets)
    widget_sizes = dict(prefs.widget_sizes)
    clean_size = size.strip().lower().replace("×", "x")

    if clean_size:
        if clean_size not in meta["allowed_sizes"]:
            return ToolExecutionResult(
                tool="configure_dashboard_widget",
                ok=False,
                summary=(
                    f"Size '{size}' is not valid for '{wid}'. "
                    f"Allowed sizes: {', '.join(meta['allowed_sizes'])}."
                ),
            )
        widget_sizes[wid] = {**(widget_sizes.get(wid) or {}), "size": clean_size}
    elif act == "resize":
        return ToolExecutionResult(
            tool="configure_dashboard_widget",
            ok=False,
            summary=(
                f"Provide 'size' to resize '{wid}'. "
                f"Allowed sizes: {', '.join(meta['allowed_sizes'])}."
            ),
        )

    if act == "enable":
        if wid not in widgets:
            widgets.append(wid)
    elif act == "disable":
        widgets = [w for w in widgets if w != wid]

    updated = prefs.model_copy(update={"widgets": widgets, "widget_sizes": widget_sizes})
    save_ui_prefs(updated, nadia_home=nadia_home)

    final_size = str((widget_sizes.get(wid) or {}).get("size") or meta["default_size"])
    return ToolExecutionResult(
        tool="configure_dashboard_widget",
        ok=True,
        summary=(
            f"Updated widget '{wid}' ({meta['name']}): action={act}, "
            f"enabled={wid in widgets}, size={final_size}. Saved to ui_prefs.json."
        ),
        data={"widget_id": wid, "action": act, "enabled": wid in widgets, "size": final_size},
    )


def create_connector_draft(
    connector_id: str,
    name: str,
    base_url: str,
    description: str = "",
    auth_kind: str = "bearer_env",
    header_name: str = "Authorization",
    secret_env: str = "",
    action_name: str = "get_status",
    action_path: str = "/",
    action_description: str = "",
    allow_lan: bool = False,
    widget_title: str = "",
    *,
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """Validate and save a read-only, disabled ServiceConnectorManifest draft JSON."""
    clean_auth_kind = auth_kind.strip().lower()
    if clean_auth_kind not in {"none", "bearer_env", "header_env", "basic_env", "query_env"}:
        return ToolExecutionResult(
            tool="create_connector_draft",
            ok=False,
            summary=(
                f"Invalid auth_kind '{auth_kind}'. "
                "Use one of: none, bearer_env, header_env, basic_env, query_env."
            ),
        )

    clean_env = secret_env.strip().upper().replace("-", "_")
    if clean_auth_kind != "none" and not clean_env:
        prefix = re.sub(r"[^A-Z0-9]+", "_", connector_id.strip().upper()).strip("_") or "SERVICE"
        clean_env = f"{prefix}_API_TOKEN"

    widget: ConnectorWidgetSpec | None = None
    if widget_title.strip():
        widget = ConnectorWidgetSpec(
            enabled=True,
            action_name=action_name.strip().lower().replace("-", "_") or "get_status",
            title=widget_title.strip(),
        )

    try:
        action = ConnectorAction(
            name=action_name or "get_status",
            method="GET",
            path=action_path or "/",
            description=action_description.strip() or f"Read data from {name.strip()}",
            keywords=[connector_id.strip().lower().replace("-", " "), name.strip().lower()],
        )
        manifest = ServiceConnectorManifest(
            id=connector_id,
            name=name.strip(),
            description=description.strip(),
            protocol="rest",
            base_url=base_url.strip(),
            allow_lan=bool(allow_lan),
            allow_writes=False,
            enabled=False,
            auth=ConnectorAuth(
                kind=clean_auth_kind,  # type: ignore[arg-type]
                header_name=header_name.strip() or "Authorization",
                secret_env=clean_env if clean_auth_kind != "none" else "",
            ),
            actions=[action],
            widget=widget,
        )
    except Exception as exc:
        return ToolExecutionResult(
            tool="create_connector_draft",
            ok=False,
            summary=f"Invalid connector draft: {exc}",
        )

    saved_path = save_connector(manifest, state_dir=state_dir)
    return ToolExecutionResult(
        tool="create_connector_draft",
        ok=True,
        summary=(
            f"Saved read-only connector draft '{manifest.id}' to {saved_path} "
            "(enabled=false, allow_writes=false, zero plaintext secrets). "
            f"Next step: add credentials in Settings -> Integrations or set env var "
            f"'{clean_env or 'none'}', then run `nadia connectors test {manifest.id}` "
            f"and `nadia connectors enable {manifest.id}`."
        ),
        data={"id": manifest.id, "path": str(saved_path)},
    )


def list_connectors_tool(*, state_dir: Path | None = None) -> ToolExecutionResult:
    """List saved service connector manifests (read-only metadata, no secrets)."""
    items = load_connectors(state_dir=state_dir)
    if not items:
        return ToolExecutionResult(
            tool="list_connectors",
            ok=True,
            summary="No connectors saved yet. Use create_connector_draft to add one.",
            data={"connectors": []},
        )
    lines = [
        f"- {c.id} ({c.name}): {c.base_url} | {'enabled' if c.enabled else 'draft/disabled'} | "
        f"{len(c.actions)} action(s) | widget={'yes' if c.widget and c.widget.enabled else 'no'}"
        for c in items
    ]
    return ToolExecutionResult(
        tool="list_connectors",
        ok=True,
        summary="Saved connectors:\n" + "\n".join(lines),
        data={"connectors": [c.public_summary() for c in items]},
    )
