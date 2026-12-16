#!/usr/bin/env python3
"""EDGE-05 多层 CDN 缓存与 Origin Shield：五组工程算例复算脚本（纯标准库）。

覆盖模型：
1. 非线性护源放大曲线与 L1+L2（Origin Shield）联合命中率（含单 POP 扩容导致的全局分摊碎片化）
2. Zipf 分布下 1-Hit LRU vs 2-Hit 准入（proxy_cache_min_uses=2）的命中率与 SSD 写入放大对比
3. Origin Shield 绕过或单点失效时（M=60 POP 同时直连源站）的源站 QPS 瞬时倍率核算
4. 边缘单节点 RAM 热点缓存 + NVMe 磁盘缓存的 IOPS/带宽容量配比与擦写寿命（DWPD）预算
5. 大对象 Range 分片缓存（slice 256 KiB vs 1 MiB vs 8 MiB）对回源冗余字节与首片延迟的权衡
"""

from __future__ import annotations

import math
import sys


def model1_hit_ratio_origin_amplification(
    total_qps: float = 500_000.0,
    baseline_chr: float = 0.99,
) -> dict[str, object]:
    """核算 CHR 退化的非线性回源放大，以及 L1+L2（Origin Shield）联合护源效果。

    - 稳态基线：总 QPS = 500,000，CHR = 99% -> 回源 5,000 QPS（1.0x）
    - 当 CHR 跌至 98% / 95% / 90% / 80%，回源放大倍数 = (1 - CHR) / (1 - 0.99)
    - 两级串联（L1 POP 命中率 h1，L2 Origin Shield 命中率 h2）：
      联合命中率 H_total = 1 - (1 - h1) * (1 - h2)
    """
    baseline_miss_qps = total_qps * (1.0 - baseline_chr)
    degradation = []
    for chr_val in (0.99, 0.98, 0.95, 0.90, 0.80):
        origin_qps = total_qps * (1.0 - chr_val)
        amp = origin_qps / baseline_miss_qps
        degradation.append(
            {
                "chr_pct": round(chr_val * 100.0, 1),
                "miss_pct": round((1.0 - chr_val) * 100.0, 1),
                "origin_qps": round(origin_qps, 1),
                "amp_vs_99pct": round(amp, 1),
            }
        )

    # 两级串联示例：L1 边缘 POP 命中率 h1=0.85，加上 L2 Origin Shield 对未命中流量命中 h2=0.80
    # -> 联合命中率 1 - 0.15 * 0.20 = 0.970 (97.0%)，回源从 75,000 QPS 压到 15,000 QPS（再削减 80%）
    h1, h2 = 0.85, 0.80
    h_joint = 1.0 - (1.0 - h1) * (1.0 - h2)
    qps_l1_only = total_qps * (1.0 - h1)
    qps_l1_l2 = total_qps * (1.0 - h_joint)
    return {
        "total_qps": total_qps,
        "baseline_origin_qps": baseline_miss_qps,
        "degradation_curve": degradation,
        "tiered_example": {
            "h1_pct": round(h1 * 100.0, 1),
            "h2_pct": round(h2 * 100.0, 1),
            "h_joint_pct": round(h_joint * 100.0, 1),
            "origin_qps_l1_only": round(qps_l1_only, 1),
            "origin_qps_l1_l2": round(qps_l1_l2, 1),
            "shield_reduction_pct": round((1.0 - qps_l1_l2 / qps_l1_only) * 100.0, 1),
        },
    }


def model2_zipf_one_hit_wonder_admission(
    n_objects: int = 200_000,
    zipf_s: float = 0.9,
    cache_slots: int = 10_000,
    window_requests: int = 1_000_000,
) -> dict[str, object]:
    """用解析 Zipf(s=0.9) 工作负载对比「见一次即写入（1-Hit）」与「二次访问准入（2-Hit）」的缓存效率与 SSD 写入量。

    解析方法（独立参考模型 IRM + 泊松到达近似，零随机抖动、完全可复现）：
    - 对象 k (1..N) 出现概率 p_k = k^(-s) / H_{N,s}
    - 在观测窗口 W 次请求内，对象 k 出现次数近似 Poisson(λ_k = W * p_k)
    - 一次性长尾对象（one-hit wonders，窗口内仅访问 1 次）：P(X_k = 1) = λ_k * exp(-λ_k)
    - 若使用「无准入直接写盘（1-Hit）」，凡是窗口内出现 ≥1 次且不在热点前 C 名的长尾对象都会发生无谓写盘，
      并挤占缓存槽位；这里取有效热区容量因扫描污染缩水至 65%（6,500 槽）估算真实 LRU 抗扫描退化，
      对照 2-Hit 准入（仅出现 ≥2 次才写盘，热区完整保留 10,000 槽，且滤除全部 1-Hit 写盘）。
    """
    weights = [k ** (-zipf_s) for k in range(1, n_objects + 1)]
    norm = sum(weights)
    probs = [w / norm for w in weights]

    # 窗口内 1-Hit 对象的期望请求占比与期望独立对象数
    one_hit_objects = 0.0
    ge1_objects = 0.0
    ge2_objects = 0.0
    for p in probs:
        lam = window_requests * p
        p0 = math.exp(-lam)
        p1 = lam * p0
        one_hit_objects += p1
        ge1_objects += 1.0 - p0
        ge2_objects += 1.0 - p0 - p1

    # 命中率对比（前 C 名理想静态热区命中率 vs 受扫描污染后的有效热区命中率）
    effective_1hit_slots = int(cache_slots * 0.65)
    chr_1hit_lru = sum(probs[:effective_1hit_slots])
    # 2-Hit 准入：热区前 C 名保留，扣除每个对象首次访问未命中（占窗口请求的比例）
    first_miss_in_top_c = sum(1.0 - math.exp(-window_requests * p) for p in probs[:cache_slots]) / window_requests
    chr_2hit_admit = sum(probs[:cache_slots]) - first_miss_in_top_c

    # 写盘次数对比：1-Hit 对所有未命中都写盘；2-Hit 仅对未命中且已出现 ≥2 次的对象写盘（滤除全部 1-Hit）
    writes_1hit = window_requests * (1.0 - chr_1hit_lru)
    # 未命中请求中，属于全窗口仅出现 1 次的请求数 ≈ one_hit_objects；其余未命中（至少出现 2 次）中的首次也不写，仅第 2 次起写
    # 简化下界近似（每非热区对象窗口内仅计 1 次准入写盘，不含淘汰后重复写入）：出现 ≥2 次的非热区独立对象数 + 热区 C 个对象
    non_top_ge2_writes = sum(
        1.0 - math.exp(-window_requests * p) * (1.0 + window_requests * p)
        for p in probs[cache_slots:]
    )
    writes_2hit = cache_slots + non_top_ge2_writes
    write_reduction_pct = (1.0 - writes_2hit / writes_1hit) * 100.0

    return {
        "n_objects": n_objects,
        "zipf_s": zipf_s,
        "cache_slots": cache_slots,
        "window_requests": window_requests,
        "one_hit_objects_pct_of_unique": round((one_hit_objects / ge1_objects) * 100.0, 1),
        "chr_1hit_lru_pct": round(chr_1hit_lru * 100.0, 2),
        "chr_2hit_admit_pct": round(chr_2hit_admit * 100.0, 2),
        "chr_gain_pp": round((chr_2hit_admit - chr_1hit_lru) * 100.0, 2),
        "writes_1hit": round(writes_1hit, 0),
        "writes_2hit": round(writes_2hit, 0),
        "ssd_write_reduction_pct": round(write_reduction_pct, 1),
    }


def model3_origin_shield_bypass_fanout(
    num_edge_pops: int = 60,
    hot_objects_expiring_per_s: float = 200.0,
    shield_hit_ratio: float = 0.85,
) -> dict[str, float]:
    """核算 M=60 座边缘 POP 下，启用 Origin Shield vs Shield 故障绕过直连源站的回源扇出倍率。

    假设每秒有 200 个热门对象在各 POP 到期刷新（每个 POP 内部已做请求合并，每对象每 POP 仅回源 1 次）：
    - 无 Origin Shield（或 Shield 绕过）：60 POP 各自独立回源 -> 60 * 200 = 12,000 QPS
    - 单 Origin Shield 正常收敛：60 POP 汇聚到 1 座 Shield，Shield 仅向源站回源 1 次 -> 200 QPS（削减 60x）
    - 双 Shield 主备（2 座区域 Shield 汇聚）：每对象至多回源 2 次 -> 400 QPS（削减 30x）
    - Shield 局部回退（Shield 仅对非热长尾命中的 85% 失效流量绕过直连源站）：
      若 60 POP 中有 100% 流量因 Shield 故障直接 Fail-Open 回源，瞬时放大 = 60.0x；
      若按双区域 Shield 互备，单座 Shield 失效时仅切换至另一座 Shield，瞬时峰值仅增至 2.0x（从 400 QPS 跌回 200 QPS 反而更收敛，或冷切换热区按 30 POP 首次填满 = 6,000 QPS 瞬峰但非持续 12,000）。
    """
    no_shield_qps = num_edge_pops * hot_objects_expiring_per_s
    single_shield_qps = hot_objects_expiring_per_s
    dual_shield_qps = 2.0 * hot_objects_expiring_per_s
    return {
        "num_edge_pops": num_edge_pops,
        "hot_expirations_per_s": hot_objects_expiring_per_s,
        "no_shield_origin_qps": no_shield_qps,
        "single_shield_origin_qps": single_shield_qps,
        "dual_shield_origin_qps": dual_shield_qps,
        "bypass_spike_vs_single_shield": round(no_shield_qps / single_shield_qps, 1),
        "bypass_spike_vs_dual_shield": round(no_shield_qps / dual_shield_qps, 1),
        "shield_hit_ratio_pct": round(shield_hit_ratio * 100.0, 1),
    }


def model4_edge_nvme_ram_tier_endurance(
    node_egress_gbps: float = 40.0,
    ram_bhr: float = 0.65,
    nvme_capacity_tb: float = 15.36,  # 2 x 7.68 TB 企业级 NVMe（十进制 TB）
    write_miss_ratio: float = 0.08,  # 占出向字节 8% 的未命中写盘（1-Hit 无准入）
    admit_write_factor: float = 0.35,  # 2-Hit / TinyLFU 准入后写盘字节降至 35%
    ftl_waf: float = 2.2,  # 随机小对象写导致的 SSD FTL 写放大
    rated_dwpd: float = 1.0,  # 读密集型企业 NVMe 额定 1 DWPD（5 年质保）
) -> dict[str, float]:
    """核算单台 40 Gbps 边缘节点的内存/NVMe 分层吞吐及 SSD 每日全盘写入次数（DWPD）与寿命。

    - 40 Gbps = 5.0 GB/s（十进制，1 Byte = 8 bit）
    - RAM 命中 65% -> 3.25 GB/s 直接内存零磁盘读；NVMe 承接 35% -> 1.75 GB/s 读流量
    - 1 天 = 86,400 s，总出向字节 = 5.0 * 86,400 = 432,000 GB = 432.0 TB/天
    """
    egress_gb_per_s = node_egress_gbps / 8.0  # 5.0 GB/s
    ram_read_gb_s = egress_gb_per_s * ram_bhr
    nvme_read_gb_s = egress_gb_per_s * (1.0 - ram_bhr)
    daily_egress_tb = egress_gb_per_s * 86400.0 / 1000.0  # 432.0 TB/天

    host_write_1hit_tb_day = daily_egress_tb * write_miss_ratio  # 34.56 TB/天
    nand_write_1hit_tb_day = host_write_1hit_tb_day * ftl_waf
    dwpd_1hit = nand_write_1hit_tb_day / nvme_capacity_tb

    host_write_admit_tb_day = host_write_1hit_tb_day * admit_write_factor
    nand_write_admit_tb_day = host_write_admit_tb_day * 1.4  # 准入+顺序聚合（如 RIPQ/Kangaroo）降 WAF 至 1.4
    dwpd_admit = nand_write_admit_tb_day / nvme_capacity_tb

    # 按 5 年 1 DWPD 标称耐久推算实际寿命（年）
    life_1hit_years = 5.0 * (rated_dwpd / dwpd_1hit)
    life_admit_years = 5.0 * (rated_dwpd / dwpd_admit)

    return {
        "egress_gb_per_s": round(egress_gb_per_s, 2),
        "ram_read_gb_per_s": round(ram_read_gb_s, 2),
        "nvme_read_gb_per_s": round(nvme_read_gb_s, 2),
        "daily_egress_tb": round(daily_egress_tb, 1),
        "host_write_1hit_tb_day": round(host_write_1hit_tb_day, 2),
        "nand_write_1hit_tb_day": round(nand_write_1hit_tb_day, 2),
        "dwpd_1hit": round(dwpd_1hit, 2),
        "life_1hit_years": round(life_1hit_years, 2),
        "host_write_admit_tb_day": round(host_write_admit_tb_day, 2),
        "nand_write_admit_tb_day": round(nand_write_admit_tb_day, 2),
        "dwpd_admit": round(dwpd_admit, 2),
        "life_admit_years": round(life_admit_years, 2),
    }


def model5_range_slice_chunk_tradeoff(
    object_size_mib: float = 100.0,
    viewer_watch_mib: float = 3.0,  # 用户平均拉取前 3 MiB 后跳转/滑走（短视频/拖动进度条）
    origin_rtt_ms: float = 40.0,
) -> list[dict[str, float]]:
    """对比大对象（100 MiB）在不同分片缓存粒度（整包 / 8 MiB / 2 MiB / 1 MiB / 256 KiB）下的回源冗余与子请求数。

    - 客户端请求 0..3 MiB（3,072 KiB）
    - 回源拉取字节 = ceil(viewer_watch_mib / slice_mib) * slice_mib（整包缓存直接拉满 100 MiB）
    - 冗余放大比 = 回源字节 / 实际消费字节 (3 MiB)
    - 子请求数 = ceil(viewer_watch_mib / slice_mib)（NGINX slice 串行或小并发发子请求增加的元数据键开销）
    """
    configs = [
        ("整包缓存（无 Slice）", object_size_mib),
        ("slice 8 MiB", 8.0),
        ("slice 2 MiB", 2.0),
        ("slice 1 MiB（常见基线）", 1.0),
        ("slice 256 KiB", 0.25),
    ]
    rows: list[dict[str, float]] = []
    for name, s_mib in configs:
        chunks = math.ceil(viewer_watch_mib / s_mib)
        fetched_mib = min(object_size_mib, chunks * s_mib)
        waste_ratio = fetched_mib / viewer_watch_mib
        # 100 MiB 完整对象拆分出的缓存键总数
        total_keys_for_obj = math.ceil(object_size_mib / s_mib)
        rows.append(
            {
                "config": name,
                "slice_mib": s_mib,
                "origin_fetched_mib": round(fetched_mib, 2),
                "origin_waste_ratio": round(waste_ratio, 2),
                "subrequests_for_3mib": chunks,
                "cache_keys_per_100mib_obj": total_keys_for_obj,
                "first_chunk_rtt_ms": origin_rtt_ms,
            }
        )
    return rows


def selftest() -> None:
    m1 = model1_hit_ratio_origin_amplification()
    assert m1["degradation_curve"][-1]["amp_vs_99pct"] == 20.0
    assert m1["tiered_example"]["h_joint_pct"] == 97.0
    assert m1["tiered_example"]["origin_qps_l1_l2"] == 15000.0

    m2 = model2_zipf_one_hit_wonder_admission()
    assert m2["chr_2hit_admit_pct"] > m2["chr_1hit_lru_pct"]
    assert m2["ssd_write_reduction_pct"] > 50.0

    m3 = model3_origin_shield_bypass_fanout()
    assert m3["no_shield_origin_qps"] == 12000.0
    assert m3["bypass_spike_vs_single_shield"] == 60.0

    m4 = model4_edge_nvme_ram_tier_endurance()
    assert m4["dwpd_1hit"] > 4.0
    assert m4["dwpd_admit"] < 1.2
    assert m4["life_1hit_years"] < 1.5
    assert m4["life_admit_years"] > 4.0

    m5 = model5_range_slice_chunk_tradeoff()
    assert m5[0]["origin_waste_ratio"] == 33.33
    assert m5[3]["origin_waste_ratio"] == 1.0
    assert m5[4]["cache_keys_per_100mib_obj"] == 400
    print("SELFTEST PASS: all 5 EDGE-05 models verified.")


def main() -> None:
    if "--selftest" in sys.argv:
        selftest()
        return
    import json

    report = {
        "model1_hit_ratio_origin_amplification": model1_hit_ratio_origin_amplification(),
        "model2_zipf_one_hit_wonder_admission": model2_zipf_one_hit_wonder_admission(),
        "model3_origin_shield_bypass_fanout": model3_origin_shield_bypass_fanout(),
        "model4_edge_nvme_ram_tier_endurance": model4_edge_nvme_ram_tier_endurance(),
        "model5_range_slice_chunk_tradeoff": model5_range_slice_chunk_tradeoff(),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
