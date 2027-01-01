"""Optional hardware-gated Ajax Router (`pewdsiepie/Ajax-Router`) integration.

Upstream `pewdsiepie/Ajax-Router` runs two 42 MB PEFT LoRA adapters on top of
`mstrasser/jeff-base` (`Qwen/Qwen3.5-0.8B`, ~1.7 GB) via `jeff-sdk` / `jeff-runtime`.
`jeff-runtime` currently ships only for Apple Silicon (`jeff-runtime[mac]`) and NVIDIA
CUDA (`jeff-runtime[cuda]`) — no Windows ARM64 or Linux AMD CPU/iGPU runtime exists.

On eligible high-RAM hosts alongside `ajax-*` models, N.A.D.I.A. can attach
`AjaxToolRouter` lazily to `ToolLifecycleManager`. On all other hosts, N.A.D.I.A. falls
back honestly to its built-in `ToolLifecycleManager` (0 MB extra RAM, < 1 ms latency).
"""

from __future__ import annotations

import importlib.util
from typing import TYPE_CHECKING, Any

from nadia_profiler import AcceleratorKind, HardwareProfile
from pydantic import BaseModel

if TYPE_CHECKING:
    from nadia.tools.lifecycle import LazyToolSpec

AJAX_ROUTER_REPO = "pewdsiepie/Ajax-Router"


class AjaxRouterEligibility(BaseModel):
    """Hardware and runtime eligibility verdict for deploying Ajax Router."""

    eligible: bool
    runtime_installed: bool
    reason: str
    recommended_install: str | None = None
    est_ram_gb: float = 2.0


def assess_ajax_router_eligibility(
    profile: HardwareProfile,
    *,
    model_ram_gb: float = 6.8,
) -> AjaxRouterEligibility:
    """Return whether this host can profitably run `pewdsiepie/Ajax-Router`."""
    runtime_installed = importlib.util.find_spec("jeff") is not None

    is_apple_silicon = (
        profile.os_name == "macos" and profile.arch.lower() in {"arm64", "aarch64"}
    )
    if is_apple_silicon:
        if profile.total_ram_gb >= 20.0 and profile.available_ram_gb >= model_ram_gb + 2.5:
            return AjaxRouterEligibility(
                eligible=True,
                runtime_installed=runtime_installed,
                reason=(
                    f"Apple Silicon host with {profile.total_ram_gb:.1f} GB unified RAM "
                    f"({profile.available_ram_gb:.1f} GB free) can run Ajax Router alongside Ajax."
                ),
                recommended_install='pip install jeff-sdk "jeff-runtime[mac]"',
            )
        return AjaxRouterEligibility(
            eligible=False,
            runtime_installed=runtime_installed,
            reason=(
                f"Insufficient RAM headroom on Apple Silicon ({profile.available_ram_gb:.1f} GB "
                f"free; needs >= {model_ram_gb + 2.5:.1f} GB). Using N.A.D.I.A.'s 0 MB / <1 ms "
                "ToolLifecycleManager instead."
            ),
            recommended_install='pip install jeff-sdk "jeff-runtime[mac]"',
        )

    has_nvidia_12gb = any(
        a.kind == AcceleratorKind.DISCRETE_GPU
        and a.vendor.lower() == "nvidia"
        and (a.vram_gb or 0.0) >= 12.0
        for a in profile.accelerators
    )
    if has_nvidia_12gb and profile.total_ram_gb >= 16.0:
        return AjaxRouterEligibility(
            eligible=True,
            runtime_installed=runtime_installed,
            reason=(
                f"NVIDIA discrete GPU (>= 12 GB VRAM) and {profile.total_ram_gb:.1f} GB RAM "
                "detected; Ajax Router can run alongside Ajax."
            ),
            recommended_install='pip install jeff-sdk "jeff-runtime[cuda]"',
        )

    return AjaxRouterEligibility(
        eligible=False,
        runtime_installed=runtime_installed,
        reason=(
            f"Unsupported/tight host ({profile.os_name}/{profile.arch}, "
            f"{profile.total_ram_gb:.1f} GB RAM): jeff-runtime only supports Apple Silicon "
            "and NVIDIA CUDA GPUs and adds ~1.7-2.0 GB RAM. Using N.A.D.I.A.'s 0 MB / <1 ms "
            "ToolLifecycleManager instead."
        ),
    )


class AjaxToolRouter:
    """Lazy wrapper around `jeff-sdk` + `pewdsiepie/Ajax-Router`."""

    def __init__(self, adapter_repo: str = AJAX_ROUTER_REPO) -> None:
        self.adapter_repo = adapter_repo
        self._client: Any | None = None
        self._init_failed = False

    def _ensure_client(self) -> Any | None:
        if self._client is not None:
            return self._client
        if self._init_failed:
            return None
        try:
            import jeff  # type: ignore[import-not-found]

            self._client = jeff.Jeff.local([self.adapter_repo])
            return self._client
        except Exception:
            self._init_failed = True
            return None

    def route_tools(
        self,
        query: str,
        candidates: list[LazyToolSpec],
        top_k: int = 8,
    ) -> list[str]:
        """Select up to `top_k` candidate tool names for `query` using Ajax Router.

        Returns `[]` gracefully if `jeff` is unavailable or fails at runtime.
        """
        if not query.strip() or not candidates or top_k <= 0:
            return []
        client = self._ensure_client()
        if client is None:
            return []
        valid_names = {c.name for c in candidates}
        try:
            fn = client.function(
                "ajax.router.tools",
                context={
                    "tools": [
                        {"name": c.name, "description": c.description} for c in candidates
                    ]
                },
            )
            decision = fn(query)
            raw = getattr(decision, "value", None)
            if isinstance(raw, str):
                picked = [raw]
            elif isinstance(raw, (list, tuple)):
                picked = [str(item) for item in raw]
            else:
                return []
            return [name for name in picked if name in valid_names][:top_k]
        except Exception:
            return []
