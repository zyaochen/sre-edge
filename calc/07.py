#!/usr/bin/env python3
"""EDGE-07 arithmetic models: request coalescing, serialization, SWR, TTL jitter, and SIE.

Pure Python standard library; supports `--selftest` and `--json`.
"""
from __future__ import annotations

import argparse
import json
import sys


def model1_stampede_coalescing_peak(
    pop_count: int = 120,
    per_pop_rps: float = 250.0,
    origin_rt_s: float = 0.4,
    regional_shields: int = 4,
) -> list[dict[str, float | str]]:
    """热点对象过期瞬间：无合并 vs L1 单层合并 vs L1+L2 两级合并的源站并发回源峰值。"""
    per_pop_inflight = per_pop_rps * origin_rt_s  # Little's Law: C = r * L
    no_collapse = pop_count * per_pop_inflight
    l1_only = float(pop_count)
    l1_l2_regional = float(regional_shields)
    l1_l2_global = 1.0

    configs = [
        ("无请求合并（全量穿透）", no_collapse),
        ("仅 L1 边缘合并（120 POP）", l1_only),
        ("L1 + 4 区域 Origin Shield", l1_l2_regional),
        ("L1 + 单全局 Origin Shield", l1_l2_global),
    ]
    rows: list[dict[str, float | str]] = []
    for name, inflight in configs:
        rows.append(
            {
                "mode": name,
                "origin_inflight": round(inflight, 2),
                "origin_peak_rps": round(inflight / origin_rt_s, 2),
                "reduction_factor": round(no_collapse / inflight, 2),
                "reduction_pct": round((1.0 - inflight / no_collapse) * 100.0, 4),
            }
        )
    return rows


def model2_serialization_latency_explosion(
    origin_rt_ms: float = 120.0,
    concurrent_requests: tuple[int, ...] = (1, 5, 10, 25, 50),
) -> list[dict[str, float]]:
    """不可缓存响应误走 Request Coalescing 时的串行化排队延迟爆炸（无 Hit-for-Miss vs 启用 Hit-for-Miss）。"""
    rows: list[dict[str, float]] = []
    for n in concurrent_requests:
        # 第 k 个请求等待前 k-1 个依次回源发现不可缓存并释放锁，自己再回源一次 -> k * L
        worst_ms = n * origin_rt_ms
        mean_ms = ((n + 1) / 2.0) * origin_rt_ms
        hfm_ms = origin_rt_ms
        rows.append(
            {
                "concurrent_n": float(n),
                "serialized_worst_ms": round(worst_ms, 2),
                "serialized_mean_ms": round(mean_ms, 2),
                "with_hit_for_miss_ms": round(hfm_ms, 2),
                "worst_amp_x": round(worst_ms / hfm_ms, 2),
                "p99_saved_pct": round((1.0 - hfm_ms / worst_ms) * 100.0, 2),
            }
        )
    return rows


def model3_swr_tail_latency_elimination(
    hit_latency_ms: float = 8.0,
    origin_rt_ms: float = 350.0,
    per_pop_rps: float = 200.0,
    ttls_s: tuple[int, ...] = (5, 15, 30, 60, 300),
) -> list[dict[str, float]]:
    """对比同步阻塞刷新（仅 Coalescing）vs stale-while-revalidate 异步刷新的阻塞占比与 P99 延迟。"""
    origin_rt_s = origin_rt_ms / 1000.0
    blocked_per_expiry = per_pop_rps * origin_rt_s  # 70 requests arriving during 350ms fetch
    rows: list[dict[str, float]] = []
    for ttl in ttls_s:
        reqs_per_cycle = per_pop_rps * ttl
        blocked_pct = min(100.0, (blocked_per_expiry / reqs_per_cycle) * 100.0)
        # 若等待占比 >= 1%，P99 落在同步回源等待区间；均匀到达时第 99 百分位等待时间线性插值
        if blocked_pct >= 1.0:
            # 超过 1% 的请求落在等待队列中；队列中等待时间均匀分布在 [hit, origin_rt]
            frac_in_tail = (blocked_pct - 1.0) / blocked_pct
            sync_p99_ms = hit_latency_ms + frac_in_tail * (origin_rt_ms - hit_latency_ms)
        else:
            sync_p99_ms = hit_latency_ms
        rows.append(
            {
                "ttl_s": float(ttl),
                "reqs_per_cycle": round(reqs_per_cycle, 1),
                "sync_blocked_reqs": round(blocked_per_expiry, 1),
                "sync_blocked_pct": round(blocked_pct, 3),
                "sync_p99_ms": round(sync_p99_ms, 2),
                "swr_p99_ms": round(hit_latency_ms, 2),
                "sync_max_ms": round(origin_rt_ms, 2),
            }
        )
    return rows


def model4_ttl_jitter_peak_shaving(
    batch_objects: int = 10_000,
    base_ttl_s: float = 300.0,
    jitter_ratios: tuple[float, ...] = (0.0, 0.05, 0.10, 0.20, 0.50),
) -> list[dict[str, float]]:
    """批量对象统一定时发布时，不同均匀 TTL 抖动幅度（±p）对瞬时过期回源脉冲的削峰效果。"""
    steady_avg_qps = batch_objects / base_ttl_s  # 33.33 QPS
    unshaved_peak_qps = float(batch_objects)  # all expire within 1 s window
    rows: list[dict[str, float]] = []
    for p in jitter_ratios:
        window_s = 1.0 if p == 0.0 else 2.0 * p * base_ttl_s
        peak_qps = batch_objects / window_s
        rows.append(
            {
                "jitter_pct": round(p * 100.0, 1),
                "spread_window_s": round(window_s, 1),
                "peak_origin_qps": round(peak_qps, 2),
                "peak_to_avg_ratio": round(peak_qps / steady_avg_qps, 2),
                "peak_reduction_pct": round((1.0 - peak_qps / unshaved_peak_qps) * 100.0, 2),
            }
        )
    return rows


def model5_sie_outage_survival(
    outage_duration_s: float = 1800.0,
    hot_cached_share: float = 0.85,
    base_ttl_s: float = 60.0,
    sie_windows_s: tuple[int, ...] = (0, 300, 1800, 86400),
) -> list[dict[str, float]]:
    """源站持续 5xx 故障 30 分钟时，不同 stale-if-error 窗口对全站可读可用率与最大陈旧度的权衡。"""
    avg_remaining_ttl_s = base_ttl_s / 2.0  # 均匀年龄假设下平均剩余新鲜时间 30s
    rows: list[dict[str, float]] = []
    for sie in sie_windows_s:
        effective_cover_s = min(outage_duration_s, avg_remaining_ttl_s + sie)
        avail_pct = hot_cached_share * (effective_cover_s / outage_duration_s) * 100.0
        max_staleness_min = min(outage_duration_s, float(sie)) / 60.0
        rows.append(
            {
                "sie_window_s": float(sie),
                "effective_cover_s": round(effective_cover_s, 1),
                "read_availability_pct": round(avail_pct, 2),
                "max_staleness_min": round(max_staleness_min, 2),
            }
        )
    return rows


def run_all() -> dict[str, object]:
    return {
        "model1_stampede_coalescing_peak": model1_stampede_coalescing_peak(),
        "model2_serialization_latency_explosion": model2_serialization_latency_explosion(),
        "model3_swr_tail_latency_elimination": model3_swr_tail_latency_elimination(),
        "model4_ttl_jitter_peak_shaving": model4_ttl_jitter_peak_shaving(),
        "model5_sie_outage_survival": model5_sie_outage_survival(),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_stampede_coalescing_peak"]
    assert m1[0]["origin_inflight"] == 12000.0
    assert m1[1]["origin_inflight"] == 120.0 and m1[1]["reduction_factor"] == 100.0
    assert m1[2]["origin_inflight"] == 4.0 and m1[2]["reduction_factor"] == 3000.0
    assert m1[3]["origin_inflight"] == 1.0 and m1[3]["reduction_factor"] == 12000.0

    m2 = res["model2_serialization_latency_explosion"]
    assert m2[2]["serialized_worst_ms"] == 1200.0 and m2[2]["serialized_mean_ms"] == 660.0
    assert m2[4]["serialized_worst_ms"] == 6000.0 and m2[4]["p99_saved_pct"] == 98.0

    m3 = res["model3_swr_tail_latency_elimination"]
    assert m3[0]["sync_blocked_pct"] == 7.0 and m3[0]["sync_p99_ms"] == 301.14
    assert m3[3]["sync_blocked_pct"] == 0.583 and m3[3]["swr_p99_ms"] == 8.0

    m4 = res["model4_ttl_jitter_peak_shaving"]
    assert m4[0]["peak_origin_qps"] == 10000.0 and m4[0]["peak_to_avg_ratio"] == 300.0
    assert m4[2]["peak_origin_qps"] == 166.67 and m4[2]["peak_reduction_pct"] == 98.33
    assert m4[3]["peak_origin_qps"] == 83.33 and m4[3]["peak_reduction_pct"] == 99.17

    m5 = res["model5_sie_outage_survival"]
    assert m5[0]["read_availability_pct"] == 1.42
    assert m5[1]["read_availability_pct"] == 15.58
    assert m5[2]["read_availability_pct"] == 85.0 and m5[3]["read_availability_pct"] == 85.0
    print("SELFTEST PASS: all 5 EDGE-07 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-07 calculation models")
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
            for row in v:
                print(" ", row)
    return 0


if __name__ == "__main__":
    sys.exit(main())
