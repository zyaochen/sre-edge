#!/usr/bin/env python3
"""EDGE-10 arithmetic models: speed-of-light RTT, edge KV staleness, single-Actor M/D/1 queue, read-write mix latency, and flag drift.

Pure Python standard library; supports `--selftest` and `--json`.
"""
from __future__ import annotations

import argparse
import json
import math
import sys


def model1_fiber_speed_of_light_rtt(
    refractive_index: float = 1.47,
    routing_stretch: float = 1.35,
    router_overhead_ms: float = 6.0,
) -> list[dict[str, float | str]]:
    """计算全球主要跨洲城市对的光纤物理 RTT 下界（n=1.47）与含路由绕行的典型 RTT。"""
    c_km_per_s = 299_792.458
    v_fiber_km_per_s = c_km_per_s / refractive_index  # ~203,940.45 km/s
    pairs = [
        ("东京 ↔ 新加坡", 5_310.0),
        ("纽约 ↔ 伦敦", 5_570.0),
        ("纽约 ↔ 法兰克福", 6_200.0),
        ("东京 ↔ 弗吉尼亚（美东）", 10_850.0),
        ("伦敦 ↔ 悉尼", 17_000.0),
    ]
    rows: list[dict[str, float | str]] = []
    for label, dist_km in pairs:
        # 往返总距离 2 * dist_km
        min_rtt_ms = (2.0 * dist_km / v_fiber_km_per_s) * 1000.0
        typical_rtt_ms = min_rtt_ms * routing_stretch + router_overhead_ms
        rows.append(
            {
                "route": label,
                "great_circle_km": round(dist_km, 1),
                "physics_min_rtt_ms": round(min_rtt_ms, 2),
                "typical_rtt_ms": round(typical_rtt_ms, 2),
                "two_rtt_consensus_ms": round(typical_rtt_ms * 2.0, 2),
            }
        )
    return rows


def model2_edge_kv_staleness(
    convergence_window_s: float = 60.0,
    blind_write_race_s: float = 0.1,
    write_rates_per_s: tuple[float, ...] = (0.001, 0.01, 0.1, 0.5, 1.0),
) -> list[dict[str, float]]:
    """最终一致边缘 KV（60 s 收敛窗口、100 ms 跨洲盲写竞争窗）的异地读旧概率与写覆盖风险。"""
    rows: list[dict[str, float]] = []
    for lam in write_rates_per_s:
        p_stale = (1.0 - math.exp(-lam * convergence_window_s)) * 100.0
        p_conflict = (1.0 - math.exp(-lam * blind_write_race_s)) * 100.0
        rows.append(
            {
                "writes_per_s": lam,
                "remote_stale_read_pct": round(p_stale, 2),
                "blind_write_conflict_pct": round(p_conflict, 2),
            }
        )
    return rows


def model3_single_actor_md1_queue(
    service_time_ms: float = 1.0,
    max_rps: float = 1_000.0,
    utilizations: tuple[float, ...] = (0.20, 0.50, 0.80, 0.90, 0.95, 0.98),
) -> list[dict[str, float]]:
    """单线程强一致 Actor（Durable Object，1 ms/次提交 -> 1,000 req/s 上限）的 M/D/1 排队延迟拐点模型。"""
    rows: list[dict[str, float]] = []
    for rho in utilizations:
        rps = rho * max_rps
        # M/D/1 平均排队等待时间 Wq = rho * S / (2 * (1 - rho))
        wq_ms = (rho * service_time_ms) / (2.0 * (1.0 - rho))
        total_actor_ms = service_time_ms + wq_ms
        rows.append(
            {
                "utilization_pct": round(rho * 100.0, 1),
                "arrival_rps": round(rps, 1),
                "queue_wait_ms": round(wq_ms, 2),
                "actor_total_ms": round(total_actor_ms, 2),
                "amp_vs_service_x": round(total_actor_ms / service_time_ms, 2),
            }
        )
    return rows


def model4_read_write_mix_latency(
    kv_local_read_ms: float = 5.0,
    kv_write_ms: float = 120.0,
    replica_read_ms: float = 18.0,
    primary_rw_ms: float = 140.0,
    read_shares: tuple[float, ...] = (0.99, 0.95, 0.80, 0.50),
) -> list[dict[str, float | str]]:
    """对比三种全球状态架构在不同读写比例下的加权平均延迟。"""
    rows: list[dict[str, float | str]] = []
    for r in read_shares:
        w = 1.0 - r
        kv_mean = r * kv_local_read_ms + w * kv_write_ms
        rep_mean = r * replica_read_ms + w * primary_rw_ms
        pri_mean = primary_rw_ms
        rows.append(
            {
                "read_write_ratio": f"{int(round(r * 100))}:{int(round(w * 100))}",
                "edge_kv_mean_ms": round(kv_mean, 2),
                "regional_replica_mean_ms": round(rep_mean, 2),
                "central_primary_mean_ms": round(pri_mean, 2),
                "kv_speedup_vs_primary_x": round(pri_mean / kv_mean, 2),
            }
        )
    return rows


def model5_feature_flag_convergence_drift(
    total_qps: float = 100_000.0,
    default_ttl_s: float = 60.0,
    min_ttl_s: float = 30.0,
) -> dict[str, float]:
    """估算 Feature Flag 经最终一致 KV 全局收敛窗口内的漂移请求规模与会话锁定收益。"""
    # 线性收敛假设下，窗口内平均 50% 请求仍命中旧版本
    drift_60s_reqs = total_qps * default_ttl_s * 0.5
    drift_30s_reqs = total_qps * min_ttl_s * 0.5
    return {
        "default_60s_window_total_reqs": round(total_qps * default_ttl_s, 1),
        "default_60s_old_version_reqs": round(drift_60s_reqs, 1),
        "min_30s_old_version_reqs": round(drift_30s_reqs, 1),
        "reduction_by_30s_ttl_pct": round((1.0 - drift_30s_reqs / drift_60s_reqs) * 100.0, 1),
    }


def run_all() -> dict[str, object]:
    return {
        "model1_fiber_speed_of_light_rtt": model1_fiber_speed_of_light_rtt(),
        "model2_edge_kv_staleness": model2_edge_kv_staleness(),
        "model3_single_actor_md1_queue": model3_single_actor_md1_queue(),
        "model4_read_write_mix_latency": model4_read_write_mix_latency(),
        "model5_feature_flag_convergence_drift": model5_feature_flag_convergence_drift(),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_fiber_speed_of_light_rtt"]
    assert m1[1]["physics_min_rtt_ms"] == 54.62 and m1[1]["typical_rtt_ms"] == 79.74
    assert m1[3]["physics_min_rtt_ms"] == 106.4 and m1[3]["typical_rtt_ms"] == 149.64
    assert m1[4]["physics_min_rtt_ms"] == 166.72 and m1[4]["typical_rtt_ms"] == 231.07

    m2 = res["model2_edge_kv_staleness"]
    assert m2[0]["remote_stale_read_pct"] == 5.82
    assert m2[1]["remote_stale_read_pct"] == 45.12
    assert m2[2]["remote_stale_read_pct"] == 99.75
    assert m2[4]["blind_write_conflict_pct"] == 9.52

    m3 = res["model3_single_actor_md1_queue"]
    assert m3[0]["actor_total_ms"] == 1.12
    assert m3[2]["actor_total_ms"] == 3.0
    assert m3[4]["actor_total_ms"] == 10.5
    assert m3[5]["actor_total_ms"] == 25.5

    m4 = res["model4_read_write_mix_latency"]
    assert m4[0]["edge_kv_mean_ms"] == 6.15 and m4[0]["kv_speedup_vs_primary_x"] == 22.76
    assert m4[2]["regional_replica_mean_ms"] == 42.4

    m5 = res["model5_feature_flag_convergence_drift"]
    assert m5["default_60s_old_version_reqs"] == 3_000_000.0
    assert m5["min_30s_old_version_reqs"] == 1_500_000.0
    print("SELFTEST PASS: all 5 EDGE-10 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-10 calculation models")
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
