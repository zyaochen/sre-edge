#!/usr/bin/env python3
"""Recompute the global edge & client-resilience SRE arithmetic used in SRE-Edge (EDGE-22 lists every formula).

  # Stage 1: Global Ingress & Routing (EDGE-01..04)
  python3 tools/arith.py bgp_converge 30 60 0.08 180      # BGP Anycast graceful vs hard drain outage (s)
  python3 tools/arith.py dns_ttl_drain 60 0.05 300        # DNS failover residual & effective outage (min)
  python3 tools/arith.py multi_cdn_avail 0.999 0.999 0.05 # Multi-CDN dual-active availability w/ CCF
  python3 tools/arith.py handshake_rtt 50 1 3             # TCP+TLS1.2 vs TLS1.3 vs QUIC 0-RTT handshake (ms)
  python3 tools/arith.py quic_udp_ratio 0.85 0.05         # Effective HTTP/3 traffic share after UDP block

  # Stage 2: Caching & Origin Protection (EDGE-05..08)
  python3 tools/arith.py origin_amp 0.98 0.90             # Origin QPS amplification on CHR drop (x)
  python3 tools/arith.py shield_collapse 200 4 0.80       # Multi-POP fan-out reduction with Origin Shield
  python3 tools/arith.py vary_card 12 4 3 10              # Cache key cardinality explosion & effective CHR
  python3 tools/arith.py herd_collapse 500 0.85 1000      # Request coalescing origin peak protection (QPS)
  python3 tools/arith.py purge_qps 50000 30               # Global purge fan-out & revalidation storm (QPS)

  # Stage 3: Edge Compute & Traffic Governance (EDGE-09..12, EDGE-23)
  python3 tools/arith.py cold_start 1.5 120 0.02          # V8 Isolate vs Container tail latency impact (ms)
  python3 tools/arith.py kv_stale_prob 60 1000 5          # Edge KV eventual-consistency stale read prob
  python3 tools/arith.py ddos_drop_cap 1000 14.88 0.15    # Edge L3/L4 SYN/UDP flood line-rate Mpps headroom
  python3 tools/arith.py abr_rebuffer 8.0 5.5 12.0        # Streaming ABR buffer depletion time (s)
  python3 tools/arith.py media_egress_bw 1000000 4.5      # Concurrent streaming viewers egress (Tbps)
  python3 tools/arith.py long_conn_mem 1000000 0.10 28 252 55296  # Million long-conn RAM (GiB) & egress IPs
  python3 tools/arith.py drain_redundancy 30 15 60        # Stateful drain residual & multi-gen fleet redundancy
  python3 tools/arith.py reconnect_storm 1000000 60 0.85  # Reconnect storm TLS vCPU & catch-up QPS vs 1s burst

  # Stage 4: Client & Mobile Resilience (EDGE-13..16)
  python3 tools/arith.py mobile_loss_tput 80 0.02 1460    # Mathis TCP throughput ceiling under packet loss (Mbps)
  python3 tools/arith.py retry_amp 3 0.30 4               # Multi-hop client+edge retry storm amplification (x)
  python3 tools/arith.py rollout_sample 0.001 2.0 0.80    # Staged release minimum cohort for 2x crash detection
  python3 tools/arith.py longtail_compat 0.92 18          # Old client version tail share after N months
  python3 tools/arith.py sync_queue_drain 5000 200 1.2    # Offline-first reconnect sync backlog drain (s)

  # Stage 5: Observability, FinOps & Chaos (EDGE-17..20)
  python3 tools/arith.py rum_bias 0.20 0.80               # JS RUM survivorship bias apparent error rate
  python3 tools/arith.py simpson_mask 0.03 0.15 0.0002    # Regional outage masked in global blended error rate
  python3 tools/arith.py log_egress_cost 10000000 800 6.5 0.08  # Edge log monthly cross-continent cost ($)
  python3 tools/arith.py billing_95th 30 100 300 1500 37  # 95th percentile 36h cliff monthly cost ($)
  python3 tools/arith.py pop_spill 65 0.60                # Single POP evacuation hotspot neighbor util (%)
  python3 tools/arith.py chaos_budget 0.02 0.5 0.20 99.95 # Chaos drill monthly SLO error budget burn (%)

  # Chapter scripts runner
  python3 tools/arith.py run 01                           # Execute calc/01.py (or `run all`, including `run 23`)
  python3 tools/arith.py --selftest                       # Verify all 29 formulas & 21 chapter calc scripts

Standard library only.
"""

from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path
from statistics import NormalDist

ROOT = Path(__file__).resolve().parent.parent


# --- Stage 1: Global Ingress & Routing (EDGE-01..04) ---
def bgp_converge(hold_s, drain_s, loss_frac, hard_hold_s=180):
    """Compare RFC 8326 graceful drain vs hard BGP hold-timer blackhole."""
    graceful_loss_s = float(drain_s) * float(loss_frac) * 0.05
    hard_loss_s = float(hard_hold_s) * 0.5 + float(hold_s)
    return f"graceful_equiv_loss={graceful_loss_s:.2f} s, hard_fail_loss={hard_loss_s:.1f} s, ratio={hard_loss_s / max(0.01, graceful_loss_s):.1f}x"


def dns_ttl_drain(ttl_s, rogue_share=0.05, rogue_min_ttl_s=300):
    """Multi-CDN DNS failover effective outage duration with rogue ISP resolvers."""
    ttl = float(ttl_s)
    r = float(rogue_share)
    rt = max(ttl, float(rogue_min_ttl_s))
    eff_s = 0.5 * ((1.0 - r) * ttl + r * rt)
    rem_60 = (
        (1.0 - r) * max(0.0, 1.0 - 60.0 / ttl) + r * max(0.0, 1.0 - 60.0 / rt)
    ) * 100.0
    return f"eff_outage={eff_s:.2f} s ({eff_s / 60.0:.2f} min), residual_at_60s={rem_60:.1f}%"


def multi_cdn_avail(avail_a, avail_b, ccf=0.05):
    """Dual-CDN effective availability accounting for common-cause failure fraction."""
    ua = 1.0 - float(avail_a)
    ub = 1.0 - float(avail_b)
    c = float(ccf)
    u_ind = ua * ub
    u_ccf = c * min(ua, ub)
    u_tot = u_ind + u_ccf
    avail = (1.0 - u_tot) * 100.0
    downtime_min_yr = u_tot * 365.0 * 24.0 * 60.0
    return f"avail={avail:.5f}%, yearly_downtime={downtime_min_yr:.2f} min (indep={u_ind * 525600:.2f}m, ccf={u_ccf * 525600:.2f}m)"


def handshake_rtt(rtt_ms, quic_rtts=1, tcp_tls12_rtts=3):
    """Compare TCP+TLS1.2, TCP+TLS1.3 (2 RTT), QUIC 1-RTT & 0-RTT handshake setup latency."""
    r = float(rtt_ms)
    return (
        f"tcp_tls12={r * float(tcp_tls12_rtts):.1f} ms, tcp_tls13={r * 2.0:.1f} ms, "
        f"quic_1rtt={r * float(quic_rtts):.1f} ms, quic_0rtt=0.0 ms"
    )


def quic_udp_ratio(client_h3_support, udp_block_rate):
    """Effective HTTP/3 share after enterprise/ISP UDP/443 blocking fallback."""
    eff = float(client_h3_support) * (1.0 - float(udp_block_rate)) * 100.0
    fallback = float(client_h3_support) * float(udp_block_rate) * 100.0
    return f"effective_h3={eff:.2f}%, tcp_fallback_from_udp_block={fallback:.2f}%"


# --- Stage 2: Caching & Origin Protection (EDGE-05..08) ---
def origin_amp(chr_before, chr_after):
    """Origin traffic amplification ratio when Cache Hit Ratio drops from chr_before to chr_after."""
    m0 = 1.0 - float(chr_before)
    m1 = 1.0 - float(chr_after)
    amp = m1 / max(1e-9, m0)
    return f"miss_before={m0 * 100:.2f}%, miss_after={m1 * 100:.2f}%, origin_amplification={amp:.2f}x"


def shield_collapse(pops, shields, hot_overlap=0.80):
    """Origin request reduction from consolidating multi-POP misses through Origin Shield."""
    p = float(pops)
    s = float(shields)
    ov = float(hot_overlap)
    saved_frac = ov * (1.0 - s / p)
    rem_ratio = 1.0 - saved_frac
    return f"origin_qps_remaining={rem_ratio * 100:.1f}%, reduction={saved_frac * 100:.1f}% ({p:.0f} POPs -> {s:.0f} shields)"


def vary_card(dims_ua, dims_lang, dims_enc, dims_cookie=1):
    """Cache key multiplicative cardinality explosion from unnormalized Vary/Query headers."""
    total = int(dims_ua) * int(dims_lang) * int(dims_enc) * int(dims_cookie)
    return (
        f"key_variants={total:,}x per URL (disk_eff_ratio={100.0 / max(1, total):.3f}%)"
    )


def herd_collapse(concurrent_miss_qps, collapse_eff, origin_cap_qps):
    """Thundering-herd origin load with and without single-flight request coalescing."""
    raw = float(concurrent_miss_qps)
    collapsed = raw * (1.0 - float(collapse_eff))
    cap = float(origin_cap_qps)
    return f"raw_qps={raw:,.0f}, collapsed_qps={collapsed:,.0f}, origin_util={collapsed / cap * 100:.1f}%"


def purge_qps(purged_keys, spread_window_s):
    """Instant vs jittered global purge origin revalidation QPS."""
    keys = float(purged_keys)
    win = max(1.0, float(spread_window_s))
    burst_qps = keys  # 1-second synchronous stampede
    spread_qps = keys / win
    return f"sync_1s_stampede={burst_qps:,.0f} QPS, jittered_{win:.0f}s={spread_qps:,.1f} QPS, peak_ratio={burst_qps / spread_qps:.1f}x"


# --- Stage 3: Edge Compute & Traffic Governance (EDGE-09..12) ---
def cold_start(isolate_ms, container_ms, cold_rate):
    """Expected cold-start overhead comparing V8 Isolate vs Container at given cold-start rate."""
    iso = float(isolate_ms)
    cnt = float(container_ms)
    p = float(cold_rate)
    return f"isolate_expected_add={iso * p:.3f} ms, container_expected_add={cnt * p:.3f} ms, tail_ratio={cnt / max(0.01, iso):.1f}x"


def kv_stale_prob(prop_delay_s, write_qps, hot_keys=1000):
    """Probability a read hits stale value during global eventual-consistency propagation window."""
    lam = float(write_qps) / max(1.0, float(hot_keys))
    p_stale = 1.0 - math.exp(-lam * float(prop_delay_s))
    return f"per_key_write_rate={lam:.4f}/s, stale_read_prob={p_stale * 100:.2f}% (window={float(prop_delay_s):.0f}s)"


def ddos_drop_cap(link_gbps, mpps_per_10g=14.88, nic_line_rate_ratio=1.0):
    """Minimum-size 64B packet line-rate Mpps capacity at given link bandwidth (Gbps)."""
    mpps = (float(link_gbps) / 10.0) * float(mpps_per_10g) * float(nic_line_rate_ratio)
    return f"link={float(link_gbps):.0f} Gbps, 64B_line_rate={mpps:.2f} Mpps"


def abr_rebuffer(video_mbps, avail_mbps, buffer_s):
    """Time until playback stalls when video bitrate exceeds available throughput."""
    v = float(video_mbps)
    a = float(avail_mbps)
    b = float(buffer_s)
    if a >= v:
        return f"sustainable (surplus={a - v:.2f} Mbps, no rebuffer)"
    stall_s = b * v / (v - a)
    return f"deficit={v - a:.2f} Mbps, time_to_rebuffer={stall_s:.1f} s (from {b:.1f}s buffer)"


def media_egress_bw(concurrent_viewers, bitrate_mbps):
    """Aggregate global CDN egress bandwidth (Tbps) for concurrent streaming viewers."""
    tbps = float(concurrent_viewers) * float(bitrate_mbps) / 1e6
    return f"viewers={int(concurrent_viewers):,}, avg_bitrate={float(bitrate_mbps):.2f} Mbps -> egress={tbps:.3f} Tbps"


def long_conn_mem(
    connections,
    active_share=0.10,
    idle_kib=28.0,
    active_kib=252.0,
    ports_per_ip=55296,
    safe_util=0.80,
):
    """Memory floor (GiB) and required egress source IPs for stateful long-connection gateways."""
    n = int(float(connections))
    a = float(active_share)
    avg_kib = (1.0 - a) * float(idle_kib) + a * float(active_kib)
    gib = n * avg_kib / (1024.0 * 1024.0)
    usable_ports = max(1, int(float(ports_per_ip) * float(safe_util)))
    ips_safe = math.ceil(n / usable_ports)
    return (
        f"conns={n:,}, avg={avg_kib:.1f} KiB/conn -> mem={gib:.2f} GiB, "
        f"safe_egress_ips={ips_safe} (at {usable_ports:,} ports/IP)"
    )


def drain_redundancy(median_life_min, drain_min, deploy_interval_min=60.0):
    """Passive graceful drain residual connection share and multi-generation fleet redundancy."""
    med = float(median_life_min)
    t_drain = float(drain_min)
    t_dep = float(deploy_interval_min)
    lam = math.log(2.0) / med
    rem_pct = math.exp(-lam * t_drain) * 100.0
    t_1pct = math.log(100.0) / lam
    gen4_factor = sum(math.exp(-lam * k * t_dep) for k in range(4))
    return (
        f"residual_at_{t_drain:.0f}m={rem_pct:.2f}%, time_to_1pct={t_1pct:.1f} min, "
        f"4gen_passive_factor={gen4_factor:.3f}x"
    )


def reconnect_storm(
    dropped_conns,
    spread_s=60.0,
    resume_rate=0.85,
    full_tls_ms=0.45,
    resumed_tls_ms=0.08,
    catchup_k=1.5,
):
    """Reconnect storm peak conn/s, TLS handshake vCPU cores and Last-Event-ID catch-up QPS."""
    n = float(dropped_conns)
    w = max(1.0, float(spread_s))
    r = float(resume_rate)
    avg_ms = (1.0 - r) * float(full_tls_ms) + r * float(resumed_tls_ms)
    peak_rps = n / w
    vcpus = (peak_rps * avg_ms) / 1000.0
    sync_vcpus = (n * float(full_tls_ms)) / 1000.0
    catchup_qps = peak_rps * float(catchup_k)
    return (
        f"peak={peak_rps:,.1f} conn/s, tls_vcpus={vcpus:.1f} (vs 1s_sync={sync_vcpus:.1f}, "
        f"reduction={sync_vcpus / max(1e-6, vcpus):.1f}x), catchup_qps={catchup_qps:,.1f}"
    )


# --- Stage 4: Client & Mobile Resilience (EDGE-13..16) ---
def mobile_loss_tput(rtt_ms, loss_rate, mss_bytes=1460):
    """Mathis TCP Reno upper-bound throughput under random packet loss (Mbps)."""
    rtt_s = float(rtt_ms) / 1000.0
    p = max(1e-9, float(loss_rate))
    mss = float(mss_bytes)
    bps = (mss * 8.0 * 1.22) / (rtt_s * math.sqrt(p))
    return f"mathis_tcp_ceiling={bps / 1e6:.2f} Mbps (RTT={float(rtt_ms):.0f}ms, loss={p * 100:.2f}%)"


def retry_amp(hops, retry_prob, max_attempts=3):
    """Cascading retry amplification across N chained hops when each hop retries up to max_attempts."""
    # Per hop expected attempts for geometric failure probability p capped at M attempts: (1 - p^M)/(1 - p)
    p = float(retry_prob)
    m = int(max_attempts)
    per_hop = (1.0 - p**m) / (1.0 - p) if abs(1.0 - p) > 1e-9 else float(m)
    total = per_hop ** int(hops)
    worst = float(m) ** int(hops)
    return f"expected_amp={total:.2f}x (per_hop={per_hop:.2f}x), worst_case_100pct_fail={worst:.0f}x"


def rollout_sample(base_crash_rate, rel_jump=2.0, power=0.80):
    """Minimum cohort size per arm (two-proportion z-test, alpha=0.05) to detect rel_jump crash increase."""
    p1 = float(base_crash_rate)
    p2 = min(0.99, p1 * float(rel_jump))
    pw = float(power)
    if not (0.0 < pw < 1.0):
        raise ValueError(f"power must be in (0, 1), got {pw}")
    p_bar = 0.5 * (p1 + p2)
    z_a = 1.959964
    z_b = NormalDist().inv_cdf(pw)
    n = (
        (
            z_a * math.sqrt(2 * p_bar * (1 - p_bar))
            + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))
        )
        / (p2 - p1)
    ) ** 2
    return f"min_cohort_per_arm={math.ceil(n):,} devices (base={p1 * 100:.3f}% -> {p2 * 100:.3f}%)"


def longtail_compat(monthly_retention, months):
    """Remaining active client share still on an old version after N months of exponential decay."""
    rem = (float(monthly_retention) ** float(months)) * 100.0
    return f"remaining_old_version_share={rem:.2f}% after {float(months):.0f} months (r={float(monthly_retention):.2f}/mo)"


def sync_queue_drain(offline_ops, drain_ops_per_s, concurrency_factor=1.0):
    """Client offline mutation backlog drain duration on reconnect."""
    sec = float(offline_ops) / max(
        1e-6, float(drain_ops_per_s) * float(concurrency_factor)
    )
    return f"backlog={int(offline_ops):,} ops, drain_time={sec:.1f} s ({sec / 60.0:.2f} min)"


# --- Stage 5: Observability, FinOps & Chaos (EDGE-17..20) ---
def rum_bias(true_err, pre_js_blind_frac=0.80):
    """Page-level JS RUM apparent error rate under pre-JS survivorship bias."""
    f = float(true_err)
    b = float(pre_js_blind_frac)
    f_rum = (f * (1.0 - b)) / (1.0 - f * b)
    return f"true_err={f * 100:.2f}%, js_rum_apparent={f_rum * 100:.2f}%, underreport_ratio={f / max(1e-9, f_rum):.2f}x"


def simpson_mask(region_share, region_err, global_base_err=0.0002):
    """Global blended error rate and availability masking a severe regional outage."""
    w = float(region_share)
    e_r = float(region_err)
    e_0 = float(global_base_err)
    e_g = (1.0 - w) * e_0 + w * e_r
    return f"global_blended_err={e_g * 100:.3f}%, global_avail={(1.0 - e_g) * 100:.3f}% (region_err={e_r * 100:.1f}%)"


def log_egress_cost(qps, bytes_per_log, zstd_ratio, usd_per_gb=0.08):
    """Monthly cross-continent raw vs Zstd-compressed edge log egress cost."""
    daily_raw_tb = float(qps) * float(bytes_per_log) * 86400.0 / 1e12
    monthly_raw_gb = daily_raw_tb * 30.0 * 1000.0
    raw_cost = monthly_raw_gb * float(usd_per_gb)
    zstd_cost = raw_cost / max(1.0, float(zstd_ratio))
    return f"daily_raw={daily_raw_tb:.2f} TB/d, raw_cost=${raw_cost:,.0f}/mo, zstd_cost=${zstd_cost:,.0f}/mo"


def billing_95th(days, base_gbps, burst_gbps, usd_per_gbps_mo, burst_hours):
    """95th-percentile 30-day 5-minute cliff monthly billing calculator."""
    drop_pts = round(int(days) * 24 * 12 * 0.05)
    burst_pts = round(float(burst_hours) * 12)
    billed = float(burst_gbps) if burst_pts > drop_pts else float(base_gbps)
    cost = billed * float(usd_per_gbps_mo)
    state = "CLIFF_BREACHED" if burst_pts > drop_pts else "CLIPPED_SAFE"
    return f"drop_allowance={drop_pts} pts ({drop_pts / 12.0:.1f}h), burst={burst_pts} pts -> {state}, billed={billed:.0f} Gbps, cost=${cost:,.0f}/mo"


def pop_spill(base_util_pct, hotspot_spill_share=0.60):
    """Single POP evacuation projected hotspot neighbor utilization."""
    u = float(base_util_pct)
    s = float(hotspot_spill_share)
    u_after = u * (1.0 + s)
    redline = 100.0 / (1.0 + s)
    return f"hotspot_after={u_after:.1f}% (static_stability_redline={redline:.1f}%)"


def chaos_budget(real_user_share, stop_min, slice_err_frac, slo_pct=99.95):
    """Single chaos experiment monthly SLO error budget consumption."""
    monthly_budget_min = 30.0 * 24.0 * 60.0 * (1.0 - float(slo_pct) / 100.0)
    burn_min = float(stop_min) * float(real_user_share) * float(slice_err_frac)
    pct = burn_min / monthly_budget_min * 100.0
    return f"equiv_outage={burn_min:.4f} min ({burn_min * 60:.2f} s), monthly_budget_burn={pct:.2f}% (of {monthly_budget_min:.2f}m)"


FORMULAS = {
    "bgp_converge": bgp_converge,
    "dns_ttl_drain": dns_ttl_drain,
    "multi_cdn_avail": multi_cdn_avail,
    "handshake_rtt": handshake_rtt,
    "quic_udp_ratio": quic_udp_ratio,
    "origin_amp": origin_amp,
    "shield_collapse": shield_collapse,
    "vary_card": vary_card,
    "herd_collapse": herd_collapse,
    "purge_qps": purge_qps,
    "cold_start": cold_start,
    "kv_stale_prob": kv_stale_prob,
    "ddos_drop_cap": ddos_drop_cap,
    "abr_rebuffer": abr_rebuffer,
    "media_egress_bw": media_egress_bw,
    "long_conn_mem": long_conn_mem,
    "drain_redundancy": drain_redundancy,
    "reconnect_storm": reconnect_storm,
    "mobile_loss_tput": mobile_loss_tput,
    "retry_amp": retry_amp,
    "rollout_sample": rollout_sample,
    "longtail_compat": longtail_compat,
    "sync_queue_drain": sync_queue_drain,
    "rum_bias": rum_bias,
    "simpson_mask": simpson_mask,
    "log_egress_cost": log_egress_cost,
    "billing_95th": billing_95th,
    "pop_spill": pop_spill,
    "chaos_budget": chaos_budget,
}


def run_chapter(target: str) -> int:
    calc_dir = ROOT / "calc"
    if target == "all":
        scripts = sorted(calc_dir.glob("[0-9][0-9].py"))
    else:
        nn = f"{int(target):02d}"
        scripts = [calc_dir / f"{nn}.py"]
    for sc in scripts:
        if not sc.exists():
            print(f"ERROR: {sc} not found", file=sys.stderr)
            return 1
        rc = subprocess.run(
            [sys.executable, str(sc), "--selftest"], check=False
        ).returncode
        if rc != 0:
            return rc
    return 0


def selftest() -> int:
    assert "0.60 min" in dns_ttl_drain(60, 0.05, 300)
    assert "5.00x" in origin_amp(0.98, 0.90)
    assert "4.76%" in rum_bias(0.20, 0.80)
    assert "99.531%" in simpson_mask(0.03, 0.15, 0.0002)
    assert "$450,000/mo" in billing_95th(30, 100, 300, 1500, 37)
    assert "$150,000/mo" in billing_95th(30, 100, 300, 1500, 35)
    assert "104.0%" in pop_spill(65, 0.60)
    assert "0.01%" in chaos_budget(0.02, 0.5, 0.20, 99.95)
    assert "$1,658,880/mo" in log_egress_cost(10_000_000, 800, 6.5, 0.08)
    # Smoke-call every formula
    assert bgp_converge(30, 60, 0.08)
    assert multi_cdn_avail(0.999, 0.999, 0.05)
    assert handshake_rtt(50)
    assert quic_udp_ratio(0.85, 0.05)
    assert shield_collapse(200, 4, 0.80)
    assert vary_card(12, 4, 3, 10)
    assert herd_collapse(500, 0.85, 1000)
    assert "1,666.7 QPS" in purge_qps(50000, 30)
    assert cold_start(1.5, 120, 0.02)
    assert kv_stale_prob(60, 1000, 5)
    assert ddos_drop_cap(1000)
    assert "38.4 s" in abr_rebuffer(8.0, 5.5, 12.0)
    assert "12.0 s" in abr_rebuffer(8.0, 0.0, 12.0)
    assert media_egress_bw(1_000_000, 4.5)
    assert "48.07 GiB" in long_conn_mem(1_000_000, 0.10, 28, 252, 55296)
    assert "safe_egress_ips=23" in long_conn_mem(1_000_000, 0.10, 28, 252, 55296)
    assert "70.71%" in drain_redundancy(30, 15, 60)
    assert "199.3 min" in drain_redundancy(30, 15, 60)
    assert "tls_vcpus=2.3" in reconnect_storm(1_000_000, 60, 0.85)
    assert mobile_loss_tput(80, 0.02)
    assert retry_amp(3, 0.30, 4)
    assert "23,511" in rollout_sample(0.001, 2.0, 0.80)
    assert rollout_sample(0.001, 2.0, 0.90) != rollout_sample(0.001, 2.0, 0.95)
    assert longtail_compat(0.92, 18)
    assert sync_queue_drain(5000, 200)
    rc = run_chapter("all")
    if rc != 0:
        return rc
    scripts_count = len(list((ROOT / "calc").glob("[0-9][0-9].py")))
    print(
        f"arith.py selftest OK ({len(FORMULAS)} formulas + {scripts_count} chapter calc scripts)"
    )
    return 0


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[1]
    if cmd == "--selftest":
        return selftest()
    if cmd == "run":
        target = argv[2] if len(argv) > 2 else "all"
        return run_chapter(target)
    if cmd in FORMULAS:
        print(FORMULAS[cmd](*argv[2:]))
        return 0
    print(
        f"Unknown command: {cmd}. Available: {', '.join(sorted(FORMULAS))}, run, --selftest",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
