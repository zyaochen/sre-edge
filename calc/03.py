#!/usr/bin/env python3
"""EDGE-03 多 CDN 融合与实时切换：五组工程算例复算脚本（纯标准库）。

覆盖模型：
1. 多商并联可用性与共模故障上限（单商 vs 双商 vs 共享源站/单 DNS 控制面共模约束）
2. 切流冷缓存回源浪涌（100% 瞬切 vs 四阶段阶梯放量 10%->30%->60%->100%）
3. 多商闭环权重震荡仿真（无滞回全量切流极限环震荡 vs 滞回+冷却期+限步长稳定收敛）
4. 跨商切换端到端 RTO 分解（DNS 权威调度 vs HTTP 302/Manifest 调度 vs 端侧多域兜底）
5. 多商保底带宽与故障突发溢出成本权衡（单商 100/0 vs 主备 80/20 vs 双活 50/50）
"""

from __future__ import annotations

import math
import sys


def model1_availability_common_mode() -> dict[str, dict[str, float]]:
    """计算单商、双商理想并联与引入共享源站/单 DNS 控制面共模故障后的年度可用性与停机分钟数。

    公式：
    - 独立双商 CDN 层并联不可用度：U_cdn_2 = U_a * U_b
    - 引入共模依赖（源站 U_origin、共享 DNS 控制面 U_dns、跨商配置漂移/共模触发 U_cfg）：
      A_total = (1 - U_cdn_eff) * (1 - U_origin) * (1 - U_dns) * (1 - U_cfg)
    """
    from decimal import Decimal, ROUND_HALF_UP

    minutes_per_year = Decimal("525600")  # 365 * 24 * 60 min
    u_cdn_a = Decimal("0.0005")  # 99.95% -> 262.8 min/yr
    u_cdn_b = Decimal("0.0005")
    u_origin = Decimal("0.0001")  # 99.99% -> 52.56 min/yr
    u_dns_single = Decimal("0.0001")  # 单权威 DNS 99.99%
    u_dns_dual = u_dns_single * u_dns_single  # 双权威 DNS 并联
    u_cfg_common = Decimal("0.00005")  # 同源配置/证书同时下发共模失误 26.28 min/yr
    one = Decimal("1")

    cases = {
        "single_cdn": (one - u_cdn_a) * (one - u_origin) * (one - u_dns_single),
        "dual_cdn_ideal_no_common": one - (u_cdn_a * u_cdn_b),
        "dual_cdn_shared_origin_single_dns": (
            (one - u_cdn_a * u_cdn_b)
            * (one - u_origin)
            * (one - u_dns_single)
            * (one - u_cfg_common)
        ),
        "dual_cdn_dual_dns_isolated_cfg": (
            (one - u_cdn_a * u_cdn_b) * (one - u_origin) * (one - u_dns_dual)
        ),
    }
    out: dict[str, dict[str, float]] = {}
    for k, avail in cases.items():
        down_min = (one - avail) * minutes_per_year
        out[k] = {
            "availability_pct": float(
                (avail * Decimal("100")).quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP)
            ),
            "downtime_min_per_year": float(
                down_min.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            ),
        }
    return out


def model2_cold_cache_origin_surge(
    total_qps: float = 200_000.0,
    warm_chr: float = 0.95,
    cold_chr_init: float = 0.15,
    warmup_tau_s: float = 180.0,
    origin_capacity_qps: float = 35_000.0,
) -> dict[str, object]:
    """仿真主 CDN 故障后 100% 瞬切 vs 阶梯放量对源站回源 QPS 的冲击曲线。

    假设备用 CDN 缓存随累积流入请求量呈指数预热：
      CHR(t) = warm_chr - (warm_chr - cold_chr_init) * exp(-cum_req(t) / (total_qps * warmup_tau_s))
    稳态回源 QPS = total_qps * (1 - warm_chr) = 10,000 QPS；
    源站安全上限 = 35,000 QPS（3.5x 稳态余量）。
    """
    steady_origin_qps = total_qps * (1.0 - warm_chr)
    warmup_workset_req = total_qps * warmup_tau_s  # 36,000,000 req 工作集常数

    # 场景 A：100% 瞬切（无 Origin Shield 与未预热）
    instant_peak_qps = total_qps * (1.0 - cold_chr_init)
    instant_amp = instant_peak_qps / steady_origin_qps

    # 场景 B：四阶段阶梯放量（10% -> 30% -> 60% -> 100%，每阶段 180s，按 1s 步长积分）
    # 备用侧已承担 10% 温热基线流量时，先按 10% 冷启动预热，再逐级加权
    stages = [(0.10, 180), (0.30, 180), (0.60, 180), (1.00, 180)]
    cum_req = 0.0
    staged_peak = 0.0
    stage_peaks: list[dict[str, float]] = []
    for share, dur_s in stages:
        s_peak = 0.0
        for _ in range(dur_s):
            chr_now = warm_chr - (warm_chr - cold_chr_init) * math.exp(
                -cum_req / warmup_workset_req
            )
            qps_b = total_qps * share
            origin_b = qps_b * (1.0 - chr_now)
            if origin_b > s_peak:
                s_peak = origin_b
            if origin_b > staged_peak:
                staged_peak = origin_b
            cum_req += qps_b
        stage_peaks.append(
            {
                "share_pct": share * 100.0,
                "peak_origin_qps": round(s_peak, 1),
                "chr_end_pct": round(
                    (
                        warm_chr
                        - (warm_chr - cold_chr_init)
                        * math.exp(-cum_req / warmup_workset_req)
                    )
                    * 100.0,
                    2,
                ),
            }
        )

    # 场景 C：双活预热 20% 基线（备用侧已有 0.88 温热命中率）后瞬切 100%
    warm_standby_chr = 0.88
    warm_standby_peak = total_qps * (1.0 - warm_standby_chr)

    return {
        "steady_origin_qps": round(steady_origin_qps, 1),
        "origin_capacity_qps": origin_capacity_qps,
        "instant_peak_qps": round(instant_peak_qps, 1),
        "instant_amp_vs_steady": round(instant_amp, 2),
        "instant_overload_ratio": round(instant_peak_qps / origin_capacity_qps, 2),
        "staged_peak_qps": round(staged_peak, 1),
        "staged_amp_vs_steady": round(staged_peak / steady_origin_qps, 2),
        "staged_peaks": stage_peaks,
        "warm_standby_peak_qps": round(warm_standby_peak, 1),
        "warm_standby_amp_vs_steady": round(warm_standby_peak / steady_origin_qps, 2),
    }


def model3_weight_oscillation_loop(steps: int = 24) -> dict[str, object]:
    """仿真延迟反馈下的多商权重闭环：无滞回激进切流 vs 滞回+冷却+限步长。

    负载-延迟耦合模型（两家 CDN，单商临界满载权重 W_crit = 0.65，超过后 P95 排队陡升）：
      P95(w) = 45 + 15 * w + 180 * max(0, w - 0.65)^2 * 10   (ms)
    控制周期 Δt = 30s，感知延迟 1 个周期（读到上一周期 t-1 的 P95）。
    - 激进策略：若另一商更慢或本商高过 10ms，直接将 90% 流量切向另一商（w -> 0.90/0.10）
    - 阻尼策略：滞回死区 ΔP95 > 20ms，单步最大步长 0.10，切换后冷却 2 周期（60s）。
    """

    def p95_ms(w: float, degraded: bool = False) -> float:
        base = 45.0 + 15.0 * w
        queue = 1800.0 * (max(0.0, w - 0.65) ** 2)
        extra = 85.0 if degraded else 0.0
        return base + queue + extra

    # 激进无滞回策略：从 t=0 开始，CDN-A 在 t=2..3 有 60s 短暂劣化触发切换
    w_a_agg = [0.50]
    p95_a_agg = [p95_ms(0.50)]
    p95_b_agg = [p95_ms(0.50)]
    flips_agg = 0
    for t in range(1, steps):
        deg_a = t in (2, 3)
        obs_a = p95_a_agg[-1]
        obs_b = p95_b_agg[-1]
        prev_w = w_a_agg[-1]
        if obs_a - obs_b > 10.0:
            new_w = 0.10
        elif obs_b - obs_a > 10.0:
            new_w = 0.90
        else:
            new_w = prev_w
        if abs(new_w - prev_w) > 0.2:
            flips_agg += 1
        w_a_agg.append(new_w)
        p95_a_agg.append(p95_ms(new_w, degraded=deg_a))
        p95_b_agg.append(p95_ms(1.0 - new_w, degraded=False))

    # 阻尼稳态策略：滞回 20ms + 步长 0.10 + 冷却 2 周期
    w_a_damp = [0.50]
    p95_a_damp = [p95_ms(0.50)]
    p95_b_damp = [p95_ms(0.50)]
    cooldown = 0
    flips_damp = 0
    for t in range(1, steps):
        deg_a = t in (2, 3)
        obs_a = p95_a_damp[-1]
        obs_b = p95_b_damp[-1]
        prev_w = w_a_damp[-1]
        new_w = prev_w
        if cooldown > 0:
            cooldown -= 1
        else:
            if obs_a - obs_b > 20.0:
                new_w = max(0.10, round(prev_w - 0.10, 2))
                cooldown = 2
                flips_damp += 1
            elif obs_b - obs_a > 20.0:
                new_w = min(0.90, round(prev_w + 0.10, 2))
                cooldown = 2
                flips_damp += 1
        w_a_damp.append(new_w)
        p95_a_damp.append(p95_ms(new_w, degraded=deg_a))
        p95_b_damp.append(p95_ms(1.0 - new_w, degraded=False))

    return {
        "aggressive_flips": flips_agg,
        "aggressive_peak_p95_ms": round(max(max(p95_a_agg), max(p95_b_agg)), 1),
        "aggressive_w_a_series": [round(x, 2) for x in w_a_agg[:12]],
        "damped_flips": flips_damp,
        "damped_peak_p95_ms": round(max(max(p95_a_damp), max(p95_b_damp)), 1),
        "damped_final_w_a": w_a_damp[-1],
        "damped_w_a_series": [round(x, 2) for x in w_a_damp[:12]],
    }


def model4_failover_rto_breakdown() -> dict[str, dict[str, float]]:
    """对比三种多 CDN 切换路径的端到端 P95 流量收敛 RTO（单位：秒）。

    组成：t_detect（探测确认）+ t_decide（防抖/审批）+ t_prop（控制面下发）+ t_drain（95% 流量排空）。
    """
    modes = {
        "dns_ttl_60s_standard": {
            "detect_s": 30.0,  # 3 次 x 10s 探针
            "decide_s": 15.0,  # 聚合评估 + 安全规则校验
            "propagate_s": 30.0,  # 权威全球同步
            "drain_p95_s": 180.0,  # 60s TTL + 递归缓存与 300s 钳制长尾
        },
        "dns_ttl_30s_arc_fast": {
            "detect_s": 20.0,  # 多点 RUM + 10s 快速探针
            "decide_s": 10.0,
            "propagate_s": 15.0,  # ARC 5 区域集群最大 15s 共识
            "drain_p95_s": 90.0,  # 30s TTL + 长尾残留
        },
        "http_302_manifest_steering": {
            "detect_s": 15.0,
            "decide_s": 5.0,
            "propagate_s": 5.0,  # 调度网关内存热更新
            "drain_p95_s": 20.0,  # 新分片/新会话立刻切走，仅剩在途请求
        },
        "client_sdk_multi_domain_fallback": {
            "detect_s": 3.0,  # 端侧首包超时/5xx 感知
            "decide_s": 0.5,  # 本地健康打分即时切换备域名
            "propagate_s": 0.0,  # 无需等远端控制面下发
            "drain_p95_s": 5.0,  # 当前请求重试切至备商
        },
    }
    out: dict[str, dict[str, float]] = {}
    for k, segs in modes.items():
        total = sum(segs.values())
        out[k] = {**segs, "total_rto_s": round(total, 1)}
    return out


def model5_multi_cdn_commit_economics(
    peak_gbps: float = 1_000.0,
    commit_unit_usd: float = 2.0,  # $/Mbps/月（示意保底单价）
    burst_unit_usd: float = 3.2,  # $/Mbps/月（超保底突发 1.6x 单价）
    failover_months_per_year: float = 1.0,  # 假设全年有 1 个月发生单商逃逸触发 95 峰值溢出
) -> dict[str, dict[str, float]]:
    """核算不同多商分流配比下的月度稳态费用、故障月溢出账单与年度总成本（单位：万美元）。

    策略对比（全球业务 95 峰值 1,000 Gbps = 1,000,000 Mbps）：
    - 单商 100/0：1,000 Gbps 全额保底（无逃逸能力）
    - 主备 80/20：主商保底 800 Gbps，备商保底 200 Gbps；主商故障整月切 100% 至备商时备商突发 800 Gbps
    - 双活 50/50：各保底 500 Gbps；单商故障切 100% 时备商突发 500 Gbps
    - 三活 40/35/25：各保底 400/350/250 Gbps；最大商故障后其余两商按比例分担 400 Gbps（+233/+167 Gbps）
    """

    def calc_strategy(
        commits_gbps: list[float], failover_peaks_gbps: list[float]
    ) -> dict[str, float]:
        # 1 Gbps = 1000 Mbps；费用换算为万美元（/ 10_000）
        steady_monthly_usd = sum(c * 1000.0 * commit_unit_usd for c in commits_gbps)
        failover_monthly_usd = 0.0
        for c, p in zip(commits_gbps, failover_peaks_gbps):
            over = max(0.0, p - c)
            failover_monthly_usd += (c * commit_unit_usd + over * burst_unit_usd) * 1000.0
        annual_usd = (
            steady_monthly_usd * (12.0 - failover_months_per_year)
            + failover_monthly_usd * failover_months_per_year
        )
        return {
            "steady_monthly_k_usd": round(steady_monthly_usd / 1000.0, 1),
            "failover_monthly_k_usd": round(failover_monthly_usd / 1000.0, 1),
            "failover_spike_pct": round(
                (failover_monthly_usd / steady_monthly_usd - 1.0) * 100.0, 1
            ),
            "annual_m_usd": round(annual_usd / 1_000_000.0, 3),
        }

    return {
        "single_100": calc_strategy([1000.0], [1000.0]),
        "active_passive_80_20": calc_strategy([800.0, 200.0], [800.0, 1000.0]),
        "dual_active_50_50": calc_strategy([500.0, 500.0], [500.0, 1000.0]),
        "tri_active_40_35_25": calc_strategy(
            [400.0, 350.0, 250.0], [400.0, 583.3, 416.7]
        ),
    }


def selftest() -> None:
    m1 = model1_availability_common_mode()
    assert m1["single_cdn"]["downtime_min_per_year"] > 350.0
    assert m1["dual_cdn_ideal_no_common"]["downtime_min_per_year"] < 0.2
    assert m1["dual_cdn_shared_origin_single_dns"]["downtime_min_per_year"] > 120.0
    assert m1["dual_cdn_dual_dns_isolated_cfg"]["downtime_min_per_year"] < 60.0

    m2 = model2_cold_cache_origin_surge()
    assert m2["steady_origin_qps"] == 10000.0
    assert m2["instant_peak_qps"] == 170000.0
    assert m2["instant_amp_vs_steady"] == 17.0
    assert 70000.0 < m2["staged_peak_qps"] < 71000.0
    assert m2["warm_standby_peak_qps"] == 24000.0

    m3 = model3_weight_oscillation_loop()
    assert m3["aggressive_flips"] >= 15
    assert m3["aggressive_peak_p95_ms"] > 150.0
    assert m3["damped_flips"] <= 4
    assert m3["damped_peak_p95_ms"] < m3["aggressive_peak_p95_ms"]

    m4 = model4_failover_rto_breakdown()
    assert m4["dns_ttl_60s_standard"]["total_rto_s"] == 255.0
    assert m4["dns_ttl_30s_arc_fast"]["total_rto_s"] == 135.0
    assert m4["http_302_manifest_steering"]["total_rto_s"] == 45.0
    assert m4["client_sdk_multi_domain_fallback"]["total_rto_s"] == 8.5

    m5 = model5_multi_cdn_commit_economics()
    assert m5["active_passive_80_20"]["failover_spike_pct"] > 120.0
    assert m5["dual_active_50_50"]["failover_spike_pct"] == 80.0
    assert m5["tri_active_40_35_25"]["failover_spike_pct"] == 64.0
    print("SELFTEST PASS: all 5 EDGE-03 models verified.")


def main() -> None:
    if "--selftest" in sys.argv:
        selftest()
        return
    import json

    report = {
        "model1_availability_common_mode": model1_availability_common_mode(),
        "model2_cold_cache_origin_surge": model2_cold_cache_origin_surge(),
        "model3_weight_oscillation_loop": model3_weight_oscillation_loop(),
        "model4_failover_rto_breakdown": model4_failover_rto_breakdown(),
        "model5_multi_cdn_commit_economics": model5_multi_cdn_commit_economics(),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
