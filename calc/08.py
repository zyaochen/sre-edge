#!/usr/bin/env python3
"""EDGE-08 arithmetic models: Purge blast radius, broadcast latency, versioned asset window, tag index memory, and immutable 304 savings.

Pure Python standard library; supports `--selftest` and `--json`.
"""
from __future__ import annotations

import argparse
import json
import sys


def model1_purge_all_vs_surrogate_key(
    total_qps: float = 100_000.0,
    clean_chr: float = 0.96,
    avg_obj_kib: float = 80.0,
    changed_share: float = 0.02,
    prefix_share: float = 0.15,
    soft_purge_bg_qps: float = 20.0,
) -> list[dict[str, float | str]]:
    """对比 Purge All、Prefix Purge、Surrogate-Key 硬清与 Soft Purge + SWR 的瞬间回源 QPS 与带宽冲击。"""
    base_origin_qps = total_qps * (1.0 - clean_chr)  # 4,000 QPS
    # 硬清会使被清比例的命中流量全部瞬间穿透回源
    scenarios = [
        ("稳态基线（无 Purge）", base_origin_qps),
        ("Surrogate-Key + Soft Purge + SWR（2% 变更）", base_origin_qps + soft_purge_bg_qps),
        ("Surrogate-Key 硬清（仅 2% 受影响对象）", base_origin_qps + total_qps * changed_share * clean_chr),
        ("Prefix 前缀硬清（波及 15% 流量）", base_origin_qps + total_qps * prefix_share * clean_chr),
        ("全站 Purge All（100% 冷清）", total_qps),
    ]
    purge_all_qps = total_qps
    rows: list[dict[str, float | str]] = []
    for name, qps in scenarios:
        # 带宽（Gbps，十进制 1e9 bps，对象体积按 KiB = 1024 B）
        bw_gbps = (qps * avg_obj_kib * 1024.0 * 8.0) / 1e9
        rows.append(
            {
                "strategy": name,
                "origin_qps": round(qps, 2),
                "amp_vs_steady_x": round(qps / base_origin_qps, 3),
                "origin_bw_gbps": round(bw_gbps, 2),
                "saved_vs_purge_all_pct": round((1.0 - qps / purge_all_qps) * 100.0, 2),
            }
        )
    return rows


def model2_purge_broadcast_topology(
    pop_count: int = 300,
    central_batch: int = 20,
    intercontinental_rtt_ms: float = 120.0,
    retry_penalty_ms: float = 500.0,
    tree_root_to_relay_ms: float = 60.0,
    tree_relay_to_pop_ms: float = 25.0,
    local_apply_ms: float = 15.0,
    tree_retry_ms: float = 50.0,
) -> list[dict[str, float | str]]:
    """300 个全球 POP 下中心轮询扇出 vs 区域树形广播的 Purge P50/P99 传播延迟模型。"""
    central_rounds = pop_count / central_batch  # 15 rounds
    central_p50_ms = (central_rounds / 2.0) * intercontinental_rtt_ms + local_apply_ms
    central_p99_ms = central_rounds * intercontinental_rtt_ms + local_apply_ms + retry_penalty_ms

    # 2 层区域中继树（10 个区域中继并发下发各 30 个本区 POP）
    tree_p50_ms = tree_root_to_relay_ms + tree_relay_to_pop_ms + local_apply_ms
    tree_p99_ms = tree_p50_ms + tree_retry_ms

    # 无核心本地入口直推多播（就近入口免跨洲回中心，首跳降半）
    coreless_p50_ms = (tree_root_to_relay_ms * 0.5) + tree_relay_to_pop_ms + local_apply_ms
    coreless_p99_ms = coreless_p50_ms + tree_retry_ms

    topos = [
        ("中心控制器分批直连（20 并发/轮）", central_p50_ms, central_p99_ms, float(pop_count)),
        ("两层区域中继广播树（10 中继×30 POP）", tree_p50_ms, tree_p99_ms, 30.0),
        ("去中心多播发布订阅（就近入口直推）", coreless_p50_ms, coreless_p99_ms, 30.0),
    ]
    rows: list[dict[str, float | str]] = []
    for name, p50, p99, max_fanout in topos:
        rows.append(
            {
                "topology": name,
                "p50_ms": round(p50, 1),
                "p99_ms": round(p99, 1),
                "max_node_fanout": round(max_fanout, 1),
                "p99_speedup_vs_central_x": round(central_p99_ms / p99, 2),
            }
        )
    return rows


def model3_versioned_asset_retention(
    html_edge_ttl_s: float = 300.0,
    html_swr_s: float = 120.0,
    html_browser_ttl_s: float = 60.0,
    spa_session_tail_s: float = 3600.0,
    pageviews_per_min: float = 10_000.0,
) -> dict[str, float]:
    """计算前端版本切换期间旧版带哈希静态资产的最小安全保留窗口与误删错配影响。"""
    cache_overlap_s = html_edge_ttl_s + html_swr_s + html_browser_ttl_s  # 480 s
    min_safe_retention_s = cache_overlap_s + spa_session_tail_s  # 4,080 s
    broken_pvs_if_deleted_early = (cache_overlap_s / 60.0) * pageviews_per_min
    return {
        "cache_overlap_window_s": round(cache_overlap_s, 1),
        "cache_overlap_window_min": round(cache_overlap_s / 60.0, 2),
        "min_safe_retention_s": round(min_safe_retention_s, 1),
        "min_safe_retention_min": round(min_safe_retention_s / 60.0, 1),
        "broken_pvs_if_deleted_early": round(broken_pvs_if_deleted_early, 1),
        "recommended_retention_days": 7.0,
    }


def model4_surrogate_key_index_memory(
    object_counts: tuple[int, ...] = (100_000, 500_000, 1_000_000, 5_000_000),
    tags_per_object: tuple[int, ...] = (4, 12, 32),
    bytes_per_index_entry: int = 64,
) -> list[dict[str, float]]:
    """估算单 POP 内 Surrogate-Key / Cache-Tag 反向索引内存占用（MiB，按 1024^2 B/MiB）。"""
    rows: list[dict[str, float]] = []
    for n in object_counts:
        rec: dict[str, float] = {"objects_k": round(n / 1000.0, 1)}
        for k in tags_per_object:
            mib = (n * k * bytes_per_index_entry) / (1024.0 * 1024.0)
            rec[f"tags_{k}_mib"] = round(mib, 2)
        rows.append(rec)
    return rows


def model5_immutable_304_reduction(
    daily_static_reqs: float = 200_000_000.0,
    repeat_reload_share: float = 0.45,
    header_roundtrip_kib: float = 0.8,
    immutable_effective_share: float = 0.85,
) -> dict[str, float]:
    """估算内容哈希 + Cache-Control: immutable（RFC 8246）对 304 条件验证请求与头带宽的削减。"""
    baseline_304_reqs = daily_static_reqs * repeat_reload_share  # 90M/day
    saved_304_reqs = baseline_304_reqs * immutable_effective_share  # 76.5M/day
    remaining_304_reqs = baseline_304_reqs - saved_304_reqs  # 13.5M/day

    baseline_304_qps = baseline_304_reqs / 86_400.0
    remaining_304_qps = remaining_304_reqs / 86_400.0
    # 协议头流量（十进制 GB = 1e9 B，单次头开销按 0.8 KiB = 819.2 B）
    baseline_hdr_gb = (baseline_304_reqs * header_roundtrip_kib * 1024.0) / 1e9
    saved_hdr_gb = (saved_304_reqs * header_roundtrip_kib * 1024.0) / 1e9
    return {
        "baseline_304_reqs_m": round(baseline_304_reqs / 1e6, 2),
        "saved_304_reqs_m": round(saved_304_reqs / 1e6, 2),
        "remaining_304_reqs_m": round(remaining_304_reqs / 1e6, 2),
        "baseline_304_qps": round(baseline_304_qps, 2),
        "remaining_304_qps": round(remaining_304_qps, 2),
        "baseline_hdr_gb_per_day": round(baseline_hdr_gb, 2),
        "saved_hdr_gb_per_day": round(saved_hdr_gb, 2),
        "reduction_pct": round(immutable_effective_share * 100.0, 1),
    }


def run_all() -> dict[str, object]:
    return {
        "model1_purge_all_vs_surrogate_key": model1_purge_all_vs_surrogate_key(),
        "model2_purge_broadcast_topology": model2_purge_broadcast_topology(),
        "model3_versioned_asset_retention": model3_versioned_asset_retention(),
        "model4_surrogate_key_index_memory": model4_surrogate_key_index_memory(),
        "model5_immutable_304_reduction": model5_immutable_304_reduction(),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_purge_all_vs_surrogate_key"]
    assert m1[0]["origin_qps"] == 4000.0 and m1[0]["origin_bw_gbps"] == 2.62
    assert m1[1]["origin_qps"] == 4020.0 and m1[1]["saved_vs_purge_all_pct"] == 95.98
    assert m1[2]["origin_qps"] == 5920.0 and m1[2]["amp_vs_steady_x"] == 1.48
    assert m1[4]["origin_qps"] == 100000.0 and m1[4]["amp_vs_steady_x"] == 25.0

    m2 = res["model2_purge_broadcast_topology"]
    assert m2[0]["p50_ms"] == 915.0 and m2[0]["p99_ms"] == 2315.0
    assert m2[1]["p50_ms"] == 100.0 and m2[1]["p99_ms"] == 150.0
    assert m2[2]["p50_ms"] == 70.0 and m2[2]["p99_ms"] == 120.0

    m3 = res["model3_versioned_asset_retention"]
    assert m3["cache_overlap_window_s"] == 480.0
    assert m3["min_safe_retention_s"] == 4080.0
    assert m3["broken_pvs_if_deleted_early"] == 80000.0

    m4 = res["model4_surrogate_key_index_memory"]
    assert m4[2]["tags_4_mib"] == 244.14 and m4[2]["tags_32_mib"] == 1953.12
    assert m4[3]["tags_32_mib"] == 9765.62

    m5 = res["model5_immutable_304_reduction"]
    assert m5["baseline_304_reqs_m"] == 90.0 and m5["saved_304_reqs_m"] == 76.5
    assert m5["baseline_304_qps"] == 1041.67 and m5["remaining_304_qps"] == 156.25
    print("SELFTEST PASS: all 5 EDGE-08 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-08 calculation models")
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
