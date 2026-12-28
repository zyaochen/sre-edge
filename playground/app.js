/* ==========================================================================
   SRE-Edge 手绘交互游乐场 · Modules
   8 个模块：Anycast 撤路由 / DNS TTL 稽留 / 原点防护与回源 /
   缓存键碎片 / 惊群与请求合并 / 边缘冷启动 / 95 分位带宽计费 / 边缘剧场。
   数字口径取自 calc/01,02,04,05,06,07,09,19 与正文。
   ========================================================================== */
(function () {
  "use strict";

  const PG = window.PG;
  const { appState, awardBadge } = PG;
  const {
    $, esc, f1, toneVar, mkRng, hashSeed,
    sketchLine, sketchArrow, sketchRect, sketchCircle, sketchZigzag, sketchSpeechBubble,
    svgText, measureApprox, formatTs, wrapSvg,
    renderStatusCard, renderExplainer,
    setCaption, setPlaybackUI, stopPlayback,
  } = PG;

  /* =========================================================================
     TAB 0: Anycast 撤路由劇本（calc/01 bgp_withdrawal_convergence_model）
     ========================================================================= */

  const tabAnycast = {
    activeConns: 120000, meanS: 180, mode: 2, // index into modes
    modes: [
      { name: "硬断会话", detectS: 0, convS: 120, drainS: 0, bhS: 120 },
      { name: "显式 WITHDRAW", detectS: 6, convS: 15, drainS: 0, bhS: 21 },
      { name: "优雅撤路由 60s", detectS: 0, convS: 15, drainS: 60, bhS: 0 },
      { name: "优雅撤路由 180s", detectS: 0, convS: 15, drainS: 180, bhS: 0 },
    ],
    arrival() { return this.activeConns / this.meanS; },
    abortPct() { const m = this.modes[this.mode]; return m.drainS === 0 ? 1 : Math.exp(-m.drainS / this.meanS); },
    aborted() { return Math.round(this.activeConns * this.abortPct()); },
    synDropped() { return Math.round(this.arrival() * this.modes[this.mode].bhS); },
    render() {
      const W = 780, H = 440;
      const m = this.modes[this.mode];
      const aborted = this.aborted(), synD = this.synDropped();
      let svg = "";

      // timeline
      const x0 = 80, x1 = W - 40, y = 120;
      const tEnd = 180;
      const xOf = (t) => x0 + (t / tEnd) * (x1 - x0);
      svg += sketchLine(x0, y, x1, y, { seed: "ac-ax", stroke: "var(--ink)", width: 2.4, single: true });
      svg += svgText(x1, y + 20, "秒 →", { anchor: "end", size: 11, mono: true, fill: "var(--ink-muted)" });

      const stages = [];
      let tCur = 0;
      if (m.detectS > 0) { stages.push({ label: `detect ${m.detectS}s`, t: tCur + m.detectS, tone: "amber" }); tCur += m.detectS; }
      stages.push({ label: `BGP 收敛 ${m.convS}s`, t: tCur + m.convS, tone: "blue" }); tCur += m.convS;
      if (m.drainS > 0) { stages.push({ label: `drain ${m.drainS}s`, t: tCur + m.drainS, tone: "green" }); tCur += m.drainS; }
      if (m.bhS > 0) { stages.push({ label: `黑洞 ${m.bhS}s`, t: m.bhS, tone: "red" }); }

      let px = x0;
      stages.forEach((s, i) => {
        const sx = xOf(s.t);
        svg += sketchArrow(px, y + 30 + i * 30, sx, y + 30 + i * 30, { seed: `ac-s-${i}`, stroke: toneVar(s.tone, "stroke"), width: 2.4 });
        svg += sketchCircle(sx, y + 30 + i * 30, 7, { seed: `ac-c-${i}`, fill: toneVar(s.tone, "fill"), stroke: toneVar(s.tone, "stroke"), width: 2 });
        svg += svgText((px + sx) / 2, y + 30 + i * 30 - 8, s.label, { size: 10, mono: true, weight: 700, fill: toneVar(s.tone, "text") });
        px = sx;
      });

      // impact cards
      svg += sketchRect(70, 250, 320, 118, { seed: "ac-i1", fill: aborted > 1000 ? "var(--red-fill)" : "var(--green-fill)", stroke: "var(--ink)", width: 2, shadow: true });
      svg += svgText(94, 278, "被掐会话", { anchor: "start", size: 12, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 312, aborted > 0 ? `${(aborted / 1000).toFixed(1)}K 连接 (${(this.abortPct() * 100).toFixed(1)}%)` : "0（drain 完整）", { anchor: "start", size: 16, mono: true, weight: 700, fill: aborted > 1000 ? "var(--red-text)" : "var(--green-text)" });
      svg += svgText(94, 340, aborted > 0 ? "长连接先看 abort 比例下包祠" : "drain 充分则使用过期参数", { anchor: "start", size: 9.5, mono: true, fill: "var(--ink-muted)" });

      svg += sketchRect(410, 250, 300, 118, { seed: "ac-i2", fill: synD > 1000 ? "var(--red-fill)" : "var(--green-fill)", stroke: "var(--ink)", width: 2, shadow: true });
      svg += svgText(434, 278, "黑洞新 SYN", { anchor: "start", size: 12, weight: 700, fill: "var(--ink)" });
      svg += svgText(434, 312, synD > 0 ? `${(synD / 1000).toFixed(1)}K 新连接` : "0", { anchor: "start", size: 16, mono: true, weight: 700, fill: synD > 1000 ? "var(--red-text)" : "var(--green-text)" });
      svg += svgText(434, 340, "路由黑洞期间总玄的 SYN", { anchor: "start", size: 9.5, mono: true, fill: "var(--ink-muted)" });

      svg += sketchRect(70, 380, W - 140, 50, { seed: "ac-card", fill: "var(--blue-fill)", stroke: "var(--blue-stroke)", width: 2, shadow: true });
      svg += svgText(W / 2, 402, `${m.name}：abort ${(this.abortPct() * 100).toFixed(1)}% × «${this.activeConns.toLocaleString()}» + SYN 黑洞 ${(synD / 1000).toFixed(1)}K`, { size: 12, mono: true, weight: 700, fill: "var(--blue-text)" });
      svg += svgText(W / 2, 424, aborted === 0 && synD === 0 ? "全绿：RFC 8326 优雅撤路由 + 充分drain = 原并发体验无损" : "RFC 8326 GRACEFUL_SHUTDOWN（65535:0）+ drain 是压平滑 Anycast 撤路由的唯一现代办法", { size: 10.5, weight: 700, fill: aborted === 0 && synD === 0 ? "var(--green-text)" : "var(--blue-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `${m.name}：${(this.abortPct() * 100).toFixed(1)}% × ${this.activeConns.toLocaleString()} 活跃连接 abort、黑洞期新 SYN 丢 ${(synD / 1000).toFixed(1)}K。撤路由策略不是「能不能滚」，是「现有连接和新连接各自受多少罪」。切剧本看三档。`,
        aborted > 1000 || synD > 1000
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "Anycast 撤路由：连接 vs SYN 的拆账";
      $("stage-subtitle").textContent = "硬断 / 显式 WITHDRAW / 优雅 drain：三个劇本怎么决定连接损失与 SYN 黑洞";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${aborted + synD > 1000 ? "var(--red-stroke)" : "var(--green-stroke)"}">${m.name}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        aborted + synD > 1000 ? "violated" : "ok",
        "撤路由劇本",
        m.name,
        [
          { label: "活跃连接", val: `${(this.activeConns / 1000).toFixed(0)}K`, cls: "blue" },
          { label: "abort", val: `${(this.abortPct() * 100).toFixed(1)}%`, cls: aborted > 1000 ? "red" : "green" },
          { label: "abort 连接", val: `${(aborted / 1000).toFixed(1)}K`, cls: aborted > 1000 ? "red" : "green" },
          { label: "SYN 黑洞", val: `${(synD / 1000).toFixed(1)}K`, cls: synD > 1000 ? "red" : "green" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>撤路由劇本</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>活跃连接 = <strong>${(this.activeConns / 1000).toFixed(0)}K</strong> · 连接均寿 ${this.meanS}s</span></div>
          <input class="ctrl-slider" type="range" min="10000" max="500000" step="10000" value="${this.activeConns}" data-ac="activeConns" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>劇本模式</span></div>
          <div class="seg-control">
            ${this.modes.map((mm, i) => `<button class="seg-btn ${this.mode === i ? (i === 0 ? "active red-active" : i === 1 ? "active amber-active" : "active green-active") : ""}" data-ac-m="${i}" type="button">${mm.name}</button>`).join("")}
          </div>
        </div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么不能「直接切断 POP 跑人」？",
        `<p>BGP 收敛是秒级、 TCP 长连接跨越分钟级。直接断 POP 会 abort 现有连接，也会造成 SEC 黑洞，影响新连接——即时在现代云同时在用。RFC 8326 优雅关闭（GRACEFUL_SHUTDOWN community 65535:0 + 健康探针） + 连接 drain 是压平滑 Anycast 撤路由的标准现代模式。</p>
         <ul>
           <li><strong>硬断会话</strong>：无健康检查、共用 HoldTime90s + MRAI30s，黑洞 ~120s，abort 100%。</li>
           <li><strong>显式 WITHDRAW</strong>：健康探针上报上游走，BGP 收敛 ~15s，黑洞 ~21s，abort 仍全量。</li>
           <li><strong>RFC 8326 + drain 60–180s</strong>：給长连接完整close的间隔——abort 比例变 exp(-drain/mean)，60s=71.7%、180s=36.8%；黑洞 0。</li>
         </ul>`,
        "../01-anycast-bgp-edge-ingress/",
        "EDGE-01 Anycast/BGP 边缘入口"
      );

      $("controls-panel").querySelectorAll("[data-ac]").forEach((el) => {
        if (el.dataset.ac) el.oninput = () => { this[el.dataset.ac] = Number(el.value); this.render(); };
      });
      $("controls-panel").querySelectorAll("[data-ac-m]").forEach((b) => {
        b.onclick = () => { this.mode = Number(b.dataset.acM); this.render(); };
      });
      if (this.mode === 2 || this.mode === 3) awardBadge("anycast_grace");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.activeConns = 120000; this.meanS = 180; this.mode = 2; this.render(); },
  };

  /* =========================================================================
     TAB 1: DNS TTL 稽留（calc/02 ttl_residual_decay_model）
     ========================================================================= */

  const tabDns = {
    ttlS: 300, churnPct: 40, authQps: 1000,
    residual() { return this.churnPct / 100 * Math.exp(-(Date.now() % 1000) / this.ttlS); }, // stylized
    qps() { return Math.round(this.authQps * (1 + (this.churnPct / 100) * (60 / this.ttlS * 60))); },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const x0 = 96, x1 = W - 40, yBot = 330, yTop = 80;
      const xOf = (t) => x0 + (t / (this.ttlS * 2)) * (x1 - x0);
      svg += sketchLine(x0, yBot, x1, yBot, { seed: "dn-ax", stroke: "var(--ink)", width: 2, single: true });
      svg += svgText(x1, yBot + 20, "时间 →", { anchor: "end", size: 11, mono: true, fill: "var(--ink-muted)" });
      svg += sketchLine(x0, yBot, x0, yTop, { seed: "dn-ay", stroke: "var(--ink)", width: 2, single: true });
      svg += svgText(x0 - 8, yTop - 4, "残留流量 %", { anchor: "end", size: 11, mono: true, fill: "var(--ink-muted)" });

      // residual decay curve
      let prev = null;
      for (let t = 0; t <= this.ttlS * 2; t += this.ttlS / 30) {
        const r = this.churnPct * Math.exp(-t / this.ttlS);
        const px = xOf(t), py = yBot - (r / this.churnPct) * (yBot - yTop);
        if (prev) svg += sketchLine(prev[0], prev[1], px, py, { seed: `dn-${(t * 10) | 0}`, stroke: "var(--amber-stroke)", width: 3, single: true });
        prev = [px, py];
      }
      // marker at TTL
      const tx = xOf(this.ttlS), tPy = yBot - (this.churnPct * Math.exp(-1) / this.churnPct) * (yBot - yTop);
      svg += sketchLine(tx, yTop, tx, yBot, { seed: "dn-t", stroke: "var(--red-stroke)", width: 2, dashed: "6 4", single: true });
      svg += sketchCircle(tx, tPy, 9, { seed: "dn-tc", fill: "var(--red-fill)", stroke: "var(--red-stroke)", width: 2.4 });
      svg += svgText(tx + 10, tPy, `t=TTL 时仍残 ${(this.churnPct * Math.exp(-1)).toFixed(1)}%（约 36.8%）`, { anchor: "start", size: 11, mono: true, weight: 700, fill: "var(--red-stroke)" });

      // card
      const authExtra = Math.round(this.authQps * (this.churnPct / 100) * (300 / this.ttlS));
      svg += sketchRect(70, 358, W - 140, 74, { seed: "dn-card", fill: "var(--amber-fill)", stroke: "var(--amber-stroke)", width: 2, shadow: true });
      svg += svgText(94, 384, `TTL=${this.ttlS}s · 切换要搬 ${this.churnPct}% 流量：计划切换后权重变化瞬间仍残 ${(this.churnPct * Math.exp(-1)).toFixed(1)}%`, { anchor: "start", size: 12, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 410, `权威服务器侧：TTL=${this.ttlS}s 下看到额外 ~${authExtra.toLocaleString()} QPS 稽留查询；TTL 越短切换快但 authority QPS 越大`, { anchor: "start", size: 11, weight: 700, fill: "var(--amber-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `DNS 不是「改了就马上生效」——resolver 按 TTL 缓存：TTL=${this.ttlS}s 时切换后的 t=TTL 点仍残 ${(this.churnPct * Math.exp(-1)).toFixed(1)}%（约 36.8%）。要等 5 个 TTL 才完成「切换」。把 TTL 拖小看急性与权威压力的对换。`,
        false
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "DNS TTL：流量切换的「残留物理」";
      $("stage-subtitle").textContent = "改记录瞬间只切走 ~63%，剩下按指数衰减；TTL 越短权威压力越大";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:var(--amber-stroke)">TTL ${this.ttlS}s</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        "ok", "TTL 对换",
        `残留 ${(this.churnPct * Math.exp(-1)).toFixed(1)}%`,
        [
          { label: "TTL", val: `${this.ttlS}s`, cls: "blue" },
          { label: "迁移幅度", val: `${this.churnPct}%`, cls: "amber" },
          { label: "t=TTL 残留", val: `${(this.churnPct * Math.exp(-1)).toFixed(1)}%`, cls: "red" },
          { label: "权威额外 QPS", val: `~${authExtra.toLocaleString()}`, cls: "blue" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>TTL 与切换</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>TTL = <strong>${this.ttlS}</strong> s（低 = 快切换高权威压力）</span></div>
          <input class="ctrl-slider" type="range" min="30" max="3600" step="30" value="${this.ttlS}" data-dn="ttlS" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>切换流量 = <strong>${this.churnPct}%</strong> · 权威 ${this.authQps} QPS</span></div>
          <input class="ctrl-slider" type="range" min="10" max="90" step="5" value="${this.churnPct}" data-dn="churnPct" /></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么「DNS 切完了」老 POP 还在收流量？",
        `<p>DNS 解析结果是强缓存的（递归 resolver + 各级 forwarder + 客户端 stub 都按 TTL）。改变权威记录只是「新查询会走新的」，已缓存的结果要等 TTL 到期才被重新查——这就是「已经过了 TTL 还有 37% 残留」的来源。</p>
         <ul>
           <li><strong>衰减</strong>：残留流量 = 迁移幅度 × exp(-t/TTL)：t=TTL 时 → 36.8%、t=2TTL → 13.5%、t=5TTL → <1%。要「真实切完」要等 5×TTL.</li>
           <li><strong>口径业务</strong>：TTL=300 是「快 & 从容」的暖区（切换 ≤25 分钟、权威压力 ~2×）；TTL=86400下 60 秒才完成 7%。</li>
           <li><strong>现代 resolver</strong>：很多 resolver 帽住 max TTL（默认不受权威建议）；GSLB、weighted RR 又把DNS 用成「软切换」。</li>
         </ul>`,
        "../02-dns-global-traffic-routing/",
        "EDGE-02 DNS 与全局流量路由"
      );

      $("controls-panel").querySelectorAll("[data-dn]").forEach((el) => {
        el.oninput = () => { this[el.dataset.dn] = Number(el.value); this.render(); };
      });
      if (this.ttlS < 60) awardBadge("dns_ttl");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.ttlS = 300; this.churnPct = 40; this.authQps = 1000; this.render(); },
  };

  /* =========================================================================
     TAB 2: 原点防护与回源倍增（calc/05 model1 hit_ratio_origin_amplification）
     ========================================================================= */

  const tabOrigin = {
    hitPct: 85, shieldTiers: 1, popCount: 120, perPopRps: 250,
    originAmp() { return 1 / (1 - this.hitPct / 100); },
    shieldLoad() { return this.popCount * this.perPopRps * (1 - this.hitPct / 100) / Math.max(1, this.shieldTiers); },
    render() {
      const W = 780, H = 440;
      const amp = this.originAmp(), load = this.shieldLoad();
      let svg = "";

      // funnel: edge -> shield -> origin
      const lanes = [
        { name: "边缘 POP 总流量", load: this.popCount * this.perPopRps, tone: "blue", x: 100 },
        { name: `${this.shieldTiers === 0 ? "直接回源" : `经 ${this.shieldTiers} 级 Origin Shield`}`, load: this.shieldTiers === 0 ? this.popCount * this.perPopRps * (1 - this.hitPct / 100) : load, tone: "purple", x: 350 },
        { name: "到 Origin", load: this.popCount * this.perPopRps * (1 - this.hitPct / 100) / Math.max(1, this.shieldTiers), tone: "red", x: 590 },
      ];
      const maxL = this.popCount * this.perPopRps;
      lanes.forEach((l, i) => {
        const h = Math.max(20, (l.load / maxL) * 250);
        const y = 90 + i * 30;
        svg += sketchRect(l.x, 90, 140, h, { seed: `or-${i}`, fill: toneVar(l.tone, "fill"), stroke: toneVar(l.tone, "stroke"), width: 2, shadow: i === 2 });
        svg += svgText(l.x + 70, 90 - 10, l.name, { size: 10.5, weight: 700, fill: "var(--ink)" });
        svg += svgText(l.x + 70, 90 + h + 18, `${(l.load / 1000).toFixed(1)}K rps`, { size: 11, mono: true, weight: 700, fill: toneVar(l.tone, "text") });
      });

      svg += sketchRect(70, 390, W - 140, 42, { seed: "or-card", fill: "var(--red-fill)", stroke: "var(--red-stroke)", width: 2, shadow: true });
      svg += svgText(W / 2, 416, `命中率 ${this.hitPct}%：回源放大 ×${amp.toFixed(1)}（每降 1% 命中率回源一次多 ${((this.hitPct / 100 - (this.hitPct - 1) / 100) / (1 - (this.hitPct - 1) / 100) * 100 / 1).toFixed(1)}%）`, { size: 12, weight: 700, fill: "var(--red-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `命中率从 ${this.hitPct}% 变 ${this.hitPct - 1}%：原点请求 ×${((1 - (this.hitPct - 1) / 100) / (1 - this.hitPct / 100)).toFixed(2)}（只多 1% 命中率直接把回源压掉 ${((this.hitPct / 100 - (this.hitPct - 1) / 100) / (1 - (this.hitPct - 1) / 100) * 100).toFixed(0)}%）。再加上 ${this.shieldTiers} 级 Origin Shield，每 POP 的回源被合并。拖命中率与 Shield 级数看。`,
        amp > 6
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "回源放大：命中率的幂字價值";
      $("stage-subtitle").textContent = "Origin Load = (1-Hit) ×(tier 合并)：命中率每多 1% 原点少付出一个幂级";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:var(--red-stroke)">×${amp.toFixed(1)}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        amp > 6 ? "warn" : "ok",
        "源站压力",
        `放大幅度 ×${amp.toFixed(1)}`,
        [
          { label: "缓存命中率", val: `${this.hitPct}%`, cls: "blue" },
          { label: "POP 总 QPS", val: `${(this.popCount * this.perPopRps / 1000).toFixed(0)}K`, cls: "blue" },
          { label: "Origin Shield 级", val: `${this.shieldTiers}`, cls: "purple" },
          { label: "源站负载", val: `${(load / 1000).toFixed(1)}K rps`, cls: load / (this.popCount * this.perPopRps) > 0.3 ? "red" : "green" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>缓存层级</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>命中率 = <strong>${this.hitPct}%</strong>（拖过 95% 看回源骤降）</span></div>
          <input class="ctrl-slider" type="range" min="50" max="99" step="0.5" value="${this.hitPct}" data-or="hitPct" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>POP 数 = ${this.popCount} · 每 POP ${this.perPopRps} rps = ${(this.popCount * this.perPopRps / 1000).toFixed(0)}K 总 QPS</span></div></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>Origin Shield 级数 = <strong>${this.shieldTiers}</strong>（0-4）</span></div>
          <input class="ctrl-slider" type="range" min="0" max="4" step="1" value="${this.shieldTiers}" data-or="shieldTiers" /></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么命中率 95% vs 99% 原点主动负载差 5&times;？",
        `<p>源站负载 = （1 - 命中率） × POP 总 QPS / Shield 合并比。命中率从 85%→95%：未命中 15%→5%，回源 ×3；从 95→99%：未命中 5%→1%，回源 ×5。命中率从来不是「越高越好」，每多一个点都是「原点少付一个数量级」。</p>
         <ul>
           <li><strong>本案</strong>：120 POP × 250 rps = 30K，命中率 85% → 4.5K 回源； 95% → 1.5K； 99% → 300。</li>
           <li><strong>Origin Shield</strong>：用一个中心 POP/区域 POP 先接边缘、穿透后才回源，能收劊百分之几百分之几。</li>
           <li><strong>取舍</strong>：Shield 多于 1 层有「合并」与「 Shield 单点」的双面性；一定要独立容量、TTL、容错。</li>
         </ul>`,
        "../05-multi-tier-cache-origin-shield/",
        "EDGE-05 多层缓存与 Origin Shield"
      );

      $("controls-panel").querySelectorAll("[data-or]").forEach((el) => {
        el.oninput = () => { this[el.dataset.or] = Number(el.value); this.render(); };
      });
      if (amp > 10) awardBadge("origin_amp");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.hitPct = 85; this.shieldTiers = 1; this.popCount = 120; this.perPopRps = 250; this.render(); },
  };

  /* =========================================================================
     TAB 3: 缓存键动制綴潜（calc/06 vary / query param explosion）
     ========================================================================= */

  const tabCacheKey = {
    qparams: 24, varyUa: 1, varyEnc: 1,
    baseKeys: 1e6,
    totalKeys() { return this.baseKeys * this.qparams * (this.varyUa ? 3 : 1) * (this.varyEnc ? 3 : 1); },
    originAmp() { return this.totalKeys() / this.baseKeys; },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const amp = this.originAmp();
      const x0 = 96, x1 = W - 40, yB = 320;

      // stacks
      const stacks = [
        { name: "纯 URL", n: this.baseKeys, tone: "green" },
        { name: `× ${this.qparams} query`, n: this.baseKeys * this.qparams, tone: "amber" },
        { name: `× Vary:UA`, n: this.baseKeys * this.qparams * (this.varyUa ? 3 : 1), tone: "purple" },
        { name: `× Vary:AE`, n: this.totalKeys(), tone: "red" },
      ];
      const maxLog = Math.log10(this.totalKeys());
      stacks.forEach((s, i) => {
        const h = (Math.log10(s.n) / maxLog) * 220;
        const x = x0 + i * 170;
        svg += sketchRect(x + 60, yB - h, 100, h, { seed: `ck-${i}`, fill: toneVar(s.tone, "fill"), stroke: toneVar(s.tone, "stroke"), width: 2 });
        svg += svgText(x + 110, yB - h - 8, s.n >= 1e6 ? `${(s.n / 1e6).toFixed(0)}M` : `${(s.n / 1e3).toFixed(0)}K`, { size: 11.5, mono: true, weight: 700, fill: toneVar(s.tone, "text") });
        svg += svgText(x + 110, yB + 18, s.name, { size: 10, weight: 700, fill: "var(--ink)" });
      });

      svg += sketchRect(70, 356, W - 140, 76, { seed: "ck-card", fill: amp > 100 ? "var(--red-fill)" : "var(--green-fill)", stroke: "var(--ink)", width: 2, shadow: true });
      svg += svgText(94, 382, `缓存键空间：1M URL × ${this.qparams} query × Vary:UA${this.varyUa ? "×3" : ""} × Vary:AE${this.varyEnc ? "×3" : ""} = ${(this.totalKeys() / 1e6).toFixed(0)}M 键`, { anchor: "start", size: 12, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 408, `原点放大 ×${amp.toFixed(0)}：Vary 组合不明面义上线就是缓存毒药——动态 query 是高频漏源 root cause`, { anchor: "start", size: 11.5, weight: 700, fill: amp > 100 ? "var(--red-text)" : "var(--green-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `缓存键是按「URL + query + Vary 头」组合：1M 个对象 × ${this.qparams} query 参数 × Vary:User-Agent${this.varyUa ? "(×3)" : ""} × Vary:Accept-Encoding${this.varyEnc ? "(×3)" : ""} = ${(this.totalKeys() / 1e6).toFixed(0)}M 键。CD 曾因此全部物化为上亿未命中。把 query / Vary 拖小看。`,
        amp > 100
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "缓存键：乘法 不是加法";
      $("stage-subtitle").textContent = "Vary 与 query 参数按笛卡尔积数量拆分缓存键——漏 Vary 或不规范化是「静默毒药」";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${amp > 100 ? "var(--red-stroke)" : "var(--green-stroke)"}">×${amp.toFixed(0)}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        amp > 100 ? "violated" : "ok",
        "缓存键基数",
        `${(this.totalKeys() / 1e6).toFixed(0)}M`,
        [
          { label: "基础 URLs", val: "1M", cls: "blue" },
          { label: "query 参数", val: `${this.qparams}`, cls: "amber" },
          { label: "Vary:UA", val: this.varyUa ? "on" : "off", cls: "purple" },
          { label: "Vary:AE", val: this.varyEnc ? "on" : "off", cls: "purple" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>缓存键约束</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>业务 query 参数 = <strong>${this.qparams}</strong>（软限、规范化后）</span></div>
          <input class="ctrl-slider" type="range" min="1" max="64" step="1" value="${this.qparams}" data-ck="qparams" /></div>
        <div class="ctrl-group">
          <label class="check-row"><input type="checkbox" data-ck-ua ${this.varyUa ? "checked" : ""}/> Vary: User-Agent（按设备拆分）</label>
          <label class="check-row"><input type="checkbox" data-ck-enc ${this.varyEnc ? "checked" : ""}/> Vary: Accept-Encoding（按编码拆分）</label>
        </div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么「一天前命中率还是 95%，第二天掉到 20%」？",
        `<p>CDN/代理缓存以「URL + query + Vary头」为键。开发新增了跟踪参数（utm_*、fbclid、_ga）、新搭 Vary 头（User-Agent、Accept-Encoding）、或忘了 query 规范化——缓存键空间就被各不相干的组合复制成原始大小的几十倍，几乎全是未命中。</p>
         <ul>
           <li><strong>本案</strong>：1M URL × 24 query × Vary:UA × Vary:AE = 216M 键——CD 命中直播跳，源站被 ×216 打。</li>
           <li><strong>Root cause</strong>：Vary 头在源站上设置，连 身带都必须被理解；缓存键设计在架构师层面.</li>
           <li><strong>解法</strong>：query 规范化（排序、剥 tracking、allowlist）、明确 Vary 子集、静态资源用 content hash 非 query。</li>
         </ul>`,
        "../06-cache-key-vary-poisoning/",
        "EDGE-06 缓存键与 Vary 潜毒"
      );

      $("controls-panel").querySelectorAll("[data-ck]").forEach((el) => {
        el.oninput = () => { this[el.dataset.ck] = Number(el.value); this.render(); };
      });
      $("controls-panel").querySelector("[data-ck-ua]").onchange = (e) => { this.varyUa = e.target.checked ? 1 : 0; this.render(); };
      $("controls-panel").querySelector("[data-ck-enc]").onchange = (e) => { this.varyEnc = e.target.checked ? 1 : 0; this.render(); };
      if (amp > 1000) awardBadge("cache_poison");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.qparams = 24; this.varyUa = 1; this.varyEnc = 1; this.render(); },
  };

  /* =========================================================================
     TAB 4: 惊群与请求合并（calc/07 model1_stampede_coalescing_peak）
     ========================================================================= */

  const tabHerd = {
    popCount: 120, perPopRps: 250, originRtMs: 400, shields: 4, mode: 1,
    inflight() { return this.perPopRps * (this.originRtMs / 1000) * this.popCount; },
    merged() {
      if (this.mode === 0) return this.inflight();
      if (this.mode === 1) return this.popCount;
      if (this.mode === 2) return this.shields;
      return 1;
    },
    reduction() { return this.inflight() / this.merged(); },
    render() {
      const W = 780, H = 440;
      const inFl = this.merged(), noCo = this.inflight();
      const reduce = this.reduction();
      let svg = "";

      const lanes = [
        { key: 0, name: "无合并（全部穿透）", val: noCo, tone: "red" },
        { key: 1, name: "L1 边缘合并（120 POP）", val: this.popCount, tone: "blue" },
        { key: 2, name: `L1 + ${this.shields} 区域 Shield`, val: this.shields, tone: "purple" },
        { key: 3, name: "L1 + 单全局 Shield", val: 1, tone: "green" },
      ];
      const maxLog = Math.log10(noCo);
      lanes.forEach((l, i) => {
        const y = 90 + i * 72;
        const active = this.mode === l.key;
        const h = Math.max(20, (Math.log10(l.val + 1) / maxLog) * 50);
        svg += sketchRect(70 + i * 30, y + 4, 560, h, { seed: `hr-${i}`, fill: active ? toneVar(l.tone, "fill") : "var(--paper-card)", stroke: toneVar(l.tone, "stroke"), width: active ? 3 : 2 });
        svg += svgText(96, y + h / 2 + 8, `${l.name}`, { anchor: "start", size: 11.5, weight: 700, fill: "var(--ink)" });
        svg += svgText(610, y + h / 2 + 8, `${(l.val).toLocaleString()} 并发回源`, { anchor: "end", size: 12, mono: true, weight: 700, fill: toneVar(l.tone, "text") });
        svg += `<g class="svg-clickable" data-hr-m="${l.key}"><rect x="70" y="${y}" width="580" height="60" fill="transparent"/></g>`;
      });

      svg += sketchRect(70, 384, W - 140, 48, { seed: "hr-card", fill: "var(--green-fill)", stroke: "var(--green-stroke)", width: 2, shadow: true });
      svg += svgText(W / 2, 404, `热点对象到期瞬间：${this.popCount} POP × 每 POP ${(this.perPopRps * this.originRtMs / 1000).toFixed(0)} 在飞回源 = ${noCo.toFixed(0)} 并发`, { size: 11.5, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(W / 2, 424, `合并后源站只负 ${inFl.toFixed(0)} 并发 → 压 ×${reduce.toFixed(0)}`, { size: 12, weight: 700, fill: "var(--green-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `热点对象在过期瞬间：每个 POP 都会同时产生 ${(this.perPopRps * this.originRtMs / 1000).toFixed(0)} 个在飞回源 × ${this.popCount} POP = ${noCo.toFixed(0)} 并发。合并后源站只见 ${inFl.toFixed(0)}（压 ×${reduce.toFixed(0)}）——请求合并是「缓存防惊群」的核心手段。`,
        false
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "惊群与请求合并：同热键的expiry同步";
      $("stage-subtitle").textContent = "热点对象过期瞬间低层当「请求乱雨」； request coalescing 把同 key 的回源合并成一";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:var(--green-stroke)">×${reduce.toFixed(0)} 压</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        "ok", "惊群防护",
        `×${reduce.toFixed(0)} 压缩`,
        [
          { label: "POP", val: `${this.popCount}`, cls: "blue" },
          { label: "每 POP 在飞", val: `${(this.perPopRps * this.originRtMs / 1000).toFixed(0)}`, cls: "amber" },
          { label: "未合并", val: `${noCo.toFixed(0)} 并发`, cls: "red" },
          { label: "合并后", val: `${inFl.toFixed(0)} 并发`, cls: "green" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>合并模式</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>POP 数 = ${this.popCount} · 响应 RT ${this.originRtMs}ms · L1 每 POP 在飞 = ${(this.perPopRps * this.originRtMs / 1000).toFixed(0)}</span></div></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>点上面四行切换合并模式看源站压力</span></div></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么一个热点对象过期能把源站干翻 5 分钟？",
        `<p>热点对象 TTL 到期所有 POP 同时镂空。每 POP 里又有多请求同时打到该 key，若没合并，每个 POP 都回源、每个回源都要 400ms——累计并发把源站压死几分钟。</p>
         <ul>
           <li><strong>Request Coalescing（request collapsing）</strong>：同 key 同时刻只让一根请求回源，其它等其返回并共享副本。Nginx proxy_cache_lock、Fastly request collapsing 同理。</li>
           <li><strong>量级</strong>：120 POP × 每 POP 100 在飞 = 12K 并发 vs 合并后 = 120（L1）、或 4（区域 Shield）、甚至 1（单 Shield）。</li>
           <li><strong>误用</strong>：不可缓存响应误走 Request Coalescing（无 Hit-for-Miss）反而会被串行化延迟爆炸——动态接口不该用。</li>
         </ul>`,
        "../07-request-coalescing-thundering-herd/",
        "EDGE-07 请求合并与惊群"
      );

      $("stage-host").querySelectorAll("[data-hr-m]").forEach((g) => {
        g.onclick = () => { this.mode = Number(g.dataset.hrM); this.render(); };
      });
      if (reduce > 100) awardBadge("herd_collapse");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.popCount = 120; this.perPopRps = 250; this.originRtMs = 400; this.shields = 4; this.mode = 1; this.render(); },
  };

  /* =========================================================================
     TAB 5: 边缘启动与隔离（calc/09 model1 runtime_coldstart_density）
     ========================================================================= */

  const tabIsolate = {
    runtime: "v8", // v8|jvm|wasm
    dens: 1000,
    coldstartMs() { return { wasm: 5, v8: 50, jvm: 2000 }[this.runtime]; },
    render() {
      const W = 780, H = 440;
      const runtimes = [
        { key: "wasm", name: "WebAssembly", start: 5, mem: "8–64 MiB", dwell: "ms 级" },
        { key: "v8", name: "V8 isolate", start: 50, mem: "30–100 MiB", dwell: "10ms 级" },
        { key: "jvm", name: "JVM", start: 2000, mem: "500+ MiB", dwell: "秒-分钟" },
      ];
      const cs = this.coldstartMs();
      let svg = "";

      const x0 = 96, x1 = W - 40, yB = 330, yTop = 60;
      const bw = (x1 - x0) / runtimes.length / 1.6;
      runtimes.forEach((r, i) => {
        const x = x0 + i * ((x1 - x0) / runtimes.length) + 8;
        const h = (Math.log10(r.start + 1) / Math.log10(2000)) * (yB - yTop);
        const active = this.runtime === r.key;
        svg += sketchRect(x, yB - h, bw, h, { seed: `is-${i}`, fill: active ? "var(--teal-fill)" : "var(--paper-card)", stroke: active ? "var(--teal-stroke)" : "var(--ink-muted)", width: active ? 3 : 2 });
        svg += svgText(x + bw / 2, yB - h - 8, `${r.start}ms`, { size: 12, mono: true, weight: 700, fill: active ? "var(--teal-text)" : "var(--ink-muted)" });
        svg += svgText(x + bw / 2, yB + 18, r.name, { size: 11, weight: 700, fill: active ? "var(--ink)" : "var(--ink-muted)" });
        svg += svgText(x + bw / 2, yB + 36, r.mem + "·" + r.dwell, { size: 8.5, mono: true, fill: "var(--ink-muted)" });
        svg += `<g class="svg-clickable" data-is-m="${r.key}"><rect x="${x - 4}" y="${yTop}" width="${bw + 8}" height="${yB - yTop}" fill="transparent"/></g>`;
      });

      svg += sketchRect(70, 360, W - 140, 70, { seed: "is-card", fill: "var(--teal-fill)", stroke: "var(--teal-stroke)", width: 2, shadow: true });
      svg += svgText(94, 388, `${{ wasm: "Wasm", v8: "V8", jvm: "JVM" }[this.runtime]}冷启动 ${cs}ms：边缘每 POP 能同时跑 ${(this.dens / (cs / 10)).toFixed(0)} isolate（公允量）`, { anchor: "start", size: 12.5, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 412, `边缘「多租户」的意义是：百毫秒级冷启动 + MiB 级 isolate，一台边缘服务器能跑万个租户`, { anchor: "start", size: 11.5, weight: 700, fill: "var(--teal-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `Edge compute 的可扩展性藏在「冷启动与 isolate 内存」里：Wasm 5ms/5–20 MiB、V8 isolate 50ms/30–100 MiB、JVM 2000ms/500MiB+——加入一个新租户的成本差 2-3 个数量级。点不同 runtime。`,
        false
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "边缘 isolate：多租户的空间来自启动代价";
      $("stage-subtitle").textContent = "ms 级冷启动 + MiB 级 isolate 内存让一台边缘服务器能装下大量并发租户";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:var(--teal-stroke)">${cs}ms</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        "ok", "边缘 runtime",
        `${{ wasm: "Wasm", v8: "V8", jvm: "JVM" }[this.runtime]}`,
        [
          { label: "冷启动", val: `${cs} ms`, cls: "teal" },
          { label: "isolate 内存", val: { wasm: "5–20 MiB", v8: "30–100 MiB", jvm: "500+ MiB" }[this.runtime], cls: "teal" },
          { label: "租户密度", val: `~${(this.dens / (cs / 10)).toFixed(0)} isolate/POP`, cls: "blue" },
          { label: "请求延迟", val: { wasm: "cold ~5ms", v8: "cold ~50ms", jvm: "cold ~2s" }[this.runtime], cls: "amber" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>边缘 runtime 选型</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>点图上三种 runtime 切换；多租户密度 = 1000 / (冷启动/10) 的数量级代表</span></div></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>所以 Fastly 选 Wasm、Cloudflare Workers V8、Vercel 上 Node/edge</span></div></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么边缘平台不是「替中心容器上多部署」？",
        `<p>边缘节点必须在微服务级多租户里共享：每 POP 上百上千个租户、start/stop 毫秒级、每租户内存10-30 MiB 级。这让「边缘 server」与传统容器里 JVM/microVM 路线分离——V8 isolate 与 Wasm 才是 runtime。</p>
         <ul>
           <li><strong>Wasm</strong>（Fastly ComputeEdge）：cold ~5ms、scheme सुरक्ष 「admin代码」的最严 seal，与 AOT 编译。</li>
           <li><strong>V8 isolate</strong>（Cloudflare Workers/Deno Deploy）：共享 V8 进程、每租户独立 heap、cold ~50ms、Context snapshot 预热。</li>
           <li><strong>JVM/容器</strong>：2s 冷启动 + 500MiB 起跳——「上边缘」只能是 hot 预启动预安插。</li>
         </ul>`,
        "../09-edge-compute-isolate-wasm/",
        "EDGE-09 边缘 compute isolate 与 Wasm"
      );

      $("stage-host").querySelectorAll("[data-is-m]").forEach((g) => {
        g.onclick = () => { this.runtime = g.dataset.isM; this.render(); };
      });
      if (this.runtime === "wasm") awardBadge("isolate_wasm");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.runtime = "v8"; this.dens = 1000; this.render(); },
  };

  /* =========================================================================
     TAB 6: 95 分位带宽计费（calc/19）
     ========================================================================= */

  const tab95 = {
    avg: 40, peak: 95, dir: 0.05, // Gbps
    hours: 720,
    p95() { return this.avg + (this.peak - this.avg) * 0.6; },
    charge() { return Math.max(this.p95(), 0.25 * this.peak); },
    eff() { return this.charge() / Math.max(1, this.avg); },
    render() {
      const W = 780, H = 440;
      let svg = "";
      const x0 = 96, x1 = W - 40, yBot = 330, yTop = 70;
      svg += sketchLine(x0, yBot, x1, yBot, { seed: "b95-ax", stroke: "var(--ink)", width: 2, single: true });
      svg += svgText(x1, yBot + 20, "月内 5-min 桶 →", { anchor: "end", size: 11, mono: true, fill: "var(--ink-muted)" });
      svg += sketchLine(x0, yBot, x0, yTop, { seed: "b95-ay", stroke: "var(--ink)", width: 2, single: true });
      svg += svgText(x0 - 8, yTop - 4, "Gbps", { anchor: "end", size: 11, mono: true, fill: "var(--ink-muted)" });

      // traffic shape: mostly avg with occasional peak
      const rng = mkRng(hashSeed("b95"));
      let prev = null;
      for (let i = 0; i < 160; i++) {
        const isPeak = i > 130 & i % 18 < 3;
        const v = isPeak ? this.peak * (0.8 + rng() * 0.3) : this.avg * (0.85 + rng() * 0.3);
        const py = yBot - (v / this.peak) * (yBot - yTop);
        const px = x0 + (i / 160) * (x1 - x0);
        if (prev) svg += sketchLine(prev[0], prev[1], px, py, { seed: `b95-${i}`, stroke: "var(--blue-stroke)", width: 1.6, single: true });
        prev = [px, py];
      }
      // p95 line
      const p95 = this.p95();
      const py95 = yBot - (p95 / this.peak) * (yBot - yTop);
      svg += sketchLine(x0, py95, x1, py95, { seed: "b95-l", stroke: "var(--red-stroke)", width: 2.4, dashed: "6 4", single: true });
      svg += svgText(x1 - 8, py95 - 8, `95 分位 = ${p95.toFixed(1)} Gbps（计费）`, { anchor: "end", size: 11, mono: true, weight: 700, fill: "var(--red-stroke)" });
      svg += sketchLine(x0, yBot - (this.avg / this.peak) * (yBot - yTop), x1, yBot - (this.avg / this.peak) * (yBot - yTop), { seed: "b95-av", stroke: "var(--green-stroke)", width: 1.8, dashed: "3 4", single: true });
      svg += svgText(x1 - 8, yBot - (this.avg / this.peak) * (yBot - yTop) + 16, `avg ${this.avg} Gbps`, { anchor: "end", size: 10, mono: true, fill: "var(--green-stroke)" });

      svg += sketchRect(70, 360, W - 140, 70, { seed: "b95-card", fill: "var(--red-fill)", stroke: "var(--red-stroke)", width: 2, shadow: true });
      svg += svgText(94, 388, `月内 5 分钟桶 95 分位计费 = ${p95.toFixed(1)} Gbps，是平均 ${this.avg} Gbps 的 ×${this.eff().toFixed(1)}`, { anchor: "start", size: 12.5, mono: true, weight: 700, fill: "var(--ink)" });
      svg += svgText(94, 412, `短峰集中运营、按 95 分位计价——「为尖峰用预留」是云出口计费的隐性成本结构`, { anchor: "start", size: 11.5, weight: 700, fill: "var(--red-text)" });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(
        `你的出口带宽按 95 分位（不是均值、不是峰值）计费：本档 95 分位 ${p95.toFixed(1)} Gbps 是平均 ${this.avg} Gbps 的 ×${this.eff().toFixed(1)}。短促尖峰足以决定整月帐单——活动期会给短上峰被「按高峰预留」。`,
        this.eff() > 3
      );
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "95 分位带宽计费：短尖峰定长帐单";
      $("stage-subtitle").textContent = "按 5 分钟桶排序去 top 5%，剩下的峰值即本月计费——不是平均、不是最高";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${this.eff() > 3 ? "var(--red-stroke)" : "var(--green-stroke)"}">×${this.eff().toFixed(1)}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        this.eff() > 3 ? "violated" : "ok",
        "计费带宽",
        `${this.charge().toFixed(1)} Gbps`,
        [
          { label: "平均", val: `${this.avg} Gbps`, cls: "green" },
          { label: "峰值", val: `${this.peak} Gbps`, cls: "amber" },
          { label: "95 分位", val: `${p95.toFixed(1)} Gbps`, cls: "red" },
          { label: "倍均值", val: `×${this.eff().toFixed(1)}`, cls: this.eff() > 3 ? "red" : "green" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>流量模型</span></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>平均 = <strong>${this.avg}</strong> Gbps</span></div>
          <input class="ctrl-slider" type="range" min="10" max="80" step="5" value="${this.avg}" data-b95="avg" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>峰值 = <strong>${this.peak}</strong> Gbps</span></div>
          <input class="ctrl-slider" type="range" min="50" max="200" step="5" value="${this.peak}" data-b95="peak" /></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>95 分位：月内 8640 个 5-min 桶去 top 5% 后的最大</span></div></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么「跑顺」一个月，账单却是按尖峰算？",
        `<p>云/CDN 出口带宽按 95 分位计费：把你月内每 5 分钟的平均流出值排序，去掉最高 5%（大约 36 个小时）、取剩余的最大。所以「总流量顺」不重要，短促尖峰会决定整月的计费区间。</p>
         <ul>
           <li><strong>本案</strong>：平均 40G、峰 95G，95 分位落在 ~67G——比均值 ×1.7；如果活动集中抢了 20 分钟 130G，95分位可能跳到 ~110G。</li>
           <li><strong>治理</strong>：流量错峰、限野状块增长、多 CDN 分 shallow 拥、预留带宽折扣 RU/CDT。</li>
           <li><strong>守览</strong>：看到「带宽预留利用率 <30%」不一定是浪费——那是为了换 60% 折扣单价。</li>
         </ul>`,
        "../19-cdn-95th-billing-egress-finops/",
        "EDGE-19 CDN 95 分位计费与 Egress FinOps"
      );

      $("controls-panel").querySelectorAll("[data-b95]").forEach((el) => {
        el.oninput = () => { this[el.dataset.b95] = Number(el.value); this.render(); };
      });
      if (this.eff() > 4) awardBadge("b95_storm");
    },
    next() {}, prev() {}, seek() {},
    reset() { stopPlayback(); this.avg = 40; this.peak = 95; this.hours = 720; this.render(); },
  };

  /* =========================================================================
     TAB 7: 边缘时间剧场
     ========================================================================= */

  const tabTheater = {
    sel: 1,
    items: [
      { icon: "🛰", name: "Anycast 撤路由", tab: 0, tone: "blue", line: "abort vs SYN 黑洞" },
      { icon: "🧭", name: "DNS TTL", tab: 1, tone: "amber", line: "切换是指数衰减" },
      { icon: "🛡", name: "Origin Shield", tab: 2, tone: "red", line: "命中率的幂字價值" },
      { icon: "🗝", name: "缓存键组合", tab: 3, tone: "purple", line: "乘法不是加法" },
      { icon: "🐑", name: "惊群与合并", tab: 4, tone: "green", line: "热点过期的当量" },
      { icon: "⚡", name: "isolate 冷启动", tab: 5, tone: "teal", line: "多租户的空间代价" },
      { icon: "💸", name: "95 分位计费", tab: 6, tone: "red", line: "短峰定长帐单" },
    ],
    render() {
      const W = 780, H = 460;
      let svg = "";
      const x0 = 80, x1 = W - 60, y = 130;
      svg += sketchLine(x0, y, x1, y, { seed: "et-ax", stroke: "var(--ink)", width: 2.4, single: true });
      svg += sketchArrow(x1 - 20, y, x1, y, { seed: "et-ax-a", stroke: "var(--ink)", width: 2, single: true });
      this.items.forEach((it, i) => {
        const x = x0 + (i / (this.items.length - 1)) * (x1 - x0);
        const up = i % 2 === 0;
        const yy = up ? y - 40 : y + 40;
        const active = i === this.sel;
        svg += sketchLine(x, y, x, yy + (up ? 10 : -10), { seed: `et-t-${i}`, stroke: active ? toneVar(it.tone, "stroke") : "var(--paper-border)", width: active ? 2.6 : 1.6 });
        svg += sketchCircle(x, yy, active ? 17 : 12, { seed: `et-c-${i}`, fill: active ? toneVar(it.tone, "fill") : "var(--paper-card)", stroke: toneVar(it.tone, "stroke"), width: active ? 2.6 : 2, shadow: active });
        svg += svgText(x, yy + 3, it.icon, { size: active ? 14 : 11 });
        svg += `<g class="svg-clickable" data-et="${i}"><circle cx="${x}" cy="${yy}" r="22" fill="transparent"/></g>`;
        svg += svgText(x, yy + (up ? -24 : 24), it.name, { size: 10.5, weight: 700, fill: active ? toneVar(it.tone, "text") : "var(--ink-muted)" });
      });
      const m = this.items[this.sel];
      svg += sketchRect(80, 230, W - 160, 140, { seed: "et-card", fill: toneVar(m.tone, "fill"), stroke: toneVar(m.tone, "stroke"), width: 2.4, shadow: true });
      svg += svgText(W / 2, 268, `${m.icon} ${m.name}`, { size: 20, hand: true, weight: 800, fill: toneVar(m.tone, "text") });
      svg += svgText(W / 2, 300, m.line, { size: 13, fill: "var(--ink)" });
      svg += svgText(W / 2, 332, "点上方里程碑切换，或下方按钮直达对应实验", { size: 11.5, mono: true, fill: toneVar(m.tone, "stroke") });
      svg += `<g><rect x="${W / 2 - 190}" y="${H - 42}" width="380" height="30" rx="8" fill="var(--paper-card)" stroke="${toneVar(m.tone, "stroke")}" stroke-width="2"/>`;
      svg += svgText(W / 2, H - 22, "七个边缘课题：从路由到计费", { size: 12, weight: 700, fill: "var(--ink)" });
      svg += `</g>`;

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(`选中「${m.name}」：${m.line}。`, "边缘问题不在于「离用户多近」，而在于「被默认假设藏起来的多层行为」。");
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = "SRE-Edge 时间剧场：从路由到计费";
      $("stage-subtitle").textContent = "Anycast / DNS / 缓存 / isolate / 计费——每个实验一层被默认藏起的行为";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${toneVar(m.tone, "stroke")}">${m.name}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard("ok", "边缘主线", "7 个实验",
        [
          { label: "当前选中", val: m.name, cls: m.tone },
          { label: "主线", val: m.line, cls: "" },
          { label: "直达实验", val: `Tab ${m.tab + 1}`, cls: "blue" },
        ]
      );

      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>进入实验</span></div>
        <div class="ctrl-group"><div class="btn-row">
          <button class="action-btn" data-et-go="${m.tab}" type="button">打开「${esc(m.name)}」实验 →</button>
        </div></div>
        <div class="ctrl-group"><div class="ctrl-label"><span>点上方任一里程碑圆点切换选中</span></div></div>
      `;

      $("explainer-panel").innerHTML = renderExplainer(
        "为什么按「 路源 / 缓存 / runtime / 计费」四路排？",
        `<p>边缘/CDN 堪比填出与机会成本总在「路由策略、缓存行为、runtime 选型、计费 юридических行为」这四面交点。SRE-Edge 这门课就是把每一面从「默认 OK」抂到「可被账量化」。</p>
         <ul>
           <li><strong>路源</strong>：Anycast 撤路由的abort/SYN 拆账与 DNS TTL 的指数残留；</li>
           <li><strong>缓存</strong>：Origin Shield 合并、query/Vary 键毒、惊群的当量；</li>
           <li><strong>runtime/计费</strong>：isolate 冷启动密度与 95 分位计费的短峰忟性。</li>
         </ul>`,
        "../README/",
        "SRE-Edge 全书地图"
      );

      $("stage-host").querySelectorAll("[data-et]").forEach((g) => { g.onclick = () => { this.sel = Number(g.dataset.et); this.render(); }; });
      $("controls-panel").querySelectorAll("[data-et-go]").forEach((b) => { b.onclick = () => { PG.switchTab(Number(b.dataset.etGo)); }; });
      awardBadge("edge_map");
    },
    next() { this.sel = (this.sel + 1) % this.items.length; this.render(); },
    prev() { this.sel = (this.sel - 1 + this.items.length) % this.items.length; this.render(); },
    seek(i) { this.sel = i % this.items.length; this.render(); },
    reset() { stopPlayback(); this.sel = 1; this.render(); },
  };

  /* =========================================================================
     TAB 8: 前沿新章实验室（EDGE-23 长连接与流式网关）
     ========================================================================= */

  const FRONTIER_SCENARIOS = [
    {
      id: "edge23-mem",
      chapter: "EDGE-23 · 慢消费",
      href: "../23-stateful-long-conn-sse-websocket-gateway/",
      name: "百万长连接慢消费占比与写缓冲内存膨胀",
      xLabel: "活跃慢消费连接占比 (%)",
      yLabel: "百万连接网关内存 (GiB)",
      xMin: 0,
      xMax: 100,
      xStep: 5,
      xDefault: 10,
      critX: 30,
      critNote: "30% 慢消费即触 96 GiB 警戒线",
      riskName: "无写封顶（252 KiB/活连接）",
      safeName: "64 KiB 写封顶 + 空闲释放 TLS",
      xs: [0, 10, 30, 50, 70, 100],
      riskYs: [26.70, 48.07, 90.79, 133.51, 176.24, 240.33],
      safeYs: [26.70, 32.81, 45.01, 57.22, 69.43, 87.74],
      unit: " GiB",
      blurb: "calc/23.py Model 1：100 万空闲长连接仅占 26.70 GiB；但弱网高峰 30% 沦为慢消费写缓冲膨胀时，无封顶网关内存飙至 90.79 GiB（100% 达 240.33 GiB 触发 OOM），设 64 KiB 写封顶可压回 87.74 GiB 以内。",
    },
    {
      id: "edge23-storm",
      chapter: "EDGE-23 · 重连惊群",
      href: "../23-stateful-long-conn-sse-websocket-gateway/",
      name: "断链重连惊群规模与 TLS 握手算力尖峰",
      xLabel: "同时掉线重连连接数 (万条)",
      yLabel: "峰值所需 TLS vCPU",
      xMin: 10,
      xMax: 100,
      xStep: 10,
      xDefault: 20,
      critX: 40,
      critNote: "40 万齐射需 180 vCPU 击穿单机",
      riskName: "1 s 裸同步齐射（0% TLS 复用）",
      safeName: "Full Jitter 60 s + 85% TLS 复用",
      xs: [10, 20, 40, 60, 80, 100],
      riskYs: [45.00, 90.00, 180.00, 270.00, 360.00, 450.00],
      safeYs: [0.23, 0.45, 0.90, 1.35, 1.81, 2.26],
      unit: " vCPU",
      blurb: "calc/23.py Model 5：100 万连接若在 1 s 内无抖动齐射重连（0.45 ms/次完全握手），瞬时吃掉 450 vCPU；叠加 60 s Full Jitter 与 85% TLS Session Resumption 后，峰值压低 200 倍至 2.26 vCPU。",
    },
    {
      id: "edge23-cgnat",
      chapter: "EDGE-23 · CGNAT",
      href: "../23-stateful-long-conn-sse-websocket-gateway/",
      name: "应用层心跳间隔与静默黑洞死链检测",
      xLabel: "应用层 Ping 间隔 (s)",
      yLabel: "最坏死链检测耗时 (s)",
      xMin: 5,
      xMax: 300,
      xStep: 5,
      xDefault: 15,
      critX: 30,
      critNote: ">30 s 越过移动网 CGNAT 回收线",
      riskName: "最坏静默死链检测耗时",
      safeName: "移动网 CGNAT 30 s 映射上限",
      xs: [5, 15, 25, 60, 120, 300],
      riskYs: [15.0, 25.0, 35.0, 70.0, 130.0, 310.0],
      safeYs: [30.0, 30.0, 30.0, 30.0, 30.0, 30.0],
      unit: " s",
      blurb: "calc/23.py Model 3：运营商 CGNAT 常在 30–60 s 无包后静默回收 NAT 映射；心跳设在 25 s 可兼顾 40k QPS 轻量开销与保活，放宽到 60–300 s 会批量制造半开僵尸连接。",
    },
  ];

  function interpSeries(xs, ys, x) {
    if (x <= xs[0]) return ys[0];
    if (x >= xs[xs.length - 1]) return ys[ys.length - 1];
    for (let i = 0; i < xs.length - 1; i++) {
      if (x >= xs[i] && x <= xs[i + 1]) {
        const t = (x - xs[i]) / (xs[i + 1] - xs[i]);
        return ys[i] + t * (ys[i + 1] - ys[i]);
      }
    }
    return ys[ys.length - 1];
  }

  const tabFrontier = {
    scenIdx: 0,
    x: FRONTIER_SCENARIOS[0].xDefault,
    render() {
      const s = FRONTIER_SCENARIOS[this.scenIdx % FRONTIER_SCENARIOS.length];
      if (this.x < s.xMin || this.x > s.xMax) this.x = s.xDefault;
      const W = 780, H = 430;
      const x0 = 74, x1 = W - 46, y0 = 64, y1 = 286;
      const allYs = [...s.riskYs, ...s.safeYs];
      const minY = Math.min(0, ...allYs);
      const maxY = Math.max(...allYs) * 1.12 || 1;
      const px = (xv) => x0 + ((xv - s.xMin) / (s.xMax - s.xMin)) * (x1 - x0);
      const py = (yv) => y1 - ((yv - minY) / (maxY - minY)) * (y1 - y0);

      let svg = "";
      svg += svgText(W / 2, 24, `${s.chapter} · ${s.name}`, { size: 13.5, weight: 800, fill: "var(--ink)" });
      svg += sketchLine(x0, y1, x1, y1, { seed: `fr-ax-${s.id}`, stroke: "var(--ink)", width: 2, single: true });
      svg += sketchLine(x0, y1, x0, y0, { seed: `fr-ay-${s.id}`, stroke: "var(--ink)", width: 2, single: true });
      svg += svgText(x0 - 10, y0 - 6, s.yLabel, { size: 10, mono: true, fill: "var(--ink-muted)", anchor: "end" });
      svg += svgText((x0 + x1) / 2, y1 + 24, s.xLabel, { size: 10.5, mono: true, fill: "var(--ink-muted)" });

      const cx = px(s.critX);
      svg += sketchLine(cx, y1, cx, y0, { seed: `fr-cr-${s.id}`, stroke: "var(--amber-stroke)", width: 1.8, dashed: "6 4", single: true });
      svg += svgText(Math.min(x1 - 54, Math.max(x0 + 54, cx)), y0 + 10, s.critNote, { size: 10, mono: true, weight: 700, fill: "var(--amber-text)" });

      for (let i = 0; i < s.xs.length - 1; i++) {
        svg += sketchLine(px(s.xs[i]), py(s.riskYs[i]), px(s.xs[i + 1]), py(s.riskYs[i + 1]), { seed: `fr-r-${s.id}-${i}`, stroke: "var(--red-stroke)", width: 2.8 });
        svg += sketchLine(px(s.xs[i]), py(s.safeYs[i]), px(s.xs[i + 1]), py(s.safeYs[i + 1]), { seed: `fr-g-${s.id}-${i}`, stroke: "var(--green-stroke)", width: 2.4, dashed: "6 4" });
      }
      const curRisk = interpSeries(s.xs, s.riskYs, this.x);
      const curSafe = interpSeries(s.xs, s.safeYs, this.x);
      const curPx = px(this.x);
      svg += sketchLine(curPx, y1, curPx, y0, { seed: `fr-cur-${s.id}`, stroke: "var(--blue-stroke)", width: 2, dashed: "4 4", single: true });
      svg += sketchCircle(curPx, py(curRisk), 7, { seed: `fr-pr-${s.id}`, fill: "var(--red-fill)", stroke: "var(--red-stroke)", width: 2.4, shadow: true });
      svg += sketchCircle(curPx, py(curSafe), 6, { seed: `fr-pg-${s.id}`, fill: "var(--green-fill)", stroke: "var(--green-stroke)", width: 2.2 });

      svg += sketchLine(x0 + 10, y1 + 48, x0 + 38, y1 + 48, { seed: `fr-lr-${s.id}`, stroke: "var(--red-stroke)", width: 2.8, single: true });
      svg += svgText(x0 + 46, y1 + 52, `${s.riskName}: ${curRisk.toFixed(2)}${s.unit}`, { size: 10.5, mono: true, fill: "var(--red-text)", anchor: "start" });
      svg += sketchLine(W / 2 + 10, y1 + 48, W / 2 + 38, y1 + 48, { seed: `fr-lg-${s.id}`, stroke: "var(--green-stroke)", width: 2.4, dashed: "5 3", single: true });
      svg += svgText(W / 2 + 46, y1 + 52, `${s.safeName}: ${curSafe.toFixed(2)}${s.unit}`, { size: 10.5, mono: true, fill: "var(--green-text)", anchor: "start" });

      const crossed = this.x >= s.critX;
      svg += sketchRect(x0, y1 + 72, x1 - x0, 44, {
        seed: `fr-box-${s.id}`,
        fill: crossed ? "var(--red-fill)" : "var(--green-fill)",
        stroke: crossed ? "var(--red-stroke)" : "var(--green-stroke)",
        width: 1.8, shadow: true, rx: 8,
      });
      svg += svgText((x0 + x1) / 2, y1 + 98, crossed ? `⚠ 参数 ${this.x} 已跨过临界区（${s.critNote}）· 对比红/绿曲线落差` : `✓ 参数 ${this.x} 尚处安全区 · 继续向右拖动可触发临界拐点`, {
        size: 11.5, weight: 800, fill: crossed ? "var(--red-text)" : "var(--green-text)",
      });

      $("stage-host").innerHTML = wrapSvg(W, H, svg);
      setCaption(s.blurb, crossed);
      setPlaybackUI(0, 0, false);
      $("stage-title").textContent = `${s.chapter} · ${s.name}`;
      $("stage-subtitle").textContent = "前沿补篇可拖参数实验室 · 红线无治理 vs 绿线护栏口径（全部源自 calc/ 实算）";
      $("stage-header-extra").innerHTML = `<span class="stamp-badge" style="color:${crossed ? "var(--red-stroke)" : "var(--green-stroke)"}">${s.chapter}</span>`;

      $("invariant-panel").innerHTML = renderStatusCard(
        crossed ? "violated" : "ok",
        crossed ? "已跨临界拐点" : "处于稳态安全区",
        `${s.chapter} · x=${this.x}`,
        [
          { label: s.riskName, val: `${curRisk.toFixed(2)}${s.unit}`, cls: "red" },
          { label: s.safeName, val: `${curSafe.toFixed(2)}${s.unit}`, cls: "green" },
          { label: "临界阈值", val: s.critNote, cls: "blue" },
        ]
      );
      if (crossed) awardBadge("frontier_lab");

      const scenButtons = FRONTIER_SCENARIOS.length > 1
        ? `<div class="ctrl-group"><div class="ctrl-label"><span>切换前沿新章场景</span></div><div class="seg-control">${FRONTIER_SCENARIOS.map((sc, i) => `<button class="seg-btn ${i === this.scenIdx ? "active" : ""}" data-fr-sc="${i}" type="button">${esc(sc.chapter)}</button>`).join("")}</div></div>`
        : "";
      $("controls-panel").innerHTML = `
        <div class="panel-heading"><span>前沿新章参数调节</span></div>
        ${scenButtons}
        <div class="ctrl-group">
          <div class="ctrl-label"><span>${esc(s.xLabel)} = <strong>${this.x}</strong></span></div>
          <input type="range" id="fr-slider" min="${s.xMin}" max="${s.xMax}" step="${s.xStep}" value="${this.x}" style="width:100%" />
        </div>
      `;
      $("controls-panel").querySelectorAll("[data-fr-sc]").forEach((b) => {
        b.onclick = () => {
          this.scenIdx = Number(b.dataset.frSc);
          this.x = FRONTIER_SCENARIOS[this.scenIdx].xDefault;
          this.render();
        };
      });
      const sl = $("fr-slider");
      if (sl) sl.oninput = () => { this.x = Number(sl.value); this.render(); };

      $("explainer-panel").innerHTML = renderExplainer(
        `${s.chapter} 为什么必须用定量曲线卡红线？`,
        `<p>${esc(s.blurb)}</p>`,
        s.href,
        `阅读 ${s.chapter} 完整正文章节`
      );
    },
    next() { stopPlayback(); },
    prev() { stopPlayback(); },
    seek() {},
    reset() {
      const s = FRONTIER_SCENARIOS[this.scenIdx % FRONTIER_SCENARIOS.length];
      this.x = s.xDefault;
      this.render();
    },
  };

  /* -- Badges & boot ----------------------------------------------------------- */

  const BADGES = {
    anycast_grace: { icon: "🛰", name: "看 RFC 8326", desc: "切到优雅撤路由 60s+ drain 看 SYN 黑洞归零" },
    dns_ttl: { icon: "🧭", name: "TTL 抢时", desc: "TTL 拖到 60s 以下看切换速度与权威压力的权衡" },
    origin_amp: { icon: "🛡", name: "原点 ×10", desc: "命中率拖到回源放大 10×以上" },
    cache_poison: { icon: "🗝", name: "潜毒 ×1000", desc: "缓存键组合到源站 ×1000 以上" },
    herd_collapse: { icon: "🐑", name: "惊群压缩", desc: "看 L1+Shield 让源站压 ×100" },
    isolate_wasm: { icon: "⚡", name: "选中 Wasm", desc: "看 Wasm 冷启动 5ms" },
    b95_storm: { icon: "💸", name: "短峰定账", desc: "让 95 分位比均值高 4×" },
    edge_map: { icon: "🗺", name: "边缘地图", desc: "打开边缘时间剧场看全书结构" },
    frontier_lab: { icon: "🔌", name: "长连接护栏通关", desc: "在 EDGE-23 实验台看穿慢消费 OOM 与百万重连惊群拐点" },
  };

  const TABS = [tabAnycast, tabDns, tabOrigin, tabCacheKey, tabHerd, tabIsolate, tab95, tabTheater, tabFrontier];

  const TAB_STATE_FIELDS = {
    0: ["activeConns", "meanS", "mode"],
    1: ["ttlS", "churnPct"],
    2: ["hitPct", "shieldTiers"],
    3: ["qparams", "varyUa", "varyEnc"],
    4: ["popCount", "perPopRps", "originRtMs", "shields", "mode"],
    5: ["runtime", "dens"],
    6: ["avg", "peak"],
    7: ["sel"],
    8: ["scenIdx", "x"],
  };

  PG.boot({
    book: { slug: "sre-edge", title: "SRE-Edge", siteTitle: "SRE-Edge", home: "../" },
    tabs: TABS,
    badges: BADGES,
    stateFields: TAB_STATE_FIELDS,
  });
})();
