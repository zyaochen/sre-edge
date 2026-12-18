#!/usr/bin/env python3
"""EDGE-02 Quantitative Models: DNS TTL Residual, Auth QPS, EDNS0 ECS, Negative Cache & CNAME Tail.

Pure Python standard library implementation of the five engineering arithmetic models
referenced in book/02-dns-global-traffic-routing.md and figures/02-dns-global-traffic-routing/*.json.

Usage:
    python3 calc/02.py            # Print all model tables
    python3 calc/02.py --json     # Print all model outputs as JSON
    python3 calc/02.py --selftest # Run assertion checks and exit 0 on pass
"""

import json
import sys


def ttl_residual_decay_model():
    """Model 1: Old-POP traffic decay after DNS cutover with TTL clamping long tail.

    Under steady-state renewal (inspection paradox), resolvers refreshing a record every T_eff
    seconds have remaining cache TTL uniformly distributed on [0, T_eff] at cutover t = 0.
    Thus cohort i retains max(0, 1 - t / T_eff_i) of its traffic on the old POP at time t.

    Compares four scenarios for an authoritative cutover:
      - Ideal 60 s (no clamping): 100% obey T = 60 s.
      - Realistic mix (60 s auth): 70% obey 60 s, 20% clamp to 300 s, 10% clamp to 3600 s.
      - Heavy clamping mix (60 s auth): 50% obey 60 s, 30% clamp to 600 s, 20% clamp to 3600 s.
      - Forgot pre-lowering (3600 s auth): 100% still cached at 3600 s.

    Sources: RFC 1034/1035 TTL semantics; Moura et al. (ACM IMC 2019) & APNIC Blog on minimum TTL floors.
    """
    scenarios = {
        "ideal_60s": [(1.00, 60.0)],
        "realistic_mix": [(0.70, 60.0), (0.20, 300.0), (0.10, 3600.0)],
        "heavy_clamping": [(0.50, 60.0), (0.30, 600.0), (0.20, 3600.0)],
        "forgot_prelower_3600s": [(1.00, 3600.0)],
    }

    def residual_pct(cohorts, t_s):
        return sum(w * max(0.0, 1.0 - t_s / ttl) for w, ttl in cohorts) * 100.0

    def time_to_pct(cohorts, target_pct):
        """Exact time in seconds when residual traffic drops to target_pct (piecewise linear)."""
        # Breakpoints are the TTL values sorted ascending
        max_t = max(ttl for _, ttl in cohorts)
        if target_pct <= 0.0:
            return max_t
        lo, hi = 0.0, max_t
        for _ in range(80):
            mid = (lo + hi) / 2.0
            if residual_pct(cohorts, mid) > target_pct:
                lo = mid
            else:
                hi = mid
        return round(hi, 1)

    checkpoints_s = [0, 30, 60, 120, 300, 600, 1800, 3600]
    curves = {}
    drain_times = {}
    for name, cohorts in scenarios.items():
        curves[name] = {t: round(residual_pct(cohorts, t), 2) for t in checkpoints_s}
        drain_times[name] = {
            "t_to_10pct_s": time_to_pct(cohorts, 10.0),
            "t_to_5pct_s": time_to_pct(cohorts, 5.0),
            "t_to_1pct_s": time_to_pct(cohorts, 1.0),
        }

    return {
        "checkpoints_s": checkpoints_s,
        "curves": curves,
        "drain_times": drain_times,
    }


def authoritative_qps_ttl_budget_model():
    """Model 2: Authoritative DNS QPS amplification and monthly query budget vs TTL.

    Models N = 3,000,000 active (resolver_shard, hostname) cache slots across three traffic tiers:
      - Hot tier:  10% slots (300,000), mean arrival lambda = 20.0 qps/slot
      - Warm tier: 30% slots (900,000), mean arrival lambda = 0.50 qps/slot
      - Cold tier: 60% slots (1,800,000), mean arrival lambda = 0.02 qps/slot
      (Total client query rate = 6,486,000 qps across these slots.)

    Under Poisson arrivals with rate lambda and cache TTL T, mean renewal cycle is (T + 1/lambda),
    so exact authoritative QPS per slot is:
      q(T, lambda) = 1 / (T + 1 / lambda) = lambda / (1 + lambda * T).

    Also models an 8x ECS-fragmented population (each slot split into 8 subnet buckets each
    receiving lambda / 8, anchored to Chen et al., ACM SIGCOMM 2015 reporting ~8x DNS query volume
    increase under End-User Mapping / ECS). Illustrative cloud DNS unit price: $0.40 per million queries.
    """
    tiers = [
        ("hot", 300_000, 20.0),
        ("warm", 900_000, 0.50),
        ("cold", 1_800_000, 0.02),
    ]
    month_s = 30 * 86400  # 2,592,000 s
    usd_per_million = 0.40
    ecs_split = 8

    def total_auth_qps(ttl_s, split_factor=1):
        qps = 0.0
        for _, slots, lam in tiers:
            eff_slots = slots * split_factor
            eff_lam = lam / split_factor
            qps += eff_slots * (eff_lam / (1.0 + eff_lam * ttl_s))
        return qps

    ttls = [3600, 300, 60, 30, 10, 1]
    base_300_qps = total_auth_qps(300, 1)
    rows = []
    for ttl in ttls:
        q_std = total_auth_qps(ttl, 1)
        q_ecs = total_auth_qps(ttl, ecs_split)
        monthly_b_std = q_std * month_s / 1e9
        monthly_b_ecs = q_ecs * month_s / 1e9
        rows.append(
            {
                "ttl_s": ttl,
                "auth_qps_std": round(q_std, 1),
                "mult_vs_300s_std": round(q_std / base_300_qps, 2),
                "monthly_billions_std": round(monthly_b_std, 2),
                "monthly_usd_std": round(monthly_b_std * 1000.0 * usd_per_million, 0),
                "auth_qps_ecs8x": round(q_ecs, 1),
                "ecs_ratio_at_ttl": round(q_ecs / q_std, 2),
                "monthly_billions_ecs8x": round(monthly_b_ecs, 2),
                "monthly_usd_ecs8x": round(monthly_b_ecs * 1000.0 * usd_per_million, 0),
            }
        )

    return {
        "base_300s_qps": round(base_300_qps, 1),
        "usd_per_million": usd_per_million,
        "rows": rows,
    }


def ecs_granularity_tradeoff_model():
    """Model 3: EDNS0 ECS mask granularity vs cache fragmentation, CHR & cross-region mismatch.

    Models a regional hub resolver serving 4 metro POP zones (out of 16 total zones globally)
    covering 16 IPv4 /16 blocks per hub (4,096 active /24 client subnets per hub).
    Traffic split: 60% uses local ISP resolvers co-located in the user's POP zone (0% mismatch),
    40% uses centralized Public DNS / DoH / Private Relay hubs (1 hub covers 4 metro zones).

    For a hostname queried at a hub resolver with aggregate arrival rate lambda_hub and TTL T = 60 s:
      - Splitting the resolver cache into K ECS scope partitions gives per-partition arrival
        lambda_part = lambda_hub / K.
      - Exact Poisson cache hit ratio: CHR = (lambda_part * T) / (1 + lambda_part * T).
      - Upstream authoritative miss QPS from that hub: Q_up = K / (T + 1 / lambda_part).
    Evaluates both a hot hostname (lambda_hub = 500 qps) and a warm hostname (lambda_hub = 20 qps).

    Sources: RFC 7871 (IPv4 /24 source prefix, scope prefix aggregation); Chen et al. (SIGCOMM 2015).
    """
    ttl_s = 60.0
    public_dns_share = 0.40
    lam_hot = 500.0
    lam_warm = 20.0

    # (mode, prefix_label, partitions_k, split_block_frac_of_public, extra_rtt_if_mismatch_ms)
    # Under /0 (no ECS), 3 of 4 metro zones mapped to wrong POP -> 75% of public_dns_share = 30.0%.
    # Under /16, 15% of /16 blocks span two POP zones (50% minority mis-mapped) -> 7.5% of public_dns_share = 3.0%.
    # Under /20 (RFC 7871 ISP aggregation), 4% span two zones -> 2.0% of public_dns_share = 0.8%.
    # Under /24 (RFC 7871 default), 0.5% span two zones -> 0.25% of public_dns_share = 0.1%.
    configs = [
        ("无 ECS（/0，如纯隐私公共 DoH）", "/0", 1, 0.75, 42.0),
        ("ECS /16 聚合作用域", "/16", 16, 0.075, 42.0),
        ("ECS /20 作用域聚合（权威收敛）", "/20", 256, 0.02, 42.0),
        ("ECS /24 裸粒度（无作用域合并）", "/24", 4096, 0.0025, 42.0),
    ]

    def calc_cache_metrics(lam_total, k):
        lam_p = lam_total / k
        chr_val = (lam_p * ttl_s) / (1.0 + lam_p * ttl_s)
        up_qps = lam_total * (1.0 - chr_val)
        return round(chr_val * 100.0, 2), round(up_qps, 3), up_qps

    _, _, base_hot_up_raw = calc_cache_metrics(lam_hot, 1)
    _, _, base_warm_up_raw = calc_cache_metrics(lam_warm, 1)
    rows = []
    for name, prefix, k, pub_mismatch, rtt_pen in configs:
        global_mismatch_pct = round(public_dns_share * pub_mismatch * 100.0, 2)
        avg_rtt_pen_ms = round(public_dns_share * pub_mismatch * rtt_pen, 2)
        hot_chr, hot_up, hot_up_raw = calc_cache_metrics(lam_hot, k)
        warm_chr, warm_up, warm_up_raw = calc_cache_metrics(lam_warm, k)
        rows.append(
            {
                "name": name,
                "prefix": prefix,
                "cache_entries_k": k,
                "global_mismatch_pct": global_mismatch_pct,
                "avg_rtt_penalty_ms": avg_rtt_pen_ms,
                "hot_chr_pct": hot_chr,
                "hot_up_qps": hot_up,
                "hot_up_mult": round(hot_up_raw / base_hot_up_raw, 1),
                "warm_chr_pct": warm_chr,
                "warm_up_qps": warm_up,
                "warm_up_mult": round(warm_up_raw / base_warm_up_raw, 1),
            }
        )

    return {
        "ttl_s": ttl_s,
        "public_dns_share_pct": round(public_dns_share * 100.0, 1),
        "lam_hot_qps": lam_hot,
        "lam_warm_qps": lam_warm,
        "rows": rows,
    }


def negative_caching_outage_model():
    """Model 4: Negative caching (NXDOMAIN/NODATA/SERVFAIL/DS) blast amplification after a brief blip.

    Models an authoritative outage/misconfiguration lasting T_blip = 120 s (2 min).
    Resolvers hold valid positive records with TTL T_pos (60 s or 300 s).
    In equilibrium, fraction poisoned during T_blip is f_poison = min(1, T_blip / T_pos).

    Once a resolver fetches a negative/failure response at time u in [0, min(T_blip, T_pos)],
    it caches that failure for T_neg seconds (RFC 2308 min(SOA.TTL, SOA.MINIMUM); RFC 9520
    SERVFAIL cap <= 300 s; or 86,400 s .com DS TTL during DNSSEC rollback).
    Exact total incident duration (until last poisoned resolver expires):
      T_total = T_blip + T_neg.
    Exact integrated outage impact (effective full-outage equivalent seconds across all users):
      For uniform poisoning over [0, T_reach] where T_reach = min(T_blip, T_pos):
        - Resolvers poisoned during [0, T_reach] each remain broken for T_neg seconds
          (and if T_blip > T_pos, resolvers whose negative cache expires during the blip get
          re-poisoned; here T_neg >= 60 s and we compute exact piecewise integral at 1-second grid).

    Sources: RFC 2308 (SOA minimum), RFC 9520 (5 min SERVFAIL cap), RFC 8767 (Serve-Stale),
             Slack 2021-09-30 DNSSEC postmortem (24 h .com DS TTL).
    """
    t_blip = 120  # 2 minutes

    def exact_impact(t_pos, t_neg, serve_stale=False):
        if serve_stale:
            return {
                "t_pos_s": t_pos,
                "t_neg_s": 0,
                "poisoned_peak_pct": 0.0,
                "total_outage_window_s": t_blip,
                "duration_amp_x": 1.0,
                "equiv_full_outage_s": 0.0,
            }
        f_poison = min(1.0, t_blip / t_pos)
        t_total = t_blip + t_neg
        # Exact integration of failure fraction E(t) over t in [0, t_total]:
        # Each resolver has initial positive TTL remaining r ~ Uniform(0, t_pos).
        # If r < t_blip, it refreshes at t = r and enters negative cache for t_neg seconds.
        # If r + t_neg < t_blip, it refreshes again while blip is active and stays poisoned until
        # last refresh inside [0, t_blip) plus t_neg.
        # Exact average broken duration per resolver over [0, t_pos]:
        # Split [0, t_pos] into 1-second (or analytical) intervals:
        # Since t_pos divides cleanly and step=0.1s gives exact convergence:
        n_steps = 10_000
        dt = t_pos / n_steps
        broken_sum = 0.0
        for i in range(n_steps):
            r = (i + 0.5) * dt
            if r >= t_blip:
                continue
            # First hit at r; subsequent hits at r + k * t_neg while < t_blip
            t_cur = r
            while t_cur < t_blip:
                t_cur += t_neg
            # Broken continuously from r until t_cur
            broken_sum += (t_cur - r)
        equiv_full_s = broken_sum / n_steps
        return {
            "t_pos_s": t_pos,
            "t_neg_s": t_neg,
            "poisoned_peak_pct": round(f_poison * 100.0, 1),
            "total_outage_window_s": t_total,
            "duration_amp_x": round(t_total / t_blip, 2),
            "equiv_full_outage_s": round(equiv_full_s, 1),
        }

    cases = [
        ("NXDOMAIN/NODATA（SOA=3600s，正TTL=60s）", 60, 3600, False),
        ("NXDOMAIN/NODATA（SOA=3600s，正TTL=300s）", 300, 3600, False),
        ("NXDOMAIN/NODATA（SOA=900s，正TTL=60s）", 60, 900, False),
        ("SERVFAIL 负缓存上限（RFC 9520=300s，正TTL=60s）", 60, 300, False),
        ("收敛 SOA 负缓存（SOA=60s，正TTL=300s）", 300, 60, False),
        ("DNSSEC 误撤 DS 缓存（.com DS TTL=86400s，正TTL=60s）", 60, 86400, False),
        ("启用 RFC 8767 Serve-Stale（权威超时兜底）", 60, 0, True),
    ]

    rows = []
    for label, t_pos, t_neg, stale in cases:
        res = exact_impact(t_pos, t_neg, serve_stale=stale)
        res["name"] = label
        rows.append(res)

    return {"t_blip_s": t_blip, "rows": rows}


def cname_chain_tail_latency_model():
    """Model 5: CNAME chain depth vs DNS cold-cache P50/P95/P99/P99.9 latency & availability.

    Exact discrete convolution of independent per-hop resolution latency L_k across d CNAME hops:
      - 85.0% probability: local Anycast authoritative hit (20 ms)
      - 14.5% probability: regional / referral chase lookup (80 ms)
      -  0.5% probability: single UDP packet loss + 1,000 ms retry timeout (1,000 ms)
      (Mean per hop = 33.6 ms.)

    Also computes:
      - Cumulative probability of hitting >= 1 UDP retransmit timeout: 1 - (1 - 0.005)^d.
      - End-to-end chain availability across d distinct external DNS zones each at A_zone = 99.95%:
        A_chain = A_zone^d, monthly downtime = (1 - A_chain) * 43,200 min.
      - Comparison against CNAME flattening / RFC 9460 HTTPS AliasMode (d = 1).
    """
    hop_dist = {20: 0.850, 80: 0.145, 1000: 0.005}
    p_timeout = 0.005
    a_zone = 0.9995
    month_min = 30 * 24 * 60  # 43,200 min

    def convolve(d1, d2):
        out = {}
        for k1, v1 in d1.items():
            for k2, v2 in d2.items():
                out[k1 + k2] = out.get(k1 + k2, 0.0) + v1 * v2
        return out

    def quantile(dist, q):
        acc = 0.0
        for val in sorted(dist):
            acc += dist[val]
            if acc >= q - 1e-12:
                return val
        return max(dist)

    rows = []
    cur = {0: 1.0}
    max_d = 6
    dists = {}
    for d in range(1, max_d + 1):
        cur = convolve(cur, hop_dist)
        dists[d] = cur

    for d in [1, 2, 3, 4, 6]:
        dist = dists[d]
        mean_ms = sum(k * v for k, v in dist.items())
        p_any_to = (1.0 - (1.0 - p_timeout) ** d) * 100.0
        a_chain = a_zone**d
        down_min = (1.0 - a_chain) * month_min
        rows.append(
            {
                "depth_d": d,
                "mean_ms": round(mean_ms, 1),
                "p50_ms": quantile(dist, 0.50),
                "p95_ms": quantile(dist, 0.95),
                "p99_ms": quantile(dist, 0.99),
                "p999_ms": quantile(dist, 0.999),
                "p_timeout_pct": round(p_any_to, 2),
                "chain_avail_pct": round(a_chain * 100.0, 4),
                "monthly_downtime_min": round(down_min, 2),
            }
        )

    return {"hop_dist": hop_dist, "a_zone_pct": round(a_zone * 100.0, 2), "rows": rows}


def run_selftest():
    m1 = ttl_residual_decay_model()
    assert m1["curves"]["ideal_60s"][60] == 0.0
    assert m1["curves"]["realistic_mix"][60] == 25.83
    assert m1["curves"]["realistic_mix"][300] == 9.17
    assert m1["curves"]["realistic_mix"][1800] == 5.0
    assert m1["drain_times"]["realistic_mix"]["t_to_5pct_s"] == 1800.0
    assert m1["drain_times"]["realistic_mix"]["t_to_1pct_s"] == 3240.0
    assert m1["curves"]["forgot_prelower_3600s"][60] == 98.33

    m2 = authoritative_qps_ttl_budget_model()
    r300 = [r for r in m2["rows"] if r["ttl_s"] == 300][0]
    r60 = [r for r in m2["rows"] if r["ttl_s"] == 60][0]
    r10 = [r for r in m2["rows"] if r["ttl_s"] == 10][0]
    assert r300["auth_qps_std"] == 9122.8
    assert r60["mult_vs_300s_std"] == 3.93
    assert r10["mult_vs_300s_std"] == 14.78
    assert r10["auth_qps_std"] == 134850.7

    m3 = ecs_granularity_tradeoff_model()
    r0 = m3["rows"][0]
    r20 = m3["rows"][2]
    r24 = m3["rows"][3]
    assert r0["global_mismatch_pct"] == 30.0
    assert r20["global_mismatch_pct"] == 0.8
    assert r24["global_mismatch_pct"] == 0.1
    assert r24["hot_chr_pct"] == 87.99
    assert r24["warm_chr_pct"] == 22.66

    m4 = negative_caching_outage_model()
    assert m4["rows"][0]["poisoned_peak_pct"] == 100.0
    assert m4["rows"][0]["total_outage_window_s"] == 3720
    assert m4["rows"][0]["duration_amp_x"] == 31.0
    assert m4["rows"][1]["poisoned_peak_pct"] == 40.0
    assert m4["rows"][3]["total_outage_window_s"] == 420
    assert m4["rows"][5]["total_outage_window_s"] == 86520
    assert m4["rows"][6]["equiv_full_outage_s"] == 0.0

    m5 = cname_chain_tail_latency_model()
    d1 = [r for r in m5["rows"] if r["depth_d"] == 1][0]
    d2 = [r for r in m5["rows"] if r["depth_d"] == 2][0]
    d3 = [r for r in m5["rows"] if r["depth_d"] == 3][0]
    d4 = [r for r in m5["rows"] if r["depth_d"] == 4][0]
    assert d1["p99_ms"] == 80
    assert d2["p99_ms"] == 160
    assert d3["p99_ms"] == 1040
    assert d3["p_timeout_pct"] == 1.49
    assert d4["chain_avail_pct"] == 99.8001

    print("SELFTEST PASS: all 5 EDGE-02 models verified.")


def main():
    if "--selftest" in sys.argv:
        run_selftest()
        return

    if "--json" in sys.argv:
        report = {
            "ttl_residual_decay_model": ttl_residual_decay_model(),
            "authoritative_qps_ttl_budget_model": authoritative_qps_ttl_budget_model(),
            "ecs_granularity_tradeoff_model": ecs_granularity_tradeoff_model(),
            "negative_caching_outage_model": negative_caching_outage_model(),
            "cname_chain_tail_latency_model": cname_chain_tail_latency_model(),
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    print("=== Model 1: TTL Residual Traffic Decay After Cutover ===")
    m1 = ttl_residual_decay_model()
    for name, curve in m1["curves"].items():
        print(f"  {name}: {curve}")
        print(f"    drain_times: {m1['drain_times'][name]}")

    print("\n=== Model 2: Authoritative DNS QPS & Budget vs TTL ===")
    m2 = authoritative_qps_ttl_budget_model()
    for r in m2["rows"]:
        print(
            f"  TTL={r['ttl_s']:4d}s: std={r['auth_qps_std']:10.1f} QPS ({r['mult_vs_300s_std']:5.2f}x, "
            f"{r['monthly_billions_std']:6.2f}B/mo, ${r['monthly_usd_std']:,.0f}/mo) | "
            f"ECS8x={r['auth_qps_ecs8x']:10.1f} QPS ({r['ecs_ratio_at_ttl']:.2f}x ECS, "
            f"${r['monthly_usd_ecs8x']:,.0f}/mo)"
        )

    print("\n=== Model 3: EDNS0 ECS Granularity vs Cache Fragmentation & Mismatch ===")
    m3 = ecs_granularity_tradeoff_model()
    for r in m3["rows"]:
        print(
            f"  {r['prefix']:4s} (K={r['cache_entries_k']:4d}): mismatch={r['global_mismatch_pct']:5.2f}% "
            f"(+{r['avg_rtt_penalty_ms']:5.2f}ms), hot CHR={r['hot_chr_pct']:6.2f}% (up={r['hot_up_qps']:6.3f} QPS, {r['hot_up_mult']}x), "
            f"warm CHR={r['warm_chr_pct']:6.2f}% (up={r['warm_up_qps']:6.3f} QPS, {r['warm_up_mult']}x)"
        )

    print("\n=== Model 4: Negative Caching Outage Amplification (T_blip=120s) ===")
    m4 = negative_caching_outage_model()
    for r in m4["rows"]:
        print(
            f"  {r['name']}: peak={r['poisoned_peak_pct']:5.1f}%, window={r['total_outage_window_s']:6d}s "
            f"({r['duration_amp_x']:6.2f}x), equiv_full={r['equiv_full_outage_s']:8.1f}s"
        )

    print("\n=== Model 5: CNAME Chain Depth vs Tail Latency & Availability ===")
    m5 = cname_chain_tail_latency_model()
    for r in m5["rows"]:
        print(
            f"  d={r['depth_d']}: mean={r['mean_ms']:5.1f}ms, P50={r['p50_ms']:4d}ms, "
            f"P95={r['p95_ms']:4d}ms, P99={r['p99_ms']:4d}ms, P99.9={r['p999_ms']:4d}ms, "
            f"P(to)={r['p_timeout_pct']:4.2f}%, avail={r['chain_avail_pct']:.4f}% ({r['monthly_downtime_min']} min/mo)"
        )


if __name__ == "__main__":
    main()
