"""Pure-Python asset sync & validation for Phase 19 Desktop & Mobile thin clients."""

from __future__ import annotations

import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import tomllib

from nadia import __version__


def detect_native_toolchains() -> dict[str, bool]:
    """Return availability of optional native packaging toolchains on this host."""
    return {
        "node": shutil.which("node") is not None,
        "npm": shutil.which("npm") is not None,
        "cargo": shutil.which("cargo") is not None,
        "rustc": shutil.which("rustc") is not None,
        "java": shutil.which("java") is not None,
        "gradle": shutil.which("gradle") is not None,
        "adb": shutil.which("adb") is not None,
    }


def _rewrite_index_html(src_html: str, *, inject_mobile_shell: bool = False) -> str:
    html = src_html.replace("/ui/static/", "./static/")
    html = html.replace('href="/ui/manifest.json"', 'href="./static/manifest.json"')
    if inject_mobile_shell and "./mobile_shell.js" not in html:
        html = html.replace(
            '<script src="./static/app.js"></script>',
            '<script src="./mobile_shell.js"></script>\n  <script src="./static/app.js"></script>',
        )
    return html


def sync_app_web_assets(repo_root: Path | None = None) -> dict[str, Any]:
    """Copy `src/nadia/ui/static/*` into desktop `dist/` and mobile `www/` bundles."""
    root = (repo_root or Path(__file__).resolve().parents[3]).resolve()
    static_src = root / "src" / "nadia" / "ui" / "static"
    index_src = static_src / "index.html"
    if not index_src.is_file():
        raise FileNotFoundError(f"Missing UI source index.html at {index_src}")

    raw_html = index_src.read_text(encoding="utf-8")
    copied_files = 0
    targets = [
        ("desktop", root / "apps" / "desktop" / "dist", False),
        ("mobile", root / "apps" / "mobile" / "www", True),
    ]
    outputs: dict[str, str] = {}
    for name, out_dir, is_mobile in targets:
        out_static = out_dir / "static"
        out_static.mkdir(parents=True, exist_ok=True)
        for item in sorted(static_src.iterdir()):
            if item.is_file() and item.name != "index.html":
                shutil.copy2(item, out_static / item.name)
                copied_files += 1
        rewritten = _rewrite_index_html(raw_html, inject_mobile_shell=is_mobile)
        (out_dir / "index.html").write_text(rewritten, encoding="utf-8")
        manifest = {
            "version": __version__,
            "target": name,
            "files": sorted(p.name for p in out_static.iterdir() if p.is_file()),
        }
        (out_dir / "sync_manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        outputs[name] = str(out_dir)

    return {
        "ok": True,
        "version": __version__,
        "copied_files": copied_files,
        "targets": outputs,
    }


def validate_app_workspaces(repo_root: Path | None = None) -> dict[str, Any]:
    """Validate Phase 19 Desktop (Tauri v2) & Mobile (Capacitor) workspaces & invariants."""
    root = (repo_root or Path(__file__).resolve().parents[3]).resolve()
    errors: list[str] = []
    checks: dict[str, bool] = {}

    def _check(name: str, cond: bool, msg: str) -> None:
        checks[name] = bool(cond)
        if not cond:
            errors.append(msg)

    # 1. Desktop Tauri v2 checks
    tauri_conf_path = root / "apps" / "desktop" / "src-tauri" / "tauri.conf.json"
    cargo_path = root / "apps" / "desktop" / "src-tauri" / "Cargo.toml"
    cap_def_path = root / "apps" / "desktop" / "src-tauri" / "capabilities" / "default.json"
    lib_rs = root / "apps" / "desktop" / "src-tauri" / "src" / "lib.rs"
    desk_pkg = root / "apps" / "desktop" / "package.json"

    if tauri_conf_path.is_file():
        tc = json.loads(tauri_conf_path.read_text(encoding="utf-8"))
        win_labels = {w.get("label") for w in tc.get("app", {}).get("windows", [])}
        _check(
            "tauri_windows",
            {"main", "quick-mochi"}.issubset(win_labels),
            "tauri.conf.json must define 'main' and 'quick-mochi' windows",
        )
    else:
        _check("tauri_conf_exists", False, f"Missing {tauri_conf_path}")

    if cargo_path.is_file():
        cargo = tomllib.loads(cargo_path.read_text(encoding="utf-8"))
        deps = cargo.get("dependencies", {})
        _check(
            "cargo_tauri_deps",
            "tauri" in deps and "tauri-plugin-global-shortcut" in deps,
            "Cargo.toml missing tauri or tauri-plugin-global-shortcut",
        )
    else:
        _check("cargo_exists", False, f"Missing {cargo_path}")

    for label, p in (
        ("tauri_capabilities", cap_def_path),
        ("desktop_package_json", desk_pkg),
    ):
        if p.is_file():
            json.loads(p.read_text(encoding="utf-8"))
            _check(label, True, "")
        else:
            _check(label, False, f"Missing {p}")
    _check("tauri_lib_rs", lib_rs.is_file(), f"Missing {lib_rs}")

    # 2. Mobile Capacitor & Android Widget checks
    cap_conf_path = root / "apps" / "mobile" / "capacitor.config.json"
    mob_pkg = root / "apps" / "mobile" / "package.json"
    mob_shell = root / "apps" / "mobile" / "www" / "mobile_shell.js"
    widget_kt = root / "apps" / "mobile" / "android-widget" / "NadiaQuickAskWidgetProvider.kt"
    widget_info = root / "apps" / "mobile" / "android-widget" / "nadia_widget_info.xml"
    widget_layout = root / "apps" / "mobile" / "android-widget" / "nadia_widget_layout.xml"

    if cap_conf_path.is_file():
        cc = json.loads(cap_conf_path.read_text(encoding="utf-8"))
        _check(
            "capacitor_config",
            cc.get("webDir") == "www" and bool(cc.get("appId")),
            "capacitor.config.json missing appId or webDir='www'",
        )
    else:
        _check("capacitor_config", False, f"Missing {cap_conf_path}")

    if mob_pkg.is_file():
        json.loads(mob_pkg.read_text(encoding="utf-8"))
        _check("mobile_package_json", True, "")
    else:
        _check("mobile_package_json", False, f"Missing {mob_pkg}")

    for label, xml_p in (("widget_info_xml", widget_info), ("widget_layout_xml", widget_layout)):
        if xml_p.is_file():
            ET.fromstring(xml_p.read_text(encoding="utf-8"))
            _check(label, True, "")
        else:
            _check(label, False, f"Missing {xml_p}")
    _check("widget_kotlin", widget_kt.is_file(), f"Missing {widget_kt}")

    # 3. Synced bundles & security invariants (zero .innerHTML, zero legacy checkboxes)
    desk_idx = root / "apps" / "desktop" / "dist" / "index.html"
    mob_idx = root / "apps" / "mobile" / "www" / "index.html"
    bridge_js = root / "src" / "nadia" / "ui" / "static" / "ui_client_bridge.js"
    _check("desktop_synced_index", desk_idx.is_file(), f"Missing synced {desk_idx}")
    _check("mobile_synced_index", mob_idx.is_file(), f"Missing synced {mob_idx}")
    if bridge_js.is_file():
        _check(
            "bridge_zero_innerhtml",
            ".innerHTML" not in bridge_js.read_text(encoding="utf-8"),
            "ui_client_bridge.js must not use .innerHTML",
        )
    else:
        _check("bridge_exists", False, f"Missing {bridge_js}")
    if mob_shell.is_file():
        _check(
            "mobile_shell_zero_innerhtml",
            ".innerHTML" not in mob_shell.read_text(encoding="utf-8"),
            "mobile_shell.js must not use .innerHTML",
        )
    else:
        _check("mobile_shell_exists", False, f"Missing {mob_shell}")

    src_html = root / "src" / "nadia" / "ui" / "static" / "index.html"
    if src_html.is_file():
        _check(
            "ui_zero_checkboxes",
            'type="checkbox"' not in src_html.read_text(encoding="utf-8"),
            "index.html must not contain legacy type='checkbox'",
        )

    return {
        "ok": len(errors) == 0,
        "checks": checks,
        "errors": errors,
        "toolchains": detect_native_toolchains(),
    }
