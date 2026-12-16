#!/usr/bin/env python3
"""EDGE-13 arithmetic models: Wi-Fi/cellular blackhole recovery, Happy Eyeballs v2 IPv6 fallback, resumable upload Markov cost, Bufferbloat vs FQ-CoDel, and weak-network payload compression.

Pure Python standard library; supports `--selftest` and `--json`.
"""
from __future__ import annotations

import argparse
import json
import sys


def model1_network_switch_recovery(
    new_rtt_ms: float = 40.0,
    dns_ms: float = 30.0,
    tcp_rto_backoff_s: tuple[float, ...] = (1.0, 2.0, 4.0, 8.0),
    os_detect_tcp_ms: float = 1000.0,
    os_detect_quic_ms: float = 200.0,
) -> list[dict[str, float | str]]:
    """对比 Wi-Fi 切换至 5G 黑洞期间三种端侧传输栈的断流恢复耗时（ms）。
    注：os_detect_tcp_ms=1000 ms 反映应用层保守防抖+等待系统默认路由切稳后废池重建，
    os_detect_quic_ms=200 ms 反映 QUIC 客户端按探测/路径事件快速切换预签发未用 CID 发起迁移。
    """
    tcp_blind_ms = sum(tcp_rto_backoff_s) * 1000.0 + dns_ms + 3.0 * new_rtt_ms
    tcp_os_cb_ms = os_detect_tcp_ms + dns_ms + 3.0 * new_rtt_ms
    # QUIC 连接迁移 (RFC 9000 §9): 复用 TLS 1.3 会话密钥并切换至预签发新 CID，经 1-RTT 路径验证恢复
    quic_mig_ms = os_detect_quic_ms + 1.0 * new_rtt_ms

    cases = [
        ("传统 TCP/H2（被动等 4 轮 RTO 超时重建）", tcp_blind_ms),
        ("TCP/H2 + OS 路径监听快速废旧池重建", tcp_os_cb_ms),
        ("QUIC/H3 连接迁移（切新 CID 复用密钥 + 1-RTT 验证）", quic_mig_ms),
    ]
    rows: list[dict[str, float | str]] = []
    for name, ms in cases:
        rows.append(
            {
                "stack": name,
                "recovery_ms": round(ms, 1),
                "recovery_s": round(ms / 1000.0, 3),
                "speedup_vs_blind_x": round(tcp_blind_ms / ms, 2),
            }
        )
    return rows


def model2_happy_eyeballs_ipv6_blackhole(
    ipv6_serial_timeout_ms: float = 7000.0,
    he_attempt_delay_ms: float = 250.0,
    ipv4_rtts_ms: tuple[float, ...] = (20.0, 50.0, 100.0, 200.0),
) -> list[dict[str, float]]:
    """对比 IPv6 静默黑洞下纯串行回退 vs RFC 8305 Happy Eyeballs v2（250 ms 竞速延迟）建立 TCP+TLS 1.3（2 RTT）的总耗时。"""
    rows: list[dict[str, float]] = []
    for rtt in ipv4_rtts_ms:
        serial_ms = ipv6_serial_timeout_ms + 2.0 * rtt
        he_ms = he_attempt_delay_ms + 2.0 * rtt
        rows.append(
            {
                "ipv4_rtt_ms": rtt,
                "serial_fallback_ms": round(serial_ms, 1),
                "happy_eyeballs_v2_ms": round(he_ms, 1),
                "speedup_x": round(serial_ms / he_ms, 2),
            }
        )
    return rows


def model3_resumable_upload_expected_traffic(
    total_mib: float = 100.0,
    chunk_mib: float = 10.0,
    drop_probs: tuple[float, ...] = (0.05, 0.10, 0.20, 0.30),
) -> list[dict[str, float]]:
    """离散马尔可夫上界模型（每次断线按耗尽当前 10 MiB 段计）核算 100 MiB 上传期望总流量（MiB）。
    - 整包无续传：E = (1 - q^N) / (p * q^N) 段。
    - tus / HTTP 断点续传：E = N / q 段。
    """
    n_chunks = int(round(total_mib / chunk_mib))
    rows: list[dict[str, float]] = []
    for p in drop_probs:
        q = 1.0 - p
        q_n = q ** n_chunks
        whole_chunks = (1.0 - q_n) / (p * q_n)
        resumable_chunks = n_chunks / q
        whole_mib = whole_chunks * chunk_mib
        resumable_mib = resumable_chunks * chunk_mib
        rows.append(
            {
                "drop_prob_per_10mib": p,
                "single_shot_success_pct": round(q_n * 100.0, 2),
                "whole_retry_expected_mib": round(whole_mib, 2),
                "resumable_expected_mib": round(resumable_mib, 2),
                "whole_amp_x": round(whole_mib / total_mib, 2),
                "resumable_amp_x": round(resumable_mib / total_mib, 2),
                "traffic_saved_pct": round((1.0 - resumable_mib / whole_mib) * 100.0, 2),
            }
        )
    return rows


def model4_bufferbloat_vs_fq_codel(
    fifo_queue_kib: float = 512.0,
    default_target_ms: float = 5.0,
    mtu_bytes: int = 1500,
    uplinks_mbps: tuple[float, ...] = (1.0, 2.0, 5.0, 10.0, 20.0),
) -> list[dict[str, float]]:
    """核算弱网上行满载时 512 KiB 深 FIFO 队列（Bufferbloat）与 RFC 8290 FQ-CoDel 的排队延迟对比。
    依据 RFC 8290 §5.2.2：低速链路上 FQ-CoDel 目标延迟应至少不低于单个 1500 B MTU 的串行化时间（1 Mbps 约 12 ms、2 Mbps 约 6 ms；>= 5 Mbps 保持 5 ms）。
    """
    queue_bits = fifo_queue_kib * 1024.0 * 8.0
    rows: list[dict[str, float]] = []
    for mbps in uplinks_mbps:
        fifo_ms = (queue_bits / (mbps * 1_000_000.0)) * 1000.0
        mtu_serial_ms = ((mtu_bytes * 8.0) / (mbps * 1_000_000.0)) * 1000.0
        eff_target_ms = round(max(default_target_ms, mtu_serial_ms), 1)
        rows.append(
            {
                "uplink_mbps": mbps,
                "fifo_512kib_queue_ms": round(fifo_ms, 1),
                "fq_codel_target_ms": eff_target_ms,
                "ratio_x": round(fifo_ms / eff_target_ms, 1),
            }
        )
    return rows


def model5_weak_network_payload_compression(
    raw_bytes: int = 200_000,
    bw_kbps: float = 500.0,
    rtt_ms: float = 200.0,
    handshake_rtts: float = 2.0,  # 已缓存 DNS / 复用或 1-RTT 建连 + 1-RTT HTTP 请求响应
    schemes: tuple[tuple[str, float], ...] = (
        ("未压缩原始 JSON（200.0 KB）", 1.0),
        ("gzip 压缩（3.5×，57.1 KB）", 3.5),
        ("Brotli RFC 7932（4.5×，44.4 KB）", 4.5),
        ("字段裁剪 + Protobuf + Brotli（10.0×，20.0 KB）", 10.0),
    ),
) -> list[dict[str, float | str]]:
    """核算 500 kbps / 200 ms RTT 地铁弱网下不同载荷压缩与瘦身方案的端到端完成耗时。"""
    base_ms = None
    rows: list[dict[str, float | str]] = []
    for name, ratio in schemes:
        wire_bytes = raw_bytes / ratio
        tx_ms = (wire_bytes * 8.0 / (bw_kbps * 1000.0)) * 1000.0
        total_ms = handshake_rtts * rtt_ms + tx_ms
        if base_ms is None:
            base_ms = total_ms
        rows.append(
            {
                "scheme": name,
                "wire_kb": round(wire_bytes / 1000.0, 2),
                "transfer_ms": round(tx_ms, 1),
                "total_ms": round(total_ms, 1),
                "speedup_vs_raw_x": round(base_ms / total_ms, 2),
            }
        )
    return rows


def run_all() -> dict[str, object]:
    return {
        "model1_network_switch_recovery": model1_network_switch_recovery(),
        "model2_happy_eyeballs_ipv6_blackhole": model2_happy_eyeballs_ipv6_blackhole(),
        "model3_resumable_upload_expected_traffic": model3_resumable_upload_expected_traffic(),
        "model4_bufferbloat_vs_fq_codel": model4_bufferbloat_vs_fq_codel(),
        "model5_weak_network_payload_compression": model5_weak_network_payload_compression(),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_network_switch_recovery"]
    assert m1[0]["recovery_ms"] == 15150.0
    assert m1[1]["recovery_ms"] == 1150.0
    assert m1[2]["recovery_ms"] == 240.0 and m1[2]["speedup_vs_blind_x"] == 63.12

    m2 = res["model2_happy_eyeballs_ipv6_blackhole"]
    assert m2[0]["serial_fallback_ms"] == 7040.0 and m2[0]["happy_eyeballs_v2_ms"] == 290.0
    assert m2[3]["serial_fallback_ms"] == 7400.0 and m2[3]["happy_eyeballs_v2_ms"] == 650.0

    m3 = res["model3_resumable_upload_expected_traffic"]
    assert m3[2]["whole_retry_expected_mib"] == 415.66 and m3[2]["resumable_expected_mib"] == 125.0
    assert m3[3]["whole_retry_expected_mib"] == 1146.71 and m3[3]["resumable_expected_mib"] == 142.86

    m4 = res["model4_bufferbloat_vs_fq_codel"]
    assert m4[0]["fifo_512kib_queue_ms"] == 4194.3 and m4[0]["fq_codel_target_ms"] == 12.0 and m4[0]["ratio_x"] == 349.5
    assert m4[1]["fifo_512kib_queue_ms"] == 2097.2 and m4[1]["fq_codel_target_ms"] == 6.0 and m4[1]["ratio_x"] == 349.5
    assert m4[2]["fq_codel_target_ms"] == 5.0 and m4[2]["ratio_x"] == 167.8

    m5 = res["model5_weak_network_payload_compression"]
    assert m5[0]["total_ms"] == 3600.0 and m5[3]["total_ms"] == 720.0 and m5[3]["speedup_vs_raw_x"] == 5.0
    print("SELFTEST PASS: all 5 EDGE-13 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-13 calculation models")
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
