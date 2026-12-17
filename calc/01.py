#!/usr/bin/env python3
"""EDGE-01 Quantitative Models: Anycast BGP Ingress, ECMP/Maglev, POP Spillover & Health Probes.

Pure Python standard library implementation of the five engineering arithmetic models
referenced in book/01-anycast-bgp-edge-ingress.md and figures/01-anycast-bgp-edge-ingress/*.json.

Usage:
    python3 calc/01.py            # Print all model tables
    python3 calc/01.py --json     # Print all model outputs as JSON
    python3 calc/01.py --selftest # Run assertion checks and exit 0 on pass
"""

import hashlib
import json
import math
import sys


def bgp_withdrawal_convergence_model():
    """Model 1: BGP withdrawal convergence window and TCP long-connection abort rate.

    Models a POP holding C = 120,000 active TCP connections (mean session duration D = 180 s,
    steady-state arrival rate lambda = C / D = 666.67 conn/s) across three withdrawal modes
    and three session lifetime profiles (short 10 s, keep-alive 60 s, stream 600 s).

    Formulas:
      - Fraction of active sessions still open after graceful drain window T_drain
        under exponential residual lifetime: f_abort(T_drain, D) = exp(-T_drain / D).
      - New SYN connections blackholed during silent routing blackhole window T_bh:
        N_syn_drop = lambda * T_bh.
    Sources: RFC 4271 (HoldTime 90 s, eBGP MRAI 30 s), RFC 8326 (GRACEFUL_SHUTDOWN 65535:0).
    """
    active_conns = 120_000
    mean_duration_s = 180.0
    arrival_rate = active_conns / mean_duration_s  # 666.67 conn/s

    modes = [
        # (name, detect_s, bgp_conv_s, drain_s, blackhole_s)
        ("硬断会话（无优雅撤路由，等 HoldTime+MRAI）", 0.0, 120.0, 0.0, 120.0),
        ("显式 WITHDRAW（健康探针 6s + 全球收敛 15s）", 6.0, 15.0, 0.0, 21.0),
        ("RFC 8326 优雅撤路由（65535:0 + 60s 排空）", 0.0, 15.0, 60.0, 0.0),
        ("RFC 8326 优雅撤路由（65535:0 + 180s 排空）", 0.0, 15.0, 180.0, 0.0),
    ]
    mode_rows = []
    for name, t_det, t_conv, t_drain, t_bh in modes:
        abort_ratio = math.exp(-t_drain / mean_duration_s)
        aborted = round(active_conns * abort_ratio)
        syn_dropped = round(arrival_rate * t_bh)
        mode_rows.append(
            {
                "name": name,
                "detect_s": t_det,
                "conv_s": t_conv,
                "drain_s": t_drain,
                "blackhole_s": t_bh,
                "abort_pct": round(abort_ratio * 100.0, 2),
                "aborted_conns": aborted,
                "syn_dropped": syn_dropped,
            }
        )

    # Residual abort ratio across session classes and drain durations
    lifetimes = [10.0, 60.0, 180.0, 600.0]
    drain_windows = [0.0, 30.0, 60.0, 120.0, 180.0]
    lifetime_matrix = {}
    for d in lifetimes:
        lifetime_matrix[int(d)] = {
            int(w): round(math.exp(-w / d) * 100.0, 2) for w in drain_windows
        }

    return {
        "active_conns": active_conns,
        "mean_duration_s": mean_duration_s,
        "arrival_rate_cps": round(arrival_rate, 2),
        "modes": mode_rows,
        "lifetime_matrix": lifetime_matrix,
    }


def pop_spillover_cascade_model():
    """Model 2: Neighboring POP spillover multiplier and cascading overload threshold.

    Models a regional ring of K = 4 POPs (POP-A..POP-D), each with capacity C = 100 Gbps.
    When POP-A withdraws its BGP prefix, its load u0 * C redistributes to POP-B/C/D:
      - Uniform redistribution: w = (1/3, 1/3, 1/3), max spillover weight w_max = 1/3.
      - Asymmetric peering catchment: w = (0.60, 0.25, 0.15), w_max = 0.60.

    Critical baseline utilization before the heaviest neighbor hits 100%:
      u_crit = 1 / (1 + w_max).
    If POP-B exceeds 100% and auto-withdraws, remaining K-2 = 2 POPs carry K * u0 * C,
    giving second-wave utilization u_wave2 = (K / (K - 2)) * u0 = 2 * u0.
    """
    k_pops = 4
    cap_gbps = 100.0
    w_uniform = (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0)
    w_asym = (0.60, 0.25, 0.15)

    u_crit_uniform = 1.0 / (1.0 + max(w_uniform))  # 0.7500
    u_crit_asym = 1.0 / (1.0 + max(w_asym))  # 0.6250

    sweep = []
    for u0_pct in [45, 55, 62.5, 70, 75, 80]:
        u0 = u0_pct / 100.0
        uni_peak = u0 * (1.0 + max(w_uniform))
        asym_b = u0 * (1.0 + w_asym[0])
        asym_c = u0 * (1.0 + w_asym[1])
        asym_d = u0 * (1.0 + w_asym[2])
        cascade = asym_b > 1.0
        wave2 = (k_pops * u0) / (k_pops - 2) if cascade else asym_b
        sweep.append(
            {
                "u0_pct": u0_pct,
                "uni_peak_pct": round(uni_peak * 100.0, 2),
                "asym_b_pct": round(asym_b * 100.0, 2),
                "asym_c_pct": round(asym_c * 100.0, 2),
                "asym_d_pct": round(asym_d * 100.0, 2),
                "spillover_mult_b": round(1.0 + w_asym[0], 2),
                "cascade_triggered": cascade,
                "wave2_avg_pct": round(wave2 * 100.0, 2),
            }
        )

    return {
        "k_pops": k_pops,
        "cap_gbps": cap_gbps,
        "u_crit_uniform_pct": round(u_crit_uniform * 100.0, 2),
        "u_crit_asym_pct": round(u_crit_asym * 100.0, 2),
        "sweep": sweep,
    }


def _maglev_table(backends, m=65537):
    """Exact Maglev lookup table population algorithm (Eisenbud et al., NSDI 2016 §3.4)."""
    n = len(backends)
    offsets = []
    skips = []
    for b in backends:
        h1 = int.from_bytes(hashlib.sha256(f"off:{b}".encode()).digest()[:8], "big")
        h2 = int.from_bytes(hashlib.sha256(f"skp:{b}".encode()).digest()[:8], "big")
        offsets.append(h1 % m)
        skips.append(h2 % (m - 1) + 1)

    nxt = [0] * n
    entry = [-1] * m
    filled = 0
    while filled < m:
        for i in range(n):
            c = (offsets[i] + nxt[i] * skips[i]) % m
            while entry[c] >= 0:
                nxt[i] += 1
                c = (offsets[i] + nxt[i] * skips[i]) % m
            entry[c] = backends[i]
            nxt[i] += 1
            filled += 1
            if filled == m:
                break
    return entry


def ecmp_vs_maglev_disruption_model():
    """Model 3: Modulo-N ECMP vs Maglev Consistent Hashing disruption on 1-node removal.

    Compares:
      - Modulo-N hash (RFC 2991): theoretical disruption (N - 1) / N, verified on M = 65537 keys.
      - Exact Maglev lookup table (Eisenbud et al., NSDI 2016, M = 65537 prime):
        total disrupted slots (unavoidable 1/N removed backend + needless churn on surviving backends).
      - Maglev + Unimog Beamer 2-slot bucket / stateful flow tracking on planned drain: 0.00% active reset.
    """
    m = 65537
    rows = []
    for n in [8, 16, 32, 64, 128]:
        before = list(range(n))
        after = list(range(n - 1))  # remove backend (n - 1)

        # Modulo-N disruption over M distinct hash keys
        mod_changed = sum(1 for k in range(m) if (k % n) != (k % (n - 1)))
        mod_pct = round(mod_changed / m * 100.0, 2)
        mod_theory_pct = round((n - 1) / n * 100.0, 2)

        # Exact Maglev disruption
        t_before = _maglev_table(before, m)
        t_after = _maglev_table(after, m)
        total_changed = 0
        unavoidable = 0
        needless = 0
        for a, b in zip(t_before, t_after):
            if a != b:
                total_changed += 1
                if a == n - 1:
                    unavoidable += 1
                else:
                    needless += 1
        rows.append(
            {
                "n": n,
                "mod_theory_pct": mod_theory_pct,
                "mod_sim_pct": mod_pct,
                "maglev_total_pct": round(total_changed / m * 100.0, 2),
                "maglev_unavoidable_pct": round(unavoidable / m * 100.0, 2),
                "maglev_needless_pct": round(needless / m * 100.0, 2),
                "unimog_planned_drain_pct": 0.0,
            }
        )
    return {"table_size_m": m, "rows": rows}


def suboptimal_routing_bdp_model():
    """Model 4: Cross-continent Anycast trombone RTT inflation, BDP, and TCP Mathis ceiling.

    Formulas:
      - Fiber round-trip propagation floor: RTT_prop = 2 * d_km / (200 km/ms) = d_km / 100 ms
        (using refractive index n = 1.5 -> c_fiber = 200,000 km/s).
      - Bandwidth-Delay Product: BDP_KiB = (BW_Mbps * 1e6 / 8) * (RTT_ms / 1000) / 1024.
      - Mathis TCP congestion-avoidance ceiling (SIGCOMM CCR 1997):
        BW_max = (MSS * 8 / RTT_s) * (C / sqrt(p)), MSS = 1460 B, C = 1.22.
      - Cold HTTPS (TCP + TLS 1.3 + HTTP request/response) TTFB = 3.0 * RTT + T_edge (5 ms).
    """
    mss_bytes = 1460
    mathis_c = 1.22
    target_bw_mbps = 100.0
    t_edge_ms = 5.0
    scenarios = [
        ("本地最优 POP（同城/近郊互联）", 500, 15.0),
        ("次优区域绕行（跨国未直连 IXP）", 4000, 65.0),
        ("跨洲长号绕路（商业 Transit 跳数优先）", 14000, 165.0),
    ]
    rows = []
    for name, dist_km, rtt_ms in scenarios:
        rtt_s = rtt_ms / 1000.0
        prop_floor_ms = round(dist_km / 100.0, 1)
        bdp_kib = (target_bw_mbps * 1e6 / 8.0) * rtt_s / 1024.0
        bw_loss_01 = (mss_bytes * 8.0 / rtt_s) * (mathis_c / math.sqrt(0.001)) / 1e6
        bw_loss_10 = (mss_bytes * 8.0 / rtt_s) * (mathis_c / math.sqrt(0.01)) / 1e6
        # Throughput cap under fixed 256 KiB receive window
        rwnd_cap_mbps = (256 * 1024 * 8.0 / rtt_s) / 1e6
        ttfb_cold_ms = 3.0 * rtt_ms + t_edge_ms
        rows.append(
            {
                "name": name,
                "dist_km": dist_km,
                "prop_floor_ms": prop_floor_ms,
                "rtt_ms": rtt_ms,
                "bdp_100m_kib": round(bdp_kib, 1),
                "rwnd_256k_cap_mbps": round(rwnd_cap_mbps, 2),
                "mathis_p01_mbps": round(bw_loss_01, 2),
                "mathis_p10_mbps": round(bw_loss_10, 2),
                "ttfb_cold_ms": round(ttfb_cold_ms, 1),
            }
        )
    return {"mss_bytes": mss_bytes, "mathis_c": mathis_c, "rows": rows}


def health_probe_tradeoff_model():
    """Model 5: Health-probe interval, consecutive failure threshold, and false/missed withdrawal.

    Fleet of P = 40 POPs over 30 days (2,592,000 s).
    Each single health check suffers transient false failure with probability p_fp = 0.0005 (0.05%)
    under normal jitter; once a transient burst starts, conditional probability that the next
    probe also fails is q_corr = 0.25 (Markov 2-state correlated jitter).

    Formulas:
      - Detection latency: T_detect = k * T_p.
      - i.i.d. false-withdrawal probability per check start: p_iid = p_fp ** k.
      - Correlated burst false-withdrawal probability (single vantage):
        p_corr = p_fp * (q_corr ** (k - 1)).
      - Independent 2-of-3 vantage quorum false-withdrawal probability:
        p_quorum = 3 * (p_corr ** 2) - 2 * (p_corr ** 3).
      - Expected fleet-wide false withdrawals per 30 days:
        E_fw = P * (2,592,000 / T_p) * p_event.
      - Missed-failure traffic exposure during outage at 50,000 RPS per POP:
        N_failed_req = 50,000 * T_detect.
    """
    n_pops = 40
    month_s = 30 * 86400  # 2,592,000 s
    p_fp = 0.0005
    q_corr = 0.25
    pop_rps = 50_000

    configs = [
        (1.0, 1),
        (1.0, 2),
        (2.0, 3),
        (2.0, 5),
        (5.0, 3),
        (5.0, 5),
    ]
    rows = []
    for tp, k in configs:
        t_detect = tp * k
        probes_per_month_fleet = n_pops * (month_s / tp)
        p_iid = p_fp**k
        p_corr = p_fp * (q_corr ** (k - 1))
        p_quorum = 3.0 * (p_corr**2) - 2.0 * (p_corr**3)
        e_iid = probes_per_month_fleet * p_iid
        e_corr = probes_per_month_fleet * p_corr
        e_quorum = probes_per_month_fleet * p_quorum
        failed_req = int(pop_rps * t_detect)
        rows.append(
            {
                "tp_s": tp,
                "k": k,
                "t_detect_s": t_detect,
                "e_fw_iid_month": round(e_iid, 4),
                "e_fw_corr_month": round(e_corr, 2),
                "e_fw_quorum_month": round(e_quorum, 4),
                "missed_req_per_fault": failed_req,
            }
        )
    return {
        "n_pops": n_pops,
        "month_s": month_s,
        "p_fp": p_fp,
        "q_corr": q_corr,
        "pop_rps": pop_rps,
        "rows": rows,
    }


def run_selftest():
    m1 = bgp_withdrawal_convergence_model()
    assert m1["modes"][0]["blackhole_s"] == 120.0
    assert m1["modes"][0]["syn_dropped"] == 80_000
    assert m1["modes"][2]["abort_pct"] == 71.65
    assert m1["modes"][3]["abort_pct"] == 36.79
    assert m1["lifetime_matrix"][10][30] == 4.98
    assert m1["lifetime_matrix"][600][60] == 90.48

    m2 = pop_spillover_cascade_model()
    assert m2["u_crit_uniform_pct"] == 75.0
    assert m2["u_crit_asym_pct"] == 62.5
    row70 = [r for r in m2["sweep"] if r["u0_pct"] == 70][0]
    assert row70["uni_peak_pct"] == 93.33
    assert row70["asym_b_pct"] == 112.0
    assert row70["cascade_triggered"] is True
    assert row70["wave2_avg_pct"] == 140.0

    m3 = ecmp_vs_maglev_disruption_model()
    row64 = [r for r in m3["rows"] if r["n"] == 64][0]
    assert row64["mod_theory_pct"] == 98.44
    assert row64["maglev_total_pct"] == 2.06
    assert row64["maglev_unavoidable_pct"] == 1.56
    assert row64["maglev_needless_pct"] == 0.5

    m4 = suboptimal_routing_bdp_model()
    assert m4["rows"][0]["rtt_ms"] == 15.0
    assert m4["rows"][2]["rtt_ms"] == 165.0
    assert round(m4["rows"][0]["mathis_p01_mbps"] / m4["rows"][2]["mathis_p01_mbps"], 2) == 11.0
    assert m4["rows"][2]["bdp_100m_kib"] == 2014.2

    m5 = health_probe_tradeoff_model()
    r_2_3 = [r for r in m5["rows"] if r["tp_s"] == 2.0 and r["k"] == 3][0]
    assert r_2_3["t_detect_s"] == 6.0
    assert r_2_3["missed_req_per_fault"] == 300_000
    assert r_2_3["e_fw_iid_month"] == 0.0065
    assert r_2_3["e_fw_corr_month"] == 1620.0
    assert r_2_3["e_fw_quorum_month"] == 0.1519
    print("SELFTEST PASS: all 5 models verified.")


def main():
    if "--selftest" in sys.argv:
        run_selftest()
        return

    if "--json" in sys.argv:
        report = {
            "bgp_withdrawal_convergence_model": bgp_withdrawal_convergence_model(),
            "pop_spillover_cascade_model": pop_spillover_cascade_model(),
            "ecmp_vs_maglev_disruption_model": ecmp_vs_maglev_disruption_model(),
            "suboptimal_routing_bdp_model": suboptimal_routing_bdp_model(),
            "health_probe_tradeoff_model": health_probe_tradeoff_model(),
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    print("=== Model 1: BGP Withdrawal Convergence & Connection Abort ===")
    m1 = bgp_withdrawal_convergence_model()
    for r in m1["modes"]:
        print(
            f"  {r['name']}: blackhole={r['blackhole_s']}s, drain={r['drain_s']}s, "
            f"abort={r['abort_pct']}% ({r['aborted_conns']:,} conns), syn_drop={r['syn_dropped']:,}"
        )
    print("  Lifetime matrix (abort %):", m1["lifetime_matrix"])

    print("\n=== Model 2: POP Spillover & Cascading Overload ===")
    m2 = pop_spillover_cascade_model()
    print(f"  u_crit uniform={m2['u_crit_uniform_pct']}%, asym={m2['u_crit_asym_pct']}%")
    for r in m2["sweep"]:
        print(
            f"  u0={r['u0_pct']}% -> uniform_peak={r['uni_peak_pct']}%, "
            f"asym(B/C/D)={r['asym_b_pct']}%/{r['asym_c_pct']}%/{r['asym_d_pct']}%, "
            f"cascade={r['cascade_triggered']}, wave2={r['wave2_avg_pct']}%"
        )

    print("\n=== Model 3: Modulo-N ECMP vs Maglev (M=65537) ===")
    m3 = ecmp_vs_maglev_disruption_model()
    for r in m3["rows"]:
        print(
            f"  N={r['n']:3d}: mod_theory={r['mod_theory_pct']}%, mod_sim={r['mod_sim_pct']}%, "
            f"maglev_total={r['maglev_total_pct']}% (unavoid={r['maglev_unavoidable_pct']}%, "
            f"needless={r['maglev_needless_pct']}%), unimog_drain={r['unimog_planned_drain_pct']}%"
        )

    print("\n=== Model 4: Suboptimal Anycast Routing RTT / BDP / Mathis ===")
    m4 = suboptimal_routing_bdp_model()
    for r in m4["rows"]:
        print(
            f"  {r['name']}: d={r['dist_km']}km (floor {r['prop_floor_ms']}ms), RTT={r['rtt_ms']}ms, "
            f"BDP_100M={r['bdp_100m_kib']}KiB, rwnd256K_cap={r['rwnd_256k_cap_mbps']}Mbps, "
            f"Mathis(0.1%)={r['mathis_p01_mbps']}Mbps, Mathis(1%)={r['mathis_p10_mbps']}Mbps, "
            f"TTFB_cold={r['ttfb_cold_ms']}ms"
        )

    print("\n=== Model 5: Health Probe Trade-off (P=40 POPs, 30d) ===")
    m5 = health_probe_tradeoff_model()
    for r in m5["rows"]:
        print(
            f"  Tp={r['tp_s']}s, k={r['k']} -> T_detect={r['t_detect_s']}s, "
            f"E_fw_iid={r['e_fw_iid_month']}/mo, E_fw_corr={r['e_fw_corr_month']}/mo, "
            f"E_fw_quorum={r['e_fw_quorum_month']}/mo, missed_req={r['missed_req_per_fault']:,}"
        )


if __name__ == "__main__":
    main()
