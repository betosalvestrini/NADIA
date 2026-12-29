"""Opt-in cloud frontier LLM API providers (local-first by default, Phase 5)."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx

from nadia.state_io import atomic_write_json, read_json_file, resolve_state_dir

_ENV_KEYS = {
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "custom": "CUSTOM_LLM_API_KEY",
}
_DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "anthropic": "https://api.anthropic.com/v1",
    "custom": "",
}


def _state_dir(override: Path | None = None) -> Path:
    return resolve_state_dir(override)


def _cfg_path(state_dir: Path | None = None) -> Path:
    return _state_dir(state_dir) / "cloud_providers.json"


def _sec_path(state_dir: Path | None = None) -> Path:
    return _state_dir(state_dir) / "cloud_secrets.json"


def _load_json(path: Path) -> dict[str, Any]:
    data = read_json_file(path, {})
    return data if isinstance(data, dict) else {}


def _save_json(path: Path, data: dict[str, Any], *, chmod_0600: bool = False) -> None:
    atomic_write_json(path, data, chmod_0600=chmod_0600)


def resolve_cloud_key(provider_id: str, state_dir: Path | None = None) -> str:
    pid = provider_id.strip().lower()
    env_name = _ENV_KEYS.get(pid, "")
    if env_name:
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    return str(_load_json(_sec_path(state_dir)).get(pid) or "").strip()


def save_cloud_provider(
    provider_id: str,
    *,
    base_url: str = "",
    default_model: str = "",
    api_key: str = "",
    state_dir: Path | None = None,
) -> dict[str, Any]:
    pid = provider_id.strip().lower()
    if pid not in _ENV_KEYS:
        raise ValueError(f"Unsupported provider '{pid}'. Use openai, gemini, anthropic, or custom.")
    cfg = _load_json(_cfg_path(state_dir))
    cfg[pid] = {
        "id": pid,
        "base_url": (base_url.strip().rstrip("/") or _DEFAULT_BASE_URLS[pid]),
        "default_model": default_model.strip(),
    }
    _save_json(_cfg_path(state_dir), cfg)
    if api_key.strip():
        secs = _load_json(_sec_path(state_dir))
        secs[pid] = api_key.strip()
        _save_json(_sec_path(state_dir), secs, chmod_0600=True)
    return {
        **cfg[pid],
        "has_key": bool(resolve_cloud_key(pid, state_dir)),
    }


def list_cloud_providers(state_dir: Path | None = None) -> list[dict[str, Any]]:
    cfg = _load_json(_cfg_path(state_dir))
    out: list[dict[str, Any]] = []
    for pid, meta in cfg.items():
        if isinstance(meta, dict):
            out.append(
                {
                    "id": pid,
                    "base_url": meta.get("base_url") or _DEFAULT_BASE_URLS.get(pid, ""),
                    "default_model": meta.get("default_model") or "",
                    "has_key": bool(resolve_cloud_key(pid, state_dir)),
                }
            )
    return out


def delete_cloud_provider(provider_id: str, state_dir: Path | None = None) -> bool:
    pid = provider_id.strip().lower()
    cfg = _load_json(_cfg_path(state_dir))
    secs = _load_json(_sec_path(state_dir))
    removed = pid in cfg or pid in secs
    cfg.pop(pid, None)
    secs.pop(pid, None)
    _save_json(_cfg_path(state_dir), cfg)
    _save_json(_sec_path(state_dir), secs, chmod_0600=True)
    return removed


def call_cloud_chat(
    model_ref: str,
    messages: list[dict[str, Any]],
    *,
    temperature: float = 0.7,
    max_tokens: int = 1024,
    state_dir: Path | None = None,
) -> dict[str, Any]:
    """Call an opt-in cloud provider when model starts with 'cloud:<provider>/<model>'."""
    raw = model_ref.removeprefix("cloud:")
    if "/" in raw:
        pid, model_name = raw.split("/", 1)
    else:
        pid, model_name = raw, ""
    pid = pid.strip().lower()
    cfg = _load_json(_cfg_path(state_dir)).get(pid) or {}
    base_url = str(cfg.get("base_url") or _DEFAULT_BASE_URLS.get(pid, "")).rstrip("/")
    chosen_model = model_name.strip() or str(cfg.get("default_model") or "")
    api_key = resolve_cloud_key(pid, state_dir)
    if not api_key:
        raise PermissionError(f"Missing API key for cloud provider '{pid}'.")
    if not base_url or not chosen_model:
        raise ValueError(f"Configure base_url and model for cloud provider '{pid}'.")

    with httpx.Client(timeout=60.0) as client:
        if pid == "anthropic":
            sys_parts = [m["content"] for m in messages if m.get("role") == "system"]
            chat_msgs = [m for m in messages if m.get("role") != "system"]
            body: dict[str, Any] = {
                "model": chosen_model,
                "max_tokens": max_tokens,
                "messages": chat_msgs,
            }
            if sys_parts:
                body["system"] = "\n".join(str(p) for p in sys_parts)
            resp = client.post(
                f"{base_url}/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()
            text = "".join(
                blk.get("text", "") for blk in (data.get("content") or []) if isinstance(blk, dict)
            )
            return {
                "id": data.get("id", "cloud-anthropic"),
                "object": "chat.completion",
                "model": model_ref,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": text},
                        "finish_reason": "stop",
                    }
                ],
            }

        resp = client.post(
            f"{base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "content-type": "application/json",
            },
            json={
                "model": chosen_model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
            },
        )
        resp.raise_for_status()
        return resp.json()


def stream_cloud_chat(
    model_ref: str,
    messages: list[dict[str, Any]],
    *,
    temperature: float = 0.7,
    max_tokens: int = 1024,
    state_dir: Path | None = None,
) -> Iterator[bytes]:
    """Yield OpenAI-compatible SSE chunks for an opt-in cloud model request."""
    data = call_cloud_chat(
        model_ref,
        messages,
        temperature=temperature,
        max_tokens=max_tokens,
        state_dir=state_dir,
    )
    msg = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    chunk = {
        "id": data.get("id", "cloud-stream"),
        "object": "chat.completion.chunk",
        "model": model_ref,
        "choices": [
            {
                "index": 0,
                "delta": {"role": "assistant", "content": str(msg)},
                "finish_reason": None,
            }
        ],
    }
    yield f"data: {json.dumps(chunk)}\n\n".encode()
    done_chunk = {
        "id": data.get("id", "cloud-stream"),
        "object": "chat.completion.chunk",
        "model": model_ref,
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
    }
    yield f"data: {json.dumps(done_chunk)}\n\n".encode()
    yield b"data: [DONE]\n\n"
