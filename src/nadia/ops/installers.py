"""Phase 20 one-click installer validation & old-hardware rescue plan builder."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from nadia_profiler import HardwareProfile, RamTier


def build_rescue_plan(
    profile: HardwareProfile,
    *,
    workload_profile: str = "llm_only",
    reserve_ram_gb: float | None = None,
) -> dict[str, Any]:
    """Recommend the safest model, UI tier, and launch commands for this host & workload."""
    tier = profile.ram_tier
    wl = "with_services" if str(workload_profile).strip().lower() == "with_services" else "llm_only"
    if reserve_ram_gb is not None:
        reserve = max(0.0, min(float(reserve_ram_gb), 12.0))
    elif wl == "with_services":
        reserve = (
            1.0 if tier == RamTier.TIER_4GB else (2.0 if tier == RamTier.TIER_8GB else 4.0)
        )
    else:
        reserve = 0.0

    if tier == RamTier.TIER_4GB:
        model_id = "llama-3.2-1b-q4"
        ui_tier = "lite"
        rationale = (
            "Compact 1B model fits comfortably inside 4 GB RAM and leaves room for the OS."
        )
    elif tier == RamTier.TIER_8GB:
        if wl == "with_services" and reserve >= 2.0:
            model_id = "llama-3.2-1b-q4"
            ui_tier = "lite"
            rationale = (
                f"Reserves {reserve:.1f} GB for containers/services with a 1B LLM."
            )
        else:
            model_id = "qwen3.5-2b-mtp-q4"
            ui_tier = "full"
            rationale = (
                "Fast 2B model balances speed, tool calling, and memory headroom on 8 GB RAM."
            )
    else:
        if wl == "with_services" and reserve >= 4.0 and profile.available_ram_gb < 6.0:
            model_id = "qwen3.5-2b-mtp-q4"
            ui_tier = "full"
            rationale = (
                f"Reserves {reserve:.1f} GB for containers/services on tight free RAM."
            )
        else:
            model_id = "gemma-4-e2b"
            ui_tier = "full"
            rationale = (
                "Capable 2B-active Gemma 4 E2B runs fast with strong everyday assistant quality."
            )

    os_lower = str(profile.os_name or "").lower()
    is_win = "win" in os_lower
    installer_script = (
        "installers/windows/install-windows.ps1"
        if is_win
        else "installers/linux/install-appliance.sh"
    )
    return {
        "ram_tier": tier.value,
        "total_ram_gb": round(profile.total_ram_gb, 2),
        "available_ram_gb": round(profile.available_ram_gb, 2),
        "os_name": profile.os_name,
        "workload_profile": wl,
        "reserve_ram_gb": round(reserve, 2),
        "recommended_model": model_id,
        "recommended_ui_tier": ui_tier,
        "rationale": rationale,
        "installer_script": installer_script,
        "companion_cmd": f"nadia serve {model_id} --host 127.0.0.1 --port 8080",
        "full_simple_cmd": f"nadia serve {model_id} --host 127.0.0.1 --port 8080",
        "full_pro_cmd": f"nadia serve {model_id} --host 127.0.0.1 --port 8080",
        "lite_cmd": f"nadia serve {model_id} --host 127.0.0.1 --port 8080 --ui-tier lite",
        "headless_cmd": f"nadia serve {model_id} --serve-only --host 127.0.0.1 --port 8080",
        "serve_only_cmd": (
            f"nadia serve {model_id} --serve-only --host 0.0.0.0 --port 8080 "
            '--node-name "Rescue Node"'
        ),
        "client_connect_note": (
            "Install the separate NadiaClient package on your laptop/phone to connect "
            "to this server via QR code or LAN URL with zero local LLM memory."
        ),
        "pairing_cmd": "nadia pair",
    }


def detect_installer_tools() -> dict[str, bool]:
    """Detect optional installer build tools (Inno Setup, appimagetool, dpkg-deb)."""
    return {
        "iscc": shutil.which("ISCC") is not None or shutil.which("iscc") is not None,
        "appimagetool": shutil.which("appimagetool") is not None,
        "dpkg_deb": shutil.which("dpkg-deb") is not None,
        "powershell": shutil.which("powershell") is not None,
        "bash": shutil.which("bash") is not None,
    }


def validate_installer_kit(repo_root: Path | None = None) -> dict[str, Any]:
    """Validate Phase 20 Windows & Linux installer scripts, Inno Setup spec & docs."""
    root = (repo_root or Path(__file__).resolve().parents[3]).resolve()
    errors: list[str] = []
    checks: dict[str, bool] = {}

    def _check(name: str, cond: bool, msg: str) -> None:
        checks[name] = bool(cond)
        if not cond:
            errors.append(msg)

    win_ps1 = root / "installers" / "windows" / "install-windows.ps1"
    win_iss = root / "installers" / "windows" / "nadia_setup.iss"
    lin_sh = root / "installers" / "linux" / "install-appliance.sh"
    lin_appimg = root / "installers" / "linux" / "build-appimage.sh"
    lin_deb = root / "installers" / "linux" / "build-deb.sh"
    readme = root / "installers" / "README.md"

    if win_ps1.is_file():
        txt = win_ps1.read_text(encoding="utf-8")
        _check(
            "win_ps1_params",
            "-RescueServeOnly" in txt or "RescueServeOnly" in txt,
            "install-windows.ps1 missing RescueServeOnly parameter",
        )
        _check(
            "win_ps1_ps51_safe",
            " && " not in txt and " || " not in txt,
            "install-windows.ps1 must stay PowerShell 5.1 compatible (no && / ||)",
        )
    else:
        _check("win_ps1_exists", False, f"Missing {win_ps1}")

    if win_iss.is_file():
        iss = win_iss.read_text(encoding="utf-8")
        _check(
            "win_iss_setup",
            "[Setup]" in iss and "NadiaSetup" in iss,
            "nadia_setup.iss missing [Setup] / NadiaSetup output name",
        )
    else:
        _check("win_iss_exists", False, f"Missing {win_iss}")

    if lin_sh.is_file():
        sh = lin_sh.read_text(encoding="utf-8")
        _check(
            "lin_appliance_flags",
            "--serve-only" in sh and "vm.swappiness=10" in sh and "nadia pair" in sh,
            "install-appliance.sh missing --serve-only, swappiness=10, or nadia pair",
        )
    else:
        _check("lin_appliance_exists", False, f"Missing {lin_sh}")

    _check(
        "lin_appimage_exists",
        lin_appimg.is_file() and "AppDir" in lin_appimg.read_text(encoding="utf-8"),
        f"Missing or incomplete {lin_appimg}",
    )
    _check(
        "lin_deb_exists",
        lin_deb.is_file() and "DEBIAN/control" in lin_deb.read_text(encoding="utf-8"),
        f"Missing or incomplete {lin_deb}",
    )
    _check(
        "installers_readme",
        readme.is_file() and readme.stat().st_size > 200,
        f"Missing or empty {readme}",
    )

    # Phase 27: Separate Server & Client packagers across Windows, Linux, and macOS
    for rel in (
        "installers/windows/nadia_server_setup.iss",
        "installers/windows/nadia_client_setup.iss",
        "installers/windows/start-nadia-client.ps1",
        "installers/linux/build-server-deb.sh",
        "installers/linux/build-server-rpm.sh",
        "installers/linux/build-server-appimage.sh",
        "installers/linux/build-client-deb.sh",
        "installers/linux/build-client-rpm.sh",
        "installers/linux/build-client-appimage.sh",
        "installers/macos/install-server-macos.sh",
        "installers/macos/build-server-pkg.sh",
        "installers/macos/build-client-pkg.sh",
    ):
        p = root / rel
        _check(f"exists_{p.name}", p.is_file() and p.stat().st_size > 100, f"Missing {rel}")

    wf_dir = root / ".github" / "workflows"
    wf_files = list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml")) if wf_dir.is_dir() else []
    _check("zero_gh_workflows", len(wf_files) == 0, "Unexpected .github/workflows files found")

    return {
        "ok": len(errors) == 0,
        "checks": checks,
        "errors": errors,
        "tools": detect_installer_tools(),
    }
