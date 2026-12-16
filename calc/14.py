#!/usr/bin/env python3
"""EDGE-14 arithmetic models: nested retry amplification, Full Jitter wave smoothing, Google SRE client-side throttling, gRPC retry token budget, and static fallback budget protection.

Pure Python standard library; supports `--selftest` and `--json`.
"""
from __future__ import annotations

import argparse
import json
import math
import sys


def model1_nested_retry_amplification(
    retries_per_hop: int = 3,
    budget_pct: float = 0.10,
    depths: tuple[int, ...] = (1, 2, 3, 4),
) -> list[dict[str, float]]:
    """对比多层无预算嵌套重试 (1+r)^L 与单点重试 / 每层 10% 重试预算在调用链深度 L=1..4 下的流量放大倍率。"""
    rows: list[dict[str, float]] = []
    for depth in depths:
        unbounded_x = float((1 + retries_per_hop) ** depth)
        single_hop_budget_x = 1.0 + budget_pct  # 推荐：仅最外层或靠近客户端单层按 10% 预算重试
        per_hop_budget_x = (1.0 + budget_pct) ** depth
        rows.append(
            {
                "call_chain_depth": float(depth),
                "unbounded_amp_x": round(unbounded_x, 2),
                "per_hop_10pct_budget_x": round(per_hop_budget_x, 3),
                "single_layer_10pct_budget_x": round(single_hop_budget_x, 2),
                "reduction_vs_unbounded_x": round(unbounded_x / single_hop_budget_x, 1),
            }
        )
    return rows


def model2_sync_backoff_vs_full_jitter(
    affected_clients: int = 100_000,
    sync_pulse_window_s: float = 0.1,  # 无抖动设备集中在 100 ms 窗口内同时抵达
    base_s: float = 0.5,
    cap_s: float = 8.0,
    attempts: tuple[int, ...] = (0, 1, 2, 3),
) -> list[dict[str, float]]:
    """对比 10 万台同时断连手机在无抖动指数退避（100 ms 同步波峰）与 AWS Full Jitter [0, min(cap, base*2^k)] 下的重试峰值 QPS。"""
    rows: list[dict[str, float]] = []
    for k in attempts:
        upper_s = min(cap_s, base_s * (2 ** k))
        sync_peak_qps = affected_clients / sync_pulse_window_s
        # Full Jitter 将重试请求均匀铺开在 [0, upper_s] 区间内，期望平均速率 = N / upper_s
        full_jitter_qps = affected_clients / upper_s
        # Equal Jitter 铺开在 [upper_s/2, upper_s]，宽度为 upper_s/2，速率 = 2 * N / upper_s
        equal_jitter_qps = affected_clients / (upper_s / 2.0)
        rows.append(
            {
                "retry_round": float(k + 1),
                "backoff_upper_s": round(upper_s, 2),
                "no_jitter_sync_peak_qps": round(sync_peak_qps, 1),
                "equal_jitter_peak_qps": round(equal_jitter_qps, 1),
                "full_jitter_avg_qps": round(full_jitter_qps, 1),
                "full_jitter_peak_reduction_x": round(sync_peak_qps / full_jitter_qps, 1),
            }
        )
    return rows


def model3_google_sre_client_throttling(
    window_requests: int = 10_000,
    k_multiplier: float = 2.0,
    accept_rates_pct: tuple[float, ...] = (80.0, 50.0, 40.0, 25.0, 10.0, 0.0),
) -> list[dict[str, float]]:
    """精确核算 Google SRE Book (Ch.21 Handling Overload) 客户端自适应节流公式:
    P_reject = max(0, (requests - K * accepts) / (requests + 1)), 典型 K = 2.0。
    """
    rows: list[dict[str, float]] = []
    for ar in accept_rates_pct:
        accepts = window_requests * (ar / 100.0)
        p_rej = max(0.0, (window_requests - k_multiplier * accepts) / (window_requests + 1.0))
        pass_pct = (1.0 - p_rej) * 100.0
        rows.append(
            {
                "backend_accept_rate_pct": ar,
                "local_reject_prob_pct": round(p_rej * 100.0, 2),
                "forwarded_traffic_pct": round(pass_pct, 2),
            }
        )
    return rows


def model4_grpc_retry_token_budget(
    max_tokens: int = 10,
    token_ratio: float = 0.1,
    error_rates_pct: tuple[float, ...] = (1.0, 5.0, 9.09, 15.0, 30.0, 50.0),
) -> list[dict[str, float | str]]:
    """核算 gRPC retryThrottling 令牌桶（maxTokens=10 整数, tokenRatio=0.1, 停止阈值 <= maxTokens/2=5.0）的确定性期望漂移与停发步数估算。"""
    threshold_drop = max_tokens / 2.0  # 从满桶 10 跌到 5.0 需净亏 5.0 个令牌
    critical_e = token_ratio / (1.0 + token_ratio)
    rows: list[dict[str, float | str]] = []
    for er in error_rates_pct:
        e = er / 100.0
        # 忽略满桶上界截断的确定性期望令牌增量 = (1 - e) * token_ratio - e * 1.0
        drift_per_req = (1.0 - e) * token_ratio - e
        drift_per_100 = drift_per_req * 100.0
        if abs(e - critical_e) < 1e-4:
            reqs_to_stop: float | str = "平衡临界（随机波动可间歇触发）"
        elif drift_per_req > 0:
            reqs_to_stop = "不触发（持续回血）"
        else:
            reqs_to_stop = float(math.ceil(threshold_drop / (-drift_per_req)))
        rows.append(
            {
                "error_rate_pct": er,
                "net_tokens_per_100_rpc": round(drift_per_100, 2),
                "rpcs_to_disable_retry": reqs_to_stop,
            }
        )
    return rows


def model5_static_fallback_budget_protection(
    monthly_slo_pct: float = 99.95,
    outage_minutes: float = 15.0,
    static_read_share_pct: float = 92.0,
    normal_qps: float = 100_000.0,
    unbounded_retry_mult: float = 4.0,
    throttled_write_pass_ratio: float = 0.20,
) -> list[dict[str, float | str]]:
    """对比 15 分钟源站动态故障期间：强耦合无降级 vs 边缘 stale-if-error + 首屏静态兜底开关对月度错误预算与入口冲击的影响。

    注：throttled_write_pass_ratio=0.20 对应客户端节流在部分过载态（后端接受率 10%、K=2 放行约 20%）
    或节流收敛期保留 20% 上限的回源峰值估算；若处于 0% 完全挂起稳态，K=2 放行率会进一步收敛至 ~0.01% 极微探活。
    """
    month_budget_min = (100.0 - monthly_slo_pct) / 100.0 * (30.0 * 24.0 * 60.0)  # 21.6 min
    # 强耦合无降级：100% 请求失败 15 分钟，且 3 次重试把入口 QPS 推至 4x
    no_fb_budget_consumed_pct = (outage_minutes / month_budget_min) * 100.0
    # 静态兜底：92% 只读浏览流量由边缘 stale-if-error / 静态快照返回 200，仅 8% 强写流量受故障影响
    write_fail_share = (100.0 - static_read_share_pct) / 100.0  # 0.08
    fb_equiv_outage_min = outage_minutes * write_fail_share  # 1.2 min
    fb_budget_consumed_pct = (fb_equiv_outage_min / month_budget_min) * 100.0
    return [
        {
            "strategy": "强耦合无降级 + 客户端 3 次重试",
            "effective_availability_during_outage_pct": 0.0,
            "equiv_outage_min": round(outage_minutes, 2),
            "month_budget_consumed_pct": round(no_fb_budget_consumed_pct, 2),
            "peak_origin_qps": round(normal_qps * unbounded_retry_mult, 1),
        },
        {
            "strategy": "边缘 stale-if-error + 首屏静态兜底 + 客户端节流",
            "effective_availability_during_outage_pct": round(static_read_share_pct, 1),
            "equiv_outage_min": round(fb_equiv_outage_min, 2),
            "month_budget_consumed_pct": round(fb_budget_consumed_pct, 2),
            "peak_origin_qps": round(normal_qps * write_fail_share * throttled_write_pass_ratio, 1),
        },
    ]


def run_all() -> dict[str, object]:
    return {
        "model1_nested_retry_amplification": model1_nested_retry_amplification(),
        "model2_sync_backoff_vs_full_jitter": model2_sync_backoff_vs_full_jitter(),
        "model3_google_sre_client_throttling": model3_google_sre_client_throttling(),
        "model4_grpc_retry_token_budget": model4_grpc_retry_token_budget(),
        "model5_static_fallback_budget_protection": model5_static_fallback_budget_protection(),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_nested_retry_amplification"]
    assert m1[0]["unbounded_amp_x"] == 4.0 and m1[3]["unbounded_amp_x"] == 256.0
    assert m1[3]["single_layer_10pct_budget_x"] == 1.1 and m1[3]["per_hop_10pct_budget_x"] == 1.464

    m2 = res["model2_sync_backoff_vs_full_jitter"]
    assert m2[0]["no_jitter_sync_peak_qps"] == 1000000.0 and m2[0]["full_jitter_avg_qps"] == 200000.0
    assert m2[3]["full_jitter_avg_qps"] == 25000.0 and m2[3]["full_jitter_peak_reduction_x"] == 40.0

    m3 = res["model3_google_sre_client_throttling"]
    assert m3[1]["local_reject_prob_pct"] == 0.0
    assert m3[2]["local_reject_prob_pct"] == 20.0
    assert m3[3]["local_reject_prob_pct"] == 50.0
    assert m3[5]["local_reject_prob_pct"] == 99.99

    m4 = res["model4_grpc_retry_token_budget"]
    assert m4[1]["net_tokens_per_100_rpc"] == 4.5
    assert m4[3]["net_tokens_per_100_rpc"] == -6.5 and m4[3]["rpcs_to_disable_retry"] == 77.0
    assert m4[4]["net_tokens_per_100_rpc"] == -23.0 and m4[4]["rpcs_to_disable_retry"] == 22.0

    m5 = res["model5_static_fallback_budget_protection"]
    assert m5[0]["month_budget_consumed_pct"] == 69.44 and m5[1]["month_budget_consumed_pct"] == 5.56
    print("SELFTEST PASS: all 5 EDGE-14 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-14 calculation models")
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
