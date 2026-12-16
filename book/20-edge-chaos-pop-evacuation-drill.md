# EDGE-20｜边缘可观测与经济性｜全球边缘混沌演练与整网逃逸：单 POP 黑洞、源站断连、多商切流与全冷缓存恢复

> 多 CDN 架构、BGP Anycast 冗余、Origin Shield 与 `stale-if-error` 若未在生产小流量切片上经过真实断连与切流演练，真正故障发生时往往会受阻于四类隐性耦合：邻近 POP 热点溢出级联过载、逃逸链路绑定受损主控制面、高 DNS TTL 遗留缓存黑洞，以及切往全冷备商时骤增 50 倍的回源流量。
>
> 把静态稳定性红线与混沌工程原则落进小半径、带 30 秒自动止损的常态化 Game Day，才能把单 POP 撤流、源站断连降级与多商阶梯逃逸变成可重复验证的工程能力。文中公开资料核对于 2026 年 12 月。

## 核心结论

- **单 POP 摘除前须满足静态稳定容量红线，并以 RFC 8326 优雅排空替代硬断会话**：依据 Google SRE Book 第 22 章级联故障分析 [[3]](https://sre.google/sre-book/addressing-cascading-failures/) 与 Amazon Builders' Library 静态稳定性原则 [[19]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)，算例 1 表明最近邻 POP 吸收 `60%` 溢出流量时，常态利用率超过 `62.5%` 就会在单 POP 失效时引发区域级联过载。计划摘除须采用 BGP 优雅关闭（RFC 8326 `GRACEFUL_SHUTDOWN` 社区 `65535:0`）[[11]](https://datatracker.ietf.org/doc/html/rfc8326) 与优雅重启（RFC 4724）[[12]](https://datatracker.ietf.org/doc/html/rfc4724)，并遵循 MANRS 路由安全规范防误广播与前缀泄漏 [[21]](https://manrs.org/)。
- **逃逸链路与权威 DNS 必须与受损主商控制面物理隔离，并将 TTL 约束在 30–60 秒**：Fastly 2021-06-08 [[6]](https://www.fastly.com/blog/summary-of-june-8-outage)、Cloudflare 2020-07-17 / 2022-06-21 / 2023-11-02 [[7]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/) [[8]](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/) [[9]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/) 及 Meta 2021-10-04 [[10]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/) 复盘均显示，严重二次延误常源于逃逸工具、配置下发或权威 DNS 与故障数据面共享同一控制面。使用独立托管的 Route 53 DNS Failover [[15]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover.html) 或独立多商流量调度器 [[16]](https://developers.cloudflare.com/load-balancing/understand-basics/traffic-steering/)，算例 2 表明将 TTL 设为 `60 s` 可把等效黑洞中断压至 `0.60 min`，比 `3,600 s` 快 `50×`。
- **全冷缓存逃逸须压降 50 倍回源冲击，源站全断靠 `stale-if-error` 加边缘降级保留 90% 核心可用**：依据 Google SRE Book 第 21 章过载保护 [[4]](https://sre.google/sre-book/handling-overload/) 与 Amazon 过载卸载实践 [[20]](https://builder.aws.com/content/3Eun1EEyX6p2e3VYNyRLSJzLuMV/using-load-shedding-to-avoid-overload)，算例 3 显示 `100 万 QPS` 裸切冷备商会制造 `50×` 回源冲击。需结合平时 `5%–10%` 备商保温底流、Top-10k 热键预热、请求折叠、Origin Shield、RFC 9211 `Cache-Status` 观测 [[22]](https://datatracker.ietf.org/doc/html/rfc9211) 与 `10% → 30% → 60% → 100%` 阶梯切流，才可将峰值压至 `3.6 万 QPS`。针对中心源站断连，算例 4 表明结合 RFC 9111 [[13]](https://datatracker.ietf.org/doc/html/rfc9111)、RFC 5861 `stale-if-error=86400` [[14]](https://datatracker.ietf.org/doc/html/rfc5861)、双源自动故障转移 [[17]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/high_availability_origin_failover.html) 与边缘 KV 降级快照，可在 6 小时内保持 `90.0%` 核心业务存活。
- **混沌演练须严控爆炸半径并绑定 30 秒自动止损，纳入高频例行研发节奏**：遵循 Principles of Chaos Engineering [[1]](https://principlesofchaos.org/)、Google DiRT 可靠性测试 [[2]](https://sre.google/sre-book/testing-reliability/)、AWS Well-Architected 可靠性支柱 [[18]](https://docs.aws.amazon.com/wellarchitected/latest/framework/reliability.html) 与 AWS FIS 止损条件机制 [[5]](https://docs.aws.amazon.com/fis/latest/userguide/what-is.html)，算例 5 表明将实验限定在单 POP `2%` 金丝雀并配 30 秒自动熔断仅消耗 `0.01%` 月度错误预算，纯影子或合成染色流量对真实用户预算损耗为 `0.00%`。

本篇是全书 20 篇正文的收官篇，在真实故障演练语境下统一检验前 19 章的四个维度。在路由与收敛维度，验证 BGP Anycast（[EDGE-01](./01-anycast-bgp-edge-ingress.md)）、DNS TTL 调度（[EDGE-02](./02-dns-global-traffic-routing.md)）与多 CDN 编排（[EDGE-03](./03-multi-cdn-orchestration.md)）能否在分钟级脱离受损控制面完成逃逸。在命中与护源维度，检验多级缓存与 Origin Shield（[EDGE-05](./05-multi-tier-cache-origin-shield.md)）及请求折叠（[EDGE-07](./07-request-coalescing-thundering-herd.md)）能否承受全冷缓存 50 倍回源压力。在端网与体验维度，核实端侧退避熔断（[EDGE-14](./14-client-retry-backoff-degradation.md)）与弱网降级在切流窗口不放大重试。在经济与韧性维度，用四维可观测切片告警（[EDGE-17](./17-global-rum-synthetic-observability.md)）驱动自动止损，并在逃逸切备商时兼顾 95 计费溢峰与回源预算（[EDGE-19](./19-cdn-95th-billing-egress-finops.md)），衔接 [EDGE-21](./21-edge-runbook-index.md) 与 [EDGE-22](./22-edge-arithmetic.md)。

![全球边缘混沌演练与整网逃逸闭环：单 POP 摘除、源站断连、多商切流与冷缓存恢复](assets/20-edge-chaos-pop-evacuation-drill/fig-01.svg)

图 1 展示了全球边缘混沌演练与整网逃逸的四阶段流程，各章内容与工具对应关系如下：

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 单 POP 摘除为何引发邻近过载、重大全球边缘事故的共性耦合陷阱是什么 | 静态稳定 `<= 60%` 水位、RFC 8326 优雅下线、四起公开事故分析 | BIRD/FRR BGP、MANRS、RPKI |
| 第 2 章 | 多 CDN 一键切流到底要等多久收敛、为何刚切走主商源站反被冷备商压垮 | 独立 DNS `TTL <= 60 s`、备商保温、Top-10k 预热、折叠 + Shield | Route 53、NS1、RFC 9211 |
| 第 3 章 | 中心源站全断如何保住核心浏览不白屏、混沌演练如何不耗尽整月错误预算 | `stale-if-error=86400`、边缘 KV 降级页、2% 金丝雀 + 30 s 止损 | NGINX、CloudFront Failover、AWS FIS |
| 第 4 章 | 阶梯切流自动止损编排器、BGP 优雅下线与双源故障转移怎么写、Game Day 怎么跑 | Python 逃逸状态机、BIRD 2.x 配置、NGINX 双源兜底、演练推演 | Python 标准库、BIRD、NGINX |
| 第 5 章 | 混沌演练与整网逃逸上线前如何验收“切得走、不断源站、回切不二次过载” | 12 项容量、DNS、冷启动、源站断连与自动止损季度 Game Day 清单 | `dig`、`birdc`、合成拨测、压测 |

---

## 第 1 章 · 单 POP 黑洞级联数学、BGP 优雅摘除与全球公开事故教训

不少团队建成 30 座乃至 200 座全球边缘 POP 后，容易假设单节点失效可以由其余节点平均兜底。实际公网拓扑并不服从均匀分布。单 POP 摘除或光缆中断之所以常演化成大区级联过载，根源在于 BGP Anycast 溢出天然偏斜，且边缘网关同时承载 TLS 终结、WAF 规则匹配与回源连接池三重状态压力。

### 1.1 算例 1：单 POP 摘除后的邻近 POP 热点溢出与 62.5% 静态稳定红线

在 Anycast 网络中，一座核心 POP（例如法兰克福 FRA 或新加坡 SIN）一旦因机房断电、光缆中断或维护撤回 BGP 前缀，公网路由器会按 AS Path 长度、本地优先级（Local Preference）与 IGP 开销将流量重路由至周边 POP（见 [EDGE-01](./01-anycast-bgp-edge-ingress.md)）。

如果按周边 `3` 个等容量邻近 POP 均匀分摊估算，单 POP 失效后每个存活邻近 POP 的新负载率为常态负载 $`u`$ 的 $`1 + 1/3 = 1.333\times`$。但公网互联往往高度集中在少数主海缆登陆站或主 IXP，溢出流量经常由地理位置和 AS Path 最近的单个热点邻近 POP 吃下 `50%–65%`。取典型值 `60%`，该热点 POP 的新负载直接升至 $`u \times (1 + 0.60) = 1.60 u`$。

用 `calc/20.py` 的 `model1_pop_evacuation_cascade_headroom` 核算四种常态晚高峰水位下的单 POP 摘除后果：

| 常态高峰 POP 容量利用率 $`u`$ | 3 个等容邻近 POP 均匀吸收后利用率 | BGP 热点邻近 POP（吸 60% 溢出）利用率 | 级联过载风险判定 |
|---:|---:|---:|---|
| 55.0% | 73.3% | 88.0% | 安全（静态稳定） |
| 65.0% | 86.7% | 104.0% | 热点 POP 过载（触发级联风险） |
| 75.0% | 100.0% | 120.0% | 区域级联过载 |
| 85.0% | 113.3% | 136.0% | 区域级联过载 |

![单 POP 摘除级联算术：常态 65% 水位遇 BGP 热点溢出即冲至 104% 过载](assets/20-edge-chaos-pop-evacuation-drill/fig-02.svg)

图 2 给出了明确的容量临界点：`62.5%`（$`100\% / 1.60`$）。若沿用“平时跑到 `75%` 才不浪费硬件”的规划口径，只需失效一座 POP，最近邻热点 POP 就会被推至 `120%` 过载。即便在 `65%` 水位下，热点 POP 也会冲至 `104.0%`。一旦该节点因 CPU 饱和导致健康检查超时并被自动摘除，原本 2 座 POP 的合并流量就会涌向第 3 座邻近 POP，在数分钟内引发区域级联过载，即 Google SRE Book 第 22 章描述的级联故障（Cascading Failure）[[3]](https://sre.google/sre-book/addressing-cascading-failures/)。

要守住单 POP 逃逸安全，须同时执行两条硬规则：
- 静态稳定容量余量（Static Stability）[[19]](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)：核心大区 POP 晚高峰常态 CPU 与带宽利用率严守 `<= 55%–60%`，确保在不依赖动态扩容或人工干预的前提下直接承接单 POP 失效的 60% 热点溢出。面对突发断电或断纤，则依靠 BFD 秒级收敛与本地自适应过载卸荷（Adaptive Load Shedding），优先丢弃低优批量与爬虫流量，保住核心交易与登录 [[20]](https://builder.aws.com/content/3Eun1EEyX6p2e3VYNyRLSJzLuMV/using-load-shedding-to-avoid-overload)。
- 计划维护与演练严禁直接 `kill` 进程或硬撤路由，必须走 RFC 8326 `GRACEFUL_SHUTDOWN` 优雅排空 [[11]](https://datatracker.ietf.org/doc/html/rfc8326)：按 RFC 8326 与 RFC 4271 规则，`LOCAL_PREF` 仅在 AS 内（iBGP）传递、不会跨 eBGP 发出。发起排空的路由器在 eBGP 出口附带标准 Well-known 社区 `65535:0`（`GRACEFUL_SHUTDOWN`），并可辅以高 `MED` 或适度 AS-Path Prepend 兼容非 RFC 8326 对端。上游运营商对端在 eBGP 入口策略匹配 `(65535, 0)` 后，自动将该路径 `LOCAL_PREF` 降至最低（如 `0`），使旧路径在仍可转发数据包的状态下完成平滑切流。待入站新连接归零、存量长连接排空完毕（通常 60–180 秒）后再断开会话。守护进程计划重启不中断转发面须启用 RFC 4724 BGP Graceful Restart [[12]](https://datatracker.ietf.org/doc/html/rfc4724)，路由过滤同时对齐 MANRS 规范（RPKI ROA 校验与严格出口前缀过滤）[[21]](https://manrs.org/)。

### 1.2 四起全球边缘公开事故中的控制面耦合教训

过去数年间，全球主流边缘网络公开的四份事故复盘，从不同切面暴露了整网逃逸中最隐蔽的控制面耦合（以下事实均依据各厂商公开复盘博文，不臆测未披露数据）：

- 【公开事故】Fastly 2021 年 6 月 8 日全球 CDN 中断（约 49 分钟）[[6]](https://www.fastly.com/blog/summary-of-june-8-outage)：一位客户推送的合法配置变更触发了 2021 年 5 月 12 日随软件部署引入的潜伏缺陷，导致全球约 85% 的边缘网络持续返回 `503`。Fastly 工程师在 49 分钟内定位并禁用该配置后开始恢复，但依赖单一 CDN 的网站在近一小时内无法访问。恢复初期，高度依赖缓存的业务还同步承受了全冷或半冷回源压力。该事件证明单一 CDN 在软件级共性缺陷面前缺乏隔离边界，跨商逃逸只能依靠独立多 CDN。
- 【公开事故】Cloudflare 2020 年 7 月 17 日骨干路由事故（约 27 分钟）与 2022 年 6 月 21 日 19 核心机房 BGP 策略变更事故（约 1 小时 15 分钟）[[7]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/) [[8]](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/)：2020 年事故中，一次骨干路由器配置变更意外将骨干流量全部引向亚特兰大单节点引发拥塞，影响全球约 50% 流量长达 27 分钟。2022 年事故中，BGP 社区标准化升级的策略顺序出错，把 `REJECT-THE-REST` 误置于 `4-ADV-SITE-LOCALS` / `6-ADV-SITE-LOCALS` 站点本地前缀宣告条目之前。这导致 19 座主要 MCP 数据中心停止宣告站点本地前缀，引发回源与内部负载均衡中断，影响约 50% HTTP 请求。两起事故表明，全局同步下发的 BGP 或配置变更能在秒级失效物理多机房冗余，控制面发布必须按区域分批金丝雀灰度并设前缀数量上下限校验。
- 【公开事故】Cloudflare 2023 年 11 月 2 日控制面与分析平台中断（主控约 6 小时、全量约 40.7 小时）[[9]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)：托管核心控制面设施的第三方波特兰数据中心（PDX-04）发生连续市电与备电故障。尽管控制面设计为三机房高可用架构，部分关键控制服务与数据组件（如队列与分析依赖）仍潜伏对 PDX-04 的隐性单机房依赖，导致全球控制面 API 与仪表盘经容灾切换约 6 小时才恢复大部，全部功能至 11 月 4 日完全恢复共历时约 40.7 小时。与此同时，已下发至边缘数据面的静态代理规则基本保持静态稳定运转。这说明数据面必须具备脱离控制面持续运行的能力，且租户侧紧急逃逸不能依赖故障厂商的控制台 API。
- 【公开事故】Meta（Facebook）2021 年 10 月 4 日全球骨干 BGP 撤回事故（约 6 小时）[[10]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)：一条常规骨干网维护命令切断了全部骨干数据中心互联，安全审计工具未能拦截该指令。Meta 权威 DNS 服务器失去与核心数据中心的骨干通信后，按健康检查自保策略自动撤回全部 BGP 路由宣告，导致域名从公网路由表中消失。更棘手的是，远程运维接入、带外通道与诊断修复工具高度依赖同一套失联网络与 DNS，叠加数据中心物理准入流程，明显拉长了恢复耗时。

![四大边缘故障场景（单 POP / 多商 / 源站 / 控制面）的静态稳定逃逸对照](assets/20-edge-chaos-pop-evacuation-drill/fig-03.svg)

图 3 归纳出一条核心隔离原则：逃逸依赖不能与受损链路共享故障域。多 CDN 权威 DNS 托管商、逃逸脚本执行环境与 P0 监控告警通道，都必须与被切换的主 CDN 厂商和中心源站机房保持物理与域名隔离。

---

## 第 2 章 · 多商切流 DNS TTL 收敛长尾与全冷缓存 50 倍回源冲击

不少团队引入两家商业 CDN 并写好权重切换脚本后，便认为具备了逃逸能力。但在首次真实故障或生产演练按下切换按钮时，常会连续遇到两个问题：一是切流 10 分钟后仍有大量用户报错；二是流量刚切到备商，中心源站数据库反而因 CPU 满载而不可用。

### 2.1 算例 2：多 CDN 一键逃逸的 DNS TTL 残余黑洞衰减算术

经由权威 DNS（AWS Route 53 [[15]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover.html)、Cloudflare Load Balancing [[16]](https://developers.cloudflare.com/load-balancing/understand-basics/traffic-steering/) 或独立托管 DNS）实施跨 CDN 逃逸时，权威记录秒级生效并不代表全球流量立即切换。数十万台运营商递归解析器与终端本地缓存在旧记录 TTL 过期前不会重新查询。此外，公网上约有 `5%` 的老旧地方 ISP 递归解析器会忽略过短 TTL，将最小缓存时间强行锁在 `300 秒`（5 分钟）左右（见 [EDGE-02](./02-dns-global-traffic-routing.md)）。

设在 $`t = 0`$ 时刻权威 DNS 将流量 `100%` 从故障商 A 切往健康备商 B。稳态均匀查询下，遵守 TTL 的 `95%` 流量残余缓存寿命服从 `[0, TTL]` 均匀分布，随时间按 $`\max(0, 1 - t/\text{TTL})`$ 线性衰减；`5%` 违规解析器按 $`\max(0, 1 - t/\max(\text{TTL}, 300))`$ 衰减。对残余曲线积分，可得单次逃逸的全局等效完全中断分钟数：

$$
T_{\mathrm{eff}} = \frac{1}{120}\Big[(1 - r)\cdot \text{TTL} + r \cdot \max(\text{TTL}, 300)\Big]\quad (\text{分钟})
$$

用 `calc/20.py` 的 `model2_multi_cdn_failover_ttl_drain` 对比 `30 s`、`60 s`、`300 s`、`3,600 s` 四档 DNS TTL 的排空速度：

| 权威 DNS CNAME/A 记录 TTL | 切后 60 s 残余黑洞流量 | 切后 180 s 残余黑洞流量 | 切后 300 s 残余黑洞流量 | 切后 600 s（10 分钟）残余 | 等效全球中断分钟数 |
|---:|---:|---:|---:|---:|---:|
| 30 s | 4.0% | 2.0% | 0.0% | 0.0% | 0.36 min（21.75 s） |
| 60 s | 4.0% | 2.0% | 0.0% | 0.0% | 0.60 min（36 s） |
| 300 s（5 分钟） | 80.0% | 40.0% | 0.0% | 0.0% | 2.50 min |
| 3,600 s（1 小时） | 98.3% | 95.0% | 91.7% | 83.3% | 30.00 min |

![多商一键切流 DNS TTL 长尾：3600s TTL 切后 10 分钟仍留 83.3% 黑洞流量](assets/20-edge-chaos-pop-evacuation-drill/fig-04.svg)

图 4 量化了高 TTL 在逃逸时的收敛损耗：
- 若为节省权威 DNS 查询费将业务域名 TTL 设为 `3,600 s`（1 小时），即便值班人员在故障后第 10 秒就完成切流，切后 `10 分钟`（`600 s`）仍有 `83.3%` 的用户停留在故障商黑洞中，等效全局中断高达 `30 分钟`，一次事故即耗尽 `99.95%` SLO 的整月错误预算（`21.6 分钟`）。
- 将多 CDN 调度记录 TTL 收紧至 `30–60 s`，切后 `60 秒` 即可排空 `96%` 流量，仅剩 `4%` 违规 ISP 缓存长尾，并在 `300 秒` 内归零。等效中断仅 `22–36 秒`，其中 `60 s` 档比 `3,600 s` 快 `50×`，`30 s` 档快 `83×`。
- 同时须排查多层 CNAME 链的短板：若主域名 `www.example.com` CNAME 指向 `steer.dns-provider.net`（TTL `60 s`），但 `www.example.com` 自身 CNAME TTL 仍是历史遗留的 `1,800 s`，或移动端做了违背 TTL 的长缓存与长连接复用（见 [EDGE-13](./13-mobile-weak-network-resilience.md)），整条逃逸链就会被最慢一跳拖住。

### 2.2 算例 3：全冷缓存逃逸与恢复期的 50 倍回源流量测算

解决切流收敛速度后，多商逃逸紧接着要面对另一道硬约束：全冷缓存回源冲击（Cold-Cache Origin Surge）。

设某大型内容或电商平台全网边缘总流量为 `1,000,000 QPS`（100 万 QPS）。依托边缘多级缓存（见 [EDGE-05](./05-multi-tier-cache-origin-shield.md)），常态缓存命中率（CHR）为 `98.0%`，穿透至中心源站的稳态回源为 `20,000 QPS`（`2.0%`）。中心源站集群与数据库按 `3×` 峰值冗余建设，最大安全承压上限为 `60,000 QPS`。

假设主 CDN A 故障，平时零流量的冷备商 B（缓存全空，`CHR = 0%`）一次接管 `100%` 全球流量，或者主商 A 修复重启缓存清空后业务一次切回主商 A。用 `calc/20.py` 的 `model3_cold_cache_origin_tsunami` 核算五种防线下的峰值回源压力：

| 逃逸/恢复期缓存防线配置（全网 100 万 QPS，源站红线 6 万 QPS） | 峰值回源 QPS | 相对稳态（2 万）倍率 | 源站承压利用率 | 源站存活判定 |
|---|---:|---:|---:|---|
| 常态基线（98% CHR 热缓存） | 20,000 QPS | 1.0× | 33.3% | 存活 |
| 全冷缓存裸切（无折叠/无 Shield/无预热） | 1,000,000 QPS | 50.0× | 1,666.7% | 源站过载 |
| 全冷切流 + 仅开边缘请求折叠（削 80%） | 200,000 QPS | 10.0× | 333.3% | 源站过载 |
| 全冷切流 + 请求折叠 + Origin Shield（再削 60%） | 80,000 QPS | 4.0× | 133.3% | 源站过载 |
| Top-10k 预热（覆盖 55%）+ 折叠 + Shield（静态独立因子估算） | 36,000 QPS | 1.8× | 60.0% | 存活 |

![全冷缓存逃逸回源海啸：裸切暴涨 50 倍秒杀源站，预热加折叠压至 3.6 万 QPS](assets/20-edge-chaos-pop-evacuation-drill/fig-05.svg)

图 5 解释了为何 3 倍冗余的源站在全冷切流下仍会迅速过载：
- 常态 `98%` 命中率拦住了绝大部分并发。当冷缓存使命中率归零时，回源压力直接放大 `50.0 倍` 至 `100 万 QPS`，达到源站上限的 `16.7 倍`，网关、连接池与数据库会在数秒内锁死。
- 仅在备商开启单 POP 请求折叠（Request Coalescing，削减 `80%` 同键并发，见 [EDGE-07](./07-request-coalescing-thundering-herd.md)），回源仍有 `20 万 QPS`（源站上限 `3.3×`）。叠加 Origin Shield 再削减 `60%` 跨 POP 重复回源后，回源仍达 `8 万 QPS`（`1.33×` 上限），源站在重试放大下仍会过载。
- 要将回源稳定控制在 `6 万 QPS` 以内，须组合四重措施：
  1. 平时常年向备商 B 分配 `5%–10%` 真实底流保温（Active-Active Warm Standby），既让备商边缘盘与 Origin Shield 常驻热点内容，又能持续核验备商 TLS 证书、WAF 策略与回源白名单有效性。
  2. 定时导出 Top-10k 热键清单（覆盖约 `55%` 全网热点流量）并存放在与主商隔离的对象存储中，逃逸前并行预热备商 Origin Shield。
  3. 备商侧强制开启请求折叠与 Origin Shield。在 100% 切入的独立因子静态估算下，剩余 `45%` 流量经 `1 - (1 - 0.80)(1 - 0.60) = 92%` 折减压至 `36,000 QPS`，占 `60,000 QPS` 上限的 `60.0%`。由于线上冷尾并发折叠率通常低于头部，还须配合第 4 重阶梯放量摊平峰值。
  4. 按 `10% → 30% → 60% → 100%` 阶梯切流，每阶紧盯 RFC 9211 `Cache-Status` [[22]](https://datatracker.ietf.org/doc/html/rfc9211) 的命中率爬升与源站 CPU/QPS 水位，达标再推下一阶。主商故障修复后回切主商，同样须走 `5% → 20% → 50% → 90%` 慢坡，避免全冷主商引发二次回源冲击。

---

## 第 3 章 · 源站断连 `stale-if-error` 生存体系与混沌演练爆炸半径纪律

### 3.1 算例 4：中心源站断连 6 小时下的边缘保底生存算术

当中心源站失效时，核心机房断电、主库死锁或云专线中断会让源站 100% 返回 `502`/`503`/`504` 或超时。此时边缘网络不应把报错直接透传给全球用户，而应切换为只读保底防线。

将典型消费级全球业务流量按读写属性拆为三类：
- `70%` 静态与半静态可陈旧读：涵盖商品详情、资讯、媒体资源、公共配置与首页框架，常态签发 `Cache-Control: public, max-age=600`（10 分钟过期）。
- `20%` 边缘可降级动态读：涵盖推荐流与活动榜单，源站不可达时由边缘 Worker 读取边缘 KV 或对象存储中的热榜快照并返回 `200 OK`。
- `10%` 强一致交易与写入：涵盖下单支付、扣库存与登录改密，不可降级，返回明确维护提示并引导端侧退避。

用 `calc/20.py` 的 `model4_origin_outage_stale_survival` 对比源站 100% 断连 `5 分钟`、`30 分钟`、`2 小时`、`6 小时` 后，四种边缘保底架构的有效体验存活率：

| 边缘抗源站断连防线配置 | 断连 5 分钟存活率 | 断连 30 分钟存活率 | 断连 2 小时（120 m）存活率 | 断连 6 小时（360 m）存活率 |
|---|---:|---:|---:|---:|
| 无 `stale-if-error` + 无边缘降级 | 35.0% | 0.0% | 0.0% | 0.0% |
| 仅 `stale-if-error=3600`（1 小时） | 70.0% | 70.0% | 0.0% | 0.0% |
| 仅 `stale-if-error=86400`（24 小时） | 70.0% | 70.0% | 70.0% | 70.0% |
| `stale-if-error=86400` + 边缘 KV 降级快照（20%） | 90.0% | 90.0% | 90.0% | 90.0% |

![源站断连 6 小时保底算术：stale-if-error 加边缘快照保住 90% 核心可用](assets/20-edge-chaos-pop-evacuation-drill/fig-06.svg)

图 6 对比了不同配置的断连存活曲线：
- 未配 RFC 5861 `stale-if-error` [[14]](https://datatracker.ietf.org/doc/html/rfc5861) 与 RFC 9111 陈旧缓存服务语义 [[13]](https://datatracker.ietf.org/doc/html/rfc9111) 时，常态 `max-age=600`（10 分钟）在源站断连 10 分钟后即全部失效。随后边缘节点集中回源并将 `502`/`504` 返回用户，第 `30 分钟` 存活率归零。
- 对静态与半静态读显式签发 `Cache-Control: public, max-age=600, stale-while-revalidate=60, stale-if-error=86400`，同时在商业 CDN 开启双源自动故障转移 Origin Failover [[17]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/high_availability_origin_failover.html)（主源 5xx 或超时自动切向独立对象存储静态备份源），并将 `20%` 动态读绑定边缘 KV 定时刷新的降级快照。即使中心源站断连长达 `6 小时`，全球用户仍可保持 `90.0%` 核心浏览与降级存活，将全站中断降级为仅 `10%` 写操作受限的只读态。

![无控制面依赖的静态稳定逃逸链路：离线预渲染、独立 DNS 与一键阶梯切流](assets/20-edge-chaos-pop-evacuation-drill/fig-07.svg)

图 7 将平时保温、独立 DNS 触发、源站自适应卸荷与恢复期慢坡回切连成一条脱离故障主控制面的静态稳定逃逸路径。

### 3.2 算例 5：混沌演练爆炸半径、自动止损条件与错误预算纪律

许多团队认同混沌工程的价值，却长期把演练一再推迟，原因在于把演练等同于在生产全网无保护地断网，担心演练自身引发 P0 事故。

依据 Principles of Chaos Engineering [[1]](https://principlesofchaos.org/)、Google SRE Book 第 17 章 DiRT（Disaster Recovery Testing）[[2]](https://sre.google/sre-book/testing-reliability/)、AWS Well-Architected Reliability Pillar [[18]](https://docs.aws.amazon.com/wellarchitected/latest/framework/reliability.html) 与 AWS Fault Injection Service（FIS）[[5]](https://docs.aws.amazon.com/fis/latest/userguide/what-is.html)，生产混沌演练的核心是受控爆炸半径（Blast Radius）与自动止损条件（Stop Conditions）：
1. 建立稳态假设与三级源站保护梯次：明确实验期间不可突破的用户体验红线（区域切片可用性 `>= 99.9%`、LCP/TTFB P75 增量 `<= 150 ms`），并对源站设置递增三级阈值：`75%` 稳态演练告警线 → `80%` 本地自适应过载卸荷线 → `85%` 编排器自动止损熔断线。
2. 最小化爆炸半径：先从与真实用户物理隔离的纯影子或合成染色流量（`0.5%`）起步，验证无误后再扩展至单个低谷末梢 POP（`2%` 真实流量），连续三次演练无异常再推进至区域级 Game Day。
3. 强制绑定 30 秒自动止损熔断（Auto-Abort Stop Condition）：监控连续 2 个 15 秒窗口突破稳态红线时，编排器无需等待人工确认，在 30 秒内自动撤销故障注入并回退稳态。

对照月度 `99.95%` SLO（30 天总允许不可用错误预算为 `21.60 分钟`），用 `calc/20.py` 的 `model5_chaos_drill_blast_radius_budget` 核算四类演练模式的真实用户错误预算开销：

| 混沌演练爆炸半径与止损设计（对照 99.95% 月预算 21.60 min） | 受影响真实用户流量 | 止损前时长 | 切片故障率 | 真实用户等效中断 | 占月度错误预算比例 |
|---|---:|---:|---:|---:|---:|
| 反模式：全网 `100%` 裸注故障（无自动止损） | 100.0% | 15.0 min | 100.0% | 15.000 min | 69.44% |
| 高风险：单大区 `15%` 流量故障演练 | 15.0% | 20.0 min | 50.0% | 1.500 min | 6.94% |
| 推荐：单 POP 金丝雀 `2%` 流量 + 30 s 自动熔断 | 2.0% | 0.5 min | 20.0% | 0.002 min（0.12 s） | 0.01% |
| 零伤：纯影子/合成染色流量 `0.5%`（隔离真实用户） | 0.0% | 30.0 min | 100.0% | 0.000 min（0.00 s） | 0.00% |

![混沌演练爆炸半径算术：单 POP 2% 金丝雀加 30s 熔断仅耗 0.01% 月预算](assets/20-edge-chaos-pop-evacuation-drill/fig-08.svg)

图 8 量化了受控演练的风险上限。将爆炸半径约束在单 POP `2%` 金丝雀并配 30 秒（`0.5 min`）自动熔断，即便切片注入后立刻出现 `20%` 报错，系统也会在 30 秒内回滚。折算到全球总流量，等效中断仅 `0.12 秒`，占月度错误预算 `0.01%`；即便按未触发硬熔断的 10 分钟最坏折损上界估算也仅占 `0.19%`，远低于单次演练 `5.0%` 的预算上限。纯影子或合成染色演练对真实用户 SLO 损耗为 `0.00%`，可按周常态化执行，持续排查备商证书过期、新接口漏配 `stale-if-error` 与逃逸令牌失效等隐患。

---

## 第 4 章 · 阶梯逃逸自动止损编排器、BGP 优雅摘除与双源降级实现及演练推演

### 4.1 实现 1：多 CDN 阶梯逃逸与 30 秒 SLO 自动止损编排控制器（Python）

以下纯标准库 Python 控制器将第 1–3 章的安全约束落成可直接集成至独立逃逸控制面的双向状态机。第一，`check_pop_evacuation_safe` 校验全部输入非负、节点互异，并检查邻近 POP 溢出映射与区域总余量。第二，`run_staged_evacuation` 校验 `stages_pct` 合法范围 `[0, 100]`、单调方向及单步最大增幅 `max_step_pct`，禁止 `0% → 100%` 直接切流；它同时支持逃逸升权 `(10, 30, 60, 100)` 与恢复期降权慢坡 `(95, 80, 50, 10)`。第三，每阶经 `wait_fn` 观察并连续采样 `confirm_windows = 2` 个 15 秒窗口（30 秒防抖）判定 Stop Condition，`HELD_FOR_WARMUP` 断点续推时会先复检当前权重真实 CHR 达标再推进并保留 `rollback_anchor_pct`。第四，遥测异常或 `origin_max_qps <= 0` 时执行 fail-closed 自动回滚；若回滚本身异常，则返回 `status = "ROLLBACK_FAILED"` 并保留完整 `audit_log` 触发人工介入。

```python
#!/usr/bin/env python3
"""Edge chaos drill & staged multi-CDN evacuation/failback orchestrator with static-stability gate and 2-window auto-abort."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class PopCapacity:
    pop_id: str
    current_gbps: float
    capacity_gbps: float


@dataclass(frozen=True)
class LiveTelemetry:
    slice_avail_pct: float          # 四维切片真机 RUM + 拨测可用性（%）
    origin_qps: float               # 中心源站当前实时总 QPS
    origin_max_qps: float           # 中心源站安全承压红线 QPS（必须 > 0）
    target_cdn_chr_pct: float       # 目标承接 CDN 的 RFC 9211 Cache-Status 命中率（%）


def check_pop_evacuation_safe(
    evacuating_pop: PopCapacity,
    neighbors_with_spill_share: list[tuple[PopCapacity, float]],
    max_safe_util_pct: float = 90.0,
) -> tuple[bool, str]:
    """单 POP 摘除前静态稳定性校验：核实所有邻近 POP 按溢出份额吸收流量后均低于安全红线。"""
    if evacuating_pop.current_gbps < 0 or evacuating_pop.capacity_gbps <= 0:
        return False, f"BLOCKED: evacuating pop {evacuating_pop.pop_id} has invalid capacity/traffic"
    if not neighbors_with_spill_share:
        return False, "BLOCKED: no neighbor POPs provided"

    total_share = 0.0
    total_free_gbps = 0.0
    for nb, share in neighbors_with_spill_share:
        if nb.pop_id == evacuating_pop.pop_id:
            return False, f"BLOCKED: neighbor {nb.pop_id} cannot be the evacuating POP itself"
        if nb.capacity_gbps <= 0 or nb.current_gbps < 0 or not (0.0 < share <= 1.0):
            return False, f"BLOCKED: invalid capacity/traffic/share for neighbor {nb.pop_id}"
        total_share += share
        total_free_gbps += max(0.0, nb.capacity_gbps * (max_safe_util_pct / 100.0) - nb.current_gbps)
        projected_util = (nb.current_gbps + evacuating_pop.current_gbps * share) / nb.capacity_gbps * 100.0
        if projected_util > max_safe_util_pct:
            return (
                False,
                f"BLOCKED: evacuating {evacuating_pop.pop_id} pushes {nb.pop_id} to "
                f"{projected_util:.1f}% (> {max_safe_util_pct:.1f}%), trigger regional load-shedding first",
            )

    if total_share < 0.99 or evacuating_pop.current_gbps > total_free_gbps + 1e-6:
        return (
            False,
            f"BLOCKED: insufficient regional headroom (share={total_share:.2f}, free={total_free_gbps:.1f} Gbps)",
        )
    return True, f"SAFE: all {len(neighbors_with_spill_share)} neighbors stay <= {max_safe_util_pct:.1f}%"


def _safe_rollback(
    apply_dns_weight: Callable[[int], None],
    rollback_w: int,
    stage_pct: int,
    reason: str,
    audit_log: list[dict[str, object]],
) -> dict[str, object]:
    """Fail-closed 自动回滚：若回滚自身失败则捕获异常、保留审计并显式告警人工介入。"""
    try:
        apply_dns_weight(rollback_w)
    except Exception as exc:
        audit_log.append(
            {
                "stage_pct": stage_pct,
                "action": "ROLLBACK_FAILED",
                "target_rollback_pct": rollback_w,
                "reason": f"{reason}; rollback_error={exc}",
            }
        )
        return {
            "status": "ROLLBACK_FAILED",
            "final_weight_pct": stage_pct,
            "rollback_anchor_pct": rollback_w,
            "reason": f"CRITICAL_MANUAL_INTERVENTION: {reason}; rollback_error={exc}",
            "audit_log": audit_log,
        }
    audit_log.append(
        {
            "stage_pct": stage_pct,
            "action": "AUTO_ABORT_ROLLBACK",
            "rolled_back_to_pct": rollback_w,
            "reason": reason,
        }
    )
    return {
        "status": "ABORTED",
        "final_weight_pct": rollback_w,
        "rollback_anchor_pct": rollback_w,
        "reason": reason,
        "audit_log": audit_log,
    }


def run_staged_evacuation(
    current_weight_pct: int,
    stages_pct: tuple[int, ...] = (10, 30, 60, 100),
    rollback_anchor_pct: int | None = None,
    max_step_pct: int = 40,
    min_avail_pct: float = 99.9,
    max_origin_util_pct: float = 85.0,
    min_warm_chr_pct: float = 75.0,
    confirm_windows: int = 2,
    window_sec: float = 15.0,
    apply_dns_weight: Callable[[int], None] | None = None,
    read_telemetry: Callable[[int], LiveTelemetry] | None = None,
    wait_fn: Callable[[float], None] = lambda _sec: None,
) -> dict[str, object]:
    """执行双向（逃逸升权 / 恢复期降权）阶梯切流与连续 2 窗口（30 s）自动止损状态机。"""
    if apply_dns_weight is None or read_telemetry is None:
        raise ValueError("apply_dns_weight and read_telemetry callbacks are required")
    if not (0 <= current_weight_pct <= 100):
        raise ValueError(f"current_weight_pct must be in 0..100, got {current_weight_pct}")
    if not stages_pct or any(not (0 <= s <= 100) for s in stages_pct):
        raise ValueError("stages_pct must be non-empty with values in 0..100")

    # 校验方向与单调性，并强制拦截超过 max_step_pct 的跨度（彻底禁止 0% -> 100% 裸切）
    increasing = stages_pct[-1] >= current_weight_pct
    if increasing and any(stages_pct[i] >= stages_pct[i + 1] for i in range(len(stages_pct) - 1)):
        raise ValueError("ascending stages_pct must be strictly increasing")
    if (not increasing) and any(stages_pct[i] <= stages_pct[i + 1] for i in range(len(stages_pct) - 1)):
        raise ValueError("descending stages_pct must be strictly decreasing")

    pending = [s for s in stages_pct if (s >= current_weight_pct if increasing else s <= current_weight_pct)]
    prev_chk = current_weight_pct
    for s in pending:
        if abs(s - prev_chk) > max_step_pct:
            raise ValueError(f"stage jump {prev_chk}% -> {s}% exceeds max_step_pct={max_step_pct}%")
        prev_chk = s

    anchor = current_weight_pct if rollback_anchor_pct is None else rollback_anchor_pct
    audit_log: list[dict[str, object]] = []
    final_stage = stages_pct[-1]

    for step_w in pending:
        # 断点续推：若 step_w == current_weight_pct，不重复改 DNS，但强制重新核验当前阶梯的真实 CHR 与 SLO
        if step_w != current_weight_pct:
            apply_dns_weight(step_w)

        breach_streak = 0
        last_tel: LiveTelemetry | None = None
        last_origin_util = 0.0
        for _ in range(max(1, confirm_windows)):
            wait_fn(window_sec)
            try:
                tel = read_telemetry(step_w)
            except Exception as exc:
                return _safe_rollback(apply_dns_weight, anchor, step_w, f"telemetry_error={exc}", audit_log)
            if tel.origin_max_qps <= 0:
                return _safe_rollback(apply_dns_weight, anchor, step_w, "invalid origin_max_qps <= 0", audit_log)
            last_tel = tel
            last_origin_util = (tel.origin_qps / tel.origin_max_qps) * 100.0
            breached = (tel.slice_avail_pct < min_avail_pct) or (last_origin_util > max_origin_util_pct)
            breach_streak = (breach_streak + 1) if breached else 0

        assert last_tel is not None
        if breach_streak >= max(1, confirm_windows):
            reason = (
                f"2-window Stop Condition breached: avail={last_tel.slice_avail_pct:.3f}% "
                f"(min {min_avail_pct:.3f}%), origin_util={last_origin_util:.1f}% (max {max_origin_util_pct:.1f}%)"
            )
            return _safe_rollback(apply_dns_weight, anchor, step_w, reason, audit_log)

        # 缓存预热闸门：未达最终阶梯前，目标商 CHR 未达标则冻结在当前阶梯并保留安全回滚锚点
        if step_w != final_stage and last_tel.target_cdn_chr_pct < min_warm_chr_pct:
            audit_log.append(
                {
                    "stage_pct": step_w,
                    "action": "HOLD_FOR_CACHE_WARMUP",
                    "chr_pct": last_tel.target_cdn_chr_pct,
                    "origin_util_pct": round(last_origin_util, 1),
                }
            )
            return {
                "status": "HELD_FOR_WARMUP",
                "final_weight_pct": step_w,
                "rollback_anchor_pct": anchor,
                "reason": f"target_cdn_chr {last_tel.target_cdn_chr_pct:.1f}% < {min_warm_chr_pct:.1f}%",
                "audit_log": audit_log,
            }

        anchor = step_w
        current_weight_pct = step_w
        audit_log.append(
            {
                "stage_pct": step_w,
                "action": "PROMOTED",
                "chr_pct": last_tel.target_cdn_chr_pct,
                "origin_util_pct": round(last_origin_util, 1),
            }
        )

    return {
        "status": "COMPLETED",
        "final_weight_pct": current_weight_pct,
        "rollback_anchor_pct": anchor,
        "audit_log": audit_log,
    }
```

### 4.2 实现 2：BIRD 2.x BGP RFC 8326 优雅单 POP 摘除与 NGINX 双源降级兜底配置

生产落地单 POP 优雅排空与中心源站断连保底生存，依赖下面两段标准配置。

第一段用于自建边缘主机级 Anycast 宣告器（Anycast VIP 绑定在本地 `lo`，路由表不由 BIRD 写入内核），演示 BIRD 2.x 的 RFC 8326 `GRACEFUL_SHUTDOWN`（`65535:0`）开关配置。演练或维护摘除单 POP 时，将 `define POP_DRAIN = true;` 并执行 `birdc configure`，即可向所有上游 eBGP 邻居打上标准 `GRACEFUL_SHUTDOWN` 社区与高 `MED`。按 RFC 4271，`LOCAL_PREF` 不会跨 eBGP 传播，实际执行 `bgp_local_pref = 0` 的是对端运营商的 eBGP import filter；附带的 `AS-Path Prepend` 仅作非 RFC 8326 对端兜底。出口过滤器同时限制仅宣告己方授权 Anycast 前缀，符合 MANRS 防前缀泄漏规范 [[21]](https://manrs.org/)：

```conf
# /etc/bird/bird.conf — BIRD 2.x 主机级 Anycast 单 POP RFC 8326 GRACEFUL_SHUTDOWN (65535:0) 配置
# 说明：本配置假定 Anycast VIP 绑在本地 lo、不经 protocol kernel 写内核路由表；若作为边缘路由器启用
# protocol kernel，必须在 kernel export filter 中拒绝 anycast_v4 的 blackhole 路由防本机自黑洞，
# 并在 protocol kernel 中同步开启 graceful restart on；无损重启守护进程须执行 birdc graceful restart + bird -R。
router id 198.51.100.10;
define LOCAL_AS   = 65001;
define POP_DRAIN  = false;   # 演练或维护摘除时改为 true 并执行 birdc configure 排空流量

protocol device { scan time 10; }

protocol static anycast_v4 {
    ipv4;
    route 203.0.113.0/24 blackhole;
}

filter export_anycast_edge {
    # MANRS 出口硬过滤：严禁泄露任何非授权 Anycast 前缀
    if net != 203.0.113.0/24 then reject;
    if POP_DRAIN then {
        # RFC 8326 Well-known GRACEFUL_SHUTDOWN community (65535:0)
        # 由上游对端 eBGP import filter 匹配 (65535,0) 后执行 bgp_local_pref = 0（LOCAL_PREF 不跨 eBGP 传递）
        bgp_community.add((65535, 0));
        bgp_med = 65535;
        bgp_path.prepend(LOCAL_AS);
        bgp_path.prepend(LOCAL_AS);
    }
    accept;
}

protocol bgp transit_upstream_a {
    local as LOCAL_AS;
    neighbor 192.0.2.1 as 64512;
    graceful restart on;       # RFC 4724 守护进程计划内重启不中断转发面（需配合 birdc graceful restart）
    ipv4 {
        export table on;       # 允许 birdc show route export 查看真实 Adj-RIB-Out 社区属性
        import none;
        export filter export_anycast_edge;
    };
}
```

第二段是边缘代理 NGINX 应对中心源站断连的分层保底配置。配置首先将 `10%` 强写与鉴权接口（`/api/write/`、`/checkout`、`/auth/`）拆出独立 `location`，禁用缓存与静态降级，源站故障时返回明确 `503` 维护 JSON。只读内容入口开启 `proxy_cache`，保留 `$is_args$args` 防带参页面碰撞，先执行 `proxy_hide_header Cache-Control` 且不加 `always` 避免污染 `4xx`/`5xx`，并设置 `inactive=48h` 防止冷对象在 24 小时宽限内被提前淘汰。同时配置 `proxy_cache_use_stale`；若显式写入 `http_500..504`，NGINX 会在源站故障期间持续放行陈旧缓存直至恢复，若需严格按 24 小时封顶，则由源站下发 `stale-if-error=86400` 并不在 `proxy_cache_use_stale` 中硬写 `http_5xx`。缓存未命中且主源报 `5xx` 时，仅允许 `GET`/`HEAD` 通过 `@fallback_snapshot` 经 `rewrite ... break` 转交独立零出口对象存储托管的静态快照源，并响应 `Cache-Control: no-store` 防主源恢复后下游滞留降级页：

```nginx
# /etc/nginx/conf.d/edge-origin-outage-survival.conf — 强写隔离 + 源站断连陈旧缓存兜底 + 只读双源快照转移
# 注：upstream 动态域名解析在 NGINX >= 1.27.3 可配 zone + resolver + server ... resolve; 旧版须确保上游使用固定 VIP
resolver 169.254.169.253 valid=30s ipv6=off;
proxy_cache_path /mnt/nvme-cache/survival levels=1:2 keys_zone=edge_survival:256m max_size=100g inactive=48h use_temp_path=off;

upstream primary_origin {
    zone primary_origin_zone 64k;
    server origin-primary.example.internal:443 resolve max_fails=3 fail_timeout=15s;
    keepalive 64;
}

upstream static_snapshot_fallback {
    zone fallback_zone 64k;
    server snapshots-r2.example-fallback.net:443 resolve;  # 与主云物理隔离的离线预渲染静态快照源
    keepalive 32;
}

server {
    listen 443 ssl;
    http2 on;                                      # 需 NGINX >= 1.25.1
    server_name www.example.com;
    ssl_certificate     /etc/nginx/certs/www.example.com.fullchain.pem;
    ssl_certificate_key /etc/nginx/certs/www.example.com.privkey.pem;

    # 1. 强写与鉴权接口（10%）：严格禁用缓存与静态快照降级，防私密响应污染或 POST 打静态源报 405
    location ~ ^/(api/write|checkout|auth)(/|$) {
        proxy_pass https://primary_origin;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host www.example.com;
        proxy_ssl_server_name on;
        proxy_ssl_name origin-primary.example.internal;
        proxy_ssl_verify on;
        proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;
        proxy_cache off;
        proxy_intercept_errors on;
        error_page 502 503 504 = @write_maintenance;
    }

    location @write_maintenance {
        default_type application/json;
        add_header Cache-Control "no-store" always;
        add_header Retry-After "60" always;
        return 503 '{"status":"degraded","message":"write service temporarily unavailable"}';
    }

    # 2. 可陈旧读与边缘可降级读（90%）：带参缓存键 + 陈旧缓存兜底 + 仅 GET/HEAD 转静态快照源
    location / {
        proxy_pass https://primary_origin;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host www.example.com;
        proxy_ssl_server_name on;
        proxy_ssl_name origin-primary.example.internal;
        proxy_ssl_verify on;
        proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;
        proxy_connect_timeout 2s;
        proxy_read_timeout 5s;

        proxy_cache edge_survival;
        proxy_cache_key "$scheme$host$uri$is_args$args";
        proxy_cache_valid 200 10m;
        proxy_cache_lock on;
        proxy_cache_lock_timeout 5s;
        # inactive=48h 保证冷对象在 24h 故障窗内不被零访问淘汰；显式 http_5xx 令源站故障期持续服务陈旧缓存直至恢复
        proxy_cache_use_stale error timeout invalid_header updating http_500 http_502 http_503 http_504;
        proxy_cache_background_update on;

        # 先隐藏主源 Cache-Control 并仅对 2xx/3xx（不加 always）统一下发陈旧策略，杜绝双头或污染 4xx/5xx
        proxy_hide_header Cache-Control;
        add_header Cache-Control "public, max-age=600, stale-while-revalidate=60, stale-if-error=86400";
        add_header X-Edge-Survival $upstream_cache_status always;

        # 若对象未命中本地缓存且主源彻底报 5xx，拦截并转交独立静态降级快照源
        proxy_intercept_errors on;
        error_page 500 502 503 504 = @fallback_snapshot;
    }

    location @fallback_snapshot {
        # 仅允许安全只读方法降级至静态快照，拦截其余写方法防对象存储报 405
        if ($request_method !~ ^(GET|HEAD)$) { return 503; }
        rewrite ^/$ /degraded/index.html break;
        rewrite ^ /degraded$uri break;
        proxy_pass https://static_snapshot_fallback;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host snapshots-r2.example-fallback.net;
        proxy_ssl_server_name on;
        proxy_ssl_name snapshots-r2.example-fallback.net;
        proxy_ssl_verify on;
        proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;
        proxy_connect_timeout 2s;
        proxy_read_timeout 3s;
        proxy_hide_header Cache-Control;
        add_header Cache-Control "no-store, max-age=0" always;
        add_header X-Edge-Degraded "1" always;
        proxy_intercept_errors on;
        error_page 404 =503 @write_maintenance;
    }
}
```

### 4.3 【示意】季度 Game Day 推演：单 POP 摘除与主商阶梯逃逸暴露的三处隐患

将本章算例 1–5 与两段配置放入一次季度生产 Game Day 推演中（本节基于前文模型构造，不指向任何特定真实机构）：

- 周三 14:00（演练前门禁核查）：演练指挥官选定全球流量占比 `2%` 的低谷 POP `sin02`（容量 `100 Gbps`，当前负载 `52 Gbps`）作为摘除靶点，先运行 `check_pop_evacuation_safe` 校验全部邻近 POP。测算确认等容最近邻 `sin01`（容量 `100 Gbps`，当前负载 `52 Gbps`）吸收 `60%` 溢出流量（`31.2 Gbps`）后升至 `83.2%`，其余 `40%` 溢出由另外两座低水位邻近 POP 承接，均低于 `90%` 红线。同时核对月度 `99.95%` 错误预算充裕，连续 2 窗口（30 秒）自动止损钩子已接入四维切片告警系统。
- 14:10（第一阶段：触发 RFC 8326 优雅摘除，暴露第 1 处隐患）：运维将 `sin02` 的 `POP_DRAIN` 设为 `true` 并执行 `birdc configure`。90 秒内绝大多数运营商连接平稳跌零，`sin01` 负载升至 `81%` 未过载，但四维面板报出某区域小众运营商 `503` 告警。排查 3 分钟确认该运营商上游路由器忽略了 `GRACEFUL_SHUTDOWN` 社区，直到 180 秒后断会话才硬切路由。演练团队随即录入整改项：先核查该 Peer 是否用高 `LOCAL_PREF` 锁死直连路由；若是，单纯 `AS-Path Prepend` 无效，须配置对端专属降优先级社区或提前协同排空；若非高 `LOCAL_PREF` 直连，则将默认 `2x` Prepend 提至 `4x`，待流量跌零后再撤会话。
- 14:30（第二阶段：演练主商 A → 备商 B 阶梯逃逸，暴露第 2、第 3 处隐患）：团队对测试子域名运行实现 1 的 `run_staged_evacuation`，在独立托管的 Route 53（TTL `60 s`）将备商 B 权重按 `5% → 10% → 30%` 推进。`10%` 阶梯平稳通过，推至 `30%` 仅 30 秒后（连续 2 个 15 秒窗口触发 Stop Condition），编排器自动执行 `AUTO_ABORT_ROLLBACK`，将权重回滚至安全锚点 `10%`。审计日志定位出两处隐患：第一，当天上午灰度的某新图片路径漏向备商 B 同步回源鉴权头，在 `10%` 流量下未触发 `99.9%` 告警，放到 `30%` 后暴露源站 `403`；第二，备商 B 测试域漏开 Origin Shield，导致 `30%` 阶梯冷回源速率达到预期的 `2.5 倍`。仅消耗 `0.01%` 月错误预算的小半径演练，提前排除了真实主商故障时的两处连带故障点。

![全球边缘混沌演练与整网逃逸上线前六项硬门禁](assets/20-edge-chaos-pop-evacuation-drill/fig-09.svg)

图 9 总结了全球边缘混沌演练与整网逃逸上线前的六项硬门禁，对应第 5 章 12 条 Runbook 逐项落地验证。

---

## 第 5 章 · 全球边缘混沌演练与整网逃逸验收 Runbook

未经定期生产演练验证的逃逸预案，在真实故障中难以按预期生效。以下 12 项 Runbook 须纳入季度 Game Day 清单，并留存可复查的演练审计记录。

- [ ] **#1 每月核验全网核心 POP 晚高峰静态稳定水位红线（`<= 60%`）**：拉取各大区近 30 天晚高峰 P95 CPU 与网卡带宽利用率，逐个按 `u * 1.60`（60% 热点溢出）测算最近邻承压。超出 `90%` 的区域须先扩容或演练自适应过载卸荷，避免长期携带级联风险。
- [ ] **#2 季度演练单 POP BGP RFC 8326 优雅排空与 MANRS 出口过滤校验**：在低谷时段选定单一小流量 POP 启用 `GRACEFUL_SHUTDOWN`（`65535:0`），验证 60–180 秒内连接平滑排空且无路由泄漏。同步排查忽略 RFC 8326 社区的特殊运营商 Peer；注意 BIRD 2.x 输出标准社区时逗号后无空格，形如 `(65535,0)`。
  ```bash
  birdc 'show protocols all transit_upstream_a'
  birdc 'show route export transit_upstream_a all' | grep -E '203\.0\.113\.0/24|\(65535, ?0\)'
  ```
- [ ] **#3 审计权威 DNS 托管物理隔离性与完整 CNAME 链最小 TTL（`<= 60 s`）**：先查主域名权威 NS 与 CNAME 记录 TTL，再对跨区 CNAME 目标域继续执行 `dig +trace`。由于权威服务器不跨区递归，须分段追完最终 A/AAAA TTL 与独立 NS 归属，确保主 CDN 控制面瘫痪时权威 DNS 仍可独立登录下发逃逸变更。
  ```bash
  dig +trace +nocmd www.example.com A | awk '!/^;/ && NF>=5 {print $1, $2, $4, $5}'
  CNAME_TARGET=$(dig +short www.example.com CNAME | head -n 1)
  [ -n "$CNAME_TARGET" ] && dig +trace +nocmd "$CNAME_TARGET" A | awk '!/^;/ && NF>=5 {print $1, $2, $4, $5}'
  ```
- [ ] **#4 验证多商逃逸 CLI / API 凭据与无控制面依赖的隔离操作链路**：在屏蔽主 CDN 控制台与主云管控平面的隔离跳板机上，使用独立密钥调用第三方权威 DNS 变更权重并执行回滚，确认登录逃逸系统不依赖故障 SSO 或故障主 CDN。
- [ ] **#5 核查备商常年 `5%–10%` 真实保温底流与配置一致性（TLS / WAF / 回源头）**：每周自动化比对主商与备商的 TLS 证书到期时间、WAF 规则、Cache Key 规范与源站鉴权头，确认备商在 5% 底流下 `2xx`/`4xx`/`5xx` 分布与主商偏差 `< 0.05%`。
- [ ] **#6 实测 Top-10k 热键清单独立落盘与一键冷缓存预热吞吐**：核对每小时导出的 Top-10k 热门 URL 清单是否存于与主 CDN 物理隔离的对象存储，并在测试域演练并行预热备商 Origin Shield，记录预热耗时与 RFC 9211 `Cache-Status` 命中率爬升曲线。
- [ ] **#7 演练中心源站 100% 断连下的 `stale-if-error=86400` 兜底存活**：在预发边缘节点或染色请求流上注入源站 `503` 或建连超时（模拟断连 30 分钟以上），核实已缓存的静态与半静态读持续返回 `200 OK` 并带陈旧状态标记，强写接口返回受控 `503` JSON，不向用户透传 `502`/`504`。
  ```bash
  curl -sS -D - -o /dev/null --resolve www.example.com:443:198.51.100.20 \
    -H 'X-Chaos-Inject: origin-503' "https://www.example.com/" | grep -iE 'HTTP/|cache-control|x-edge-survival|x-edge-degraded'
  ```
- [ ] **#8 验证边缘双源自动故障转移（Origin Failover）与静态降级快照新鲜度**：检查独立对象存储托管的首页与热榜静态降级快照是否按分钟或小时定时刷新且无敏感信息泄露。实测主源站未命中并返回 `502`/`504` 时，边缘须在 5 秒内转交 `@fallback_snapshot` 返回 `200` 且带 `Cache-Control: no-store` 的降级页。
- [ ] **#9 强制验收所有混沌注入实验已绑定 30 秒自动止损条件（Stop Condition）**：审查混沌演练平台与编排脚本（实现 1），禁止启动无自动止损阈值的生产实验。演练前先注入一条模拟告警，确认连续 2 窗口（30 秒）自动熔断回滚链路生效。
- [ ] **#10 核对单次混沌演练爆炸半径与月度错误预算红线（`<= 5%` 月预算）**：每次 Game Day 开跑前按算例 5 公式核算最坏情况下的真实用户全球等效中断秒数与预算占比。当月度剩余错误预算低于 `30%` 时，自动冻结全部生产混沌演练，优先消化稳定性债。
- [ ] **#11 演练故障修复后回切主商的慢坡重建防二次过载流程**：完成主商切备商演练后，不得将流量从 `0%` 一次切回 `100%` 主商。须用实现 1 的降权慢坡按 `95% → 80% → 50% → 10%` 退回备商权重（主商同步升至 `5% → 20% → 50% → 90%`），每阶等待 3–5 分钟确认主商 `Cache-Status` 命中率稳在 `>= 75%` 且源站 QPS 无尖峰后再推进。
- [ ] **#12 每次 Game Day 结束后 48 小时内输出无责复盘与隐患整改追踪**：将演练暴露的隐性耦合（忽略 RFC 8326 的 Peer、漏同步的备商 WAF 与证书、回源白名单缺失、端侧长连接黏滞）录入缺陷追踪并设定截止日，在下一次季度演练中回归确认。

单 POP `62.5%` 静态稳定容量红线、独立权威 DNS `30–60 s` TTL、全冷缓存四重护源、`stale-if-error=86400` 源站断连兜底，以及 `2%` 金丝雀配 30 秒自动止损，构成了全球边缘可重复验证的逃逸基线。全书 20 篇正文的 240 项运维清单与公开事故档案汇总于下一篇 [EDGE-21｜运维清单总表与公开事故案例库](./21-edge-runbook-index.md)，全书速查公式与可执行计算器见 [EDGE-22｜全球边缘速查算术手册](./22-edge-arithmetic.md)。

---

## 参考文献

[1] Principles of Chaos Engineering Community. Principles of Chaos Engineering (2026) [https://principlesofchaos.org/](https://principlesofchaos.org/)

[2] Google SRE Book. Chapter 17: Testing for Reliability & DiRT (2016) [https://sre.google/sre-book/testing-reliability/](https://sre.google/sre-book/testing-reliability/)

[3] Google SRE Book. Chapter 22: Addressing Cascading Failures (2016) [https://sre.google/sre-book/addressing-cascading-failures/](https://sre.google/sre-book/addressing-cascading-failures/)

[4] Google SRE Book. Chapter 21: Handling Overload (2016) [https://sre.google/sre-book/handling-overload/](https://sre.google/sre-book/handling-overload/)

[5] Amazon Web Services. What Is AWS Fault Injection Service (FIS)? (2026) [https://docs.aws.amazon.com/fis/latest/userguide/what-is.html](https://docs.aws.amazon.com/fis/latest/userguide/what-is.html)

[6] Fastly. Summary of June 8 Outage (2021) [https://www.fastly.com/blog/summary-of-june-8-outage](https://www.fastly.com/blog/summary-of-june-8-outage)

[7] Cloudflare. Cloudflare Outage on July 17, 2020 (2020) [https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)

[8] Cloudflare. Cloudflare Outage on June 21, 2022 (2022) [https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/)

[9] Cloudflare. Post-mortem on Cloudflare Control Plane and Analytics Outage (2023) [https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)

[10] Meta Engineering. More Details About the October 4 Outage (2021) [https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)

[11] P. Francois, B. Decraene, C. Pelsser, K. Patel, C. Filsfils (IETF). RFC 8326: Graceful BGP Session Shutdown (2018) [https://datatracker.ietf.org/doc/html/rfc8326](https://datatracker.ietf.org/doc/html/rfc8326)

[12] S. Sangli, E. Chen, R. Fernando, J. Scudder, Y. Rekhter (IETF). RFC 4724: Graceful Restart Mechanism for BGP (2007) [https://datatracker.ietf.org/doc/html/rfc4724](https://datatracker.ietf.org/doc/html/rfc4724)

[13] R. Fielding, M. Nottingham, J. Reschke (IETF). RFC 9111: HTTP Caching (2022) [https://datatracker.ietf.org/doc/html/rfc9111](https://datatracker.ietf.org/doc/html/rfc9111)

[14] M. Nottingham (IETF). RFC 5861: HTTP Cache-Control Extensions for Stale Content (2010) [https://datatracker.ietf.org/doc/html/rfc5861](https://datatracker.ietf.org/doc/html/rfc5861)

[15] Amazon Web Services. Configuring DNS Failover in Amazon Route 53 (2026) [https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover.html](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover.html)

[16] Cloudflare. Cloudflare Load Balancing — Traffic Steering & Failover (2026) [https://developers.cloudflare.com/load-balancing/understand-basics/traffic-steering/](https://developers.cloudflare.com/load-balancing/understand-basics/traffic-steering/)

[17] Amazon Web Services. Optimizing High Availability with CloudFront Origin Failover (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/high_availability_origin_failover.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/high_availability_origin_failover.html)

[18] Amazon Web Services. AWS Well-Architected Framework — Reliability Pillar (2026) [https://docs.aws.amazon.com/wellarchitected/latest/framework/reliability.html](https://docs.aws.amazon.com/wellarchitected/latest/framework/reliability.html)

[19] Amazon Builders' Library. Static Stability Using Availability Zones (2020) [https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones)

[20] Amazon Builders' Library. Using Load Shedding to Avoid Overload (2020) [https://builder.aws.com/content/3Eun1EEyX6p2e3VYNyRLSJzLuMV/using-load-shedding-to-avoid-overload](https://builder.aws.com/content/3Eun1EEyX6p2e3VYNyRLSJzLuMV/using-load-shedding-to-avoid-overload)

[21] Internet Society. MANRS — Mutually Agreed Norms for Routing Security (2026) [https://manrs.org/](https://manrs.org/)

[22] M. Nottingham (IETF). RFC 9211: The Cache-Status HTTP Response Header Field (2022) [https://datatracker.ietf.org/doc/html/rfc9211](https://datatracker.ietf.org/doc/html/rfc9211)

---

上一篇：[EDGE-19｜边缘可观测与经济性｜CDN 95 计费与出口税 FinOps：5 分钟峰值算术、跨云回源税、热冷分层与多商成本调度](./19-cdn-95th-billing-egress-finops.md) · [目录](./README.md) · 下一篇：[EDGE-21｜运维清单总表与公开事故案例库](./21-edge-runbook-index.md)
