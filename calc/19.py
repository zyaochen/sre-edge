#!/usr/bin/env python3
"""EDGE-19 arithmetic models: 95th-percentile billing cliff, cross-cloud origin egress tax, multi-CDN commit scheduling, regional unit-cost disparity, and hot/cold asset tiering ROI.

Pure Python standard library; supports `--selftest` and `--json`.
"""
from __future__ import annotations

import argparse
import json
import sys


def model1_95th_percentile_billing_cliff(
    days: int = 30,
    baseline_peak_gbps: float = 100.0,     # 常态晚高峰 95 基准 100 Gbps
    burst_gbps: float = 300.0,             # 突发大促/热更峰值 300 Gbps
    unit_usd_per_gbps_mo: float = 1500.0,  # 95 计费合同单价 $1,500 / Gbps·月
    overflow_usd_per_gb: float = 0.02,     # 溢峰按量切至备商 B 单价 $0.02/GB（十进制 GB）
) -> list[dict[str, float | str]]:
    """核算 30 天 95 计费（8,640 个 5 分钟点，削顶 5% = 432 点 = 36.0 小时）下，300 Gbps 突发持续 24h/35h/37h 与多商溢峰卸荷的月度账单悬崖。"""
    total_samples = days * 24 * 12  # 8,640
    drop_samples = int(round(total_samples * 0.05))  # 432 samples = 36.0 hours
    base_cost = baseline_peak_gbps * unit_usd_per_gbps_mo

    # 场景 4：37 小时 300 Gbps 突发，但于第 30 小时起将超出的 200 Gbps 溢峰流量切至按量 B 商（持续 7 小时，留足 6 小时削顶安全余量）
    # 200 Gbps * 7 h = 200 * 10^9 bit/s / 8 * (7 * 3600) s / 10^9 B/GB = 630,000 GB = 630 TB
    overflow_gbps = burst_gbps - baseline_peak_gbps
    overflow_hours = 7.0
    overflow_gb = (overflow_gbps / 8.0) * (overflow_hours * 3600.0)  # 630,000 GB = 630 TB
    overflow_cost = overflow_gb * overflow_usd_per_gb                # $12,600

    scenarios = [
        ("常态基线（无突发，95 峰 100 Gbps）", 0.0, 0, baseline_peak_gbps, base_cost, 0.0),
        ("300 Gbps 突发持续 24 h（288 点 <= 432 削顶）", 24.0, 288, baseline_peak_gbps, base_cost, 0.0),
        ("300 Gbps 突发持续 35 h（420 点 <= 432 削顶）", 35.0, 420, baseline_peak_gbps, base_cost, 0.0),
        ("300 Gbps 突发持续 37 h（444 点 > 432 破崖）", 37.0, 444, burst_gbps, burst_gbps * unit_usd_per_gbps_mo, 0.0),
        ("37 h 突发 + 第 30 h 起 200 Gbps 切 B 商按量卸荷", 37.0, 360, baseline_peak_gbps, base_cost, overflow_cost),
    ]
    rows: list[dict[str, float | str]] = []
    for name, hrs, primary_pts, billed_gbps, primary_usd, secondary_usd in scenarios:
        # 按实际 days 对应的 drop_samples 动态校验是否破崖
        effective_billed = burst_gbps if primary_pts > drop_samples else billed_gbps
        effective_primary = effective_billed * unit_usd_per_gbps_mo
        total_usd = effective_primary + secondary_usd
        rows.append(
            {
                "scenario": name,
                "burst_hours": hrs,
                "total_burst_samples_5m": int(hrs * 12),
                "primary_over_target_samples_5m": primary_pts,
                "drop_allowance_samples": drop_samples,
                "billed_95th_gbps": effective_billed,
                "total_monthly_usd": round(total_usd, 0),
                "delta_vs_base_usd": round(total_usd - base_cost, 0),
            }
        )
    return rows


def model2_cloud_origin_egress_tax(
    monthly_edge_delivery_tb: float = 5000.0,  # 全球 CDN 月交付 5,000 TB（5 PB）
    public_cloud_egress_per_gb: float = 0.085, # 公有云对象存储公网回源标杆 $0.085/GB
    direct_connect_per_gb: float = 0.02,       # Direct Connect / CDN Interconnect 专线回源 $0.02/GB
    shield_origin_reduction: float = 0.60,     # Origin Shield / Tiered Cache 削减 60% 重复回源
    chr_rates_pct: tuple[float, ...] = (95.0, 90.0, 80.0, 60.0),
) -> list[dict[str, float]]:
    """核算月交付 5 PB 业务在不同缓存命中率（CHR）下，公网直连回源、Origin Shield、专线对接与零出口源站（R2/同云 CF）的月度回源出口税（USD）。"""
    rows: list[dict[str, float]] = []
    for chr_pct in chr_rates_pct:
        origin_tb = monthly_edge_delivery_tb * (1.0 - chr_pct / 100.0)
        origin_gb = origin_tb * 1000.0
        pub_usd = origin_gb * public_cloud_egress_per_gb
        shield_usd = origin_gb * (1.0 - shield_origin_reduction) * public_cloud_egress_per_gb
        dc_usd = origin_gb * direct_connect_per_gb
        rows.append(
            {
                "cache_hit_ratio_pct": chr_pct,
                "raw_origin_fetch_tb": round(origin_tb, 1),
                "public_cloud_egress_usd": round(pub_usd, 0),
                "with_origin_shield_usd": round(shield_usd, 0),
                "direct_connect_usd": round(dc_usd, 0),
                "zero_egress_origin_usd": 0.0,
            }
        )
    return rows


def model3_multi_cdn_commit_blended_cost(
    total_pb: float = 10.0,           # 全球月流量 10 PB = 10,000,000 GB
    a_commit_pb: float = 6.0,         # A 商保底 6 PB，保底价 $0.008/GB，超额价 $0.015/GB
    a_commit_rate: float = 0.008,
    a_overage_rate: float = 0.015,
    b_commit_pb: float = 2.0,         # B 商保底 2 PB，保底价 $0.010/GB，超额价 $0.016/GB
    b_commit_rate: float = 0.010,
    b_overage_rate: float = 0.016,
    c_payg_rate: float = 0.012,       # C 商无保底弹性按量 $0.012/GB
) -> list[dict[str, float | str]]:
    """对比 10 PB 月流量在三家多 CDN（含保底承诺与超额罚价）下的三种流量分配策略月成本与沉没浪费（USD）。"""
    def calc_vendor(used_pb: float, commit_pb: float, c_rate: float, o_rate: float) -> tuple[float, float]:
        # 保底部分无论是否用满均须全额付费
        commit_cost = commit_pb * 1e6 * c_rate
        over_pb = max(0.0, used_pb - commit_pb)
        over_cost = over_pb * 1e6 * o_rate
        unused_waste = max(0.0, commit_pb - used_pb) * 1e6 * c_rate
        return commit_cost + over_cost, unused_waste

    allocations = [
        ("失衡调度（只看性能：A 9 PB / B 1 PB / C 0 PB）", 9.0, 1.0, 0.0),
        ("朴素均分（静态权重：A 5 PB / B 5 PB / C 0 PB）", 5.0, 5.0, 0.0),
        ("成本水位调度（精准填保底：A 6 PB / B 2 PB / C 2 PB）", 6.0, 2.0, 2.0),
    ]
    rows: list[dict[str, float | str]] = []
    optimal_cost = 0.0
    for name, a_pb, b_pb, c_pb in allocations:
        assert abs(a_pb + b_pb + c_pb - total_pb) < 1e-6
        ca, wa = calc_vendor(a_pb, a_commit_pb, a_commit_rate, a_overage_rate)
        cb, wb = calc_vendor(b_pb, b_commit_pb, b_commit_rate, b_overage_rate)
        cc = c_pb * 1e6 * c_payg_rate
        tot = ca + cb + cc
        if "成本水位" in name:
            optimal_cost = tot
        rows.append(
            {
                "strategy": name,
                "monthly_total_usd": round(tot, 0),
                "blended_usd_per_gb": round(tot / (total_pb * 1e6), 5),
                "unused_commit_waste_usd": round(wa + wb, 0),
            }
        )
    for r in rows:
        r["excess_vs_optimal_usd"] = round(float(r["monthly_total_usd"]) - optimal_cost, 0)
    return rows


def model4_regional_unit_cost_disparity(
    total_pb: float = 10.0,  # 10 PB 月度全球交付流量
) -> list[dict[str, float | str]]:
    """核算全球四大区域 CDN 出口单价鸿沟（北美/西欧 $0.008/GB 至新兴市场 $0.065/GB）下的流量占比与成本占比严重倒挂。"""
    regions = [
        ("北美与西欧（成熟 IXP 互联）", 0.60, 0.008),
        ("亚太 Tier-1（日/新/澳）", 0.20, 0.025),
        ("拉美与中东（高海缆转接费）", 0.12, 0.045),
        ("东南亚/南亚/非洲新兴市场", 0.08, 0.065),
    ]
    base_rate = regions[0][2]
    total_cost = sum(total_pb * 1e6 * share * rate for _, share, rate in regions)
    rows: list[dict[str, float | str]] = []
    for name, share, rate in regions:
        pb = total_pb * share
        cost = pb * 1e6 * rate
        rows.append(
            {
                "region": name,
                "traffic_share_pct": round(share * 100.0, 1),
                "unit_usd_per_gb": rate,
                "price_ratio_vs_na_eu_x": round(rate / base_rate, 1),
                "monthly_cost_usd": round(cost, 0),
                "cost_share_pct": round(cost / total_cost * 100.0, 1),
            }
        )
    return rows


def model5_hot_cold_asset_tiering_roi(
    total_library_tb: float = 500.0,       # 500 TB 多媒体/大文件资产库
    monthly_delivery_tb: float = 5000.0,   # 月交付 5,000 TB
    std_storage_usd_per_tb: float = 23.0,  # 标准热存储 $0.023/GB·月
    ia_storage_usd_per_tb: float = 12.5,   # 低频温存储 $0.0125/GB·月
    r2_storage_usd_per_tb: float = 15.0,   # 零出口对象存储（如 R2 $0.015/GB·月）
    cloud_egress_usd_per_tb: float = 85.0, # 公网回源 $0.085/GB = $85/TB
) -> list[dict[str, float | str]]:
    """对比 500 TB 资产库（5% 热 25 TB 占 80% 流量 / 15% 温 75 TB 占 15% / 80% 冷 400 TB 占 5%）在无分层 vs 热冷分层 + 零出口冷仓下的月度总成本。"""
    # 方案 1：全部放标准热云盘 + 冷资产涌入污染边缘热盘（整体 CHR 被拖低至 78%，回源 22% = 1,100 TB）
    s1_stor = total_library_tb * std_storage_usd_per_tb
    s1_egr = monthly_delivery_tb * 0.22 * cloud_egress_usd_per_tb

    # 方案 2：热 25 TB 放标准云盘 + 温冷 475 TB（温 75 TB + 冷 400 TB）放低频 IA 云盘 + 边缘防冷污染准入（2-Hit 准入使整体 CHR 提至 92%，回源降至 400 TB）
    # 注：未含 S3 Standard-IA $0.01/GB 数据取回费；若计入则方案 2 成本更高，进一步凸显方案 3 零出口冷仓 ROI
    s2_stor = 25.0 * std_storage_usd_per_tb + 475.0 * ia_storage_usd_per_tb  # $6,512.50（round-half-to-even 展示为 $6,512）
    s2_egr = monthly_delivery_tb * 0.08 * cloud_egress_usd_per_tb

    # 方案 3：热 25 TB 放同云热仓（Origin Shield 护源 CHR 96%）+ 475 TB 温冷长尾迁至零出口对象存储（R2/B2，$0 回源税）
    # 仅 25 TB 热资产 4% 回源经 Origin Shield（设热区 4,000 TB 交付中 4% 回源 = 160 TB，Shield 再减 60% = 64 TB）+ 温冷 1,000 TB 回源 $0
    s3_stor = 25.0 * std_storage_usd_per_tb + 475.0 * r2_storage_usd_per_tb
    s3_egr = (4000.0 * 0.04 * 0.40) * cloud_egress_usd_per_tb  # 64 TB * $85 = $5,440

    plans = [
        ("无分层标准云仓 + 边缘无准入（CHR 78%）", s1_stor, s1_egr),
        ("热冷分层云仓 + 边缘 2-Hit 防污染准入（CHR 92%）", s2_stor, s2_egr),
        ("热仓护源 + 温冷长尾迁零出口存储（$0 冷回源税）", s3_stor, s3_egr),
    ]
    base_total = s1_stor + s1_egr
    rows: list[dict[str, float | str]] = []
    for name, st, eg in plans:
        tot = st + eg
        rows.append(
            {
                "architecture": name,
                "monthly_storage_usd": round(st, 0),
                "monthly_origin_egress_usd": round(eg, 0),
                "monthly_total_usd": round(tot, 0),
                "saving_vs_naive_pct": round((1.0 - tot / base_total) * 100.0, 1),
            }
        )
    return rows


def run_all() -> dict[str, object]:
    return {
        "model1_95th_percentile_billing_cliff": model1_95th_percentile_billing_cliff(),
        "model2_cloud_origin_egress_tax": model2_cloud_origin_egress_tax(),
        "model3_multi_cdn_commit_blended_cost": model3_multi_cdn_commit_blended_cost(),
        "model4_regional_unit_cost_disparity": model4_regional_unit_cost_disparity(),
        "model5_hot_cold_asset_tiering_roi": model5_hot_cold_asset_tiering_roi(),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_95th_percentile_billing_cliff"]
    assert m1[2]["total_monthly_usd"] == 150000.0
    assert m1[3]["total_monthly_usd"] == 450000.0
    assert m1[4]["total_monthly_usd"] == 162600.0

    m2 = res["model2_cloud_origin_egress_tax"]
    assert m2[2]["public_cloud_egress_usd"] == 85000.0
    assert m2[3]["public_cloud_egress_usd"] == 170000.0
    assert m2[3]["with_origin_shield_usd"] == 68000.0

    m3 = res["model3_multi_cdn_commit_blended_cost"]
    assert m3[0]["monthly_total_usd"] == 113000.0
    assert m3[1]["monthly_total_usd"] == 116000.0
    assert m3[2]["monthly_total_usd"] == 92000.0

    m4 = res["model4_regional_unit_cost_disparity"]
    assert m4[3]["price_ratio_vs_na_eu_x"] == 8.1
    assert abs(m4[2]["cost_share_pct"] + m4[3]["cost_share_pct"] - 52.0) < 0.3

    m5 = res["model5_hot_cold_asset_tiering_roi"]
    assert m5[0]["monthly_total_usd"] == 105000.0
    assert m5[2]["monthly_total_usd"] == 13140.0
    assert abs(m5[2]["saving_vs_naive_pct"] - 87.5) < 0.2
    print("SELFTEST PASS: all 5 EDGE-19 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-19 calculation models")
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
