#!/usr/bin/env python3
"""EDGE-04 边缘 TLS 卸载与 QUIC/HTTP/3：五组工程算例复算脚本（纯标准库）。

覆盖模型：
1. 握手与首字节时间（TTFB）拆解：TLS 1.2 / TLS 1.3 / QUIC 1-RTT / QUIC 0-RTT 在 20/80/200 ms RTT 下对比
2. 边缘证书签名算力与 QUIC 3× 防放大限额：RSA-2048 vs ECDSA P-256 握手 CPU 与证书链体积撞墙核算
3. Session Ticket 密钥（STEK）轮换失步导致的全量握手风暴与单节点 CPU 过载
4. 随机丢包（0%–5%）下 HTTP/2 单 TCP 队头阻塞 vs HTTP/3 多流独立的页面完成耗时仿真
5. UDP 端口被拦截/限速时的协议竞速（Happy Eyeballs / Alt-Svc）回退耗时与综合 P99
"""

from __future__ import annotations

import math
import sys


def model1_handshake_ttfb_breakdown(
    rtts_ms: tuple[float, ...] = (20.0, 80.0, 200.0),
    t_edge_ms: float = 5.0,
) -> dict[str, dict[str, float]]:
    """计算冷启动建连到收到首个 HTTP 响应字节的 TTFB（不含 DNS，含响应回程 1 RTT）。

    公式（客户端发起 SYN/Initial 到收到 HTTP 首字节）：
    - TCP + TLS 1.2 Full: 1 RTT(TCP) + 2 RTT(TLS 1.2) + 1 RTT(HTTP req/resp) + t_edge = 4.0 * RTT + t_edge
    - TCP + TLS 1.3 Full: 1 RTT(TCP) + 1 RTT(TLS 1.3) + 1 RTT(HTTP req/resp) + t_edge = 3.0 * RTT + t_edge
    - QUIC + HTTP/3 1-RTT: 1 RTT(QUIC+TLS1.3) + 1 RTT(HTTP/3 req/resp) + t_edge = 2.0 * RTT + t_edge
    - QUIC + HTTP/3 0-RTT (Resumption): 0 RTT(建连) + 1 RTT(Early-Data req/resp) + t_edge = 1.0 * RTT + t_edge
    """
    out: dict[str, dict[str, float]] = {}
    for rtt in rtts_ms:
        key = f"rtt_{int(rtt)}ms"
        out[key] = {
            "tls12_full_ms": round(4.0 * rtt + t_edge_ms, 1),
            "tls13_full_ms": round(3.0 * rtt + t_edge_ms, 1),
            "quic_1rtt_ms": round(2.0 * rtt + t_edge_ms, 1),
            "quic_0rtt_ms": round(1.0 * rtt + t_edge_ms, 1),
            "quic_1rtt_saving_vs_tls13_ms": round(1.0 * rtt, 1),
            "quic_0rtt_saving_vs_tls13_ms": round(2.0 * rtt, 1),
        }
    return out


def model2_ecdsa_vs_rsa_and_amplification() -> dict[str, object]:
    """核算 RSA-2048 vs ECDSA P-256 的边缘签名算力（示意基准）及 QUIC 3x 防放大上限。

    RFC 9000 §8.1 规定：在客户端地址未验证前，服务端发送总字节上限 = 3 * 收到客户端 Initial 字节数。
    客户端最小 QUIC Initial 报文填充为 1,200 B -> 服务端首轮发包硬上限 = 3,600 B。
    """
    client_initial_bytes = 1200
    amp_limit_bytes = 3 * client_initial_bytes  # 3,600 B

    # 典型服务端首飞（ServerHello + EncryptedExtensions + Certificate 链 + CertVerify + Finished + QUIC 帧头）
    certs = {
        "ecdsa_p256_compact_chain": {
            "sign_us_per_core": 35.0,  # 示意基准：现代 x86_64 单核 ECDSA P-256 签名约 35 us (~28,571 ops/s)
            "flight_bytes": 2450,  # 叶证书 + 中间证书（ECDSA 体积紧凑）+ 握手帧
        },
        "rsa_2048_standard_chain": {
            "sign_us_per_core": 420.0,  # 示意基准：单核 RSA-2048 私钥签名约 420 us (~2,381 ops/s)
            "flight_bytes": 3350,  # 刚好擦边落在 3,600 B 内
        },
        "rsa_4096_or_bloated_chain": {
            "sign_us_per_core": 2500.0,  # 示意基准：单核 RSA-4096 约 2,500 us (400 ops/s)
            "flight_bytes": 4650,  # 超出 3,600 B 防放大上限，被迫多等 1 RTT 地址验证
        },
    }
    res: dict[str, dict[str, object]] = {}
    for k, v in certs.items():
        cps_per_core = 1_000_000.0 / v["sign_us_per_core"]
        exceeds = v["flight_bytes"] > amp_limit_bytes
        res[k] = {
            "sign_us": v["sign_us_per_core"],
            "handshakes_per_sec_per_core": round(cps_per_core, 1),
            "server_flight_bytes": v["flight_bytes"],
            "amp_limit_bytes": amp_limit_bytes,
            "exceeds_3x_limit": exceeds,
            "extra_rtt_penalty": 1 if exceeds else 0,
        }
    res["ecdsa_vs_rsa2048_speedup"] = round(420.0 / 35.0, 2)
    return res


def model3_ticket_key_desync_cpu_storm(
    total_cps: float = 120_000.0,
    normal_resumption_rate: float = 0.70,
    full_hs_cpu_ms: float = 0.45,  # 全量握手（含非对称签名与密钥交换，示意 RSA 混合配置）单核 CPU ms
    resume_hs_cpu_ms: float = 0.04,  # 票据复用对称解密单核 CPU ms
    pop_tls_cores: float = 32.0,
) -> dict[str, dict[str, float]]:
    """计算跨节点/跨 POP 的 Session Ticket 密钥（STEK）轮换失步时的 CPU 尖峰。

    场景：
    - 稳态同步：复用率 70%，仅 30% 走全量握手
    - 局部失步（一半节点未同步新密钥）：复用率跌至 35%
    - 全量失效（重启随机密钥或轮换脚本清空旧密钥）：复用率跌至 0%
    """
    scenarios = {
        "synced_70pct_resumption": normal_resumption_rate,
        "partial_desync_35pct": 0.35,
        "full_desync_0pct": 0.0,
    }
    out: dict[str, dict[str, float]] = {}
    for name, r in scenarios.items():
        full_cps = total_cps * (1.0 - r)
        resume_cps = total_cps * r
        # 所需 CPU 核心数 = (full_cps * full_hs_cpu_ms + resume_cps * resume_hs_cpu_ms) / 1000
        cores_needed = (full_cps * full_hs_cpu_ms + resume_cps * resume_hs_cpu_ms) / 1000.0
        util_pct = (cores_needed / pop_tls_cores) * 100.0
        out[name] = {
            "resumption_pct": round(r * 100.0, 1),
            "full_hs_cps": round(full_cps, 1),
            "cores_needed": round(cores_needed, 2),
            "cpu_util_pct": round(util_pct, 1),
        }
    return out


def model4_h2_hol_vs_h3_under_loss(
    n_streams: int = 8,
    pkts_per_stream: int = 12,
    rtt_ms: float = 80.0,
    loss_rates: tuple[float, ...] = (0.0, 0.005, 0.01, 0.02, 0.05),
) -> list[dict[str, float]]:
    """解析对比随机独立丢包下 HTTP/2（单 TCP 连接共享 HOL 阻塞）与 HTTP/3（多流独立恢复）的页面完成耗时。

    示意简化解析模型（设每个页面并行拉取 8 个关键资源流，每流 12 个数据包，合计 96 包，单次丢包恢复增加 1.5 RTT 排队/重传惩罚）：
    - HTTP/2（单 TCP 流）：任意 1 个流丢包都冻结全部 8 条流的交付窗口；总期望丢包事件数 E_loss_total = N * K * p，
      按每轮重传恢复阻塞全连接，期望额外 HOL 延迟 = E_loss_total * (0.75 * RTT)（系数 0.75 计入并发丢包合并与快速重传）
    - HTTP/3（QUIC 独立流）：各流独立重传，某条流至少丢 1 包的概率 P_s = 1 - (1-p)^K，
      整页等待全部 N 条流完成的最大重传轮次近似取单流期望重传轮次之和的极值因子：
      t_base + RTT * (1 - (1-p)^(N*K)) * (1 + K * p)
    基准无丢包传输时间 t_base = 2.0 * RTT（1 RTT 握手 + 1 RTT 传输，假设带宽不成为瓶颈）= 160 ms。
    """
    t_base = 2.0 * rtt_ms
    rows: list[dict[str, float]] = []
    for p in loss_rates:
        total_pkts = n_streams * pkts_per_stream
        # H2: 全连接串行化 HOL 惩罚随总包数 N*K 线性放大
        h2_extra = total_pkts * p * (0.75 * rtt_ms)
        h2_ms = t_base + h2_extra

        # H3: 仅受自身丢包的流等待 1 个 RTT 重传；8 条流中「最慢那条流」的期望额外重传轮数（按二项分布精确求 max(X_1..X_N)）
        if p == 0.0:
            exp_max_losses = 0.0
        else:
            # 单流丢包数 X ~ Binomial(K, p)，求 E[max_{i=1..N} X_i] = sum_{m=1..K} (1 - P(X < m)^N)
            cdf = []
            acc = 0.0
            for m in range(pkts_per_stream + 1):
                pmf = math.comb(pkts_per_stream, m) * (p**m) * ((1.0 - p) ** (pkts_per_stream - m))
                acc += pmf
                cdf.append(acc)
            exp_max_losses = sum(1.0 - (cdf[m - 1] ** n_streams) for m in range(1, pkts_per_stream + 1))
        h3_extra = exp_max_losses * rtt_ms
        h3_ms = t_base + h3_extra
        speedup_pct = ((h2_ms - h3_ms) / h2_ms) * 100.0 if h2_ms > 0 else 0.0
        rows.append(
            {
                "loss_pct": round(p * 100.0, 2),
                "h2_page_ms": round(h2_ms, 1),
                "h3_page_ms": round(h3_ms, 1),
                "h3_saving_pct": round(speedup_pct, 1),
            }
        )
    return rows


def model5_udp_block_fallback_racing(
    rtt_ms: float = 60.0,
    udp_block_rates: tuple[float, ...] = (0.0, 0.05, 0.10, 0.25),
    race_delay_ms: float = 150.0,
    serial_timeout_ms: float = 2000.0,
) -> list[dict[str, float]]:
    """核算企业防火墙拦截 UDP 443 时，串行超时回退 vs 并行协议竞速（Racing）对首连 P95/均值延迟的影响。

    - QUIC 正常耗时 = 2.0 * RTT + 5 = 125 ms
    - TCP+TLS 1.3 正常耗时 = 3.0 * RTT + 5 = 185 ms
    - 串行回退（等 QUIC 超时 2,000 ms 后才发 TCP）：UDP 阻塞路径耗时 = 2,000 + 185 = 2,185 ms
    - 协议竞速（发 QUIC 后等待 race_delay = 150 ms 未成功即并行发 TCP）：UDP 阻塞路径耗时 = 150 + 185 = 335 ms
    """
    t_h3 = 2.0 * rtt_ms + 5.0
    t_h2 = 3.0 * rtt_ms + 5.0
    t_serial_fail = serial_timeout_ms + t_h2
    t_race_fail = race_delay_ms + t_h2

    rows: list[dict[str, float]] = []
    for b in udp_block_rates:
        mean_serial = (1.0 - b) * t_h3 + b * t_serial_fail
        mean_race = (1.0 - b) * t_h3 + b * t_race_fail
        # 当拦截率 >= 5% 时，P95 必然落入被拦截分位
        p95_serial = t_serial_fail if b >= 0.05 else t_h3
        p95_race = t_race_fail if b >= 0.05 else t_h3
        rows.append(
            {
                "udp_block_pct": round(b * 100.0, 1),
                "mean_serial_ms": round(mean_serial, 1),
                "mean_race_ms": round(mean_race, 1),
                "p95_serial_ms": round(p95_serial, 1),
                "p95_race_ms": round(p95_race, 1),
            }
        )
    return rows


def selftest() -> None:
    m1 = model1_handshake_ttfb_breakdown()
    assert m1["rtt_80ms"]["tls12_full_ms"] == 325.0
    assert m1["rtt_80ms"]["tls13_full_ms"] == 245.0
    assert m1["rtt_80ms"]["quic_1rtt_ms"] == 165.0
    assert m1["rtt_80ms"]["quic_0rtt_ms"] == 85.0

    m2 = model2_ecdsa_vs_rsa_and_amplification()
    assert m2["ecdsa_vs_rsa2048_speedup"] == 12.0
    assert m2["ecdsa_p256_compact_chain"]["exceeds_3x_limit"] is False
    assert m2["rsa_4096_or_bloated_chain"]["exceeds_3x_limit"] is True

    m3 = model3_ticket_key_desync_cpu_storm()
    assert m3["synced_70pct_resumption"]["cpu_util_pct"] < 65.0
    assert m3["partial_desync_35pct"]["cpu_util_pct"] > 110.0
    assert m3["full_desync_0pct"]["cpu_util_pct"] > 160.0

    m4 = model4_h2_hol_vs_h3_under_loss()
    assert m4[0]["h2_page_ms"] == 160.0 and m4[0]["h3_page_ms"] == 160.0
    assert m4[-1]["h2_page_ms"] > m4[-1]["h3_page_ms"] * 1.4

    m5 = model5_udp_block_fallback_racing()
    assert m5[1]["p95_serial_ms"] == 2185.0
    assert m5[1]["p95_race_ms"] == 335.0
    print("SELFTEST PASS: all 5 EDGE-04 models verified.")


def main() -> None:
    if "--selftest" in sys.argv:
        selftest()
        return
    import json

    report = {
        "model1_handshake_ttfb_breakdown": model1_handshake_ttfb_breakdown(),
        "model2_ecdsa_vs_rsa_and_amplification": model2_ecdsa_vs_rsa_and_amplification(),
        "model3_ticket_key_desync_cpu_storm": model3_ticket_key_desync_cpu_storm(),
        "model4_h2_hol_vs_h3_under_loss": model4_h2_hol_vs_h3_under_loss(),
        "model5_udp_block_fallback_racing": model5_udp_block_fallback_racing(),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
