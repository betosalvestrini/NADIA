"""Pinned-origin connector execution runtime, confirmation gates & secret scrubbing."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from nadia.connectors.schema import ConnectorAction, ServiceConnectorManifest
from nadia.connectors.store import resolve_connector_secret
from nadia.tools.personal_tools import ToolExecutionResult
from nadia.tools.sandbox_tools import ToolPolicy, validate_connector_url

_MAX_RESPONSE_BYTES = 262_144


def _scrub(text: str, secret: str) -> str:
    if not secret or not text:
        return text
    return text.replace(secret, "***REDACTED***")


def _extract_dotted(data: Any, dotted_path: str) -> Any:
    if not dotted_path.strip():
        return data
    cur = data
    for part in dotted_path.strip().split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit():
            idx = int(part)
            cur = cur[idx] if 0 <= idx < len(cur) else None
        else:
            return None
    return cur


def _build_auth(
    manifest: ServiceConnectorManifest,
    *,
    state_dir: Path | None = None,
) -> tuple[dict[str, str], dict[str, str], tuple[str, str] | None, str]:
    auth = manifest.auth
    headers: dict[str, str] = {"User-Agent": "NADIA-Connector/0.5"}
    query: dict[str, str] = {}
    basic: tuple[str, str] | None = None
    secret = resolve_connector_secret(auth, connector_id=manifest.id, state_dir=state_dir)

    if auth.kind == "bearer_env" and secret:
        headers["Authorization"] = f"Bearer {secret}"
    elif auth.kind == "header_env" and secret:
        hdr = auth.header_name.strip() or "X-Api-Key"
        headers[hdr] = secret
    elif auth.kind == "query_env" and secret:
        qp = auth.query_param.strip() or "api_key"
        query[qp] = secret
    elif auth.kind == "basic_env" and secret:
        user = os.environ.get(auth.username_env, "").strip() if auth.username_env else ""
        basic = (user, secret)

    return headers, query, basic, secret


def _coerce_param(value: Any, param_type: str) -> Any:
    if param_type == "integer":
        return int(value)
    if param_type == "number":
        return float(value)
    if param_type == "boolean":
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "on"}
    return str(value)


def execute_connector_action(
    manifest: ServiceConnectorManifest,
    action: ConnectorAction,
    args: dict[str, Any] | None = None,
    *,
    policy: ToolPolicy | None = None,
    confirmed: bool = False,
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """Execute one declarative connector action under strict guardrails."""
    pol = policy if policy is not None else ToolPolicy()
    tool_name = f"{manifest.tool_prefix()}_{action.name}"
    values = dict(args or {})
    user_confirmed = confirmed or bool(values.pop("confirm", False))

    if not manifest.enabled:
        raise PermissionError(
            f"Connector '{manifest.id}' is disabled (draft). Enable it in Settings -> Integrations."
        )
    if action.is_write and not manifest.allow_writes:
        raise PermissionError(
            f"Write action '{action.method} {action.path}' blocked because "
            f"allow_writes=False on connector '{manifest.id}'."
        )

    # Interpolate path / query / body params cleanly
    path_str = action.path
    query_params: dict[str, Any] = {}
    body_params: dict[str, Any] = {}
    known_names = {p.name for p in action.params}
    for p in action.params:
        if p.name not in values or values[p.name] in (None, ""):
            if p.required:
                return ToolExecutionResult(
                    tool=tool_name,
                    ok=False,
                    summary=f"Missing required parameter '{p.name}' for {tool_name}.",
                )
            continue
        coerced = _coerce_param(values[p.name], p.param_type)
        if p.location == "path":
            path_str = path_str.replace(f"{{{p.name}}}", quote(str(coerced), safe=""))
        elif p.location == "query":
            query_params[p.name] = coerced
        else:
            body_params[p.name] = coerced

    # Pass extra unmapped args to body (for writes) or query (for reads)
    for k, v in values.items():
        if k in known_names or k == "policy" or v in (None, ""):
            continue
        if action.is_write:
            body_params[k] = v
        else:
            query_params[k] = v

    if action.needs_confirmation() and not user_confirmed:
        preview = {
            "service": manifest.name,
            "method": action.method,
            "path": path_str,
            "params": body_params or query_params,
        }
        return ToolExecutionResult(
            tool=tool_name,
            ok=False,
            summary=(
                f"[CONFIRMATION REQUIRED] About to run {action.method} {manifest.base_url}"
                f"{path_str} on {manifest.name}. Ask the user to confirm before executing."
            ),
            data={"confirmation_required": True, "preview": preview},
        )

    full_url = f"{manifest.base_url.rstrip('/')}{path_str}"
    safe_url = validate_connector_url(
        full_url,
        manifest.base_url,
        allow_lan=manifest.allow_lan,
    )
    headers, auth_query, basic_auth, secret = _build_auth(manifest, state_dir=state_dir)
    if manifest.auth.kind != "none" and not secret:
        return ToolExecutionResult(
            tool=tool_name,
            ok=False,
            summary=(
                f"Missing API key/token for '{manifest.name}'. Set env var "
                f"'{manifest.auth.secret_env or 'secret'}' or paste it in Settings -> Integrations."
            ),
            data={"auth_missing": True},
        )
    merged_query = {**auth_query, **query_params}

    t0 = time.perf_counter()
    try:
        collected = bytearray()
        with httpx.Client(
            timeout=min(pol.timeout_s, 10.0),
            follow_redirects=False,
        ) as client:
            with client.stream(
                action.method,
                safe_url,
                params=merged_query or None,
                json=body_params if (action.is_write and body_params) else None,
                headers=headers,
                auth=basic_auth,
            ) as resp:
                if resp.status_code in {301, 302, 303, 307, 308}:
                    raise PermissionError(
                        f"Redirect refused for safety on connector '{manifest.id}'."
                    )
                status_code = resp.status_code
                for chunk in resp.iter_bytes():
                    collected.extend(chunk)
                    if len(collected) >= _MAX_RESPONSE_BYTES:
                        break
        raw_text = _scrub(collected.decode("utf-8", errors="replace"), secret)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    except PermissionError:
        raise
    except Exception as exc:
        msg = _scrub(str(exc), secret)
        return ToolExecutionResult(
            tool=tool_name,
            ok=False,
            summary=f"Connector '{manifest.name}' request failed: {msg}",
        )

    if status_code in {401, 403}:
        return ToolExecutionResult(
            tool=tool_name,
            ok=False,
            summary=(
                f"Authentication failed ({status_code}) on {manifest.name}. "
                "Verify your API key/token in Settings -> Integrations."
            ),
            data={"status_code": status_code, "elapsed_ms": elapsed_ms},
        )
    if status_code >= 400:
        return ToolExecutionResult(
            tool=tool_name,
            ok=False,
            summary=f"{manifest.name} returned HTTP {status_code}: {raw_text[:280]}",
            data={"status_code": status_code, "elapsed_ms": elapsed_ms},
        )

    parsed_json: Any = None
    try:
        parsed_json = json.loads(raw_text)
    except ValueError:
        parsed_json = None

    if parsed_json is not None:
        extracted = _extract_dotted(parsed_json, action.response_extract)
        if extracted is None:
            extracted = parsed_json
        if action.summary_template.strip() and isinstance(extracted, dict):
            try:
                summary = action.summary_template.format_map(extracted)
            except Exception:
                summary = json.dumps(extracted, ensure_ascii=False)[: pol.max_output_chars]
        else:
            summary = json.dumps(extracted, ensure_ascii=False)[: pol.max_output_chars]
        data_out: dict[str, Any] = {
            "status_code": status_code,
            "elapsed_ms": elapsed_ms,
            "result": extracted,
        }
    else:
        summary = raw_text.strip()[: pol.max_output_chars] or f"HTTP {status_code} (empty body)"
        data_out = {"status_code": status_code, "elapsed_ms": elapsed_ms}

    return ToolExecutionResult(
        tool=tool_name,
        ok=True,
        summary=_scrub(summary, secret),
        data=data_out,
    )


def test_connector(
    manifest: ServiceConnectorManifest,
    *,
    action_name: str | None = None,
    state_dir: Path | None = None,
) -> dict[str, Any]:
    """Run a safe read-only connectivity probe against the connector's base_url."""
    target_action: ConnectorAction | None = None
    if action_name:
        target_action = next((a for a in manifest.actions if a.name == action_name), None)
    if target_action is None:
        target_action = next(
            (a for a in manifest.actions if not a.is_write and "{" not in a.path),
            None,
        )

    probe_path = target_action.path if target_action is not None else "/"
    full_url = f"{manifest.base_url.rstrip('/')}{probe_path}"
    safe_url = validate_connector_url(
        full_url, manifest.base_url, allow_lan=manifest.allow_lan
    )
    headers, auth_query, basic_auth, secret = _build_auth(manifest, state_dir=state_dir)

    t0 = time.perf_counter()
    try:
        with httpx.Client(timeout=5.0, follow_redirects=False) as client:
            resp = client.get(
                safe_url,
                params=auth_query or None,
                headers=headers,
                auth=basic_auth,
            )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        preview = _scrub(resp.text.strip()[:260], secret)
        return {
            "ok": 200 <= resp.status_code < 300,
            "reachable": True,
            "auth_required": resp.status_code in {401, 403},
            "has_secret": bool(secret) or manifest.auth.kind == "none",
            "status_code": resp.status_code,
            "probe_url": safe_url,
            "elapsed_ms": elapsed_ms,
            "preview": preview,
        }
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "ok": False,
            "reachable": False,
            "auth_required": False,
            "has_secret": bool(secret) or manifest.auth.kind == "none",
            "status_code": None,
            "probe_url": safe_url,
            "elapsed_ms": elapsed_ms,
            "error": _scrub(str(exc), secret),
        }
