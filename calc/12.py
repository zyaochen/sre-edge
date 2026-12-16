#!/usr/bin/env python3
"""EDGE-12 arithmetic models: LL-HLS latency vs QPS, CMAF vs dual-mux working set, Range slice amplification, ABR buffer dynamics, and live Origin Shield collapse.

Pure Python standard library; supports `--selftest` and `--json`.
"""
from __future__ import annotations

import argparse
import json
import math
import sys


def model1_hls_latency_vs_qps(
    concurrent_viewers: int = 1_000_000,
    configs: tuple[tuple[str, float, float], ...] = (
        ("传统 HLS（6.0 s 分片）", 6.0, 4.0),
        ("短切片 HLS（2.0 s 分片）", 2.0, 4.0),
        ("LL-HLS（1.0 s Part，Apple 推荐）", 1.0, 4.0),
        ("LL-HLS（0.5 s Part）", 0.5, 4.0),
        ("LL-HLS（0.25 s Part，极限低延迟）", 0.25, 4.0),
    ),
) -> list[dict[str, float | str]]:
    """核算百万在线直播下分片/部分分片时长压低带来的端到端打包+缓冲延迟收益与边缘 QPS 膨胀。
    每个切片周期客户端执行 1 次清单刷新 + 1 次媒体分片拉取（合计 2 req/周期）；
    打包与播放器缓冲延迟基线按 (3×hold-back + 1×打包) = 4×时长估算（不含采集/转码/网络传播开销，对齐 Apple 14.3 PART-HOLD-BACK >= 3×Part Target）。
    """
    base_qps = (concurrent_viewers * 2.0) / configs[0][1]  # 333,333.3 QPS
    rows: list[dict[str, float | str]] = []
    for name, seg_s, mult in configs:
        latency_s = seg_s * mult
        edge_qps = (concurrent_viewers * 2.0) / seg_s
        rows.append(
            {
                "mode": name,
                "unit_duration_s": seg_s,
                "live_buffer_latency_s": round(latency_s, 2),
                "edge_total_qps": round(edge_qps, 1),
                "edge_total_mqps": round(edge_qps / 1e6, 3),
                "qps_amp_vs_6s_x": round(edge_qps / base_qps, 2),
            }
        )
    return rows


def model2_cmaf_working_set_savings(
    hot_window_hours: float = 1.0,
    avg_rung_mbps: float = 4.0,
    rungs_list: tuple[int, ...] = (4, 6, 8, 12),
) -> list[dict[str, float]]:
    """对比传统分离封装（HLS TS + DASH fMP4 双份存储）与统一 CMAF 单份存储的 1 小时热窗边缘缓存工作集（十进制 GB = 10^9 B）。"""
    gb_per_rung = (avg_rung_mbps * 3600.0 * hot_window_hours) / (8.0 * 1000.0)  # 1.80 GB
    rows: list[dict[str, float]] = []
    for rungs in rungs_list:
        cmaf_single_codec_gb = rungs * gb_per_rung
        dual_mux_gb = cmaf_single_codec_gb * 2.0
        dual_mux_dual_codec_gb = dual_mux_gb * 2.0
        cmaf_dual_codec_gb = cmaf_single_codec_gb * 2.0
        rows.append(
            {
                "abr_rungs": float(rungs),
                "cmaf_single_codec_gb": round(cmaf_single_codec_gb, 2),
                "dual_mux_single_codec_gb": round(dual_mux_gb, 2),
                "cmaf_dual_codec_gb": round(cmaf_dual_codec_gb, 2),
                "dual_mux_dual_codec_gb": round(dual_mux_dual_codec_gb, 2),
                "cmaf_savings_pct": 50.0,
            }
        )
    return rows


def model3_large_file_slice_amplification(
    file_size_mib: float = 2048.0,
    client_range_mib: float = 4.0,
    slice_sizes_mib: tuple[float, ...] = (0.25, 1.0, 4.0, 16.0, 64.0),
) -> dict[str, object]:
    """统一以二进制 MiB（1 MiB = 1,048,576 B）核算 2,048 MiB（2 GiB）大文件面对非对齐 4 MiB Range 请求的回源放大。"""
    no_slice_amp = file_size_mib / client_range_mib  # 512.0x
    rows: list[dict[str, float]] = []
    for s in slice_sizes_mib:
        blocks_worst = int(math.ceil(client_range_mib / s)) + 1
        origin_fetch_mib = blocks_worst * s
        amp_x = origin_fetch_mib / client_range_mib
        rows.append(
            {
                "slice_mib": s,
                "worst_subrequests": float(blocks_worst),
                "worst_origin_fetch_mib": round(origin_fetch_mib, 2),
                "origin_amp_x": round(amp_x, 4),
            }
        )
    return {
        "file_size_mib": file_size_mib,
        "client_range_mib": client_range_mib,
        "no_slice_full_fetch_amp_x": round(no_slice_amp, 1),
        "rows": rows,
    }


def model4_abr_buffer_oscillation(
    seg_duration_s: float = 4.0,
    low_bw_mbps: float = 3.0,
    initial_buffer_s: float = 6.0,
    safe_buffer_s: float = 12.0,
    rungs_mbps: tuple[float, ...] = (1.5, 3.0, 5.0, 8.0),
) -> list[dict[str, float]]:
    """核算弱网带宽骤跌至 3.0 Mbps 时，不同 ABR 所选码率分片的下载耗时、缓冲区净变化及 6 s / 12 s 起播缓冲下的卡顿风险。"""
    rows: list[dict[str, float]] = []
    for bitrate in rungs_mbps:
        seg_mbit = bitrate * seg_duration_s
        dl_time_s = seg_mbit / low_bw_mbps
        net_buf_delta_s = seg_duration_s - dl_time_s
        rebuf_6s = max(0.0, dl_time_s - initial_buffer_s)
        rebuf_12s = max(0.0, dl_time_s - safe_buffer_s)
        rows.append(
            {
                "selected_bitrate_mbps": bitrate,
                "segment_size_mbit": round(seg_mbit, 2),
                "download_time_at_3mbps_s": round(dl_time_s, 2),
                "buffer_net_delta_s": round(net_buf_delta_s, 2),
                "rebuffer_if_buf_6s_s": round(rebuf_6s, 2),
                "rebuffer_if_buf_12s_s": round(rebuf_12s, 2),
            }
        )
    return rows


def model5_live_origin_shield_collapse(
    edge_pops: int = 200,
    abr_rungs: int = 6,
    part_duration_s: float = 1.0,
    avg_rung_mbps: float = 4.0,
    uncollapsed_miss_per_pop: int = 50,
    shield_nodes: int = 2,
) -> list[dict[str, float | str]]:
    """核算 200 POP、6 码率（均码率 4.0 Mbps 物理守恒）媒体分片在三层护源架构下的打包机 QPS 与媒体载荷回源带宽。
    单 Part 大小严格由 avg_rung_mbps * part_duration_s / 8 派生：1.0 s Part = 0.50 MB，0.5 s Part = 0.25 MB。
    因此 part_duration_s 减半时，源站 QPS 翻倍，而同等穿透系数下的媒体净载荷回源带宽保持物理守恒（注：本模型仅计媒体分片载荷，不含清单小文本回源）。
    """
    parts_per_sec_per_rung = 1.0 / part_duration_s
    avg_part_mb = (avg_rung_mbps * part_duration_s) / 8.0
    qps_raw = edge_pops * abr_rungs * parts_per_sec_per_rung * uncollapsed_miss_per_pop
    qps_coalesced = edge_pops * abr_rungs * parts_per_sec_per_rung
    qps_shield = shield_nodes * abr_rungs * parts_per_sec_per_rung

    cases = [
        ("无折叠无 Shield（每 POP 50 并发穿透）", qps_raw),
        ("仅边缘请求折叠（200 POP 各自回源）", qps_coalesced),
        ("边缘折叠 + 双活 Origin Shield（2 节点）", qps_shield),
    ]
    rows: list[dict[str, float | str]] = []
    for name, qps in cases:
        gbps = (qps * avg_part_mb * 8.0) / 1000.0
        rows.append(
            {
                "architecture": name,
                "part_duration_s": part_duration_s,
                "avg_part_mb": round(avg_part_mb, 3),
                "origin_qps": round(qps, 1),
                "origin_kqps": round(qps / 1000.0, 3),
                "origin_egress_gbps": round(gbps, 3),
                "reduction_vs_raw_x": round(qps_raw / qps, 1),
            }
        )
    return rows


def run_all() -> dict[str, object]:
    return {
        "model1_hls_latency_vs_qps": model1_hls_latency_vs_qps(),
        "model1_hls_latency_vs_qps_2m": model1_hls_latency_vs_qps(concurrent_viewers=2_000_000),
        "model2_cmaf_working_set_savings": model2_cmaf_working_set_savings(),
        "model3_large_file_slice_amplification": model3_large_file_slice_amplification(),
        "model4_abr_buffer_oscillation": model4_abr_buffer_oscillation(),
        "model5_live_origin_shield_collapse_1s": model5_live_origin_shield_collapse(part_duration_s=1.0),
        "model5_live_origin_shield_collapse_05s": model5_live_origin_shield_collapse(part_duration_s=0.5),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_hls_latency_vs_qps"]
    assert m1[0]["live_buffer_latency_s"] == 24.0 and m1[0]["edge_total_mqps"] == 0.333
    assert m1[2]["live_buffer_latency_s"] == 4.0 and m1[2]["edge_total_mqps"] == 2.0 and m1[2]["qps_amp_vs_6s_x"] == 6.0
    assert m1[4]["live_buffer_latency_s"] == 1.0 and m1[4]["edge_total_mqps"] == 8.0 and m1[4]["qps_amp_vs_6s_x"] == 24.0

    m2 = res["model2_cmaf_working_set_savings"]
    assert m2[1]["cmaf_single_codec_gb"] == 10.8 and m2[1]["dual_mux_single_codec_gb"] == 21.6
    assert m2[1]["dual_mux_dual_codec_gb"] == 43.2

    m3 = res["model3_large_file_slice_amplification"]
    assert m3["no_slice_full_fetch_amp_x"] == 512.0
    assert m3["rows"][0]["origin_amp_x"] == 1.0625
    assert m3["rows"][1]["worst_subrequests"] == 5.0 and m3["rows"][1]["origin_amp_x"] == 1.25
    assert m3["rows"][4]["origin_amp_x"] == 32.0

    m4 = res["model4_abr_buffer_oscillation"]
    assert m4[1]["download_time_at_3mbps_s"] == 4.0 and m4[1]["rebuffer_if_buf_6s_s"] == 0.0
    assert m4[3]["download_time_at_3mbps_s"] == 10.67 and m4[3]["rebuffer_if_buf_6s_s"] == 4.67
    assert m4[3]["rebuffer_if_buf_12s_s"] == 0.0

    m5_1 = res["model5_live_origin_shield_collapse_1s"]
    m5_05 = res["model5_live_origin_shield_collapse_05s"]
    assert m5_1[0]["origin_qps"] == 60000.0 and m5_1[0]["origin_egress_gbps"] == 240.0
    assert m5_1[1]["origin_qps"] == 1200.0 and m5_1[1]["reduction_vs_raw_x"] == 50.0
    assert m5_1[2]["origin_qps"] == 12.0 and m5_1[2]["origin_egress_gbps"] == 0.048 and m5_1[2]["reduction_vs_raw_x"] == 5000.0
    # 物理守恒校验：0.5 s Part 的 QPS 翻倍，但同 4 Mbps 均码率下媒体载荷回源带宽保持不变
    assert m5_05[0]["origin_qps"] == 120000.0 and m5_05[0]["origin_egress_gbps"] == 240.0
    assert m5_05[2]["origin_qps"] == 24.0 and m5_05[2]["origin_egress_gbps"] == 0.048
    print("SELFTEST PASS: all 5 EDGE-12 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-12 calculation models")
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
