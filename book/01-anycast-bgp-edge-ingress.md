# EDGE-01｜全球接入与路由｜Anycast 与边缘接入：BGP 健康撤路由、ECMP 会话漂移与 POP 过载防线

> **一句话**：全球 IP Anycast 把多座边缘机房折叠进同一段公网 IP 前缀，用 BGP 收敛换来免 DNS 缓存拖尾的接入韧性与分布式抗洪能力；但它天然对延迟与容量失明、在路由或节点变动时震断有状态 TCP 长连接，并在单 POP 撤流时把流量非对称砸向邻近节点——唯有在公网路由与 RPKI、多数决健康优雅撤路由、POP 内 Maglev/Unimog 一致性均衡以及非对称溢出容量红线四层联合设防，边缘入口才具备工程级可控性。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何在全球部署了数十座 Anycast POP 后，仍有 20%–35% 的终端被路由到次优节点，甚至跨洲绕行 14,000 km 让单流 TCP 吞吐上限跌至本地接入的十一分之一？
> - 为何给边缘网关配了「连续 3 次探测失败就自动撤 BGP 路由」，单点独立概率算出来每月仅 0.0065 次误撤，上线后却因相关微突发每月抖动上千次，甚至在骨干断连时触发全网权威入口自锁清零？
> - 为何 POP 内 64 台边缘服务器只下线 1 台做内核升级，路由器默认取模 ECMP 却把 98.44% 的存量 TCP/TLS 长连接瞬间重置，而换用 Maglev 查表加 Unimog 双槽代转可以把计划排空断流压到 0.00%？
> - 为何按「4 座 POP 均匀分摊」估算单节点安全水位可达 75.0%，真实生产环境在 70% 基线水位下撤掉 1 座 POP，却立刻引发邻近 POP 飙至 112.0%、残余节点冲上 140.0% 的区域级联雪崩？
>
> 使用方式：第 1 章拆解 Anycast 吸流区（Catchment）机制、商业绕路延迟代价与 BDP/Mathis 吞吐算术；第 2 章建立 RPKI 安全底座、RFC 8326 优雅撤路由排空模型与多数决健康探针防抖；第 3 章深入 POP 内无状态 ECMP 会话漂移、Maglev 查表与 Unimog/Katran 有状态代转；第 4 章量化单 POP 过载溢出临界线与入向疏导杠杆；第 5 章复盘三起官方公开 BGP 边缘事故与一组过载级联示意；值班排障可直接翻到第 6 章 12 项 Runbook。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **Anycast 的「就近」是 BGP 策略就近，而非物理延迟最短**：对微软 Bing 与 CDN 的实测显示，Anycast 将约 20% 终端导向次优前端[[17]](https://doi.org/10.1145/2815675.2815717)；经对等优化的商业 CDN 仍有 35% 用户出现延迟膨胀（根 DNS 超 95%）[[19]](https://doi.org/10.1145/3452296.3472891)，D-root 存在大量超过 5,000 km 绕行[[18]](https://doi.org/10.1145/3230543.3230547)。当商业绕路把 RTT 从 15 ms 推至 165 ms，0.1% 丢包下 Mathis 单流 TCP 吞吐上限从 30.04 Mbps 跌至 2.73 Mbps（十一分之一），256 KiB 默认接收窗直接锁死在 12.71 Mbps[[21]](https://doi.org/10.1145/263932.264023)。
- **硬断会话会制造百秒黑洞，优雅撤路由与排空窗口相互独立**：RFC 4271 建议默认 Hold Time（90 s）与 eBGP MRAI（30 s）叠加出 120 s 路由黑洞[[3]](https://datatracker.ietf.org/doc/html/rfc4271)，在 666.67 conn/s 建连速率下丢弃 80,000 个 SYN；RFC 8326 社区 `65535:0` 通知对端将 `LOCAL_PREF` 降为 `0` 可把黑洞压至 0 s[[4]](https://datatracker.ietf.org/doc/html/rfc8326)。对平均剩余寿命 180 s 的 120,000 条存量连接，仍需配 60 s–180 s 排空窗口才能把中断率从 100.0% 降至 71.65% 与 36.79%。
- **相关抖动下，单点探针的独立概率估算会低估五个数量级**：40 座 POP、单次误报 0.05% 的车队中，`2 s × 3` 连续失败在 i.i.d. 假设下月均仅 0.0065 次误撤；引入 25% 相关续错概率后跃升至 1,620.0 次/月。改用 2-of-3 独立视角多数决可压回 0.1519 次/月，同时守住 6.0 s 检测耗时与活跃 POP 底线，防止全网自撤[[15]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)。
- **取模 ECMP 无法承载高频变更，Maglev 加双槽代转才是稳态方案**：RFC 2991 指出 Modulo-N 哈希在增删 1 台节点时令 $`(N-1)/N`$ 的流改道[[8]](https://datatracker.ietf.org/doc/html/rfc2991)，64 机下线 1 台即震断 98.44% 连接。实测 Google Maglev（$`M = 65{,}537`$）可将总扰动压至 2.06%（1.56% 必然失效 + 0.50% 附带偏移）[[10]](https://www.usenix.org/conference/nsdi16/technical-sessions/presentation/eisenbud)；叠加 Cloudflare Unimog 双槽代转（或 Meta Katran 与 QUIC Connection ID），计划排空重置率可降至 0.00%[[11]](https://blog.cloudflare.com/unimog-cloudflares-edge-load-balancer/)[[12]](https://engineering.fb.com/2018/05/22/open-source/open-sourcing-katran-a-scalable-network-load-balancer/)[[9]](https://datatracker.ietf.org/doc/html/rfc9000)。
- **Anycast 溢出天然非对称，真实安全水位低于均匀直觉**：4 座 100 Gbps POP 区域环中，均匀假设允许基线 75.0%；一旦最近邻 POP-B 承接 60% 溢出，临界水位即跌至 62.5%。70% 水位撤离 POP-A 会令 POP-B 冲上 112.0%、残余 2 座 POP 达 140.0% 引发级联崩溃；过载疏导应依托 BGP Action Community 与 Anycast + DNS 混合溢出，而非无效叠加 AS-Path Prepending[[20]](https://doi.org/10.1145/3419394.3423642)。

本篇处于全书「路由与收敛」维度最前端。公网 AS 商业结算与 BGP 六步选路见 [SRE-Network NET-11](https://zyaochen.github.io/sre-network/11-internet-bgp-anycast/)，本篇聚焦多 POP 边缘入口的吸流区校准、健康撤路由、机房内长连接保活与区域过载防线，为 [EDGE-02](./02-dns-global-traffic-routing.md) 的 DNS 调度与 [EDGE-03](./03-multi-cdn-orchestration.md) 的多 CDN 切换提供接入底座。

![Anycast 边缘接入需在路由、均衡与过载三层设防](assets/01-anycast-bgp-edge-ingress/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 为何全球布满 POP 仍有用户绕路 14,000 km、吞吐跌掉九成？ | RFC 4786/7094 吸流区、BDP 与 Mathis 吞吐模型 | `mtr -rwzbc 100`、`calc/01.py` |
| 第 2 章 | 怎样把维护黑洞从 120 s 压到 0 s，且防止探针抖动误撤全网？ | RFC 8326 `65535:0`、RPKI、2-of-3 多数决与活跃底线 | `birdc`、`vtysh`、`exabgpcli` |
| 第 3 章 | 为什么下线 1 台边缘机震断 98% 长连接？如何做到 0% 断流？ | RFC 2991 取模失稳、Maglev、Unimog XDP 与 QUIC CID | `bpftool`、`ss -tin`、`ip route` |
| 第 4 章 | 为何 70% 水位撤掉 1 个 POP 会拖垮整区？过载靠什么泄洪？ | 非对称溢出矩阵、62.5% 临界线、社区与 DNS 混合溢出 | `vtysh`、BGP Communities |
| 第 5 章 | BGP 策略变更或维护命令怎样把全球一半流量拉黑？ | 策略重排、骨干断连自撤、本地黑吸与过载雪崩 | `commit-confirm`、带外管理 |
| 第 6 章 | 值班遇绕路、TCP 重置或 POP 过载告警，前 15 分钟查什么？ | 12 项量化检查阈值、只读定界与分级止血动作 | `birdc`、`vtysh`、`bpftool` |

---

## 第 1 章 · Anycast 吸流区动力学：为什么「BGP 最近」常常不是延迟最低

把同一个 `/24` IPv4 或 `/48` IPv6 前缀同时从全球数十座边缘 POP 通过 eBGP 向公网宣告，沿途路由器按本地 BGP 路由表将数据包送往各自选出的最优路径终点——这就是 IP Anycast 的工程本质[[1]](https://datatracker.ietf.org/doc/html/rfc4786)[[2]](https://datatracker.ietf.org/doc/html/rfc7094)。与依赖 DNS 返回不同 Unicast IP 的地理调度相比，Anycast 不受递归缓存 TTL 拖尾约束；单座 POP 断电或撤回前缀时，公网 BGP 收敛即可在数十秒内将受影响用户切至下一座可用 POP，而在 Tbps 级 DDoS 攻击下流量也会就近分散吸收。

把路由裁决权交给公共互联网 BGP 的代价同样硬核：BGP 是商业互联协议而非延迟测量协议。边缘 SRE 接手全球 Anycast 后最常撞上的现场，是机房内部监控全绿、硬件零丢包，某国或某家宽带运营商的真实体验却比物理距离慢十倍。

### 1.1 Catchment（吸流区）的形成机制与公网路由失明

在 RFC 4786 与 RFC 7094 定义中，每座 Anycast POP 当前吸引的客户端集合称为吸流区（Catchment）。吸流区并非地理半径，而是全球数万个自治系统各自执行 RFC 4271 决策链后的博弈结果（底层机制见 [SRE-Network NET-11](https://zyaochen.github.io/sre-network/11-internet-bgp-anycast/)）：

1. **客户路由压倒免费对等，免费对等压倒付费转接**：ISP 普遍在内部对付费客户口设最高 `LOCAL_PREF`，其次为免结算的 IXP/PNI 对等口，最后才是付费 Tier-1 Transit。即便本地 Transit 到同城 POP 仅 8 ms，只要对等口在 4,000 km 外的交换中心学到同一前缀，ISP 仍会优先送往跨国长途链路。
2. **AS-Path 只数机构跳数，不数光纤公里数**：`LOCAL_PREF` 打平时，路由器只比较 `AS_PATH` 长度。横跨太平洋的 Tier-1 运营商在 `AS_PATH` 中仅占 1 跳，同城经两家区域互联商到达本地 POP 占 2 跳，BGP 会驱动数据包跨越 14,000 km 海缆去追那条「更短的 1 跳」。
3. **热土豆路由放大不对称性**：ISP 倾向尽快从最近互联口把包推出本网（eBGP 优于 iBGP 与最小 IGP 代价），而回包由边缘网络出向表独立决定，往返路径不重合进一步推高 RTT 并掩盖单向拥塞。

三篇经典顶会实测已定量刻画了这一现象：

- **商业 Anycast CDN 次优比例**：Calder 等人在 ACM IMC 2015 分析数百万条微软 Bing 实测数据，发现约 20% 的客户端被导向次优前端[[17]](https://doi.org/10.1145/2815675.2815717)。
- **根 DNS 长距绕行**：Li 等人在 ACM SIGCOMM 2018 基于 D-root 逾一年、日均 4 亿次以上查询的被动数据指出，百余座站点负载高度不均，大量查询绕行超过 5,000 km[[18]](https://doi.org/10.1145/3230543.3230547)。
- **应用上下文边界**：Koch 等人在 ACM SIGCOMM 2021 对比根 DNS 与微软 Anycast CDN，发现根 DNS 逾 95% 用户存在路径延迟膨胀（受长 TTL 缓存掩盖），而深度优化对等互联的商业 CDN 仍有 35% 用户承受延迟膨胀[[19]](https://doi.org/10.1145/3452296.3472891)。

这组实测给出明确判断：盲目增加 POP 数量不会自动消除绕路；若新 POP 未落地当地核心 IXP 对等或头部眼球 ISP 的 PNI，本地用户仍会继续走跨洲长号路线（Trombone Routing）。

### 1.2 跨洲长号绕路的量化代价：光速下界、BDP 撞墙与 Mathis 吞吐塌缩

很多团队低估了 Anycast 次优路由的破坏力，以为「多绕 150 ms 只是首屏慢一点」。在 TCP 传输层，RTT 膨胀不仅线性拖慢握手与首字节，还会同时在接收窗口（BDP）与拥塞控制两个维度把单连接吞吐压垮。

按标准单模石英光纤折射率 $`n \approx 1.5`$ 计算，光信号在光纤中的传播速度约为 $`c_{\text{fiber}} = 200\text{ km/ms}`$（200,000 km/s），单向距离 $`d`$（单位 km）对应的物理往返传播延迟下界为：

$$\text{RTT}_{\text{prop}} = \frac{2d}{200\text{ km/ms}} = \frac{d}{100}\text{ ms}$$

实际网络还要叠加路由器转发、队列等待与光纤路由弯曲因子，典型往返时延通常高于物理下界。为了在给定往返时延下跑满目标带宽 $`B`$，单条 TCP 连接在途字节数至少需要达到带宽时延积（Bandwidth-Delay Product, BDP）：

$$\text{BDP} = B \times \text{RTT}$$

更致命的是存在轻微随机丢包 $`p`$ 时的稳态吞吐上限。Mathis 等人在 ACM SIGCOMM CCR 1997 推导的经典 TCP 拥塞避免宏观模型表明，在无超时重传且发送端持续有数据的稳态下，单条 TCP 流吞吐上限与 RTT 成严格反比、与丢包率平方根成反比[[21]](https://doi.org/10.1145/263932.264023)：

$$\text{BW}_{\max} \le \frac{\text{MSS} \times 8}{\text{RTT}} \cdot \frac{C}{\sqrt{p}}$$

其中标准以太网最大分段长度 MSS 为 1,460 B，无延迟确认假设下常数 $`C = 1.22`$。与此同时，一次冷启动 HTTPS（TCP 三次握手 1 RTT + TLS 1.3 握手 1 RTT + HTTP 请求往返 1 RTT 至首字节，叠加边缘处理 5 ms）的首字节时间约为 $`\text{TTFB}_{\text{cold}} = 3.0 \times \text{RTT} + 5\text{ ms}`$。

运行本篇配套脚本 `python3 calc/01.py` 的算例 4，对比本地最优 POP、次优区域绕行与跨洲长号绕路三条档位（参数为工程算例，锚定 100 Mbps 目标单流与 256 KiB 默认接收窗）：

| 路由场景 | 路径单向距离 $`d`$ | 光纤传播下界 | 实测档位 RTT | 跑满 100 Mbps 所需 BDP | 256 KiB 窗口上限 | Mathis 上限（$`p=0.1\%`$） | Mathis 上限（$`p=1.0\%`$） | 冷启动 HTTPS TTFB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 本地最优 POP（同城/近郊互联） | 500 km | 5.0 ms | 15.0 ms | 183.1 KiB | 139.81 Mbps | 30.04 Mbps | 9.50 Mbps | 50.0 ms |
| 次优区域绕行（跨国未直连 IXP） | 4,000 km | 40.0 ms | 65.0 ms | 793.5 KiB | 32.26 Mbps | 6.93 Mbps | 2.19 Mbps | 200.0 ms |
| 跨洲长号绕路（商业 Transit 跳数优先） | 14,000 km | 140.0 ms | 165.0 ms | 2,014.2 KiB | 12.71 Mbps | 2.73 Mbps | 0.86 Mbps | 500.0 ms |

![跨洲长号绕路让单流 TCP 吞吐上限跌至十一分之一](assets/01-anycast-bgp-edge-ingress/fig-02.svg)

这组数字揭示了三个线上常被误诊的机制：

- **吞吐塌缩与 RTT 严格成反比**：从 15.0 ms 绕行至 165.0 ms，RTT 放大 11 倍，即便链路几乎没有拥塞（仅 0.1% 无线/骨干偶发丢包），单流 TCP 吞吐上限直接从 30.04 Mbps 跌落到 2.73 Mbps（精确十一分之一）；一旦跨洋链路在晚高峰叠加 1.0% 丢包，单流上限跌破 1 Mbps（0.86 Mbps），高清视频与大文件下载立刻陷入卡顿（更多传输层拥塞控制细节见 [SRE-Network NET-03](https://zyaochen.github.io/sre-network/03-tcp-congestion/)）。
- **固定接收窗在长肥管道里静默锁速**：即便链路零丢包，165.0 ms 下跑满 100 Mbps 需要 2,014.2 KiB 在途窗口；而许多移动端旧栈或受限容器默认 256 KiB 接收窗会在零丢包下把吞吐锁死在 12.71 Mbps，让值班人员在无丢包监控图面前一筹莫展。
- **首字节延迟被三次往返放大**：冷建连场景下 165.0 ms RTT 将 TTFB 推高至 500.0 ms（对比本地 POP 的 50.0 ms），还没算上 DNS 解析与边缘回源耗时。

### 1.3 吸流区治理的三项实操手段：局部对等、前缀分层与外置观测

因为单个 Anycast 前缀在全球范围内只能做粗粒度的 BGP 路径影响，成熟的全球边缘平台不会指望「一套前缀打天下」，而是组合三项实操手段校准吸流区：

- **先查外部视角，再谈机房优化**：当某一国家或单一 ISP 报告高延迟时，POP 内部监控通常完全正常。使用带 ASN 解析的双向 `mtr` 配合 RIPE RIS / RouteViews 公共采集器，才能看清该 ISP 在哪个交换中心把包交给了哪座远端 POP。
- **区域化 Anycast 前缀（Regional Anycast）**：对高价值大区（如欧洲、亚太、北美）分别宣告独立的 `/24` 区域前缀，结合 [EDGE-02](./02-dns-global-traffic-routing.md) 的 GeoDNS 把本区用户先指到本区前缀，既保留大区内多座 POP 的 Anycast 秒级收敛与抗洪能力，又物理封死了「欧洲用户被跨洋吸到美西」的长号路径。
- **精细化对等互联与社区控流**：在用户密集城市的 IXP 落地对等并向眼球 ISP 开放 PNI，必要时在远端 POP 对特定 Transit 挂载 `NO-EXPORT` 或上游降权社区，阻止远端 POP 把本地用户的流量「抢走」。

---

## 第 2 章 · BGP 健康撤路由与优雅排空：如何在秒级止血与防全网自撤之间走钢丝

Anycast 的容灾威力来自「故障 POP 主动撤回 BGP 前缀，让全球路由表自动把流量导向存活 POP」[[1]](https://datatracker.ietf.org/doc/html/rfc4786)[[2]](https://datatracker.ietf.org/doc/html/rfc7094)。但撤路由本身是一把双刃剑：撤得太慢，故障机房持续充当流量黑洞吞噬数十万请求；撤得太粗暴，存量 TCP/TLS 长连接瞬间大面积收到 `RST`；撤得太敏感，一次局部抖动就会引发全局路由震荡，甚至在控制面共模故障时把全球所有 POP 一起撤空。

### 2.1 RPKI 起源校验（RFC 6811 / RFC 8210）：先守住路由合法性底线

在任何 POP 自动化宣告或撤销 BGP 前缀之前，入口路由控制面需要先立住密码学合法性护栏。RFC 6811 定义的 BGP 前缀起源校验状态机将每条路由与经验证的 VRP（Validated ROA Payload）比对，输出三种状态[[6]](https://datatracker.ietf.org/doc/html/rfc6811)：`Valid`（至少一条 VRP 匹配前缀范围、长度与起源 ASN）、`Invalid`（至少一条 VRP 覆盖该前缀但无一匹配起源 ASN 或 `maxLength`）与 `NotFound`（无 VRP 覆盖）。边界路由器不直接解析公网证书树，而是通过 RFC 8210 的 RPKI-to-Router（RTR）协议从本地双活验证缓存（如 Routinator、StayRTR）拉取增量 VRP 表[[5]](https://datatracker.ietf.org/doc/html/rfc8210)；BIRD 2.x 原生内置 `rpki` 协议模块对接 RTR[[23]](https://bird.network.cz/?get_doc&v=20&f=bird-6.html)。

对边缘接入 SRE 而言，RPKI 带来一条容易在应急切流时踩空的反向约束：所有准备用于拆细吸流（如从 `/22` 拆出 `/24`）或备用 ASN 宣告的 Anycast 前缀，都需提前签发精确匹配的 ROA；若线上 ROA 的 `maxLength` 锁在 `22`，抢修时临时拆出 `/24` 会被部署了 Drop-Invalid 的 Tier-1 与 IXP 直接丢弃。

### 2.2 撤路由收敛窗口与长连接中断算术：硬断、显式撤回与 RFC 8326 优雅排空

将一座承接 120,000 条活跃 TCP 连接（平均剩余寿命 $`D = 180\text{ s}`$，稳态新建连接到达率 $`\lambda = C / D = 666.67\text{ conn/s}`$）的 POP 摘除出网，有三条路径：

1. **硬断会话（最坏黑洞）**：路由器断电或未启用 BFD/显式撤路由时，上游等待 BGP Hold Timer 超时才清除路径。RFC 4271 建议默认 Hold Time 为 90 s、eBGP `MinRouteAdvertisementIntervalTimer`（MRAI）为 30 s[[3]](https://datatracker.ietf.org/doc/html/rfc4271)。叠加形成 120 s 黑洞，期间 80,000 个新 TCP SYN 被丢弃，120,000 条存量连接全部中断。
2. **显式 `WITHDRAW`（故障止血）**：本地守护进程（BIRD、FRR 或 ExaBGP healthcheck）在 $`T_{\text{detect}} = 6\text{ s}`$ 内确认失效并主动发出 `WITHDRAW`[[24]](https://github.com/Exa-Networks/exabgp)。虽省去 Hold Timer 等待，但全球 AS 路径逐跳扩散约需 15 s，21 s 窗口内仍丢弃 14,000 个 SYN，且邻近 POP 无本机 TCP 状态表，存量连接 100.0% 收到 `RST`。
3. **RFC 8326 优雅撤路由 + 排空窗口（计划维护基线）**：RFC 8326 将 `GRACEFUL_SHUTDOWN`（`65535:0` / `0xFFFF0000`）定为标准社区[[4]](https://datatracker.ietf.org/doc/html/rfc8326)。计划下线前路由器保持数据面转发，先为前缀附带 `65535:0`；支持该标准的 eBGP 上游将本路径 `LOCAL_PREF` 降为建议值 `0`（FRR 的 `bgp graceful-shutdown` 可同步向 eBGP 附带 `65535:0`、向 iBGP 下发 `LOCAL_PREF = 0`）[[22]](https://docs.frrouting.org/en/latest/bgp.html)。约 15 s 收敛期间旧路径仍通畅，新建连接平滑切至备用 POP，黑洞为 0 s（SYN 丢弃 0 个）。

RFC 8326 消除的是路由黑洞，并不能阻止存量连接因公网切流断连——还需通过应用层关闭提示（HTTP/2 `GOAWAY`、HTTP/1.1 `Connection: close`）并在排空窗口 $`T_{\text{drain}}`$ 内继续应答未切走的请求。按指数分布建模存量连接剩余寿命，排空 $`T_{\text{drain}}`$ 后仍被强制重置的比例为：

$$f_{\text{abort}}(T_{\text{drain}}, D) = e^{-T_{\text{drain}} / D}$$

运行 `calc/01.py` 算例 1 得到四种撤流模式与不同会话寿命的排空残余表：

| 撤路由模式 | 检测耗时 | BGP 收敛耗时 | 排空窗口 $`T_{\text{drain}}`$ | 路由黑洞窗口 | 存量连接中断率 | 中断连接数 | 黑洞期丢弃 SYN |
|---|---:|---:|---:|---:|---:|---:|---:|
| 硬断会话（等 HoldTime 90 s + MRAI 30 s） | 0.0 s | 120.0 s | 0.0 s | 120.0 s | 100.00% | 120,000 | 80,000 |
| 显式 `WITHDRAW`（探针 6 s + 收敛 15 s） | 6.0 s | 15.0 s | 0.0 s | 21.0 s | 100.00% | 120,000 | 14,000 |
| RFC 8326 优雅撤路由（`65535:0` + 60 s 排空） | 0.0 s | 15.0 s | 60.0 s | 0.0 s | 71.65% | 85,984 | 0 |
| RFC 8326 优雅撤路由（`65535:0` + 180 s 排空） | 0.0 s | 15.0 s | 180.0 s | 0.0 s | 36.79% | 44,146 | 0 |

不同业务会话寿命下，排空窗口对强制重置比例的削减差异如下（`calc/01.py` 输出）：

| 业务会话平均寿命 $`D`$ | 0 s 排空 | 30 s 排空 | 60 s 排空 | 120 s 排空 | 180 s 排空 |
|---|---:|---:|---:|---:|---:|
| 短连接 Web / API（10 s） | 100.00% | 4.98% | 0.25% | 0.00% | 0.00% |
| HTTP/2 Keep-Alive（60 s） | 100.00% | 60.65% | 36.79% | 13.53% | 4.98% |
| 中长连接上传/流媒（180 s） | 100.00% | 84.65% | 71.65% | 51.34% | 36.79% |
| WebSocket / 长轮询（600 s） | 100.00% | 95.12% | 90.48% | 81.87% | 74.08% |

![RFC 8326 优雅撤路由用零黑洞窗口换取长连接排空](assets/01-anycast-bgp-edge-ingress/fig-03.svg)

以短连接为主的 CDN POP 下发 `GOAWAY` 与 `65535:0` 并等待 60 s 即可将短连接残余压到 0.25%；而承载 600 s 级 WebSocket 或直播推流的 POP 即便排空 180 s 仍有 74.08% 存活，需叠加应用层抖动重连指令或跨 POP 隧道。FRRouting 计划下线的标准操作如下：

```text
# 1. 触发 RFC 8326 优雅撤路由（eBGP 附加 65535:0，iBGP 置 LOCAL_PREF 0）
vtysh -c "configure terminal" -c "router bgp 64512" -c "bgp graceful-shutdown"

# 2. 观察新连接速率回落至基线 1% 以下并完成排空窗口
vtysh -c "show bgp ipv4 unicast 198.51.100.0/24"

# 3. 维护完成后关闭 graceful-shutdown，避免持久化重启后继续降权
vtysh -c "configure terminal" -c "router bgp 64512" -c "no bgp graceful-shutdown"
```

BIRD 2.x 则可通过导出过滤函数动态附加 `(65535, 0)` 并执行 `birdc configure`，同时在主机与 ToR 间启用 BFD 将单机宕机感知压至百毫秒级。

### 2.3 健康探测联动撤路由的陷阱：为什么相关微突发会把独立概率击穿五个数量级

把本地 HTTP/TCP 健康探针直接绑在 ExaBGP 或 BIRD 上实现「进程挂掉自动撤路由」，是边缘架构中最常见的自动化设计[[24]](https://github.com/Exa-Networks/exabgp)。但 RFC 4786 早就发出明确警示：快速反复的宣告与撤销震荡（Route Flapping）不仅中断用户会话，还会触发上游运营商路由阻尼（Route Flap Damping），把刚恢复正常的 POP 继续屏蔽数十分钟[[1]](https://datatracker.ietf.org/doc/html/rfc4786)。

多数团队设定探针参数时只按独立同分布（i.i.d.）算概率：假设单次探测因瞬时抖动出现误报的概率为 $`p_{\text{fp}} = 0.0005`$（0.05%，每 2,000 次探针超时 1 次），那么连续失败 $`k = 3`$ 次触发误撤的概率就是 $`p_{\text{iid}} = p_{\text{fp}}^3 = 1.25 \times 10^{-10}`$。在 40 座 POP、每 2 s 探测一次、每月 2,592,000 s 的车队规模下（全车队月探测总量 $`5.184 \times 10^7`$ 次），理论月误撤期望仅 0.0065 次——看起来稳如磐石。

现实生产中的抖动几乎从不独立。一旦发生 CPU 软中断抢占、垃圾回收停顿或本地交换机微突发丢包，第 1 次探测超时后，第 2 次、第 3 次探测在同一抖动窗口内继续超时的条件概率远高于 0.05%。设马尔可夫二态相关续错概率为 $`q_{\text{corr}} = 0.25`$（25%），则单视角连续失败 $`k`$ 次的实际误撤概率变为：

$$p_{\text{corr}}(k) = p_{\text{fp}} \cdot q_{\text{corr}}^{k-1}$$

若改为 3 个跨机架、跨独立网络路径的健康探针实行 2-of-3 多数决投票（任意 2 个独立视角在同一窗口同时判定失败才执行撤路由），则多视角联合误撤概率回落为：

$$p_{\text{quorum}} = 3 p_{\text{corr}}^2 - 2 p_{\text{corr}}^3$$

同时，探针越保守（间隔 $`T_p`$ 越长、阈值 $`k`$ 越大），真实故障发生后的检测耗时 $`T_{\text{detect}} = k \cdot T_p`$ 就越长。按单座 POP 稳态承载 50,000 RPS 计算，故障后漏撤窗口内失败请求数为 $`50{,}000 \times T_{\text{detect}}`$。运行 `calc/01.py` 算例 5 的完整权衡表如下：

| 探针配置（$`T_p \times k`$） | 故障检测耗时 $`T_{\text{detect}}`$ | i.i.d. 理论误撤（次/月） | 单点相关抖动误撤（次/月） | 2-of-3 多数决误撤（次/月） | 单次真故障漏撤请求数 |
|---|---:|---:|---:|---:|---:|
| 1.0 s × 1 | 1.0 s | 51,840.0000 | 51,840.00 | 77.7341 | 50,000 |
| 1.0 s × 2 | 2.0 s | 25.9200 | 12,960.00 | 4.8596 | 100,000 |
| 2.0 s × 3（推荐基线） | 6.0 s | 0.0065 | 1,620.00 | 0.1519 | 300,000 |
| 2.0 s × 5 | 10.0 s | 0.0000 | 101.25 | 0.0006 | 500,000 |
| 5.0 s × 3 | 15.0 s | 0.0026 | 648.00 | 0.0607 | 750,000 |
| 5.0 s × 5 | 25.0 s | 0.0000 | 40.50 | 0.0002 | 1,250,000 |

![相关抖动下仅靠单点连续探测仍会触发千次误撤路由](assets/01-anycast-bgp-edge-ingress/fig-04.svg)

这组数据把自动化撤路由的两条硬约束量化到了小数点后：

- **独立假设会制造致命盲区**：在 `2.0 s × 3` 配置下，真实相关抖动（1,620.00 次/月）比 i.i.d. 估算（0.0065 次/月）高出近 25 万倍。单机单探针直接联动 BGP 撤路由，线上必然抖动成灾。
- **2-of-3 多数决兼顾收敛速度与稳定性**：保持 `2.0 s × 3`（6.0 s 检测，单次真故障漏撤 300,000 请求）并引入 3 路独立探针做 2-of-3 投票，车队月均误撤立即压低至 0.1519 次（约半年不到 1 次），且不会因为把检测拉长到 25.0 s 而让单次故障额外损失 950,000 个用户请求。
- **四道防震荡与防自撤护栏缺一不可**：除了 2-of-3 多数决，自动撤路由控制器还需固化四项机制：第一，滞回恢复（连续成功 $`k_{\text{up}} \ge 5`$ 次且维持 30 s 才重新宣告）；第二，最小冷却时间（撤回后至少 180 s 才允许重宣告，防止触发上游 Route Flap Damping[[1]](https://datatracker.ietf.org/doc/html/rfc4786)）；第三，健康检查目标与中心依赖解耦——只检查本 POP 边缘数据面是否能收发响应，绝不因回源骨干暂时不可达就把边缘 DNS 或静态降级入口一并撤空；第四，全局最少活跃 POP 熔断底线（Fail-Static，例如当大区存活 POP 比例跌破 75% 时冻结后续自动撤流并转人工介入，详见第 5 章 Meta 2021-10-04 事故复盘[[15]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)）。

---

## 第 3 章 · POP 内 ECMP 会话漂移与有状态均衡：从 98.44% 断流到 0.00% 平滑排空

把公网数据包稳稳引入目标 POP 只是上半场。单个大型边缘 POP 内部往往部署了数十乃至数百台无状态反向代理与缓存服务器，如何把从边界路由器涌入的百 Gbps 流量均匀摊给这批机器，同时在任何一台服务器重启、升级或宕机时不震断其他机器上的百万级存量 TCP/TLS 连接，是边缘入口架构的第二道分水岭。

### 3.1 无状态取模 ECMP 的数学死穴：为什么 64 台下线 1 台就震断 98.44% 的流

早期边缘机房为了省掉昂贵且易成单点的硬件四层负载均衡器（Hardware L4LB），普遍直接让每台边缘服务器通过 BIRD 向 ToR 路由器宣告同一个 Anycast VIP，利用交换机芯片原生支持的 ECMP（Equal-Cost Multi-Path）做五元组哈希分流[[11]](https://blog.cloudflare.com/unimog-cloudflares-edge-load-balancer/)。

在平稳无变更状态下，路由器的静态五元组哈希（源 IP、目的 IP、协议、源端口、目的端口）确实能把同一条 TCP 连接的所有包送到同一台服务器。但只要后端集群发生任何一次成员变动——哪怕只是计划内下线 1 台服务器打安全补丁、或扩容加入 1 台新机——标准取模算法（Modulo-N Hash，`index = hash(5-tuple) mod N`）就会立刻暴露毁灭性缺陷。RFC 2991 §4 给出了精确的理论比例：当下一跳集合从 $`N`$ 变为 $`N-1`$（或 $`N+1`$）时，所有活跃流中发生路径改道的比例高达[[8]](https://datatracker.ietf.org/doc/html/rfc2991)：

$$f_{\text{mod}}(N) = \frac{N - 1}{N}$$

原因直观：对绝大多数哈希值 $`h`$ 而言，$`h \bmod N \ne h \bmod (N - 1)`$。只有极少数落入 $`h \bmod (N(N-1)) < N-1`$ 窄区间的流碰巧留在原节点。数据包一旦被交换机改道送往另一台没有该 TCP 四元组内核状态（`sk_buff` 找不到对应 `ESTABLISHED` socket）的边缘服务器，目标 Linux 内核会立刻回发 `TCP RST`，强行掐断存量 HTTPS/HTTP/2/WebSocket 会话（ECMP 底层转发与对称哈希细节参见 [SRE-Network NET-02](https://zyaochen.github.io/sre-network/02-ip-routing-ecmp/)）。

在 64 台边缘服务器的 POP 里，滚动发布一次内核补丁（逐台下线再上线）会产生 $`2 \times 64 = 128`$ 次 ECMP 成员表变更；若无额外保护，每一次变更都会震断 98.44% 的存量连接，整场发布等于让线上用户连续经历 128 次全站断流。

### 3.2 Maglev 一致性哈希查表：用 65,537 质数表把扰动压到 2.06%

为解决软件 L4 负载均衡在高速转发与低扰动之间的矛盾，Google 在 USENIX NSDI 2016 公开了自 2008 年起承载全球搜索与云流量的 Maglev 架构[[10]](https://www.usenix.org/conference/nsdi16/technical-sessions/presentation/eisenbud)。Maglev 不走传统软件哈希环的二分查找（会带来缓存未命中与负载不均），而是构建一张固定大小的质数长度一维查找表（Lookup Table，长度 $`M`$）：

1. 为每个后端节点 $`b_i`$ 通过两个独立哈希函数生成初始偏移量 $`\text{offset}_i = h_1(b_i) \bmod M`$ 与步长 $`\text{skip}_i = h_2(b_i) \bmod (M - 1) + 1`$。由于 $`M`$ 是质数，步长与 $`M`$ 互质，序列 $`(\text{offset}_i + j \cdot \text{skip}_i) \bmod M`$ 必然构成 $`0 \dots M-1`$ 的完整排列（该节点的偏好列表）。
2. 所有健康后端轮流按各自偏好列表抢占尚未被占用的表槽，直到全部 $`M`$ 个槽位填满。
3. 数据面转发时只需一次 $`O(1)`$ 数组索引 `entry[hash(5-tuple) % M]`，完全适配 CPU L1/L2 缓存，单台通用 Linux 服务器即可跑满线速。

Maglev 论文建议查表尺寸满足 $`M > 100 N`$ 以将各后端哈希空间分配的最大差异压在 1% 以内，并重点评测了 $`M = 65{,}537`$（构表约 1.8 ms）与 $`M = 655{,}373`$（构表约 22.9 ms）两档规模[[10]](https://www.usenix.org/conference/nsdi16/technical-sessions/presentation/eisenbud)。在 `calc/01.py` 算例 3 中，我们直接用纯标准库实现了完整的 Maglev 构表算法（$`M = 65{,}537`$），并与 Modulo-N ECMP（理论值及 65,537 键实测）及 Unimog 计划排空做了逐档对比：

| POP 后端规模 $`N`$ | 取模 ECMP 理论扰动 $`(N-1)/N`$ | 取模 ECMP 实测扰动 | Maglev 总扰动（$`M=65{,}537`$） | 其中必然失效（被摘节点 $`1/N`$） | 其中附带偏移（存活节点间） | Unimog 计划排空存量重置率 |
|---:|---:|---:|---:|---:|---:|---:|
| 8 台 | 87.50% | 87.49% | 12.63% | 12.50% | 0.13% | 0.00% |
| 16 台 | 93.75% | 93.73% | 6.57% | 6.25% | 0.32% | 0.00% |
| 32 台 | 96.88% | 96.83% | 3.46% | 3.12% | 0.33% | 0.00% |
| 64 台 | 98.44% | 98.37% | 2.06% | 1.56% | 0.50% | 0.00% |
| 128 台 | 99.22% | 99.03% | 1.35% | 0.78% | 0.57% | 0.00% |

![后端增删一台时取模 ECMP 震断 98% 流而 Maglev 仅 2%](assets/01-anycast-bgp-edge-ingress/fig-05.svg)

这张实测表说明了两层架构价值：

- **规模越大，Maglev 相对取模 ECMP 的收益越悬殊**：在 64 台规模下，取模 ECMP 震断 98.44% 的流，而 Maglev 把总扰动压到了 2.06%（下降 47.8 倍）；到 128 台时，取模 ECMP 达 99.22%，Maglev 仅 1.35%（下降 73.5 倍）。
- **Maglev 并非绝对零附带偏移**：观察「附带偏移」一列可以发现，64 台下有 0.50%、128 台下有 0.57% 的槽位原本属于存活节点，却在摘除故障节点后因为轮转抢槽顺位微调而被改分给了另一台存活节点。这也是 Maglev 论文与 Meta Katran、Cloudflare Unimog 在一致性哈希之外都叠加了本地连接跟踪或双槽代转机制的根本原因[[10]](https://www.usenix.org/conference/nsdi16/technical-sessions/presentation/eisenbud)[[11]](https://blog.cloudflare.com/unimog-cloudflares-edge-load-balancer/)[[12]](https://engineering.fb.com/2018/05/22/open-source/open-sourcing-katran-a-scalable-network-load-balancer/)。

### 3.3 Cloudflare Unimog 与 Meta Katran：主机侧 XDP、Beamer 双槽代转与 DSR

独立部署专职 L4LB 机群既消耗机架预算又引入额外故障域；且路由器 ECMP 漂移入口 L4LB 时，若本地连接表未同步，那 0.50% 的附带偏移仍会制造 `RST`。Cloudflare Unimog（2020）与 Meta Katran（2018）代表现代边缘 POP 的共驻解法——直接把 L4LB 嵌入每台边缘业务机的内核 XDP（eXpress Data Path）eBPF 钩子中，无需 DPDK 独占核心，既与 DDoS 清洗共享数据面，又省去独立硬件层[[11]](https://blog.cloudflare.com/unimog-cloudflares-edge-load-balancer/)[[12]](https://engineering.fb.com/2018/05/22/open-source/open-sourcing-katran-a-scalable-network-load-balancer/)：

- **Katran 的扩展 Maglev 与无锁每核表**：在 XDP/eBPF 中实现支持不等权重的扩展 Maglev 哈希（便于异构 CPU 混跑），配每核无锁 LRU 连接表；遭遇 SYN Flood 内存高压时可切入只计算模式绕过状态分配，守住线速转发。
- **Unimog 的负载感知与 Beamer 双槽代转**：采集每台主机实时 CPU 负载动态微调权重；针对 TCP 与长寿命 UDP 流，采用 Beamer 式链式双槽（Dual-Slot Bucket）——转发表每桶同时记录「当前主目标 B」与「历史目标 A」。

![Maglev 查表与 Beamer 双槽代转消除后端切换断流](assets/01-anycast-bgp-edge-ingress/fig-06.svg)

双槽代转消除计划断流的数据路径分四步：ToR 路由器用无状态 ECMP 将入站流量均摊给各共驻 XDP 边缘机；转发表从旧节点 A 切向新节点 B 后，新建 `TCP SYN` 命中主槽并经 GUE 封装转发给 B；存量非 `SYN` 包若在 B 上无状态，B 不回发 `RST` 而是读取 GUE 扩展头中的备槽地址二跳代转给旧节点 A；旧节点 A 完成处理后通过 DSR（Direct Server Return）直接回包客户端，既避开入口单机回程瓶颈，又在 ECMP 漂移时保住存量连接 0.00% 中断。

### 3.4 跨 POP 漂移的协议层解法：QUIC Connection ID 与四元组脱钩

Maglev、Katran 与 Unimog 解决的是单 POP 或同城多机房簇（如 Cloudflare MCP 的 `Multimog`）内的均衡与漂移；一旦公网 BGP 重收敛把存量 TCP 切往另一座城市 POP，传统绑定四元组的连接仍会断开。RFC 9000 定义的 QUIC 为每条连接分配独立于 IP 与 UDP 端口的 Connection ID（CID），其核心职责正是让底层地址与路由变动不致把包投错端点[[9]](https://datatracker.ietf.org/doc/html/rfc9000)。边缘 L4LB 将主机或 POP 编号编码进服务端签发的 CID 前缀后，XDP 即可无状态精准路由，即便终端从 Wi-Fi 切到 5G 改变公网 IP 仍可无感保活（详见 [EDGE-04](./04-edge-tls-quic-http3.md) 与 [EDGE-13](./13-mobile-weak-network-resilience.md)）。

---

## 第 4 章 · 单 POP 过载防线：非对称溢出雪崩算术与入向流量疏导杠杆

即使 POP 内部均衡做到了零断流、健康探针也配置了 2-of-3 多数决，全球边缘网络仍面临一种极具隐蔽性的系统性故障——区域容量级联雪崩（Cascading Overload）。它的诱因往往看似合理：运维团队看到单座 POP 晚高峰带宽利用率 70%，觉得距离 100% 还有三成富裕，却忘了在 Anycast 架构下，当某座 POP 突发故障撤路由时，它的流量不会像理论均值那样礼貌地平均分摊给全球节点。

### 4.1 非对称吸流矩阵：为什么 62.5% 才是 4-POP 区域环的真实安全红线

考虑一个由 $`K = 4`$ 座相邻边缘 POP（POP-A、POP-B、POP-C、POP-D）组成的区域环，每座 POP 出口与算力瓶颈容量均为 $`C = 100\text{ Gbps}`$，晚高峰稳态基线利用率为 $`u_0`$。现在 POP-A 因机房供电中断或光纤双挖断而撤回 BGP 前缀，原本属于 POP-A 的 $`u_0 C`$ 流量会按公网 BGP 次优路径重新落入 POP-B、POP-C、POP-D，分配权重记为 $`(w_B, w_C, w_D)`$（满足 $`\sum w_i = 1`$）。

故障后最重邻近节点的新利用率为：

$$u_{\text{peak}} = u_0 \cdot (1 + w_{\max})$$

令 $`u_{\text{peak}} \le 1.0`$（100% 容量红线），即得单 POP 发生 $`N-1`$ 失效时不触发邻近节点过载的最大允许基线利用率：

$$u_{\text{crit}} = \frac{1}{1 + w_{\max}}$$

在纸面规划时，团队常按均匀分摊估算：$`w_{\max} = 1 / (K - 1) = 1/3`$，由此算出 $`u_{\text{crit}} = 1 / (1 + 1/3) = 75.0\%`$。但在真实公网拓扑中，地理最近、接入同一座大型 IXP 或与同一批主流眼球 ISP 拥有 PNI 的邻近节点（POP-B）往往承接压倒性份额。假设 POP-A 撤离后的真实吸流溢出权重为非对称分布 $`(w_B, w_C, w_D) = (0.60, 0.25, 0.15)`$，则最大溢出倍率达 $`1.60\times`$，安全临界基线水位立即被压低至：

$$u_{\text{crit, asym}} = \frac{1}{1 + 0.60} = 62.5\%$$

一旦稳态基线超过 62.5%，POP-B 就会冲破 100% 容量上限，开始出现网卡丢包、排队延迟陡增与健康探针超时；若 POP-B 也挂载了自动撤路由脚本，它会在数秒后步 POP-A 后尘撤回前缀，把全部 $`4 u_0 C`$ 的区域流量瞬间压在残余的 2 座 POP 上，第二波平均负载直接跳到 $`u_{\text{wave2}} = \frac{K}{K - 2} u_0 = 2 u_0`$。运行 `calc/01.py` 算例 2 的完整扫描结果如下：

| 稳态基线利用率 $`u_0`$ | 均匀溢出峰值（$`w=33.3\%`$） | 非对称 POP-B（$`w=60\%`$） | 非对称 POP-C（$`w=25\%`$） | 非对称 POP-D（$`w=15\%`$） | 是否触发 POP-B 过载撤流 | 二级级联残余 2 POP 均载 |
|---:|---:|---:|---:|---:|---|---:|
| 45.0% | 60.00% | 72.00% | 56.25% | 51.75% | 否（安全） | 72.00% |
| 55.0% | 73.33% | 88.00% | 68.75% | 63.25% | 否（安全） | 88.00% |
| 62.5% | 83.33% | 100.00% | 78.12% | 71.88% | 临界边界 | 100.00% |
| 70.0% | 93.33% | 112.00% | 87.50% | 80.50% | 是（触发级联） | 140.00% |
| 75.0% | 100.00% | 120.00% | 93.75% | 86.25% | 是（触发级联） | 150.00% |
| 80.0% | 106.67% | 128.00% | 100.00% | 92.00% | 是（触发级联） | 160.00% |

![非对称吸流把单 POP 安全水位从 75% 压低到 62.5%](assets/01-anycast-bgp-edge-ingress/fig-07.svg)

70.0% 基线这一行是最典型的生产陷阱：按均匀模型看，撤掉 POP-A 后最高也才 93.33%，似乎完全撑得住；但真实非对称吸流把 POP-B 推到 112.00%，触发二级撤路由后，残余 2 座 POP 负载飙至 140.00%，最终演变为整个大区 4 座 POP 连环熄火。因此，Anycast 边缘容量规划不能按全区总量除以节点数计算，而应通过定期在低峰演练中实测每座 POP 的真实溢出权重矩阵 $`W`$（见 [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md)），并把该大区安全水位锚定在 $`1 / (1 + \max_{i,j} w_{ij})`$ 之下并再留 10% 突发余量。

### 4.2 过载入向疏导的三把杠杆：AS-Path Prepending 的失灵与混合溢出架构

当某座 POP 尚未硬件故障，而是因为热点事件、突发直播流量或局部攻击导致链路利用率逼近 85% 时，运维人员需要「部分泄洪」而非「整站撤路由」（整站撤路由反而可能打穿邻近节点）。边缘侧可用的入向流量调控手段分为三类，效果与确定性差异巨大：

1. **AS-Path Prepending（重复压入自身 ASN）**：最直观也最容易被高估。通过在某座 POP 对上游宣告时重复压入自身 ASN（如 `prepend 64512 64512`），企图拉长路径让部分远端 AS 改选其他 POP。但 Marcos 等人在 ACM IMC 2020 的大规模测量揭示了它的残酷现实：全球超过 25% 的 IPv4 前缀使用了 AS-Path Prepending，但其中超过 18% 的已填充前缀包含冗余无效的填充，约 6,000 个自治系统的 Prepending 根本没有达成任何入向流量工程目标，反而因为人为拉长合法路径而扩大了被恶意路由劫持的攻击面[[20]](https://doi.org/10.1145/3419394.3423642)。根本原因在于 RFC 4271 选路顺序中 `LOCAL_PREF` 排在 `AS_PATH` 之前——只要上游或眼球 ISP 把某条对等口设为更高 `LOCAL_PREF`，本端压入 10 次 ASN 也挪不走一个字节；反之，若恰好越过某条跳数临界线，又可能瞬间把 60% 流量一次性甩给邻居，缺乏渐进可控性。
2. **上游 Action Community 与定向邻居撤流**：主流 Tier-1 与 IXP Route Server 提供标准化的 BGP 动作社区（例如请求上游在其网内将本路由 `LOCAL_PREF` 降为备份档、或仅对特定地区邻居抑制重宣告 `NO-ANNOUNCE`）。这种手段直接作用于对端的第 1 步选路权重，秒级生效且可控性强，但各家上游社区号互不统一，需要事先通过自动化模板与白名单核验，并做好路由策略隔离。
3. **Anycast + DNS 混合溢出（Multi-Prefix Anycast）**：大型边缘平台（如 Cloudflare、Fastly、大型云 CDN）的主流稳态架构，是同时持有多个 `/24` Anycast 前缀块——例如一套全球全节点宣告的「主前缀」，以及若干套刻意剔除热点/高压 POP 的「溢出前缀」。平时 DNS 返回主前缀；当某座 POP 接近 75% 容量红线时，全局调度器按地区、运营商或业务域名粒度，以 1%–5% 的步进将部分域名的 DNS 响应切向不含该高压 POP 的溢出前缀。既能实现百分比级精准削峰，又不触发任何 BGP 震荡，且万一节点真故障，Anycast 自身仍保留秒级 BGP 兜底收敛能力（DNS 侧 TTL 残留算术见 [EDGE-02](./02-dns-global-traffic-routing.md)）。

![过载疏导优先用社区标签与 DNS 协同而非无限加长 AS](assets/01-anycast-bgp-edge-ingress/fig-08.svg)

### 4.3 局部弃载与 RFC 7999 黑洞社区的安全边界

如果突发流量规模（例如大规模应用层或传输层洪泛）超出了区域内所有邻近 POP 的总余量，继续试图把过载 POP 撤出路由只会把全区拖进第 4.1 节的级联雪崩。此时正确的防线是「原地保底、局部弃载」（参见 [SRE-Control CTL-06](https://zyaochen.github.io/sre-control/06-load-shedding/)）：

- **主机侧 XDP 优先级丢弃**：在内核协议栈之前直接丢弃异常报文与低优先级探针，保护已建立的高优先级核心连接与健康检查端口不被打死——切忌让健康检查端点和业务流量共享同一条无隔离的拥塞队列，否则过载会伪装成宕机触发误撤路由。
- **慎用 RFC 7999 `BLACKHOLE` 社区（`65535:666`）**：RFC 7999 将 `65535:666`（`0xFFFF029A`）标准化为通知上游在边界直接丢弃发往某前缀流量的黑洞社区，仅用于极端 DDoS 攻击下针对单一被攻击 IP（通常为 `/32` 或特定隔离 VIP）保护骨干链路不被打满[[7]](https://datatracker.ietf.org/doc/html/rfc7999)。面向多租户共享的 Anycast `/24` 生产前缀误挂 `65535:666`，等同于主动把该段承载的全部合法业务在全球入口处静默黑洞，自动化脚本中应对共享 Anycast 前缀硬编码禁止挂载 `65535:666`。

---

## 第 5 章 · 典型故障与公开事故：当 BGP 配置重排与自动自撤击穿全球边缘

公网边缘路由之所以在 SRE 体系中风险等级最高，是因为它天然绕过应用层的灰度发布、微服务熔断与单机房隔离：一条写反顺序的路由策略、一次缺乏底线保护的自动健康撤流，都能在数十秒内抹平数十座数据中心的物理冗余。本章对照三起拥有官方详尽复盘的公开事故与一组按机制构造的级联雪崩示意，逐一还原从触发点到放大的完整链路。

![三次 BGP 边缘事故均由配置重排或全局自撤放大成全网中断](assets/01-anycast-bgp-edge-ingress/fig-09.svg)

### 5.1 【公开事故】2022-06-21 Cloudflare 19 座核心机房 BGP 策略重排事故

2022 年 6 月 21 日 `06:27 UTC` 至 `07:42 UTC`（全量恢复历时 75 分钟，首座机房于 `06:58 UTC` 恢复），Cloudflare 遭遇波及 19 座最繁忙数据中心的严重中断[[13]](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/)。官方复盘披露，这 19 座机房仅占全网站点数的 4%，却承载了全球 50% 的总 HTTP 请求量。

- **触发与根因机制**：此前 18 个月，Cloudflare 正将最繁忙站点升级为多机房集群架构（Multi-Colo PoP, MCP）。事故当天为统一站点本地前缀的 BGP 信息社区标签，团队向脊路由器推送策略变更，却在生成配置时意外将兜底拒绝项 `REJECT-THE-REST` 排在了放行宣告项 `4-ADV-SITE-LOCALS` 与 `6-ADV-SITE-LOCALS` 之前。
- **双重失效放大**：策略提交后，19 座 MCP 站点立即停止宣告站点本地前缀（外层 Anycast 客户前缀项仍位于拒绝项之前），既切断了边缘服务器回源与团队直连机房的路径，又让依赖站点本地前缀做跨机转发的 `Multimog`（Unimog 变体）失灵，小计算簇被迫承受与大计算簇同等的流量冲击。路由撤回同时切断常规远程访问，团队改走带外通道修复，并行回滚一度互相覆盖拉长了恢复时间。
- **护栏缺口**：虽然发布存在分阶段灰度，但 MCP 站点全被排在最后一批，前期灰度未覆盖故障分支；事后 Cloudflare 改造为不依赖语句排列顺序的宣告架构，并引入针对 MCP 的专属校验与 `commit-confirm` 自动回滚。

### 5.2 【公开事故】2021-10-04 Meta / Facebook 骨干断连引发全球 DNS BGP 自动撤路由事故

2021 年 10 月 4 日，Facebook（现 Meta）旗下全系服务从公网消失逾 5 小时。Cloudflare 的外部 BGP 与 `1.1.1.1` 观测记录显示，其于 `15:51 UTC` 因 Facebook 域名返回 `SERVFAIL` 立案，直到 `21:00 UTC` 才监测到 BGP 活动恢复并于 `21:17 UTC` 达重宣告峰值[[16]](https://blog.cloudflare.com/october-2021-facebook-outage/)。次日 Meta 基础设施副总裁 Santosh Janardhan 发布的官方复盘还原了全链路自锁过程[[15]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)：

- **维护命令与审计缺陷**：例行骨干维护中，一条旨在评估全球骨干容量的命令意外切断了所有数据中心的骨干光纤连接；本应拦截高危指令的内部审计工具因软件缺陷未能阻止执行。
- **健康撤路由引发全网蒸发**：边缘设施上的权威 DNS 服务器按常规逻辑检测与主数据中心的连通性，一旦失联便自动撤回自身 BGP 路由。全球骨干同时断开后，所有权威 DNS 服务器一致宣告自身不健康并撤回 BGP 宣告——尽管服务器硬件完好，互联网却彻底失去了访问它们的路由。
- **恢复通道共模锁死与防浪涌**：主网络与带外远程访问双双断开，DNS 全灭令依赖内部域名的排障工具失效，工程师不得不亲赴物理高加固机房解锁修改路由器。骨干恢复后，因单座数据中心掉载达数十兆瓦（tens of megawatts），团队依托长期「Storm」演练经验分批缓慢放量，防止电力浪涌与冷缓存回源击穿刚恢复的集群。

### 5.3 【公开事故】2020-07-17 Cloudflare 亚特兰大骨干路由策略误吸全网流量事故

2020 年 7 月 17 日 `21:12 UTC` 至 `21:39 UTC`（持续 27 分钟），Cloudflare 全球流量下降约 50%，波及北美、欧洲与南美连接私有骨干网的 19 座 POP，未接入骨干的其他站点正常运转[[14]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)。

- **根因与止血**：`20:25 UTC` 纽瓦克（EWR）至芝加哥（ORD）骨干链路故障引发亚特兰大（ATL）至华盛顿特区（IAD）拥塞。`21:12 UTC` 工程师在亚特兰大路由器疏导拥塞时停用了前缀列表却保留了整条策略规则，无过滤条件的新规则将全部路由重宣告至私有骨干网，导致全网骨干流量涌向亚特兰大并打垮该节点；`21:39 UTC` 禁用亚特兰大路由器后恢复。
- **护栏补齐**：Cloudflare 立即全局锁定本地服务器路由的 BGP `LOCAL_PREF`，并在所有骨干 BGP 会话部署 `maximum-prefix` 熔断上限，避免单个失控路由器拉黑全网（常规对等优先用前缀列表过滤，`maximum-prefix` 作为会话兜底熔断）。

### 5.4 【示意】区域 4-POP 非对称溢出级联雪崩与单点探针误撤场景

以下为按机制构造的示意场景，数字为算例（源自 `calc/01.py` 算例 2 与算例 5），不对应任何特定组织。

某全球内容平台在欧洲部署了 4 座同构 Anycast POP（POP-A 至 POP-D，单座 100 Gbps），各节点配单点 HTTP 健康探针（2.0 s × 3 失败自动向 BIRD 发送 `WITHDRAW`），并按均匀 $`N-1`$ 规则把容量告警线设在 75.0%。

- **触发与级联**：大型直播晚高峰期间，4 座 POP 稳态负载均为 70.0%（区域总流量 280 Gbps），按均匀模型单站故障后均载 93.33% 看似安全。`19:42` 时 POP-A 本地交换机发生 7 s 微突发丢包，单点探针 6.0 s 内连续失败 3 次即撤回公网 `/24` 前缀。因 POP-B 与 POP-A 共享大型 IXP，POP-B 承接了 60% 溢出流量（42 Gbps），15 s 收敛后冲上 112.0 Gbps（112.0%）；业务拥塞拖垮同队列健康探针，6 s 后 POP-B 也触发自撤，残余 POP-C/D 以 200 Gbps 总容量面对 280 Gbps 流量（均载 140.0%），1 分钟内整区瘫痪。
- **根治对照**：按实测 60% 非对称权重将单站安全红线压至 62.5% 并用 DNS 混合前缀削峰、探针改独立队列 + 2-of-3 多数决（月误撤从 1,620.0 次降至 0.1519 次）、控制器硬编码区域 75% 活跃底线冻结自撤，即可在第一跳截断雪崩。

---

## 第 6 章 · Runbook：Anycast 路由、ECMP 与 POP 过载排障检查清单

值班面对「单区延迟陡增」「全站 TCP 重置突增」「单 POP 撤流引发邻近节点告急」三类高频告警时，按以下 12 项清单自公网向主机、自只读定界向可控止血依次执行。

- [ ] **检查项 1 · 核验全球公网路由可见性与吸流区漂移**：使用 RIPE Stat API 或 `mtr -rwzbc 100 <anycast_vip>` 核查问题地区 ISP 的实际落地 POP 与 AS-Path；若单区 RUM RTT 较本地光纤下界放大超 3 倍或超过 100 ms 且跨洲中转，判定为长号绕路，对远端抢流 POP 挂定向降权社区或切入区域前缀。
- [ ] **检查项 2 · 核查 RPKI ROA 状态与 RTR 缓存同步**：执行 `birdc show protocols rpki1` 与 `birdc 'show route table master4 where roa_check(r4, net, bgp_path.last) = ROA_INVALID'`（或 FRR `vtysh -c "show rpki cache-connection"`）；若生产前缀（含应急 `/24`）出现 `Invalid` 或 RTR 断开超 300 s，暂停拆细与发布，先恢复 ROA 与缓存同步。
- [ ] **检查项 3 · 校验 BGP 会话、`maximum-prefix` 与策略顺序**：执行 `vtysh -c "show bgp summary"` 与 `vtysh -c "show bgp ipv4 unicast neighbors <peer_ip> advertised-routes"`；若核心 POP 宣告前缀为 0、邻居接收路由逼近 `maximum-prefix` 80%、或策略 diff 中 `REJECT`/`DENY` 越位到放行项前，立即触发 `commit-confirm` 回滚并阻断后续批次。
- [ ] **检查项 4 · 计划下线前核验 RFC 8326 优雅撤路由与排空水位**：下线前先执行 FRR `bgp graceful-shutdown`（或 BIRD 挂 `(65535, 0)`），配合 `ss -s` 观测；确认新建连接速率回落至基线 1% 以下且完成排空窗口（短连接 ≥ 60 s、长连接 ≥ 180 s 并下发 `GOAWAY`）后再发正式 `WITHDRAW`。
- [ ] **检查项 5 · 检查健康探针多数决与撤路由震荡频率**：查 ExaBGP/BIRD 日志与 `exabgpcli show adj-rib out` 过去 30 分钟的宣告切换次数；若单 POP 10 分钟内发生 ≥ 2 次撤回重宣告或仍为单点探针，立即冻结自动撤流转人工接管，并排查本地微突发与探针队列隔离。
- [ ] **检查项 6 · 校验全球与大区活跃 POP 熔断底线**：核对全网健康控制面存活节点占比；一旦任一大区存活 POP 跌破 75%（如 4 留 3 且第 2 座告急），立即触发 Fail-Static 冻结自动撤路由，改走本机 XDP 弃载，防止全网入口自锁蒸发。
- [ ] **检查项 7 · 排查 POP 内 ECMP 抖动与 TCP RST 突增**：在边缘主机跑 `nstat -az TcpOutRsts` 并在 ToR 查 `show ip route <anycast_vip>` 下一跳数；若 1 分钟内 `TcpOutRsts` 较基线跃升超 5 倍且恰逢节点数变动，立即暂停滚动发布并核查是否退化为纯路由器取模 ECMP。
- [ ] **检查项 8 · 校验 XDP / Maglev 查表一致性与双槽代转健康度**：执行 `bpftool prog show` 与 `bpftool map dump name maglev_table` 核对同 POP 各节点查表版本哈希；若节点间查表漂移超 5 s 或备槽 GUE 代转丢包率超 0.1%，立即回滚权重推送并恢复双槽 TTL 窗口。
- [ ] **检查项 9 · 核查 QUIC Connection ID 路由与 UDP 降级比例**：观测 `ss -uapn | grep :443` 及 QUIC Stateless Reset 指标；若单 POP 无状态重置率超 0.5% 或客户端大面积回退 TCP，立即核对 XDP CID 偏移解析规则与集群 CID 编码密钥同步状态。
- [ ] **检查项 10 · 核算单 POP 过载水位与非对称溢出安全裕度**：采集全区各 POP 实时带宽、PPS 与 CPU，代入 `python3 calc/01.py` 实测矩阵 $`u_{\text{crit}} = 1 / (1 + w_{\max})`$；若任意 POP 突破非对称红线（如 62.5%）或逼近 80%，立即启动 DNS 混合溢出前缀按 5% 步进削峰，避免过载时整站撤路由击穿邻站。
- [ ] **检查项 11 · 检查 AS-Path Prepending 与黑洞社区防误配**：执行 `vtysh -c "show bgp ipv4 unicast <prefix>"`，核验不存在超 3 跳的无效 Prepending，并确认共享多租户 Anycast `/24` 前缀未挂载 RFC 7999 `65535:666` 黑洞社区；若误挂立即移除并通知上游核销。
- [ ] **检查项 12 · 核验带外管理通道独立性与应急回滚可达性**：重大 BGP 变更前，实测经独立于生产 Anycast、私有骨干与生产 DNS 的纯 IP 带外通道（独立管理 ASN + 跳板机 + 串口）登录核心 POP 路由器；若任意核心 POP 无法在 5 分钟内完成带外只读登录，推迟高危 BGP 变更。

---

## 延伸阅读

- **本书相邻篇目**：
  - [EDGE-02｜全球接入与路由｜DNS 全球流量调度：TTL 残留算术、EDNS0 ECS 偏差、递归缓存污染与 DoH/DoT 影响](./02-dns-global-traffic-routing.md)：衔接本篇第 4.2 节的 Anycast + DNS 混合溢出，拆解 TTL 残留曲线、运营商 TTL Clamping 与 ECS 调度精度。
  - [EDGE-03｜全球接入与路由｜多 CDN 融合与实时切换：健康探测防震荡、权重收敛闭环与单商退化逃逸](./03-multi-cdn-orchestration.md)：在单厂商 BGP 控制面整体失灵（如第 5 章案例）时，如何跨多商完成防震荡逃逸切换。
  - [EDGE-04｜全球接入与路由｜边缘 TLS 卸载与 QUIC/HTTP/3：会话票据轮换、0-RTT 重放护栏与弱网传输退化](./04-edge-tls-quic-http3.md)：深入本篇第 3.4 节提到的边缘 QUIC 协议栈、连接标识与 TLS 会话票据同步。
  - [EDGE-20｜边缘可观测与经济性｜全球边缘混沌演练与整网逃逸：单 POP 黑洞、源站断连、多商切流与全冷缓存恢复](./20-edge-chaos-pop-evacuation-drill.md)：如何安全实施单 POP 黑洞演练并实测真实非对称溢出权重矩阵 $`W`$。
- **兄弟书稿对照**：
  - [SRE-Network NET-11｜互联网边界与全局调度：自治系统、Peering、BGP 劫持泄露、Anycast 与 GSLB](https://zyaochen.github.io/sre-network/11-internet-bgp-anycast/)：底层 AS 商业生态、RFC 4271 六步选路、RPKI `maxLength` 与 ASPA 防泄露底座。
  - [SRE-Network NET-02｜IP 路由与 ECMP](https://zyaochen.github.io/sre-network/02-ip-routing-ecmp/) 与 [NET-03｜TCP 拥塞控制](https://zyaochen.github.io/sre-network/03-tcp-congestion/)：深入路由器对称哈希与长肥管道拥塞算法原理。
  - [SRE-Network NET-07｜数据中心 BGP 与 BFD](https://zyaochen.github.io/sre-network/07-dc-bgp-bfd/)：机房内部脊叶 eBGP 与百毫秒级 BFD 故障检测。
  - [SRE-Control CTL-06｜弃载与过载保护](https://zyaochen.github.io/sre-control/06-load-shedding/) 与 [CTL-20｜全局切流控制论闭环](https://zyaochen.github.io/sre-control/20-global-traffic-shift-control/)：从控制论视角统一分析健康滞回、冷却期与过载弃载。
  - [SRE-Platform PLT-19｜云厂商故障逃逸](https://zyaochen.github.io/sre-platform/19-cloud-provider-outage-evacuation/)：区域级逃逸与带外控制面独立性设计。

---

## 参考文献

[1] J. Abley, K. Lindqvist. Operation of Anycast Services (RFC 4786, BCP 126) (2006) [https://datatracker.ietf.org/doc/html/rfc4786](https://datatracker.ietf.org/doc/html/rfc4786)

[2] D. McPherson, D. Oran, D. Thaler, E. Osterweil. Architectural Considerations of IP Anycast (RFC 7094) (2014) [https://datatracker.ietf.org/doc/html/rfc7094](https://datatracker.ietf.org/doc/html/rfc7094)

[3] Y. Rekhter, T. Li, S. Hares. A Border Gateway Protocol 4 (BGP-4) (RFC 4271) (2006) [https://datatracker.ietf.org/doc/html/rfc4271](https://datatracker.ietf.org/doc/html/rfc4271)

[4] P. Francois, B. Decraene, C. Pelsser, K. Patel, C. Filsfils. Graceful BGP Session Shutdown (RFC 8326) (2018) [https://datatracker.ietf.org/doc/html/rfc8326](https://datatracker.ietf.org/doc/html/rfc8326)

[5] R. Bush, R. Austein. The Resource Public Key Infrastructure (RPKI) to Router Protocol, Version 1 (RFC 8210) (2017) [https://datatracker.ietf.org/doc/html/rfc8210](https://datatracker.ietf.org/doc/html/rfc8210)

[6] P. Mohapatra, J. Scudder, D. Ward, R. Bush, R. Austein. BGP Prefix Origin Validation (RFC 6811) (2013) [https://datatracker.ietf.org/doc/html/rfc6811](https://datatracker.ietf.org/doc/html/rfc6811)

[7] T. King, C. Dietzel, J. Snijders, G. Doering, G. Hankins. BLACKHOLE Community (RFC 7999) (2016) [https://datatracker.ietf.org/doc/html/rfc7999](https://datatracker.ietf.org/doc/html/rfc7999)

[8] D. Thaler, C. Hopps. Multipath Issues in Unicast and Multicast Next-Hop Selection (RFC 2991) (2000) [https://datatracker.ietf.org/doc/html/rfc2991](https://datatracker.ietf.org/doc/html/rfc2991)

[9] J. Iyengar, M. Thomson. QUIC: A UDP-Based Multiplexed and Secure Transport (RFC 9000) (2021) [https://datatracker.ietf.org/doc/html/rfc9000](https://datatracker.ietf.org/doc/html/rfc9000)

[10] D. E. Eisenbud, C. Yi, C. Contavalli, C. Smith, R. Kononov, E. Mann-Hielscher, A. Cilingiroglu, B. Cheyney, W. Shang, J. D. Hosein. Maglev: A Fast and Reliable Software Network Load Balancer (USENIX NSDI 2016) [https://www.usenix.org/conference/nsdi16/technical-sessions/presentation/eisenbud](https://www.usenix.org/conference/nsdi16/technical-sessions/presentation/eisenbud)

[11] D. Wragg (Cloudflare). Unimog - Cloudflare's edge load balancer (2020) [https://blog.cloudflare.com/unimog-cloudflares-edge-load-balancer/](https://blog.cloudflare.com/unimog-cloudflares-edge-load-balancer/)

[12] N. Shirokov, R. Dasineni (Engineering at Meta). Open-sourcing Katran, a scalable network load balancer (2018) [https://engineering.fb.com/2018/05/22/open-source/open-sourcing-katran-a-scalable-network-load-balancer/](https://engineering.fb.com/2018/05/22/open-source/open-sourcing-katran-a-scalable-network-load-balancer/)

[13] Cloudflare. Cloudflare outage on June 21, 2022 (2022) [https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/)

[14] Cloudflare. Cloudflare outage on July 17, 2020 (2020) [https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)

[15] S. Janardhan (Engineering at Meta). More details about the October 4 outage (2021) [https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)

[16] Cloudflare. Understanding How Facebook Disappeared from the Internet (2021) [https://blog.cloudflare.com/october-2021-facebook-outage/](https://blog.cloudflare.com/october-2021-facebook-outage/)

[17] M. Calder, A. Flavel, E. Katz-Bassett, R. Mahajan, J. Padhye. Analyzing the Performance of an Anycast CDN (ACM IMC 2015) [https://doi.org/10.1145/2815675.2815717](https://doi.org/10.1145/2815675.2815717)

[18] Z. Li, D. Levin, N. Spring, B. Bhattacharjee. Internet Anycast: Performance, Problems, & Potential (ACM SIGCOMM 2018) [https://doi.org/10.1145/3230543.3230547](https://doi.org/10.1145/3230543.3230547)

[19] T. Koch, E. Katz-Bassett, J. Heidemann, M. Calder, C. Ardi, K. Li. Anycast in Context: A Tale of Two Systems (ACM SIGCOMM 2021) [https://doi.org/10.1145/3452296.3472891](https://doi.org/10.1145/3452296.3472891)

[20] P. Marcos, L. Prehn, L. Leal, A. Dainotti, A. Feldmann, M. Barcellos. AS-Path Prepending: there is no rose without a thorn (ACM IMC 2020) [https://doi.org/10.1145/3419394.3423642](https://doi.org/10.1145/3419394.3423642)

[21] M. Mathis, J. Semke, J. Mahdavi, T. Ott. The Macroscopic Behavior of the TCP Congestion Avoidance Algorithm (ACM SIGCOMM CCR 1997) [https://doi.org/10.1145/263932.264023](https://doi.org/10.1145/263932.264023)

[22] FRRouting. FRR BGP User Guide (2026) [https://docs.frrouting.org/en/latest/bgp.html](https://docs.frrouting.org/en/latest/bgp.html)

[23] CZ.NIC. BIRD Internet Routing Daemon 2.x User's Guide — Protocols (BGP / BFD / RPKI) (2026) [https://bird.network.cz/?get_doc&v=20&f=bird-6.html](https://bird.network.cz/?get_doc&v=20&f=bird-6.html)

[24] Exa-Networks. ExaBGP: The BGP swiss army knife of networking (2026) [https://github.com/Exa-Networks/exabgp](https://github.com/Exa-Networks/exabgp)

---

[目录](./README.md) · 下一篇：[EDGE-02｜全球接入与路由｜DNS 全球流量调度：TTL 残留算术、EDNS0 ECS 偏差、递归缓存污染与 DoH/DoT 影响](./02-dns-global-traffic-routing.md)
