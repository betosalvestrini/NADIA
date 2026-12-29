"""Guardrailed Home Assistant local REST connector tools (Phase 5)."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from nadia.connectors.schema import ConnectorAuth
from nadia.connectors.store import resolve_connector_secret
from nadia.state_io import scrub_secret
from nadia.tools.personal_tools import ToolExecutionResult
from nadia.tools.sandbox_tools import ToolPolicy, validate_connector_url

_SENSITIVE_DOMAINS = {"lock", "alarm_control_panel", "cover"}
_CONTROLLABLE_DOMAINS = {
    "light",
    "switch",
    "fan",
    "media_player",
    "climate",
    "scene",
    "script",
    "cover",
    "lock",
    "input_boolean",
}
_CATEGORY_DOMAINS: dict[str, set[str]] = {
    "light": {"light"},
    "lights": {"light"},
    "lamp": {"light"},
    "lamps": {"light"},
    "bulb": {"light"},
    "bulbs": {"light"},
    "led": {"light"},
    "strip": {"light"},
    "bars": {"light"},
    "tv": {"media_player"},
    "tvs": {"media_player"},
    "television": {"media_player"},
    "speaker": {"media_player"},
    "speakers": {"media_player"},
    "media": {"media_player"},
    "soundbar": {"media_player"},
    "stereo": {"media_player"},
    "chromecast": {"media_player"},
    "sensor": {"sensor", "binary_sensor"},
    "sensors": {"sensor", "binary_sensor"},
    "temperature": {"sensor", "binary_sensor"},
    "temp": {"sensor", "binary_sensor"},
    "humidity": {"sensor", "binary_sensor"},
    "motion": {"sensor", "binary_sensor"},
    "battery": {"sensor", "binary_sensor"},
    "power": {"sensor", "binary_sensor"},
    "energy": {"sensor", "binary_sensor"},
    "switch": {"switch"},
    "switches": {"switch"},
    "plug": {"switch"},
    "plugs": {"switch"},
    "outlet": {"switch"},
    "outlets": {"switch"},
    "fan": {"fan"},
    "fans": {"fan"},
    "ac": {"climate"},
    "thermostat": {"climate"},
    "climate": {"climate"},
    "heater": {"climate"},
    "heating": {"climate"},
    "cooling": {"climate"},
    "lock": {"lock"},
    "locks": {"lock"},
    "blind": {"cover"},
    "blinds": {"cover"},
    "curtain": {"cover"},
    "curtains": {"cover"},
    "shade": {"cover"},
    "shades": {"cover"},
    "cover": {"cover"},
    "covers": {"cover"},
    "garage": {"cover"},
    "scene": {"scene"},
    "scenes": {"scene"},
    "script": {"script"},
    "scripts": {"script"},
}
_BULK_WORDS = {"all", "every", "everything"}
_GENERIC_CATEGORY_WORDS = set(_CATEGORY_DOMAINS) | {"device", "devices", "entity", "entities"}
_FILLER_WORDS = {"my", "the", "a", "an", "please", "in", "on", "at", "home", "assistant"}


def _infer_category_domains(tokens: list[str]) -> set[str]:
    domains: set[str] = set()
    for tok in tokens:
        mapped = _CATEGORY_DOMAINS.get(tok.lower())
        if mapped:
            domains |= mapped
    return domains


def _compact_ha_item(ent: dict[str, Any]) -> dict[str, Any]:
    eid = str(ent.get("entity_id") or "")
    dom = eid.split(".", 1)[0] if "." in eid else ""
    return {
        "entity_id": eid,
        "name": str(ent.get("name") or eid),
        "state": str(ent.get("state") or "unknown"),
        "domain": dom,
        "controllable": dom in _CONTROLLABLE_DOMAINS,
    }


def summarize_ha_entities(entities: list[dict[str, Any]]) -> dict[str, Any]:
    """Group raw Home Assistant state dicts into dashboard categories and counts."""
    categories: dict[str, list[dict[str, Any]]] = {
        "lights": [],
        "media": [],
        "switches": [],
        "climate": [],
        "covers_locks": [],
        "sensors": [],
    }
    for raw in entities:
        if not isinstance(raw, dict):
            continue
        eid = str(raw.get("entity_id") or "")
        if "." not in eid:
            continue
        dom = eid.split(".", 1)[0]
        attrs = raw.get("attributes")
        name = raw.get("name")
        if not name and isinstance(attrs, dict):
            name = attrs.get("friendly_name")
        item = _compact_ha_item(
            {"entity_id": eid, "name": name or eid, "state": raw.get("state")}
        )
        if dom == "light":
            categories["lights"].append(item)
        elif dom == "media_player":
            categories["media"].append(item)
        elif dom in {"switch", "input_boolean"}:
            categories["switches"].append(item)
        elif dom in {"climate", "fan"}:
            categories["climate"].append(item)
        elif dom in {"cover", "lock"}:
            categories["covers_locks"].append(item)
        elif dom in {"sensor", "binary_sensor"}:
            categories["sensors"].append(item)

    lights_total = len(categories["lights"])
    lights_on = sum(1 for x in categories["lights"] if x["state"].lower() == "on")
    media_total = len(categories["media"])
    inactive_media = {"off", "unavailable", "unknown", "standby"}
    media_on = sum(1 for x in categories["media"] if x["state"].lower() not in inactive_media)
    switches_total = len(categories["switches"])
    switches_on = sum(1 for x in categories["switches"] if x["state"].lower() == "on")
    climate_total = len(categories["climate"])
    covers_total = len(categories["covers_locks"])
    sensors_total = len(categories["sensors"])

    if lights_total:
        headline = f"{lights_on} / {lights_total} lights on"
    else:
        total_ctrl = media_total + switches_total + climate_total + covers_total
        headline = f"{total_ctrl} devices" if total_ctrl else f"{sensors_total} sensors"

    sub_parts: list[str] = []
    if media_total:
        sub_parts.append(f"{media_total} TV/media")
    if switches_total:
        sw_lbl = "switch" if switches_total == 1 else "switches"
        sub_parts.append(f"{switches_total} {sw_lbl}")
    if climate_total:
        sub_parts.append(f"{climate_total} climate")
    if covers_total:
        sub_parts.append(f"{covers_total} lock/cover")
    if sensors_total:
        sub_parts.append(f"{sensors_total} sensors")

    visible_sensors = [
        s for s in categories["sensors"] if s["state"].lower() not in {"unknown", "unavailable"}
    ][:16]
    categories["sensors"] = visible_sensors

    return {
        "lights_on": lights_on,
        "lights_total": lights_total,
        "media_on": media_on,
        "media_total": media_total,
        "switches_on": switches_on,
        "switches_total": switches_total,
        "climate_total": climate_total,
        "covers_locks_total": covers_total,
        "sensors_total": sensors_total,
        "headline": headline,
        "sub": " · ".join(sub_parts) if sub_parts else "Connected",
        "categories": categories,
    }


def _ha_connector_state(state_dir: Path | None = None) -> tuple[bool, bool, str]:
    """Return (configured_as_connector, enabled, allow_writes, url)."""
    from nadia.connectors.store import get_connector

    conn = get_connector("homeassistant", state_dir=state_dir)
    if conn is None:
        return False, False, ""
    return bool(conn.enabled), bool(conn.allow_writes), conn.base_url.rstrip("/")


def _ha_config(state_dir: Path | None = None) -> tuple[str, str]:
    url = os.environ.get("HA_URL", "").strip().rstrip("/")
    auth = ConnectorAuth(kind="bearer_env", secret_env="HA_TOKEN", secret_key="homeassistant")
    token = resolve_connector_secret(auth, connector_id="homeassistant", state_dir=state_dir)
    if not url:
        from nadia.connectors.store import get_connector

        conn = get_connector("homeassistant", state_dir=state_dir)
        if conn is not None:
            url = conn.base_url.rstrip("/")
    return url, token


def _scrub(text: str, token: str) -> str:
    return scrub_secret(text, token)


def _ha_request(
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    state_dir: Path | None = None,
) -> tuple[bool, int, Any, str]:
    base_url, token = _ha_config(state_dir)
    if not base_url or not token:
        msg = "Home Assistant not configured (set HA_URL & HA_TOKEN or connect it)."
        return False, 0, None, msg
    safe_url = validate_connector_url(f"{base_url}{path}", base_url, allow_lan=True)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    try:
        with httpx.Client(timeout=8.0, follow_redirects=False) as client:
            resp = client.request(method, safe_url, headers=headers, json=body)
            raw = _scrub(resp.text[:262_144], token)
            try:
                parsed = json.loads(raw) if raw else None
            except ValueError:
                parsed = raw
            return (200 <= resp.status_code < 300), resp.status_code, parsed, raw
    except Exception as exc:
        return False, 0, None, _scrub(str(exc), token)


def ha_list_entities(domain: str = "", *, state_dir: Path | None = None) -> ToolExecutionResult:
    """List Home Assistant entities (optionally filtered by domain or category alias)."""
    ok, code, data, raw = _ha_request("GET", "/api/states", state_dir=state_dir)
    if not ok or not isinstance(data, list):
        return ToolExecutionResult(
            tool="ha_list_entities",
            ok=False,
            summary=f"Home Assistant error ({code}): {raw[:200]}",
        )
    dom_raw = domain.strip().lower().rstrip(".")
    allowed_domains = _CATEGORY_DOMAINS.get(dom_raw, {dom_raw} if dom_raw else set())
    items = []
    for st in data:
        if not isinstance(st, dict):
            continue
        eid = str(st.get("entity_id") or "")
        ent_dom = eid.split(".", 1)[0] if "." in eid else ""
        if allowed_domains and ent_dom not in allowed_domains:
            continue
        attrs = st.get("attributes") or {}
        items.append(
            {
                "entity_id": eid,
                "state": st.get("state"),
                "name": attrs.get("friendly_name", eid),
            }
        )
    if not dom_raw:
        summ = summarize_ha_entities(data)
        summary = (
            f"Found {len(items)} Home Assistant entity(s): {summ['headline']} ({summ['sub']})."
        )
    else:
        summary = f"Found {len(items)} Home Assistant '{dom_raw}' entity(s)."
    return ToolExecutionResult(
        tool="ha_list_entities",
        ok=True,
        summary=summary,
        data={"entities": items[:80]},
    )


def ha_get_state(entity_id: str, *, state_dir: Path | None = None) -> ToolExecutionResult:
    """Read state of a single Home Assistant entity."""
    eid = entity_id.strip().lower()
    if "." not in eid:
        return ToolExecutionResult(
            tool="ha_get_state",
            ok=False,
            summary="Provide a valid entity_id like 'light.living_room'.",
        )
    ok, code, data, raw = _ha_request("GET", f"/api/states/{eid}", state_dir=state_dir)
    if not ok or not isinstance(data, dict):
        return ToolExecutionResult(
            tool="ha_get_state",
            ok=False,
            summary=f"Home Assistant error ({code}) for '{eid}': {raw[:200]}",
        )
    return ToolExecutionResult(
        tool="ha_get_state",
        ok=True,
        summary=f"{eid} is currently '{data.get('state')}'.",
        data={"entity": data},
    )


def ha_call_service(
    domain: str,
    service: str,
    entity_id: str,
    data_json: str = "",
    *,
    confirmed: bool = False,
    policy: ToolPolicy | None = None,
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """Call a Home Assistant service under strict opt-in write + confirmation guardrails."""
    pol = policy if policy is not None else ToolPolicy()
    dom = domain.strip().lower()
    svc = service.strip().lower()
    eid = entity_id.strip().lower()
    if not dom or not svc or "." not in eid:
        return ToolExecutionResult(
            tool="ha_call_service",
            ok=False,
            summary="Provide domain, service, and entity_id (e.g., light, turn_on, light.desk).",
        )
    conn_enabled, conn_allow_writes, _conn_url = _ha_connector_state(state_dir)
    writes_allowed = pol.allow_side_effects or (conn_enabled and conn_allow_writes)
    if not writes_allowed:
        raise PermissionError(
            "Home Assistant service call blocked: enable 'Writes On' and 'Enable' on the "
            "Home Assistant card in Settings -> Integrations (or pass --allow-side-effects)."
        )
    if dom in _SENSITIVE_DOMAINS and not confirmed:
        return ToolExecutionResult(
            tool="ha_call_service",
            ok=False,
            summary=(
                f"[CONFIRMATION REQUIRED] About to call {dom}.{svc} on {eid}. "
                "Ask the user to confirm before controlling locks, alarms, or covers."
            ),
            data={"confirmation_required": True, "domain": dom, "service": svc, "entity_id": eid},
        )
    payload: dict[str, Any] = {"entity_id": eid}
    if data_json.strip():
        try:
            extra = json.loads(data_json)
            if isinstance(extra, dict):
                payload.update(extra)
        except ValueError:
            return ToolExecutionResult(
                tool="ha_call_service",
                ok=False,
                summary="Invalid JSON in data_json.",
            )
    ok, code, data, raw = _ha_request(
        "POST", f"/api/services/{dom}/{svc}", body=payload, state_dir=state_dir
    )
    if not ok:
        return ToolExecutionResult(
            tool="ha_call_service",
            ok=False,
            summary=f"Home Assistant {dom}.{svc} failed ({code}): {raw[:200]}",
        )
    return ToolExecutionResult(
        tool="ha_call_service",
        ok=True,
        summary=f"Executed {dom}.{svc} on {eid}.",
        data={"status_code": code, "result": data},
    )


LlmEntityResolver = Callable[[str, list[dict[str, Any]]], str | list[str] | dict[str, Any] | None]


def _fetch_all_entities(
    state_dir: Path | None = None,
) -> tuple[bool, int, list[dict[str, Any]], str]:
    """Fetch all Home Assistant entities with no truncation cap."""
    ok_raw, code_raw, data_raw, raw_txt = _ha_request("GET", "/api/states", state_dir=state_dir)
    if not ok_raw or not isinstance(data_raw, list):
        return False, code_raw, [], raw_txt
    entities: list[dict[str, Any]] = []
    for st in data_raw:
        if not isinstance(st, dict):
            continue
        eid_s = str(st.get("entity_id") or "")
        attrs = st.get("attributes") or {}
        entities.append(
            {
                "entity_id": eid_s,
                "state": st.get("state"),
                "name": attrs.get("friendly_name", eid_s),
            }
        )
    return True, code_raw, entities, raw_txt


def _controllable_entities(entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        e
        for e in entities
        if str(e.get("entity_id", "")).split(".", 1)[0] in _CONTROLLABLE_DOMAINS
    ]


def _call_llm_resolver(
    target_name: str,
    pool: list[dict[str, Any]],
    all_entities: list[dict[str, Any]],
    llm_resolver: LlmEntityResolver,
    *,
    allow_multi: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    by_id = {str(e.get("entity_id") or "").lower(): e for e in pool}
    if not by_id:
        by_id = {str(e.get("entity_id") or "").lower(): e for e in all_entities}
    try:
        picked = llm_resolver(target_name, pool)
    except Exception:
        return [], []
    if isinstance(picked, str):
        ent = by_id.get(picked.strip().lower())
        return ([ent], []) if ent is not None else ([], [])
    if isinstance(picked, list):
        matched = [
            by_id[str(eid).strip().lower()]
            for eid in picked
            if str(eid).strip().lower() in by_id
        ]
        if allow_multi and matched:
            return matched, []
        if len(matched) == 1:
            return matched, []
        if len(matched) > 1:
            return [], matched[:5]
        return [], []
    if isinstance(picked, dict):
        eids = picked.get("entity_ids")
        if isinstance(eids, list) and eids:
            matched = [
                by_id[str(eid).strip().lower()]
                for eid in eids
                if str(eid).strip().lower() in by_id
            ]
            if allow_multi and matched:
                return matched, []
            if len(matched) == 1:
                return matched, []
            if len(matched) > 1:
                return [], matched[:5]
        amb = picked.get("ambiguous")
        if isinstance(amb, list) and amb:
            matched = [
                by_id[str(eid).strip().lower()]
                for eid in amb
                if str(eid).strip().lower() in by_id
            ]
            if len(matched) == 1:
                return matched, []
            if len(matched) > 1:
                return [], matched[:5]
        eid_val = picked.get("entity_id")
        if isinstance(eid_val, str) and eid_val.strip().lower() in by_id:
            return [by_id[eid_val.strip().lower()]], []
    return [], []


def _match_entities(
    target_name: str,
    entities: list[dict[str, Any]],
    *,
    action: str = "toggle",
    llm_resolver: LlmEntityResolver | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Match a target name to 1+ entities (bulk), ambiguity candidates, or none.

    Filters to controllable domains FIRST for control actions, and narrows by inferred
    device category (lights, tv/media, sensors, switches, etc.) when present.
    """
    base_pool = entities if action == "status" else _controllable_entities(entities)
    raw_target = re.sub(r"[^a-z0-9\s]+", " ", target_name.lower()).strip()
    tokens = [t for t in raw_target.split() if t and t not in _FILLER_WORDS]

    cat_domains = _infer_category_domains(tokens)
    pool = base_pool
    if cat_domains:
        narrowed = [
            e
            for e in base_pool
            if str(e.get("entity_id") or "").split(".", 1)[0] in cat_domains
        ]
        if narrowed:
            pool = narrowed

    is_bulk = any(t in _BULK_WORDS for t in tokens)
    if is_bulk:
        qualifiers = [
            t for t in tokens if t not in _BULK_WORDS and t not in _GENERIC_CATEGORY_WORDS
        ]
        if not qualifiers:
            return pool, []
        q_str = " ".join(qualifiers)
        matched_bulk: list[dict[str, Any]] = []
        for ent in pool:
            eid = str(ent.get("entity_id") or "")
            slug = eid.split(".", 1)[1].replace("_", " ").lower() if "." in eid else ""
            fname = str(ent.get("name") or "").lower()
            hay = f"{fname} {slug}".strip()
            if q_str in hay or all(q in hay for q in qualifiers):
                matched_bulk.append(ent)
        if matched_bulk:
            return matched_bulk, []
        if llm_resolver is not None:
            return _call_llm_resolver(target_name, pool, entities, llm_resolver, allow_multi=True)
        return [], []

    match_tokens = [t for t in tokens if t not in _BULK_WORDS]
    query_str = " ".join(match_tokens)
    scored: list[tuple[int, dict[str, Any]]] = []
    if match_tokens:
        for ent in pool:
            eid = str(ent.get("entity_id") or "")
            dom = eid.split(".", 1)[0] if "." in eid else ""
            slug = eid.split(".", 1)[1].replace("_", " ").lower() if "." in eid else ""
            fname = str(ent.get("name") or "").lower()
            hay = f"{fname} {slug}".strip()
            score = 0
            if dom in _CONTROLLABLE_DOMAINS:
                score += 2
            if query_str and (fname == query_str or slug == query_str):
                score += 18
            elif fname and fname in match_tokens:
                score += 12
            elif slug and slug in match_tokens:
                score += 12
            if query_str and query_str in hay:
                score += 10
            score += sum(3 for tok in match_tokens if tok in hay)
            if score >= 5:
                scored.append((score, ent))

    scored.sort(key=lambda item: (-item[0], str(item[1].get("name") or "")))
    if scored:
        top_score = scored[0][0]
        if len(scored) == 1:
            return [scored[0][1]], []
        second_score = scored[1][0]
        if top_score >= 10 and (top_score - second_score) >= 4:
            return [scored[0][1]], []
        if (top_score - second_score) < 4:
            close = [ent for sc, ent in scored if (top_score - sc) < 4][:5]
            return [], close
        return [scored[0][1]], []

    if llm_resolver is not None:
        return _call_llm_resolver(target_name, pool, entities, llm_resolver, allow_multi=False)

    return [], []


def _match_entity(
    target_name: str,
    entities: list[dict[str, Any]],
    *,
    llm_resolver: LlmEntityResolver | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Single-entity compatibility wrapper around _match_entities."""
    matched, candidates = _match_entities(target_name, entities, llm_resolver=llm_resolver)
    if len(matched) == 1:
        return matched[0], []
    if len(matched) > 1:
        return None, matched[:5]
    return None, candidates


def ha_execute_actions(
    actions: list[tuple[str, str]],
    *,
    confirmed: bool = False,
    policy: ToolPolicy | None = None,
    state_dir: Path | None = None,
    llm_resolver: LlmEntityResolver | None = None,
) -> ToolExecutionResult:
    """Execute one or more Home Assistant actions with ambiguity clarification prompts."""
    env_url = os.environ.get("HA_URL", "").strip().rstrip("/")
    conn_enabled, _conn_allow_writes, conn_url = _ha_connector_state(state_dir)
    if not env_url and not conn_url:
        return ToolExecutionResult(
            tool="ha_execute_actions",
            ok=False,
            summary=(
                "Home Assistant is not configured yet. Connect it under "
                "Settings -> Integrations -> Connected Services."
            ),
        )
    if not env_url and not conn_enabled:
        return ToolExecutionResult(
            tool="ha_execute_actions",
            ok=False,
            summary=(
                f"Home Assistant is saved at {conn_url} but still in Draft mode (disabled). "
                "Click 'Enable' on the Home Assistant card in "
                "Settings -> Integrations -> Connected Services."
            ),
        )

    ok_raw, code_raw, entities, raw_txt = _fetch_all_entities(state_dir=state_dir)
    if not ok_raw:
        return ToolExecutionResult(
            tool="ha_execute_actions",
            ok=False,
            summary=f"Home Assistant error ({code_raw}): {raw_txt[:200]}",
        )

    if not actions:
        return ToolExecutionResult(
            tool="ha_execute_actions",
            ok=False,
            summary="No Home Assistant actions were provided.",
        )

    results_data: list[dict[str, Any]] = []
    summaries: list[str] = []
    clarifications: list[dict[str, Any]] = []
    not_found: list[str] = []
    any_ok = False
    any_err = False

    for raw_action, target_name in actions:
        action = (
            raw_action if raw_action in {"turn_on", "turn_off", "toggle", "status"} else "toggle"
        )
        matched_list, candidates = _match_entities(
            target_name, entities, action=action, llm_resolver=llm_resolver
        )
        if not matched_list and candidates:
            opts = [f"'{c.get('name')}' ({c.get('entity_id')})" for c in candidates]
            clarifications.append(
                {
                    "action": action,
                    "target": target_name,
                    "candidates": candidates,
                }
            )
            summaries.append(
                f"Multiple Home Assistant devices match '{target_name}': {', '.join(opts)}. "
                "Which one did you mean?"
            )
            continue
        if not matched_list:
            not_found.append(target_name)
            avail = [
                f"{e.get('name')} ({e.get('entity_id')})"
                for e in _controllable_entities(entities)[:8]
            ]
            hint = ", ".join(avail) if avail else "no controllable entities found"
            summaries.append(
                f"Could not find a Home Assistant device matching '{target_name}'. "
                f"Available: {hint}."
            )
            any_err = True
            continue

        ok_labels: list[str] = []
        for matched in matched_list:
            eid = str(matched["entity_id"])
            fname = str(matched.get("name") or eid)
            dom = eid.split(".", 1)[0]
            if action == "status":
                any_ok = True
                ok_labels.append(f"'{fname}' ({eid}) is '{matched.get('state')}'")
                results_data.append({"entity": matched, "action": "status", "ok": True})
                continue

            try:
                res = ha_call_service(
                    dom,
                    action,
                    eid,
                    confirmed=confirmed,
                    policy=policy,
                    state_dir=state_dir,
                )
            except PermissionError as exc:
                any_err = True
                summaries.append(str(exc))
                results_data.append({"entity": matched, "action": action, "ok": False})
                continue
            if not res.ok:
                any_err = True
                summaries.append(res.summary)
                results_data.append({"entity": matched, "action": action, "ok": False})
                continue
            any_ok = True
            ok_labels.append(f"'{fname}' ({eid})")
            results_data.append(
                {"entity": matched, "service": f"{dom}.{action}", "ok": True}
            )

        if ok_labels:
            if action == "status":
                if len(ok_labels) == 1:
                    matched0 = matched_list[0]
                    summaries.append(
                        f"'{matched0.get('name') or matched0['entity_id']}' "
                        f"({matched0['entity_id']}) is currently '{matched0.get('state')}' "
                        "in Home Assistant."
                    )
                else:
                    summaries.append(
                        "Home Assistant status: " + ", ".join(ok_labels) + "."
                    )
            else:
                verb = {
                    "turn_on": "Turned on",
                    "turn_off": "Turned off",
                    "toggle": "Toggled",
                }[action]
                if len(ok_labels) == 1:
                    summaries.append(f"{verb} {ok_labels[0]} via Home Assistant.")
                else:
                    summaries.append(
                        f"{verb} {len(ok_labels)} device(s): "
                        + ", ".join(ok_labels)
                        + " via Home Assistant."
                    )

    final_ok = any_ok and not any_err and not clarifications
    if len(actions) == 1 and any_ok and not clarifications and not any_err:
        data_out: dict[str, Any] = dict(results_data[0])
    else:
        data_out = {"actions": results_data}
        if clarifications:
            data_out["clarifications"] = clarifications
        if not_found:
            data_out["not_found"] = not_found
    return ToolExecutionResult(
        tool="ha_execute_actions",
        ok=final_ok,
        summary=" ".join(summaries),
        data=data_out,
    )


def ha_control_by_name(
    action: str,
    target_name: str,
    *,
    confirmed: bool = False,
    policy: ToolPolicy | None = None,
    state_dir: Path | None = None,
    llm_resolver: LlmEntityResolver | None = None,
) -> ToolExecutionResult:
    """Fuzzy-match a Home Assistant device by friendly name and control or query it."""
    res = ha_execute_actions(
        [(action, target_name)],
        confirmed=confirmed,
        policy=policy,
        state_dir=state_dir,
        llm_resolver=llm_resolver,
    )
    return ToolExecutionResult(
        tool="ha_control_by_name",
        ok=res.ok,
        summary=res.summary,
        data=res.data,
    )
