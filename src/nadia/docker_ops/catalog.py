"""Curated lightweight self-hosted Docker service catalog with plain-English setup guides."""

from __future__ import annotations

from typing import Any

from nadia_profiler import HardwareProfile
from pydantic import BaseModel, Field


class DockerServiceBlueprint(BaseModel):
    """Curated safe self-hosted service blueprint with host-fit metadata."""

    id: str
    name: str
    category: str
    what_it_does: str
    image: str
    default_port: int
    container_port: int
    min_ram_mb: int
    est_disk_gb: float
    volumes: list[str] = Field(default_factory=list)
    required_env: list[str] = Field(default_factory=list)
    optional_env: dict[str, str] = Field(default_factory=dict)
    manual_setup_steps: list[str] = Field(default_factory=list)
    connector_blueprint_id: str | None = None
    docs_url: str = ""


DOCKER_SERVICE_CATALOG: list[DockerServiceBlueprint] = [
    DockerServiceBlueprint(
        id="homeassistant",
        name="Home Assistant",
        category="Smart Home",
        what_it_does=(
            "Local smart home hub that unifies lights, switches, sensors, thermostats, "
            "and automations with zero cloud dependency."
        ),
        image="ghcr.io/home-assistant/home-assistant:2025.1",
        default_port=8123,
        container_port=8123,
        min_ram_mb=512,
        est_disk_gb=2.0,
        volumes=["./data:/config"],
        optional_env={"TZ": "UTC"},
        manual_setup_steps=[
            "Open http://127.0.0.1:8123 and complete the onboarding wizard.",
            "Go to Profile → Security → Long-Lived Access Tokens and create a token.",
            "Click 'Connect to N.A.D.I.A.' in Services to save the token securely (0600).",
        ],
        connector_blueprint_id="homeassistant",
        docs_url="https://www.home-assistant.io/installation/",
    ),
    DockerServiceBlueprint(
        id="mealie",
        name="Mealie",
        category="Household",
        what_it_does=(
            "Self-hosted recipe manager, meal planner, and shopping list server with "
            "URL recipe importing and household sharing."
        ),
        image="ghcr.io/mealie-recipes/mealie:v2.4.2",
        default_port=9925,
        container_port=9000,
        min_ram_mb=384,
        est_disk_gb=1.0,
        volumes=["./data:/app/data"],
        optional_env={"ALLOW_SIGNUP": "false", "TZ": "UTC"},
        manual_setup_steps=[
            "Open http://127.0.0.1:9925 and sign in with the default admin setup.",
            "Change the admin password immediately in User Profile.",
            "Generate an API token under User Profile → Manage API Tokens.",
        ],
        connector_blueprint_id="mealie",
        docs_url="https://docs.mealie.io/",
    ),
    DockerServiceBlueprint(
        id="sure",
        name="Sure Finance",
        category="Finance",
        what_it_does=(
            "Personal finance and net-worth dashboard for tracking accounts, budgets, "
            "transactions, and savings goals privately."
        ),
        image="ghcr.io/we-promise/sure:0.6",
        default_port=3002,
        container_port=3000,
        min_ram_mb=512,
        est_disk_gb=1.5,
        volumes=["./data:/rails/storage"],
        required_env=["SECRET_KEY_BASE"],
        manual_setup_steps=[
            "Set a strong SECRET_KEY_BASE in the stack .env file before starting.",
            "Open http://127.0.0.1:3002 and create your household admin account.",
            "Create an API key in Settings and connect via Phase 7 Connector Discovery.",
        ],
        connector_blueprint_id="sure",
    ),
    DockerServiceBlueprint(
        id="paperless-ngx",
        name="Paperless-ngx",
        category="Documents",
        what_it_does=(
            "Document vault that archives scanned PDFs, receipts, and bills with "
            "full-text OCR search, tags, and correspondents."
        ),
        image="ghcr.io/paperless-ngx/paperless-ngx:2.14",
        default_port=8000,
        container_port=8000,
        min_ram_mb=1024,
        est_disk_gb=4.0,
        volumes=["./data:/usr/src/paperless/data", "./media:/usr/src/paperless/media"],
        required_env=["PAPERLESS_SECRET_KEY"],
        optional_env={"PAPERLESS_TIME_ZONE": "UTC"},
        manual_setup_steps=[
            "Set PAPERLESS_SECRET_KEY in .env before starting.",
            "Create a superuser once running: "
            "docker compose exec app python manage.py createsuperuser.",
            "Copy your API token from Profile → Auth Token to connect with N.A.D.I.A.",
        ],
        connector_blueprint_id="paperless-ngx",
        docs_url="https://docs.paperless-ngx.com/",
    ),
    DockerServiceBlueprint(
        id="firefly-iii",
        name="Firefly III",
        category="Finance",
        what_it_does=(
            "Double-entry personal budgeting and expense tracking app with detailed "
            "reports, rules, and recurring bills."
        ),
        image="fireflyiii/core:version-6.2.0",
        default_port=8088,
        container_port=8080,
        min_ram_mb=512,
        est_disk_gb=1.5,
        volumes=["./upload:/var/www/html/storage/upload"],
        required_env=["APP_KEY"],
        manual_setup_steps=[
            "Set a 32-character APP_KEY in .env before launching.",
            "Open http://127.0.0.1:8088 and register your initial admin account.",
            "Create a Personal Access Token under Options → Profile → OAuth.",
        ],
        docs_url="https://docs.firefly-iii.org/",
    ),
    DockerServiceBlueprint(
        id="jellyfin",
        name="Jellyfin",
        category="Media",
        what_it_does=(
            "Privacy-first home media server streaming your local movies, shows, "
            "and music across TVs, phones, and browsers."
        ),
        image="jellyfin/jellyfin:10.10.3",
        default_port=8096,
        container_port=8096,
        min_ram_mb=768,
        est_disk_gb=2.0,
        volumes=["./config:/config", "./cache:/cache"],
        manual_setup_steps=[
            "Add your read-only media folder mount inside docker-compose.yml.",
            "Open http://127.0.0.1:8096 to complete the setup wizard and admin login.",
            "Generate an API key under Dashboard → API Keys for N.A.D.I.A. widgets.",
        ],
        connector_blueprint_id="jellyfin",
        docs_url="https://jellyfin.org/docs/",
    ),
    DockerServiceBlueprint(
        id="pihole",
        name="Pi-hole",
        category="Network",
        what_it_does=(
            "Network-wide DNS ad and tracker blocker that speeds up browsing and "
            "improves privacy for every device on your LAN."
        ),
        image="pihole/pihole:2024.07.0",
        default_port=8089,
        container_port=80,
        min_ram_mb=256,
        est_disk_gb=0.5,
        volumes=["./etc-pihole:/etc/pihole"],
        required_env=["WEBPASSWORD"],
        optional_env={"TZ": "UTC"},
        manual_setup_steps=[
            "Set a strong WEBPASSWORD in .env before starting.",
            "Open http://127.0.0.1:8089/admin to review blocklists and stats.",
            "Use the API token from Settings → API to connect status widgets.",
        ],
        connector_blueprint_id="pihole",
        docs_url="https://docs.pi-hole.net/",
    ),
    DockerServiceBlueprint(
        id="nextcloud",
        name="Nextcloud",
        category="Cloud & Files",
        what_it_does=(
            "Self-hosted cloud replacement for Google Drive, Calendar, Contacts, "
            "and Notes with full CalDAV sync into N.A.D.I.A."
        ),
        image="nextcloud:30.0.4",
        default_port=8090,
        container_port=80,
        min_ram_mb=1024,
        est_disk_gb=5.0,
        volumes=["./data:/var/www/html"],
        manual_setup_steps=[
            "Open http://127.0.0.1:8090 and create your admin account.",
            "Generate an App Password under Settings → Security for CalDAV sync.",
            "Add the CalDAV URL inside N.A.D.I.A. Settings → Integrations.",
        ],
        connector_blueprint_id="nextcloud",
        docs_url="https://docs.nextcloud.com/",
    ),
    DockerServiceBlueprint(
        id="n8n",
        name="n8n",
        category="Automation",
        what_it_does=(
            "Visual workflow automation tool connecting webhooks, calendars, "
            "emails, and local APIs with zero SaaS fees."
        ),
        image="n8nio/n8n:1.72.1",
        default_port=5678,
        container_port=5678,
        min_ram_mb=512,
        est_disk_gb=1.5,
        volumes=["./data:/home/node/.n8n"],
        optional_env={"GENERIC_TIMEZONE": "UTC"},
        manual_setup_steps=[
            "Open http://127.0.0.1:5678 and create your owner account.",
            "Create an API key under Settings → n8n API if calling workflows externally.",
        ],
        docs_url="https://docs.n8n.io/",
    ),
    DockerServiceBlueprint(
        id="vaultwarden",
        name="Vaultwarden",
        category="Security",
        what_it_does=(
            "Ultra-lightweight Bitwarden-compatible password vault server running "
            "comfortably in under 128 MB of RAM."
        ),
        image="vaultwarden/server:1.32.7",
        default_port=8091,
        container_port=80,
        min_ram_mb=128,
        est_disk_gb=0.5,
        volumes=["./data:/data"],
        optional_env={"SIGNUPS_ALLOWED": "true"},
        manual_setup_steps=[
            "Vaultwarden requires HTTPS for browser extensions (use Caddy or Tailscale Serve).",
            "Create your account, then set SIGNUPS_ALLOWED=false and restart.",
        ],
        docs_url="https://github.com/dani-garcia/vaultwarden/wiki",
    ),
]


def get_service_blueprint(service_id: str) -> DockerServiceBlueprint | None:
    target = service_id.strip().lower()
    for svc in DOCKER_SERVICE_CATALOG:
        if svc.id == target:
            return svc
    return None


def check_host_fit(
    service: DockerServiceBlueprint,
    profile: HardwareProfile,
) -> dict[str, Any]:
    """Check whether a Docker service fits comfortably within host RAM and disk."""
    req_ram_gb = round(service.min_ram_mb / 1024.0, 2)
    avail_ram_gb = float(profile.available_ram_gb)
    free_disk_gb = float(profile.free_disk_gb)
    ram_ok = avail_ram_gb >= max(0.35, req_ram_gb + 0.5)
    disk_ok = free_disk_gb >= service.est_disk_gb + 1.0
    if ram_ok and disk_ok:
        verdict = "fits"
        note = (
            f"Fits comfortably: needs ~{service.min_ram_mb} MB RAM & "
            f"~{service.est_disk_gb} GB disk "
            f"(host has {avail_ram_gb:.1f} GB free RAM, {free_disk_gb:.1f} GB free disk)."
        )
    elif not ram_ok:
        verdict = "tight_ram"
        note = (
            f"Tight RAM warning: needs ~{service.min_ram_mb} MB RAM (+OS/LLM headroom), "
            f"only {avail_ram_gb:.1f} GB free right now. Stop large LLMs before starting."
        )
    else:
        verdict = "tight_disk"
        note = (
            f"Low disk warning: needs ~{service.est_disk_gb} GB free, "
            f"host reports {free_disk_gb:.1f} GB free."
        )
    return {"verdict": verdict, "ram_ok": ram_ok, "disk_ok": disk_ok, "note": note}
