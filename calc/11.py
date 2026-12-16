#!/usr/bin/env python3
"""EDGE-11 arithmetic models: HTTP/2 Rapid Reset, ReDoS backtracking vs NFA, WAF false-positive budget, Anycast scrubbing, and distributed rate-limit leakage.

Pure Python standard library; supports `--selftest` and `--json`.
"""
from __future__ import annotations

import argparse
import json
import sys


def model1_http2_rapid_reset_amplification(
    max_concurrent_streams: int = 100,
    normal_origin_rt_s: float = 0.05,
    reset_pair_bytes: int = 80,
    bot_uplink_mbps: float = 10.0,
    server_cpu_per_reset_ms: float = 0.15,
    attacker_cpu_per_reset_ms: float = 0.005,
) -> dict[str, object]:
    """量化 HTTP/2 Rapid Reset 绕过 MAX_CONCURRENT_STREAMS 的吞吐与不对称 CPU 放大。"""
    normal_conn_rps = max_concurrent_streams / normal_origin_rt_s  # 2,000 RPS
    # 10 Mbps = 10,000,000 bps -> / (80 * 8 bits) = 15,625 RPS per bot connection
    rapid_reset_conn_rps = (bot_uplink_mbps * 1_000_000.0) / (reset_pair_bytes * 8.0)
    conn_throughput_amp = rapid_reset_conn_rps / normal_conn_rps
    cpu_asymmetry_x = server_cpu_per_reset_ms / attacker_cpu_per_reset_ms

    rows: list[dict[str, float]] = []
    for bots in (1, 100, 1_000, 10_000, 20_000):
        total_rps = bots * rapid_reset_conn_rps
        # 所需服务端满载核数 = total_rps * server_cpu_per_reset_ms / 1000
        server_cores_needed = (total_rps * server_cpu_per_reset_ms) / 1000.0
        rows.append(
            {
                "bot_connections": float(bots),
                "total_rps": round(total_rps, 1),
                "total_mrps": round(total_rps / 1e6, 3),
                "server_cores_saturated": round(server_cores_needed, 1),
            }
        )
    return {
        "normal_conn_rps": round(normal_conn_rps, 1),
        "rapid_reset_conn_rps": round(rapid_reset_conn_rps, 1),
        "conn_throughput_amp_x": round(conn_throughput_amp, 3),
        "cpu_asymmetry_x": round(cpu_asymmetry_x, 1),
        "rows": rows,
    }


def model2_redos_backtracking_vs_nfa(
    lengths: tuple[int, ...] = (15, 20, 25, 30, 35),
    bt_step_ns: float = 10.0,
    nfa_step_ns: float = 500.0,
) -> list[dict[str, float]]:
    """对比灾难性回溯正则 O(2^n) 与线性自动机 RE2/Rust regex O(n) 的单次匹配耗时（ms）。"""
    rows: list[dict[str, float]] = []
    for n in lengths:
        bt_ms = ((2 ** n) * bt_step_ns) / 1e6
        nfa_ms = (n * nfa_step_ns) / 1e6
        rows.append(
            {
                "input_len_n": float(n),
                "backtrack_ms": round(bt_ms, 4),
                "nfa_linear_ms": round(nfa_ms, 4),
                "slowdown_ratio_x": round(bt_ms / nfa_ms, 1),
            }
        )
    return rows


def model3_waf_false_positive_budget(
    site_qps: float = 1_000_000.0,
    monthly_slo_pct: float = 99.95,
    fp_rates_pct: tuple[float, ...] = (0.01, 0.10, 0.50, 1.00, 5.00),
) -> list[dict[str, float]]:
    """百万 QPS 站点（月度 SLO 99.95%，错误预算 0.05% = 21.6 min）下不同 WAF 误杀率的预算烧干耗时。"""
    month_minutes = 30.0 * 24.0 * 60.0  # 43,200 min
    budget_pct = 100.0 - monthly_slo_pct  # 0.05%
    rows: list[dict[str, float]] = []
    for fp in fp_rates_pct:
        blocked_qps = site_qps * (fp / 100.0)
        blocked_per_min = blocked_qps * 60.0
        # 消耗完 100% 月度错误预算所需分钟数 = (budget_pct / fp) * month_minutes
        burn_min = (budget_pct / fp) * month_minutes
        burn_hours = burn_min / 60.0
        rows.append(
            {
                "fp_rate_pct": fp,
                "false_blocked_qps": round(blocked_qps, 1),
                "false_blocked_per_min": round(blocked_per_min, 1),
                "hours_to_exhaust_month_budget": round(burn_hours, 2),
                "minutes_to_exhaust_month_budget": round(burn_min, 1),
            }
        )
    return rows


def model4_anycast_vs_central_scrubbing(
    attack_tbps: float = 12.0,
    central_centers: int = 2,
    central_cap_tbps: float = 4.0,
    anycast_pops: int = 200,
    pop_cap_gbps: float = 150.0,
    hotspot_attack_share: float = 0.40,
    hotspot_pops: int = 20,
) -> list[dict[str, float | str]]:
    """对比中心清洗中心与分布式 Anycast 边缘在 12 Tbps 洪峰（均衡 vs 区域热点集中）下的余量。"""
    central_total = central_centers * central_cap_tbps  # 8.0 Tbps
    anycast_total = (anycast_pops * pop_cap_gbps) / 1000.0  # 30.0 Tbps
    hotspot_attack = attack_tbps * hotspot_attack_share  # 4.8 Tbps
    hotspot_cap = (hotspot_pops * pop_cap_gbps) / 1000.0  # 3.0 Tbps

    cases = [
        ("中心清洗中心（2 座 × 4 Tbps，全网 12 Tbps）", attack_tbps, central_total),
        ("Anycast 边缘均衡吸收（200 POP × 150 Gbps）", attack_tbps, anycast_total),
        ("Anycast 单热点区集中（40% 流量落 20 POP）", hotspot_attack, hotspot_cap),
    ]
    rows: list[dict[str, float | str]] = []
    for name, load, cap in cases:
        util = (load / cap) * 100.0
        overflow = max(0.0, load - cap)
        rows.append(
            {
                "scenario": name,
                "attack_load_tbps": round(load, 2),
                "capacity_tbps": round(cap, 2),
                "utilization_pct": round(util, 2),
                "overflow_tbps": round(overflow, 2),
            }
        )
    return rows


def model5_distributed_ratelimit_leakage(
    target_limit_rps: float = 100.0,
    active_bot_pops: tuple[int, ...] = (1, 5, 10, 20, 50),
    fixed_window_boundary_factor: float = 2.0,
    sharded_sync_overhead: float = 1.25,
) -> list[dict[str, float]]:
    """对比多 POP 异步独立固定窗口限流 vs 预分片+滑动窗口在分布式 Botnet 攻击下的漏放倍率。"""
    rows: list[dict[str, float]] = []
    for pops in active_bot_pops:
        # 各 POP 未同步前各自放行完整配额 target_limit_rps -> pops * limit；固定窗口跨边界最差再 ×2
        async_single_win_rps = pops * target_limit_rps
        async_boundary_rps = async_single_win_rps * fixed_window_boundary_factor
        # 滑动窗口 + 预分片/高频同步（将每 POP 本地额度封顶并按 200 ms 步调校准）
        sliding_sharded_rps = target_limit_rps * sharded_sync_overhead
        rows.append(
            {
                "attack_pops": float(pops),
                "async_local_limit_rps": round(async_single_win_rps, 1),
                "async_boundary_peak_rps": round(async_boundary_rps, 1),
                "sliding_sharded_rps": round(sliding_sharded_rps, 1),
                "async_boundary_leak_x": round(async_boundary_rps / target_limit_rps, 1),
            }
        )
    return rows


def run_all() -> dict[str, object]:
    return {
        "model1_http2_rapid_reset_amplification": model1_http2_rapid_reset_amplification(),
        "model2_redos_backtracking_vs_nfa": model2_redos_backtracking_vs_nfa(),
        "model3_waf_false_positive_budget": model3_waf_false_positive_budget(monthly_slo_pct=99.95),
        "model3_waf_false_positive_budget_9999": model3_waf_false_positive_budget(monthly_slo_pct=99.99),
        "model4_anycast_vs_central_scrubbing": model4_anycast_vs_central_scrubbing(),
        "model5_distributed_ratelimit_leakage": model5_distributed_ratelimit_leakage(),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_http2_rapid_reset_amplification"]
    assert m1["normal_conn_rps"] == 2000.0
    assert m1["rapid_reset_conn_rps"] == 15625.0
    assert m1["cpu_asymmetry_x"] == 30.0
    assert m1["rows"][4]["total_mrps"] == 312.5

    m2 = res["model2_redos_backtracking_vs_nfa"]
    assert m2[1]["backtrack_ms"] == 10.4858 and m2[1]["nfa_linear_ms"] == 0.01
    assert m2[3]["backtrack_ms"] == 10737.4182 and m2[3]["nfa_linear_ms"] == 0.015

    m3 = res["model3_waf_false_positive_budget"]
    assert m3[3]["false_blocked_qps"] == 10000.0 and m3[3]["hours_to_exhaust_month_budget"] == 36.0
    assert m3[4]["hours_to_exhaust_month_budget"] == 7.2
    m3_9999 = res["model3_waf_false_positive_budget_9999"]
    assert m3_9999[3]["hours_to_exhaust_month_budget"] == 7.2
    assert m3_9999[4]["hours_to_exhaust_month_budget"] == 1.44

    m4 = res["model4_anycast_vs_central_scrubbing"]
    assert m4[0]["utilization_pct"] == 150.0 and m4[0]["overflow_tbps"] == 4.0
    assert m4[1]["utilization_pct"] == 40.0 and m4[1]["overflow_tbps"] == 0.0
    assert m4[2]["utilization_pct"] == 160.0 and m4[2]["overflow_tbps"] == 1.8

    m5 = res["model5_distributed_ratelimit_leakage"]
    assert m5[3]["async_local_limit_rps"] == 2000.0 and m5[3]["async_boundary_leak_x"] == 40.0
    assert m5[3]["sliding_sharded_rps"] == 125.0
    print("SELFTEST PASS: all 5 EDGE-11 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-11 calculation models")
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
