"""Phase 14 Battery & thermal governor returning lightweight throttling policies."""

from __future__ import annotations

from typing import Any

from nadia_profiler import HardwareProfile


def evaluate_power_thermal_policy(
    profile: HardwareProfile,
    snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Recommend CPU thread cap, schedule deferral, and model downshift hints."""
    snap = snapshot or {}
    on_ac = snap.get("on_ac_power")
    batt_pct = snap.get("battery_percent")
    temp_c = snap.get("cpu_temp_c")

    base_threads = min(max(int(profile.physical_cores), 1), 6)
    recommended_threads = base_threads
    defer_schedules = False
    suggest_small_model = False
    reasons: list[str] = []
    mode = "balanced"

    if isinstance(temp_c, (int, float)) and temp_c >= 80.0:
        recommended_threads = max(2, base_threads - 2)
        defer_schedules = True
        suggest_small_model = True
        mode = "thermal_throttle"
        reasons.append(f"CPU temperature high ({temp_c:.1f} °C >= 80 °C).")
    elif on_ac is False:
        if isinstance(batt_pct, (int, float)) and batt_pct <= 25.0:
            recommended_threads = max(2, base_threads // 2)
            defer_schedules = True
            suggest_small_model = True
            mode = "battery_saver"
            reasons.append(f"Low battery ({batt_pct:.0f}% <= 25%).")
        else:
            recommended_threads = max(2, base_threads - 1)
            defer_schedules = True
            mode = "battery_eco"
            reasons.append("Running on battery power.")
    else:
        reasons.append("AC power / normal thermals.")

    return {
        "mode": mode,
        "recommended_threads": recommended_threads,
        "defer_background_schedules": defer_schedules,
        "suggest_small_model": suggest_small_model,
        "on_ac_power": on_ac,
        "battery_percent": batt_pct,
        "cpu_temp_c": temp_c,
        "reasons": reasons,
    }
