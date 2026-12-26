"""microsoft/BitNet (bitnet.cpp) & T-MAC backend adapter for Tier A ternary models."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from nadia.backends.base import BackendAdapter
from nadia.hardware.models import HardwareProfile

if TYPE_CHECKING:
    from nadia.deploy.planner import DeploymentPlan


class BitNetAdapter(BackendAdapter):
    """Adapter for bitnet.cpp multiplication-free 1.58-bit ternary inference."""

    name = "bitnet"
    upstream_repo = "https://github.com/microsoft/BitNet"
    binary_names = ("bitnet-server", "llama-bitnet-cli", "llama-server")
    description = (
        "Official 1.58-bit ternary stack (multiplication-free add/sub kernels & T-MAC LUT "
        "dispatch) for BitNet b1.58 2B4T and ultra-light 4 GB floor models."
    )
    build_requires = ("git", "cmake", "python")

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
            (
                "-DBITNET_X86_TL2=ON"
                if profile.arch.lower() in {"x86_64", "amd64"}
                else "-DBITNET_ARM_TL1=ON"
            ),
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

    def _env(self) -> dict[str, str]:
        return {"OMP_PROC_BIND": "spread"}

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
            "-m",
            str(plan.model_path),
            "-t",
            str(max(profile.physical_cores, 1)),
            "-c",
            str(plan.ctx_tokens),
            "-ctk",
            plan.kv_quant,
            "-ctv",
            plan.kv_quant,
            "--host",
            host,
            "--port",
            str(port),
        ]
        return cmd, self._env()

    def build_chat_cmd(
        self,
        plan: DeploymentPlan,
        profile: HardwareProfile,
    ) -> tuple[list[str], dict[str, str]]:
        binary = plan.binary_path or "llama-bitnet-cli"
        cmd = [
            binary,
            "-m",
            str(plan.model_path),
            "-t",
            str(max(profile.physical_cores, 1)),
            "-c",
            str(plan.ctx_tokens),
            "-cnv",
        ]
        return cmd, self._env()
