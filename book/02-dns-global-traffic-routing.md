# EDGE-02｜全球接入与路由｜DNS 全球流量调度：TTL 残留算术、EDNS0 ECS 偏差、递归缓存污染与 DoH/DoT 影响

> **一句话**：全球 DNS 调度把「用户该连哪座 POP 或哪家 CDN」的控制权收口到权威解析面，却受制于分布在世界各地、权威无法主动刷新的递归缓存层；运营商 TTL 钳制会把 60 s 切流拉成近一小时的残余长尾，不发 EDNS0 ECS 的公共 DoH 会把三成用户送进错配区域，SOA 负缓存与 DNSSEC 误撤会把 2 分钟权威抖动放大成数小时至全天故障，而超过 2 跳的跨区 CNAME 会把冷缓存 P99 推下超时悬崖——唯有在缓存衰减、ECS 作用域、负缓存上限与委托扁平化四层同步设防，DNS 调度才能既切得动又不反噬自身。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何把权威 TTL 压到 60 s 并完成切流，1 分钟后旧 POP 却仍挂着 25.83% 的真实流量、30 分钟才跌破 5%，而把 TTL 压到 10 s 反而让权威 QPS 放大 14.78 倍、叠乘 ECS 后推高月度账单逾 USD 562,790？
> - 为何浏览器 DoH 普及后，原本精准的 GeoDNS 突然出现大面积跨区绕行，在 40% 流量经 4 座枢纽且无 ECS 时错配率达 30.00%，而盲目放开裸 `/24` ECS 又让温点域名的递归缓存命中率从 99.92% 跌至 22.66%？
> - 为何权威 DNS 仅抖动 2 分钟就恢复，外部用户却持续报 `NXDOMAIN` 或 `SERVFAIL` 长达 62 分钟甚至 24 小时，且把正记录 TTL 压成 60 s 反而让受污染递归占比从 40.0% 拉满到 100.0%？
> - 为何把业务域名套进三层以上跨区 CNAME 链后，单跳仅 0.5% 的 UDP 重传超时就会在第 3 跳击穿 1% 阈值，令冷缓存解析 P99 从 160 ms 跃至 1,040 ms？
>
> 使用方式：第 1 章拆解多级递归缓存、TTL 钳制残余曲线与权威 QPS 预算；第 2 章量化 EDNS0 ECS 粒度、作用域聚合与 DoT/DoH 影响；第 3 章建立负缓存放大模型、DNSSEC 回滚陷阱与 Serve-Stale 防线；第 4 章解析 CNAME 尾延迟卷积与 RFC 9460 HTTPS RR；第 5 章复盘四起 DNS 公开事故与一组示意场景；值班排障可直接翻到第 6 章 12 项 Runbook。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **DNS 切流受制于最慢的那一成钳制递归，而非权威 TTL**：RFC 1034/1035 将 TTL 定义为缓存秒数[[1]](https://datatracker.ietf.org/doc/html/rfc1034)[[2]](https://datatracker.ietf.org/doc/html/rfc1035)，但大量递归解析器设有最小缓存下限[[12]](https://doi.org/10.1145/3355369.3355568)[[24]](https://blog.apnic.net/2019/09/27/how-to-choose-dns-ttl-values/)。在「70% 遵从 60 s、20% 钳制 300 s、10% 钳制 3,600 s」混合模型下，切流 60 s 后旧 POP 仍留 25.83% 流量，跌破 5% 需 1,800 s（30.0 分钟）；把 TTL 从 300 s 压至 10 s 则使权威标准 QPS 放大 14.78 倍（9,122.8 → 134,850.7 QPS）。
- **EDNS0 ECS 存在定位精度与缓存碎片的非线性折中，`/20` 作用域最稳健**：Akamai 生产实测表明，启用 ECS 可将映射距离缩短 8 倍、RTT 减半、首字节时间提升 30%，代价是权威查询量放大 8 倍[[13]](https://doi.org/10.1145/2785956.2787500)。40% 流量经 4 枢纽公共解析时，无 ECS（`/0`）带来 30.00% 跨区错配与 +12.60 ms 均值 RTT 惩罚；裸 `/24` 将单枢纽缓存切为 4,096 槽位，使 20 qps 温点 CHR 跌至 22.66%，而权威聚合返回 `/20` 作用域可把错配压至 0.80% 并保住 99.15% 热点命中[[4]](https://datatracker.ietf.org/doc/html/rfc7871)。
- **DoT/DoH 提升链路抗干扰能力，却削弱纯 GeoDNS 的用户位置可见性**：RFC 7858（TCP 853）与 RFC 8484（HTTPS 443）在丢包 4G 下页面加载常快于 Do53，但在劣化 3G 下 DoH 成功率反逊于 Do53[[5]](https://datatracker.ietf.org/doc/html/rfc7858)[[6]](https://datatracker.ietf.org/doc/html/rfc8484)[[14]](https://doi.org/10.1145/3366423.3380139)。由于 Cloudflare 1.1.1.1 缺省不发 ECS（仅调试域 `whoami.ds.akahelp.net` 例外）[[20]](https://developers.cloudflare.com/1.1.1.1/faq/)，全球入口需以区域 Anycast 对冲 ECS 缺失。
- **负缓存与 DNSSEC 误撤会把 2 分钟抖动放大数十至数百倍，Serve-Stale 是核心兜底**：RFC 2308 规定 `NXDOMAIN/NODATA` 负缓存取 `min(SOA.TTL, SOA.MINIMUM)`[[3]](https://datatracker.ietf.org/doc/html/rfc2308)，RFC 9520 规定 `SERVFAIL` 缓存上限为 300 s[[10]](https://datatracker.ietf.org/doc/html/rfc9520)。正 TTL 60 s 配默认 SOA 3,600 s 时，120 s 异常会污染 100.0% 递归并将总窗口拉至 3,720 s（62 分钟，31.00×）；未等 `.com` 24 小时 DS 过期即关签名更会锁死 86,520 s（721.00×）[[18]](https://slack.engineering/what-happened-during-slacks-dnssec-rollout/)。递归开启 RFC 8767 Serve-Stale（1.8 s 超时、30 s 过期 TTL）可将权威失联等效停服压至 0[[7]](https://datatracker.ietf.org/doc/html/rfc8767)。
- **CNAME 超过 2 跳会触发 P99 尾延迟悬崖并线性扩大第三方故障面**：单跳 0.5% 的 1,000 ms UDP 超时在 1–2 跳下冷缓存 P99 为 80–160 ms，第 3 跳因累计超时率达 1.49% 使 P99 跃至 1,040 ms。实测显示 89% 头部站点依赖第三方 DNS/CDN/CA，间接依赖放大故障面达 25 倍[[15]](https://doi.org/10.1145/3419394.3423664)；CNAME 扁平化与 RFC 9460 HTTPS RR 可把多跳压回单往返[[9]](https://datatracker.ietf.org/doc/html/rfc9460)。

本篇处于全书「路由与收敛」维度第二环，上承 [EDGE-01](./01-anycast-bgp-edge-ingress.md) 的 IP Anycast 入口，下启 [EDGE-03](./03-multi-cdn-orchestration.md) 的多 CDN 切换闭环与 [EDGE-04](./04-edge-tls-quic-http3.md) 的 QUIC 卸载。底层 DNS 线格式见 [SRE-Network NET-04](https://zyaochen.github.io/sre-network/04-udp-quic-dns-tls/)，密钥轮换外链 [SRE-Security SEC-03](https://zyaochen.github.io/sre-security/03-pki-ca-revocation/)。

![全球 DNS 调度需在缓存、定位、负缓存与委托四层设防](assets/02-dns-global-traffic-routing/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 为何 60 s 切流 1 分钟后仍留 25.83% 流量？压到 10 s 代价多大？ | 多级递归缓存、TTL 钳制残余曲线与权威 QPS 预算 | `dig +ttlid`、`calc/02.py` |
| 第 2 章 | DoH 普及后 GeoDNS 为何大面积错配？ECS 作用域怎么选？ | RFC 7871 源/作用域前缀、公共递归策略与 RFC 7858/8484 | `dig +subnet`、RUM 对账 |
| 第 3 章 | 为何 2 分钟权威抖动引发 62 分钟或 24 小时故障？如何兜底？ | RFC 2308/9520 负缓存、RFC 8198 NSEC 与 RFC 8767 Serve-Stale | `dig +dnssec +edns=0`、`delv` |
| 第 4 章 | CNAME 多加 1 跳为何让 P99 翻 6 倍？裸域别名怎么解？ | 离散卷积尾延迟悬崖、委托循环与 RFC 9460 HTTPS RR | `dig +trace`、`dig TYPE65` |
| 第 5 章 | 公开 DNS 事故怎样由小配置或单点委托引爆全局？ | DNSSEC 撤签锁死、映射 `SERVFAIL`、1.1.1.1 撤流与 Dyn 放大 | 公开复盘、外部多点拨测 |
| 第 6 章 | 值班遇切流不收敛、解析超时或 `SERVFAIL`，前 15 分钟查什么？ | 12 项量化检查阈值、只读定界命令与分级止血动作 | `dig`、`delv`、`rndc`、`unbound-control` |

---

## 第 1 章 · DNS 调度层级与 TTL 残留算术：为什么 60 秒切流一小时后仍有尾巴

用 DNS 做全球流量调度（GSLB / GeoDNS / 加权分流），本质上是用一份「只读过期租约」去指挥全球数以十万计互不隶属的递归解析器。与 BGP 撤路由（[EDGE-01](./01-anycast-bgp-edge-ingress.md)）不同，DNS 协议没有从权威服务器向递归缓存主动推送作废（Push Invalidation）的机制[[1]](https://datatracker.ietf.org/doc/html/rfc1034)。权威改完 A/AAAA 或 CNAME 记录，只意味着此后新来回源查权威的递归器会拿到新地址。

### 1.1 权威调度与多级递归缓存：为什么权威 DNS 没有推送撤回能力

一次全球业务域名解析，从终端发起到建立传输连接至少穿越四层各自持有独立缓存的实体：

1. **应用与浏览器内置缓存**：浏览器及移动端网络库在进程内维护独立 DNS 缓存；即便底层缓存过期，存量 HTTP/2、HTTP/3 与 WebSocket 长连接池仍会继续复用旧 POP IP，直到空闲超时或服务端下发 `GOAWAY`。
2. **操作系统 Stub 与本地转发器**：Linux `systemd-resolved`、macOS `mDNSResponder`、Windows DNS Client 以及家庭路由器（`dnsmasq`）和企业私有网络转发器均保留本地缓存，部分网关转发时会重置下行 TTL。
3. **运营商递归与公共递归集群**：ISP 城域递归池与 `8.8.8.8`、`1.1.1.1` 等 Anycast 公共递归按机房和主机分片持有数百至数千份独立缓存，切流瞬间各分片倒计时相位彼此独立。
4. **权威 DNS 调度面（GSLB）**：依据查询源 IP（或 ECS 前缀）、健康探测状态与权重返回目标 IP，常见策略包括地理拓扑路由（GeoDNS）、延迟感知路由与加权轮询。

RFC 1034 与 RFC 1035 将 TTL 定义为 32 位有符号秒数，要求缓存方递减并在归零后淘汰[[1]](https://datatracker.ietf.org/doc/html/rfc1034)[[2]](https://datatracker.ietf.org/doc/html/rfc1035)。但协议缺少强制合规审计，权威发布的 TTL 在公网中更像建议缓存期而非全球同步硬倒计时[[12]](https://doi.org/10.1145/3355369.3355568)[[24]](https://blog.apnic.net/2019/09/27/how-to-choose-dns-ttl-values/)。

### 1.2 TTL 残留曲线与运营商 TTL 钳制（TTL Clamping）算术

把「TTL 设 60 s」等同于「切流 60 s 旧机房流量归零」会撞上两股叠加力量：稳态剩余寿命分布与运营商 TTL 钳制（TTL Clamping）。

设第 $`i`$ 类递归解析器（流量权重 $`w_i`$）按实际生效周期 $`T_{\text{eff},i}`$ 刷新热点记录。由更新理论检验悖论，在任意切换时刻 $`t = 0`$，该类递归缓存的剩余 TTL 在 $`[0, T_{\text{eff},i}]`$ 上均匀分布，因此经过 $`t`$ 秒后旧 POP 残余流量占比为：

$$R(t) = \sum_{i} w_i \cdot \max\left(0,\ 1 - \frac{t}{T_{\text{eff},i}}\right)$$

Moura 等人在 ACM IMC 2019 论文 *Cache Me If You Can* 及 APNIC 专栏中指出，大量递归解析器为压低上游查询负载设有数十秒以上的最小缓存下限，直接锁死了靠短 TTL 换敏捷度的上限[[12]](https://doi.org/10.1145/3355369.3355568)[[24]](https://blog.apnic.net/2019/09/27/how-to-choose-dns-ttl-values/)。开源递归器均原生提供该参数：Unbound 的 `cache-min-ttl` 默认为 `0`（文档警示设高尤其超 1 小时会导致缓存漂移）[[22]](https://unbound.docs.nlnetlabs.nl/en/latest/manpages/unbound.conf.html)；BIND 9 提供 `min-cache-ttl` 控制最小留存[[23]](https://bind9.readthedocs.io/en/latest/reference.html)。部分地区 ISP 与企业网关将 30–60 s 记录强行拉高到 300 s 或 3,600 s。

运行 `python3 calc/02.py` 算例 1，对比四组场景（权重与钳制档位为示意参数，权威目标 TTL 为 60 s）：理想无钳制（100% @ 60 s）、真实混合（70% @ 60 s、20% @ 300 s、10% @ 3,600 s）、重度钳制（50% @ 60 s、30% @ 600 s、20% @ 3,600 s）与忘记预降 TTL（仍以 3,600 s 缓存直接切换）：

| 切流场景 | $`t=30\text{ s}`$ | $`t=60\text{ s}`$ | $`t=120\text{ s}`$ | $`t=300\text{ s}`$ | $`t=600\text{ s}`$ | $`t=1{,}800\text{ s}`$ | 降至 10% | 降至 5% | 降至 1% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 理想无钳制（100% @ 60 s） | 50.00% | 0.00% | 0.00% | 0.00% | 0.00% | 0.00% | 54.0 s | 57.0 s | 59.4 s |
| 真实混合（70/20/10） | 62.92% | 25.83% | 21.67% | 9.17% | 8.33% | 5.00% | 288.0 s | 1,800.0 s | 3,240.0 s |
| 重度钳制（50/30/20） | 73.33% | 46.67% | 43.33% | 33.33% | 16.67% | 10.00% | 1,800.0 s | 2,700.0 s | 3,420.0 s |
| 忘记预降 TTL（3,600 s） | 99.17% | 98.33% | 96.67% | 91.67% | 83.33% | 50.00% | 3,240.0 s | 3,420.0 s | 3,564.0 s |

![TTL 钳制让 60s 切流在 1 分钟后仍残留 25.83% 流量](assets/02-dns-global-traffic-routing/fig-02.svg)

这组数据明确了三条排空铁规：

- **1 倍 TTL 处旧 POP 仍承受四分之一流量**：真实混合群切完 60 s 时，20% 轻度钳制群仍留 16.00%、10% 重度钳制群仍留 9.83%，合计 25.83%。若在 90 s 就停服或回收旧 IP，全球四分之一用户会遭遇连接拒绝。
- **排至 5% 与 1% 需要 30 倍至 54 倍权威 TTL**：真实混合群降至 10% 需 288.0 s，降至 5% 需 1,800.0 s（30.0 分钟），降至 1% 需 3,240.0 s（54.0 分钟）；叠加 HTTP/2 与 QUIC 存量连接后还需配合 `GOAWAY` 温和驱赶。
- **计划迁移先预降 TTL 再切目标值**：未预降的 3,600 s 记录在切换 60 s 后仍留 98.33%（30 分钟后留 50.00%）。计划切流提前至少 `1.5 × 旧 TTL` 降为 60 s，旧 POP 保留可服务或反代转发窗口至实测 RPS 低于基线 1%。

```bash
# 直查权威与本地 ISP 递归对比剩余 TTL，验证是否存在 TTL 钳制
dig @ns1.example-dns.net api.example.com A +noall +answer +ttlid
dig @<local_isp_resolver> api.example.com A +noall +answer +ttlid
# 若权威返回 60 而本地递归返回 295，即可确证该递归启用了 300 s 级最小 TTL 钳制
```

### 1.3 权威 DNS QPS 放大与成本预算：把 TTL 压到 10 秒的隐性代价

将全站 TTL 压到 10 s 甚至 1 s 换取快切流，会在权威负载、终端延迟与抗 DDoS 缓冲三方面付出高昂代价。对泊松到达率 $`\lambda`$、TTL 为 $`T`$ 秒的单个递归缓存槽位，精确平均更新周期为 $`T + 1/\lambda`$，贡献的稳态权威 QPS 为：

$$q(T, \lambda) = \frac{1}{T + 1/\lambda} = \frac{\lambda}{1 + \lambda T}$$

代入 `python3 calc/02.py` 算例 2 的三层槽位模型（3,000,000 个活跃 `(递归分片, 域名)` 槽位：热点 300,000 槽 $`\lambda = 20.0`$、温点 900,000 槽 $`\lambda = 0.50`$、冷点 1,800,000 槽 $`\lambda = 0.02`$，示意参数），同时对照锚定 SIGCOMM 2015 实测特征[[13]](https://doi.org/10.1145/2785956.2787500)的「ECS 8× 拆分」，并按 USD 0.40/百万次查询（示意单价）折算 30 天月度账单：

| 权威 TTL | 标准权威 QPS | 相对 300 s 倍率 | 标准月查询量 | 标准月度账单（示意） | ECS 8× 权威 QPS | 同 TTL 下 ECS 放大比 | ECS 8× 月度账单（示意） |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 3,600 s | 826.3 | 0.09× | 2.14 B | USD 857 | 6,257.7 | 7.57× | USD 6,488 |
| 300 s（基准） | 9,122.8 | 1.00× | 23.65 B | USD 9,459 | 51,345.6 | 5.63× | USD 53,235 |
| 60 s | 35,875.6 | 3.93× | 92.99 B | USD 37,196 | 165,776.3 | 4.62× | USD 171,877 |
| 30 s | 60,608.4 | 6.64× | 157.10 B | USD 62,839 | 268,957.5 | 4.44× | USD 278,855 |
| 10 s | 134,850.7 | 14.78× | 349.53 B | USD 139,813 | 542,814.3 | 4.03× | USD 562,790 |
| 1 s | 621,008.4 | 68.07× | 1,609.65 B | USD 643,862 | 2,173,725.4 | 3.50× | USD 2,253,718 |

![TTL 缩至 10s 让权威 QPS 放大 14.78 倍](assets/02-dns-global-traffic-routing/fig-03.svg)

结果清晰划定了 TTL 分层预算线：300 s 压到 60 s 时标准 QPS 增至 35,875.6（3.93×，低于 50,000 QPS 预算线），仍在可承受范围；压到 10 s 则跃升至 134,850.7 QPS（14.78×），叠加 ECS 8× 后达 542,814.3 QPS、月账单 USD 562,790，而 1 s 下更是冲上 2,173,725.4 QPS。过短 TTL 还会同步恶化解析耗时并削薄抗洪护盾——乌拉圭顶级域 `.uy` 将 NS TTL 从 5 分钟调至 1 天后，中位延迟从 28 ms 降至 8 ms，P75 从 183 ms 降至 21 ms[[24]](https://blog.apnic.net/2019/09/27/how-to-choose-dns-ttl-values/)。工程上将 NS 与胶水记录保持在 3,600 s–86,400 s，动态调度记录取 60 s–300 s，秒级故障收敛交由下层 Anycast BGP（[EDGE-01](./01-anycast-bgp-edge-ingress.md)）承担。

---

## 第 2 章 · EDNS0 ECS 偏差与 DoH/DoT 影响：隐私加密怎样改写全球流量版图

传统 GeoDNS 隐含一个前提：向权威发查询的递归 IP 与终端真实 IP 同城同网。随着 `8.8.8.8`、`1.1.1.1`、浏览器 DoH 与隐私中继接管四成以上解析流量，这一前提已被打破。

### 2.1 EDNS0 Client Subnet（RFC 7871）原理与权威交互红线

当用户经远端公共枢纽解析域名时，权威按枢纽出口 IP 做地理映射会把用户导向外地 POP。RFC 7871 定义的 EDNS0 Client Subnet（Option Code 8）允许递归器在 EDNS0 OPT 段携带截断后的客户端网段，包含 `FAMILY`（IPv4/IPv6）、`SOURCE PREFIX-LENGTH`、`SCOPE PREFIX-LENGTH` 与前缀字节[[4]](https://datatracker.ietf.org/doc/html/rfc7871)。为兼顾隐私，RFC 7871 建议中间递归器将 IPv4 截断至 `/24`（24 bits）、IPv6 截断至 `/56`（56 bits）[[4]](https://datatracker.ietf.org/doc/html/rfc7871)。

Chen 等人在 ACM SIGCOMM 2015 基于 Akamai 生产数据的实测证明，启用基于 ECS 的端用户映射使公共 DNS 用户的地理映射距离缩短 8 倍、RTT 与下载时间减半（2× 改善）、首字节时间提升 30%，代价是权威 DNS 查询量放大 8 倍[[13]](https://doi.org/10.1145/2785956.2787500)。

两大公共递归阵营对 ECS 的策略泾渭分明，权威侧对接需守住两道红线：

- **Google Public DNS 按 IP 自动探测与 IPv6 红线**：Google 按权威服务器 IP 地址自动探测 ECS 支持，同一权威 IP 托管的全部 Zone 均需对 ECS 查询回填匹配的 `FAMILY`、地址与 `SOURCE PREFIX-LENGTH`（非 ECS 域可回 `/0` 作用域）；IPv4-only 权威收到 IPv6 客户端 ECS 查询时漏回合法 IPv6 作用域，是触发 Google 停发 ECS 的首要原因[[21]](https://developers.google.com/speed/public-dns/docs/ecs)。
- **Cloudflare `1.1.1.1` 的无 ECS 隐私策略**：Cloudflare 官方 FAQ 明确 `1.1.1.1` 默认不发送 ECS 头，唯一例外仅限 Akamai 调试域 `whoami.ds.akahelp.net`，绝不向 `akamaihd.net` 等生产域发送 ECS[[20]](https://developers.cloudflare.com/1.1.1.1/faq/)。

```bash
# 同时验证权威对 IPv4 /24 与 IPv6 /56 ECS 查询的回包与 SCOPE 聚合
dig @ns1.example-dns.net cdn.example.com A +subnet=198.51.100.0/24 +noall +comments +answer
dig @ns1.example-dns.net cdn.example.com A +subnet=2001:db8:abcd::/56 +noall +comments +answer
# 理想回包示例：; CLIENT-SUBNET: 198.51.100.0/24/20（来源 /24，权威收敛作用域至 /20）
```

### 2.2 ECS 掩码粒度权衡：跨区错配率、缓存碎片化与作用域聚合算术

若权威把所有 `/24` 查询的 `SCOPE PREFIX-LENGTH` 原样回成 `/24`，递归器按 `(域名, 类型, 作用域)` 建键会引发剧烈缓存分裂。用 `python3 calc/02.py` 算例 3 建模（示意拓扑）：全球 16 座 POP，60% 流量走本地 ISP 递归（零错配），40% 走 4 座大区公共枢纽（每枢纽管 4 座 POP、覆盖 16 个 `/16` 即 4,096 个 `/24`），跨区错配惩罚 42.0 ms，TTL 60 s。单枢纽到达率 $`\lambda_{\text{hub}}`$ 切分为 $`K`$ 个分区（$`\lambda_p = \lambda_{\text{hub}}/K`$）时，递归缓存命中率与回源权威 QPS 为：

$$\text{CHR}(K) = \frac{\lambda_p T}{1 + \lambda_p T}, \qquad Q_{\text{up}}(K) = \lambda_{\text{hub}} \cdot \big(1 - \text{CHR}(K)\big)$$

![无 ECS 的公共 DoH 经枢纽出口令权威误判用户位置](assets/02-dns-global-traffic-routing/fig-04.svg)

| ECS 策略与作用域 | 枢纽缓存槽位 $`K`$ | 全局跨区错配率 | 全局均值 RTT 惩罚 | 热点 CHR（500 qps） | 热点回源 QPS（相对 `/0`） | 温点 CHR（20 qps） | 温点回源 QPS（相对 `/0`） |
|---|---:|---:|---:|---:|---:|---:|---:|
| 无 ECS（`/0`） | 1 | 30.00% | +12.60 ms | 100.00% | 0.017（1.0×） | 99.92% | 0.017（1.0×） |
| ECS `/16` 聚合 | 16 | 3.00% | +1.26 ms | 99.95% | 0.267（16.0×） | 98.68% | 0.263（15.8×） |
| ECS `/20` 作用域聚合 | 256 | 0.80% | +0.34 ms | 99.15% | 4.231（253.8×） | 82.42% | 3.516（211.2×） |
| 裸 ECS `/24`（无合并） | 4,096 | 0.10% | +0.04 ms | 87.99% | 60.066（3,604.1×） | 22.66% | 15.468（928.9×） |

![ECS /20 作用域兼顾 0.80% 错配与 99.15% 热点命中](assets/02-dns-global-traffic-routing/fig-05.svg)

表中的对比揭示了两个明确边界：无 ECS（`/0`）使 3/4 的公共枢纽流量跨城绕行，形成 30.00% 全局错配与 +12.60 ms RTT 惩罚；裸 `/24` 虽把错配压至 0.10%，却把 500 qps 热点回源放大 3,604.1×，更让 20 qps 温点 CHR 跌至 22.66%（928.9× 放大）。依据 RFC 7871 第 7.2.1 节（权威可返回更短的 `SCOPE PREFIX-LENGTH` 以覆盖更宽网段；第 11.1 节亦建议 ISP 递归在同区域内将源前缀截断至 `/20`），权威在前缀树中将同 POP 连续网段聚合为 `/20` 作用域返回，仅用 256 槽位即可将错配压至 0.80%（+0.34 ms），同时保住 99.15% 热点 CHR 与 82.42% 温点 CHR，碎片削减 16 倍[[4]](https://datatracker.ietf.org/doc/html/rfc7871)。前缀树编译时还需杜绝重叠作用域（例如 `198.0.0.0/8` 与其内 `198.51.0.0/16` 返回不同答案），防止先入缓存的大段吞并子网命中[[21]](https://developers.google.com/speed/public-dns/docs/ecs)。

### 2.3 DoT、DoH 与隐私中继对边缘调度的重构

DNS 传输加密沿两条路线铺开：RFC 7858 定义的 DoT 监听独立 TCP 853 端口，便于企业按端口策略审计与管控[[5]](https://datatracker.ietf.org/doc/html/rfc7858)；RFC 8484 定义的 DoH 使用 `application/dns-message` 复用 HTTPS 443 端口，与普通网页流量混传以阻止在途设备干扰[[6]](https://datatracker.ietf.org/doc/html/rfc8484)。

Hounsel 等人在 WWW 2020 的五点跨洲实测显示：DoT 与 DoH 单次查询耗时虽高于传统 Do53，但在丢包 4G 网络中往往带来更短的完整页面加载时间（TCP 重传快于 UDP 超时）；而在高丢包、低带宽的劣化 3G 弱网下，Do53 的加载速度与成功率均高于 DoH[[14]](https://doi.org/10.1145/3366423.3380139)。

![DoH 抗路径劫持最强，但最易绕过 ISP 解析与 ECS](assets/02-dns-global-traffic-routing/fig-06.svg)

DoH 与双跳隐私中继的普及迫使全球调度调整架构：一是浏览器绕过本地 DHCP 解析器会同时穿透 ISP 钳制与企业私有网络 Split-Horizon 分流；二是无 ECS 公共 DoH 持续拉低 ECS 覆盖率天花板。稳健解法是让 GeoDNS 退守「按大洲/国家分配区域 Anycast 前缀」（[EDGE-01](./01-anycast-bgp-edge-ingress.md)），由真正可见终端源 IP 的 BGP 与传输层完成城市级就近落地，大流量媒体则结合应用层 Manifest/302 补齐精度（[EDGE-12](./12-streaming-media-edge-delivery.md)）。

---

## 第 3 章 · 负缓存污染、DNSSEC 校验陷阱与 Serve-Stale 韧性防线

权威 DNS 改错 2 分钟即回滚，用户侧却持续报错一小时甚至一天——真正锁死业务的往往不是发布延迟，而是递归器严格按规范执行的负缓存（Negative Caching）与 DNSSEC 验签失败。

### 3.1 负缓存算术：SOA MINIMUM、SERVFAIL 上限与短正 TTL 的反杀效应

SOA 记录末尾四个计时字段中，`REFRESH`/`RETRY`/`EXPIRE` 仅用于主从区同步，唯有 `MINIMUM` 被 RFC 2308 定义为负缓存基准：当权威返回 `NXDOMAIN` 或 `NODATA` 时，递归缓存时长取 SOA 自身 TTL 与 `MINIMUM` 的较小值，并受限于递归本地上限[[3]](https://datatracker.ietf.org/doc/html/rfc2308)：

$$T_{\text{neg}} = \min\big(\text{SOA.TTL},\ \text{SOA.MINIMUM},\ T_{\text{resolver\_max\_ncache}}\big)$$

主流递归软件均设有上限兜底：BIND 9 的 `max-ncache-ttl` 默认 10,800 s（3 小时，最高截断至 7 天）[[23]](https://bind9.readthedocs.io/en/latest/reference.html)；Unbound 的 `cache-max-negative-ttl` 默认 3,600 s（1 小时），且未单独配置 `cache-min-negative-ttl` 时 `cache-min-ttl` 会连带拉长负缓存[[22]](https://unbound.docs.nlnetlabs.nl/en/latest/manpages/unbound.conf.html)。对于权威超时、配置损坏或验签失败触发的 `SERVFAIL`/`REFUSED`，RFC 9520 明确缓存上限不得超过 5 分钟（300 s）[[10]](https://datatracker.ietf.org/doc/html/rfc9520)。

当权威出现仅 $`T_{\text{blip}} = 120\text{ s}`$（2 分钟）的短暂错误时，稳态下正记录 TTL 为 $`T_{\text{pos}}`$ 的全网递归受污染比例为 $`f_{\text{poison}} = \min(1, T_{\text{blip}}/T_{\text{pos}})`$，最坏总故障窗口为 $`T_{\text{total}} = T_{\text{blip}} + T_{\text{neg}}`$。运行 `python3 calc/02.py` 算例 4 精确积分七类配置的全网影响：

| 故障与负缓存配置（权威抖动 $`T_{\text{blip}} = 120\text{ s}`$） | 峰值受污染递归占比 | 总故障窗口 | 窗口放大倍率 | 全网等效全停时长 |
|---|---:|---:|---:|---:|
| `NXDOMAIN/NODATA`（`SOA=3600s`，正 TTL `60s`） | 100.0% | 3,720 s（62 min） | 31.00× | 3,600.0 s（60.0 min） |
| `NXDOMAIN/NODATA`（`SOA=3600s`，正 TTL `300s`） | 40.0% | 3,720 s（62 min） | 31.00× | 1,440.0 s（24.0 min） |
| `NXDOMAIN/NODATA`（`SOA=900s`，正 TTL `60s`） | 100.0% | 1,020 s（17 min） | 8.50× | 900.0 s（15.0 min） |
| `SERVFAIL` 负缓存上限（RFC 9520 `300s`，正 TTL `60s`） | 100.0% | 420 s（7 min） | 3.50× | 300.0 s（5.0 min） |
| 收敛 SOA 负缓存（`SOA=60s`，正 TTL `300s`） | 40.0% | 180 s（3 min） | 1.50× | 36.0 s（0.6 min） |
| DNSSEC 误撤 DS 缓存（`.com` DS TTL `86400s`，正 TTL `60s`） | 100.0% | 86,520 s（24.03 h） | 721.00× | 86,400.0 s（24.0 h） |
| 启用 RFC 8767 Serve-Stale（权威超时兜底） | 0.0% | 120 s（2 min） | 1.00× | 0.0 s |

![2 分钟权威抖动经 SOA 负缓存可放大至 62 分钟](assets/02-dns-global-traffic-routing/fig-07.svg)

表格呈现了两项关键工程判断：在 `SOA MINIMUM = 3,600 s` 默认模板下，把正 TTL 从 300 s 压到 60 s 会让 2 分钟抖动的受污染递归从 40.0% 涨至 100.0%，全网等效停服从 1,440.0 s 扩至 3,600.0 s（放大 2.5 倍）；反之，把 `SOA MINIMUM` 与 SOA TTL 收敛至 60 s（配正 TTL 300 s），同等抖动的总故障窗口压回 180 s（1.50×），全网等效停服降至 36.0 s，直接压缩 100 倍且几乎不增加正常查询成本。

### 3.2 DNSSEC 校验链、激进 NSEC（RFC 8198）与回滚自锁边界

DNSSEC 经由根区 → 顶级域 `DS` → 权威 `DNSKEY`/`RRSIG` 建立签名链（密钥轮换与托管见 [SRE-Security SEC-03](https://zyaochen.github.io/sre-security/03-pki-ca-revocation/) 与 [SEC-04](https://zyaochen.github.io/sre-security/04-cert-rotation-outages/)），在调度可用性上带来三类硬边界：

1. **报文膨胀与分片风险**：附带签名后报文常超传统 512 字节 UDP 限制[[2]](https://datatracker.ietf.org/doc/html/rfc1035)甚至 1,232 字节路径 MTU，优先选用 ECDSA P-256（算法 13）并确保权威放行 TCP 53 回退。
2. **激进 NSEC（RFC 8198）的联动放大**：RFC 8198 允许校验递归利用缓存的 `NSEC`/`NSEC3` 区间在本地合成 `NXDOMAIN` 与 `NODATA`[[11]](https://datatracker.ietf.org/doc/html/rfc8198)。若权威对通配符记录生成残缺 `NSEC` 位图，同时做类型推导的公共递归（如 `8.8.8.8`）会连带跳过 `A` 记录查询，造成整片区域缓存中毒[[18]](https://slack.engineering/what-happened-during-slacks-dnssec-rollout/)。
3. **DNSSEC 回滚顺序死锁**：`.com` 的 `DS` 记录缓存 TTL 长达 86,400 s（24 小时）。应急撤回时若在注册商删除 `DS` 后未等满父区 DS TTL 老化就提前关闭权威签名，所有持旧 `DS` 的校验递归会对无签名应答返回 `SERVFAIL` 长达 24 小时（即算例 4 中的 86,520 s、721.00× 锁死）[[18]](https://slack.engineering/what-happened-during-slacks-dnssec-rollout/)。安全撤回严格遵循「先删父区 DS → 等满 DS TTL 加余量并拨测确认全网转入 Insecure → 最后关区签名」。

### 3.3 RFC 8767 Serve-Stale 与 RFC 8914 EDE：把权威不可达从白屏变成降级

面对上游权威遭遇 DDoS 或网络失联，RFC 8767（Serve-Stale）允许递归解析器在刷新超时后继续返回不久前验证有效的过期缓存[[7]](https://datatracker.ietf.org/doc/html/rfc8767)。RFC 8767 给出三项推荐值：客户端回退超时 1.8 s（略低于常见 2 s 重传线）、返回下游的过期 TTL 30 s、过期缓存最大留存 1 至 3 天[[7]](https://datatracker.ietf.org/doc/html/rfc8767)。Unbound 与 BIND 9 默认均关闭该特性，生产自建递归可按以下官方参数启用[[22]](https://unbound.docs.nlnetlabs.nl/en/latest/manpages/unbound.conf.html)[[23]](https://bind9.readthedocs.io/en/latest/reference.html)：

```text
# Unbound (unbound.conf): Unbound 1.23.0+ 默认先尝试解析再超时回退（RFC 8767）
server:
    serve-expired: yes
    serve-expired-ttl: 86400
    serve-expired-reply-ttl: 30
    serve-expired-client-timeout: 1800

# BIND 9 (named.conf options): 故障现场支持 `rndc serve-stale on` 零重启热开启
options {
    stale-cache-enable yes;
    stale-answer-enable yes;
    max-stale-ttl 1d;
    stale-answer-ttl 30s;
    stale-answer-client-timeout 1800;
};
```

注意 Serve-Stale 仅在权威不可达或超时时触发，不掩盖权威明确返回的带 `AA` 标志 `NXDOMAIN` 或签名损坏[[7]](https://datatracker.ietf.org/doc/html/rfc8767)。排障定界则依靠 RFC 8914 扩展错误码（EDE）[[8]](https://datatracker.ietf.org/doc/html/rfc8914)：`EDE 3 (Stale Answer)` 表明递归正在用过期缓存兜底失联权威；`EDE 6 (DNSSEC Bogus)`、`EDE 7 (Signature Expired)` 与 `EDE 9 (DNSKEY Missing)` 直接把根因锁定到签名发布链。

```bash
dig @8.8.8.8 www.example.com A +dnssec +edns=0 +multi
# 核查 OPT PSEUDOSECTION：
# ; EDE: 6 (DNSSEC Bogus): (validation failure <www.example.com. A>: no keys have a DS)
# ; EDE: 3 (Stale Answer)
```

---

## 第 4 章 · CNAME 委托链、NS 循环与现代协议演进（RFC 9460 SVCB/HTTPS）

业务依次叠加自建 GSLB、云 WAF 与多商 CDN 后，域名极易演变成跨三到六家外部域名的串行 CNAME 链，在冷缓存 P99 延迟与第三方可用性两个维度形成隐蔽乘法损耗。

### 4.1 CNAME 链深度对首包 P99 的悬崖放大与可用性衰减

递归器拿到上一跳 CNAME 之前无法并行查询下一跳；链上任一跳发生单次 UDP 丢包（触发 1,000 ms 重传），整次解析耗时立刻抬高 1 秒。通过精确离散卷积（`python3 calc/02.py` 算例 5）计算跨区深度 $`d`$ 的冷缓存耗时 $`S_d = \sum_{k=1}^d L_k`$。设定单跳冷查询分布（示意参数）：85.0% 本地 Anycast 权威命中 20 ms、14.5% 跨区追踪 80 ms、0.5% UDP 超时重传 1,000 ms（均值 33.6 ms），各外部区月度可用性 $`A_{\text{zone}} = 99.95\%`$（串联 $`A_{\text{chain}} = A_{\text{zone}}^d`$）：

| CNAME 跨区深度 $`d`$ | 平均耗时 | P50 耗时 | P95 耗时 | P99 耗时 | P99.9 耗时 | 至少 1 次超时概率 | 串联可用性（单区 99.95%） | 月度等效中断 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| $`d = 1`$（直连/扁平化） | 33.6 ms | 20 ms | 80 ms | 80 ms | 1,000 ms | 0.50% | 99.9500% | 21.60 min |
| $`d = 2`$（GSLB + CDN） | 67.2 ms | 40 ms | 100 ms | 160 ms | 1,080 ms | 1.00% | 99.9000% | 43.19 min |
| $`d = 3`$（GSLB + WAF + CDN） | 100.8 ms | 60 ms | 180 ms | 1,040 ms | 1,100 ms | 1.49% | 99.8501% | 64.77 min |
| $`d = 4`$（再加 1 层子域） | 134.4 ms | 80 ms | 200 ms | 1,060 ms | 1,180 ms | 1.99% | 99.8001% | 86.34 min |
| $`d = 6`$（多层转包链） | 201.6 ms | 180 ms | 300 ms | 1,160 ms | 1,280 ms | 2.96% | 99.7004% | 129.44 min |

![CNAME 超过 2 跳令冷缓存 P99 从 160ms 跃至 1040ms](assets/02-dns-global-traffic-routing/fig-08.svg)

卷积结果标出了一条陡峭的 2 跳红线：1–2 跳时累计超时率尚未跨过 1%（0.50% 与 0.9975%），P99 维持在 80–160 ms；增至第 3 跳后累计超时率达 1.49%，P99 瞬间跃至 1,040 ms（单跳放大 6.5 倍）。在可用性维度，Kashaf 等人在 ACM IMC 2020 审计 Alexa 头部十万网站，发现 89% 站点关键依赖第三方 DNS/CDN/CA，头部三家各牵动 50%–70% 站点，间接依赖会把单一厂商故障面放大达 25 倍[[15]](https://doi.org/10.1145/3419394.3423664)；表中 4 跳串联即让月度可用性从 99.9500% 跌至 99.8001%（中断预算扩增 4 倍至 86.34 分钟）。

### 4.2 裸域 CNAME 冲突、委托循环与胶水记录（Glue Record）失步

委托层还存在四类易发全局 `SERVFAIL` 的结构隐患：

- **裸域（Zone Apex）禁止共存 CNAME**：RFC 1034 规定 CNAME 节点不得共存 `SOA`/`NS`/`DNSKEY` 等记录[[1]](https://datatracker.ietf.org/doc/html/rfc1034)；Slack 2021 年 9 月 8 日灰度即因 VPN 递归在 DNSSEC 下按 RFC 2181 拒绝子区顶点 CNAME 而受阻[[18]](https://slack.engineering/what-happened-during-slacks-dnssec-rollout/)。
- **NS 委托循环与别名循环**：自动化迁移误写形成的循环指向会被递归器中断并返回 `SERVFAIL`，且被 RFC 9520 纳入最长 5 分钟失败负缓存[[10]](https://datatracker.ietf.org/doc/html/rfc9520)。
- **父子区 NS 与胶水记录失步**：更换带内 NS 时若只改子区未同步更新注册商父区胶水记录，会制造跛脚委托（Lame Delegation），令交替期半数递归超时。
- **双商权威 DNS（Active-Active NS）语义分裂**：挂接两家独立权威商可消除单商单点，但动态 GeoDNS 与 ALIAS 规则无法经 AXFR 同步，需由上层统一配置编译器同步下发；开启多商双签（Multi-Signer DNSSEC）还需双方互导 ZSK 公钥并协同轮换。

```bash
# 从根区迭代核查父子 NS 一致性、胶水记录与跨区 CNAME 深度（控制 <= 2 跳）
dig +trace +nodnssec www.example.com A
```

### 4.3 CNAME 扁平化与 RFC 9460 SVCB/HTTPS 记录：把多跳解析压回单往返

将深度压回 $`d = 1`$ 且解决裸域别名的两条现代路径互为补充：

1. **权威侧 CNAME 扁平化（ALIAS/ANAME）**：权威在后台代追 CNAME 末端并直接返回 `A`/`AAAA`，将客户端视角压回 1 跳。需确认权威商支持 ECS-aware Flattening，避免权威按自身机房 IP 缓存结果导致全球用户错配。
2. **RFC 9460 SVCB/HTTPS 记录（Type 64/65）**：2023 年定稿的标准以 `AliasMode`（`SvcPriority = 0`）合法实现裸域别名，以 `ServiceMode`（`SvcPriority >= 1`）在单次查询内同步交付 `alpn="h3,h2"`、`port` 与 `ipv4hint`/`ipv6hint` 地址提示（并预留 `ech` 参数槽位供 ECH 规范使用），省去首次走 HTTP/2 再读 `Alt-Svc` 升级 QUIC 的额外往返[[9]](https://datatracker.ietf.org/doc/html/rfc9460)。变更 `A`/`AAAA` 切流时需在同一事务同步更新 `ipv4hint`/`ipv6hint`，避免浏览器读到残留旧 POP 地址。

```bash
dig +short cloudflare.com HTTPS
# 1 . alpn="h3,h2" ipv4hint=104.16.132.229,104.16.133.229 ipv6hint=2606:4700::6810:84e5,2606:4700::6810:85e5
```

---

## 第 5 章 · 典型故障与公开事故：缓存放大、委托雪崩与权威单点

过去十年四起代表性 DNS 专属公开事故，分别精准命中了激进负缓存与 DS 撤签锁死、权威无指令 `SERVFAIL`、公共递归前缀误撤以及单商权威 DDoS 叠加 CNAME 间接放大四道防线。（2021-10-04 Facebook 骨干断连触发 BGP/DNS 撤回见 [EDGE-01](./01-anycast-bgp-edge-ingress.md) 第 5.3 节，本篇不重复。）

### 5.1 【公开事故】Slack DNSSEC 灰度与 24 小时负缓存自锁（2021-09-30）

2021 年 9 月 30 日，Slack 为满足合规给 `slack.com` 开启 DNSSEC 时遭遇持续 24 小时中断，影响不到 1% 的在线用户[[18]](https://slack.engineering/what-happened-during-slacks-dnssec-rollout/)。Slack 官方工程博客（2021-11-29）披露了完整因果链[[18]](https://slack.engineering/what-happened-during-slacks-dnssec-rollout/)：

- **通配符 NSEC 缺陷撞上 RFC 8198 激进负缓存**：`slack.com` 托管于 Amazon Route 53（部分子区委托 NS1），与此前已顺利开启 DNSSEC 的其他域名不同，它包含 `*.slack.com` 通配符记录。发布 `DS` 后，客户端向通配符查不存在的 `AAAA` 记录时，Route 53 返回了有缺陷的 `NSEC` 响应；支持激进 NSEC（RFC 8198）并做类型推导的递归器（如 Google `8.8.8.8`）缓存后直接合成 `NODATA` 并跳过 `A` 记录回退，导致 `app.slack.com` 无法解析（未按同方式推导的 `1.1.1.1` 未中招）[[18]](https://slack.engineering/what-happened-during-slacks-dnssec-rollout/)。
- **过早关闭签名触发 24 小时 DS 死锁**：止血时 Slack 先在注册商撤除 `DS`，见报错未消又关闭了 Route 53 与 NS1 的区签名。由于 `.com` 的 `DS` 记录带有 24 小时 TTL，持旧 `DS` 的校验递归收到无签名响应后全面升级为 `SERVFAIL`，且托管 ZSK 已随关闭被删除无法立即重签，最终只能手工协调各大 ISP 与公共解析商清缓存并等待 24 小时自然过期[[18]](https://slack.engineering/what-happened-during-slacks-dnssec-rollout/)。

![误撤 DNSSEC 签名叠加密钥缓存触发 24 小时 SERVFAIL](assets/02-dns-global-traffic-routing/fig-09.svg)

该案确立了两条 DNSSEC 运维护栏：灰度前在含通配符与双栈记录的预发域经 RFC 8198 递归全检；回滚时删父区 `DS` 后未等满 DS TTL 绝不关签名。此外，Slack 将端侧遥测上报独立在 `slackb.com` 域名下，使主域受损期间仍保持完整可观测性。

### 5.2 【公开事故】Akamai akamaiedge.net 映射退化引发全球 SERVFAIL（2021-07-22）

2021 年 7 月 22 日，Akamai 承载 Enhanced TLS 服务的 `akamaiedge.net` 权威解析发生全球 `SERVFAIL` 中断，直至 16:44 UTC 完成配置回滚恢复[[17]](https://blog.apnic.net/2021/07/27/opinion-why-is-this-unusual/)。原厂状态通告页面已归档，以下细节援引第三方 APNIC 专栏（2021-07-27）全文转载的 Akamai 7 月 24 日 07:35 UTC 根因报告[[17]](https://blog.apnic.net/2021/07/27/opinion-why-is-this-unusual/)：

- **异常配置触发降级盲区**：一次为新产品准备的例行负载均衡配置指令存在缺陷，映射组件安全机制拒绝坏配置后回退至极简 VIP-only 模式，而该模式不支持编号大于 6145 的 Enhanced TLS 槽位[[17]](https://blog.apnic.net/2021/07/27/opinion-why-is-this-unusual/)。
- **局部重试契约演化成全网 `SERVFAIL`**：缺失映射指令后，`akamaiedge.net` 权威按原设计返回 `SERVFAIL`（初衷是在局部故障时让递归重试备用权威，但全网同步缺失令递归无处可退）；分区发布告警既未自动阻断传播又误打至 Edge DNS，且 Enhanced TLS 中断波及内部工具访问进一步拉长了响应耗时[[17]](https://blog.apnic.net/2021/07/27/opinion-why-is-this-unusual/)。

教训直指两点：权威 DNS 在动态映射失联时需降级读取「最后已知健康快照」而非全网返 `SERVFAIL`；客户域名若单商 CNAME 绑死在单一 CDN 链上，唯有通过多 CDN 逃逸（[EDGE-03](./03-multi-cdn-orchestration.md)）才能隔离单商控制面共模故障。

### 5.3 【公开事故】Cloudflare 1.1.1.1 公共递归全球撤流与 DoH 逃逸对照（2025-07-14）

2025 年 7 月 14 日 21:52 UTC 至 22:54 UTC，Cloudflare `1.1.1.1` 公共递归发生历时 62 分钟的全球中断，波及 Gateway DNS[[19]](https://blog.cloudflare.com/cloudflare-1-1-1-1-incident-on-july-14-2025/)。Cloudflare 官方复盘（2025-07-15）还原了完整时间线[[19]](https://blog.cloudflare.com/cloudflare-1-1-1-1-incident-on-july-14-2025/)：

- **休眠 38 天的前缀错绑与单点刷新引爆**：2025 年 6 月 6 日准备预发 Data Localization Suite（DLS）拓扑时，遗留地址管理系统误将 `1.1.1.0/24`、`1.0.0.0/24` 及对应 IPv6 前缀纳入该未激活服务；7 月 14 日 21:48 UTC 向预发 DLS 新增一座离线测试机房触发全局刷新，令 `1.1.1.1` 宣告范围骤缩为单一离线点，21:52 UTC 起全球撤流（期间并顺带暴露了 Tata Communications India `AS4755` 对 `1.1.1.0/24` 的既存非因果旁路宣告）[[19]](https://blog.cloudflare.com/cloudflare-1-1-1-1-incident-on-july-14-2025/)。
- **回滚长尾与 DoH 独立拓扑对照**：22:20 UTC 回滚先恢复约 77% 流量（伴随显著客户端重试潮），其余约 23% 边缘机因已被自动卸载本地 IP 绑定需人工验证重配至 22:54 UTC 清零。值得注意的是，经域名 `cloudflare-dns.com` 访问的 DoH 用户基本未受影响，因为其解析落在物理隔离的独立 IP 地址池与路由拓扑上[[19]](https://blog.cloudflare.com/cloudflare-1-1-1-1-incident-on-july-14-2025/)。

该事故表明主机与客户端切忌硬编码单一公共递归 IP，而将核心入口与逃逸协议拆分到独立前缀拓扑可在控制面误操作时保留逃逸生路。

### 5.4 【公开事故】Dyn Managed DNS 遭 Mirai DDoS 与 CNAME 间接放大（2016-10-21）

2016 年 10 月 21 日，Dyn 托管权威 DNS 遭 Mirai 物联网僵尸网络多波次 DDoS 攻击[[15]](https://doi.org/10.1145/3419394.3423664)。因 Dyn 2016 年原厂博客已下线，以下依据受间接波及方 Cloudflare 的官方边缘观测复盘（2016-10-27）还原间接依赖传导与长缓存的护盾效应[[16]](https://blog.cloudflare.com/how-the-dyn-outage-affected-cloudflare/)：

- **双波次冲击与 CNAME 间接传染**：第一波 11:10 UTC 起重创美东解析，第二波 15:50 UTC 至 17:00 UTC 扩至全球（第三波被迅速吸收）。即便 Cloudflare 自身未受攻击，凡是以 `CNAME` 指向托管在 Dyn 等第三方权威的源站域名的共同客户，在源站 DNS 缓存过期且无法命中边缘缓存后均会因无法解析源站 IP 而失联[[16]](https://blog.cloudflare.com/how-the-dyn-outage-affected-cloudflare/)，这类间接依赖也成为 Kashaf IMC 2020 实证研究的起点[[15]](https://doi.org/10.1145/3419394.3423664)。
- **长缓存 TTL 的生存期实证**：第二波峰值期间，Cloudflare 中国节点因应对本地链路波动配置了更长的源站 DNS 缓存 TTL，在 Dyn 全球不可达的情况下依靠未过期缓存安然渡过完整攻击窗口[[16]](https://blog.cloudflare.com/how-the-dyn-outage-affected-cloudflare/)，直接印证了合理 TTL、Serve-Stale 与双商权威的组合价值。

### 5.5 【示意】大型促销切流遭遇 TTL 钳制与高 SOA 负缓存叠加的复合雪崩

以下为按机制构造的示意场景，数字为算例（复算自 `python3 calc/02.py`）：

某跨境电商大促主域 `shop.example.com` 平日 TTL 设为 60 s、启用未聚合的裸 `/24` ECS、沿用默认 `SOA MINIMUM = 3,600 s`，并经 3 跳跨区 CNAME 指向主 CDN。大促开场第 10 分钟主 CDN 华东链路劣化，团队连续触发三段连锁雪崩：

1. **裸 `/24` 碎片叠加 3 跳悬崖**：裸 `/24` 将单枢纽缓存切为 4,096 槽位，20 qps 温点接口 CHR 跌至 22.66% 迫近权威限速；3 跳跨区 CNAME 在单跳 0.5% UDP 丢包下使冷缓存 P99 从 160 ms 跃至 1,040 ms。
2. **先删后建 120 s 空窗引爆 62 分钟负缓存**：紧急切换备 CDN 时脚本先删旧 CNAME 再建新记录，遇鉴权超时停摆 120 s。因正 TTL 仅 60 s，100.0% 递归器在 120 s 内撞上 `NXDOMAIN` 并按 `SOA = 3,600 s` 写入负缓存，令总故障窗口延展至 3,720 s（62 分钟，等效全停 60.0 分钟）。
3. **误判 60 s 切净提前缩容旧入口**：运营在切流 60 s 后即缩容旧 CDN 配额，而混合钳制模型下仍有 25.83% 流量打向旧节点（5 分钟后留 9.17%、30 分钟后留 5.00%），引发二次 502。

根治方案全数落回本篇四层防线：变更脚本改单事务原子替换；`SOA MINIMUM` 收敛至 60 s、常规正 TTL 定 300 s（调度域 60 s 且预留 30 分钟双活窗口）；权威 ECS 聚合返回 `/20` 作用域；扁平化加 RFC 9460 HTTPS 记录把跨区深度压至 ≤ 2 跳；自建递归全面启用 RFC 8767 Serve-Stale。

---

## 第 6 章 · Runbook：全球 DNS 调度异常与切流护栏的 12 项排障检查

遇全球区域解析失败、切流残余居高不下、权威 QPS 异常或 GeoDNS 跨区错配告警时，值班人员按以下 12 项清单在 15 分钟内完成定界与止血：

- [ ] **检查项 1 · 核验多视角解析与真实剩余 TTL**：向本地 ISP、`8.8.8.8`、`1.1.1.1`、`9.9.9.9` 及权威 NS 执行 `dig @<resolver> <domain> A +ttlid +noall +answer`；若递归返回剩余 TTL 大于权威发布值（如权威 60 s 而递归显示 280 s），判定存在 TTL 钳制，将旧 POP 双活保底窗口延长至 30–60 分钟。
- [ ] **检查项 2 · 校验预降 TTL 与双活排空水位**：迁移前用 `dig @<auth_ns> <domain> A +noall +answer +ttlid` 确认已提前 ≥ `1.5 × 旧 TTL` 完成预降；切换后持续观测旧 POP RPS 与存量连接，未跌破基线 1% 且未满 `python3 calc/02.py` 算例 1 评估的 30 分钟排空线前，保留旧 IP 监听、证书与转发能力。
- [ ] **检查项 3 · 审计权威 QPS 增幅与速率配额水位**：核查托管权威 QPS 与 `REFUSED`/限流计数，对照 `python3 calc/02.py` 算例 2 评估 TTL 与 ECS 负载；若 QPS 持续超配额 70% 或存在 10 s 以下超短 TTL，立即将非紧急静态域与 NS TTL 回调至 300 s–3,600 s 泄压。
- [ ] **检查项 4 · 拨测 EDNS0 ECS 双栈回显与作用域聚合**：执行 `dig @<auth_ns> <domain> A +subnet=203.0.113.0/24` 与 `+subnet=2001:db8::/56` 核对 `CLIENT-SUBNET`；若 IPv6 漏回 ECS、源前缀不匹配、存在重叠作用域或全量裸返 `/24`，立即修复 IPv6 处理并收敛作用域至 `/20` 或 `/16`。
- [ ] **检查项 5 · 量化 DoH 与无 ECS 公共递归跨区错配**：在 RUM 中对账客户端出口 ASN 与落地 POP 区域，配合 `dig @1.1.1.1 whoami.ds.akahelp.net TXT` 确认公共递归出口位置；若无 ECS 流量令单区错配率超 10% 或均值 RTT 抬升超 15 ms，切入区域 Anycast 前缀（[EDGE-01](./01-anycast-bgp-edge-ingress.md)）兜底就近接入。
- [ ] **检查项 6 · 核查 SOA 负缓存参数与公共递归定点刷新**：执行 `dig @<auth_ns> <zone> SOA +noall +answer +ttlid` 检查 `min(SOA.TTL, SOA.MINIMUM)`；若生产区大于 300 s 列入 P1 收敛至 60 s–300 s；若已发生误删污染，修复权威后立即通过 Google Public DNS 与 Cloudflare 1.1.1.1 缓存刷新入口定点清除。
- [ ] **检查项 7 · 核验 RFC 8914 扩展错误码（EDE）快速归因**：执行 `dig @8.8.8.8 <domain> A +dnssec +edns=0 +multi` 查 `OPT PSEUDOSECTION`；若现 `EDE 6/7/9` 直接转 DNSSEC 签名应急；若现 `EDE 3 (Stale Answer)` 说明权威失联但递归靠过期缓存续命，优先抢修权威可达性而非清缓存。
- [ ] **检查项 8 · 逐级校验 DNSSEC 签名链、通配符 NSEC 与回滚门禁**：跑 `delv @8.8.8.8 <domain> A +rtrace` 与 `dig +dnssec <nonexistent>.<wildcard_zone> AAAA`；若 `RRSIG` 剩余有效期不足 48 小时立即轮换；应急关闭 DNSSEC 按「撤父区 DS → 等满 DS TTL（如 `.com` 24 h）确认全网转 Insecure → 关区签名」顺序执行。
- [ ] **检查项 9 · 检查自建递归的 RFC 8767 Serve-Stale 配置**：在 Unbound 查 `unbound-control get_option serve-expired`（BIND 9 跑 `rndc serve-stale status` 同时核对 `stale-cache-enable` 与 `stale-answer-enable`）；未启用时配置 `serve-expired: yes`、`serve-expired-client-timeout: 1800`、`serve-expired-reply-ttl: 30` 与 `serve-expired-ttl: 86400`；在 BIND 9 已预先配置 `stale-cache-enable yes` 保留过期缓存的前提下，权威突发中断时可执行 `rndc serve-stale on` 热开启应答续命。
- [ ] **检查项 10 · 追踪 CNAME 深度、委托循环与父子胶水一致性**：执行 `dig +trace +nodnssec <domain> A` 打印完整委托链；若跨区 CNAME 超过 2 跳（冷缓存 P99 破 1,000 ms）、存在循环指向或父子 NS/胶水失步，立即实施 CNAME 扁平化并补齐父区胶水记录。
- [ ] **检查项 11 · 核验 RFC 9460 HTTPS/SVCB 与 `A`/`AAAA` 同步**：执行 `dig @<auth_ns> <domain> HTTPS +short` 检查 `alpn`、`ipv4hint`、`ipv6hint`；若边缘已下线 HTTP/3 却仍宣告 `h3` 或地址提示残留旧 POP IP，立即与 `A`/`AAAA` 同事务刷新。
- [ ] **检查项 12 · 核查权威商冗余度与带外变更通道独立性**：用 `dig +short <zone> NS` 核验核心业务区是否单商托管（防 Dyn/Akamai 类单商中断）；实测 DNS 控制台、API、遥测域与逃逸脚本不反向依赖故障生产域，存在自依赖时立即补建独立逃逸管理域与纯 IP 通道。

---

## 延伸阅读

- **本书相邻篇目**：
  - [EDGE-01｜全球接入与路由｜Anycast 与边缘接入：BGP 健康撤路由、ECMP 会话漂移与 POP 过载防线](./01-anycast-bgp-edge-ingress.md)：当无 ECS DoH 削弱 GeoDNS 精度时，区域 Anycast 如何从 IP 层承接就近接入与秒级撤流。
  - [EDGE-03｜全球接入与路由｜多 CDN 融合与实时切换：健康探测防震荡、权重收敛闭环与单商退化逃逸](./03-multi-cdn-orchestration.md)：在 TTL 残留算术基础上设计防震荡多商控制器与跨 CDN 阶梯逃逸。
  - [EDGE-04｜全球接入与路由｜边缘 TLS 卸载与 QUIC/HTTP/3：会话票据轮换、0-RTT 重放护栏与弱网传输退化](./04-edge-tls-quic-http3.md)：承接 RFC 9460 HTTPS 记录的 `alpn="h3"` 与 `ech` 引导。
  - [EDGE-12｜边缘计算与流量治理｜流媒体与大文件边缘分发：HLS/DASH 分片对齐、ABR 码率震荡与低延迟直播护源](./12-streaming-media-edge-delivery.md)：在纯 DNS 调度受限时借 Manifest 与 HTTP 302 补齐大流量精细调度。
  - [EDGE-17｜边缘可观测与经济性｜全球 RUM 与合成拨测体系：真机埋点偏差、地区样本加权、TTFB/LCP 归因与假绿盲区](./17-global-rum-synthetic-observability.md)：从端侧 Navigation Timing 与 NEL 精确拆解 DNS 阶段 P99 贡献。
  - [EDGE-20｜边缘可观测与经济性｜全球边缘混沌演练与整网逃逸：单 POP 黑洞、源站断连、多商切流与全冷缓存恢复](./20-edge-chaos-pop-evacuation-drill.md)：在生产护栏下实测自家用户的真实 TTL 钳制衰减曲线与双商逃逸 RTO。
- **兄弟书稿对照**：
  - [SRE-Network NET-04｜UDP、QUIC、DNS 与 TLS](https://zyaochen.github.io/sre-network/04-udp-quic-dns-tls/) 与 [NET-11｜互联网边界与全局调度](https://zyaochen.github.io/sre-network/11-internet-bgp-anycast/)：DNS 报文线格式、UDP 512/1232 字节分片与全球 GSLB/Anycast 分工底座。
  - [SRE-Security SEC-03｜PKI、CA 与证书吊销](https://zyaochen.github.io/sre-security/03-pki-ca-revocation/) 与 [SEC-04｜证书轮换事故](https://zyaochen.github.io/sre-security/04-cert-rotation-outages/)：深入密码学信任链与密钥轮换治理。
  - [SRE-Control CTL-20｜全局切流控制论闭环](https://zyaochen.github.io/sre-control/20-global-traffic-shift-control/)：从延迟反馈控制论角度剖析 TTL 滞后对自动切流稳定性的约束。

---

## 参考文献

[1] P. Mockapetris. Domain Names - Concepts and Facilities (RFC 1034, STD 13) (1987) [https://datatracker.ietf.org/doc/html/rfc1034](https://datatracker.ietf.org/doc/html/rfc1034)

[2] P. Mockapetris. Domain Names - Implementation and Specification (RFC 1035, STD 13) (1987) [https://datatracker.ietf.org/doc/html/rfc1035](https://datatracker.ietf.org/doc/html/rfc1035)

[3] M. Andrews. Negative Caching of DNS Queries (DNS NCACHE) (RFC 2308) (1998) [https://datatracker.ietf.org/doc/html/rfc2308](https://datatracker.ietf.org/doc/html/rfc2308)

[4] C. Contavalli, W. van der Gaast, D. Lawrence, W. Kumari. Client Subnet in DNS Queries (RFC 7871) (2016) [https://datatracker.ietf.org/doc/html/rfc7871](https://datatracker.ietf.org/doc/html/rfc7871)

[5] Z. Hu, L. Zhu, J. Heidemann, A. Mankin, D. Wessels, P. Hoffman. Specification for DNS over Transport Layer Security (TLS) (RFC 7858) (2016) [https://datatracker.ietf.org/doc/html/rfc7858](https://datatracker.ietf.org/doc/html/rfc7858)

[6] P. Hoffman, P. McManus. DNS Queries over HTTPS (DoH) (RFC 8484) (2018) [https://datatracker.ietf.org/doc/html/rfc8484](https://datatracker.ietf.org/doc/html/rfc8484)

[7] D. Lawrence, W. Kumari, P. Sood. Serving Stale Data to Improve DNS Resiliency (RFC 8767) (2020) [https://datatracker.ietf.org/doc/html/rfc8767](https://datatracker.ietf.org/doc/html/rfc8767)

[8] W. Kumari, E. Hunt, R. Arends, W. Hardaker, D. Lawrence. Extended DNS Errors (RFC 8914) (2020) [https://datatracker.ietf.org/doc/html/rfc8914](https://datatracker.ietf.org/doc/html/rfc8914)

[9] B. Schwartz, M. Bishop, E. Nygren. Service Binding and Parameter Specification via the DNS (SVCB and HTTPS Resource Records) (RFC 9460) (2023) [https://datatracker.ietf.org/doc/html/rfc9460](https://datatracker.ietf.org/doc/html/rfc9460)

[10] D. Wessels, W. Carroll, M. Thomas. Negative Caching of DNS Resolution Failures (RFC 9520) (2023) [https://datatracker.ietf.org/doc/html/rfc9520](https://datatracker.ietf.org/doc/html/rfc9520)

[11] K. Fujiwara, A. Kato, W. Kumari. Aggressive Use of DNSSEC-Validated Cache (RFC 8198) (2017) [https://datatracker.ietf.org/doc/html/rfc8198](https://datatracker.ietf.org/doc/html/rfc8198)

[12] G. C. M. Moura, J. Heidemann, R. de O. Schmidt, W. Hardaker. Cache Me If You Can: Effects of DNS Time-to-Live (ACM IMC 2019) [https://doi.org/10.1145/3355369.3355568](https://doi.org/10.1145/3355369.3355568)

[13] F. Chen, R. K. Sitaraman, M. Torres. End-User Mapping: Next Generation Request Routing for Content Delivery (ACM SIGCOMM 2015) [https://doi.org/10.1145/2785956.2787500](https://doi.org/10.1145/2785956.2787500)

[14] A. Hounsel, K. Borgolte, P. Schmitt, J. Holland, N. Feamster. Comparing the Effects of DNS, DoT, and DoH on Web Performance (ACM WWW 2020) [https://doi.org/10.1145/3366423.3380139](https://doi.org/10.1145/3366423.3380139)

[15] A. Kashaf, V. Sekar, Y. Agarwal. Analyzing Third Party Service Dependencies in Modern Web Services: Have We Learned from the Mirai-Dyn Incident? (ACM IMC 2020) [https://doi.org/10.1145/3419394.3423664](https://doi.org/10.1145/3419394.3423664)

[16] J. Graham-Cumming (Cloudflare). How the Dyn outage affected Cloudflare (2016) [https://blog.cloudflare.com/how-the-dyn-outage-affected-cloudflare/](https://blog.cloudflare.com/how-the-dyn-outage-affected-cloudflare/)

[17] G. Huston (APNIC Blog, reproducing Akamai July 24, 2021 Root Cause Report). Opinion: Why is this unusual? (2021) [https://blog.apnic.net/2021/07/27/opinion-why-is-this-unusual/](https://blog.apnic.net/2021/07/27/opinion-why-is-this-unusual/)

[18] R. Elvira, L. Nolan (Slack Engineering). The Case of the Recursive Resolvers: What Happened During Slack's DNSSEC Rollout (2021) [https://slack.engineering/what-happened-during-slacks-dnssec-rollout/](https://slack.engineering/what-happened-during-slacks-dnssec-rollout/)

[19] A. Pallarito, J. Abley (Cloudflare). Cloudflare 1.1.1.1 incident on July 14, 2025 (2025) [https://blog.cloudflare.com/cloudflare-1-1-1-1-incident-on-july-14-2025/](https://blog.cloudflare.com/cloudflare-1-1-1-1-incident-on-july-14-2025/)

[20] Cloudflare. 1.1.1.1 FAQ — Does 1.1.1.1 send EDNS Client Subnet header? (2026) [https://developers.cloudflare.com/1.1.1.1/faq/](https://developers.cloudflare.com/1.1.1.1/faq/)

[21] Google. Google Public DNS — EDNS Client Subnet (ECS) Guidelines (2026) [https://developers.google.com/speed/public-dns/docs/ecs](https://developers.google.com/speed/public-dns/docs/ecs)

[22] NLnet Labs. Unbound Documentation — unbound.conf(5) (2026) [https://unbound.docs.nlnetlabs.nl/en/latest/manpages/unbound.conf.html](https://unbound.docs.nlnetlabs.nl/en/latest/manpages/unbound.conf.html)

[23] Internet Systems Consortium (ISC). BIND 9 Configuration Reference (2026) [https://bind9.readthedocs.io/en/latest/reference.html](https://bind9.readthedocs.io/en/latest/reference.html)

[24] G. Moura (APNIC Blog, SIDN Labs & USC/ISI). How to choose DNS TTL values (2019) [https://blog.apnic.net/2019/09/27/how-to-choose-dns-ttl-values/](https://blog.apnic.net/2019/09/27/how-to-choose-dns-ttl-values/)

---

上一篇：[EDGE-01｜全球接入与路由｜Anycast 与边缘接入：BGP 健康撤路由、ECMP 会话漂移与 POP 过载防线](./01-anycast-bgp-edge-ingress.md) · [目录](./README.md) · 下一篇：[EDGE-03｜全球接入与路由｜多 CDN 融合与实时切换：健康探测防震荡、权重收敛闭环与单商退化逃逸](./03-multi-cdn-orchestration.md)
