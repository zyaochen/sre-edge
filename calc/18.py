#!/usr/bin/env python3
"""EDGE-18 arithmetic models: edge log volume & cross-continent egress cost, high-cardinality TSDB explosion, push backpressure buffer runway, tiered dynamic sampling recall vs cost, and hot/warm/cold storage TCO.

Pure Python standard library; supports `--selftest` and `--json`.
"""
from __future__ import annotations

import argparse
import json
import sys


def model1_edge_log_volume_compression_cost(
    global_qps: float = 10_000_000.0,         # 1,000 万 req/s 全球边缘集群
    raw_json_bytes: float = 800.0,            # 单条 JSON 访问日志 800 B
    zstd_compression_ratio: float = 6.5,      # RFC 8878 Zstd L3 对结构化访问日志压缩率 6.5x
    cross_continent_usd_per_gb: float = 0.08, # 跨洲回传带宽标杆单价 $0.08/GB（十进制 1 GB = 10^9 B）
    same_continent_usd_per_gb: float = 0.02,  # 同洲跨区回传标杆单价 $0.02/GB
    error_and_slow_share: float = 0.01,       # 异常/慢请求占 1.0%（100% 留存）
    normal_sample_rate: float = 0.01,         # 正常 2xx 请求采样 1.0%
) -> list[dict[str, float | str]]:
    """核算 1,000 万 QPS 全球边缘集群在 4 种回传策略下的日原始/净日志量（TB/day，1 TB = 10^12 B）与月度跨洲/同洲传输成本（USD/月，30 天）。"""
    daily_raw_tb = (global_qps * raw_json_bytes * 86_400.0) / 1e12  # 691.20 TB/day
    stratified_keep = error_and_slow_share * 1.0 + (1.0 - error_and_slow_share) * normal_sample_rate  # 0.0199

    plans = [
        ("全量未压缩 JSON 跨洲直传", daily_raw_tb),
        ("全量 Zstd L3（6.5×）压缩跨洲回传", daily_raw_tb / zstd_compression_ratio),
        ("分层动态采样（1% 正常 + 100% 异常）+ Zstd 跨洲", (daily_raw_tb * stratified_keep) / zstd_compression_ratio),
        ("就地冷归档 + 仅跨洲回传 100% 异常流（Zstd）", (daily_raw_tb * error_and_slow_share) / zstd_compression_ratio),
    ]
    baseline_cost = daily_raw_tb * 30.0 * 1000.0 * cross_continent_usd_per_gb
    rows: list[dict[str, float | str]] = []
    for name, daily_tb in plans:
        monthly_tb = daily_tb * 30.0
        monthly_cross_usd = monthly_tb * 1000.0 * cross_continent_usd_per_gb
        monthly_intra_usd = monthly_tb * 1000.0 * same_continent_usd_per_gb
        rows.append(
            {
                "strategy": name,
                "daily_transfer_tb": round(daily_tb, 2),
                "monthly_transfer_tb": round(monthly_tb, 2),
                "monthly_cross_continent_usd": round(monthly_cross_usd, 0),
                "monthly_same_continent_usd": round(monthly_intra_usd, 0),
                "reduction_vs_raw_x": round(baseline_cost / monthly_cross_usd, 1),
            }
        )
    return rows


def model2_high_cardinality_tsdb_explosion(
    pops: int = 100,
    status_classes: int = 5,
    protocols: int = 4,
    bytes_per_active_series: int = 8192,  # 典型 Prometheus TSDB 活跃序列内存占用 ~8 KiB/series
) -> list[dict[str, float | str]]:
    """核算向边缘 Prometheus/Loki 指标中叠加不同基数标签后的活跃时间序列数与精确二进制内存占用（MiB/GiB/TiB）。"""
    base_series = pops * status_classes * protocols  # 2,000
    tiers = [
        ("合规基线（POP × 状态类 × 协议）", 1),
        ("叠加 Top-200 运营商 ASN（需预聚合）", 200),
        ("误加原始 URL 路径（5 万唯一 path/h）", 50_000),
        ("误加 request_id / client_ip（100 万唯一/h）", 1_000_000),
    ]
    rows: list[dict[str, float | str]] = []
    for label, mult in tiers:
        series = base_series * mult
        ram_bytes = series * bytes_per_active_series
        rows.append(
            {
                "label_schema": label,
                "active_series": float(series),
                "estimated_ram_mib": round(ram_bytes / (1024.0 ** 2), 3),
                "estimated_ram_gib": round(ram_bytes / (1024.0 ** 3), 3),
                "estimated_ram_tib": round(ram_bytes / (1024.0 ** 4), 3),
                "multiplier_vs_baseline_x": float(mult),
            }
        )
    return rows


def model3_push_backpressure_buffer_runway(
    pop_qps: float = 100_000.0,
    raw_json_bytes: float = 800.0,
    zstd_ratio: float = 6.5,
    trigger_fill_ratio: float = 0.50,    # 磁盘缓冲水位达到 50%（25 GiB）触发应急降级
    emergency_keep_ratio: float = 0.02,  # 降级后仅保留 2%（5xx/慢请求/限速 429）
) -> list[dict[str, float | str]]:
    """核算单边缘 POP 全量归档流（10 万 QPS，Zstd 后 12.31 MB/s = 11.74 MiB/s）在中心故障时不同缓冲与 50% 水位触发降级的可扛断连时长。"""
    net_mb_s = (pop_qps * raw_json_bytes / zstd_ratio) / 1e6           # 12.3077 MB/s
    net_mib_s = (pop_qps * raw_json_bytes / zstd_ratio) / (1024.0 ** 2)  # 11.7375 MiB/s
    disk_cap_mib = 50.0 * 1024.0

    # 第 4 档精确两阶段求和：前 50%（25 GiB）全速 11.74 MiB/s 填满，后 50%（25 GiB）降级为 2% 速率
    phase1_s = (disk_cap_mib * trigger_fill_ratio) / net_mib_s
    phase2_s = (disk_cap_mib * (1.0 - trigger_fill_ratio)) / (net_mib_s * emergency_keep_ratio)
    staged_runway_s = phase1_s + phase2_s  # 2,181.0 + 109,051.9 = 111,232.9 s = 1,853.9 min = 30.9 h

    configs = [
        ("256 MiB 内存队列（无磁盘缓冲）", net_mb_s, 256.0 / net_mib_s),
        ("2 GiB 内存队列（无磁盘缓冲）", net_mb_s, 2048.0 / net_mib_s),
        ("50 GiB 本地 NVMe 持久化缓冲（全量）", net_mb_s, disk_cap_mib / net_mib_s),
        ("50 GiB NVMe + 50% 水位触发 2% 应急降级", net_mb_s * emergency_keep_ratio, staged_runway_s),
    ]
    rows: list[dict[str, float | str]] = []
    for name, eff_mb_s, runway_s in configs:
        rows.append(
            {
                "buffer_design": name,
                "degraded_or_net_mb_s": round(eff_mb_s, 2),
                "runway_seconds": round(runway_s, 1),
                "runway_minutes": round(runway_s / 60.0, 1),
                "runway_hours": round(runway_s / 3600.0, 1),
            }
        )
    return rows


def model4_tiered_dynamic_sampling_recall_cost(
    share_2xx: float = 0.990,
    share_4xx: float = 0.005,
    share_slow: float = 0.003,
    share_5xx: float = 0.002,
) -> list[dict[str, float | str]]:
    """对比 4 种边缘采样策略在 99.0% 正常 + 0.5% 4xx + 0.3% 慢请求 + 0.2% 5xx 流量结构下的总日志留存比例与 5xx 证据召回率。"""
    strategies = [
        ("全量 100% 留存（无采样）", 1.0, 1.0, 1.0, 1.0),
        ("全网均匀 1% 头部采样", 0.01, 0.01, 0.01, 0.01),
        ("分层静态采样（2xx 1% / 4xx 10% / 慢 50% / 5xx 100%）", 0.01, 0.10, 0.50, 1.0),
        ("自适应动态采样（常态 2xx 0.5% / 4xx 5% / 慢 50% / 5xx 100%）", 0.005, 0.05, 0.50, 1.0),
    ]
    rows: list[dict[str, float | str]] = []
    for name, r2, r4, rs, r5 in strategies:
        kept = share_2xx * r2 + share_4xx * r4 + share_slow * rs + share_5xx * r5
        rows.append(
            {
                "strategy": name,
                "overall_kept_pct": round(kept * 100.0, 2),
                "err_5xx_recall_pct": round(r5 * 100.0, 1),
                "cost_reduction_vs_full_x": round(1.0 / kept, 1),
            }
        )
    return rows


def model5_hot_warm_cold_log_storage_tco(
    monthly_compressed_tb: float = 100.0,  # 每 30 天新增 100 TB（日增 3.3333 TB，Zstd 流式压缩口径）
    retention_days: int = 365,             # 严格 365 天满载合规留存（1,216.67 TB）
    hot_usd_per_tb_mo: float = 250.0,      # $0.25/GB·月（热索引 SSD 双副本）
    warm_usd_per_tb_mo: float = 23.0,      # $0.023/GB·月（对象存储标准层）
    cold_usd_per_tb_mo: float = 4.0,       # $0.004/GB·月（归档冷存储层）
    parquet_extra_ratio: float = 2.0,      # Parquet 列式编码叠加 Zstd 较行式 JSON-Zstd 额外 2x 压缩
) -> list[dict[str, float | str]]:
    """核算严格 365 天满载合规留存（月增 100 TB / 30 天，总满载 1,216.67 TB）在 3 种冷热分层架构下的稳态月度与年化存储 TCO（USD）。"""
    daily_tb = monthly_compressed_tb / 30.0
    # 方案 1: 365 天全热（365 * daily_tb）
    s1_mo = (retention_days * daily_tb) * hot_usd_per_tb_mo
    # 方案 2: 热 30 天 + 温 335 天（行式，无 Parquet 二次压缩）
    s2_mo = (30 * daily_tb) * hot_usd_per_tb_mo + ((retention_days - 30) * daily_tb) * warm_usd_per_tb_mo
    # 方案 3: 热 7 天 + 温 23 天 Parquet 2x + 冷 335 天 Parquet 2x
    s3_hot_tb = 7 * daily_tb
    s3_warm_tb = (23 * daily_tb) / parquet_extra_ratio
    s3_cold_tb = ((retention_days - 30) * daily_tb) / parquet_extra_ratio
    s3_mo = s3_hot_tb * hot_usd_per_tb_mo + s3_warm_tb * warm_usd_per_tb_mo + s3_cold_tb * cold_usd_per_tb_mo

    plans = [
        ("365 天全热索引集群（无分层）", s1_mo),
        ("热 30 天 + 温对象存储 335 天（行式）", s2_mo),
        ("热 7 天 + 温 23 天 + 冷 335 天（Parquet 列式 2×）", s3_mo),
    ]
    rows: list[dict[str, float | str]] = []
    for name, mo_usd in plans:
        rows.append(
            {
                "tiering_plan": name,
                "steady_monthly_usd": round(mo_usd, 0),
                "annual_tco_usd": round(mo_usd * 12.0, 0),
                "saving_vs_all_hot_pct": round((1.0 - mo_usd / s1_mo) * 100.0, 1),
                "reduction_vs_all_hot_x": round(s1_mo / mo_usd, 1),
            }
        )
    return rows


def run_all() -> dict[str, object]:
    return {
        "model1_edge_log_volume_compression_cost": model1_edge_log_volume_compression_cost(),
        "model2_high_cardinality_tsdb_explosion": model2_high_cardinality_tsdb_explosion(),
        "model3_push_backpressure_buffer_runway": model3_push_backpressure_buffer_runway(),
        "model4_tiered_dynamic_sampling_recall_cost": model4_tiered_dynamic_sampling_recall_cost(),
        "model5_hot_warm_cold_log_storage_tco": model5_hot_warm_cold_log_storage_tco(),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_edge_log_volume_compression_cost"]
    assert m1[0]["daily_transfer_tb"] == 691.2
    assert abs(m1[1]["daily_transfer_tb"] - 106.34) < 0.05
    assert abs(m1[2]["daily_transfer_tb"] - 2.12) < 0.05
    assert abs(m1[2]["reduction_vs_raw_x"] - 326.6) < 0.5
    assert abs(m1[3]["reduction_vs_raw_x"] - 650.0) < 0.5

    m2 = res["model2_high_cardinality_tsdb_explosion"]
    assert m2[0]["active_series"] == 2000.0
    assert abs(m2[0]["estimated_ram_mib"] - 15.625) < 0.01
    assert abs(m2[2]["estimated_ram_gib"] - 762.939) < 0.1
    assert abs(m2[3]["estimated_ram_tib"] - 14.901) < 0.01

    m3 = res["model3_push_backpressure_buffer_runway"]
    assert abs(m3[0]["runway_seconds"] - 21.8) < 0.2
    assert abs(m3[2]["runway_minutes"] - 72.7) < 0.2
    assert abs(m3[3]["runway_minutes"] - 1853.9) < 1.0
    assert abs(m3[3]["runway_hours"] - 30.9) < 0.1

    m4 = res["model4_tiered_dynamic_sampling_recall_cost"]
    assert m4[1]["overall_kept_pct"] == 1.0 and m4[1]["err_5xx_recall_pct"] == 1.0
    assert m4[2]["overall_kept_pct"] == 1.39 and m4[2]["err_5xx_recall_pct"] == 100.0
    assert m4[3]["overall_kept_pct"] == 0.87 and m4[3]["err_5xx_recall_pct"] == 100.0

    m5 = res["model5_hot_warm_cold_log_storage_tco"]
    assert abs(m5[0]["annual_tco_usd"] - 3650000.0) < 10.0
    assert abs(m5[1]["annual_tco_usd"] - 608200.0) < 10.0
    assert abs(m5[2]["annual_tco_usd"] - 107380.0) < 10.0
    assert abs(m5[2]["saving_vs_all_hot_pct"] - 97.1) < 0.1
    print("SELFTEST PASS: all 5 EDGE-18 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-18 calculation models")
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
