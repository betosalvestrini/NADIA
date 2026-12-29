"""3-layer service endpoint discovery, OpenAPI 3.x/Swagger 2.0 importer & AI draft prompt."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse

import httpx
import yaml

from nadia.connectors.schema import (
    ConnectorAction,
    ConnectorAuth,
    ConnectorParam,
    ServiceConnectorManifest,
)
from nadia.connectors.store import BUILTIN_BLUEPRINTS, save_connector
from nadia.tools.personal_tools import ToolExecutionResult
from nadia.tools.sandbox_tools import validate_connector_url, validate_public_url

KNOWN_SERVICE_OPENAPI_SPECS: dict[str, dict[str, str]] = {
    "sure": {
        "name": "Sure Finance",
        "openapi_url": "https://raw.githubusercontent.com/we-promise/sure/main/docs/api/openapi.yaml",
        "docs_url": "https://sure.am",
        "secret_env": "NADIA_SURE_API_KEY",
    },
    "sure-am": {
        "name": "Sure Finance",
        "openapi_url": "https://raw.githubusercontent.com/we-promise/sure/main/docs/api/openapi.yaml",
        "docs_url": "https://sure.am",
        "secret_env": "NADIA_SURE_API_KEY",
    },
    "firefly-iii": {
        "name": "Firefly III",
        "openapi_url": "https://api-docs.firefly-iii.org/firefly-iii-api.yaml",
        "docs_url": "https://docs.firefly-iii.org",
        "secret_env": "NADIA_FIREFLY_TOKEN",
    },
    "paperless-ngx": {
        "name": "Paperless-ngx",
        "openapi_url": "",
        "docs_url": "https://docs.paperless-ngx.com/api/",
        "secret_env": "NADIA_PAPERLESS_TOKEN",
    },
    "mealie": {
        "name": "Mealie",
        "openapi_url": "",
        "docs_url": "https://docs.mealie.io",
        "secret_env": "NADIA_MEALIE_TOKEN",
    },
    "immich": {
        "name": "Immich",
        "openapi_url": "https://raw.githubusercontent.com/immich-app/immich/main/open-api/immich-openapi-specs.json",
        "docs_url": "https://immich.app/docs/api/",
        "secret_env": "NADIA_IMMICH_API_KEY",
    },
}

_LIVE_SPEC_PROBE_PATHS: tuple[str, ...] = (
    "/openapi.json",
    "/openapi.yaml",
    "/swagger.json",
    "/api/v1/openapi.json",
    "/api/v1/swagger.json",
    "/api-docs/v1/swagger.json",
    "/api-docs/v1/swagger.yaml",
    "/v3/api-docs",
)
_HEALTH_PROBE_PATHS: tuple[str, ...] = ("/up", "/health", "/api/health", "/api/v1/health")


def _slugify(raw: str) -> str:
    clean = re.sub(r"[^a-z0-9-]+", "-", raw.strip().lower()).strip("-")
    if len(clean) < 2:
        clean = "service"
    if not clean[0].isalpha():
        clean = f"svc-{clean}"
    return clean[:28].rstrip("-")


def _action_slug(method: str, path: str, op_id: str | None = None) -> str:
    if op_id:
        cand = re.sub(r"[^a-z0-9_]+", "_", op_id.strip().lower()).strip("_")
        if cand and cand[0].isalpha():
            return cand[:48].rstrip("_")
    parts = [
        re.sub(r"[^a-z0-9]+", "_", seg.lower()).strip("_")
        for seg in path.split("/")
        if seg and not seg.startswith("{") and seg.lower() not in {"api", "v1", "v2", "v3"}
    ]
    verb = {
        "GET": "get",
        "POST": "create",
        "PUT": "update",
        "PATCH": "update",
        "DELETE": "delete",
    }.get(method.upper(), "call")
    joined = "_".join(parts[-2:]) if parts else "root"
    cand = f"{verb}_{joined}".strip("_")
    cand = re.sub(r"_+", "_", cand)
    if not cand or not cand[0].isalpha():
        cand = f"call_{cand}"
    return cand[:48].rstrip("_")


def _parse_spec_text(raw: str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    text = raw.strip()
    if text.startswith("{"):
        obj = json.loads(text)
    else:
        obj = yaml.safe_load(text)
    if not isinstance(obj, dict):
        raise ValueError("OpenAPI spec must decode to a JSON/YAML object.")
    return obj


def _detect_auth(spec: dict[str, Any], service_id: str) -> ConnectorAuth:
    schemes = (
        (spec.get("components") or {}).get("securitySchemes")
        or spec.get("securityDefinitions")
        or {}
    )
    env_slug = re.sub(r"[^A-Z0-9]+", "_", service_id.upper()).strip("_")
    secret_env = KNOWN_SERVICE_OPENAPI_SPECS.get(service_id, {}).get(
        "secret_env", f"NADIA_{env_slug}_API_KEY"
    )
    if isinstance(schemes, dict):
        for cfg in schemes.values():
            if not isinstance(cfg, dict):
                continue
            stype = str(cfg.get("type") or "").lower()
            if stype == "apikey":
                loc = str(cfg.get("in") or "header").lower()
                name = str(cfg.get("name") or "X-Api-Key")
                if loc == "query":
                    return ConnectorAuth(
                        kind="query_env",
                        query_param=name,
                        secret_env=secret_env,
                        secret_key=service_id,
                    )
                return ConnectorAuth(
                    kind="header_env",
                    header_name=name,
                    secret_env=secret_env,
                    secret_key=service_id,
                )
            if stype == "http" and str(cfg.get("scheme") or "").lower() == "bearer":
                return ConnectorAuth(
                    kind="bearer_env",
                    secret_env=secret_env,
                    secret_key=service_id,
                )
            if stype == "http" and str(cfg.get("scheme") or "").lower() == "basic":
                return ConnectorAuth(
                    kind="basic_env",
                    secret_env=secret_env,
                    secret_key=service_id,
                    username_env=f"NADIA_{env_slug}_USERNAME",
                )
        # Fallback if only oauth2 exists
        for cfg in schemes.values():
            if isinstance(cfg, dict) and str(cfg.get("type") or "").lower() == "oauth2":
                return ConnectorAuth(
                    kind="bearer_env",
                    secret_env=secret_env,
                    secret_key=service_id,
                )
    return ConnectorAuth(kind="none")


def _extract_openapi_params(op: dict[str, Any], path_item: dict[str, Any]) -> list[ConnectorParam]:
    out: list[ConnectorParam] = []
    seen: set[str] = set()
    raw_params = [*(path_item.get("parameters") or []), *(op.get("parameters") or [])]
    for p in raw_params:
        if not isinstance(p, dict) or not p.get("name"):
            continue
        loc = str(p.get("in") or "query").lower()
        if loc not in {"path", "query"}:
            continue
        pname = re.sub(r"[^a-z0-9_]", "_", str(p["name"]).lower()).strip("_")
        if not pname or pname in seen:
            continue
        seen.add(pname)
        schema = p.get("schema") or {}
        ptype = str(schema.get("type") or p.get("type") or "string").lower()
        if ptype not in {"string", "number", "integer", "boolean"}:
            ptype = "string"
        out.append(
            ConnectorParam(
                name=pname[:31],
                location=loc,  # type: ignore[arg-type]
                param_type=ptype,  # type: ignore[arg-type]
                required=bool(p.get("required") or loc == "path"),
                description=str(p.get("description") or "")[:120],
            )
        )
    # Extract simple top-level JSON body properties for writes
    rb = op.get("requestBody") or {}
    content = (rb.get("content") or {}).get("application/json") or {}
    bschema = content.get("schema") or {}
    props = bschema.get("properties") or {}
    req_set = set(bschema.get("required") or [])
    for k, v in list(props.items())[:8]:
        pname = re.sub(r"[^a-z0-9_]", "_", str(k).lower()).strip("_")
        if not pname or pname in seen:
            continue
        seen.add(pname)
        ptype = str((v or {}).get("type") or "string").lower()
        if ptype not in {"string", "number", "integer", "boolean"}:
            ptype = "string"
        out.append(
            ConnectorParam(
                name=pname[:31],
                location="body",
                param_type=ptype,  # type: ignore[arg-type]
                required=k in req_set,
                description=str((v or {}).get("description") or "")[:120],
            )
        )
    return out[:12]


def import_openapi_spec(
    raw_spec: str | dict[str, Any],
    *,
    service_id: str,
    name: str = "",
    base_url: str,
    allow_lan: bool = False,
    include_writes: bool = True,
    max_actions: int = 40,
    openapi_url: str = "",
) -> tuple[ServiceConnectorManifest, list[dict[str, Any]]]:
    """Parse OpenAPI 3.x / Swagger 2.0 JSON or YAML into a safe read-only draft manifest."""
    spec = _parse_spec_text(raw_spec)
    cid = _slugify(service_id)
    info = spec.get("info") or {}
    svc_name = name.strip() or str(info.get("title") or cid.title())
    svc_desc = str(info.get("description") or f"Imported OpenAPI connector for {svc_name}")[:240]
    auth = _detect_auth(spec, cid)
    paths = spec.get("paths") or {}

    discovered: list[dict[str, Any]] = []
    actions: list[ConnectorAction] = []
    used_names: set[str] = set()

    # Prefer non-auth-bootstrap user endpoints first, GET reads before writes
    entries: list[tuple[int, str, str, dict[str, Any], dict[str, Any]]] = []
    for path_str, path_item in paths.items():
        if not isinstance(path_item, dict) or not str(path_str).startswith("/"):
            continue
        for method_key, op in path_item.items():
            m_up = method_key.upper()
            if m_up not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                continue
            if not isinstance(op, dict):
                continue
            is_auth = "/auth/" in str(path_str).lower() or "/oauth/" in str(path_str).lower()
            prio = (2 if is_auth else 0) + (0 if m_up == "GET" else 1)
            entries.append((prio, str(path_str), m_up, op, path_item))
    entries.sort(key=lambda item: (item[0], item[1], item[2]))

    for _prio, path_str, m_up, op, path_item in entries:
        is_write = m_up in {"POST", "PUT", "PATCH", "DELETE"}
        summary = str(op.get("summary") or op.get("description") or f"{m_up} {path_str}")[:160]
        tags = [str(t) for t in (op.get("tags") or []) if t]
        params = _extract_openapi_params(op, path_item)
        discovered.append(
            {
                "method": m_up,
                "path": path_str,
                "summary": summary,
                "tags": tags,
                "is_write": is_write,
                "param_count": len(params),
            }
        )
        if is_write and not include_writes:
            continue
        if len(actions) >= max_actions:
            continue
        if "/auth/" in path_str.lower() or "/oauth/" in path_str.lower():
            continue
        aname = _action_slug(m_up, path_str, op.get("operationId"))
        base_aname = aname
        suffix = 2
        while aname in used_names:
            aname = f"{base_aname[:44]}_{suffix}"
            suffix += 1
        used_names.add(aname)
        kw = sorted(
            {
                cid.replace("-", " "),
                *(t.lower() for t in tags[:2]),
                *(
                    seg.lower()
                    for seg in path_str.split("/")
                    if seg
                    and not seg.startswith("{")
                    and seg.lower() not in {"api", "v1", "v2", "v3"}
                ),
            }
        )[:6]
        try:
            actions.append(
                ConnectorAction(
                    name=aname,
                    method=m_up,  # type: ignore[arg-type]
                    path=path_str,
                    description=summary,
                    keywords=kw,
                    params=params,
                    requires_confirmation=True if m_up == "DELETE" else None,
                )
            )
        except Exception:
            continue

    manifest = ServiceConnectorManifest(
        id=cid,
        name=svc_name,
        description=svc_desc,
        protocol="rest",
        base_url=base_url,
        allow_lan=allow_lan,
        allow_writes=False,
        enabled=False,
        openapi_url=openapi_url,
        auth=auth,
        actions=actions,
    )
    return manifest, discovered


def _fetch_text_safe(url: str, *, pinned_base: str | None = None, allow_lan: bool = False) -> str:
    if pinned_base:
        safe = validate_connector_url(url, pinned_base, allow_lan=allow_lan)
    else:
        safe = validate_public_url(url)
    with httpx.Client(timeout=12.0, follow_redirects=False) as client:
        resp = client.get(safe, headers={"User-Agent": "NADIA-Discovery/0.5"})
        resp.raise_for_status()
        return resp.text


def _lookup_known_spec(service_name: str) -> dict[str, str] | None:
    low = service_name.strip().lower()
    if low in KNOWN_SERVICE_OPENAPI_SPECS:
        return KNOWN_SERVICE_OPENAPI_SPECS[low]
    for key, meta in KNOWN_SERVICE_OPENAPI_SPECS.items():
        if key in low or meta["name"].lower() in low:
            return meta
    return None


def _is_lan_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return (
        host == "localhost"
        or host.endswith(".local")
        or host.startswith(("127.", "10.", "192.168."))
        or bool(re.match(r"^172\.(1[6-9]|2\d|3[0-1])\.", host))
    )


def discover_service_endpoints(
    service_name: str,
    *,
    base_url: str = "",
    allow_lan: bool | None = None,
    probe_live: bool = True,
    web_fallback: bool = True,
    save_draft: bool = False,
    state_dir=None,
) -> dict[str, Any]:
    """3-layer discovery: live OpenAPI probe -> upstream/GitHub/web docs -> live GET verify."""
    cid = _slugify(service_name.replace(".am", "").replace(".", "-"))
    resolved_base = base_url.strip().rstrip("/")
    lan_flag = _is_lan_url(resolved_base) if (allow_lan is None and resolved_base) else bool(
        allow_lan
    )
    spec_source = ""
    raw_spec_text = ""
    health_status: dict[str, Any] = {}
    web_refs: list[dict[str, str]] = []

    # Layer 1: Live OpenAPI & health probe on user's instance
    if resolved_base:
        with httpx.Client(timeout=4.0, follow_redirects=False) as client:
            for hp in _HEALTH_PROBE_PATHS:
                try:
                    u = validate_connector_url(
                        f"{resolved_base}{hp}", resolved_base, allow_lan=lan_flag
                    )
                    r = client.get(u)
                    if r.status_code in {200, 204}:
                        health_status = {"path": hp, "status_code": r.status_code}
                        break
                except Exception:
                    continue
            for sp in _LIVE_SPEC_PROBE_PATHS:
                try:
                    u = validate_connector_url(
                        f"{resolved_base}{sp}", resolved_base, allow_lan=lan_flag
                    )
                    r = client.get(u)
                    if r.status_code == 200 and len(r.text) > 100 and (
                        "openapi" in r.text.lower() or "swagger" in r.text.lower()
                    ):
                        raw_spec_text = r.text
                        spec_source = f"live:{u}"
                        break
                except Exception:
                    continue

    # Layer 2: Curated upstream OpenAPI catalog + web search fallback
    known = _lookup_known_spec(service_name)
    if not raw_spec_text and known and known.get("openapi_url"):
        try:
            raw_spec_text = _fetch_text_safe(known["openapi_url"])
            spec_source = f"upstream:{known['openapi_url']}"
        except Exception:
            pass

    if not raw_spec_text and web_fallback:
        try:
            from nadia.tools.web_search import search_web_live

            hits = search_web_live(f"{service_name} REST API openapi endpoints", max_results=5)
            web_refs = [{"title": h.title, "url": h.url, "snippet": h.snippet[:160]} for h in hits]
        except Exception:
            web_refs = []

    manifest: ServiceConnectorManifest | None = None
    discovered_endpoints: list[dict[str, Any]] = []
    if raw_spec_text:
        target_base = resolved_base or (
            BUILTIN_BLUEPRINTS.get(cid, {}).get("base_url") or "http://localhost:8080"
        )
        manifest, discovered_endpoints = import_openapi_spec(
            raw_spec_text,
            service_id=cid,
            name=(known or {}).get("name", ""),
            base_url=target_base,
            allow_lan=lan_flag,
            include_writes=True,
            max_actions=40,
            openapi_url=spec_source.split(":", 1)[1] if ":" in spec_source else "",
        )
    elif cid in BUILTIN_BLUEPRINTS or (
        cid.startswith("sure") and "sure" in BUILTIN_BLUEPRINTS
    ):
        bp_key = cid if cid in BUILTIN_BLUEPRINTS else "sure"
        bp = BUILTIN_BLUEPRINTS[bp_key]
        target_base = resolved_base or bp["base_url"]
        data = {**bp, "base_url": target_base, "allow_lan": lan_flag}
        manifest = ServiceConnectorManifest.model_validate(data)
        spec_source = f"blueprint:{bp_key}"
        discovered_endpoints = [
            {
                "method": a.method,
                "path": a.path,
                "summary": a.description,
                "tags": [],
                "is_write": a.is_write,
                "param_count": len(a.params),
            }
            for a in manifest.actions
        ]

    # Layer 3: Safe read-only route verification on the live instance
    live_probes: list[dict[str, Any]] = []
    if probe_live and resolved_base and discovered_endpoints:
        get_paths = [
            e["path"]
            for e in discovered_endpoints
            if not e["is_write"] and "{" not in e["path"] and "/auth/" not in e["path"].lower()
        ][:12]
        with httpx.Client(timeout=3.5, follow_redirects=False) as client:
            for path_str in get_paths:
                try:
                    u = validate_connector_url(
                        f"{resolved_base}{path_str}", resolved_base, allow_lan=lan_flag
                    )
                    r = client.get(u)
                    live_probes.append(
                        {
                            "path": path_str,
                            "status_code": r.status_code,
                            "exists": r.status_code in {200, 204, 401, 403},
                            "auth_required": r.status_code in {401, 403},
                        }
                    )
                except Exception as exc:
                    live_probes.append({"path": path_str, "error": str(exc)[:100]})

    saved_path: str | None = None
    if save_draft and manifest is not None:
        saved_path = str(save_connector(manifest, state_dir=state_dir))

    return {
        "service_id": manifest.id if manifest else cid,
        "base_url": resolved_base,
        "allow_lan": lan_flag,
        "spec_source": spec_source or "web_only",
        "health": health_status,
        "auth_detected": (
            manifest.auth.model_dump(mode="json") if manifest else {"kind": "unknown"}
        ),
        "total_endpoints": len(discovered_endpoints),
        "endpoints": discovered_endpoints,
        "live_probes": live_probes,
        "web_refs": web_refs,
        "saved_draft_path": saved_path,
        "draft_manifest": manifest.model_dump(mode="json") if manifest else None,
    }


def build_connector_draft_prompt(
    idea: str,
    *,
    base_url: str = "",
    discovered_summary: str = "",
) -> str:
    """Build a compact JSON-only prompt so local LLMs draft ServiceConnectorManifest JSON."""
    return (
        "Design a safe N.A.D.I.A. ServiceConnectorManifest JSON (read-only draft). "
        "Return ONLY valid JSON with keys: id, name, description, base_url, allow_lan, "
        "allow_writes (MUST be false), enabled (MUST be false), auth "
        '({kind:"bearer_env"|"header_env"|"none", header_name, secret_env}), '
        "and actions ([{name, method, path, description, keywords, params}]).\n"
        f"Base URL: {base_url or '(ask user)'}\n"
        f"Discovered hints: {discovered_summary[:600]}\n"
        f"User request: {idea.strip()}\n"
        "No markdown fences, no commentary."
    )


def discover_and_draft_connector_tool(
    service: str,
    base_url: str = "",
) -> ToolExecutionResult:
    """COLD chat skill: discover all endpoints for a service & save a safe disabled draft."""
    res = discover_service_endpoints(
        service,
        base_url=base_url,
        probe_live=bool(base_url.strip()),
        save_draft=True,
    )
    if res["draft_manifest"] is None:
        refs = "; ".join(f"{r['title']} ({r['url']})" for r in res["web_refs"][:3])
        return ToolExecutionResult(
            tool="discover_and_draft_connector",
            ok=False,
            summary=(
                f"No OpenAPI spec found automatically for '{service}'. "
                f"Web leads: {refs or 'none'}. Paste an OpenAPI URL/JSON in "
                "Settings -> Integrations -> Connected Services."
            ),
            data=res,
        )
    auth = res["auth_detected"]
    live_ok = sum(1 for p in res["live_probes"] if p.get("exists"))
    auth_desc = (
        f"{auth.get('kind')} ({auth.get('header_name') or auth.get('query_param')}, "
        f"env={auth.get('secret_env')})"
        if auth.get("kind") != "none"
        else "none"
    )
    summary = (
        f"Discovered {res['total_endpoints']} endpoints for '{res['service_id']}' "
        f"via {res['spec_source']}. Auth: {auth_desc}. "
        f"Live probe confirmed {live_ok}/{len(res['live_probes'])} read routes. "
        f"Saved disabled read-only draft to {res['saved_draft_path']}. "
        f"Add your API key and enable it in Settings -> Integrations or run "
        f"'nadia connectors enable {res['service_id']}'."
    )
    return ToolExecutionResult(tool="discover_and_draft_connector", summary=summary, data=res)
