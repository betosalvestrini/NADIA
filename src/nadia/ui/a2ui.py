"""N.A.D.I.A. A2UI Protocol (`a2ui/v1`) — safe declarative interactive agent-to-UI surfaces.

Inspired by Google's A2UI flat adjacency-list surface spec: strictly allowlisted component
types, zero raw HTML/script execution, rendered uniformly across Web, Tauri Desktop, Floating
Mochi Window, and Capacitor Android/iOS thin clients.
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

A2UI_PROTOCOL_VERSION = "a2ui/v1"

A2UIComponentType = Literal[
    "card",
    "column",
    "row",
    "text",
    "badge",
    "button",
    "choice_group",
    "toggle",
    "text_input",
    "key_value",
    "divider",
    "progress",
]

_FORBIDDEN_PROP_PREFIXES = ("on", "dangerously", "innerhtml", "outerhtml", "srcdoc")
_FORBIDDEN_TOKENS = ("<script", "javascript:", "onerror=", "onload=")


class A2UIAction(BaseModel):
    """Structured callback fired when a user clicks or submits an A2UI element."""

    name: str
    payload: dict[str, Any] = Field(default_factory=dict)


class A2UIComponent(BaseModel):
    """Single node inside an A2UI flat surface graph."""

    id: str
    type: A2UIComponentType
    props: dict[str, Any] = Field(default_factory=dict)
    children: list[str] = Field(default_factory=list)
    action: A2UIAction | None = None

    @field_validator("props")
    @classmethod
    def _reject_unsafe_props(cls, value: dict[str, Any]) -> dict[str, Any]:
        for k, v in value.items():
            kl = str(k).strip().lower()
            if kl.startswith(_FORBIDDEN_PROP_PREFIXES):
                raise ValueError(f"Unsafe A2UI prop '{k}' is forbidden.")
            if isinstance(v, str):
                vl = v.lower()
                if any(tok in vl for tok in _FORBIDDEN_TOKENS):
                    raise ValueError(f"Unsafe script content in A2UI prop '{k}' is forbidden.")
        return value


class A2UISurface(BaseModel):
    """Complete declarative A2UI surface rendered inline in chat or floating windows."""

    protocol: str = A2UI_PROTOCOL_VERSION
    surface_id: str
    title: str = ""
    root_id: str
    components: list[A2UIComponent] = Field(default_factory=list)


class A2UIActionEvent(BaseModel):
    """Inbound callback posted to `POST /nadia/ui/a2ui/action`."""

    surface_id: str
    action_name: str
    payload: dict[str, Any] = Field(default_factory=dict)
    inputs: dict[str, Any] = Field(default_factory=dict)


def build_ask_remember_surface(
    *,
    kind: str,
    text: str,
    reason: str = "",
    trigger_phrase: str = "",
    rule_type: str | None = None,
    replacement: str = "",
    surface_id: str | None = None,
) -> A2UISurface:
    """Build a 1-tap 'Ask First' A2UI card for Phase 16A adaptive personalization."""
    sid = surface_id or f"ask_mem_{uuid.uuid4().hex[:8]}"
    save_payload = {
        "kind": kind,
        "text": text,
        "trigger_phrase": trigger_phrase,
        "rule_type": rule_type,
        "replacement": replacement,
    }
    return A2UISurface(
        surface_id=sid,
        title="Remember this?",
        root_id="root",
        components=[
            A2UIComponent(
                id="root",
                type="card",
                props={"tone": "accent"},
                children=["hdr", "body", "btns"],
            ),
            A2UIComponent(
                id="hdr",
                type="row",
                children=["badge", "reason"],
            ),
            A2UIComponent(
                id="badge",
                type="badge",
                props={"label": "Alias" if rule_type else kind.title()},
            ),
            A2UIComponent(
                id="reason",
                type="text",
                props={"text": reason or "Mochi noticed a helpful detail", "variant": "muted"},
            ),
            A2UIComponent(
                id="body",
                type="text",
                props={"text": text, "variant": "body"},
            ),
            A2UIComponent(
                id="btns",
                type="row",
                children=["btn_yes", "btn_no", "btn_auto"],
            ),
            A2UIComponent(
                id="btn_yes",
                type="button",
                props={"label": "Remember", "variant": "primary"},
                action=A2UIAction(name="memory.accept_suggestion", payload=save_payload),
            ),
            A2UIComponent(
                id="btn_no",
                type="button",
                props={"label": "Not now", "variant": "subtle"},
                action=A2UIAction(name="memory.dismiss_suggestion", payload={"surface_id": sid}),
            ),
            A2UIComponent(
                id="btn_auto",
                type="button",
                props={"label": "Always Auto", "variant": "ghost"},
                action=A2UIAction(
                    name="prefs.set_learning_mode",
                    payload={"mode": "auto", **save_payload},
                ),
            ),
        ],
    )


def build_question_surface(
    *,
    question: str,
    options: list[str],
    title: str = "Quick question",
    allow_multi: bool = False,
    surface_id: str | None = None,
) -> A2UISurface:
    """Build an interactive multiple-choice question card rendered directly in chat."""
    sid = surface_id or f"ask_q_{uuid.uuid4().hex[:8]}"
    clean_opts = [str(o).strip() for o in options if str(o).strip()][:8]
    if not clean_opts:
        raise ValueError("build_question_surface requires at least one option.")
    return A2UISurface(
        surface_id=sid,
        title=title,
        root_id="root",
        components=[
            A2UIComponent(
                id="root",
                type="card",
                children=["q_text", "choices", "submit"],
            ),
            A2UIComponent(id="q_text", type="text", props={"text": question, "variant": "body"}),
            A2UIComponent(
                id="choices",
                type="choice_group",
                props={
                    "name": "answer",
                    "options": [{"label": o, "value": o} for o in clean_opts],
                    "multi": allow_multi,
                },
            ),
            A2UIComponent(
                id="submit",
                type="button",
                props={"label": "Send Answer", "variant": "primary"},
                action=A2UIAction(name="question.submit", payload={"question": question}),
            ),
        ],
    )


def build_setup_concierge_surface(
    *,
    web_cache_enabled: bool = True,
    learning_mode: str = "ask",
    surface_id: str | None = None,
) -> A2UISurface:
    """Build Mochi's friendly 1-click setup card (Calendar, Offline Cache, Learning Mode)."""
    sid = surface_id or f"setup_{uuid.uuid4().hex[:8]}"
    return A2UISurface(
        surface_id=sid,
        title="Guided Setup",
        root_id="root",
        components=[
            A2UIComponent(
                id="root",
                type="card",
                children=["intro", "row_cal", "row_cache", "row_qr", "row_learn", "row_docker"],
            ),
            A2UIComponent(
                id="intro",
                type="text",
                props={"text": "Pick what you'd like to adjust — all private on your device."},
            ),
            A2UIComponent(
                id="row_cal",
                type="row",
                props={"justify": "between"},
                children=["lbl_cal", "btn_cal"],
            ),
            A2UIComponent(
                id="lbl_cal",
                type="text",
                props={"text": "Calendars & Integrations", "variant": "body"},
            ),
            A2UIComponent(
                id="btn_cal",
                type="button",
                props={"label": "Open", "variant": "subtle"},
                action=A2UIAction(name="setup.open_tab", payload={"tab": "calendar"}),
            ),
            A2UIComponent(
                id="row_cache",
                type="row",
                props={"justify": "between"},
                children=["lbl_cache", "tgl_cache"],
            ),
            A2UIComponent(
                id="lbl_cache",
                type="text",
                props={"text": "Offline Web Knowledge Cache", "variant": "body"},
            ),
            A2UIComponent(
                id="tgl_cache",
                type="toggle",
                props={"label": "Enabled", "checked": bool(web_cache_enabled)},
                action=A2UIAction(
                    name="prefs.toggle_web_cache",
                    payload={"enabled": not bool(web_cache_enabled)},
                ),
            ),
            A2UIComponent(
                id="row_qr",
                type="row",
                props={"justify": "between"},
                children=["lbl_qr", "btn_qr"],
            ),
            A2UIComponent(
                id="lbl_qr",
                type="text",
                props={"text": "Connect Phone App (QR)", "variant": "body"},
            ),
            A2UIComponent(
                id="btn_qr",
                type="button",
                props={"label": "Show QR", "variant": "primary"},
                action=A2UIAction(name="setup.show_qr", payload={}),
            ),
            A2UIComponent(
                id="row_learn",
                type="row",
                props={"justify": "between"},
                children=["lbl_learn", "btn_learn"],
            ),
            A2UIComponent(
                id="lbl_learn",
                type="text",
                props={"text": f"Adaptive Learning ({learning_mode})", "variant": "body"},
            ),
            A2UIComponent(
                id="btn_learn",
                type="button",
                props={"label": "Manage", "variant": "subtle"},
                action=A2UIAction(name="setup.open_tab", payload={"tab": "memory"}),
            ),
            A2UIComponent(
                id="row_docker",
                type="row",
                props={"justify": "between"},
                children=["lbl_docker", "btn_docker"],
            ),
            A2UIComponent(
                id="lbl_docker",
                type="text",
                props={"text": "Self-Hosted Services (Docker)", "variant": "body"},
            ),
            A2UIComponent(
                id="btn_docker",
                type="button",
                props={"label": "Open", "variant": "subtle"},
                action=A2UIAction(name="setup.open_tab", payload={"tab": "docker"}),
            ),
        ],
    )


def build_confirmation_surface(
    *,
    title: str,
    detail: str,
    action_name: str,
    payload: dict[str, Any] | None = None,
    surface_id: str | None = None,
) -> A2UISurface:
    """Build a declarative Approve/Cancel card for side-effect confirmations."""
    sid = surface_id or f"confirm_{uuid.uuid4().hex[:8]}"
    return A2UISurface(
        surface_id=sid,
        title=title,
        root_id="root",
        components=[
            A2UIComponent(id="root", type="card", children=["txt", "btns"]),
            A2UIComponent(id="txt", type="text", props={"text": detail, "variant": "body"}),
            A2UIComponent(id="btns", type="row", children=["ok", "cancel"]),
            A2UIComponent(
                id="ok",
                type="button",
                props={"label": "Approve", "variant": "primary"},
                action=A2UIAction(name=action_name, payload=dict(payload or {})),
            ),
            A2UIComponent(
                id="cancel",
                type="button",
                props={"label": "Cancel", "variant": "subtle"},
                action=A2UIAction(name="memory.dismiss_suggestion", payload={"surface_id": sid}),
            ),
        ],
    )


def build_connection_guide_surface(
    *,
    service: str,
    title: str,
    access_label: str,
    summary: str,
    steps: list[str],
    allow_local_fallback: bool = False,
    surface_id: str | None = None,
) -> A2UISurface:
    """Build a verified A2UI guided connection card (honest read-only vs read+write badge)."""
    sid = surface_id or f"conn_{uuid.uuid4().hex[:8]}"
    components: list[A2UIComponent] = [
        A2UIComponent(
            id="root",
            type="card",
            props={"tone": "accent"},
            children=["hdr", "sum", "steps_txt", "btns"],
        ),
        A2UIComponent(
            id="hdr",
            type="row",
            props={"justify": "between"},
            children=["svc_lbl", "badge"],
        ),
        A2UIComponent(
            id="svc_lbl",
            type="text",
            props={"text": service.title(), "variant": "body"},
        ),
        A2UIComponent(
            id="badge",
            type="badge",
            props={"label": access_label},
        ),
        A2UIComponent(
            id="sum",
            type="text",
            props={"text": summary, "variant": "muted"},
        ),
        A2UIComponent(
            id="steps_txt",
            type="text",
            props={"text": "\n".join(steps), "variant": "body"},
        ),
    ]
    btn_ids = ["btn_integrations", "btn_calendar"]
    components.extend([
        A2UIComponent(
            id="btn_integrations",
            type="button",
            props={"label": "Open Integrations", "variant": "primary"},
            action=A2UIAction(name="setup.open_tab", payload={"tab": "integrations"}),
        ),
        A2UIComponent(
            id="btn_calendar",
            type="button",
            props={"label": "Open Calendar", "variant": "subtle"},
            action=A2UIAction(name="setup.open_tab", payload={"tab": "calendar"}),
        ),
    ])
    if allow_local_fallback:
        btn_ids.append("btn_local")
        components.append(
            A2UIComponent(
                id="btn_local",
                type="button",
                props={"label": "Use Local Calendar", "variant": "ghost"},
                action=A2UIAction(name="setup.open_tab", payload={"tab": "calendar"}),
            )
        )
    components.append(A2UIComponent(id="btns", type="row", children=btn_ids))
    return A2UISurface(
        surface_id=sid,
        title=title,
        root_id="root",
        components=components,
    )
