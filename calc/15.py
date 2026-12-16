#!/usr/bin/env python3
"""EDGE-15 arithmetic models: phased rollout blast radius, long-tail version decay, canary statistical power, kill switch convergence MTTR, and SPA stale chunk 404 window.

Pure Python standard library; supports `--selftest` and `--json`.
"""
from __future__ import annotations

import argparse
import json
import math
import sys


def model1_phased_rollout_blast_radius(
    dau: int = 10_000_000,
    defect_crash_rate: float = 0.05,
) -> list[dict[str, float | str]]:
    """对比 Apple 7 天分段发布（1/2/5/10/20/50/100%）不同止损日 vs 100% 全量直发（首日 40% 自动更新吸收）的故障爆炸半径。"""
    scenarios = [
        ("分段发布 Day 1 发现并暂停（1%）", 0.01),
        ("分段发布 Day 2 发现并暂停（2%）", 0.02),
        ("分段发布 Day 3 发现并暂停（5%）", 0.05),
        ("分段发布 Day 4 发现并暂停（10%）", 0.10),
        ("全量直发首日自动更新吸收（40%）", 0.40),
    ]
    baseline_devices = dau * 0.01
    rows: list[dict[str, float | str]] = []
    for name, share in scenarios:
        exposed_devices = dau * share
        crashing_users = exposed_devices * defect_crash_rate
        rows.append(
            {
                "scenario": name,
                "exposed_share_pct": round(share * 100.0, 1),
                "exposed_devices": round(exposed_devices, 0),
                "crashing_users": round(crashing_users, 0),
                "blast_ratio_vs_day1_x": round(exposed_devices / baseline_devices, 1),
            }
        )
    return rows


def model2_longtail_version_decay(
    mau: int = 10_000_000,
    fast_share: float = 0.70,
    fast_half_life_days: float = 14.0,
    slow_half_life_days: float = 120.0,
    days_list: tuple[int, ...] = (30, 90, 180, 365, 540),
) -> list[dict[str, float]]:
    """双指数半衰期模型核算移动端旧版本残留占比与长尾设备数（70% 活跃快更群半衰期 14 天，30% 惰性长尾群半衰期 120 天）。"""
    slow_share = 1.0 - fast_share
    rows: list[dict[str, float]] = []
    for d in days_list:
        fast_rem = fast_share * (0.5 ** (d / fast_half_life_days))
        slow_rem = slow_share * (0.5 ** (d / slow_half_life_days))
        remain = fast_rem + slow_rem
        rows.append(
            {
                "days_since_release": float(d),
                "fast_group_share_pct": round(fast_rem * 100.0, 2),
                "slow_tail_share_pct": round(slow_rem * 100.0, 2),
                "legacy_share_pct": round(remain * 100.0, 2),
                "legacy_active_devices": round(mau * remain, 0),
            }
        )
    return rows


def model3_canary_statistical_detection(
    dau: int = 1_000_000,
    baseline_crash_rate: float = 0.001,  # 0.10% 基线崩溃率
    z_alpha_2: float = 1.959964,         # 双侧 alpha = 0.05
    z_beta_80: float = 0.841621,         # power = 80%
    z_beta_90: float = 1.281552,         # power = 90%
    rel_increases_pct: tuple[float, ...] = (50.0, 100.0, 200.0, 400.0),
) -> list[dict[str, float]]:
    """双比例正态近似核算检出不同崩溃率恶化幅度所需的最小灰度样本数（80% 与 90% 功效）及在 100 万 DAU 下的最小灰度比例。"""
    p1 = baseline_crash_rate
    rows: list[dict[str, float]] = []
    for rel in rel_increases_pct:
        p2 = p1 * (1.0 + rel / 100.0)
        p_bar = 0.5 * (p1 + p2)
        term_a = z_alpha_2 * math.sqrt(2.0 * p_bar * (1.0 - p_bar))
        term_b_base = math.sqrt(p1 * (1.0 - p1) + p2 * (1.0 - p2))
        n80 = math.ceil(((term_a + z_beta_80 * term_b_base) ** 2) / ((p2 - p1) ** 2))
        n90 = math.ceil(((term_a + z_beta_90 * term_b_base) ** 2) / ((p2 - p1) ** 2))
        rows.append(
            {
                "relative_regression_pct": rel,
                "canary_crash_rate_pct": round(p2 * 100.0, 3),
                "min_canary_users": float(n80),
                "min_canary_share_of_1m_dau_pct": round((n80 / dau) * 100.0, 2),
                "min_canary_users_p90": float(n90),
                "min_canary_share_p90_pct": round((n90 / dau) * 100.0, 2),
            }
        )
    return rows


def model4_kill_switch_convergence_time() -> list[dict[str, float | str]]:
    """对比 4 类端侧紧急止损机制在活跃设备群中达到 95% 生效覆盖的示意耗时（分钟）及相对应用商店发版的提速倍率。"""
    # 示意场景：应用商店审核+引导更新覆盖活跃端 14 天 (20,160 min，不含无强更纯自然长尾)；
    # 12 h 均匀周期轮询 P95 = 0.95 * 720 = 684 min；
    # 5 min 边缘缓存 TTL 均匀轮询上界 ~5.0 min（P95 = 4.75 min）；
    # 边缘响应头位图熔断（X-Kill-Switch-Mask）/ 实时推送 P95 <= 0.5 min (30 s)。
    store_min = 20_160.0
    items = [
        ("应用商店重新发版（审核+引导更新）", store_min),
        ("远程配置长周期默认轮询（12 h 间隔）", 684.0),
        ("边缘短 TTL 配置轮询（5 min 缓存上界）", 5.0),
        ("边缘响应头位图 / 实时推送 Kill Switch", 0.5),
    ]
    rows: list[dict[str, float | str]] = []
    for name, mins in items:
        rows.append(
            {
                "mechanism": name,
                "p95_convergence_min": mins,
                "speedup_vs_store_release_x": round(store_min / mins, 1),
            }
        )
    return rows


def model5_spa_stale_chunk_404_window(
    mean_tab_lifetime_h: float = 2.0,
    workbench_tab_lifetime_h: float = 6.0,
    retention_hours: tuple[float, ...] = (0.0, 1.0, 6.0, 12.0, 24.0, 168.0),
) -> list[dict[str, float]]:
    """估算 Web SPA 发版后旧版本静态哈希 Chunk 保留时长与仍在打开旧 HTML 的活跃标签页遭遇懒加载 404 的风险比例（对比均值 2 h 消费端与 6 h 工作台）。"""
    rows: list[dict[str, float]] = []
    for h in retention_hours:
        stale_tab_pct = math.exp(-h / mean_tab_lifetime_h) * 100.0
        workbench_pct = math.exp(-h / workbench_tab_lifetime_h) * 100.0
        rows.append(
            {
                "old_chunk_retention_h": h,
                "active_stale_tab_risk_pct": round(stale_tab_pct, 4),
                "workbench_stale_tab_risk_pct": round(workbench_pct, 4),
            }
        )
    return rows


def run_all() -> dict[str, object]:
    return {
        "model1_phased_rollout_blast_radius": model1_phased_rollout_blast_radius(),
        "model2_longtail_version_decay": model2_longtail_version_decay(),
        "model3_canary_statistical_detection": model3_canary_statistical_detection(),
        "model4_kill_switch_convergence_time": model4_kill_switch_convergence_time(),
        "model5_spa_stale_chunk_404_window": model5_spa_stale_chunk_404_window(),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_phased_rollout_blast_radius"]
    assert m1[0]["exposed_devices"] == 100000.0 and m1[4]["exposed_devices"] == 4000000.0
    assert m1[4]["blast_ratio_vs_day1_x"] == 40.0

    m2 = res["model2_longtail_version_decay"]
    assert abs(m2[0]["legacy_share_pct"] - 41.08) < 0.02
    assert abs(m2[2]["legacy_share_pct"] - 10.62) < 0.02
    assert abs(m2[3]["legacy_share_pct"] - 3.64) < 0.02

    m3 = res["model3_canary_statistical_detection"]
    assert 70000 < m3[0]["min_canary_users"] < 85000
    assert 20000 < m3[1]["min_canary_users"] < 26000
    assert 7000 < m3[2]["min_canary_users"] < 9000

    m4 = res["model4_kill_switch_convergence_time"]
    assert m4[3]["p95_convergence_min"] == 0.5 and m4[3]["speedup_vs_store_release_x"] == 40320.0

    m5 = res["model5_spa_stale_chunk_404_window"]
    assert m5[0]["active_stale_tab_risk_pct"] == 100.0
    assert abs(m5[2]["active_stale_tab_risk_pct"] - 4.9787) < 0.01
    assert m5[5]["active_stale_tab_risk_pct"] == 0.0
    print("SELFTEST PASS: all 5 EDGE-15 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-15 calculation models")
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
