# EDGE-22｜索引｜边缘可靠性算术速查：七组公式、适用条件与复算脚本

> **一句话**：全球边缘与端侧架构评审里最致命的误判，几乎都源自用线性直觉估算非线性放大效应——本篇将全书 20 篇正文背后的定量工程压缩为七组 26 条可一键复算的核心公式、精确适用边界与敏感性红线，并与仓库内零依赖 `tools/arith.py` 及 20 份 `calc/01..20.py`（共 100 个定量模型）完全咬合。
>
> 🎯 **这篇文档解决什么问题**：1）在容量规划、多 CDN 采购、端侧发版评审、可观测预算与混沌逃逸审批现场，用单条本地命令 1 秒复算出精确拐点，彻底告别拍脑袋拍阈值；2）把七组共 26 条公式按「接入与路由 / 缓存与源站 / 边缘计算与安全 / 媒体与移动传输 / 端侧重试与发版 / 可观测与日志经济 / 95 计费与混沌逃逸」结构化归档，逐条给出数学表达式、参数含义、实跑输出与失效边界；3）完整索引全书 20 份纯标准库 `calc/01..20.py` 章节脚本与 `tools/arith.py --selftest` 自动化验收入口；4）提供 12 项算术评审 Runbook，将反直觉拐点转化为架构评审与变更放行的硬卡点。
>
> 使用方式：第 1 章快速上手 `tools/arith.py` 统一 CLI；第 2 至第 7 章按组查阅全部 26 条公式的数学式、实跑输出与失效边界；第 8 章查阅 26 条公式红线速查总表；第 9 章查阅全书 20 份 `calc/01..20.py` 章节计算模型总表；第 10 章执行 12 项边缘架构评审算术验收 Runbook。所有命令行输出均在本仓库真实运行采集，公开标准核对于 2026 年 12 月。

## 导读 · 先给结论

- 边缘系统的六大反直觉拐点全是非线性函数，均值拍脑袋必踩坑：1）DNS `TTL` 从 `60 s` 放到 `3,600 s`，等效中断时长从 `0.60 min` 暴涨 `50 倍` 至 `30.00 min` [[1]](https://datatracker.ietf.org/doc/html/rfc1035)；2）Cache Hit Ratio 从 `98%` 跌到 `90%` 或 `0%`，回源流量不是增 `8%`，而是瞬间暴涨 `5 倍` 乃至 `50 倍` [[5]](https://datatracker.ietf.org/doc/html/rfc9111)；3）3 跳链路各重试 `3 次`（`4 次` 尝试），故障期最坏放大 `64 倍` [[15]](https://sre.google/sre-book/handling-overload/)；4）`80%` 前置失败盲区下 JS RUM 幸存者偏差把 `20%` 真实报错压成 `4.76%`（低估 `4.20 倍`）[[17]](https://w3c.github.io/network-error-logging/)；5）95 计费 30 天内超峰 `35 h` 与 `37 h` 仅差 `2 h`，月费却在 `36.0 h` 悬崖瞬间从 `$150,000` 跃升至 `$450,000`；6）单 POP 摘除若由最近邻承接 `60%` 热点溢出，静态稳定红线是基线负载 `<= 62.5%` 而非 `80%`。
- 仓库内 `tools/arith.py` 是纯 Python 3 标准库实现，一行命令同时覆盖 26 条独立速查公式与 20 份章节模型自检：无需安装任何第三方依赖，运行 `python3 tools/arith.py --selftest` 即可在 2 秒内跑完 26 条公式断言与 `calc/01..20.py` 全部 100 个模型的完整性校验。
- 每条公式都必须连同「失效边界」一起用：Mathis 丢包吞吐上限假设单流 TCP Reno 且丢包独立随机（不适用 BBRv2 与突发丢包）[[13]](https://dl.acm.org/doi/10.1145/263932.264023)；两比例 z 检验灰度样本量假设设备错误独立同分布（不适用聚集性机房故障）；95 计费 36 小时模型以标准 30 天 5 分钟采样计费周期为前提（合同若为 31 天或峰值聚合口径需按条款修正）。

![五组 26 个可复算公式与 20 份章节脚本覆盖全球边缘全栈定量工程](assets/22-edge-arithmetic/fig-01.svg)

---

## 第 1 章 · 一键复算工具 `tools/arith.py` 使用速查

所有 26 条公式均封装在仓库根目录的 `tools/arith.py` 中，采用位置参数直调，支持三种工作模式：

```bash
# 1. 查看全部 26 条子命令与默认示例参数
python3 tools/arith.py --help

# 2. 单条公式现场复算（例如核验单 POP 热点溢出与 95 计费悬崖）
python3 tools/arith.py pop_spill 65 0.60
# hotspot_after=104.0% (static_stability_redline=62.5%)

python3 tools/arith.py billing_95th 30 100 300 1500 37
# drop_allowance=432 pts (36.0h), burst=444 pts -> CLIFF_BREACHED, billed=300 Gbps, cost=$450,000/mo

# 3. 批量运行章节独立算例或全仓 26 公式 + 20 脚本回归自检
python3 tools/arith.py run 20
python3 tools/arith.py --selftest
# arith.py selftest OK (26 formulas + 20 chapter calc scripts)
```

---

## 第 2 章 · 第一组：全球接入、BGP、DNS 与传输握手（5 条公式）

![接入与路由非线性拐点：TTL 从 60s 放到 3600s 等效中断暴涨 50 倍](assets/22-edge-arithmetic/fig-02.svg)

### 2.1 `bgp_converge` — RFC 8326 优雅排空 vs 硬超时黑洞等效断流

数学式：设优雅排空时长 $`T_{\text{drain}}`$、切换瞬态受影响流占比 $`p_{\text{loss}}`$、优雅抖动衰减系数 $`0.05`$，硬故障 BGP Hold Timer 为 $`H_{\text{hard}}`$、探测附加延迟 $`T_{\text{hold}}`$ [[2]](https://datatracker.ietf.org/doc/html/rfc8326)：

```text
T_graceful_eq = T_drain * p_loss * 0.05
T_hard_eq     = 0.5 * H_hard + T_hold
```

```bash
python3 tools/arith.py bgp_converge 30 60 0.08 180
# graceful_equiv_loss=0.24 s, hard_fail_loss=120.0 s, ratio=500.0x
```

适用条件与失效边界：前提是上游 Transit/IXP Peer 正确识别标准社区 `GRACEFUL_SHUTDOWN (65535:0)` 并下调 `LOCAL_PREF` 至 `0`；若遇不响应 RFC 8326 的老旧运营商设备，排空阶段流量仍滞留，需降级为 AS-Path Prepend 或提前 15 分钟分批下线会话（详参 [EDGE-01](./01-anycast-bgp-edge-ingress.md) 与 [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md)）。

### 2.2 `dns_ttl_drain` — 多 CDN 权威 DNS 切换残余黑洞与等效中断时长

数学式：设权威记录生存时间 $`\text{TTL}`$，违规强缓最小 `TTL` 的解析器占比为 $`r`$、其强制下限为 $`\text{TTL}_{\text{rogue}} = \max(\text{TTL}, T_{\min})`$，在均匀缓存到期假设下（线面积分因子 $`0.5`$）[[1]](https://datatracker.ietf.org/doc/html/rfc1035) [[19]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover.html)：

```text
T_eff_outage = 0.5 * ((1 - r) * TTL + r * TTL_rogue)
R(t)         = (1 - r) * max(0, 1 - t/TTL) + r * max(0, 1 - t/TTL_rogue)
```

```bash
python3 tools/arith.py dns_ttl_drain 30 0.05 300
# eff_outage=21.75 s (0.36 min), residual_at_60s=4.0%
python3 tools/arith.py dns_ttl_drain 60 0.05 300
# eff_outage=36.00 s (0.60 min), residual_at_60s=4.0%
python3 tools/arith.py dns_ttl_drain 3600 0.05 300
# eff_outage=1800.00 s (30.00 min), residual_at_60s=98.3%
```

| 权威 TTL（s） | 叠加 5% 违规 300s 后 60s 残余 | 等效中断时长（s） | 等效中断时长（min） | 工程建议 |
|---:|---:|---:|---:|---|
| 30 | 4.0% | 21.75 | 0.36 | 核心高活业务上限，需防权威 QPS 过载 |
| 60 | 4.0% | 36.00 | 0.60 | 全球多 CDN 黄金平衡点（默认红线） |
| 300 | 80.0% | 150.00 | 2.50 | 仅限非实时静态资源 |
| 3600 | 98.3% | 1800.00 | 30.00 | 高危，单次切流即可烧穿月度 99.95% 预算 |

适用条件与失效边界：假设递归解析器缓存剩余时间服从均匀分布；若大量客户端复用长连接（HTTP/2、QUIC）不重新发起 DNS 解析，真实长尾排空会比 DNS 曲线慢，需叠加边缘主动 `GOAWAY` 排空（详参 [EDGE-02](./02-dns-global-traffic-routing.md)）。

### 2.3 `multi_cdn_avail` — 含共因故障（CCF）的双活多 CDN 有效可用性

数学式：设两家 CDN 单体不可用率 $`u_A = 1 - A_A`$、$`u_B = 1 - A_B`$，共因故障系数（公共权威 DNS、同一云源站、同一配置推送器、同一 TLS 证书颁发链）为 $`\beta`$：

```text
U_total = u_A * u_B + beta * min(u_A, u_B)
Avail   = 1 - U_total
```

```bash
python3 tools/arith.py multi_cdn_avail 0.999 0.999 0.05
# avail=99.99490%, yearly_downtime=26.81 min (indep=0.53m, ccf=26.28m)
```

适用条件与失效边界：独立双活理论年停机仅 `0.53 min`（6 个 9），但仅 `5%` 的共因耦合就把年停机拉大 `50 倍` 至 `26.81 min`。若备商平时无真流保温，真实切流还会叠加冷缓存雪崩惩罚（详参 [EDGE-03](./03-multi-cdn-orchestration.md)）。

### 2.4 `handshake_rtt` — TCP+TLS 1.2 vs TLS 1.3 vs QUIC 1-RTT / 0-RTT 建连时延

数学式：设端到边缘往返时延为 $`\text{RTT}`$（ms），TCP+TLS 1.2 需 `3 RTT`、TCP+TLS 1.3 需 `2 RTT` [[3]](https://datatracker.ietf.org/doc/html/rfc8446)、QUIC 1-RTT 需 `1 RTT` [[4]](https://datatracker.ietf.org/doc/html/rfc9000)、会话复用 QUIC 0-RTT 达 `0 RTT`：

```bash
python3 tools/arith.py handshake_rtt 50 1 3
# tcp_tls12=150.0 ms, tcp_tls13=100.0 ms, quic_1rtt=50.0 ms, quic_0rtt=0.0 ms
```

适用条件与失效边界：仅计算网络往返，未计弱性能终端非对称密钥计算（RSA-2048 较 ECDSA P-256 额外增加十余毫秒）及证书链超 MTU 导致的额外分片 RTT；且 QUIC 0-RTT 仅允许严格幂等请求，防重放攻击（详参 [EDGE-04](./04-edge-tls-quic-http3.md)）。

### 2.5 `quic_udp_ratio` — 扣除企业/运营商 UDP/443 封锁后的 HTTP/3 实际占比

数学式：设客户端支持 HTTP/3 占比为 $`s_{\text{h3}}`$、路径 UDP/443 封锁或限速比例为 $`b_{\text{udp}}`$：

```text
Share_H3_eff  = s_h3 * (1 - b_udp)
Share_TCP_fb  = s_h3 * b_udp
```

```bash
python3 tools/arith.py quic_udp_ratio 0.85 0.05
# effective_h3=80.75%, tcp_fallback_from_udp_block=4.25%
```

适用条件与失效边界：若端侧未实现 Happy Eyeballs 并发竞速回退（200–300 ms 内切回 TCP/TLS 1.3），那 `4.25%` 遭遇静默丢弃 UDP 的用户就会承受数秒超时黑洞，而非平滑回退。

---

## 第 3 章 · 第二组：多级缓存、键膨胀、折叠与全球刷新（5 条公式）

![缓存命中率非线性放大：CHR 从 98% 跌至 80%，源站回源瞬间暴涨 10 倍](assets/22-edge-arithmetic/fig-03.svg)

### 3.1 `origin_amp` — 缓存命中率（CHR）跌落引发的源站回源非线性放大倍率

数学式：设故障前命中率为 $`\text{CHR}_0`$、跌落后为 $`\text{CHR}_1`$，回源放大倍率由未命中率之比决定 [[5]](https://datatracker.ietf.org/doc/html/rfc9111)：

```text
Amp = (1 - CHR_1) / (1 - CHR_0)
```

```bash
python3 tools/arith.py origin_amp 0.98 0.90
# miss_before=2.00%, miss_after=10.00%, origin_amplification=5.00x
python3 tools/arith.py origin_amp 0.98 0.00
# miss_before=2.00%, miss_after=100.00%, origin_amplification=50.00x
```

适用条件与失效边界：衡量稳态请求数（RPS）放大，建议结合 RFC 9211 `Cache-Status` 响应头 [[7]](https://datatracker.ietf.org/doc/html/rfc9211) 区分边缘与二级命中；若未命中对象同时为大体积媒体块，需再乘以未命中对象平均字节与整体平均字节之比核算 Byte Hit Ratio 带宽放大（详参 [EDGE-05](./05-multi-tier-cache-origin-shield.md)）。

### 3.2 `shield_collapse` — Origin Shield 收敛多 POP 回源扇出压降率

数学式：设全球边缘 POP 数为 $`P`$、二级 Origin Shield 节点数为 $`S`$、热点重叠加率（多 POP 访问相同热键占比）为 $`h`$：

```text
Saved_frac   = h * (1 - S / P)
Remain_ratio = 1 - Saved_frac
```

```bash
python3 tools/arith.py shield_collapse 200 4 0.80
# origin_qps_remaining=21.6%, reduction=78.4% (200 POPs -> 4 shields)
```

适用条件与失效边界：适用于高热点重叠静态与半静态内容（`h >= 0.7`）；若业务全为个性化长尾且几乎零共享（`h -> 0`），Shield 不仅省不了回源，反而徒增一跳 20–60 ms 跨城 RTT 延迟。

### 3.3 `vary_card` — 未归一化 `Vary` 与查询串引发的缓存键笛卡尔积爆炸

数学式：设未白名单化的 `User-Agent`、`Accept-Language`、`Accept-Encoding` 与追踪 Cookie 维度取值数分别为 $`d_1, d_2, d_3, d_4`$：

```text
Key_variants = d_1 * d_2 * d_3 * d_4
Disk_eff     = 1 / Key_variants
```

```bash
python3 tools/arith.py vary_card 12 4 3 10
# key_variants=1,440x per URL (disk_eff_ratio=0.069%)
```

适用条件与失效边界：假设各维度近似独立；即使实际存在一定相关性，放任原始 `Vary: User-Agent` 仍会瞬间把有效缓存容量缩小两个数量级并触发磁盘抖动淘汰（详参 [EDGE-06](./06-cache-key-vary-poisoning.md)）。

### 3.4 `herd_collapse` — 边缘请求折叠（Request Coalescing）惊群源站水位估算

数学式：设并发穿透至单 POP/Shield 的同键未命中流量为 $`Q_{\text{miss}}`$、单飞折叠率（同一并发窗口内仅放行 1 个回源）为 $`\eta`$、源站容量上限为 $`C_{\text{origin}}`$：

```text
Q_collapsed = Q_miss * (1 - eta)
Origin_util = Q_collapsed / C_origin
```

```bash
python3 tools/arith.py herd_collapse 500 0.85 1000
# raw_qps=500, collapsed_qps=75, origin_util=7.5%
```

适用条件与失效边界：仅对符合 HTTP 语义 [[8]](https://datatracker.ietf.org/doc/html/rfc9110) 的可缓存 `GET/HEAD` 且未携带独占 `Authorization`/不可缓存响应头（`Cache-Control: private / no-store`）的请求有效；若源站返回不可缓存大响应，折叠队列可能发生串行化阻塞（详参 [EDGE-07](./07-request-coalescing-thundering-herd.md)）。

### 3.5 `purge_qps` — 全球瞬间强刷 vs 带抖动软刷新的回源脉冲峰值比

数学式：设批量失效的热键数为 $`K`$，若 1 秒内全球同步硬刷（`Hard Purge`），最坏回源脉冲逼近 $`K`$ QPS；若通过 `stale-while-revalidate` [[6]](https://datatracker.ietf.org/doc/html/rfc5861) 与抖动窗口 $`W`$（秒）摊平，则峰值压降至 $`K / W`$：

```bash
python3 tools/arith.py purge_qps 50000 100000 30
# sync_1s_stampede=50,000 QPS, jittered_30s=1,666.7 QPS, peak_ratio=30.0x
```

适用条件与失效边界：以每个热键在刷新瞬间均有至少 1 个活跃请求（且已启用单 POP 折叠）为前提；未开 Shield 时，峰值还需乘以受影响活跃 POP 数（详参 [EDGE-08](./08-global-purge-cache-invalidation.md)）。

---

## 第 4 章 · 第三组：边缘计算、最终一致性 KV 与线速抗 DDoS（3 条公式）

![边缘计算冷启动算术：V8 Isolate 较容器快 80 倍](assets/22-edge-arithmetic/fig-04.svg)

### 4.1 `cold_start` — V8 Isolate / Wasm vs 传统容器冷启动尾延迟期望

数学式：设 Isolate 冷启动耗时 $`L_{\text{iso}}`$、容器冷启动耗时 $`L_{\text{cnt}}`$、长尾流量冷启动触发率 $`p_{\text{cold}}`$ [[9]](https://developers.cloudflare.com/workers/reference/how-workers-works/)：

```text
E_add_iso  = L_iso * p_cold
E_add_cnt  = L_cnt * p_cold
Tail_ratio = L_cnt / L_iso
```

```bash
python3 tools/arith.py cold_start 1.5 120 0.02
# isolate_expected_add=0.030 ms, container_expected_add=2.400 ms, tail_ratio=80.0x
```

适用条件与失效边界：均值加权看似差距仅 `2.37 ms`，但当冷启动概率 $`p_{\text{cold}} \ge 1\%`$ 时，它直接击中 `P99` 分位点——用户切身感受到的是完整的 `120 ms` 尖刺而非 `2.4 ms` 均值（详参 [EDGE-09](./09-edge-compute-isolate-wasm.md)）。

### 4.2 `kv_stale_prob` — 边缘最终一致性 KV 传播窗口内的陈旧读概率

数学式：设某热键集合规模为 $`K_{\text{hot}}`$、总写入速率为 $`W`$ QPS（单键写速率 $`\lambda = W / K_{\text{hot}}`$）、全球最终一致同步传播窗口为 $`T_{\text{prop}}`$（秒），在泊松写入下读到旧版本的概率下界为 [[10]](https://developers.cloudflare.com/kv/concepts/how-kv-works/)：

```text
P_stale = 1 - exp(-lambda * T_prop)
```

```bash
python3 tools/arith.py kv_stale_prob 60 1000 5
# per_key_write_rate=200.0000/s, stale_read_prob=100.00% (window=60s)
```

适用条件与失效边界：清晰证明了为什么全球最终一致性 KV（60 秒级传播）绝对不能用于高频并发扣库存、分布式锁或实时配额扣减；高频强一致状态必须路由至区域强一致存储或单键串行化 Actor（如 Durable Objects，详参 [EDGE-10](./10-edge-state-kv-consistency.md)）。

### 4.3 `ddos_drop_cap` — L3/L4 64B 最小包线速 Mpps 与 XDP 清洗余量

数学式：依据以太网帧结构（64B 帧 + 8B 前导 + 12B 帧间隙 = 84B = 672 bit），每 `10 Gbps` 链路的最小包理论线速为 `14.88 Mpps` [[11]](https://www.rfc-editor.org/rfc/rfc2544)；乘以总链路带宽（Gbps）与网卡/XDP 实际处理比 $`\rho`$：

```text
Cap_Mpps = (Link_Gbps / 10) * 14.88 * rho
```

```bash
python3 tools/arith.py ddos_drop_cap 1000 14.88 0.15
# link=1000 Gbps, 64B_line_rate=223.20 Mpps
python3 tools/arith.py ddos_drop_cap 1000 14.88 1.0
# link=1000 Gbps, 64B_line_rate=1488.00 Mpps
```

适用条件与失效边界：单台普通 Linux 内核协议栈处理极限往往不足数 Mpps，远低于 100G 网卡 `148.8 Mpps` 线速；因此小包 SYN/UDP Flood 必须在网卡驱动层 XDP/eBPF 或上游硬件流表丢弃，绝不能放进用户态 WAF（详参 [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md)）。

---

## 第 5 章 · 第四组：流媒体播放、弱网传输与移动重试发版（7 条公式）

![移动端重试风暴放大算术：3 跳链路各重试 3 次，最坏放大 64 倍打穿边缘与源站](assets/22-edge-arithmetic/fig-05.svg)

### 5.1 `abr_rebuffer` — 流媒体 ABR 缓冲区耗尽与卡顿倒计时

数学式：设当前播放码率为 $`V`$（Mbps）、可用网络吞吐为 $`A`$（Mbps，且 $`A < V`$）、播放器当前剩余缓冲时长为 $`B`$（秒），边播边下耗尽缓冲触发卡顿的时间为 [[12]](https://datatracker.ietf.org/doc/html/rfc8216)：

```text
T_rebuffer = B * A / (V - A)
```

```bash
python3 tools/arith.py abr_rebuffer 8.0 5.5 12.0
# deficit=2.50 Mbps, time_to_rebuffer=26.4 s (from 12.0s buffer)
```

适用条件与失效边界：假设吞吐恒定且 ABR 尚未降码率；若低延迟直播（LL-HLS）缓冲仅 `2–3 s`，`2.5 Mbps` 缺口将在数秒内直接触发卡顿，因此低延迟场景 ABR 降档必须更激进（详参 [EDGE-12](./12-streaming-media-edge-delivery.md)）。

### 5.2 `media_egress_bw` — 全球流媒体百万级并发总出口带宽（Tbps）

数学式：设同时在线并发观众数 $`N`$、平均分发码率 $`R`$（Mbps），总出口带宽（Tbps）为 $`N \times R / 10^6`$：

```bash
python3 tools/arith.py media_egress_bw 1000000 4.5
# viewers=1,000,000, avg_bitrate=4.50 Mbps -> egress=4.500 Tbps
```

适用条件与失效边界：给出的是稳态净荷带宽；真实峰值需额外预留 `15%–25%` 协议封装与播放器预加载突发余量，并叠加 AV1/HEVC 编码切换前后的码率分布变化。

### 5.3 `mobile_loss_tput` — Mathis 弱网随机丢包下的 TCP 吞吐物理天花板

数学式：给定往返时延 $`\text{RTT}`$（秒）、独立随机丢包率 $`p`$ 与最大报文段 $`\text{MSS}`$（字节），经典 Mathis 方程给出基于丢包拥塞控制（TCP Reno）的单流吞吐上限 [[13]](https://dl.acm.org/doi/10.1145/263932.264023)：

```text
Throughput_bps = (MSS * 8 * 1.22) / (RTT * sqrt(p))
```

```bash
python3 tools/arith.py mobile_loss_tput 80 0.02 1460
# mathis_tcp_ceiling=1.26 Mbps (RTT=80ms, loss=2.00%)
```

适用条件与失效边界：2% 丢包 + 80 ms RTT 就把单流 TCP Reno 打压到仅 `1.26 Mbps`（哪怕基站标称 5G 千兆）。改用 BBR [[14]](https://queue.acm.org/detail.cfm?id=3022184) 或 QUIC 多路复用可显著抬升上限，但超过 `5%–10%` 突发丢包后仍会受重传队头或功耗制约（详参 [EDGE-13](./13-mobile-weak-network-resilience.md)）。

### 5.4 `retry_amp` — 多跳链路（客户端 → 边缘 → 网关）级联重试风暴放大倍率

数学式：设串联 $`H`$ 跳，每跳失败概率 $`p`$、最多总尝试 $`M`$ 次（首次 + `M-1` 次重试），单跳期望尝试为 $`(1 - p^M)/(1 - p)`$，全链路期望与 `100%` 故障最坏放大倍率为 [[15]](https://sre.google/sre-book/handling-overload/)：

```text
Amp_expected = ((1 - p^M) / (1 - p)) ^ H
Amp_worst    = M ^ H
```

```bash
python3 tools/arith.py retry_amp 3 0.30 4
# expected_amp=2.85x (per_hop=1.42x), worst_case_100pct_fail=64x
```

适用条件与失效边界：假设各跳重试独立且未配置重试预算与 Deadline 透传；工程铁律是全链路只允许在最外层单一控制点（或带 `<= 10%` Retry Budget 令牌桶的单一层）重试，且强制 Full Jitter 指数退避（详参 [EDGE-14](./14-client-retry-backoff-degradation.md)）。

### 5.5 `rollout_sample` — 客户端分阶段放量（灰度）最小统计显著样本量

数学式：双比例双侧 z 检验（显著性水平 $`\alpha = 0.05`$，检验效能 $`1 - \beta = 0.80`$），用于检测崩溃率从基线 $`p_1`$ 劣化至 $`p_2 = k \cdot p_1`$ 所需的每组最小活跃设备数：

```text
n = ( z_(alpha/2) * sqrt(2*p_bar*(1-p_bar)) + z_beta * sqrt(p1*(1-p1) + p2*(1-p2)) )^2 / (p2 - p1)^2
```

```bash
python3 tools/arith.py rollout_sample 0.001 2.0 0.80
# min_cohort_per_arm=23,511 devices (base=0.100% -> 0.200%)
```

适用条件与失效边界：说明基线崩溃率仅 `0.1%` 时，放量 `1,000` 台设备跑一天“零报错”毫无统计说服力——每组至少需要 `23,511` 台设备才能以 `80%` 把握抓出 `2 倍` 劣化；同时必须留足至少 `24 h` 跨越昼夜与冷启动周期（详参 [EDGE-15](./15-client-release-hotfix-longtail.md)）。

### 5.6 `longtail_compat` — 客户端老版本指数衰减长尾留存占比

数学式：设老版本月留存系数（未升级比例）为 $`r`$，经过 $`m`$ 个月后仍在活跃调用线上 API 的老客户端占比为 $`r^m`$：

```bash
python3 tools/arith.py longtail_compat 0.92 18
# remaining_old_version_share=22.29% after 18 months (r=0.92/mo)
```

适用条件与失效边界：揭示了移动与 IoT 端侧的残酷现实——即便每月推进 `8%` 升级，18 个月后仍有 `22.29%` 的真实流量运行在老版本上；因此任何 API 字段删除、类型修改或必选参数新增都必须执行至少 18 个月向后兼容或经由强制升级弹窗兜底。

### 5.7 `sync_queue_drain` — 离线优先端侧重连积压队列排空时长

数学式：设离线期间本地积压的待同步变更条数为 $`Q_{\text{ops}}`$、服务端分配给单端限速吞吐为 $`R_{\text{ops}}`$（条/秒）、批量合并并发增益系数为 $`c`$：

```text
T_drain = Q_ops / (R_ops * c)
```

```bash
python3 tools/arith.py sync_queue_drain 5000 200 1.2
# backlog=5,000 ops, drain_time=20.8 s (0.35 min)
```

适用条件与失效边界：单端 `20.8 s` 看似轻松，但若遭遇全城停电或地铁全线恢复导致的百万终端同时重连（Thundering Reconnect），必须叠加客户端随机启动抖动（0–300 s）与服务端分层令牌桶限流（详参 [EDGE-16](./16-offline-first-sync-conflict.md)）。

---

## 第 6 章 · 第五组：可观测偏差与边缘日志管道成本（3 条公式）

![可观测偏差与日志成本算术：幸存者偏差低估 4.2 倍，分层采样加 Zstd 降本 327 倍](assets/22-edge-arithmetic/fig-06.svg)

### 6.1 `rum_bias` — 页面内 JS RUM 幸存者偏差表观失真公式

数学式：设真实端到端失败率为 $`f`$，死在 JS 探针加载之前（DNS/TCP/TLS/白屏）因而无法上报的盲区占比为 $`b`$，页面内 JS RUM 所观测到的失真报错率为 [[17]](https://w3c.github.io/network-error-logging/)：

```text
f_RUM = (f * (1 - b)) / (1 - f * b)
```

```bash
python3 tools/arith.py rum_bias 0.20 0.80
# true_err=20.00%, js_rum_apparent=4.76%, underreport_ratio=4.20x
```

适用条件与失效边界：当 `80%` 故障发生在 JS 执行前，哪怕 `1/5` 用户白屏，页面内 RUM 仍显示只有 `4.76%` 失败；必须叠加独立接收域名的浏览器原生 W3C NEL 与运营商住宅拨测方能消除幸存者偏差（详参 [EDGE-17](./17-global-rum-synthetic-observability.md)）。

### 6.2 `simpson_mask` — 全球混合均值辛普森稀释假绿公式

数学式：设受损国家/运营商占全球流量权重为 $`w`$、该切片真实故障率为 $`e_r`$、全球其余切片稳态基线错误率为 $`e_0`$，全球混合错误率与表观可用性为：

```text
e_global     = (1 - w) * e_0 + w * e_r
Avail_global = 1 - e_global
```

```bash
python3 tools/arith.py simpson_mask 0.03 0.15 0.0002
# global_blended_err=0.469%, global_avail=99.531% (region_err=15.0%)
```

适用条件与失效边界：单国 `15%` 严重瘫痪在全球 99.5% 告警红线下完美隐身（`99.531%` 绿灯）；唯一解法是在 `国家 × Top ASN × POP` 切片维度独立设立告警与 SLO 核算。

### 6.3 `log_egress_cost` — 全球边缘原始日志 vs Zstd 压缩跨洲传输月成本

数学式：设全球边缘总流量 $`Q`$（QPS）、单条原始访问日志平均字节数 $`B`$、Zstd 压缩比 $`r_{\text{zstd}}`$、跨洲流量单价 $`P_{\text{gb}}`$（美元/GB）：

```text
Daily_raw_TB = Q * B * 86400 / 10^12
Cost_raw_mo  = Daily_raw_TB * 30 * 1000 * P_gb
Cost_zstd_mo = Cost_raw_mo / r_zstd
```

```bash
python3 tools/arith.py log_egress_cost 10000000 800 6.5 0.08
# daily_raw=691.20 TB/d, raw_cost=$1,658,880/mo, zstd_cost=$255,212/mo
```

适用条件与失效边界：上述仅算纯网络出口传输费，未含下游热存储索引与检索计算费；若在边缘节点进一步实施「`100%` 保留 `5xx`/慢请求 + `1%` 抽样 `2xx` + Zstd 压缩」，总可观测传输与存储成本可再降两个数量级（详参 [EDGE-18](./18-edge-log-pipeline-sampling-cost.md)）。

---

## 第 7 章 · 第六组：95 计费悬崖与混沌逃逸红线（3 条公式）

![FinOps 与混沌逃逸双红线：95 计费 36h 悬崖差 30 万，POP 热点溢出红线 62.5%](assets/22-edge-arithmetic/fig-07.svg)

### 7.1 `billing_95th` — 30 天 5 分钟 95 计费 36 小时悬崖月费核算

数学式：30 天按每 5 分钟采 1 个带宽点共 `8,640` 点，可丢弃最高的 `5%` 即 `432` 点（精确 `36.0 小时`）[[20]](https://www.finops.org/framework/)。若高突刺时长超过 `36.0 小时`，第 `433` 高点落入突刺平台，整月带宽费用瞬间按突刺峰值计费：

```bash
python3 tools/arith.py billing_95th 30 100 300 1500 35
# drop_allowance=432 pts (36.0h), burst=420 pts -> CLIPPED_SAFE, billed=100 Gbps, cost=$150,000/mo
python3 tools/arith.py billing_95th 30 100 300 1500 37
# drop_allowance=432 pts (36.0h), burst=444 pts -> CLIFF_BREACHED, billed=300 Gbps, cost=$450,000/mo
```

适用条件与失效边界：严格以 30 天自然月、单区间合并 95 峰值合同为前提；若涉及 31 天（免罚窗口 `37.2 h`）或分大洲独立 95 计费，需将天数与各大洲单价分别代入；工程上必须在累计 `30 h` 设硬预警并触发副商削顶卸荷（详参 [EDGE-19](./19-cdn-95th-billing-egress-finops.md)）。

### 7.2 `pop_spill` — 单 POP 摘除热点邻近承接负荷与静态稳定红线

数学式：设全网同级 POP 高峰基线利用率为 $`U`$（%），单 POP 摘除或黑洞后由最近邻热点 POP 吸收的 BGP 溢出份额为 $`s`$，摘除后热点邻近负荷与不击穿 `100%` 的静态稳定基线红线为 [[16]](https://sre.google/sre-book/addressing-cascading-failures/)：

```text
U_after = U * (1 + s)
U_max   = 100% / (1 + s)
```

```bash
python3 tools/arith.py pop_spill 65 0.60
# hotspot_after=104.0% (static_stability_redline=62.5%)
```

适用条件与失效边界：哪怕假设 3 个邻近完全均匀分担（`s = 0.333`），65% 基线看来才 `86.7%`；可真实互联网 BGP 路由受 AS 跳数与 IXP 偏好制约，最近邻常吃下 `60%` 溢出，瞬间冲上 `104.0%` 触发多米诺雪崩——所以静态稳定高峰基线红线必须守在 `62.5%`（实操建议留余量至 `<= 60%`，详参 [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md)）。

### 7.3 `chaos_budget` — 边缘混沌演练单次月度 SLO 错误预算消耗率

数学式：设月度可用性 SLO 目标为 $`\text{SLO}`$（30 天月度错误预算 $`B_{\text{mo}} = 43200 \times (1 - \text{SLO})`$, `99.95%` 对应 `21.60 min`），演练影响真实用户流量占比为 $`w`$、自动熔断止损时长为 $`T_{\text{stop}}`$（分钟）、切片故障率为 $`e`$ [[18]](https://principlesofchaos.org/)：

```text
Burn_min    = T_stop * w * e
Budget_pct  = Burn_min / B_mo * 100%
```

```bash
python3 tools/arith.py chaos_budget 0.02 0.5 0.20 99.95
# equiv_outage=0.0020 min (0.12 s), monthly_budget_burn=0.01% (of 21.60m)
```

适用条件与失效边界：前提是自动熔断器物理独立于被注入的故障面，能在 30 秒内可靠摘除故障；若无自动止损或爆炸半径扩至全网，单次 15 分钟故障就消耗 `69.44%` 月预算（详参 [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md)）。

---

## 第 8 章 · 七组 26 条公式全量速查总表

| 组别 | 命令名（`tools/arith.py <cmd>`） | 核心问题 | 典型临界红线 | 对应正文 |
|---|---|---|---|---|
| 1 接入路由 | `bgp_converge` | 优雅排空 vs 硬超时断流 | RFC 8326 压降 `500×` | [EDGE-01](./01-anycast-bgp-edge-ingress.md) |
| 1 接入路由 | `dns_ttl_drain` | DNS 切流残余黑洞 | 权威 `TTL <= 60 s`（0.60m） | [EDGE-02](./02-dns-global-traffic-routing.md) |
| 1 接入路由 | `multi_cdn_avail` | 含共因双 CDN 可用性 | `5%` CCF 放大年停机 `50×` | [EDGE-03](./03-multi-cdn-orchestration.md) |
| 1 接入路由 | `handshake_rtt` | TLS 1.2/1.3/QUIC 建连 | QUIC 1-RTT 省 `2 RTT` | [EDGE-04](./04-edge-tls-quic-http3.md) |
| 1 接入路由 | `quic_udp_ratio` | UDP 封锁后 H3 实占 | 必须 `<= 300 ms` 竞速回退 | [EDGE-04](./04-edge-tls-quic-http3.md) |
| 2 缓存源站 | `origin_amp` | CHR 跌落回源倍率 | `98% -> 0%` 放大 `50×` | [EDGE-05](./05-multi-tier-cache-origin-shield.md) |
| 2 缓存源站 | `shield_collapse` | Origin Shield 扇出收敛 | 200 POP -> 4 Shield 削 `78.4%` | [EDGE-05](./05-multi-tier-cache-origin-shield.md) |
| 2 缓存源站 | `vary_card` | Cache Key 笛卡尔爆炸 | 未归一化变体 `1,440×` | [EDGE-06](./06-cache-key-vary-poisoning.md) |
| 2 缓存源站 | `herd_collapse` | 单飞折叠惊群源站水位 | 折叠率 `>= 80%` 防击穿 | [EDGE-07](./07-request-coalescing-thundering-herd.md) |
| 2 缓存源站 | `purge_qps` | 硬刷 vs 抖动软刷峰值 | 30s 抖动削峰 `30×` | [EDGE-08](./08-global-purge-cache-invalidation.md) |
| 3 计算安全 | `cold_start` | Isolate vs 容器冷启动 | 尾延迟相差 `80×` | [EDGE-09](./09-edge-compute-isolate-wasm.md) |
| 3 计算安全 | `kv_stale_prob` | 边缘 KV 传播期旧读率 | 高频写 60s 窗必读旧值 | [EDGE-10](./10-edge-state-kv-consistency.md) |
| 3 计算安全 | `ddos_drop_cap` | 64B 线速 Mpps 清洗量 | 100G 线速 `148.8 Mpps` | [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) |
| 4 媒体移动 | `abr_rebuffer` | ABR 缓冲耗尽卡顿时间 | 缺口 `2.5 Mbps` 仅撑 `26.4 s` | [EDGE-12](./12-streaming-media-edge-delivery.md) |
| 4 媒体移动 | `media_egress_bw` | 百万并发出口总带宽 | 100 万×4.5M = `4.5 Tbps` | [EDGE-12](./12-streaming-media-edge-delivery.md) |
| 4 媒体移动 | `mobile_loss_tput` | Mathis 弱网丢包天花板 | 80ms+2% 丢包上限 `1.26 Mbps` | [EDGE-13](./13-mobile-weak-network-resilience.md) |
| 4 媒体移动 | `retry_amp` | 多跳重试风暴放大倍率 | 3 跳×4 试最坏 `64×` | [EDGE-14](./14-client-retry-backoff-degradation.md) |
| 4 媒体移动 | `rollout_sample` | 灰度最小显著样本量 | 0.1%->0.2% 需 `23,511`/组 | [EDGE-15](./15-client-release-hotfix-longtail.md) |
| 4 媒体移动 | `longtail_compat` | 老版本 18 月长尾占比 | 月留存 `0.92` 剩 `22.29%` | [EDGE-15](./15-client-release-hotfix-longtail.md) |
| 4 媒体移动 | `sync_queue_drain` | 离线重连积压排空时长 | 百万端并发必加随机抖动 | [EDGE-16](./16-offline-first-sync-conflict.md) |
| 5 观测日志 | `rum_bias` | JS RUM 幸存者偏差 | 80% 前置盲区低估 `4.20×` | [EDGE-17](./17-global-rum-synthetic-observability.md) |
| 5 观测日志 | `simpson_mask` | 全球均值稀释假绿 | 3% 切片 15% 瘫仍 `99.531%` | [EDGE-17](./17-global-rum-synthetic-observability.md) |
| 5 观测日志 | `log_egress_cost` | 边缘原始日志月出口费 | Zstd 6.5× 省 `$140 万/月` | [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) |
| 6 计费逃逸 | `billing_95th` | 95 计费 36 小时悬崖 | 35h vs 37h 月差 `$30 万` | [EDGE-19](./19-cdn-95th-billing-egress-finops.md) |
| 6 计费逃逸 | `pop_spill` | 单 POP 热点溢出负载 | 60% 溢出红线 `<= 62.5%` | [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) |
| 6 计费逃逸 | `chaos_budget` | 单次演练错误预算消耗 | 2%×30s 仅烧 `0.01%` 月预算 | [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) |

---

## 第 9 章 · 全书 20 份 `calc/01..20.py` 章节定量模型总览

除上述 26 条速查公式外，全书每篇正文都配有独立的纯标准库复算脚本 `calc/01.py` 至 `calc/20.py`（每篇 5 个模型，合计 100 个定量模型），均支持 `--selftest` 断言回归与 `--json` 机器读取：

![全书 20 篇 calc/NN.py 纯标准库计算脚本与 100 个定量模型总览](assets/22-edge-arithmetic/fig-08.svg)

| 篇目 | 阶段 | 计算脚本 | 包含的 5 组定量模型函数 |
|---|---|---|---|
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | 全球接入与路由 | `calc/01.py` | `bgp_withdrawal_convergence_model`, `pop_spillover_cascade_model`, `_maglev_table`, `ecmp_vs_maglev_disruption_model`, `suboptimal_routing_bdp_model` |
| [EDGE-02](./02-dns-global-traffic-routing.md) | 全球接入与路由 | `calc/02.py` | `ttl_residual_decay_model`, `authoritative_qps_ttl_budget_model`, `ecs_granularity_tradeoff_model`, `negative_caching_outage_model`, `cname_chain_tail_latency_model` |
| [EDGE-03](./03-multi-cdn-orchestration.md) | 全球接入与路由 | `calc/03.py` | `model1_availability_common_mode`, `model2_cold_cache_origin_surge`, `model3_weight_oscillation_loop`, `model4_failover_rto_breakdown`, `model5_multi_cdn_commit_economics` |
| [EDGE-04](./04-edge-tls-quic-http3.md) | 全球接入与路由 | `calc/04.py` | `model1_handshake_ttfb_breakdown`, `model2_ecdsa_vs_rsa_and_amplification`, `model3_ticket_key_desync_cpu_storm`, `model4_h2_hol_vs_h3_under_loss`, `model5_udp_block_fallback_racing` |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | 缓存与源站防线 | `calc/05.py` | `model1_hit_ratio_origin_amplification`, `model2_zipf_one_hit_wonder_admission`, `model3_origin_shield_bypass_fanout`, `model4_edge_nvme_ram_tier_endurance`, `model5_range_slice_chunk_tradeoff` |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | 缓存与源站防线 | `calc/06.py` | `model1_query_param_explosion`, `model2_vary_user_agent_fragmentation`, `model3_accept_encoding_normalization`, `model4_cache_poisoning_blast_radius`, `model5_cache_deception_exposure_window` |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | 缓存与源站防线 | `calc/07.py` | `model1_stampede_coalescing_peak`, `model2_serialization_latency_explosion`, `model3_swr_tail_latency_elimination`, `model4_ttl_jitter_peak_shaving`, `model5_sie_outage_survival` |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | 缓存与源站防线 | `calc/08.py` | `model1_purge_all_vs_surrogate_key`, `model2_purge_broadcast_topology`, `model3_versioned_asset_retention`, `model4_surrogate_key_index_memory`, `model5_immutable_304_reduction` |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | 边缘计算与流量治理 | `calc/09.py` | `model1_runtime_coldstart_density`, `model2_multitenant_oversubscription`, `model3_subrequest_fanout_latency`, `model4_cpu_budget_exhaustion`, `model5_recursive_subrequest_loop` |
| [EDGE-10](./10-edge-state-kv-consistency.md) | 边缘计算与流量治理 | `calc/10.py` | `model1_fiber_speed_of_light_rtt`, `model2_edge_kv_staleness`, `model3_single_actor_md1_queue`, `model4_read_write_mix_latency`, `model5_feature_flag_convergence_drift` |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | 边缘计算与流量治理 | `calc/11.py` | `model1_http2_rapid_reset_amplification`, `model2_redos_backtracking_vs_nfa`, `model3_waf_false_positive_budget`, `model4_anycast_vs_central_scrubbing`, `model5_distributed_ratelimit_leakage` |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | 边缘计算与流量治理 | `calc/12.py` | `model1_hls_latency_vs_qps`, `model2_cmaf_working_set_savings`, `model3_large_file_slice_amplification`, `model4_abr_buffer_oscillation`, `model5_live_origin_shield_collapse` |
| [EDGE-13](./13-mobile-weak-network-resilience.md) | 端侧与移动韧性 | `calc/13.py` | `model1_network_switch_recovery`, `model2_happy_eyeballs_ipv6_blackhole`, `model3_resumable_upload_expected_traffic`, `model4_bufferbloat_vs_fq_codel`, `model5_weak_network_payload_compression` |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | 端侧与移动韧性 | `calc/14.py` | `model1_nested_retry_amplification`, `model2_sync_backoff_vs_full_jitter`, `model3_google_sre_client_throttling`, `model4_grpc_retry_token_budget`, `model5_static_fallback_budget_protection` |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | 端侧与移动韧性 | `calc/15.py` | `model1_phased_rollout_blast_radius`, `model2_longtail_version_decay`, `model3_canary_statistical_detection`, `model4_kill_switch_convergence_time`, `model5_spa_stale_chunk_404_window` |
| [EDGE-16](./16-offline-first-sync-conflict.md) | 端侧与移动韧性 | `calc/16.py` | `model1_browser_storage_quota`, `model2_offline_queue_replay_storm`, `model3_lww_clock_skew_data_loss`, `model4_sqlite_wal_checkpoint_growth`, `model5_crdt_metadata_vs_snapshot_compaction` |
| [EDGE-17](./17-global-rum-synthetic-observability.md) | 边缘可观测与经济性 | `calc/17.py` | `model1_rum_survivorship_bias`, `model2_regional_simpson_weighting`, `model3_lcp_four_subparts_attribution`, `model4_synthetic_probe_blind_spot`, `model5_rum_sampling_ci_precision` |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | 边缘可观测与经济性 | `calc/18.py` | `model1_edge_log_volume_compression_cost`, `model2_high_cardinality_tsdb_explosion`, `model3_push_backpressure_buffer_runway`, `model4_tiered_dynamic_sampling_recall_cost`, `model5_hot_warm_cold_log_storage_tco` |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | 边缘可观测与经济性 | `calc/19.py` | `model1_95th_percentile_billing_cliff`, `model2_cloud_origin_egress_tax`, `model3_multi_cdn_commit_blended_cost`, `model4_regional_unit_cost_disparity`, `model5_hot_cold_asset_tiering_roi` |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | 边缘可观测与经济性 | `calc/20.py` | `model1_pop_evacuation_cascade_headroom`, `model2_multi_cdn_failover_ttl_drain`, `model3_cold_cache_origin_tsunami`, `model4_origin_outage_stale_survival`, `model5_chaos_drill_blast_radius_budget` |

---

## 第 10 章 · 全球边缘架构评审算术验收 Runbook（12 项）

![全球边缘架构评审算术验收六大红线速查（避免线性均值误判）](assets/22-edge-arithmetic/fig-09.svg)

- [ ] **#1 接入评审必跑 `dns_ttl_drain` 与 `multi_cdn_avail`**：核验生产核心域名权威 TTL 严格 `<= 60 s`（等效中断 `<= 0.60 min`），并显式量化公共控制面与源站导致的 CCF 共因系数，禁止拿独立乘法 6 个 9 当 SLA 承诺。
- [ ] **#2 协议优化评审必跑 `handshake_rtt` 与 `quic_udp_ratio`**：量化目标国家高 RTT 网络下 QUIC 1-RTT 收益，同时验证端侧对 `4%–8%` UDP/443 封锁场景的 `<= 300 ms` Happy Eyeballs 无感回退。
- [ ] **#3 缓存架构评审必跑 `origin_amp` 与 `shield_collapse`**：按最坏全冷缓存情景（`CHR -> 0%`）验算源站极限承压倍率（如 `98% -> 0%` 为 `50×`），确认 Origin Shield + 折叠 + Top-10k 预热组合能把最坏回源死锁在源站安全水位内。
- [ ] **#4 Cache Key 与刷新策略评审必跑 `vary_card` 与 `purge_qps`**：拦截未归一化 `Vary` 与透传追踪 Query 参数引发的键爆炸，禁止对万级热键集合下发 1 秒同步 Hard Purge，强制 `stale-while-revalidate` 抖动窗口。
- [ ] **#5 边缘计算选型必跑 `cold_start` 与 `kv_stale_prob`**：用 `P99` 冷启动尾延迟而非均值评估 Isolate 与容器选型；对任何写频高于每分钟 1 次的强一致状态，明文禁止直接依赖 60 秒级最终一致性边缘 KV。
- [ ] **#6 边缘防洪与媒体大促容量评审必跑 `ddos_drop_cap` 与 `media_egress_bw`**：核对 POP 入口 64B 线速 Mpps 余量与 XDP 卸载能力，并按并发峰值与码率分布叠加 `20%` 突发余量核定多 CDN 总出口 Tbps 预留。
- [ ] **#7 弱网与重试治理评审必跑 `mobile_loss_tput` 与 `retry_amp`**：以目标市场真实 `P95 RTT` 与 `2%` 丢包核算单流上限，强制审计全链路总跳数与最大重试次数乘积，严禁多层叠加形成 `>= 16×` 级联重试放大。
- [ ] **#8 客户端发版与协议演进必跑 `rollout_sample` 与 `longtail_compat`**：按当前基线崩溃率算出最小显著灰度人数作为放量停留硬门槛；任何 API 破坏性变更前必须核对 18 个月老版本长尾流量占比并给出迁移或强升方案。
- [ ] **#9 离线重连与本地同步评审必跑 `sync_queue_drain`**：按单端积压条数乘以区域级断网恢复并发系数核算网关洪峰，强制落实客户端随机抖动退避与服务端差异化限速配额。
- [ ] **#10 全球监控告警评审必跑 `rum_bias` 与 `simpson_mask`**：验证任何大盘绝不单靠页面内 JS RUM，必须接入独立域名的 W3C NEL 与住宅拨测，并在 `国家 × Top ASN × POP` 切片上独立配置告警，彻底消灭全局均值假绿。
- [ ] **#11 成本与多商合同评审必跑 `log_egress_cost` 与 `billing_95th`**：上线前完成边缘日志分层采样与 Zstd 压缩比验证，并在 95 计费合同第 `30 h` 设自动卸荷硬线，同时对照零出口存储（R2/B2）核清跨云回源税。
- [ ] **#12 混沌演练审批前必跑 `pop_spill` 与 `chaos_budget`**：任何单 POP 摘除必须先证最坏 `60%` 热点溢出后邻近负载 `<= 90%`（基线红线 `<= 62.5%`），且单次实验在自动熔断保护下的最坏月度错误预算消耗 `<= 5%`。

---

## 参考文献

[1] P. Mockapetris (IETF). RFC 1035: Domain Names — Implementation and Specification (1987) [https://datatracker.ietf.org/doc/html/rfc1035](https://datatracker.ietf.org/doc/html/rfc1035)

[2] P. Francois, B. Decraene, C. Pelsser, K. Patel, C. Filsfils (IETF). RFC 8326: Graceful BGP Session Shutdown (2018) [https://datatracker.ietf.org/doc/html/rfc8326](https://datatracker.ietf.org/doc/html/rfc8326)

[3] E. Rescorla (IETF). RFC 8446: The Transport Layer Security (TLS) Protocol Version 1.3 (2018) [https://datatracker.ietf.org/doc/html/rfc8446](https://datatracker.ietf.org/doc/html/rfc8446)

[4] J. Iyengar, M. Thomson (IETF). RFC 9000: QUIC — A UDP-Based Multiplexed and Secure Transport (2021) [https://datatracker.ietf.org/doc/html/rfc9000](https://datatracker.ietf.org/doc/html/rfc9000)

[5] R. Fielding, M. Nottingham, J. Reschke (IETF). RFC 9111: HTTP Caching (2022) [https://datatracker.ietf.org/doc/html/rfc9111](https://datatracker.ietf.org/doc/html/rfc9111)

[6] M. Nottingham (IETF). RFC 5861: HTTP Cache-Control Extensions for Stale Content (2010) [https://datatracker.ietf.org/doc/html/rfc5861](https://datatracker.ietf.org/doc/html/rfc5861)

[7] M. Nottingham (IETF). RFC 9211: The Cache-Status HTTP Response Header Field (2022) [https://datatracker.ietf.org/doc/html/rfc9211](https://datatracker.ietf.org/doc/html/rfc9211)

[8] R. Fielding, M. Nottingham, J. Reschke (IETF). RFC 9110: HTTP Semantics (2022) [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

[9] Cloudflare Docs. How Cloudflare Workers Works — V8 Isolates (2026) [https://developers.cloudflare.com/workers/reference/how-workers-works/](https://developers.cloudflare.com/workers/reference/how-workers-works/)

[10] Cloudflare Docs. How Workers KV Works — Eventual Consistency (2026) [https://developers.cloudflare.com/kv/concepts/how-kv-works/](https://developers.cloudflare.com/kv/concepts/how-kv-works/)

[11] S. Bradner, J. McQuaid (IETF). RFC 2544: Benchmarking Methodology for Network Interconnect Devices (1999) [https://www.rfc-editor.org/rfc/rfc2544](https://www.rfc-editor.org/rfc/rfc2544)

[12] R. Pantos, W. May (IETF). RFC 8216: HTTP Live Streaming (2017) [https://datatracker.ietf.org/doc/html/rfc8216](https://datatracker.ietf.org/doc/html/rfc8216)

[13] M. Mathis, J. Semke, J. Mahdavi, T. Ott. The Macroscopic Behavior of the TCP Congestion Avoidance Algorithm, ACM SIGCOMM CCR (1997) [https://dl.acm.org/doi/10.1145/263932.264023](https://dl.acm.org/doi/10.1145/263932.264023)

[14] N. Cardwell, Y. Cheng, C. S. Gunn, S. H. Yeganeh, V. Jacobson. BBR: Congestion-Based Congestion Control, ACM Queue (2016) [https://queue.acm.org/detail.cfm?id=3022184](https://queue.acm.org/detail.cfm?id=3022184)

[15] Google SRE Book. Chapter 21: Handling Overload (2016) [https://sre.google/sre-book/handling-overload/](https://sre.google/sre-book/handling-overload/)

[16] Google SRE Book. Chapter 22: Addressing Cascading Failures (2016) [https://sre.google/sre-book/addressing-cascading-failures/](https://sre.google/sre-book/addressing-cascading-failures/)

[17] W3C. Network Error Logging (NEL) Specification (2026) [https://w3c.github.io/network-error-logging/](https://w3c.github.io/network-error-logging/)

[18] Principles of Chaos Engineering Community. Principles of Chaos Engineering (2026) [https://principlesofchaos.org/](https://principlesofchaos.org/)

[19] Amazon Web Services. Configuring DNS Failover in Amazon Route 53 (2026) [https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover.html](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover.html)

[20] FinOps Foundation. FinOps Framework — Inform, Optimize & Operate Lifecycle (2026) [https://www.finops.org/framework/](https://www.finops.org/framework/)

---

上一篇：[EDGE-21｜索引｜边缘与端侧排障 Runbook 总表与公开事故案例库](./21-edge-runbook-index.md) · [目录](./README.md)
