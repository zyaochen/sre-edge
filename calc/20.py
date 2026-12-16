#!/usr/bin/env python3
"""EDGE-20 calculation models: Global edge chaos engineering & full-network evacuation drills.

All 5 models use pure Python stdlib and match the tables/figures in book/20-edge-chaos-pop-evacuation-drill.md.
"""
from __future__ import annotations

import argparse
import json
import sys


def model1_pop_evacuation_cascade_headroom(
    baseline_utilizations_pct: tuple[float, ...] = (55.0, 65.0, 75.0, 85.0),
    uniform_neighbors: int = 3,
    hotspot_spillover_share: float = 0.60,
) -> list[dict[str, float | str]]:
    """核算单 POP 摘除或黑洞后，均匀 3 邻近吸收 vs BGP 拓扑不均（最近邻吃 60% 溢出）下的存活 POP 负载率。"""
    rows: list[dict[str, float | str]] = []
    for u in baseline_utilizations_pct:
        u_uniform = u * (1.0 + 1.0 / uniform_neighbors)
        u_hotspot = u * (1.0 + hotspot_spillover_share)
        status = (
            "安全（静态稳定）"
            if u_hotspot <= 90.0
            else ("热点 POP 过载（触发级联风险）" if u_uniform <= 95.0 else "多米诺级联雪崩")
        )
        rows.append(
            {
                "baseline_util_pct": u,
                "uniform_3_neighbors_util_pct": round(u_uniform, 1),
                "hotspot_60pct_spill_util_pct": round(u_hotspot, 1),
                "cascade_risk": status,
            }
        )
    return rows


def model2_multi_cdn_failover_ttl_drain(
    ttls_sec: tuple[int, ...] = (30, 60, 300, 3600),
    rogue_resolver_share: float = 0.05,
    rogue_min_ttl_sec: int = 300,
) -> list[dict[str, float | int]]:
    """核算主 CDN 故障一键切换权威 DNS 后，不同 TTL（叠加 5% 强缓存 300s 违规解析器）的残余黑洞流量与等效中断分钟数。"""
    def residual_pct(ttl: int, t: int) -> float:
        compliant = max(0.0, 1.0 - t / float(ttl))
        rogue_ttl = max(ttl, rogue_min_ttl_sec)
        rogue = max(0.0, 1.0 - t / float(rogue_ttl))
        return ((1.0 - rogue_resolver_share) * compliant + rogue_resolver_share * rogue) * 100.0

    rows: list[dict[str, float | int]] = []
    for ttl in ttls_sec:
        rogue_ttl = max(ttl, rogue_min_ttl_sec)
        # 线性衰减面积积分 = 0.5 * TTL（秒）
        eff_outage_sec = 0.5 * ((1.0 - rogue_resolver_share) * ttl + rogue_resolver_share * rogue_ttl)
        rows.append(
            {
                "dns_ttl_sec": ttl,
                "residual_at_60s_pct": round(residual_pct(ttl, 60), 1),
                "residual_at_180s_pct": round(residual_pct(ttl, 180), 1),
                "residual_at_300s_pct": round(residual_pct(ttl, 300), 1),
                "residual_at_600s_pct": round(residual_pct(ttl, 600), 1),
                "effective_outage_sec": round(eff_outage_sec, 2),
                "effective_outage_min": round(eff_outage_sec / 60.0, 2),
            }
        )
    return rows


def model3_cold_cache_origin_tsunami(
    edge_total_qps: int = 1_000_000,
    steady_chr: float = 0.98,
    origin_capacity_qps: int = 60_000,
    coalescing_reduction: float = 0.80,
    shield_reduction: float = 0.60,
    prewarm_hot_coverage: float = 0.55,
) -> list[dict[str, float | int | str]]:
    """核算 100 万 QPS（稳态 98% CHR = 2 万回源，源站极限 6 万 QPS）全冷缓存逃逸/恢复时的回源海啸倍率与压降效果。"""
    steady_origin = edge_total_qps * (1.0 - steady_chr)  # 20,000 QPS
    s1_raw = float(edge_total_qps)  # 1,000,000 QPS
    s2_coal = edge_total_qps * (1.0 - coalescing_reduction)  # 200,000 QPS
    s3_coal_shield = s2_coal * (1.0 - shield_reduction)  # 80,000 QPS
    # 独立因子静态估算：Top-10k 热键预热（覆盖 55% 流量）+ 请求折叠 + Origin Shield -> 45% 剩余经折叠与 Shield 压至 36,000 QPS
    # 注：实际工程配合 10%->30%->60%->100% 阶梯切流分批放量，进一步摊平峰值并抵消冷尾折叠率低于头部的折损
    s4_prewarm_full = edge_total_qps * (1.0 - prewarm_hot_coverage) * (1.0 - coalescing_reduction) * (1.0 - shield_reduction)

    plans = [
        ("常态基线（98% CHR 热缓存）", steady_origin),
        ("全冷缓存裸切（无折叠/无 Shield/无预热）", s1_raw),
        ("全冷切流 + 仅开边缘请求折叠（削 80%）", s2_coal),
        ("全冷切流 + 请求折叠 + Origin Shield（再削 60%）", s3_coal_shield),
        ("Top-10k 预热（55%）+ 折叠 + Shield（静态估算）", s4_prewarm_full),
    ]
    rows: list[dict[str, float | int | str]] = []
    for name, qps in plans:
        mult_steady = qps / steady_origin
        util_pct = qps / origin_capacity_qps * 100.0
        rows.append(
            {
                "scenario": name,
                "origin_qps": int(round(qps)),
                "multiple_vs_steady_x": round(mult_steady, 1),
                "origin_capacity_util_pct": round(util_pct, 1),
                "survives_origin": "存活" if qps <= origin_capacity_qps else "源站击穿",
            }
        )
    return rows


def model4_origin_outage_stale_survival(
    static_cacheable_pct: float = 70.0,
    edge_degradable_pct: float = 20.0,
    strong_write_pct: float = 10.0,
    base_max_age_min: float = 10.0,
) -> list[dict[str, float | str]]:
    """核算中心源站 100% 断连下，不同 stale-if-error 窗口与边缘降级快照在 5/30/120/360 分钟后的业务可用存活率。"""
    assert abs(static_cacheable_pct + edge_degradable_pct + strong_write_pct - 100.0) < 1e-6

    def stale_surviving_ratio(t_min: float, stale_window_min: float) -> float:
        """对象剩余 max-age 均匀分布于 [0, base_max_age_min]，超过 stale_window_min 后按 RFC 5861 在 [stale, stale+max_age] 线性衰减。"""
        if t_min <= stale_window_min:
            return 1.0
        if t_min >= stale_window_min + base_max_age_min:
            return 0.0
        return (stale_window_min + base_max_age_min - t_min) / base_max_age_min

    def alive_no_stale(t_min: float) -> float:
        return round(static_cacheable_pct * stale_surviving_ratio(t_min, 0.0), 1)

    def alive_stale_1h(t_min: float) -> float:
        return round(static_cacheable_pct * stale_surviving_ratio(t_min, 60.0), 1)

    def alive_stale_24h_only(t_min: float) -> float:
        return round(static_cacheable_pct * stale_surviving_ratio(t_min, 1440.0), 1)

    def alive_stale_24h_plus_degrade(t_min: float) -> float:
        return round(static_cacheable_pct * stale_surviving_ratio(t_min, 1440.0) + edge_degradable_pct, 1)

    configs = [
        ("无 stale-if-error + 无边缘降级", alive_no_stale),
        ("仅 stale-if-error=3600（1 小时）", alive_stale_1h),
        ("仅 stale-if-error=86400（24 小时）", alive_stale_24h_only),
        ("stale-if-error=86400 + 边缘 KV 降级快照（20%）", alive_stale_24h_plus_degrade),
    ]
    rows: list[dict[str, float | str]] = []
    for name, fn in configs:
        rows.append(
            {
                "defense_tier": name,
                "alive_at_5m_pct": fn(5.0),
                "alive_at_30m_pct": fn(30.0),
                "alive_at_120m_pct": fn(120.0),
                "alive_at_360m_pct": fn(360.0),
            }
        )
    return rows


def model5_chaos_drill_blast_radius_budget(
    slo_pct: float = 99.95,
    days: int = 30,
) -> list[dict[str, float | str]]:
    """核算不同爆炸半径与自动止损策略下，单次混沌演练消耗的真实用户全球等效中断分钟数及 99.95% 月度错误预算占比。"""
    monthly_budget_min = days * 24.0 * 60.0 * (1.0 - slo_pct / 100.0)  # 21.60 min
    drills = [
        # (名称, 受影响真实用户流量%, 持续/止损前分钟, 切片故障率%)
        ("反模式：全网 100% 裸注故障 15 min（无自动止损）", 100.0, 15.0, 100.0),
        ("高风险：单大区 15% 流量故障演练 20 min（50% 报错）", 15.0, 20.0, 50.0),
        ("推荐：单 POP 金丝雀 2% 流量 + 30 s 自动熔断（20% 报错 0.5 min 止损）", 2.0, 0.5, 20.0),
        ("零伤：纯影子/合成染色流量 0.5% 演练 30 min（隔离真实用户）", 0.0, 30.0, 100.0),
    ]
    rows: list[dict[str, float | str]] = []
    for name, user_share_pct, dur_min, err_pct in drills:
        burn_min = dur_min * (user_share_pct / 100.0) * (err_pct / 100.0)
        budget_share_pct = burn_min / monthly_budget_min * 100.0
        rows.append(
            {
                "drill_pattern": name,
                "affected_real_user_share_pct": user_share_pct,
                "duration_min": dur_min,
                "slice_error_pct": err_pct,
                "equiv_global_outage_min": round(burn_min, 3),
                "monthly_budget_consumed_pct": round(budget_share_pct, 2),
            }
        )
    return rows


def run_all() -> dict[str, object]:
    return {
        "model1_pop_evacuation_cascade_headroom": model1_pop_evacuation_cascade_headroom(),
        "model2_multi_cdn_failover_ttl_drain": model2_multi_cdn_failover_ttl_drain(),
        "model3_cold_cache_origin_tsunami": model3_cold_cache_origin_tsunami(),
        "model4_origin_outage_stale_survival": model4_origin_outage_stale_survival(),
        "model5_chaos_drill_blast_radius_budget": model5_chaos_drill_blast_radius_budget(),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_pop_evacuation_cascade_headroom"]
    assert m1[0]["hotspot_60pct_spill_util_pct"] == 88.0
    assert m1[1]["hotspot_60pct_spill_util_pct"] == 104.0
    assert m1[3]["uniform_3_neighbors_util_pct"] == 113.3

    m2 = res["model2_multi_cdn_failover_ttl_drain"]
    assert m2[0]["effective_outage_min"] == 0.36
    assert m2[0]["effective_outage_sec"] == 21.75
    assert m2[1]["effective_outage_min"] == 0.6
    assert m2[2]["residual_at_60s_pct"] == 80.0
    assert m2[3]["residual_at_600s_pct"] == 83.3
    assert m2[3]["effective_outage_min"] == 30.0

    m3 = res["model3_cold_cache_origin_tsunami"]
    assert m3[1]["origin_qps"] == 1_000_000
    assert m3[1]["multiple_vs_steady_x"] == 50.0
    assert m3[4]["origin_qps"] == 36_000
    assert m3[4]["survives_origin"] == "存活"

    m4 = res["model4_origin_outage_stale_survival"]
    assert m4[0]["alive_at_5m_pct"] == 35.0
    assert m4[0]["alive_at_30m_pct"] == 0.0
    assert m4[3]["alive_at_360m_pct"] == 90.0

    m5 = res["model5_chaos_drill_blast_radius_budget"]
    assert m5[0]["equiv_global_outage_min"] == 15.0
    assert m5[0]["monthly_budget_consumed_pct"] == 69.44
    assert m5[2]["equiv_global_outage_min"] == 0.002
    assert m5[2]["monthly_budget_consumed_pct"] == 0.01
    assert m5[3]["equiv_global_outage_min"] == 0.0
    assert m5[3]["monthly_budget_consumed_pct"] == 0.0
    print("SELFTEST PASS: all 5 EDGE-20 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-20 calculation models")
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
