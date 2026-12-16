#!/usr/bin/env python3
"""EDGE-17 arithmetic models: RUM survivorship bias, regional Simpson's masking, LCP 4-part attribution, synthetic vs last-mile gap, and RUM sampling CI precision.

Pure Python standard library; supports `--selftest` and `--json`.
"""
from __future__ import annotations

import argparse
import json
import math
import sys


def model1_rum_survivorship_bias(
    blind_failure_ratio: float = 0.80,  # 80% 失败死在 DNS/TCP/TLS/白屏，页面 JS RUM 从未执行
    true_error_rates_pct: tuple[float, ...] = (1.0, 2.0, 5.0, 10.0, 20.0),
) -> list[dict[str, float]]:
    """核算页面内 JS RUM 幸存者偏差：当 80% 失败死在脚本加载之前时，表观错误率 f_rum = f*(1-b)/(1-f*b) 严重低估真实故障。"""
    rows: list[dict[str, float]] = []
    for f_pct in true_error_rates_pct:
        f = f_pct / 100.0
        # 成功请求全部存活 (1 - f)，失败请求中仅 f*(1 - b) 能执行 JS 上报
        rum_f = (f * (1.0 - blind_failure_ratio)) / (1.0 - f * blind_failure_ratio)
        rows.append(
            {
                "true_error_rate_pct": f_pct,
                "js_rum_observed_pct": round(rum_f * 100.0, 2),
                "nel_plus_edge_observed_pct": f_pct,
                "underreport_factor_x": round(f / rum_f, 2),
            }
        )
    return rows


def model2_regional_simpson_weighting(
    base_global_err_pct: float = 0.02,   # 正常区基线错误率 0.02%（99.98% 可用性）
    region_outage_err_pct: float = 15.0, # 故障地区真实错误率 15.0%（严重业务中断）
    region_shares_pct: tuple[float, ...] = (1.0, 3.0, 5.0, 15.0),
) -> list[dict[str, float]]:
    """对比单地区 15% 严重中断在不同流量占比下，被全球混合大盘平均稀释后的表观错误率（假绿盲区）。"""
    rows: list[dict[str, float]] = []
    for share in region_shares_pct:
        w = share / 100.0
        global_err = (1.0 - w) * base_global_err_pct + w * region_outage_err_pct
        global_avail = 100.0 - global_err
        rows.append(
            {
                "affected_region_share_pct": share,
                "region_error_rate_pct": region_outage_err_pct,
                "global_blended_error_pct": round(global_err, 3),
                "global_blended_avail_pct": round(global_avail, 3),
            }
        )
    return rows


def model3_lcp_four_subparts_attribution() -> list[dict[str, float | str]]:
    """依据 web.dev LCP 四段拆解（TTFB / Resource Load Delay / Load Duration / Element Render Delay），对比三类线上瓶颈站点。"""
    profiles = [
        ("健康边缘达标站点", 550.0, 180.0, 820.0, 200.0),
        ("边缘缓存穿透站点（源站拖垮）", 1950.0, 220.0, 850.0, 230.0),
        ("前端主线程阻塞站点（JS 拖垮）", 350.0, 1200.0, 600.0, 1450.0),
    ]
    rows: list[dict[str, float | str]] = []
    for name, ttfb, delay, dur, render in profiles:
        total = ttfb + delay + dur + render
        rows.append(
            {
                "profile": name,
                "ttfb_ms": ttfb,
                "load_delay_ms": delay,
                "load_duration_ms": dur,
                "render_delay_ms": render,
                "total_lcp_ms": total,
                "ttfb_share_pct": round(ttfb / total * 100.0, 1),
                "client_block_share_pct": round((delay + render) / total * 100.0, 1),
            }
        )
    return rows


def model4_synthetic_probe_blind_spot() -> list[dict[str, float | str]]:
    """对比数据中心专线拨测、住宅宽带拨测与真实移动 RUM 在同一全球站点下的 TTFB P75 与 P95 尾延迟落差（示意基线）。"""
    rows_raw = [
        ("骨干机房云主机拨测（BGP 专线）", 65.0, 120.0),
        ("商业住宅宽带拨测（Last-Mile）", 240.0, 480.0),
        ("成熟市场 4G/5G 真机 RUM", 520.0, 1280.0),
        ("新兴市场弱网拥塞真机 RUM", 1380.0, 3450.0),
    ]
    base_p75 = rows_raw[0][1]
    rows: list[dict[str, float | str]] = []
    for name, p75, p95 in rows_raw:
        rows.append(
            {
                "vantage_point": name,
                "ttfb_p75_ms": p75,
                "ttfb_p95_ms": p95,
                "p75_ratio_vs_dc_probe_x": round(p75 / base_p75, 1),
            }
        )
    return rows


def model5_rum_sampling_ci_precision(
    hourly_slice_views: int = 100_000,
    true_err_rate: float = 0.01,        # 区域基线错误率 1.0%
    outage_err_rate: float = 0.05,      # 区域故障错误率 5.0%
    beacon_bytes: int = 1536,           # 1.5 KiB / beacon
    sampling_rates_pct: tuple[float, ...] = (100.0, 10.0, 1.0, 0.1),
) -> list[dict[str, float]]:
    """核算区域切片（10 万 PV/小时）在不同均匀采样率下，1% 基线与 5% 故障错误率的 95% 置信区间半宽（±%）与单日上报流量（GiB）。"""
    z = 1.959964
    rows: list[dict[str, float]] = []
    for sr in sampling_rates_pct:
        n = hourly_slice_views * (sr / 100.0)
        half_width_1pct = z * math.sqrt(true_err_rate * (1.0 - true_err_rate) / n) * 100.0
        half_width_5pct = z * math.sqrt(outage_err_rate * (1.0 - outage_err_rate) / n) * 100.0
        daily_gib = (n * 24.0 * beacon_bytes) / (1024.0 ** 3)
        rows.append(
            {
                "sampling_rate_pct": sr,
                "hourly_samples": round(n, 0),
                "ci95_half_width_pct": round(half_width_1pct, 2),
                "ci95_half_width_5pct_err": round(half_width_5pct, 2),
                "daily_slice_traffic_gib": round(daily_gib, 3),
            }
        )
    return rows


def run_all() -> dict[str, object]:
    return {
        "model1_rum_survivorship_bias": model1_rum_survivorship_bias(),
        "model2_regional_simpson_weighting": model2_regional_simpson_weighting(),
        "model3_lcp_four_subparts_attribution": model3_lcp_four_subparts_attribution(),
        "model4_synthetic_probe_blind_spot": model4_synthetic_probe_blind_spot(),
        "model5_rum_sampling_ci_precision": model5_rum_sampling_ci_precision(),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_rum_survivorship_bias"]
    assert m1[2]["js_rum_observed_pct"] == 1.04 and m1[3]["js_rum_observed_pct"] == 2.17
    assert m1[4]["js_rum_observed_pct"] == 4.76

    m2 = res["model2_regional_simpson_weighting"]
    assert abs(m2[1]["global_blended_error_pct"] - 0.469) < 0.005
    assert abs(m2[1]["global_blended_avail_pct"] - 99.531) < 0.005

    m3 = res["model3_lcp_four_subparts_attribution"]
    assert m3[0]["total_lcp_ms"] == 1750.0 and m3[1]["ttfb_share_pct"] == 60.0
    assert m3[2]["client_block_share_pct"] == 73.6

    m4 = res["model4_synthetic_probe_blind_spot"]
    assert m4[2]["p75_ratio_vs_dc_probe_x"] == 8.0 and m4[3]["p75_ratio_vs_dc_probe_x"] == 21.2

    m5 = res["model5_rum_sampling_ci_precision"]
    assert abs(m5[0]["ci95_half_width_pct"] - 0.06) < 0.01
    assert abs(m5[1]["ci95_half_width_pct"] - 0.20) < 0.01
    assert abs(m5[3]["ci95_half_width_pct"] - 1.95) < 0.02
    print("SELFTEST PASS: all 5 EDGE-17 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-17 calculation models")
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
