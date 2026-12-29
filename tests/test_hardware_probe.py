"""Tests for Layer 1 hardware probing, OS parsers, and memory governance."""

from __future__ import annotations

import json

from nadia_profiler import (
    RamTier,
    StorageClass,
    audit_os_tuning,
    classify_ram_tier,
    compute_memory_budget,
    estimate_bandwidth_gbps,
    parse_linux_storage,
    parse_proc_cpuinfo,
    parse_win_physical_disk_json,
    parse_win_physical_memory_json,
    probe_hardware,
    simulate_profile,
)


def test_live_probe_smoke() -> None:
    profile = probe_hardware(bench_bw=False)
    assert profile.total_ram_gb > 0
    assert profile.physical_cores >= 1
    assert profile.logical_cores >= profile.physical_cores
    assert profile.free_disk_gb > 0
    assert profile.est_bandwidth_gbps > 0


def test_classify_ram_tier() -> None:
    assert classify_ram_tier(4.0) == RamTier.TIER_4GB
    assert classify_ram_tier(5.8) == RamTier.TIER_4GB
    assert classify_ram_tier(8.0) == RamTier.TIER_8GB
    assert classify_ram_tier(12.0) == RamTier.TIER_12_16GB
    assert classify_ram_tier(16.0) == RamTier.TIER_12_16GB
    assert classify_ram_tier(24.0) == RamTier.TIER_16GB_PLUS
    assert classify_ram_tier(32.0) == RamTier.TIER_32GB
    assert classify_ram_tier(64.0) == RamTier.TIER_64GB_PLUS


def test_bandwidth_single_vs_dual_channel() -> None:
    dual = estimate_bandwidth_gbps(RamTier.TIER_8GB, memory_channels=2, speed_mhz=3200)
    single = estimate_bandwidth_gbps(RamTier.TIER_8GB, memory_channels=1, speed_mhz=3200)
    assert single < dual
    assert abs((single / dual) - 0.5) < 0.05


def test_parse_proc_cpuinfo_avx512() -> None:
    sample = "flags : fpu avx2 fma avx512f avx512_vnni avx512_vbmi\n"
    caps = parse_proc_cpuinfo(sample)
    assert caps.avx512f is True
    assert caps.avx512_vnni is True
    assert caps.avx512_vbmi is True
    assert caps.avx2 is True
    assert caps.best_label() == "AVX-512 (VNNI+VBMI)"
    assert caps.has_fast_ternary_simd() is True


def test_parse_proc_cpuinfo_arm_neon() -> None:
    sample = "Features : fp asimd asimddp i8mm\n"
    caps = parse_proc_cpuinfo(sample)
    assert caps.neon is True
    assert caps.dotprod is True
    assert caps.i8mm is True
    assert caps.best_label() == "ARM NEON+i8mm"


def test_parse_win_physical_memory_single_and_list() -> None:
    single_json = json.dumps(
        {"ConfiguredClockSpeed": 2666, "DeviceLocator": "DIMM A1"}
    )
    ch1, spd1 = parse_win_physical_memory_json(single_json)
    assert ch1 == 1
    assert spd1 == 2666

    dual_json = json.dumps(
        [
            {"ConfiguredClockSpeed": 3200, "DeviceLocator": "DIMM A1"},
            {"ConfiguredClockSpeed": 3200, "DeviceLocator": "DIMM B1"},
        ]
    )
    ch2, spd2 = parse_win_physical_memory_json(dual_json)
    assert ch2 == 2
    assert spd2 == 3200


def test_parse_win_physical_disk_json() -> None:
    assert (
        parse_win_physical_disk_json(json.dumps({"BusType": "NVMe", "MediaType": "SSD"}))
        == StorageClass.NVME
    )
    assert (
        parse_win_physical_disk_json(json.dumps({"BusType": "SATA", "MediaType": "SSD"}))
        == StorageClass.SATA_SSD
    )
    assert (
        parse_win_physical_disk_json(
            json.dumps([{"BusType": "SATA", "MediaType": "HDD"}])
        )
        == StorageClass.HDD
    )


def test_parse_linux_storage() -> None:
    assert parse_linux_storage("nvme0n1", "0") == StorageClass.NVME
    assert parse_linux_storage("sda", "0") == StorageClass.SATA_SSD
    assert parse_linux_storage("sdb", "1") == StorageClass.HDD


def test_memory_budgets_and_warnings() -> None:
    p4 = simulate_profile(ram_gb=4, storage=StorageClass.HDD, channels=1)
    b4 = compute_memory_budget(p4)
    assert b4.ram_tier == RamTier.TIER_4GB
    assert b4.total_model_budget_gb <= 2.5
    assert b4.default_ctx_tokens == 2048
    assert b4.allow_mlock is False
    assert any("Single-channel" in w for w in b4.warnings)
    assert any("HDD" in w for w in b4.warnings)

    p8 = simulate_profile(ram_gb=8, storage=StorageClass.NVME, channels=2)
    b8 = compute_memory_budget(p8)
    assert b8.ram_tier == RamTier.TIER_8GB
    assert b8.total_model_budget_gb <= 5.0
    assert b8.default_ctx_tokens == 4096

    p16 = simulate_profile(ram_gb=16, storage=StorageClass.NVME, channels=2)
    b16 = compute_memory_budget(p16)
    assert b16.ram_tier == RamTier.TIER_12_16GB
    assert b16.total_model_budget_gb <= 12.0
    assert b16.allow_mlock is True


def test_audit_os_tuning_single_channel_warning() -> None:
    p = simulate_profile(ram_gb=4, storage=StorageClass.HDD, channels=1, os_name="linux")
    report = audit_os_tuning(p)
    assert any(
        item.name == "RAM channel topology" and item.status == "warn" for item in report.items
    )
