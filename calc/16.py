#!/usr/bin/env python3
"""EDGE-16 arithmetic models: browser/WebView storage quotas, offline outbox replay storm vs batching+jitter, LWW clock-skew lost-update probability, SQLite WAL reader-blocked growth, and CRDT tombstone bloat vs compaction.

Pure Python standard library; supports `--selftest` and `--json`.
"""
from __future__ import annotations

import argparse
import json
import math
import sys


def _normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def model1_browser_storage_quota(
    disk_gib: float = 64.0,
    free_gib: float = 4.0,
    safe_free_fraction: float = 0.20,
) -> list[dict[str, float | str]]:
    """以常见 64 GiB（仅余 4 GiB 可用）移动设备为基准，对比各浏览器/WebView 单 Origin 理论配额上限与安全工作集预算。"""
    # 依据 MDN Storage Quotas 与 WebKit 2023 Storage Policy (Safari 17 / iOS 17):
    # - Chromium: 单 origin 60% 总盘
    # - Safari 17 浏览器 App: 单 origin 60% 总盘（全局 80%）
    # - iOS 17 嵌 WebView 原生 App: 单 origin 15% 总盘（全局 20%）
    # - Firefox best-effort: min(10% 总盘, 10 GiB)
    # - Firefox persistent: min(50% 总盘, 8192 GiB)
    safe_disk_cap = free_gib * safe_free_fraction  # 0.80 GiB（防止触发 OS/浏览器 LRU 驱逐）
    profiles = [
        ("Chromium（Chrome / Edge）单 Origin", disk_gib * 0.60, "全局上限 80%"),
        ("Safari 17+ 独立浏览器单 Origin", disk_gib * 0.60, "无交互 7 天脚本存储驱逐"),
        ("Firefox 持久化授权（persist）", min(disk_gib * 0.50, 8192.0), "不受 10 GiB 组上限约束"),
        ("iOS 17+ 嵌 WebView 原生 App", disk_gib * 0.15, "全局上限仅 20%，极易触顶"),
        ("Firefox 默认 Best-Effort", min(disk_gib * 0.10, 10.0), "同站点组上限 min(10%, 10 GiB)"),
    ]
    rows: list[dict[str, float | str]] = []
    for name, quota_gib, note in profiles:
        safe_budget_gib = min(quota_gib, safe_disk_cap)
        rows.append(
            {
                "runtime": name,
                "nominal_origin_quota_gib": round(quota_gib, 2),
                "safe_working_set_gib": round(safe_budget_gib, 2),
                "note": note,
            }
        )
    return rows


def model2_offline_queue_replay_storm(
    reconnecting_devices: int = 500_000,
    queued_ops_per_device: int = 20,
    coalesce_ratio: float = 0.50,  # 同实体去重合并去掉 50% 冗余中间写
) -> list[dict[str, float | str]]:
    """对比 50 万台地铁/区域断网恢复终端（每台积压 20 条写操作，共 1,000 万条）在 4 种回放策略下的峰值写入 QPS。"""
    total_raw_ops = reconnecting_devices * queued_ops_per_device
    coalesced_ops = total_raw_ops * (1.0 - coalesce_ratio)
    # 策略 1: 逐条直发、5 s 内同步排空 -> 10M req / 5 s = 2,000,000 req/s
    # 策略 2: 本地去重压缩 + 单批次打包（每台 1 个 batch 请求），无抖动 5 s 同步排空 -> 500k / 5 s = 100,000 req/s
    # 策略 3: 批量打包 + Full Jitter [0, 60 s] -> 500k / 60 s = 8,333.3 req/s
    # 策略 4: 批量打包 + Full Jitter [0, 300 s]（低优离线同步通道） -> 500k / 300 s = 1,666.7 req/s
    baseline_qps = total_raw_ops / 5.0
    strategies = [
        ("逐条无保护直发（5 s 同步排空）", total_raw_ops, total_raw_ops / 5.0),
        ("去重合并 + 批量打包（5 s 同步排空）", reconnecting_devices, reconnecting_devices / 5.0),
        ("批量打包 + Full Jitter [0, 60 s]", reconnecting_devices, reconnecting_devices / 60.0),
        ("批量打包 + Full Jitter [0, 300 s]", reconnecting_devices, reconnecting_devices / 300.0),
    ]
    rows: list[dict[str, float | str]] = []
    for name, total_http_reqs, peak_qps in strategies:
        rows.append(
            {
                "strategy": name,
                "total_http_requests": float(total_http_reqs),
                "effective_ops_synced": float(total_raw_ops if "逐条" in name else coalesced_ops),
                "peak_write_qps": round(peak_qps, 1),
                "reduction_vs_naive_x": round(baseline_qps / peak_qps, 1),
            }
        )
    return rows


def model3_lww_clock_skew_data_loss(
    sigma_loose_s: float = 60.0,  # 弱 NTP / 手机未同步时钟标准差 60 s
    sigma_tight_s: float = 5.0,   # 常规移动 NTP 时钟标准差 5 s
    real_gaps_s: tuple[float, ...] = (5.0, 15.0, 30.0, 60.0, 180.0),
) -> list[dict[str, float]]:
    """核算双端并发编辑采用物理壁钟 LWW 时，后发新写入被时钟快走的旧写入静默覆盖的概率 P(T_A > T_B) = P(e_A - e_B > delta_t)。"""
    # 若两端独立时钟偏差 ~ N(0, sigma^2)，则差值 (e_A - e_B) ~ N(0, 2 * sigma^2)
    diff_std_loose = math.sqrt(2.0) * sigma_loose_s
    diff_std_tight = math.sqrt(2.0) * sigma_tight_s
    rows: list[dict[str, float]] = []
    for dt in real_gaps_s:
        p_loss_loose = _normal_cdf(-dt / diff_std_loose) * 100.0
        p_loss_tight = _normal_cdf(-dt / diff_std_tight) * 100.0
        rows.append(
            {
                "real_edit_gap_s": dt,
                "lost_update_prob_sigma5s_pct": round(p_loss_tight, 2),
                "lost_update_prob_sigma60s_pct": round(p_loss_loose, 2),
            }
        )
    return rows


def model4_sqlite_wal_checkpoint_growth(
    page_size_bytes: int = 4096,
    frame_header_bytes: int = 24,
    wal_header_bytes: int = 32,
    autocheckpoint_pages: int = 1000,
    write_pages_per_sec: float = 25.0,      # ~100 KiB/s 高频离线写
    moderate_pages_per_sec: float = 10.0,   # ~40 KiB/s 中频离线写
    blocked_minutes: tuple[float, ...] = (0.0, 10.0, 30.0, 60.0),
) -> list[dict[str, float]]:
    """核算 SQLite WAL 在默认 1000 页自动 checkpoint vs 长读事务阻塞 checkpoint 10/30/60 分钟时的 -wal 文件体积（MiB，对比中频 10 页/s 与高频 25 页/s）。"""
    frame_bytes = page_size_bytes + frame_header_bytes
    baseline_mib = (wal_header_bytes + autocheckpoint_pages * frame_bytes) / (1024.0 * 1024.0)
    rows: list[dict[str, float]] = []
    for mins in blocked_minutes:
        if mins == 0.0:
            pages_hi = float(autocheckpoint_pages)
            pages_mid = float(autocheckpoint_pages)
        else:
            pages_hi = max(float(autocheckpoint_pages), write_pages_per_sec * mins * 60.0)
            pages_mid = max(float(autocheckpoint_pages), moderate_pages_per_sec * mins * 60.0)
        wal_mib_hi = (wal_header_bytes + pages_hi * frame_bytes) / (1024.0 * 1024.0)
        wal_mib_mid = (wal_header_bytes + pages_mid * frame_bytes) / (1024.0 * 1024.0)
        rows.append(
            {
                "reader_block_min": mins,
                "wal_frames": round(pages_hi, 0),
                "wal_size_moderate_mib": round(wal_mib_mid, 2),
                "wal_size_mib": round(wal_mib_hi, 2),
                "growth_vs_healthy_x": round(wal_mib_hi / baseline_mib, 1),
            }
        )
    return rows


def model5_crdt_metadata_vs_snapshot_compaction(
    active_doc_kib: float = 20.0,
    bytes_per_op_metadata: int = 32,
    compacted_overhead_ratio: float = 1.30,
    op_counts: tuple[int, ...] = (1_000, 10_000, 50_000, 200_000),
) -> list[dict[str, float]]:
    """对比离线协同文档（20 KiB 有效正文）在累计 1k..200k 次字符增删操作下，未压缩 CRDT 历史墓碑体积 vs 定期快照压缩后体积（KiB）。"""
    compacted_kib = active_doc_kib * compacted_overhead_ratio  # 26.0 KiB
    rows: list[dict[str, float]] = []
    for ops in op_counts:
        uncompacted_kib = active_doc_kib + (ops * bytes_per_op_metadata) / 1024.0
        saving_pct = (1.0 - compacted_kib / uncompacted_kib) * 100.0
        rows.append(
            {
                "cumulative_ops": float(ops),
                "uncompacted_crdt_kib": round(uncompacted_kib, 2),
                "compacted_snapshot_kib": round(compacted_kib, 2),
                "bloat_vs_active_doc_x": round(uncompacted_kib / active_doc_kib, 1),
                "size_saved_pct": round(saving_pct, 2),
            }
        )
    return rows


def run_all() -> dict[str, object]:
    return {
        "model1_browser_storage_quota": model1_browser_storage_quota(),
        "model2_offline_queue_replay_storm": model2_offline_queue_replay_storm(),
        "model3_lww_clock_skew_data_loss": model3_lww_clock_skew_data_loss(),
        "model4_sqlite_wal_checkpoint_growth": model4_sqlite_wal_checkpoint_growth(),
        "model5_crdt_metadata_vs_snapshot_compaction": model5_crdt_metadata_vs_snapshot_compaction(),
    }


def selftest() -> None:
    res = run_all()
    m1 = res["model1_browser_storage_quota"]
    assert m1[0]["nominal_origin_quota_gib"] == 38.4 and m1[3]["nominal_origin_quota_gib"] == 9.6
    assert m1[4]["nominal_origin_quota_gib"] == 6.4

    m2 = res["model2_offline_queue_replay_storm"]
    assert m2[0]["peak_write_qps"] == 2000000.0 and m2[1]["peak_write_qps"] == 100000.0
    assert abs(m2[2]["peak_write_qps"] - 8333.3) < 0.2 and m2[3]["reduction_vs_naive_x"] == 1200.0

    m3 = res["model3_lww_clock_skew_data_loss"]
    assert abs(m3[0]["lost_update_prob_sigma60s_pct"] - 47.65) < 0.1
    assert abs(m3[0]["lost_update_prob_sigma5s_pct"] - 23.98) < 0.1
    assert abs(m3[3]["lost_update_prob_sigma60s_pct"] - 23.98) < 0.1

    m4 = res["model4_sqlite_wal_checkpoint_growth"]
    assert abs(m4[0]["wal_size_mib"] - 3.93) < 0.05
    assert abs(m4[1]["wal_size_moderate_mib"] - 23.57) < 0.02
    assert abs(m4[2]["wal_size_moderate_mib"] - 70.72) < 0.02
    assert abs(m4[3]["wal_size_mib"] - 353.62) < 0.05 and abs(m4[3]["growth_vs_healthy_x"] - 90.0) < 0.5

    m5 = res["model5_crdt_metadata_vs_snapshot_compaction"]
    assert abs(m5[1]["uncompacted_crdt_kib"] - 332.5) < 0.1
    assert abs(m5[3]["uncompacted_crdt_kib"] - 6270.0) < 0.1
    assert abs(m5[3]["size_saved_pct"] - 99.59) < 0.05
    print("SELFTEST PASS: all 5 EDGE-16 models verified.")


def main() -> int:
    parser = argparse.ArgumentParser(description="EDGE-16 calculation models")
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
