#!/usr/bin/env python3
"""EDGE-09 arithmetic models: runtime cold start & density, memory oversubscription, subrequest fanout, CPU budget, and recursive loops.

Pure Python standard library; supports `--selftest` and `--json`.
"""
from __future__ import annotations

import argparse
import json
import math
import sys


def model1_runtime_coldstart_density(
    host_compute_pool_mib: float = 65_536.0,
) -> list[dict[str, float | str]]:
    """64 GiB 内存预算下，传统容器 vs Firecracker microVM vs V8 Isolate vs Wasm 沙箱的冷启动与密度对比（示意基线）。"""
    runtimes = [
        ("传统容器（Container）", 450.0, 64.0),
        ("Firecracker microVM（NSDI 2020 基线）", 125.0, 32.0),
        ("V8 Isolate 沙箱", 5.0, 4.0),
        ("Wasm / Wasmtime AOT 实例", 0.5, 2.0),
    ]
    base_density = host_compute_pool_mib / runtimes[0][2]  # 1,024
    rows: list[dict[str, float | str]] = []
    for name, cold_ms, mem_mib in runtimes:
        density = host_compute_pool_mib / mem_mib
        rows.append(
            {
                "runtime": name,
                "cold_start_ms": round(cold_ms, 2),
                "resident_mem_mib": round(mem_mib, 1),
                "instances_per_64gib": round(density, 1),
                "density_gain_vs_container_x": round(density / base_density, 2),
            }
        )
    return rows


def model2_multitenant_oversubscription(
    compute_pool_mib: float = 49_152.0,  # 48 GiB available for isolates on 64 GiB host
    active_tenants: int = 4_000,
    idle_mem_mib: float = 4.0,
    quota_mem_mib: float = 128.0,
    burst_shares: tuple[float, ...] = (0.0, 0.02, 0.05, 0.08, 0.10),
) -> dict[str, object]:
    """多租户边缘节点内存超售与并发突发 OOM 临界点模型。"""
    nominal_quota_mib = active_tenants * quota_mem_mib  # 512,000 MiB
    oversub_ratio = nominal_quota_mib / compute_pool_mib
    base_mem_mib = active_tenants * idle_mem_mib  # 16,000 MiB
    delta_per_burst = quota_mem_mib - idle_mem_mib  # 124 MiB
    critical_burst_tenants = (compute_pool_mib - base_mem_mib) / delta_per_burst
    critical_burst_pct = (critical_burst_tenants / active_tenants) * 100.0

    rows: list[dict[str, float]] = []
    for share in burst_shares:
        burst_n = active_tenants * share
        total_mem = base_mem_mib + burst_n * delta_per_burst
        util_pct = (total_mem / compute_pool_mib) * 100.0
        rows.append(
            {
                "burst_share_pct": round(share * 100.0, 1),
                "burst_tenants": round(burst_n, 1),
                "used_mem_mib": round(total_mem, 1),
                "pool_util_pct": round(util_pct, 2),
            }
        )
    return {
        "oversubscription_ratio_x": round(oversub_ratio, 2),
        "critical_burst_tenants": round(critical_burst_tenants, 1),
        "critical_burst_share_pct": round(critical_burst_pct, 2),
        "rows": rows,
    }


def model3_subrequest_fanout_latency(
    edge_cpu_ms: float = 4.0,
    backend_mean_ms: float = 35.0,
    backend_p99_ms: float = 80.0,
    max_concurrent_conns: int = 6,
    subrequest_counts: tuple[int, ...] = (1, 3, 6, 12, 18),
) -> list[dict[str, float]]:
    """受单请求 6 并发出站连接上限约束时，串行 vs 并行子请求扇出的延迟对比。"""
    rows: list[dict[str, float]] = []
    for k in subrequest_counts:
        serial_mean = edge_cpu_ms + k * backend_mean_ms
        batches = math.ceil(k / max_concurrent_conns)
        parallel_mean = edge_cpu_ms + batches * backend_mean_ms
        parallel_p99 = edge_cpu_ms + batches * backend_p99_ms
        saved_pct = (1.0 - parallel_mean / serial_mean) * 100.0
        rows.append(
            {
                "subrequests_k": float(k),
                "batches": float(batches),
                "serial_mean_ms": round(serial_mean, 1),
                "parallel_mean_ms": round(parallel_mean, 1),
                "parallel_p99_ms": round(parallel_p99, 1),
                "mean_saved_pct": round(saved_pct, 2),
            }
        )
    return rows


def model4_cpu_budget_exhaustion(
    cpu_limit_ms: float = 10.0,
    network_wait_ms: float = 120.0,
    parse_rate_mib_per_s: float = 80.0,
    payload_kibs: tuple[int, ...] = (100, 500, 800, 1024, 2048),
) -> list[dict[str, float | bool]]:
    """区分 CPU Time 与 Wall-Clock Time：同步大 JSON 解析触发 10 ms CPU 限额中断的模型。"""
    rows: list[dict[str, float | bool]] = []
    for kib in payload_kibs:
        mib = kib / 1024.0
        cpu_ms = (mib / parse_rate_mib_per_s) * 1000.0
        wall_ms = network_wait_ms + cpu_ms
        budget_pct = (cpu_ms / cpu_limit_ms) * 100.0
        rows.append(
            {
                "payload_kib": float(kib),
                "cpu_ms": round(cpu_ms, 2),
                "wall_clock_ms": round(wall_ms, 2),
                "cpu_budget_pct": round(budget_pct, 2),
                "exceeds_limit": cpu_ms > cpu_limit_ms,
            }
        )
    return rows


def model5_recursive_subrequest_loop(
    fanout_b: int = 2,
    hop_latency_ms: float = 20.0,
    depths: tuple[int, ...] = (0, 3, 4, 8, 12, 16),
) -> list[dict[str, float]]:
    """无跳数限制的边缘递归子请求回环（每跳扇出 b=2）的指数放大模型。"""
    rows: list[dict[str, float]] = []
    for d in depths:
        cumulative_reqs = (fanout_b ** (d + 1) - 1) // (fanout_b - 1)
        elapsed_ms = d * hop_latency_ms
        rows.append(
            {
                "hop_depth": float(d),
                "elapsed_ms": round(elapsed_ms, 1),
                "cumulative_reqs": float(cumulative_reqs),
            }
        )
    return rows


def run_all() -> dict[str, object]:
    return {
        "model1_runtime_coldstart_density": model1_runtime_coldstart_density(),
        "model2_multitenant_oversubscription": model2_multitenant_oversubscription(),
        "model3_subrequest_fanout_latency": model3_subrequest_fanout_latency(),
        "model4_cpu_budget_exhaustion": model4_cpu_budget_exhaustion(),
        "model5_recursive_subrequest_loop": model5_recursive_subrequest_loop(),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_runtime_coldstart_density"]
    assert m1[0]["instances_per_64gib"] == 1024.0
    assert m1[1]["cold_start_ms"] == 125.0 and m1[1]["instances_per_64gib"] == 2048.0
    assert m1[2]["instances_per_64gib"] == 16384.0 and m1[2]["density_gain_vs_container_x"] == 16.0
    assert m1[3]["instances_per_64gib"] == 32768.0 and m1[3]["density_gain_vs_container_x"] == 32.0

    m2 = res["model2_multitenant_oversubscription"]
    assert m2["oversubscription_ratio_x"] == 10.42
    assert m2["critical_burst_tenants"] == 267.4 and m2["critical_burst_share_pct"] == 6.68
    assert m2["rows"][3]["pool_util_pct"] == 113.28

    m3 = res["model3_subrequest_fanout_latency"]
    assert m3[2]["subrequests_k"] == 6.0 and m3[2]["serial_mean_ms"] == 214.0 and m3[2]["parallel_mean_ms"] == 39.0
    assert m3[3]["subrequests_k"] == 12.0 and m3[3]["batches"] == 2.0 and m3[3]["parallel_p99_ms"] == 164.0

    m4 = res["model4_cpu_budget_exhaustion"]
    assert m4[0]["cpu_ms"] == 1.22 and m4[0]["exceeds_limit"] is False
    assert m4[3]["cpu_ms"] == 12.5 and m4[3]["exceeds_limit"] is True
    assert m4[4]["cpu_ms"] == 25.0 and m4[4]["cpu_budget_pct"] == 250.0

    m5 = res["model5_recursive_subrequest_loop"]
    assert m5[1]["hop_depth"] == 3.0 and m5[1]["cumulative_reqs"] == 15.0
    assert m5[5]["hop_depth"] == 16.0 and m5[5]["cumulative_reqs"] == 131071.0
    print("SELFTEST PASS: all 5 EDGE-09 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-09 calculation models")
    parser.add_argument("--selftest", action="store_true", help="Run built-in assertions")
    parser.add_argument("--json", action="store_true", help="Print JSON results")
    args = parser.parse_args()
    if args.selftest:
        selftest()
        return 0
    out = run_all()
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for k, v in out.items():
            print(f"=== {k} ===")
            print(" ", v)
    return 0


if __name__ == "__main__":
    sys.exit(main())
