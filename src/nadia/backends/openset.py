"""openset-llm / OxiBonsai and BeeBit backend adapters."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from nadia.backends.base import BackendAdapter
from nadia.hardware.models import HardwareProfile, RamTier

if TYPE_CHECKING:
    from nadia.deploy.planner import DeploymentPlan


class OpensetAdapter(BackendAdapter):
    """Adapter for openset-llm / OxiBonsai 1-bit and ternary Bonsai models."""

    name = "openset"
    upstream_repo = "https://github.com/opensetlabs/openset-llm"
    binary_names = ("openset-llm", "oxibonsai")
    description = (
        "CPU-first ternary engine with 2/4/8 GB RAM floors, compact KV caches "
        "(--kv8/--kv6/--kv5), and MTP speculative decoding."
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

    def _kv_flag(self, kv_quant: str) -> str:
        val = kv_quant.strip().lower().lstrip("-")
        if val in {"kv8", "kv6", "kv5"}:
            return f"--{val}"
        return "--kv8"

    def _ram_floor_gb(self, profile: HardwareProfile) -> str:
        if profile.ram_tier == RamTier.TIER_4GB:
            return "4"
        if profile.ram_tier == RamTier.TIER_8GB:
            return "8"
        return "8"

    def build_server_cmd(
        self,
        plan: DeploymentPlan,
        profile: HardwareProfile,
        host: str = "127.0.0.1",
        port: int = 8080,
    ) -> tuple[list[str], dict[str, str]]:
        binary = plan.binary_path or self.binary_names[0]
        cmd = [
            binary,
            "serve",
            "--model",
            str(plan.model_path),
            "--threads",
            str(max(profile.physical_cores, 1)),
            "--ctx",
            str(plan.ctx_tokens),
            self._kv_flag(plan.kv_quant),
            "--ram-floor-gb",
            self._ram_floor_gb(profile),
            "--host",
            host,
            "--port",
            str(port),
        ]
        return cmd, {"OMP_PROC_BIND": "spread"}

    def build_chat_cmd(
        self,
        plan: DeploymentPlan,
        profile: HardwareProfile,
    ) -> tuple[list[str], dict[str, str]]:
        binary = plan.binary_path or self.binary_names[0]
        cmd = [
            binary,
            "chat",
            "--model",
            str(plan.model_path),
            "--threads",
            str(max(profile.physical_cores, 1)),
            "--ctx",
            str(plan.ctx_tokens),
            self._kv_flag(plan.kv_quant),
        ]
        return cmd, {"OMP_PROC_BIND": "spread"}


class BeeBitAdapter(BackendAdapter):
    """Adapter for BeeBit single-binary Rust GGUF and disk-streaming MoE engine."""

    name = "beebit"
    upstream_repo = "https://github.com/layer8labs8/beebit"
    binary_names = ("beebit",)
    description = (
        "Single-file (~2.6 MB) Rust GGUF engine supporting BitNet 1.58-bit and "
        "disk-based MoE expert streaming when RAM is constrained."
    )
    build_requires = ("git", "cargo")

    def cmake_build_commands(
        self,
        profile: HardwareProfile,
        source_dir: Path,
    ) -> list[list[str]]:
        return [["cargo", "build", "--release", "--manifest-path", str(source_dir / "Cargo.toml")]]

    def build_server_cmd(
        self,
        plan: DeploymentPlan,
        profile: HardwareProfile,
        host: str = "127.0.0.1",
        port: int = 8080,
    ) -> tuple[list[str], dict[str, str]]:
        binary = plan.binary_path or self.binary_names[0]
        cmd = [
            binary,
            "serve",
            "--model",
            str(plan.model_path),
            "--threads",
            str(max(profile.physical_cores, 1)),
            "--ctx",
            str(plan.ctx_tokens),
            "--host",
            host,
            "--port",
            str(port),
        ]
        if plan.model.requires_moe_streaming:
            cmd.append("--stream-experts")
        return cmd, {}

    def build_chat_cmd(
        self,
        plan: DeploymentPlan,
        profile: HardwareProfile,
    ) -> tuple[list[str], dict[str, str]]:
        binary = plan.binary_path or self.binary_names[0]
        cmd = [
            binary,
            "run",
            "--model",
            str(plan.model_path),
            "--threads",
            str(max(profile.physical_cores, 1)),
            "--ctx",
            str(plan.ctx_tokens),
        ]
        if plan.model.requires_moe_streaming:
            cmd.append("--stream-experts")
        return cmd, {}
