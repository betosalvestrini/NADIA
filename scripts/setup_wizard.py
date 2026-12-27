"""Standalone entry point for N.A.D.I.A.'s interactive initial setup wizard.

Usage:
    python scripts/setup_wizard.py
    python scripts/setup_wizard.py --dry-run
    python scripts/setup_wizard.py --yes --dry-run
"""

from __future__ import annotations

import typer

from nadia.setup_wizard import run_interactive_setup

app = typer.Typer(add_completion=False, help="Interactive N.A.D.I.A. initial setup wizard.")


@app.command()
def main(
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Preview plan and save config without downloading models."
    ),
    yes: bool = typer.Option(
        False, "--yes", "-y", help="Accept recommended defaults non-interactively."
    ),
    gpu_backend: str = typer.Option(
        "auto", "--gpu-backend", help="Prebuilt llama.cpp variant: auto|cpu|opencl-adreno|vulkan."
    ),
) -> None:
    """Guide the user through model evaluation, context sizing, skills, mascot, and UI setup."""
    run_interactive_setup(dry_run=dry_run, yes=yes, gpu_backend=gpu_backend)


if __name__ == "__main__":
    app()
