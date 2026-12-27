#!/usr/bin/env python3
"""EDGE-23 calculation models: Million-scale stateful long-connection gateways (WebSocket, SSE & LLM streaming).

All 5 models use pure Python stdlib and match the tables/figures in
book/23-stateful-long-conn-sse-websocket-gateway.md.
"""

from __future__ import annotations

import argparse
import json
import math
import sys


def model1_million_conn_memory_and_ports(
    connections: int = 1_000_000,
    idle_kernel_kib: float = 12.0,
    idle_tls_kib: float = 8.0,
    idle_user_kib: float = 8.0,
    active_kernel_kib: float = 84.0,
    active_tls_kib: float = 40.0,
    active_user_kib: float = 128.0,
    naive_go_idle_kib: float = 72.0,
    port_safe_util: float = 0.80,
) -> dict[str, list[dict[str, float | int | str]]]:
    """核算 100 万并发长连接在不同活跃比例下的内存下限，以及单上游 VIP:Port 的出口源 IP 池需求。"""
    idle_total_kib = idle_kernel_kib + idle_tls_kib + idle_user_kib  # 28 KiB
    active_total_kib = active_kernel_kib + active_tls_kib + active_user_kib  # 252 KiB

    profiles = [
        ("调优事件循环 · 100% 空闲态（释放 TLS 缓冲）", 0.0, idle_total_kib),
        ("常规混部 · 10% 活跃流式写 / 90% 空闲", 0.10, 0.90 * idle_total_kib + 0.10 * active_total_kib),
        ("弱网高峰 · 30% 慢消费写缓冲膨胀 / 70% 空闲", 0.30, 0.70 * idle_total_kib + 0.30 * active_total_kib),
        ("未调优双协程模型 · 100% 空闲态（每连接 72 KiB）", 0.0, naive_go_idle_kib),
        ("极端拥塞 · 100% 活跃慢消费者写缓冲占满", 1.0, active_total_kib),
    ]
    mem_rows: list[dict[str, float | int | str]] = []
    for name, active_share, avg_kib in profiles:
        total_gib = connections * avg_kib / (1024.0 * 1024.0)
        # 按单机 128 GiB 可用网关内存（预留 OS 与页缓存余量）核算最少节点数
        nodes_128g = math.ceil(total_gib / 96.0)
        mem_rows.append(
            {
                "profile": name,
                "active_write_share_pct": round(active_share * 100.0, 1),
                "avg_mem_per_conn_kib": round(avg_kib, 1),
                "total_mem_gib": round(total_gib, 2),
                "min_128g_nodes_at_75pct_cap": nodes_128g,
            }
        )

    port_plans = [
        ("Linux 默认范围 32768-60999（1:1 透传上游）", 60999 - 32768 + 1, 1),
        ("扩容范围 10240-65535（1:1 透传上游）", 65535 - 10240 + 1, 1),
        ("扩容范围 + 4 台上游实 IP 均衡", 65535 - 10240 + 1, 4),
        ("上游 HTTP/2 复用（100 流/TCP 连接）", 65535 - 10240 + 1, 100),
    ]
    port_rows: list[dict[str, float | int | str]] = []
    for name, ports_per_ip, fanin_factor in port_plans:
        usable_per_ip = int(ports_per_ip * port_safe_util)
        needed_tcp = math.ceil(connections / fanin_factor)
        hard_min_ips = math.ceil(needed_tcp / ports_per_ip)
        safe_ips = math.ceil(needed_tcp / usable_per_ip)
        port_rows.append(
            {
                "egress_plan": name,
                "ports_per_src_ip": ports_per_ip,
                "safe_ports_per_src_ip_80pct": usable_per_ip,
                "upstream_tcp_conns": needed_tcp,
                "hard_min_src_ips": hard_min_ips,
                "safe_src_ips_80pct": safe_ips,
            }
        )

    return {"memory_profiles": mem_rows, "egress_port_plans": port_rows}


def model2_llm_streaming_slow_consumer_backpressure(
    active_streams: int = 50_000,
    slow_share: float = 0.10,
    gen_rate_kbps: float = 20.0,  # 80 tok/s * 250 B/SSE frame = 20 KB/s
    gen_duration_s: float = 60.0,
    kv_cache_gib_per_stream: float = 1.0,
    linux_default_retries2_s: float = 924.6,
    write_cap_kib: float = 256.0,
    cancel_timeout_s: float = 15.0,
) -> list[dict[str, float | int | str]]:
    """核算 5 万并发 LLM SSE 流（10% = 5,000 慢消费者）在不同下游速率与背压策略下的网关写缓冲与上游显存占坑。"""
    slow_conns = round(active_streams * slow_share)  # 5,000
    cases = [
        ("正常链路（500 KB/s 下游，无积压）", 500.0, False),
        ("轻度拥塞（12 KB/s 下游，无缓冲封顶）", 12.0, False),
        ("弱网后台（2 KB/s 下游，无缓冲封顶）", 2.0, False),
        ("静默黑洞（0 KB/s，无封顶 + 默认 tcp_retries2=15）", 0.0, False),
        ("静默黑洞 + 256 KiB 写封顶 + 15 s 取消透传", 0.0, True),
    ]
    rows: list[dict[str, float | int | str]] = []
    for name, cli_kbps, guarded in cases:
        deficit_kbps = max(0.0, gen_rate_kbps - cli_kbps)
        if guarded:
            per_conn_kib = min(deficit_kbps * cancel_timeout_s / 1.024, write_cap_kib)
            hold_s = cancel_timeout_s
        else:
            per_conn_kib = deficit_kbps * gen_duration_s / 1.024
            hold_s = linux_default_retries2_s if cli_kbps == 0.0 else gen_duration_s
        gateway_bloat_gib = slow_conns * per_conn_kib / (1024.0 * 1024.0)
        # 显存占坑以额外超期占用的 GPU-GiB·秒 与等效浪费的 80 GiB HBM GPU 卡数衡量（对比正常 60 s）
        extra_hold_s = max(0.0, hold_s - gen_duration_s) if not guarded else 0.0
        # 瞬时被 5,000 条僵尸流锁死的显存总量（若按单流 1.0 GiB KV Cache 估算，按 15 s 回收 vs 924.6 s 占坑的稳态僵尸倍率）
        zombie_ratio = hold_s / gen_duration_s
        kv_held_gib = (
            slow_conns * kv_cache_gib_per_stream * (hold_s / gen_duration_s)
            if cli_kbps == 0.0
            else slow_conns * kv_cache_gib_per_stream
        )
        rows.append(
            {
                "scenario": name,
                "client_drain_kbps": cli_kbps,
                "deficit_kbps": round(deficit_kbps, 1),
                "per_slow_conn_buffer_kib": round(per_conn_kib, 1),
                "gateway_5k_slow_buffer_gib": round(gateway_bloat_gib, 2),
                "upstream_slot_hold_s": round(hold_s, 1),
                "zombie_hold_multiple_x": round(zombie_ratio, 2),
                "extra_zombie_hold_s": round(extra_hold_s, 1),
                "steady_kv_pressure_gib": round(kv_held_gib, 1),
            }
        )
    return rows


def model3_keepalive_nat_and_heartbeat_overhead(
    connections: int = 1_000_000,
    intervals_s: tuple[int, ...] = (5, 15, 25, 60, 120, 300),
    ws_ping_pong_bytes: int = 120,
    ack_timeout_s: float = 10.0,
) -> list[dict[str, float | int | str]]:
    """核算 100 万长连接在不同心跳周期下的全局帧 QPS、带宽与运营商 CGNAT 存活边界。"""
    rows: list[dict[str, float | int | str]] = []
    for t_hb in intervals_s:
        qps = connections / float(t_hb)
        bw_mbps = qps * ws_ping_pong_bytes * 8.0 / 1e6
        detect_max_s = t_hb + ack_timeout_s
        if t_hb <= 25:
            nat_30s = "存活"
            nat_60s = "存活"
        elif t_hb < 60:
            nat_30s = "大概率断链"
            nat_60s = "存活"
        else:
            nat_30s = "断链（静默黑洞）"
            nat_60s = "临界/断链"
        rows.append(
            {
                "heartbeat_interval_s": t_hb,
                "global_ping_qps": round(qps, 1),
                "total_bandwidth_mbps": round(bw_mbps, 2),
                "worst_dead_detect_s": round(detect_max_s, 1),
                "cgnat_30s_survival": nat_30s,
                "cgnat_60s_survival": nat_60s,
            }
        )
    return rows


def model4_graceful_drain_dual_pool_redundancy(
    connections: int = 1_000_000,
    median_lifetime_min: float = 30.0,
    passive_wait_mins: tuple[float, ...] = (5.0, 15.0, 30.0, 60.0, 120.0),
    active_drain_windows_s: tuple[int, ...] = (60, 300, 600, 1200),
    deploy_interval_min: float = 60.0,
) -> dict[str, list[dict[str, float | int | str]]]:
    """核算发布期被动自然排空残余连接占比，以及按年龄分桶主动 GOAWAY/1001 排空的重连速率与双池峰值冗余系数。"""
    lam = math.log(2.0) / median_lifetime_min  # per min

    passive_rows: list[dict[str, float | int | str]] = []
    for t_min in passive_wait_mins:
        rem_frac = math.exp(-lam * t_min)
        rem_conns = round(connections * rem_frac)
        # 若新池立即承接全部新连接，旧池保留 rem_frac，则总在位容量需求相对单池的峰值系数（含新旧双轨并行）
        # 当发布间隔小于排空窗口时，会有多代旧池叠加：sum_{k=0}^{floor(t_min/deploy_interval_min)} exp(-lam * k * deploy_interval_min)
        # 此处给出单次发布在 t_min 时刻旧池仍占用的百分比以及为避免阻塞下次发布所需的峰值冗余系数
        dual_peak_factor = 1.0 + rem_frac
        passive_rows.append(
            {
                "wait_min": t_min,
                "remaining_old_pct": round(rem_frac * 100.0, 2),
                "remaining_old_conns": rem_conns,
                "dual_pool_capacity_factor": round(dual_peak_factor, 3),
            }
        )

    # 被动排空若每 deploy_interval_min 发布一次且要求旧池降至 <1% 才下线，需 ~6.64 * median_lifetime
    active_rows: list[dict[str, float | int | str]] = []
    for win_s in active_drain_windows_s:
        evict_rate = connections / float(win_s)
        # 分 10 批年龄分桶（每批 10%），新池与旧池按波次滚动替换，所需额外峰值冗余约 10%-20%（取单波次 10% + 10% 抖动缓冲 = 1.20x，若一次性整池并行则为 2.00x）
        wave_count = 10
        per_wave_s = win_s / wave_count
        rolling_redundancy = 1.0 + (1.0 / wave_count) + 0.05  # 1.15x 滚动波次余量
        active_rows.append(
            {
                "active_drain_window_s": win_s,
                "evict_reconnect_rate_per_s": round(evict_rate, 1),
                "wave_interval_s_10_buckets": round(per_wave_s, 1),
                "rolling_peak_redundancy_x": round(rolling_redundancy, 2),
                "full_blue_green_redundancy_x": 2.0,
            }
        )

    # 补充高频发布多代旧池叠加：若每 60 分钟发一次且被动等 120 分钟（保留 2 代旧池），额外冗余
    gen_sum = sum(
        math.exp(-lam * k * deploy_interval_min) for k in range(4)
    )  # 0, 60, 120, 180 min
    return {
        "passive_decay": passive_rows,
        "active_age_bucket_drain": active_rows,
        "multi_gen_passive_summary": [
            {
                "median_lifetime_min": median_lifetime_min,
                "deploy_interval_min": deploy_interval_min,
                "time_to_1pct_passive_min": round(math.log(100.0) / lam, 1),
                "concurrent_4gen_capacity_factor": round(gen_sum, 3),
            }
        ],
    }


def model5_reconnect_storm_tls_and_catchup_amp(
    dropped_conns: int = 1_000_000,
    full_tls_cpu_ms: float = 0.45,
    resumed_tls_cpu_ms: float = 0.08,
    catchup_queries_per_conn: float = 1.5,
) -> list[dict[str, float | int | str]]:
    """核算单 POP/LB 重启瞬间 100 万客户端断线重连的 TLS 握手 CPU 核数、入站速率与 Last-Event-ID 补拉回源峰值。"""
    plans = [
        # (名称, 峰值重连 conn/s, TLS 会话复用率, 每连接补拉回源查询数, 完成 100 万恢复总时长 s)
        ("裸同步重连（1 s 齐射，无抖动/无复用）", 1_000_000.0, 0.0, catchup_queries_per_conn, 1.0),
        ("固定指数退避无抖动（首波 100% 碰撞）", 1_000_000.0, 0.50, catchup_queries_per_conn, 15.0),
        ("截断指数退避 + Full Jitter（60 s 初始窗，50% 复用）", dropped_conns / 60.0, 0.50, catchup_queries_per_conn, 60.0),
        ("Full Jitter（120 s 窗）+ 85% TLS 复用", dropped_conns / 120.0, 0.85, catchup_queries_per_conn, 120.0),
        ("Full Jitter + 令牌桶准入（10k/s）+ 85% 复用 + 补拉折叠（0.3x）", 10_000.0, 0.85, 0.3, dropped_conns / 10_000.0),
    ]
    rows: list[dict[str, float | int | str]] = []
    for name, peak_rps, resume_rate, catchup_k, recover_s in plans:
        avg_tls_ms = (1.0 - resume_rate) * full_tls_cpu_ms + resume_rate * resumed_tls_cpu_ms
        # 1 vCPU 每秒 1000 ms CPU 时间
        tls_vcpus = (peak_rps * avg_tls_ms) / 1000.0
        catchup_qps = peak_rps * catchup_k
        rows.append(
            {
                "strategy": name,
                "peak_reconnect_per_s": round(peak_rps, 1),
                "tls_resumption_pct": round(resume_rate * 100.0, 1),
                "avg_tls_cpu_ms": round(avg_tls_ms, 4),
                "peak_tls_vcpus_needed": round(tls_vcpus, 1),
                "peak_catchup_origin_qps": round(catchup_qps, 1),
                "full_recovery_s": round(recover_s, 1),
            }
        )
    return rows


def run_all() -> dict[str, object]:
    return {
        "model1_million_conn_memory_and_ports": model1_million_conn_memory_and_ports(),
        "model2_llm_streaming_slow_consumer_backpressure": model2_llm_streaming_slow_consumer_backpressure(),
        "model3_keepalive_nat_and_heartbeat_overhead": model3_keepalive_nat_and_heartbeat_overhead(),
        "model4_graceful_drain_dual_pool_redundancy": model4_graceful_drain_dual_pool_redundancy(),
        "model5_reconnect_storm_tls_and_catchup_amp": model5_reconnect_storm_tls_and_catchup_amp(),
    }


def selftest() -> None:
    res = run_all()

    m1 = res["model1_million_conn_memory_and_ports"]
    mem = m1["memory_profiles"]
    ports = m1["egress_port_plans"]
    assert mem[0]["avg_mem_per_conn_kib"] == 28.0
    assert mem[0]["total_mem_gib"] == 26.7
    assert mem[1]["avg_mem_per_conn_kib"] == 50.4
    assert mem[1]["total_mem_gib"] == 48.07
    assert mem[2]["total_mem_gib"] == 90.79
    assert mem[3]["total_mem_gib"] == 68.66
    assert mem[4]["total_mem_gib"] == 240.33
    assert ports[0]["ports_per_src_ip"] == 28232
    assert ports[0]["safe_src_ips_80pct"] == 45
    assert ports[1]["ports_per_src_ip"] == 55296
    assert ports[1]["safe_src_ips_80pct"] == 23
    assert ports[3]["safe_src_ips_80pct"] == 1

    m2 = res["model2_llm_streaming_slow_consumer_backpressure"]
    assert m2[0]["gateway_5k_slow_buffer_gib"] == 0.0
    assert m2[3]["per_slow_conn_buffer_kib"] == 1171.9
    assert m2[3]["gateway_5k_slow_buffer_gib"] == 5.59
    assert m2[3]["zombie_hold_multiple_x"] == 15.41
    assert m2[4]["per_slow_conn_buffer_kib"] == 256.0
    assert m2[4]["gateway_5k_slow_buffer_gib"] == 1.22
    assert m2[4]["upstream_slot_hold_s"] == 15.0

    m3 = res["model3_keepalive_nat_and_heartbeat_overhead"]
    assert m3[0]["global_ping_qps"] == 200_000.0
    assert m3[2]["heartbeat_interval_s"] == 25
    assert m3[2]["global_ping_qps"] == 40_000.0
    assert m3[2]["total_bandwidth_mbps"] == 38.4
    assert m3[2]["cgnat_30s_survival"] == "存活"

    m4 = res["model4_graceful_drain_dual_pool_redundancy"]
    assert m4["passive_decay"][2]["remaining_old_pct"] == 50.0
    assert m4["passive_decay"][3]["remaining_old_pct"] == 25.0
    assert m4["active_age_bucket_drain"][2]["evict_reconnect_rate_per_s"] == 1666.7
    assert m4["multi_gen_passive_summary"][0]["time_to_1pct_passive_min"] == 199.3

    m5 = res["model5_reconnect_storm_tls_and_catchup_amp"]
    assert m5[0]["peak_tls_vcpus_needed"] == 450.0
    assert m5[0]["peak_catchup_origin_qps"] == 1_500_000.0
    assert m5[2]["peak_reconnect_per_s"] == 16666.7
    assert m5[4]["peak_tls_vcpus_needed"] == 1.4
    assert m5[4]["peak_catchup_origin_qps"] == 3000.0
    assert m5[4]["full_recovery_s"] == 100.0

    print("SELFTEST PASS: all 5 EDGE-23 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-23 calculation models")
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
