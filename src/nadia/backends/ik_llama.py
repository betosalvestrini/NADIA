"""ik_llama.cpp / llama.cpp backend adapter for generic GGUF and Sparse MoE models."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from nadia.backends.base import BackendAdapter
from nadia.hardware.models import AcceleratorKind, HardwareProfile

if TYPE_CHECKING:
    from nadia.deploy.planner import DeploymentPlan


class IkLlamaAdapter(BackendAdapter):
    """Adapter for ik_llama.cpp (with stock llama.cpp CLI compatibility)."""

    name = "ik_llama"
    upstream_repo = "https://github.com/ikawrakow/ik_llama.cpp"
    binary_names = ("ik-llama-server", "llama-server", "llama-cli")
    description = (
        "Primary generic GGUF & Sparse MoE runtime (IQ_K/trellis, ClassLRU expert cache, "
        "Flash Attention, q8_0 KV, Vulkan/SYCL offload)."
    )
    build_requires = ("git", "cmake")

    def cmake_build_commands(
        self,
        profile: HardwareProfile,
        source_dir: Path,
    ) -> list[list[str]]:
        build_dir = source_dir / "build"
        configure = [
            "cmake",
            "-S",
            str(source_dir),
            "-B",
            str(build_dir),
            "-DGGML_NATIVE=ON",
        ]
        # ik_llama.cpp requires HAVE_FANCY_SIMD for AVX-512 otherwise Release uses AVX2.
        if profile.simd.avx512f:
            configure.append("-DHAVE_FANCY_SIMD=ON")
            configure.append("-DGGML_AVX512=ON")

        kinds = {acc.kind for acc in profile.accelerators}
        if AcceleratorKind.VULKAN_IGPU in kinds or AcceleratorKind.DISCRETE_GPU in kinds:
            configure.append("-DGGML_VULKAN=ON")
        elif AcceleratorKind.INTEL_SYCL in kinds:
            configure.append("-DGGML_SYCL=ON")

        build = [
            "cmake",
            "--build",
            str(build_dir),
            "--config",
            "Release",
            "-j",
            str(max(profile.physical_cores, 1)),
        ]
        return [configure, build]

    def _common_args(self, plan: DeploymentPlan, profile: HardwareProfile) -> list[str]:
        args = [
            "-m",
            str(plan.model_path),
            "-t",
            str(max(profile.physical_cores, 1)),
            "-c",
            str(plan.ctx_tokens),
            "-fa",
            "-ctk",
            plan.kv_quant,
            "-ctv",
            plan.kv_quant,
        ]
        if plan.allow_mlock:
            args.append("--mlock")

        if plan.model.requires_moe_streaming:
            # Pin shared layers and hot experts in RAM while evicting cold experts.
            args.extend(["--moe-cache-cpu-share", "0.75"])

        if plan.offload_mode in {"igpu", "npu"}:
            # Offload prompt prefill/attention layers conservatively on shared-RAM chipsets.
            args.extend(["-ngl", "99" if plan.offload_mode == "igpu" else "0"])
        else:
            args.extend(["-ngl", "0"])

        if plan.model.supports_thinking_toggle and plan.thinking_disabled:
            args.extend(["--reasoning-budget", "0"])

        return args

    def _env(self) -> dict[str, str]:
        return {
            "OMP_PROC_BIND": "spread",
            "OMP_WAIT_POLICY": "ACTIVE",
        }

    def build_server_cmd(
        self,
        plan: DeploymentPlan,
        profile: HardwareProfile,
        host: str = "127.0.0.1",
        port: int = 8080,
    ) -> tuple[list[str], dict[str, str]]:
        binary = plan.binary_path or self.binary_names[0]
        cmd = [binary, *self._common_args(plan, profile), "--host", host, "--port", str(port)]
        return cmd, self._env()

    def build_chat_cmd(
        self,
        plan: DeploymentPlan,
        profile: HardwareProfile,
    ) -> tuple[list[str], dict[str, str]]:
        binary = plan.binary_path or "llama-cli"
        cmd = [binary, *self._common_args(plan, profile), "-cnv"]
        return cmd, self._env()
