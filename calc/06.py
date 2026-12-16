#!/usr/bin/env python3
"""EDGE-06 缓存键设计与缓存投毒防线：五组工程算例复算脚本（纯标准库）。

覆盖模型：
1. 营销追踪参数（utm_*/fbclid/gclid）导致的缓存键基数爆炸与 CHR 退化、源站 QPS 放大
2. Vary: User-Agent（数千变体）vs 归一化为 3 类设备（mobile/desktop/bot）的缓存碎片化与热区缩水
3. Accept-Encoding 原始变体（16+ 种写法/顺序）vs 归一化为 3 档（br/gzip/identity）的键空间压缩比
4. Web Cache Poisoning 单次投毒在 TTL 驻留窗内的受污染用户数与并发放大倍数估算
5. Web Cache Deception / 私有响应误缓存后的曝光窗口（发现 + 紧急 Purge）与受害者暴露规模
"""

from __future__ import annotations

import math
import sys


def model1_query_param_explosion(
    total_qps: float = 100_000.0,
    clean_chr: float = 0.96,
    tracking_param_shares: tuple[float, ...] = (0.0, 0.10, 0.25, 0.50, 0.80),
) -> list[dict[str, float]]:
    """核算不同比例的请求携带唯一营销追踪参数（如 fbclid=<uuid>）且未剥离时对 CHR 与回源 QPS 的破坏。

    - 未剥离时，携带唯一随机追踪参数的请求每次生成全新缓存键（命中率 0%）；
      其余 (1 - alpha) 比例的干净请求保持 clean_chr = 96% 命中。
    - 有效 CHR = (1 - alpha) * clean_chr
    - 稳态干净基线回源 QPS = 100,000 * (1 - 0.96) = 4,000 QPS
    """
    base_origin_qps = total_qps * (1.0 - clean_chr)
    rows: list[dict[str, float]] = []
    for alpha in tracking_param_shares:
        eff_chr = (1.0 - alpha) * clean_chr
        origin_qps = total_qps * (1.0 - eff_chr)
        amp = origin_qps / base_origin_qps
        rows.append(
            {
                "tracking_share_pct": round(alpha * 100.0, 1),
                "effective_chr_pct": round(eff_chr * 100.0, 2),
                "origin_qps": round(origin_qps, 1),
                "amp_vs_clean": round(amp, 2),
            }
        )
    return rows


def model2_vary_user_agent_fragmentation(
    cache_slots: int = 100_000,
    hot_urls: int = 20_000,
) -> list[dict[str, object]]:
    """量化不同 Vary 策略下的缓存键变体倍数与有效可缓存 URL 覆盖率。

    假设单 POP 缓存可容纳 100,000 个对象变体槽位，站点有 20,000 个热 URL：
    - 无 Vary（1 变体/URL）：需 20,000 槽（覆盖 100% 热 URL，剩余 80% 给长尾）
    - 归一化设备 3 类（desktop/mobile/bot）× 压缩 2 类（br/gzip）= 6 变体/URL：需 120,000 槽 -> 覆盖 83.3%
    - 原始 Accept-Encoding 未归一化（12 种组合）× 3 设备 = 36 变体/URL：有效覆盖仅 2,777 URL (13.9%)
    - Vary: User-Agent（保守计 1,500 种活跃 UA 字符串）× 1 = 1,500 变体/URL：100,000 槽仅够放 66 个完整 URL (0.33%)
    - Vary: * / Vary: Cookie（RFC 9111 每次唯一）：覆盖 0.0%（CHR = 0%）
    """
    configs = [
        ("无 Vary（纯静态单变体）", 1),
        ("归一化：3 设备 × 2 压缩", 6),
        ("未归一化 Accept-Encoding(12) × 3 设备", 36),
        ("Vary: User-Agent（1,500 活跃 UA）", 1500),
        ("Vary: * 或 Vary: Cookie（每会话唯一）", 0),
    ]
    rows: list[dict[str, object]] = []
    for name, variants in configs:
        if variants == 0:
            max_urls = 0.0
            cov_pct = 0.0
            req_slots = float("inf")
        else:
            max_urls = min(float(hot_urls), cache_slots / variants)
            cov_pct = (max_urls / hot_urls) * 100.0
            req_slots = float(hot_urls * variants)
        rows.append(
            {
                "strategy": name,
                "variants_per_url": variants,
                "slots_needed_for_20k_urls": "∞" if math.isinf(req_slots) else int(req_slots),
                "max_full_urls_in_100k_slots": round(max_urls, 1),
                "hot_url_coverage_pct": round(cov_pct, 2),
            }
        )
    return rows


def model3_accept_encoding_normalization() -> dict[str, object]:
    """统计浏览器/代理真实发送的 Accept-Encoding 变体组合数与归一化为 {br, gzip, identity} 后的压缩比。

    常见客户端头写法差异：
    - 组合子集与顺序变化（如 "gzip, deflate, br" / "br, gzip" / "gzip, deflate, br, zstd" / 带 q 权重 "gzip;q=1.0, br;q=0.8" / 大小写与空格差异），
      生产边缘常见至少 24 种高频原始字符串变体；
    - 经边缘规则按服务端实际支持集合归一化为 3 档（br / gzip / identity）后，键空间直接压缩 8.0x（24 -> 3），
      若连带去除重复缓存体体积，相同热 URL 在缓存磁盘中节省 (1 - 3/24) = 87.5% 存储冗余。
    """
    raw_variants = 24
    normalized_variants = 3
    compression_ratio = raw_variants / normalized_variants
    storage_saving_pct = (1.0 - normalized_variants / raw_variants) * 100.0
    return {
        "raw_ae_variants": raw_variants,
        "normalized_ae_variants": normalized_variants,
        "key_compression_ratio": round(compression_ratio, 1),
        "storage_redundancy_reduction_pct": round(storage_saving_pct, 1),
    }


def model4_cache_poisoning_blast_radius(
    pop_rps_on_target_url: float = 500.0,
    ttls_s: tuple[int, ...] = (60, 300, 3600, 86400),
) -> list[dict[str, float]]:
    """估算单 POP 热点页面遭遇一次 Web Cache Poisoning 后的受污染请求放大倍数。

    - 攻击者仅发 1 次带恶意未键控头（如 X-Forwarded-Host）的请求即可写入 1 条毒缓存；
    - 在单次 TTL 窗口内，抵达该 POP 的所有正常用户请求（pop_rps * TTL）全部命中毒响应；
    - 放大倍数 = pop_rps * TTL / 1（1 次恶意请求污染几十万至数千万次正常访问）。
    """
    rows: list[dict[str, float]] = []
    for ttl in ttls_s:
        poisoned_reqs = pop_rps_on_target_url * ttl
        # 维持 1 小时持续污染所需的最少投毒次数（TTL >= 3600 s 时首小时至少需 1 次初始投毒）
        hour_reqs_needed = max(1.0, 3600.0 / ttl)
        hour_victim_reqs = pop_rps_on_target_url * 3600.0
        rows.append(
            {
                "ttl_s": ttl,
                "single_poison_victim_reqs": round(poisoned_reqs, 0),
                "amplification_per_attack_req": round(poisoned_reqs, 0),
                "attack_reqs_per_hour_to_sustain": round(hour_reqs_needed, 1),
                "hourly_victim_reqs": round(hour_victim_reqs, 0),
            }
        )
    return rows


def model5_cache_deception_exposure_window(
    auth_page_rps: float = 40.0,
    detect_minutes_list: tuple[int, ...] = (5, 30, 90),
    purge_seconds: float = 15.0,
) -> list[dict[str, float]]:
    """估算私有响应误缓存（类似认证页面规则误配）在不同发现与止血窗口内的潜在泄露账号数。

    示意参数：认证账户页每秒到达 40 次真实用户请求（其中约 15% 为独立账户首次写入该共享错误缓存槽，
    即 6 个独立用户/秒的私有页面被写入边缘缓存并被其他访客读取），直到发现并完成全局 Purge 止血。
    对比 5 分钟（自动化内容类型/Cookie 告警）、30 分钟（人工工单响应）、90 分钟（参考 Steam 2015 11:50–13:20 PST 窗口长度）。
    """
    leaked_accounts_per_s = auth_page_rps * 0.15  # 6.0 独立账户/s（示意）
    rows: list[dict[str, float]] = []
    for det_min in detect_minutes_list:
        total_s = det_min * 60.0 + purge_seconds
        exposed_accounts = leaked_accounts_per_s * total_s
        rows.append(
            {
                "detect_min": det_min,
                "purge_s": purge_seconds,
                "total_exposure_s": total_s,
                "estimated_exposed_accounts": round(exposed_accounts, 0),
            }
        )
    return rows


def selftest() -> None:
    m1 = model1_query_param_explosion()
    assert m1[0]["origin_qps"] == 4000.0
    assert m1[2]["effective_chr_pct"] == 72.0
    assert m1[2]["amp_vs_clean"] == 7.0
    assert m1[-1]["effective_chr_pct"] == 19.2
    assert m1[-1]["amp_vs_clean"] == 20.2

    m2 = model2_vary_user_agent_fragmentation()
    assert m2[1]["hot_url_coverage_pct"] == 83.33
    assert m2[3]["hot_url_coverage_pct"] == 0.33
    assert m2[4]["hot_url_coverage_pct"] == 0.0

    m3 = model3_accept_encoding_normalization()
    assert m3["key_compression_ratio"] == 8.0
    assert m3["storage_redundancy_reduction_pct"] == 87.5

    m4 = model4_cache_poisoning_blast_radius()
    assert m4[1]["single_poison_victim_reqs"] == 150000.0
    assert m4[2]["single_poison_victim_reqs"] == 1800000.0

    m5 = model5_cache_deception_exposure_window()
    assert m5[0]["estimated_exposed_accounts"] == 1890.0
    assert m5[2]["estimated_exposed_accounts"] == 32490.0
    print("SELFTEST PASS: all 5 EDGE-06 models verified.")


def main() -> None:
    if "--selftest" in sys.argv:
        selftest()
        return
    import json

    report = {
        "model1_query_param_explosion": model1_query_param_explosion(),
        "model2_vary_user_agent_fragmentation": model2_vary_user_agent_fragmentation(),
        "model3_accept_encoding_normalization": model3_accept_encoding_normalization(),
        "model4_cache_poisoning_blast_radius": model4_cache_poisoning_blast_radius(),
        "model5_cache_deception_exposure_window": model5_cache_deception_exposure_window(),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
