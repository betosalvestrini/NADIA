"""Phase 14 Edge Appliance Mode helpers (hibernate, governor, doctor & packaging)."""

from nadia.ops.doctor import run_doctor
from nadia.ops.governor import evaluate_power_thermal_policy
from nadia.ops.hibernate import HibernateController, HibernateState
from nadia.ops.installers import (
    build_rescue_plan,
    detect_installer_tools,
    validate_installer_kit,
)
from nadia.ops.service_installer import export_service_template, generate_service_template

__all__ = [
    "HibernateController",
    "HibernateState",
    "build_rescue_plan",
    "detect_installer_tools",
    "evaluate_power_thermal_policy",
    "export_service_template",
    "generate_service_template",
    "run_doctor",
    "validate_installer_kit",
]
