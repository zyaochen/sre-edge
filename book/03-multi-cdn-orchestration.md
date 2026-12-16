# EDGE-03｜全球接入与路由｜多 CDN 融合与实时切换：健康探测防震荡、权重收敛闭环与单商退化逃逸

> **一句话**：接两家 CDN 并不自动等于四个九或五个九——决定多 CDN 逃逸成败的从来不是纸面并联公式，而是共模依赖剥离、带滞回与冷却期的权重收敛闭环、常驻温热流量护源，以及不依赖主 CDN 仪表盘的独立逃逸控制面。
>
> 🎯 **这篇文档解决什么问题**：把以下四个线上高频反直觉现象拆透并给出可验证的定量护栏：1）花双倍预算接了主备两家 CDN，单商全局故障时把 100% 流量瞬间切过去，结果备商冷缓存把自家源站当场打挂；2）为了追求更快切流，把多 CDN 健康探针缩到秒级、看到延迟差 10 ms 就全量切向另一商，结果一次 60 秒局部抖动演变成持续 21 次全网来回翻转的极限环震荡；3）签了双 CDN 却把权威 DNS、TLS 证书与路由配置仍托管在主商仪表盘，主商控制面失联时根本点不动切换开关；4）平时把备商留在 0% 冷备，真到故障切换才发现缓存键、WAF 阈值与回源超时已经漂移了半年，切过去比不切还糟。
>
> 使用方式：第 1 章讲单商共模风险与并联可用性上限；第 2 章拆解 DNS、HTTP 302 与端侧 SDK 三层调度面的 RTO 边界；第 3 章用控制论方法讲健康探测、滞回防震荡与安全规则闸门；第 4 章定量核算冷缓存回源浪涌、跨商配置语义对齐与多商保底/突发账单算术；第 5 章复盘 2021–2025 年三起官方公开事故与一起冷备切流示意推演；值班排障可直接翻到第 6 章 Runbook。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **共模故障直接吃掉三个数量级的纸面可用性**：单商 CDN 按 99.95%（年停机 `262.80 min`）计算，双商理想并联在纸面上能把 CDN 层停机压到 `0.13 min/年`（`99.99998%`），但只要仍共用单一源站（`99.99%`）、单一权威 DNS（`99.99%`）和同源配置推送（`99.995%`），端到端实际停机仍高达 `131.52 min/年`（`99.97498%`）；只有把权威 DNS 拆成独立双商并隔离配置变更域，端到端停机才收敛到 `52.70 min/年`（`99.98997%`，见算例 1）。
- **单商同构软件栈与控制面断电是高频真实风险**：Fastly 2021 年 6 月 8 日一次合法客户配置触发潜伏近一个月的软件缺陷，导致全球 85% 网络返回错误，49 分钟内 95% 网络恢复正常 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)；Cloudflare 2023 年 11 月 2 日因 PDX-04 断电导致客户控制面与日志分析中断逾 6 小时（至 17:57 UTC 恢复大部，11 月 4 日 04:25 UTC 完结）[[2]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)；2025 年 11 月 18 日又因 ClickHouse 权限变更令 Bot Management 特征文件翻倍突破 200 项上限，引发 FL2 代理全局 HTTP 5xx 持续逾 3 小时 [[3]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **排空延迟高于探测延迟并主导 DNS 切换上限**：标准 60 s TTL 的 DNS 切流端到端 P95 RTO 为 `255.0 s`，其中仅递归缓存排空就占 `180.0 s`（`70.6%`）；引入 5 区域集群数据面共识的 AWS Route 53 ARC [[6]](https://docs.aws.amazon.com/r53recovery/latest/dg/introduction-regions-routing.html) 与 30 s TTL 可压到 `135.0 s`；只有上移到 HTTP 302/清单调度（约 `45.0 s`）或端侧 SDK 多域兜底（约 `8.5 s`），才能突破递归缓存的物理地板（见算例 4）。
- **无滞回的激进自动切流比不切更危险**：在存在 1 个控制周期（`30 s`）感知滞后与单商负载-延迟耦合的闭环中，看到 `ΔP95 > 10 ms` 就直接切 90% 权重，会把一次 60 s 短抖动放大成连续 `21` 次全网翻转、峰值延迟冲到 `171.0 ms`；加上 `20 ms` 滞回死区、`0.10` 单步限幅与 `60 s`（2 周期）冷却期后，翻转收敛为 `1` 次、峰值压在 `137.5 ms`（见算例 3）。
- **纯冷备切流容易打穿源站，常驻 20% 温热双活才是护源底线**：`200,000 QPS` 总流量下（稳态 CHR `95%`、稳态回源 `10,000 QPS`、源站安全红线 `35,000 QPS`），冷备 100% 瞬切瞬间产生 `170,000 QPS`（`17.0×` 稳态、`4.86×` 过载）；即便按 `10% → 30% → 60% → 100%` 每阶段 `180 s` 阶梯放量，60% 阶段峰值仍冲到 `70,350.7 QPS`（`7.04×`）；只有平时让备商承担 `20%` 温热流量维持 `88%` 缓存命中，全量接管峰值才落在 `24,000 QPS`（`2.40×`，见算例 2）。

本篇在全书四个核心维度上承上启下：在路由与收敛维度上，把 EDGE-01 的单商 Anycast 与 EDGE-02 的 DNS TTL 约束整合成跨厂商的全局逃逸闭环；在命中与护源维度上，量化冷备切流对源站造成的非线性回源浪涌，衔接 EDGE-05 的 Origin Shield 与 EDGE-07 的请求合并；在端网与体验维度上，比较 DNS、HTTP 302 与端侧 SDK 三层调度的切流黑窗；在经济与韧性维度上，用保底带宽与故障突发成本模型说明双活 50/50 与三活 40/35/25 如何在可靠性与年度账单之间取得平衡，衔接 EDGE-19 的 95 计费 FinOps 与 EDGE-20 的全网逃逸演练。

![多 CDN 调度闭环需在感知、决策、执行与护源四层解耦](assets/03-multi-cdn-orchestration/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 为什么双 CDN 仍经常一起挂或切不走 | 单商同构软件/控制面共模、并联可用性上限 | `dig`、多权威 NS 巡检 |
| 第 2 章 | DNS、HTTP 302 与端侧多域各自能切多快 | 权威加权/ARC 5 区域集群、清单改写、端侧熔断 | AWS ARC CLI、Cloudflare LB API |
| 第 3 章 | 为什么自动多 CDN 越切越抖甚至全摘光 | 多点探测仲裁、EWMA、滞回/限步长、ARC 安全规则 | Route 53 Health Check、Fastly VCL Probe |
| 第 4 章 | 切过去为何打挂源站、为何账单翻倍 | 冷缓存预热曲线、跨商配置漂移矩阵、保底/突发算术 | `calc/03.py`、Origin Shield、IaC Diff |
| 第 5 章 | 真实单商全局故障和冷备雪崩长什么样 | Fastly 2021、Cloudflare 2023/2025 复盘与示意推演 | 官方 Postmortem、BGP/RUM 交叉验证 |
| 第 6 章 | 值班收到单商 5xx 告警如何 5 分钟止血 | 12 项量化检查清单、阶梯逃逸与防全关闸门 | `dig`、`curl`、ARC/DNS API |

---

## 第 1 章 · 单商共模边界与多 CDN 可用性算术

单家头部 CDN 在全球拥有数百座 POP，但这并不意味着它具备跨控制面的故障隔离域。商业 CDN 为了降低研发与运维复杂度，往往在全网节点运行同一套代理二进制、共享同一条全球配置广播总线、依赖同一套核心数据中心承载客户控制面与日志聚合。EDGE-01 拆解了单商 BGP 路由策略失误带来的区域或全网黑洞，而在应用层与控制面，软件缺陷、配置毒丸（Poison Pill）与控制面供电中断会在几分钟内横扫同一厂商的全部 POP。

### 1.1 单商 CDN 的三类全网级失效模式

工程复盘反复暴露出单商边缘架构的三条隐蔽共模路径：

- **同构数据面软件与配置毒丸**：所有 POP 运行相同的反向代理与边缘规则引擎，一旦某个合法配置组合或每 5 分钟同步一次的全局特征文件触发内存边界越界或未捕获异常，全网节点会在一次推送周期内同步崩溃。2021 年 6 月 8 日 Fastly 事故中，5 月 12 日已上线的软件缺陷在特定客户配置下发瞬间让全球 85% 网络返回错误 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)；2025 年 11 月 18 日 Cloudflare 事故中，Bot Management 特征文件翻倍突破 200 项预分配上限，直接触发新一代 Rust 代理 `FL2` 线程 `Result::unwrap()` 恐慌并向全球返回 HTTP 5xx [[3]](https://blog.cloudflare.com/18-november-2025-outage/)。这两类故障在单商内部无法靠增加 POP 数量或跨洲 Anycast 规避。
- **控制面与数据面耦合导致的盲飞窗口**：即便边缘数据面仍在正常工作，一旦客户控制台、配置 API 或权威 DNS 托管在故障厂商的控制面集群内，值班团队就失去修改权重、吊销泄露密钥、调整 WAF 规则和执行故障切流的唯一入口。2023 年 11 月 2 日 Cloudflare PDX-04 数据中心断电期间，虽然核心 CDN 与安全数据面继续转发流量，但控制面与日志分析中断超 6 小时，依赖该控制台执行变更的业务在故障窗口内无法实施任何在线处置 [[2]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)。
- **区域互联劣化与运营商偏向**：即便没有全局事故，某家 CDN 在特定国家或特定 ISP 的对等互联（Peering）拥塞、海缆绕行或边缘节点限速，也会让局部地区用户的首字节时间（TTFB）与卡顿率明显高于另一家 CDN。Conviva 对超过 2 亿次互联网视频会话的实测（SIGCOMM 2012）表明，仅靠动态择优选择 CDN，常态下即可将平均卡顿率降低最高 2 倍，极端网络拥塞场景下可降低超过 1 个数量级（10 倍以上）[[18]](https://doi.org/10.1145/2342356.2342431)。

### 1.2 算例 1：并联可用性幻觉与共模依赖上限

很多架构评审把多 CDN 的收益写成简单的独立并联公式：若单商 CDN 年可用性为 $`A_{\mathrm{cdn}} = 99.95\%`$（不可用度 $`U_{\mathrm{cdn}} = 5 \times 10^{-4}`$，年停机 $`262.80\text{ min}`$），两家独立并联后的不可用度在纸面上是：

$$
U_{\mathrm{cdn,2}} = U_{\mathrm{cdn,A}} \times U_{\mathrm{cdn,B}} = (5 \times 10^{-4})^2 = 2.5 \times 10^{-7}
$$

换算成年度期望停机只有 $`0.13\text{ min}`$（约 8 秒，可用性 $`99.99998\%`$，精确值 $`99.999975\%`$）。但真实请求链路是串联系统：用户需要先经权威 DNS 解析，再经 CDN 边缘节点，回源未命中时还要访问后端源站；同时如果两家 CDN 由同一条 CI/CD 流水线同时推送相同的错误 VCL/规则或过期 TLS 证书，还会引入配置共模不可用度 $`U_{\mathrm{cfg}}`$。端到端可用性受串联环节的最短木板支配：

$$
A_{\mathrm{total}} = (1 - U_{\mathrm{cdn,eff}})(1 - U_{\mathrm{origin}})(1 - U_{\mathrm{dns}})(1 - U_{\mathrm{cfg}})
$$

按 `calc/03.py` 算例 1 的示意参数（1 年 = $`525,600\text{ min}`$，单商 CDN $`99.95\%`$、源站 $`99.99\%`$ 即 $`52.56\text{ min/年}`$、单权威 DNS $`99.99\%`$、同源配置推送共模 $`99.995\%`$ 即 $`26.28\text{ min/年}`$）复算四种架构：

| 架构方案 | 仅 CDN 层停机 (min/年) | 端到端可用性 | 端到端停机 (min/年) | 主要剩余瓶颈 |
|---|---:|---:|---:|---|
| 单 CDN + 单权威 DNS | 262.80 | 99.93001% | 367.86 | 单商 CDN 占 71.4% 停机 |
| 双 CDN + 单 DNS + 同源配置（常见误区） | 0.13 | 99.97498% | 131.52 | 源站 + 单 DNS + 配置共模 |
| 双 CDN + 双权威 DNS + 隔离配置变更 | 0.13 | 99.98997% | 52.70 | 收敛至中心源站自身上限 |
| 理想双商并联（忽略共模的纸面值） | 0.13 | 99.99998% | 0.13 | 脱离真实依赖链 |

![共享源站与单 DNS 控制面把双商理论 0.13 分钟压回 131.5 分钟](assets/03-multi-cdn-orchestration/fig-02.svg)

这张对照表揭示了多 CDN 立项前最常被忽略的工程门槛：如果不把权威 DNS 从主 CDN 剥离成独立双权威（如 Route 53 加另一独立权威，参考 EDGE-02），也不把两家 CDN 的配置发布与证书轮换按时间窗隔离（错开推送两家），花双倍预算建设的双 CDN 只能把年停机从 `367.86 min` 压到 `131.52 min`，距离四个九（`52.56 min`）仍有 2.5 倍差距。只有把单 DNS 和配置共模一并摘掉，双 CDN 的端到端可用性才能真正逼近 `99.98997%`（`52.70 min/年`），此时剩余停机几乎全部由中心源站本身决定。

### 1.3 逃逸控制面的最小独立性清单

多 CDN 落地评审时，可以先画一张依赖反查表，逐项验证「主商完全失联（包括数据面、控制台、API、监控告警与内置权威 DNS 全红）时，切换路径是否仍有任何一跳落在主商上」：

- **域名解析委托独立**：业务域名的 NS 记录至少托管在两家独立权威 DNS 商（例如主域名不托管在主 CDN 的单商 DNS 中），且关键切流 API 的凭证、Terraform State 与执行脚本存放在独立于主 CDN 的灾备控制机或跨云环境。
- **TLS 证书与私钥独立**：主备商的证书签发与自动续期由外部 ACME 编排器统一签发并分别推送，避免主商独占托管证书导致切往备商时无法通过 HTTPS 校验。
- **观测与触发信号独立**：决定是否逃逸的合成探测节点、RUM 上报域名与告警通知链路不经过主 CDN 代理，否则主商全网 503 时连 RUM 上报本身也被截断，仪表盘呈现出「流量跌零但错误率未知」的假象。

---

## 第 2 章 · 三层多 CDN 调度面与端到端 RTO 拆解

确定要接入两家及以上 CDN 后，第一个架构决策是把流量切换的落点放在哪一层。业界落地的多 CDN 调度清晰分为三层：权威 DNS 调度、应用层 HTTP 302 / 清单（Manifest）调度，以及客户端 SDK 内建多域兜底。这三层并非互相替代，而是按业务协议形态与 RTO 预算组合使用。

### 2.1 三层调度架构的工程边界

![三种多 CDN 调度面在收敛速度、改造成本与故障隔离间权衡](assets/03-multi-cdn-orchestration/fig-03.svg)

- **权威 DNS 调度（Weighted / Latency / Geolocation / ARC Failover）**：对业务域名配置多条 CNAME 或 ALIAS 分别指向 CDN-A 与 CDN-B，由权威 DNS 按地区、延迟或动态权重返回对应厂商的接入域名。AWS Route 53 支持加权（Weighted）、延迟（Latency）、主备故障转移（Failover）与地理位置（Geolocation）路由策略 [[5]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/routing-policy.html)；针对需要极高确定性人工或自动化逃逸的关键业务，Amazon Application Recovery Controller（ARC）把路由开关做成部署在五个 AWS 区域的数据面集群，只要集群内多数节点存活即可跨区域达成状态共识并驱动 Route 53 健康检查翻红摘除故障厂商 [[6]](https://docs.aws.amazon.com/r53recovery/latest/dg/introduction-regions-routing.html)。DNS 层的最大优势是对浏览器、第三方爬虫、静态资源和所有协议零改造；短板在于 EDGE-02 详述的递归缓存与运营商 TTL 钳制（TTL Clamping），任何切流动作都逃不开递归排空长尾。
- **HTTP 302 重定向与清单（Manifest）调度**：对于视频点播/直播（HLS `.m3u8` / DASH `.mpd`）、大文件下载或对象分发，客户端先向极轻量的中心调度网关发起一次小请求，网关依据实时 RUM 质量与厂商权重返回指向最优 CDN 域名的 HTTP `302 Found` / `307 Temporary Redirect` [[21]](https://datatracker.ietf.org/doc/html/rfc9110)，或直接在播放清单里把下一个媒体分片 URL 改写为备商域名。Conviva 在 NSDI 2015 公开的 C3 系统每天面向 244 个国家、100 多家内容商处理超过 1 亿次视频会话，采用「建模层与决策层分离」的拆分控制面（Split Control Plane），允许建模状态存在秒级轻微陈旧，从而换取互联网规模下的实时多 CDN 调度扩展性 [[16]](https://www.usenix.org/conference/nsdi15/technical-sessions/presentation/ganjam)；卡内基梅隆大学与 Conviva 在 SIGCOMM 2015 提出的 VDN 进一步通过「中心优化 + 分布兜底」混合控制面，实现 200 ms 级反应速度，平均码率提升 1.7 倍、分发成本减半 [[19]](https://doi.org/10.1145/2785956.2787475)。需要注意，调度网关本身不能托管在被调度的主 CDN 之后，否则会形成自依赖单点。
- **端侧 SDK 多域兜底（Client-Side Multi-Domain Fallback）**：自有移动端 App、桌面客户端或播放器 SDK 在本地维护一份有序主备 CDN 域名表（例如 `cdn-a.example.net`、`cdn-b.example.net`），当单次请求发生建连超时、TLS 握手失败或 HTTP 5xx 时，端侧在秒级内自动将当前请求重试到备用域名并把主域名放进本地短暂熔断窗口。Netflix Open Connect 与大规模移动应用普遍采用类似的客户端选路与后端控制面下发候选列表协同模式 [[20]](https://openconnect.netflix.com/en/appliances/)。它的风险在于版本长尾与静态配置固化（见 EDGE-15）：如果端侧把备商域名硬编码且缺乏服务端下发覆盖能力，一旦某家厂商退役，老版本 App 会在数年内持续撞墙。

### 2.2 算例 4：端到端 P95 切换 RTO 四阶段拆解

一次真实的多 CDN 逃逸远不止点击切换按钮那一刻，端到端把 95% 的用户流量切离故障厂商所需时长（$`\mathrm{RTO}_{P95}`$）由四个串行阶段相加构成：

$$
\mathrm{RTO}_{P95} = T_{\mathrm{detect}} + T_{\mathrm{decide}} + T_{\mathrm{propagate}} + T_{\mathrm{drain},95}
$$

其中 $`T_{\mathrm{detect}}`$ 是多点探针或 RUM 聚合确认故障的时长，$`T_{\mathrm{decide}}`$ 是控制器防抖、安全规则校验或人工审批耗时，$`T_{\mathrm{propagate}}`$ 是权威 DNS 全球同步或调度网关热加载耗时，$`T_{\mathrm{drain},95}`$ 则是已有缓存或会话排空 95% 流量所需时长。按 `calc/03.py` 算例 4 对四种典型方案做定量拆解（各阶段数值均为示意工程基准，ARC 集群传播上限取 15 s 共识参考值 [[6]](https://docs.aws.amazon.com/r53recovery/latest/dg/introduction-regions-routing.html)）：

| 切换架构 | 探测确认 $`T_{\mathrm{detect}}`$ | 决策防抖 $`T_{\mathrm{decide}}`$ | 控制面下发 $`T_{\mathrm{propagate}}`$ | 95% 流量排空 $`T_{\mathrm{drain},95}`$ | 总计 P95 RTO | 排空占比 |
|---|---:|---:|---:|---:|---:|---:|
| 标准 DNS（60 s TTL） | 30.0 s | 15.0 s | 30.0 s | 180.0 s | 255.0 s | 70.6% |
| ARC + 快速 DNS（30 s TTL） | 20.0 s | 10.0 s | 15.0 s | 90.0 s | 135.0 s | 66.7% |
| HTTP 302 / 清单调度 | 15.0 s | 5.0 s | 5.0 s | 20.0 s | 45.0 s | 44.4% |
| 端侧 SDK 多域兜底 | 3.0 s | 0.5 s | 0.0 s | 5.0 s | 8.5 s | 58.8% |

![DNS 排空占切换总 RTO 七成，302 与端侧分别压至 45 秒和 8.5 秒](assets/03-multi-cdn-orchestration/fig-04.svg)

图 4 给出了一个直接指导预算分配的结论：在标准 DNS 切流链路中，`180.0 s` 的递归排空占了 `255.0 s` 总 RTO 的 `70.6%`。哪怕把健康探测从 `30.0 s` 激进压缩到 `3.0 s`，总 RTO 也只缩短了约 10%，却把单次网络抖动触发误切的概率放大了一个数量级。如果业务 SLO 明确要求单商中断在 60 秒内止血，纯 DNS 切流在物理上做不到，只能在播放清单/下载入口引入 HTTP 302 调度（`45.0 s`），或在自有 App 内补上端侧多域兜底（`8.5 s`）。

### 2.3 三层组合的分层防御实践

成熟的大型全球站点通常把三层调度按资源类型分层组合，避免单一机制的盲区：

- **HTML 入口与网页静态资源**：走「双权威 DNS + 30–60 s TTL + ARC 逃逸开关」，优先保证对全网浏览器、搜索引擎与第三方嵌入的零改造兼容，接受 2–4 分钟级 P95 排空窗口。
- **视频播放与大文件分发**：清单（`.m3u8`/`.mpd`）或下载元信息走轻量化 302/清单调度服务（45 s 内切流），而视频分片本身分布在两家及以上温热 CDN，按分片粒度平滑切换。
- **自有移动 App 核心 API 与首屏资源**：客户端 SDK 同时持有主商域名与备商域名，并周期性从独立配置中心刷新优先级；遇到首包超时 3 s 或连续两次 5xx，端侧 8.5 s 内自行完成单请求逃逸，待后端 DNS 完成全局切换后自动合流。

---

## 第 3 章 · 健康探测、防震荡闭环与安全规则闸门

把两家 CDN 接进同一个动态调度器后，最常见的生产事故往往出在切流过度频繁——不该切的时候乱切、切过去之后又立刻切回来，或者探针自身抖动把两家 CDN 同时判死造成全站黑洞。用控制论视角审视，多 CDN 自动切换是一个带测量噪声、观测滞后和非线性负载耦合的负反馈环（通用反馈控制理论可对照 [SRE-Control 第 4 篇](https://zyaochen.github.io/sre-control/04-oscillation-stability/)）。

### 3.1 合成探测与 RUM 双信号融合仲裁

只用数据中心合成探针（Synthetic Probes）决定多 CDN 权重存在两个经典盲区：一是云机房探针走的是高优先级骨干互联，往往测不出居民宽带和移动蜂窝最后一公里的局部丢包；二是探针数量少、路径单一，容易被局部网络抖动误导。

主流商业系统的健康判定都内置了多点共识与连续确认机制：

- **多区域多数决**：AWS Route 53 从全球分布的多个健康检查器同时发起探测（探测间隔可选 `10 s` 或 `30 s`），只有当超过 `18%` 的健康检查器报告端点健康时才维持在线，等于或低于 `18%` 才判定不健康 [[4]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-determining-health-of-endpoints.html)。这一低阈值有意偏保守，用来避免少数地区探测节点断网误摘全球正常的 CDN。
- **连续确认与立即重试分离**：Cloudflare Load Balancing 允许在 API 中独立配置 `consecutive_up` 与 `consecutive_down` 连续达标次数，避免单次超时触发状态翻滚；同时规定超时重试（`retries`）立即发出，而探测间隔（如 `60 s`）仅作用于成功周期之间 [[8]](https://developers.cloudflare.com/load-balancing/monitors/) [[9]](https://developers.cloudflare.com/load-balancing/monitors/create-monitor/)。在动态路由策略（Dynamic Steering）中，Cloudflare 使用指数加权移动平均（EWMA）平滑各区域 RTT 曲线来选择最快池，防止单次毛刺打乱路由 [[10]](https://developers.cloudflare.com/load-balancing/understand-basics/traffic-steering/) [[11]](https://developers.cloudflare.com/load-balancing/understand-basics/traffic-steering/steering-policies/dynamic-steering/)。
- **滑动窗口多数决**：Fastly VCL 后端探测声明（`.probe`）采用「窗口 + 阈值」模型，典型配置如 `.interval = 60s`、`.timeout = 2s`、`.window = 5`、`.threshold = 4`（最近 5 次探测至少成功 4 次才视为健康）[[12]](https://www.fastly.com/documentation/reference/vcl/declarations/backend/)。
- **真机 RUM 交叉印证**：Microsoft 在 NSDI 2018 公开的 **Odin** 全球 CDN 测量体系通过终端侧主动测量与客户端反馈，持续评估不同 CDN 接入点在各 ASN 与地区下的真实性能与可用性，把「骨干探针绿、终端用户红」的偏差拉齐 [[17]](https://www.usenix.org/conference/nsdi18/presentation/calder)。生产落地时，把「合成探针连错 + 对应地区 RUM 错误率越线」做成 AND 门触发自动降权，而把全量摘除留给高置信度故障条件（例如错误率 > 20% 持续 2 个窗口）。

下面是一段典型的 Fastly VCL 健康探测声明，用来核对滑动窗口与间隔阈值是否留有防抖裕度：

```vcl
backend F_origin_primary {
  .host = "origin-a.example.net";
  .port = "443";
  .probe = {
    .request = "HEAD /healthz HTTP/1.1" "Host: origin-a.example.net" "Connection: close";
    .expected_response = 200;
    .interval = 60s;
    .timeout = 2s;
    .window = 5;
    .initial = 4;
    .threshold = 4;
  }
}
```

### 3.2 算例 3：感知滞后下的极限环震荡与阻尼收敛

为什么「谁快就把流量切给谁」的贪心策略几乎必然诱发全网震荡？因为多 CDN 调度环存在至少 1 个周期（如 `Δt = 30 s`）的观测滞后（RUM 聚合 + 权重生效 + DNS 排空），并且单家 CDN 的边缘 POP 或上游链路在流量权重超过临界负载 $`W_{\mathrm{crit}}`$（示意取 `0.65`）后，排队延迟会呈非线性陡升：

$$
\mathrm{P95}(w) = 45 + 15 w + 1800 \cdot \max(0, w - 0.65)^2 \quad (\text{ms})
$$

在 `calc/03.py` 算例 3 中仿真 `24` 个控制周期（每周期 `30 s`，共 12 分钟），并在 `t = 2, 3` 两个周期（共 `60 s`）向 CDN-A 注入一次 `+85 ms` 的短暂抖动，对比两种控制器：

- **激进无滞回控制器**：只要上一周期观测到 `obs_A - obs_B > 10 ms`，立刻把 CDN-A 权重从 `0.50` 切到 `0.10`（把 90% 流量砸给 CDN-B）；反之切回 `0.90`。结果 `t = 3` 切走后，CDN-B 瞬间承接 90% 流量越过 `0.65` 临界点，排队延迟抬高到 `171.0 ms`；`t = 4` 控制器读到 CDN-B 变慢又把 90% 流量砸回 CDN-A。即便 `t = 4` 之后 CDN-A 早已恢复正常，整个系统依然陷入 `0.10 ↔ 0.90` 的永动极限环，在 24 个周期内连续翻转 `21` 次，全网峰值 P95 停在 `171.0 ms`。
- **阻尼稳态控制器（滞回 + 限步长 + 冷却期）**：把切换触发死区抬高到 `ΔP95 > 20 ms`，单次调节最大步长限制为 `0.10`（每次最多移走 10% 权重），每次调权后强制进入 `2` 个周期（`60 s`）冷却期让排队与 DNS 缓存完成消化。面对完全相同的 60 s 抖动，控制器只在 `t = 3` 做了一次 `0.50 → 0.40` 的温和微调，随后冷却期内抖动自然消退，整场 12 分钟内仅发生 `1` 次动作，全网峰值 P95 控制在 `137.5 ms`。

![无滞回激进切流把 60 秒短抖动放大成持续 21 次全网来回震荡](assets/03-multi-cdn-orchestration/fig-05.svg)

工程上给动态多 CDN 控制器设定三条硬参数，即可消除极限环：

- **非对称滞回死区（Hysteresis）**：降权阈值与恢复阈值拉开至少 20–30 ms（或错误率 2% 降权、回落至 0.5% 以下再回升），且保留 15–20 ms 死区忽略正常波动；
- **最大单步步长（Step Clamp）**：常态性能调优单次调权不超过 `5%–10%`，只有命中硬故障（如 HTTP 5xx > 15% 或探测全红）才走阶梯逃逸快车道；
- **冷却期大于 P95 排空时间**：自动调权冷却期至少取 `max(2 × 探测聚合周期, 1.5 × DNS TTL)`，防止在旧权重还没排空时读取陈旧延迟做二次误判。

### 3.3 安全规则闸门：防止自动化把所有 CDN 同时摘光

比震荡更危险的是「全部开关同关」引发的失控状态：当中心源站短暂抖动或全网探针汇聚机房断网时，多 CDN 调度器同时收到 CDN-A 与 CDN-B 的失败告警，如果缺乏全局防呆闸门，自动化脚本会把两家 CDN 的路由开关同时置为 `OFF`——在直接删除记录或输出空权重集的自建 DNS 系统里，这会立刻造成全球解析黑洞（空应答/`NXDOMAIN`）；而在 AWS Route 53 等带兜底机制的 DNS 里，全部健康检查翻红则会触发 **Fail-Open**（把所有节点都视作健康并继续向故障商导流），同样破坏故障隔离。

Amazon ARC 把这类保护抽象为两类数据面强制执行的安全规则（Safety Rules）[[7]](https://docs.aws.amazon.com/r53recovery/latest/dg/routing-control.safety-rules.html)：

- **断言规则（Assertion Rule，例如至少保留 1 路开启的 `ATLEAST` 规则）**：每次修改路由开关前由 ARC 集群强校验，拒绝任何会导致全部路由开关同时关闭（从而在 Route 53 中触发 Fail-Open 或在其他 DNS 系统中引发空解析）的 API 调用；
- **门控规则（Gating Rule）**：设置一个独立的门控路由开关（gating routing control）总闸；将其置为 `Off` 后，ARC 会同时阻止对目标路由开关的一切自动与人工状态更新（防止误改或脚本覆盖），需要紧急人工强切时必须显式传入 `--safety-rules-to-override` 越权或先将总闸重新置为 `On`。

即便没有使用 ARC，自建多 CDN 调度器也需在写入权威 DNS API 之前落一条不可绕过的代码不变量：`sum(active_weights) == 100` 且 `count(healthy_or_fallback_cdns) >= 1`——当全部厂商健康检查均失败时，按预设回退策略保持最后已知良好权重或保留主商在线（Fail-Open），绝不输出空解析集。

---

## 第 4 章 · 冷缓存护源、跨商语义对齐与多商成本算术

把流量从 CDN-A 成功切向 CDN-B 只是上半场。大量多 CDN 演练失败在下半场：流量刚切过去 30 秒，备商缓存命中率大幅下跌导致源站 CPU 打满、502 反向蔓延，或者备商配置漂移导致正常用户大面积 403/串页，再或者当月底收到备商翻倍的 95 峰值突发账单。

### 4.1 算例 2：冷缓存回源浪涌与温热双活的护源数学

HTTP 共享缓存（RFC 9111）在冷启动阶段没有任何热点对象副本，首次到达备商 POP 的每一次请求都只能穿透到源站回源拉取 [[22]](https://datatracker.ietf.org/doc/html/rfc9111)。假设全球业务总流量为 `200,000 QPS`，主商稳态请求命中率（CHR）为 `95%`，源站平时只承受 `10,000 QPS` 回源，源站安全容量红线按 `3.5×` 余量规划为 `35,000 QPS`。假设冷备 CDN 的初始命中率仅为 `15%`，其命中率随累积流入请求量按指数模型向 `95%` 预热（预热工作集常数 $`N_{\mathrm{warm}} = 200,000 \times 180\text{ s} = 3.6 \times 10^7\text{ req}`$）：

$$
\mathrm{CHR}(t) = 0.95 - (0.95 - 0.15) \exp\!\left(-\frac{Q_{\mathrm{cum}}(t)}{N_{\mathrm{warm}}}\right)
$$

按 `calc/03.py` 算例 2 精确积分对比三种逃逸策略对源站的峰值冲击：

| 切流策略 | 备商初始状态 | 源站峰值回源 QPS | 相对稳态放大倍数 | 相对安全红线 (35 kQPS) | 源站结果 |
|---|---|---:|---:|---:|---|
| 冷备 100% 瞬切 | 0% 流量，初始 CHR 15% | 170,000.0 | 17.00× | 4.86×（严重过载） | 瞬间击穿 |
| 冷备四阶段阶梯放量（10%→30%→60%→100%，每段 180 s） | 0% 流量，逐级预热 | 70,350.7 | 7.04× | 2.01×（仍越线） | 60% 阶段击穿 |
| 温热双活（常驻 20% 基线流量，CHR 88%）瞬切 100% | 20% 常驻温热 | 24,000.0 | 2.40× | 0.69×（红线内） | 平稳接管 |
| 稳态基线对照 | 主商 CHR 95% | 10,000.0 | 1.00× | 0.29× | 正常稳态 |

![冷备 CDN 瞬切让源站冲到 17 万 QPS，仅温热双活压回安全红线](assets/03-multi-cdn-orchestration/fig-06.svg)

逐阶段看四阶梯冷备放量的明细，更能看清「慢切为何仍不够」：

- `10%` 阶段（0–180 s）：峰值 `17,000.0 QPS`，180 s 结束时备商 CHR 仅爬到 `22.61%`；
- `30%` 阶段（180–360 s）：峰值冲至 `46,432.2 QPS`（已经越过 `35,000 QPS` 安全红线），期末 CHR 升至 `41.37%`；
- `60%` 阶段（360–540 s）：峰值冲至 `70,350.7 QPS`（`70.4 kQPS`），期末 CHR 升至 `65.57%`；
- `100%` 阶段（540–720 s）：峰值仍达 `68,860.7 QPS`，期末 CHR 才升到 `84.17%`。

结论直截了当：单靠「故障后再分步切流」救不了纯冷备架构。要把多 CDN 切换时的回源浪涌压在安全红线内，有三道前置护源工程：

- **常驻 15%–20% 温热双活基线**：Zipf 分布下头部 5%–10% 热门对象吃掉绝大多数请求，只要备商平时持续承载 20% 流量，热对象早已常驻边缘内存，全量接管瞬间峰值就从 `170.0 kQPS`（`170,000.0 QPS`）降至 `24.0 kQPS`（`24,000.0 QPS`）；
- **启用 Origin Shield / Tiered Cache**：Fastly Shielding 把全球各 POP 的回源汇聚到单一指定护盾 POP [[13]](https://www.fastly.com/documentation/guides/concepts/shielding/)，Cloudflare Tiered Cache 把边缘划为下层与上层汇聚缓存 [[14]](https://developers.cloudflare.com/cache/how-to/tiered-cache/)，防止多商切流期间数百个边缘 POP 并发重复拉取同一热门对象（详细算术见 EDGE-05 与 EDGE-07）；
- **源站侧双活回源组与状态码兜底**：配合 CloudFront Origin Group 等源站故障转移能力（针对 5xx/404 等状态码自动切换备用源站）[[15]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/high_availability_origin_failover.html) 与 `stale-if-error` 响应头，在切流震荡窗保住源站存活。

### 4.2 跨商配置语义对齐与漂移防线

不同 CDN 厂商在底层引擎（Varnish VCL、NGINX、Pingora/FL2、自研代理）上的默认行为存在显著差异。哪怕两家 CDN 在上线第一天配得一模一样，只要备商长期处于 0% 流量，半年后的紧急切流几乎必然撞上以下六类配置漂移。

![多 CDN 跨商语义对齐需逐项封堵缓存键、回源头与回退差异](assets/03-multi-cdn-orchestration/fig-09.svg)

治理跨商漂移靠的不是更厚的运维手册，而在于把两项机制做成流水线硬门禁：

- **抽象声明式 IaC 与错峰双商发布**：用统一的配置抽象层（如 Terraform 或内部边缘声明式 Schema）同时渲染 CDN-A 与 CDN-B 的规则，保证缓存键白名单、回源超时、幂等重试条件（只重试 GET/HEAD）、TLS 最低版本和错误页策略同源生成；同时执行发布严格错峰（例如先发备商观察 30 分钟 RUM 与回源率，确认无异常再发主商），避免同一份错误配置同时毒杀两家 CDN（即算例 1 里的 $`U_{\mathrm{cfg}}`$ 共模项）。
- **20% 常驻流量作为持续回归测试**：只要备商每天真实承载 20% 线上请求，任何一次缓存键漏配、证书临期或 WAF 误杀都会在日常灰度里立刻暴露，而不是潜伏半年等到 P0 事故切流那天一起引爆。

### 4.3 算例 5：保底承诺（Commit）与故障月突发账单算术

多 CDN 谈判与容量规划里最容易踩的财务陷阱，是按「日常 80/20」签保底承诺（Minimum Commit）却按「故障 100% 接管」做应急预案。CDN 行业普遍按月度 95 峰值计费（详见 EDGE-19），超过保底承诺的突发带宽单价通常是保底单价的 `1.4×–1.8×`。一旦某个月发生一次超过 36 小时（或跨多个高峰日累计超过 5% 采样点）的单商逃逸，备商当月 95 峰值会被拉升到全站 100% 流量。

按 `calc/03.py` 算例 5 核算一个全球 95 峰值 `1,000 Gbps`（`1,000,000 Mbps`）的业务（示意单价：保底 `2.0 美元/Mbps/月`，超保底突发 `3.2 美元/Mbps/月` 即 `1.6×`，假设全年有 1 个月因单商故障逃逸触发备商 95 峰值全额接管）：

| 分流与保底策略 | 单商故障突发溢出量 | 稳态月费 (kUSD) | 故障月费 (kUSD) | 故障月账单增幅 | 年度总费用 (MUSD) |
|---|---|---:|---:|---:|---:|
| 单商 100/0（无逃逸） | 无法切走 | 2,000.0 | 2,000.0 | 0.0% | 24.000 |
| 主备 80/20（800 / 200 G） | 备商突发 +800.0 Gbps | 2,000.0 | 4,560.0 | +128.0% | 26.560 |
| 双活 50/50（500 / 500 G） | 备商突发 +500.0 Gbps | 2,000.0 | 3,600.0 | +80.0% | 25.600 |
| 三活 40/35/25（400 / 350 / 250 G） | 其余两商共分摊 +400.0 Gbps | 2,000.0 | 3,280.0 | +64.0% | 25.280 |

![三活 40/35/25 配比把单商逃逸当月账单增幅从 128% 压至 64%](assets/03-multi-cdn-orchestration/fig-07.svg)

数字非常直观：四套方案在稳态月份的总保底费用完全相同（均为 `2,000.0 k$/月`），但一旦发生单商逃逸并打穿 95 计费阈值，`80/20` 主备方案当月账单会上升 `+128.0%` 至 `4,560.0 k$`（比 `50/50` 双活单月多花 `960.0 k$`，即 96 万美元）；引入第三家形成 `40/35/25` 三活后，最大商故障只需由其余两商按比例分摊 `400.0 Gbps`（`+233.3 Gbps` 与 `+166.7 Gbps`），故障月增幅进一步压半到 `+64.0%`（`3,280.0 k$`，比双活再省 32 万美元），全年总成本降到 `25.280 M$`。如果在合同条款里再谈进单月 72 小时紧急故障溢出免罚条款（Burst Forgiveness）或按年度聚合保底，就能把多 CDN 的容灾保险费压到更低。

---

## 第 5 章 · 典型故障与公开事故：单商全局失灵与冷备雪崩

![三次单商全局故障印证数据面、控制面与配置面均存在共模风险](assets/03-multi-cdn-orchestration/fig-08.svg)

### 5.1 【公开事故】Fastly 2021-06-08 合法客户配置触发全网 85% 报错

- **时间与影响**：2021 年 6 月 8 日 `09:47 UTC` 爆发全球范围服务中断，Fastly 官方复盘确认全网 `85%` 网络开始返回错误 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。
- **经过与恢复**：`09:48 UTC`（1 分钟内）Fastly 监控捕获全局异常；`09:58 UTC` 发布状态页通报；`10:27 UTC` 工程团队定位到触发该缺陷的特定客户配置并禁用；`10:36 UTC` 受影响服务开始恢复，`49` 分钟内全网 `95%` 恢复正常；`11:00 UTC` 绝大多数服务恢复，`12:35 UTC` 缓解完成，`17:25 UTC` 启动永久软件修复部署 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。
- **根因**：2021 年 5 月 12 日一次软件发布引入了一处未被 QA 发现的软件缺陷；6 月 8 日一名客户推送了一份完全合法的配置变更，恰好命中了该潜伏缺陷的触发条件，导致全网运行同一软件版本的边缘节点同步报错 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)。
- **多 CDN 架构启示**：单商内部哪怕横跨全球数十个国家、上百座 POP，只要共享同构软件二进制与全局配置状态，单点触发条件仍可造成全网 85% 共模失效。当天配置了独立双 CDN 且备商保持温热流量的站点，在 DNS 排空后即恢复访问，而重度绑定单商专有 VCL 语法的站点只能等待 49 分钟。

### 5.2 【公开事故】Cloudflare 2023-11-02 PDX-04 断电导致控制面失联

- **时间与影响**：2023 年 11 月 2 日 `11:43–11:44 UTC` 起，Cloudflare 客户控制面（Dashboard、API）与日志分析服务发生中断，直到 11 月 2 日 `17:57 UTC` 通过灾备数据中心恢复大部分控制面功能，全部受影响服务至 11 月 4 日 `04:25 UTC` 完全恢复；期间边缘核心网络与 CDN 数据面转发维持正常 [[2]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)。
- **根因**：托管 Cloudflare 最大分析集群及超过三分之一高可用集群节点的 Flexential PDX-04 机房（俄勒冈州希尔斯伯勒），于 `08:50 UTC` 遭遇电力公司 PGE 一路市电计划外维护，机房在未通知 Cloudflare 的情况下切换发电机；约 `11:40 UTC` PGE 变压器发生接地故障导致市电与发电机双跳闸、UPS 耗尽全站失电。虽然 Cloudflare 具备三中心高可用设计，但部分关键控制面与日志服务对仅部署在 PDX-04 的组件存在隐蔽单点依赖 [[2]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)。
- **多 CDN 架构启示**：不要把决定是否切离 CDN-A 的控制面、权威 DNS 记录修改入口或唯一告警日志流托管在 CDN-A 自己的控制面之内。多 CDN 逃逸通道（如独立的 AWS ARC 五区域集群或另一家独立权威 DNS API）需要在物理与账号层面彻底独立于被调度的边缘厂商。

### 5.3 【公开事故】Cloudflare 2025-11-18 Bot Management 特征文件翻倍引发全局 5xx

- **时间与影响**：2025 年 11 月 18 日 `11:20 UTC` 起，Cloudflare 全球核心网络出现大面积流量交付失败；核心流量于 `14:30 UTC` 基本恢复正常，全部下游服务（含 Workers KV、Access、Turnstile 与 Dashboard）于 `17:06 UTC` 完全恢复 [[3]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **根因**：`11:05 UTC` 一次针对 ClickHouse 集群底层数据库 `r0` 的权限显式化变更，使 Bot Management 每 5 分钟查询 `system.columns` 生成特征文件的 SQL 返回了重复条目，文件体积近似翻倍并迅速向全球分发。该模块出于性能预分配考虑将运行时特征上限硬编码为 `200` 项（日常使用约 `60` 项）。翻倍后的文件越过 200 上限，导致新一代 Rust 代理 `FL2` 线程抛出 `thread fl2_worker_thread panicked: called Result::unwrap() on an Err value` 并全局返回 HTTP 5xx；旧版 `FL` 代理虽未返 5xx，但全部请求被赋予 0 分 Bot Score，触发客户防爬规则大面积误杀 [[3]](https://blog.cloudflare.com/18-november-2025-outage/)。
- **多 CDN 架构启示**：即便外部毫无 DDoS 攻击、客户也未做任何配置变更，边缘厂商内部一次例行数据库权限调整仍可能通过高频全局同步文件演变成持续 3 小时的全网数据面硬中断。这印证了多 CDN 需要同时具备数据面异构（两家不同的代理实现与内部依赖链）与分钟级可切换的外部逃逸路径。

### 5.4 【示意】纯冷备 CDN 紧急逃逸引发源站打穿与双商极限环震荡

以下为按机制构造的示意场景，数字为 `calc/03.py` 算例推演结果。

某全球内容平台平时把 `100%`（`200,000 QPS`，稳态 CHR `95%`，稳态回源 `10,000 QPS`）流量全部放在 CDN-A，CDN-B 仅签了极小保底长期保持 `0%` 冷备；同时业务接入了一套基于 30 秒延迟采样、无滞回死区的自动权重控制器。某日高峰期 CDN-A 出现 5xx 告警，值班工程师直接把权威 DNS 权重 `100%` 切往冷备 CDN-B：

- **第一波冲击（冷缓存击穿源站）**：CDN-B 初始 CHR 仅 `15%`，切换瞬间回源 QPS 从 `10,000 QPS` 跃升至 `170,000 QPS`（放大 `17.0×`），瞬间冲破源站 `35,000 QPS` 安全上限（过载 `4.86×`），源站连接池耗尽开始大面积返回 502/504。
- **第二波冲击（自动切流极限环）**：源站变慢使 CDN-B 侧观测延迟远超 CDN-A，无滞回自动调度器在下一个 30 s 周期又把 90% 流量切回正在恢复中的 CDN-A，随后两家厂商在 `0.10 ↔ 0.90` 间来回翻转，峰值 P95 冲高至 `171.0 ms`，直到人工拉下门控开关冻结自动调度、并在边缘临时开启 `stale-if-error` 与降级静态响应后，源站才在 15 分钟后脱离亚稳态雪崩。
- **根治动作**：事后改为 `50/50` 温热双活（备商常驻 CHR ≥ `88%`，全量接管峰值压至 `24,000 QPS`）、补齐两商 Origin Shield、给调度器加上 `20 ms` 滞回 + `0.10` 单步限幅 + `60 s` 冷却期，以及独立双权威 DNS + ARC `AtLeast(1)` 断言安全规则。

---

## 第 6 章 · Runbook：多 CDN 故障定界、紧急逃逸与防震荡检查清单

- [ ] **1. 多源交叉核验单商故障（避免单点探针误报）**：同时从至少 3 个独立网络/地区验证故障厂商边缘响应与状态码：`for p in cdn-a.example.net cdn-b.example.net; do curl -sS -o /dev/null -w "$p code=%{http_code} ttfb=%{time_starttransfer}s\n" --max-time 5 "https://$p/healthz"; done`，并核对分地区 RUM 5xx 曲线；判定：仅当合成探针连错 ≥ 3 次且对应地区 RUM 错误率 > 5% 持续 60 s 时才确认单商故障，单一探针红不切流。
- [ ] **2. 确认权威 DNS 逃逸控制面独立可用**：检查当前业务域名的 NS 委托与主备解析器状态：`dig +noall +answer <domain> NS && dig @<auth_ns_1> <domain> CNAME +noall +answer +ttlid`；判定：权威 DNS 若与故障 CDN 同属一家厂商或响应超时 > 1 s，立刻改走备用权威 DNS / AWS ARC 数据面 5 区域集群之一执行切换。
- [ ] **3. 切换前校验源站当前回源水位与余量**：在源站监控读取当前实时回源 QPS（`origin_qps_now`）与安全上限（`origin_qps_max`），并查看备商实时 CHR（`chr_b`）；判定：若预计接管峰值 `total_qps * (1 - chr_b) > 0.8 * origin_qps_max`，停止 100% 瞬切，先对非核心动态路径开启边缘降级或 `stale-if-error` 续命，再走阶梯放量。
- [ ] **4. 锁定自动化门控开关防止人机打架**：执行人工紧急切流前，先暂停外部自动性能调优调度器，或将 ARC gating rule 对应的门控路由开关置 `Off` 冻结所有对目标开关的写入（`aws route53-recovery-cluster update-routing-control-state --endpoint-url <cluster_ep> --region us-west-2 --routing-control-arn <gate_arn> --routing-control-state Off`）；注意 ARC 门控置 `Off` 会同时阻断自动与人工更新，后续人工修改目标路由开关时需附带 `--safety-rules-to-override <gating_rule_arn>` 破窗执行（或在确认自动任务已停后重新置 `On`）；判定：确认自动权重写入任务日志 0 新变更后再执行切流。
- [ ] **5. 验证断言安全规则防全摘黑洞**：核对多商安全规则配置（例如 `aws route53-recovery-control-config list-safety-rules --control-panel-arn <panel_arn> --region us-west-2`）；判定：确认存在 `AtLeast(1)` 断言覆盖所有在役 CDN 开关，无断言保护时不执行同时把多家权重写为 `0` 的变更。
- [ ] **6. 执行带冷缓存保护的阶梯切流或温热直切**：检查备商常驻流量占比与命中率：若备商常驻流量 ≥ 20% 且热区 CHR ≥ 85%，可直接把主商权重降为 0、备商拉至 100%；若备商处于冷态（CHR < 50%），按 `10% → 30% → 60% → 100%` 每档观察 180 s 源站 CPU 与回源 QPS；判定：任一档源站 5xx > 1% 或连接池使用率 > 80% 时暂停加权并优先拉起备商 Origin Shield。
- [ ] **7. 跟踪 DNS TTL 排空与 ISP 长尾残留**：切流下发后每 30 s 抽查公共递归与权威返回：`for r in 1.1.1.1 8.8.8.8 9.9.9.9; do echo "=== $r ==="; dig @$r <domain> CNAME +noall +answer +ttlid; done`；判定：在 `3 × TTL`（如 60 s TTL 对应 180 s）后故障商流量仍残留 > 15% 且错误率不降时，对自有 App 侧立即下发端侧 SDK 多域兜底开关绕开运营商 TTL 钳制。
- [ ] **8. 核查动态多 CDN 控制器防震荡参数**：巡检自动调度器的配置与过去 24 小时权重变更历史；判定：若 1 小时内权重翻转超过 2 次，或配置中滞回死区 < 20 ms、单步步长 > 10%、冷却期 < `max(60 s, 1.5 × TTL)`，立即切换至静态锁定权重并下调控制器增益。
- [ ] **9. 每日自动化核验跨商配置与证书语义一致**：对所有接入 CDN 分别直连发同一组带不同 Query/Header 的合成请求：`for h in cdn-a.example.net cdn-b.example.net; do curl -sSI "https://$h/static/app.js?utm_source=test" | grep -iE '^(http/|cache-control|vary|x-cache|cf-cache-status|age)'; done`，并对比 TLS 证书到期时间：`echo | openssl s_client -servername <domain> -connect <cdn_ip>:443 2>/dev/null | openssl x509 -noout -dates`；判定：任意缓存键命中结果不一致或任一商证书剩余有效期 < 14 天即触发 P2 阻断告警。
- [ ] **10. 强制错峰发布跨商边缘规则与 VCL/Worker 变更**：检查 CI/CD 发布流水线的多商灰度门禁配置；判定：两家 CDN 的规则、WAF 或证书变更间隔不低于 30 分钟，且第一家商完成 100% 生效并稳定观测 15 分钟 RUM 无劣化后才推进第二家，阻断配置共模毒丸。
- [ ] **11. 监控多商 95 峰值水位与保底突发预警**：每日拉取各 CDN 商当月累计 5 分钟采样点序列，计算当前前 5%（第 433 高点）带宽占保底 Commit 的比例；判定：单商当月已消耗自由突发点数 > 300 点（25 小时）或 95 预测值超过保底 `105%` 时，在非故障时段将部分可调度流量向有余量厂商倾斜削峰。
- [ ] **12. 季度执行带真流量的单商逃逸演练**：每季度在业务平峰窗对单个非核心区域执行一次「主商权重归零 → 验证备商回源峰值与配置一致性 → 观察 15 分钟 RUM → 平滑回切」闭环演练；判定：演练期间端到端 P95 RTO 超过目标 SLO（如 DNS 方案 > 180 s）或出现 5xx 抬升 > 0.2% 时，记录缺口并纳入两周内整改清单。

---

## 延伸阅读

- [EDGE-01｜全球接入与路由｜Anycast 与边缘接入：BGP 健康撤路由、ECMP 会话漂移与 POP 过载防线](./01-anycast-bgp-edge-ingress.md) — 单商 CDN 内部 BGP 撤路由与 POP 级过载疏导机制。
- [EDGE-02｜全球接入与路由｜DNS 全球流量调度：TTL 残留算术、EDNS0 ECS 偏差、递归缓存污染与 DoH/DoT 影响](./02-dns-global-traffic-routing.md) — DNS 切流排空衰减曲线、运营商 TTL 钳制与 ECS 调度偏差。
- [EDGE-05｜缓存与源站防线｜多层 CDN 缓存与 Origin Shield：命中率退化放大、淘汰算法与源站保护护栏](./05-multi-tier-cache-origin-shield.md) — Origin Shield 选址与多级缓存护源放大倍数。
- [EDGE-19｜边缘可观测与经济性｜CDN 95 计费与出口税 FinOps：5 分钟峰值算术、跨云回源税、热冷分层与多商成本调度](./19-cdn-95th-billing-egress-finops.md) — 95 计费 8,640 点算术与多商削峰省钱调度。
- [EDGE-20｜边缘可观测与经济性｜全球边缘混沌演练与整网逃逸：单 POP 黑洞、源站断连、多商切流与全冷缓存恢复](./20-edge-chaos-pop-evacuation-drill.md) — 全网多商逃逸演练安全护栏与全冷缓存预热模型。
- [SRE-Control · 震荡与稳定性](https://zyaochen.github.io/sre-control/04-oscillation-stability/) — 反馈延迟、相移与滞回阻尼的通用控制论推导。
- [SRE-Control · 全局流量切换控制](https://zyaochen.github.io/sre-control/20-global-traffic-shift-control/) — 多区域全局切流的容量约束与控制环设计。
- [SRE-Network · 多机房高可用与全局路由](https://zyaochen.github.io/sre-network/12-multi-dc-ha/) — 底层网络与数据中心多活切换架构。

---

## 参考文献

[1] Nick Rockwell (Fastly). Summary of June 8 outage (2021) [https://www.fastly.com/blog/summary-of-june-8-outage](https://www.fastly.com/blog/summary-of-june-8-outage)

[2] Cloudflare. Post mortem on the Cloudflare Control Plane and Analytics Outage (2023) [https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)

[3] Cloudflare. Cloudflare outage on November 18, 2025 (2025) [https://blog.cloudflare.com/18-november-2025-outage/](https://blog.cloudflare.com/18-november-2025-outage/)

[4] Amazon Web Services. How Amazon Route 53 determines whether a health check is healthy (2026) [https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-determining-health-of-endpoints.html](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover-determining-health-of-endpoints.html)

[5] Amazon Web Services. Choosing a routing policy — Amazon Route 53 Developer Guide (2026) [https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/routing-policy.html](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/routing-policy.html)

[6] Amazon Web Services. AWS Region availability for routing control — Amazon Application Recovery Controller (ARC) (2026) [https://docs.aws.amazon.com/r53recovery/latest/dg/introduction-regions-routing.html](https://docs.aws.amazon.com/r53recovery/latest/dg/introduction-regions-routing.html)

[7] Amazon Web Services. Creating safety rules for routing control — Amazon ARC (2026) [https://docs.aws.amazon.com/r53recovery/latest/dg/routing-control.safety-rules.html](https://docs.aws.amazon.com/r53recovery/latest/dg/routing-control.safety-rules.html)

[8] Cloudflare. Monitors — Cloudflare Load Balancing Documentation (2026) [https://developers.cloudflare.com/load-balancing/monitors/](https://developers.cloudflare.com/load-balancing/monitors/)

[9] Cloudflare. Manage monitors — Cloudflare Load Balancing Documentation (2026) [https://developers.cloudflare.com/load-balancing/monitors/create-monitor/](https://developers.cloudflare.com/load-balancing/monitors/create-monitor/)

[10] Cloudflare. Traffic steering — Cloudflare Load Balancing Documentation (2026) [https://developers.cloudflare.com/load-balancing/understand-basics/traffic-steering/](https://developers.cloudflare.com/load-balancing/understand-basics/traffic-steering/)

[11] Cloudflare. Dynamic steering — Cloudflare Load Balancing Documentation (2026) [https://developers.cloudflare.com/load-balancing/understand-basics/traffic-steering/steering-policies/dynamic-steering/](https://developers.cloudflare.com/load-balancing/understand-basics/traffic-steering/steering-policies/dynamic-steering/)

[12] Fastly. VCL backend declaration reference (health check probe) (2026) [https://www.fastly.com/documentation/reference/vcl/declarations/backend/](https://www.fastly.com/documentation/reference/vcl/declarations/backend/)

[13] Fastly. Shielding — Fastly Documentation (2026) [https://www.fastly.com/documentation/guides/concepts/shielding/](https://www.fastly.com/documentation/guides/concepts/shielding/)

[14] Cloudflare. Tiered Cache — Cloudflare Cache (CDN) Documentation (2026) [https://developers.cloudflare.com/cache/how-to/tiered-cache/](https://developers.cloudflare.com/cache/how-to/tiered-cache/)

[15] Amazon Web Services. Optimize high availability with CloudFront origin failover (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/high_availability_origin_failover.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/high_availability_origin_failover.html)

[16] Aditya Ganjam, Junchen Jiang, Xi Liu, Vyas Sekar, Faisal Siddiqui, Ion Stoica, Jibin Zhan, Hui Zhang. C3: Internet-Scale Control Plane for Video Quality Optimization, USENIX NSDI (2015) [https://www.usenix.org/conference/nsdi15/technical-sessions/presentation/ganjam](https://www.usenix.org/conference/nsdi15/technical-sessions/presentation/ganjam)

[17] Matt Calder, Ryan Gao, Manuel Schröder, Ryan Stewart, Jitendra Padhye, Ratul Mahajan, Ganesh Ananthanarayanan, Ethan Katz-Bassett. Odin: Microsoft's Scalable Fault-Tolerant CDN Measurement System, USENIX NSDI (2018) [https://www.usenix.org/conference/nsdi18/presentation/calder](https://www.usenix.org/conference/nsdi18/presentation/calder)

[18] Xi Liu, Florin Dobrian, Henry Milner, Junchen Jiang, Vyas Sekar, Ion Stoica, Hui Zhang. A Case for a Coordinated Internet Video Control Plane, ACM SIGCOMM (2012) [https://doi.org/10.1145/2342356.2342431](https://doi.org/10.1145/2342356.2342431)

[19] Matthew K. Mukerjee, David Naylor, Junchen Jiang, Dongsu Han, Srinivasan Seshan, Hui Zhang. Practical, Real-Time Centralized Control for CDN-Based Live Video Delivery, ACM SIGCOMM (2015) [https://doi.org/10.1145/2785956.2787475](https://doi.org/10.1145/2785956.2787475)

[20] Netflix. Open Connect Appliances (2026) [https://openconnect.netflix.com/en/appliances/](https://openconnect.netflix.com/en/appliances/)

[21] R. Fielding, M. Nottingham, J. Reschke. RFC 9110: HTTP Semantics, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

[22] R. Fielding, M. Nottingham, J. Reschke. RFC 9111: HTTP Caching, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9111](https://datatracker.ietf.org/doc/html/rfc9111)

---

上一篇：[EDGE-02｜全球接入与路由｜DNS 全球流量调度：TTL 残留算术、EDNS0 ECS 偏差、递归缓存污染与 DoH/DoT 影响](./02-dns-global-traffic-routing.md) · [目录](./README.md) · 下一篇：[EDGE-04｜全球接入与路由｜边缘 TLS 卸载与 QUIC/HTTP/3：会话票据轮换、0-RTT 重放护栏与弱网传输退化](./04-edge-tls-quic-http3.md)
