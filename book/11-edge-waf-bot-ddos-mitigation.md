# EDGE-11｜边缘计算与流量治理｜边缘 L7 WAF、Bot 防护与 DDoS 清洗：规则误杀、ReDoS 自锁与清洗容量过载

> **核心主张**：边缘安全层运行在每条生产请求的同步热路径上，设计失衡时会先于源站成为全网单点故障。工程底线在于按成本分层拦截：在协议流状态机层按 `RST_STREAM` 速率掐断 HTTP/2 Rapid Reset 不对称放大，在 WAF 层锁定线性时间自动机并跑满 7 天影子模式阻断 ReDoS 自锁与误杀，在限速和清洗层补齐预分片滑动窗口、Anycast 局部 BGP 泄洪与源站 mTLS 回源校验。
>
> **问题边界**：本篇定量拆解边缘 L7 WAF、Bot 管理与 DDoS 清洗上线及应急期间的五类高发风险——HTTP/2 Rapid Reset 协议放大、回溯正则 ReDoS 全球自锁、规则误杀耗尽月度错误预算、Anycast 区域热点过载，以及跨 POP 异步限速漏放与全站 JS 挑战误伤 API/Webhook。

## 核心结论

- **协议层流取消攻击绕过了并发流上限，需在连接状态机层按 Reset 速率断连**：RFC 9113 定义的 `SETTINGS_MAX_CONCURRENT_STREAMS` 仅限制同时打开的并发流数，未约束客户端发出 `HEADERS` 后立即发 `RST_STREAM` 的速率 [[7]](https://datatracker.ietf.org/doc/html/rfc9113)。2023 年 10 月 CISA、Cloudflare、Google Cloud 与 AWS 同步披露 CVE-2023-44487 实战峰值分别达到 `201M`、`398M` 与 `155M` RPS [[2]](https://blog.cloudflare.com/technical-breakdown-http2-rapid-reset-ddos-attack/) [[3]](https://cloud.google.com/blog/products/identity-security/how-it-works-the-novel-http2-rapid-reset-ddos-attack) [[4]](https://aws.amazon.com/blogs/security/how-aws-protects-customers-from-ddos-events/) [[5]](https://www.cisa.gov/news-events/alerts/2023/10/10/http2-rapid-reset-vulnerability-cve-2023-44487)。按 `calc/11.py` 算例 1 核算，单条 `10 Mbps` 连接发送 `80 B` 帧对即可打出 `15,625 RPS`（为正常 `100 流 / 50 ms` 连接上限 `2,000 RPS` 的 `7.812×`），伴随 `30.0×` 服务端 CPU 放大；20,000 条受控连接即可打出 `312.5 M RPS` 并消耗 `46,875` 个服务端核。根治方法是限制单连接 `RST_STREAM` 速率与单周期新建流预算，超限即发 `GOAWAY` 并断开 TCP。
- **回溯型正则引擎在热路径上存在指数自锁风险，引擎线性化与跨 POP 灰度缺一不可**：Russ Cox 的经典评测指出，病理模式在回溯引擎（PCRE/Perl）下呈 $`O(2^n)`$ 指数耗时，而在 Thompson NFA（Google RE2 / Rust `regex`）下保持线性 $`O(n)`$，29 字符输入仅约 `20 microseconds` [[8]](https://swtch.com/~rsc/regexp/regexp1.html) [[9]](https://github.com/google/re2) [[10]](https://docs.rs/regex/latest/regex/)。算例 2 显示，输入长度从 `n = 15` 增至 `n = 30` 时，回溯耗时从 `0.33 ms` 跃升至 `10,737.42 ms`（线性引擎的 `715,827.9×`）。2019 年 7 月 2 日 Cloudflare 在 `13:42 UTC` 下发一条处于 `simulate` 影子模式、含 `.*(?:.*=.*)` 的 XSS 规则后，3 分钟内全球 POP CPU 升至 100%，造成持续 `27 minutes` 的全网 HTTP `502` 中断（`14:07 UTC` 触发全局熔断、`14:09 UTC` 恢复）[[1]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。该事故证明影子模式能防规则误杀，但防不住同步路径 ReDoS 自锁。
- **WAF 误杀与流量域错配会快速耗尽月度错误预算**：按算例 3 对 `1,000,000 QPS` 站点核算，`1.0%` 误杀率每分钟误伤 `60 万` 正常请求，仅 `36.0 小时` 即耗尽 `99.95%` 月度错误预算（`99.99%` 仅 `7.2 小时`）；`5.0%` 误杀率更是 `7.2 小时` 或 `1.44 小时` 即违约。因此托管规则升级（如 OWASP CRS 偏执度上调）与自定义拦截规则应先跑满 7 天 Log-Only（Cloudflare）或 Count Mode（AWS WAF），将误杀压至 `< 0.01%`，并将浏览器页面挑战（无感 Turnstile）与 `/api/*`、`/webhooks/*` 密钥或 mTLS 路径拆轨 [[11]](https://coreruleset.org/docs/) [[13]](https://developers.cloudflare.com/waf/) [[15]](https://developers.cloudflare.com/turnstile/) [[19]](https://docs.aws.amazon.com/waf/latest/developerguide/waf-chapter.html)。
- **Anycast 总量不等于局部安全，异步本地限速防不住分布式代理池，暴露源站 IP 会使整套清洗失效**：算例 4 表明，面对 `12 Tbps` 洪峰，2 座 `4 Tbps` 中心清洗中心直接以 `150%` 过载溢出 `4.0 Tbps`。200 个 Anycast POP（总计 `30 Tbps`）均衡吸收时负载仅 `40%`，但若 `40%` 攻击（`4.8 Tbps`）集中落入单区 20 POP（容量 `3.0 Tbps`），局部仍以 `160%` 过载溢出 `1.8 Tbps`。算例 5 表明，全球限速目标 `100 req/s` 下，攻击者跨 20 个 POP 利用异步固定窗口发包时漏放峰值达 `4,000 req/s`（`40.0×`）；改用预分片配额加滑动窗口可将漏放稳在 `1.25×`（`125 req/s`）。源站还须通过边缘回源 CIDR 白名单与 mTLS 双向证书封死直连绕过通道 [[14]](https://developers.cloudflare.com/waf/rate-limiting-rules/) [[16]](https://developers.cloudflare.com/ddos-protection/) [[20]](https://docs.aws.amazon.com/waf/latest/developerguide/shield-chapter.html)。

从全书四个工程维度看，本篇在路由与收敛层对比中心 BGP 清洗与全球 Anycast 边缘在区域热点下的溢出与 BGP 泄洪边界。在命中与护源层确立 XDP 丢包、HTTP/2 流控、线性 WAF 与源站 mTLS 回源四道防线。在端网与体验层拆解全站 JS 挑战与高偏执度 CRS 对原生 App、第三方 Webhook 与合法爬虫的误伤机理。在经济与韧性层结合 2019-07-02 与 2023-10 两次行业事故及 5 个模型、12 项 Runbook 约束防护变更的故障半径。

![边缘 L7 防护四重流水线：先在低成本协议层拦截，再进入高成本规则与行为判定](assets/11-edge-waf-bot-ddos-mitigation/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 并发流上限设为 100 为何仍被小僵尸网络打出亿级 RPS | HTTP/2 Rapid Reset（CVE-2023-44487）、`RST_STREAM` 预算、30× CPU 放大 | RFC 9113、Envoy/NGINX/Pingora 流控 |
| 第 2 章 | 一条未灰度 XSS 正则为何 3 分钟耗尽全网边缘 CPU | 回溯引擎 $`O(2^n)`$ vs Thompson NFA $`O(n)`$、2019-07-02 复盘 | Google RE2、Rust `regex`、CI 静态扫描 |
| 第 3 章 | WAF 误杀率 1% 多快耗尽 SLO、为何应急开挑战会打断支付回调 | 错误预算耗尽模型、OWASP CRS 异常积分、Turnstile vs API 拆轨 | Log-Only / Count Mode、Verified Bots |
| 第 4 章 | 30 Tbps 边缘为何还会局部丢包、限速 100 req/s 为何漏放 4,000 | Anycast 热点泄洪、预分片滑动窗口、源站 CIDR + mTLS 防绕过 | BGP Communities、Authenticated Origin Pulls |
| 第 5 章 | 生产代理怎么配、CI 怎么拦坏正则、撞库加误切开关怎么演化 | NGINX 流控与双层限速模板、Python 静态门禁、复合示意推演 | `nginx -T`、Python CI Gate |
| 第 6 章 | 值班遭遇 `502` CPU 自锁、`403` 误杀潮或源站绕过怎么止血 | 12 项量化排障清单与 POSIX `awk` 规则聚合命令 | `curl`、`awk`、Envoy `/stats`、紧急 Bypass |

---

## 第 1 章 · 分层丢弃成本与 HTTP/2 Rapid Reset 协议放大

把 WAF、Bot 治理与 DDoS 清洗从中心机房推向全球边缘接入点（见 [EDGE-01](./01-anycast-bgp-edge-ingress.md) 与 [EDGE-04](./04-edge-tls-quic-http3.md)），本质是拿边缘的分布式带宽与就近算力换取源站机房的存活空间。但边缘节点自身的每瓦算力与单核事件循环同样有限。在亿级 RPS 洪峰下，边缘能否扛住攻击取决于分层丢弃成本：越靠近底层的丢弃单包开销越低；若把本应在网卡或协议层掐断的恶意流放进完整 L7 规则引擎、JSON 解析器或 Bot 评分模型，安全组件就会先于源站耗尽 CPU。

正常请求生命周期中，边缘节点每经过一层，单请求算力开销大致跃升两个数量级：
- 网卡与内核 XDP/eBPF 层丢弃畸形 TCP SYN 或 UDP 反射包，耗时数十至数百纳秒；
- TLS 终止、HTTP/2 帧头解码与 HPACK 状态表更新耗时数十至数百微秒；
- 执行包含数百条规则的 L7 WAF 正则扫描、请求体解压与 Bot 评分，耗时达到毫秒级。

2023 年秋季出现的 HTTP/2 Rapid Reset 攻击打破了既有防御假设，原因在于它精准落在了第一层与第二层之间的协议状态机盲区。

### 1.1 RFC 9113 流状态机缺陷：并发流配额为何被连续取消绕过

RFC 9113 定义的 HTTP/2 在单条 TCP 连接上引入多路复用流（Stream），以解决 HTTP/1.1 应用层队头阻塞 [[7]](https://datatracker.ietf.org/doc/html/rfc9113)。为防止单个恶意客户端耗尽服务端内存与工作队列，服务端在建连初期通过 `SETTINGS` 帧通告 `SETTINGS_MAX_CONCURRENT_STREAMS`（主流边缘网关与 Web 服务器常见默认值为 `100`）。

在正常浏览器或 App 模型下，并发槽位配合利特尔法则构成单连接请求速率上限：设服务端处理并响应一次请求的平均耗时为 $`R`$，单连接最大并发流数为 $`C`$，则客户端持续吞吐上限为：

$$
\lambda_{\mathrm{normal}} = \frac{C}{R}
$$

取典型参数 $`C = 100`$、$`R = 50\text{ ms} = 0.05\text{ s}`$，单条正常 HTTP/2 连接的吞吐上限仅为 `2,000 RPS`。早期部分网关配置因此误以为设好单 IP 连接上限和 `MAX_CONCURRENT_STREAMS = 100`，单台受控主机就无法制造大流量。

漏洞出在 RFC 9113 同时允许客户端随时发送 `RST_STREAM` 帧取消处于 `open` 或 `half-closed` 状态的流 [[7]](https://datatracker.ietf.org/doc/html/rfc9113)。该机制原用于浏览器切换标签页或取消大图加载时停发冗余数据，但规范既未要求等待服务端确认响应后才能发送 `RST_STREAM`，也未限制单连接每秒最多取消多少次流。

攻击者组合这两条合法规则，构造出 Rapid Reset 循环 [[2]](https://blog.cloudflare.com/technical-breakdown-http2-rapid-reset-ddos-attack/) [[3]](https://cloud.google.com/blog/products/identity-security/how-it-works-the-novel-http2-rapid-reset-ddos-attack)：
1. 建立正常 TLS 1.3 + HTTP/2 连接，通过全部 L3/L4 SYN Cookie 与 TLS 握手检查；
2. 在同一 TCP 发送缓冲内连续塞入成批 `HEADERS` 帧（流 ID 1, 3, 5, ...）并紧跟对应流 ID 的 `RST_STREAM` 帧；
3. 客户端本地将这些流立即置为 `closed`，已占并发槽位归零，无需等待 `50 ms` RTT，可按本地网卡上行上限连续发送下一批流；
4. 边缘服务端收到这批 TCP 分段后，仍须顺序完成 TLS 解密、HTTP/2 帧解析、HPACK 动态表解码、路由匹配与请求上下文分配（部分代理收到 `HEADERS` 时已向源站异步派发），紧接着读到 `RST_STREAM` 又要执行流取消、内存释放与上游取消传播。

客户端由此绕开了 RTT 约束，把原本受服务端响应时间节流的请求速率转化为纯粹受上行带宽支配的发包速率；服务端则承担了创建加销毁的双倍状态机开销。

### 1.2 【公开事故】2023 年 10 月 CVE-2023-44487 全球联合披露实测峰值

2023 年 10 月 10 日，美国网络安全与基础设施安全局（CISA）与 Cloudflare、Google Cloud、Amazon Web Services 同步发布通告与技术复盘，披露编号为 CVE-2023-44487 的 HTTP/2 Rapid Reset 零日利用潮 [[2]](https://blog.cloudflare.com/technical-breakdown-http2-rapid-reset-ddos-attack/) [[3]](https://cloud.google.com/blog/products/identity-security/how-it-works-the-novel-http2-rapid-reset-ddos-attack) [[4]](https://aws.amazon.com/blogs/security/how-aws-protects-customers-from-ddos-events/) [[5]](https://www.cisa.gov/news-events/alerts/2023/10/10/http2-rapid-reset-vulnerability-cve-2023-44487) [[6]](https://www.cve.org/CVERecord?id=CVE-2023-44487)。三家头部边缘厂商公开的实测峰值刷新了应用层 DDoS 纪录：

- **Google Cloud**：在 2023 年 10 月同期公告与技术拆解中披露，2023 年 8 月观测到多波 Rapid Reset 攻击，其中一次持续两分钟的峰值超过 `398 million` RPS，为前一年 `46 million` RPS 公开记录的 7.5 倍以上。Google 依靠全球负载均衡（GLB）与紧急协议流控缓解将流量挡在边缘，未演化为面向客户的全局中断 [[3]](https://cloud.google.com/blog/products/identity-security/how-it-works-the-novel-http2-rapid-reset-ddos-attack) [[22]](https://cloud.google.com/blog/products/identity-security/google-cloud-mitigated-largest-ddos-attack-peaking-above-398-million-rps)。
- **Cloudflare**：技术报告披露成功抵御了超过 `201 million` RPS 的峰值，接近其 2023 年 2 月 `71 million` RPS 记录的三倍。Cloudflare 指出，发起该攻击的并非数百万台设备的物联网僵尸网络，而是规模仅约 `20,000` 台受控主机的僵尸网络（`merely 20,000 machines`），完全靠 Rapid Reset 的单连接放大倍数打出超高请求密度 [[2]](https://blog.cloudflare.com/technical-breakdown-http2-rapid-reset-ddos-attack/)。
- **AWS**：安全博客确认 2023 年 8 月底通过 Amazon CloudFront 与 AWS Shield 自动缓解了最高 `155 million` RPS 的 HTTP/2 Rapid Reset 攻击 [[4]](https://aws.amazon.com/blogs/security/how-aws-protects-customers-from-ddos-events/)。

这组实测表明，过去打出 2 亿至 4 亿 RPS 需要维护超大规模僵尸网络；利用协议状态机不对称放大后，万级规模的云主机或代理节点即可给一线边缘网络带来巨大 CPU 压力。

### 1.3 算例 1：量化 Rapid Reset 的单连接放大与 30 倍 CPU 不对称消耗

运行 `calc/11.py` 中的 `model1_http2_rapid_reset_amplification`，可复现万级连接如何生成三亿级 RPS 并耗尽服务端核数。设定可复核参数如下：
- 正常 HTTP/2 连接基线：`MAX_CONCURRENT_STREAMS = 100`，上游平均响应时间 `50 ms`，稳态上限 `2,000.0 RPS`；
- Rapid Reset 攻击帧载荷：利用 HPACK 静态表索引压缩请求头后，单对 `HEADERS + RST_STREAM` 帧连同帧头约占 `80 B`（`640 bits`）；
- 单受控主机上行带宽：取 `10 Mbps`（`10,000,000 bps`），单条攻击连接仅凭上行发包即可维持 $`10{,}000{,}000 / 640 = 15{,}625.0\text{ RPS}`$，为正常连接上限的 `7.812×`；
- 双向算力不对称系数：攻击端批量复用静态字节缓冲，构造一对帧耗 CPU 约 `0.005 ms`；边缘代理执行 TLS 解密、帧解析、HPACK 解码、流状态表插入、路由匹配与立即清理取消，单对帧耗 CPU 约 `0.15 ms`，形成 `30.0×` 单请求 CPU 不对称放大。每秒消耗服务端满载核数为 $`\text{Total RPS} \times 0.15\text{ ms} / 1000`$。

| 受控并发连接数 | Rapid Reset 实发吞吐（M RPS） | 正常 HTTP/2 稳态上限（M RPS） | 服务端满载消耗核数（按 0.15 ms/req） |
|---:|---:|---:|---:|
| 1 | 0.016 | 0.002 | 2.3 核 |
| 100 | 1.562 | 0.200 | 234.4 核 |
| 1,000 | 15.625 | 2.000 | 2,343.8 核 |
| 10,000 | 156.250 | 20.000 | 23,437.5 核 |
| 20,000 | 312.500 | 40.000 | 46,875.0 核 |

![HTTP/2 Rapid Reset 下 20,000 条肉鸡连接即可打出 312.5 M RPS](assets/11-edge-waf-bot-ddos-mitigation/fig-02.svg)

`10,000` 条 `10 Mbps` 攻击连接即可生成 `156.25 M RPS`（接近 AWS 实测 `155M`），`20,000` 条连接达 `312.50 M RPS`（介于 Cloudflare `201M` 与 Google `398M` 之间）。若不做协议层阻断，仅吞下这波无效解析就需要 `46,875` 个服务端 CPU 核心全速空转。

### 1.4 协议状态机约束：从并发流计数转向取消率与新建流预算

CVE-2023-44487 披露后，主流边缘代理与协议栈——包括 NGINX、Envoy、HAProxy、Go `golang.org/x/net/http2`、Cloudflare Pingora [[18]](https://blog.cloudflare.com/how-we-built-pingora-the-proxy-that-connects-cloudflare-to-the-internet/) 及各大云边缘负载均衡——收敛出四项状态机治理基线：
1. **单连接 `RST_STREAM` 速率与占比熔断**：为每条 HTTP/2 连接维护滑动窗口流取消计数。正常用户的单连接 `RST_STREAM` 比例极低；当短窗口内连续取消超过阈值（如数秒内数十至上百次，或零响应即取消比例异常），代理不再逐一处理，直接回复 `GOAWAY`（错误码 `ENHANCE_YOUR_CALM`，`0x0b`）并强制关闭底层 TCP，必要时协同 L4 防火墙短时封禁来源 IP。
2. **单周期累计新建流上限**：除检查瞬时活跃流数外，同时限制单条连接在单个事件循环或秒级窗口内新创建的累计流总数。例如已打补丁的 NGINX 将单事件循环内新流创建数封顶为 `2 × http2_max_concurrent_streams`（NGINX 默认并发流值为 `128`），并配合 `keepalive_requests` 约束整条长连接生命周期内的总请求数。
3. **推迟上游派发与响应前取消抑制**：对出现高频取消迹象的灰名单连接，确认请求头完整且流未被同包内后续帧立即取消后再向源站派发，避免把边缘协议噪声放大为源站应用线程池与数据库连接泄漏。
4. **向 HTTP/3（QUIC）演进时保留同类帧预算**：HTTP/3 用独立 QUIC 流消除了 TCP 队头阻塞（见 [EDGE-04](./04-edge-tls-quic-http3.md)），但同样具备 `RESET_STREAM` 与 `STOP_SENDING` 帧。边缘 QUIC 协议栈须配置单连接流重置速率上限与总流创建预算，防范同类协议层 CPU 消耗攻击。

---

## 第 2 章 · 正则引擎复杂度差异与 WAF ReDoS 全球自锁

守住协议层状态机后，合法 HTTP 请求进入 L7 WAF 规则引擎。与网络层防火墙只比对五元组不同，WAF 要对变长且含各种变形的 URI、Query 参数、Cookie、Header 与 JSON/Form 请求体执行模式匹配。规则作者常习惯直接复用 Perl 兼容正则表达式（PCRE），但同一种正则语法在两类引擎底层的最坏时间复杂度相差指数级。

### 2.1 回溯算法 O(2^n) 与 Thompson NFA O(n) 的数学分野

Russ Cox 在 2007 年的《Regular Expression Matching Can Be Simple And Fast》中拆解了两类引擎的本质差异 [[8]](https://swtch.com/~rsc/regexp/regexp1.html)：

- **回溯型引擎**：常见于 PCRE、Perl、Python 标准 `re`、JavaScript V8 `RegExp` 与早期 NGINX/ModSecurity 默认配置。它将正则表达式编译为深度优先搜索树，遇到分支或贪婪量词（`*`、`+`、`?`）时先吞下尽可能多的字符，匹配失败则沿调用栈逐步回退尝试其他切分。这种实现便于支持反向引用（`\1`）和任意环视（`(?=...)`），但代价高昂：模式一旦含嵌套量词（如 `(a+)+$`）或相邻重叠通配（如 `.*(?:.*=.*)`），遇到不匹配长输入就会穷举高次多项式乃至指数级 $`O(2^n)`$ 条失败路径 [[8]](https://swtch.com/~rsc/regexp/regexp1.html) [[12]](https://community.owasp.org/attacks/Regular_expression_Denial_of_Service_-_ReDoS)。在 Russ Cox 用 `a?^n a^n` 匹配 `a^n` 的基准测试中，`n = 29` 时 Perl 回溯引擎耗时已超 `60 秒`，外推至 `n = 100` 超过 $`10^{15}`$ 年。
- **有限自动机引擎**：代表实现为 Google RE2 与 Rust `regex` crate，采用 Thompson NFA 或懒构造 DFA。它放弃反向引用与通用环视，遵循 Ken Thompson 1968 年的并行状态集推进算法：每读取一个输入字节就同步更新当前可能处于的所有状态集合，不回头重扫已读字符 [[8]](https://swtch.com/~rsc/regexp/regexp1.html) [[9]](https://github.com/google/re2) [[10]](https://docs.rs/regex/latest/regex/)。因此无论输入如何构造，单次搜索最坏时间复杂度始终锁定在线性 $`O(m \times n)`$（$`m`$ 为表达式状态数，$`n`$ 为输入字节数）。同样在 `n = 29` 的病理测试中，Thompson NFA 仅需约 `20 microseconds` [[8]](https://swtch.com/~rsc/regexp/regexp1.html)。

### 2.2 算例 2：回溯正则在 15 至 35 字符输入下的指数耗时增长

用 `calc/11.py` 的 `model2_redos_backtracking_vs_nfa` 对比两种引擎在不同输入长度下的耗时。设回溯引擎单步 `10 ns`（按 $`2^n \times 10\text{ ns}`$ 增长），线性自动机单字符状态维护开销 `500 ns`（按 $`n \times 500\text{ ns}`$ 增长）：

| 恶意输入长度 $`n`$ | 回溯引擎单次耗时（ms） | 线性自动机 RE2 / Rust `regex`（ms） | 回溯相对劣化倍数 |
|---:|---:|---:|---:|
| 15 | 0.3277 | 0.0075 | 43.7× |
| 20 | 10.4858 | 0.0100 | 1,048.6× |
| 25 | 335.5443 | 0.0125 | 26,843.5× |
| 30 | 10,737.4182 | 0.0150 | 715,827.9× |
| 35 | 343,597.3837 | 0.0175 | 19,634,136.2× |

![回溯正则在输入长度 n=25 时单次匹配达 335.5 ms，线性 NFA 仅 0.013 ms](assets/11-edge-waf-bot-ddos-mitigation/fig-03.svg)

这张表解释了回溯型 ReDoS 为何经常逃过人工评审与常规单测：
1. 开发机上用 `15` 字符 XSS 样例测试时，回溯引擎只花 `0.33 ms`，察觉不到卡顿；
2. 长度增至 `20` 时耗时刚到 `10.49 ms`，单并发测试下同样不显眼；
3. 一旦输入长度从 `25` 来到 `30`——这在真实 JWT Cookie、OAuth `state` 参数或富文本字段里很常见——单次匹配跃升至 `10,737.42 ms`（`10.74 秒`），是线性引擎（`0.015 ms`）的 `71.6 万倍`；到 `35` 字符时更是高达 `343.6 秒`（`5.73 分钟`）。

边缘反向代理普遍采用高并发非阻塞事件循环，单个 Worker 线程借助 epoll 或 kqueue 同时承载数千条活跃 TCP/TLS 连接。只要一条同步 WAF 正则把 Worker 线程钉在回溯循环里数百毫秒，该核心上的全部连接就会停止读包、触发超时，并诱发端侧重试放大（见 [EDGE-14](./14-client-retry-backoff-degradation.md)）。

### 2.3 【公开事故】2019-07-02 Cloudflare 全球 WAF ReDoS 27 分钟全网 502 复盘

边缘安全领域最典型的自锁事故发生在 2019 年 7 月 2 日。Cloudflare CTO John Graham-Cumming 在事后公开了逐分钟复盘 [[1]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)：

- **13:42 UTC（触发源）**：工程师向全球边缘 WAF 托管规则集推送常规微调以提升 XSS 检出率。新规则包含相邻重叠贪婪通配 `.*(?:.*=.*)`，等价于 `.*.*=.*`；在 `=` 左侧叠加两段可任意切分的 `.*`，遇到不含 `=` 的普通长 HTTP 载荷会触发高次多项式级回溯。
- **13:45 UTC（3 分钟全局过载）**：当时边缘 WAF 仍运行在基于 PCRE/Lua 的回溯引擎上，规则流水线也未对微调实施跨区域慢速金丝雀，规则同步推送至全球所有边缘 POP。无需外部攻击者介入，公网正常 HTTP 请求立即触发回溯，全球边缘服务器 CPU 在 3 分钟内升至 100%。
- **13:42–14:09 UTC（持续 27 分钟全球 HTTP 502，且规则本就处于 simulate 影子模式）**：该规则上线时设为仅记录不拦截的 `simulate`（Log-Only）模式。但影子模式同样在同步热路径上执行正则匹配，无法防止 CPU 耗尽。全网边缘工作线程被占满，全球流量损失约 80% 并大面积返回 `502 Bad Gateway`。工程团队在 `14:00 UTC` 定位根因、`14:07 UTC` 触发全局紧急绕过开关、`14:09 UTC` 恢复流量与 CPU，并于 `14:52 UTC` 带着修正规则重新启用 WAF，核心中断持续 `27 minutes` [[1]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。
- **架构级改造**：Cloudflare 随后落地了四项改造：将 WAF 核心正则引擎迁至无回溯线性时间自动机（RE2 / Rust `regex` 体系），在规则 CI 中加入自动性能剖析与回溯复杂度门禁，强制规则变更走分阶段跨 POP 灰度，并为控制面 Dashboard 与 API 建立绕开自身同步代理的独立逃生链路 [[1]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。此外，Cloudflare 于 2022 年推出多线程 Rust 代理 Pingora 替代传统多进程 NGINX，进一步降低了单进程绑核阻塞与内存开销（虽非 2019-07-02 的直接整改项，但同属提升同步热路径韧性的长期演进）[[18]](https://blog.cloudflare.com/how-we-built-pingora-the-proxy-that-connects-cloudflare-to-the-internet/)。

![2019-07-02 全球 WAF ReDoS 事故因果链：一条未灰度正则 3 分钟打满全网 POP CPU](assets/11-edge-waf-bot-ddos-mitigation/fig-04.svg)

### 2.4 防止 WAF 正则自锁的四项工程约束

将 2019-07-02 复盘转化为日常工程规范，边缘同步路径上的 WAF 引擎应满足四项约束：
1. **底层引擎锁定为线性自动机**：统一采用 Google RE2 [[9]](https://github.com/google/re2) 或 Rust `regex` [[10]](https://docs.rs/regex/latest/regex/) 等保证 $`O(m \times n)`$ 复杂度的引擎。若历史系统暂离不开 PCRE 或 ModSecurity，则在引擎层开启回溯步数上限（如 `match_limit`、`match_limit_recursion`），并在 CI 中用静态分析器拦截含嵌套量词与双 `.*` 的规则。
2. **输入扫描长度封顶**：即使在线性 $`O(n)`$ 引擎下，对 `50 MB` 视频或图片上传请求的整个正文跑 300 条正则依然会拖垮内存与 CPU。边缘 WAF 应将同步正文检查上限设在 `8 KiB` 至 `16 KiB`；大文件上传、二进制流和媒体分片（见 [EDGE-12](./12-streaming-media-edge-delivery.md)）应走签名直传并跳过正文正则扫描。
3. **规则热更新与核心二进制同级灰度**：规则配置禁止一步推全网。应先在单金丝雀 POP 启用 Log-Only 观测 CPU P99 增幅与匹配耗时分布，确认单核增量 `< 0.2 ms` 后再按 1% → 10% → 50% → 100% 跨洲推进。
4. **独立于业务域名的紧急熔断开关**：WAF 控制面与紧急降级（Bypass / Log-Only）指令通道不得挂在受同一套 WAF 规则保护的公网域名之下，避免规则自锁引发全网 `502` 时连回滚控制台也无法访问。

---

## 第 3 章 · 规则误杀错误预算与 Bot 防护的流量域隔离

ReDoS 会迅速耗尽边缘算力，规则误杀（False Positive）与挑战策略错配则会持续消耗业务可用性。面对外部扫描或爬虫时，团队常偏向提高检出率（Recall），而低估了 0.5%–1.0% 误杀率对高可用 SLO 与交易转化的影响。

### 3.1 算例 3：百万 QPS 站点下，1% WAF 误杀多快耗尽月度错误预算

按 SRE 错误预算标准口径，一个 30 天自然月共 `43,200 分钟`（`720 小时`）：
- 月度 SLO `99.95%` 的核心接入层，全月允许的失败请求占比为 `0.05%`，折合全站完全不可用 `21.6 分钟`；
- 月度 SLO `99.99%` 的金融或核心认证网关，允许失败占比收窄至 `0.01%`，折合全站完全不可用 `4.32 分钟`。

用 `calc/11.py` 的 `model3_waf_false_positive_budget` 核算：在稳态流量 `1,000,000 QPS` 的全球边缘站点上，若新切至 Block 模式的 WAF 规则对合法请求产生 `fp%` 误杀率，每分钟误伤请求数为 $`10^6 \times \frac{\text{fp}}{100} \times 60`$，耗尽整月 100% 错误预算的时间为：

$$
T_{\mathrm{burn}}(\text{min}) = \frac{100 - \text{SLO\%}}{\text{fp\%}} \times 43{,}200
$$

| WAF 误杀率 `fp` | 每秒误杀正常请求 | 每分钟误杀正常请求 | 耗尽 99.95% 月度预算时长 | 耗尽 99.99% 月度预算时长 |
|---:|---:|---:|---:|---:|
| 0.01% | 100 QPS | 6,000 | 3,600.0 h（5 个月） | 720.0 h（30 天） |
| 0.10% | 1,000 QPS | 60,000 | 360.0 h（15 天） | 72.0 h（3 天） |
| 0.50% | 5,000 QPS | 300,000 | 72.0 h（3 天） | 14.4 h |
| 1.00% | 10,000 QPS | 600,000 | 36.0 h（1.5 天） | 7.2 h |
| 5.00% | 50,000 QPS | 3,000,000 | 7.2 h（432 min） | 1.44 h（86.4 min） |

![WAF 误杀率达 1% 时仅需 36 小时就会烧干 99.95% 月度错误预算](assets/11-edge-waf-bot-ddos-mitigation/fig-05.svg)

这组测算明确了安全规则准入的量化红线：
- 对 `99.99%` SLO 服务，哪怕只有 `0.01%`（万分之一）误杀率，连续运行 30 天就会独自耗尽整月 100% 预算，没有留给网络抖动、证书轮换或源站发布的余量。
- 一条未经影子观测的托管规则带着 `1.0%` 误杀率全量上线时，每分钟有 `60 万` 次合法请求被边缘拦成 `403`，`36.0 小时`（`99.99%` 站点仅 `7.2 小时`）整月错误预算即归零。
- 误杀率达到 `5.0%`（如误把某款主流移动系统新版 User-Agent 或 GraphQL 字段判为注入）时，`99.95%` 站点撑不过 `7.2 小时`，`99.99%` 站点仅 `86.4 分钟` 即宣告当月违约。

更隐蔽的问题在于监控盲区：如果可用性指标只统计 `HTTP 5xx` 而把 `HTTP 403` 归入客户端错误，即使 WAF 误杀 5% 的正常下单请求，服务端 `5xx` 面板依然正常，只有成单率、客诉或端侧 RUM 指标（见 [EDGE-17](./17-global-rum-synthetic-observability.md)）会暴露异常。核心接入层应将 WAF 规则触发的 `403`/`429` 增量纳入独立监控与突变告警。

### 3.2 OWASP CRS 偏执等级、异常积分与三类防护机制选型

在开源与托管 WAF 中，OWASP Core Rule Set（CRS）是最常见的规则基线 [[11]](https://coreruleset.org/docs/)。为平衡检出覆盖与误杀风险，OWASP CRS 提供两项核心机制：
- **偏执等级（Paranoia Level, PL1–PL4）**：PL1 为默认生产基线，覆盖高置信度 SQLi、XSS 与路径穿越，误杀少；PL2 覆盖更多编码绕过，需少量针对性排除；PL3 与 PL4 非常激进，容易将正常标点、Base64 字符串、富文本 HTML、Markdown 与复杂 GraphQL 查询判为高风险 [[11]](https://coreruleset.org/docs/)。
- **异常积分模式（Anomaly Scoring）**：单条规则命中后不立刻阻断，而是按严重度（Critical = 5, Error = 4, Warning = 3, Notice = 2）累加本次请求的异常分，总分超过阈值（默认入向阈值 `5`）才拦截。配合 Fastly Next-Gen WAF 等信号评分体系 [[21]](https://www.fastly.com/documentation/guides/next-gen-waf/)，运维人员可针对具体参数做最小化例外（例如只豁免 `/cms/article` 中 `body` 字段的某条 XSS 子规则），而无需整站关闭 SQLi 防护。

当攻击主角从载荷注入转为自动化爬虫、抢购脚本与凭据填充时，正则特征几乎无效，因为高级 Bot 发出的请求在语法上完全合法。边缘平台因此演化出三类防护机制，其误杀边界与适用流量域必须分开：

![三类边缘 WAF 与 Bot 防护机制的误杀特征、算力成本与 API 兼容性对照](assets/11-edge-waf-bot-ddos-mitigation/fig-06.svg)

1. **托管正则 WAF 与 OWASP CRS（Cloudflare WAF [[13]](https://developers.cloudflare.com/waf/) / AWS WAF [[19]](https://docs.aws.amazon.com/waf/latest/developerguide/waf-chapter.html) / Fastly Next-Gen WAF [[21]](https://www.fastly.com/documentation/guides/next-gen-waf/)）**：擅长拦截协议畸形、已知 CVE 利用载荷与经典注入。发布规范是先在 Log-Only（Cloudflare）或 Count Mode（AWS WAF）跑满 7 天，覆盖完整业务周期（含大促、定时报表与移动端发版），清理误报后再渐进切 Block。
2. **浏览器环境挑战与无感 Turnstile**：传统图形 CAPTCHA 会拖累真实用户登录注册转化，且在移动弱网下容易加载失败。现代边缘防护优先采用无感浏览器信号挑战（如 Cloudflare Turnstile [[15]](https://developers.cloudflare.com/turnstile/)），在后台借轻量工作量证明与浏览器运行时检测签发一次性令牌，大多数真实用户无感知通过。其硬边界在于：仅可部署在面向浏览器的 HTML 表单与页面入口，不可覆盖原生移动 App API、CLI 客户端、定时任务接口或第三方支付/物流回调 Webhook。非浏览器客户端无法执行 JS 挑战脚本，全站开启挑战会在数秒内造成 API 100% 断流。
3. **行为指纹、Verified Bots 白名单与确定性 API 鉴权**：面对 API 流量与高仿真无头浏览器，Bot Management 综合评估 TLS 握手指纹（JA3/JA4）、HTTP/2 `SETTINGS` 帧序、IP/ASN 声誉及请求节律生成 Bot Score [[17]](https://developers.cloudflare.com/bots/)。上线概率模型有两项前置约束：第一，启用并定期核验 Verified Bots 白名单，确保 Googlebot、Bingbot、社交预览抓取器与己方拨测探针不被低分拦截，防止 SEO 收录下跌或监控失明；第二，外部集成商与移动端 API 路径应以确定性凭证（HMAC 签名、短期 OAuth Token、mTLS 证书或 App Attest / Play Integrity）为主防线，当评分模型漂移时可平滑回退至确定性限流。

---

## 第 4 章 · DDoS 清洗局部过载、分布式限速漏放与源站防绕过

当对抗升级为数十 Gbps 至十余 Tbps 的混合洪峰，或者攻击者租用分布在全球几十个城市的住宅代理池（Residential Proxies）发起慢速分布式撞库时，边缘防线会遇到三类系统性盲区：总量下的局部热点过载、异步本地限速的跨 POP 漏放，以及源站公网 IP 泄露引发的直连绕过。

### 4.1 算例 4：中心清洗中心与 Anycast 边缘的区域热点溢出对比

在边缘云普及之前，抵御大流量 DDoS 的常见做法是按需 BGP 引流至中心清洗中心（Scrubbing Center）：平时业务直连源站机房，链路拥塞时通过 BGP 宣告将目标 `/24` 网段引流至少数几座清洗中心，洗净后再经 GRE 隧道或专线回注源站。这种架构有分钟级切换窗口与回绕 RTT 恶化问题，且容易触及中心清洗池总带宽上限。

Always-On Anycast 边缘（如 Cloudflare DDoS Protection [[16]](https://developers.cloudflare.com/ddos-protection/) 与 AWS Shield + CloudFront [[20]](https://docs.aws.amazon.com/waf/latest/developerguide/shield-chapter.html)）在全球数百个 POP 同时广播相同 Anycast 前缀，利用 BGP 最短路径把攻击包就近吸入最近的边缘节点，在网卡和 XDP 层完成无状态清洗。但 Anycast 并不免疫局部过载。

运行 `calc/11.py` 的 `model4_anycast_vs_central_scrubbing`，模拟 `12.0 Tbps` 混合洪峰在三种拓扑下的负载余量：
- **场景 A（中心清洗中心）**：2 座中心，每座 `4.0 Tbps`，总可用容量 `8.0 Tbps`。面对 `12.0 Tbps` 洪峰时利用率达 `150.0%`，溢出丢弃 `4.0 Tbps`，全站链路拥塞。
- **场景 B（Anycast 边缘均衡吸收）**：200 个全球 POP，单 POP 平均清洗能力 `150 Gbps`，全网总名义容量 `30.0 Tbps`。攻击在全球均匀分布时，平均利用率仅 `40.0%`，零溢出。
- **场景 C（Anycast 单热点区集中）**：现实中僵尸网络常集中在单一洲或少数运营商。假设 `12.0 Tbps` 中 `40%`（`4.8 Tbps`）集中落入单区 `20` 个 POP（该区总容量 `20 × 150 Gbps = 3.0 Tbps`）。尽管其余 180 个 POP 仍有 `19.8 Tbps` 余量，该热点区利用率升至 `160.0%`，局部溢出 `1.8 Tbps`，同区正常用户同步丢包。

| 防护架构场景 | 入向攻击流量（Tbps） | 可用清洗容量（Tbps） | 容量利用率（%） | 溢出丢弃量（Tbps） |
|---|---:|---:|---:|---:|
| 中心清洗中心（2 座 × 4 Tbps） | 12.00 | 8.00 | 150.00% | 4.00 |
| Anycast 边缘均衡吸收（200 POP × 150 Gbps） | 12.00 | 30.00 | 40.00% | 0.00 |
| Anycast 单热点区集中（40% 流量落 20 POP） | 4.80 | 3.00 | 160.00% | 1.80 |

![12 Tbps 洪峰下 Anycast 均衡吸收余量充裕，但区域热点集中仍会打穿局部 POP](assets/11-edge-waf-bot-ddos-mitigation/fig-07.svg)

算例 4 说明全球总量充裕不等于区域安全。化解 Anycast 局部热点过载需要两项配合（见 [EDGE-01](./01-anycast-bgp-edge-ingress.md) 与 [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md)）：
1. **单 POP 级容量水位监控与自动 BGP 泄洪**：监控面板不能只看全球总带宽，而须按城市或区域 POP 集群设入向网卡 `> 70%` 告警。边缘小 POP 逼近饱和时，通过 BGP AS-Path Prepending、局部撤回前缀或运营商流量工程社区属性（BGP Communities），将过载子网流量导流至邻近数 Tbps 冗余的枢纽 POP。
2. **多 CDN 逃生平面与分级丢弃**：对单区连续性要求高的核心业务，结合多 CDN 调度（见 [EDGE-03](./03-multi-cdn-orchestration.md)）作为清洗溢出的跨商泄洪阀，并在单 POP 内按「先 XDP 丢畸形反射包 → 再断异常 HTTP/2 Reset 连接 → 最后按优先级保核心交易 API」顺序降级。

### 4.2 算例 5：跨 POP 异步限速与固定窗口边界带来的 40 倍漏放

不同于数 Tbps 暴力洪水，针对 `/api/v1/login`、短信验证码 `/api/v1/sms/send`、抢券与搜索接口的 L7 精准打击总带宽不大，但靠消耗 bcrypt/Argon2 密码哈希或数据库行锁就能拖垮源站。

边缘限流（如 Cloudflare Rate Limiting Rules [[14]](https://developers.cloudflare.com/waf/rate-limiting-rules/) 与 AWS WAF Rate-Based Rules [[19]](https://docs.aws.amazon.com/waf/latest/developerguide/waf-chapter.html)）的难点在跨洲状态同步（见 [EDGE-10](./10-edge-state-kv-consistency.md)）。受限于 `80–230 ms` 跨洲 RTT，边缘节点无法对每条请求同步加锁中心计数器。因此常见默认或自建实现采用各 POP 内存本地计数加异步周期同步，甚至使用每自然秒清零的固定窗口（Fixed Window）。

运行 `calc/11.py` 的 `model5_distributed_ratelimit_leakage` 核算这一设计在分布式住宅代理下的漏洞。设业务要求对同一登录账号或 API Key 设全局上限 `100 req/s`，攻击者通过分布于 `M ∈ {1, 5, 10, 20, 50}` 个不同城市 POP 的代理节点同时发包：
- **本地独立未同步漏放**：跨 POP 汇总同步完成前的首个周期内，每个活跃 POP 均按 `100 req/s` 放行，单窗口全局放行量膨胀为 `M × 100 req/s`。
- **固定窗口跨秒边界双倍突刺**：计数器按整秒边界清零时，攻击者在第 `0.95 s` 用满 `100` 次、第 `1.05 s` 再用满 `100` 次，即可在跨边界 1 秒滑动窗内获得 `2.0×` 额度；叠加多 POP 效应后峰值漏放达 `2 × M × 100 req/s`。
- **预分片配额加滑动窗口（200 ms 高频增量校准）**：按 POP 活跃权重动态下发局部令牌租约（Local Quota Reservation），单 POP 未取得新租约不得放行完整全局上限，并用滑动窗口消除跨秒边界脉冲。需留意一个分布式边界：当全局限额较低而活跃 POP 达 50 个（均摊仅 `2 req/s`，每 `200 ms` 步长不足 `1` 令牌）时，静态给每 POP 预留本地桶仍会放大漏放；要将全局峰值压在算例所示 `1.25×`（`125 req/s`）内，应采用近零默认配额按需申请短租约，或将热点账号与 Token 锚定至分片单线程 Actor（以少量首包延迟换取全局精确限流）。

| 攻击跨越的 POP 数量 | 异步独立本地单窗放行（req/s） | 异步固定窗口跨边界峰值（req/s） | 预分片 + 滑动窗口（req/s） | 固定窗口漏放倍率 |
|---:|---:|---:|---:|---:|
| 1 | 100.0 | 200.0 | 125.0 | 2.0× |
| 5 | 500.0 | 1,000.0 | 125.0 | 10.0× |
| 10 | 1,000.0 | 2,000.0 | 125.0 | 20.0× |
| 20 | 2,000.0 | 4,000.0 | 125.0 | 40.0× |
| 50 | 5,000.0 | 10,000.0 | 125.0 | 100.0× |

![20 POP 分布式攻击下异步固定窗口限流漏放达 40 倍，预分片滑动窗口稳在 1.25 倍](assets/11-edge-waf-bot-ddos-mitigation/fig-08.svg)

住宅代理池可覆盖 `20` 至 `50` 个全球城市，异步固定窗口会把 `100 req/s` 保护阀放宽到 `4,000–10,000 req/s`（`40×–100×`）。工程上有两条对应配置：
1. **区分限流维度与同步级别**：面向单 IP 的粗粒度防刷，单 POP 滑动窗口即可（单 IP 通常经 Anycast 落入同一 POP）。面向账号 ID、手机号、优惠券码或 API Token 这类可被代理池并发冲击的核心写接口，应启用具备全局热点聚合或预分片租约的分布式限流，或将计数锚定到分片单线程 Actor（见 [EDGE-10](./10-edge-state-kv-consistency.md)）。
2. **源站入口保留硬令牌桶**：边缘限流负责削减绝大多数噪声，源站网关仍须按自身真实承载力配置本地限流与自适应过载保护，确保即便边缘跨 POP 漏放 2–5 倍，源站数据库依然稳定。

### 4.3 源站防绕过：ACL 白名单、回源 mTLS 与私网隧道

配齐 Anycast DDoS 清洗、WAF 与 Bot 防护后，最常见的结构性漏洞是攻击流量不经边缘直达源站。公网扫描器只需检索以下任意公开信息，就能还原未迁移过的源站真实公网 IP：
- 历史 DNS A/AAAA 解析快照（接入 CDN 之前的记录）；
- 证书透明度日志（Certificate Transparency Logs）暴露的同域子域名（如 `direct.example.com`、`mail.example.com` 或未过边缘的测试域名）；
- 业务外呼请求（如用户提交头像 URL 触发源站 SSRF 抓取，或邮件服务器 SPF 记录里的出站 IP）。

只要源站防火墙仍对 `0.0.0.0/0` 开放 `80`/`443`，攻击者直接带 `Host: shop.example.com` 打击源站 IP，整套边缘防线就会被绕过。封死绕过通道需要三步配置：
1. **源站安全组与 ACL 仅放行边缘回源 CIDR 段**：优先使用云厂商托管前缀列表（如 AWS Managed Prefix List）自动同步边缘 IP 变动，避免人工漏更新导致回源中断。
2. **回源链路强制双向 TLS（Authenticated Origin Pulls / mTLS）**：即使攻击者租用同一边缘厂商的其他账号指向你的源站 IP，因无法提供绑定专属租户的客户端证书或轮换共享密钥，源站在 TLS 握手阶段即可拒连。
3. **更换已暴露的旧源站 IP 或改用私网隧道回源**：若旧 IP 已被历史库收录，在开启 ACL 白名单的同时对新接入服务优先采用专用回源隧道（Cloudflare Tunnel、AWS PrivateLink 或专线），使源站不再持有公网入向 IP。

---

## 第 5 章 · 生产配置模板、CI 门禁代码与复合事故推演

以下给出两份可直接参考的生产实现，并结合全章算例推演一起复合次生故障。

### 5.1 生产配置：源站前哨 NGINX 抗 HTTP/2 Rapid Reset、路径拆轨限速与 mTLS 回源锁死

本配置面向部署在公网边缘之后的源站前哨网关（Origin Gateway / Origin Shield）。若用于直接面向公网用户的自建边缘，须移除下文的 `ssl_verify_client on` 并按实际 L4 代理拓扑调整 `set_real_ip_from`。版本要求为已合入 CVE-2023-44487 补丁的 NGINX `>= 1.25.3` 主线或 `1.26.0+` 稳定版（回移补丁的 `1.24.x` / `1.22.x` 分支须将 `http2 on;` 改回 `listen 443 ssl http2;`），且 `edge-origin-pull-ca.pem` 应为租户专属私有 CA 而非多租户共享默认 CA。配置落实四项防御：HTTP/2 并发流与长连接总请求数约束、仅信任边缘回源网段提取真实 IP、源站 mTLS 客户端证书校验，以及 Webhook 与登录写接口独立限速并隔离浏览器 JS 挑战。

```nginx
http {
    # 1) 限速内存区：分别按真实客户端 IP 与登录账号哈希限速，使用二进制键节省内存
    limit_req_zone  $binary_remote_addr         zone=edge_api_ip:64m    rate=30r/s;
    limit_req_zone  $http_x_login_account_hash  zone=edge_login_acct:64m rate=5r/s;
    limit_conn_zone $binary_remote_addr         zone=edge_conn_ip:32m;

    # 2) 仅信任上游边缘回源网段（RFC 5737 示例网段，生产替换为真实边缘回源 CIDR 列表）
    set_real_ip_from 198.51.100.0/24;
    real_ip_header   X-Forwarded-For;
    real_ip_recursive on;

    # 3) 收紧同步请求体检测缓冲，避免超大正文拖垮同步扫描与工作线程内存
    client_max_body_size    10m;
    client_body_buffer_size 16k;

    server {
        listen 443 ssl;
        http2 on; # 需 NGINX >= 1.25.1（含 1.25.3+ 主线与 1.26.0+ 稳定版）；回移补丁的 1.24.x/1.22.x 请改用 listen 443 ssl http2;
        server_name shop.example.com;

        ssl_certificate     /etc/nginx/certs/server.crt;
        ssl_certificate_key /etc/nginx/certs/server.key;

        # 4) 源站防绕过：强制双向 TLS 验证租户专属边缘回源客户端证书
        ssl_client_certificate /etc/nginx/certs/edge-origin-pull-ca.pem;
        ssl_verify_client      on;

        # 5) HTTP/2 协议流状态机护栏（防御 CVE-2023-44487 Rapid Reset）
        # 已打补丁 NGINX 会依据 2 × http2_max_concurrent_streams 限制单事件循环新建流速率与 Reset 滥用
        http2_max_concurrent_streams 100;
        keepalive_requests           1000;
        keepalive_timeout            30s;
        reset_timedout_connection    on;

        # 限制单 IP 并发连接数，抑制慢连接耗尽文件描述符
        limit_conn        edge_conn_ip 50;
        limit_conn_status 429;

        # 6) 第三方支付回调路径硬隔离：绝不走浏览器挑战；快速拦截缺签名头请求
        # （真实 HMAC 常量时间验签与时间戳防重放由边缘 Worker/上游完成；注意 if 在 rewrite 阶段先于 limit_req 执行）
        location = /webhooks/payment {
            limit_req        zone=edge_api_ip burst=60 nodelay;
            limit_req_status 429;
            if ($http_x_webhook_signature = "") {
                return 401;
            }
            proxy_http_version            1.1;
            proxy_set_header              Connection "";
            proxy_set_header              Host $host;
            proxy_ssl_server_name         on;
            proxy_ssl_verify              on;
            proxy_ssl_trusted_certificate /etc/nginx/certs/upstream-ca.pem;
            proxy_pass                    https://payment_webhook_upstream;
        }

        # 7) 高危登录写接口：IP + 目标账号双维度硬令牌桶，兜底边缘跨 POP 异步漏放
        # 注意：X-Login-Account-Hash 应由 mTLS 可信边缘剥离客户端伪造头后根据归一化登录体计算注入；
        # 缺失或空值需直接拒绝，否则 NGINX limit_req 对空 key 静默不计费绕过
        location = /api/v1/login {
            if ($http_x_login_account_hash = "") {
                return 400;
            }
            limit_req        zone=edge_api_ip     burst=20 nodelay;
            limit_req        zone=edge_login_acct burst=10 nodelay;
            limit_req_status 429;
            proxy_http_version            1.1;
            proxy_set_header              Connection "";
            proxy_set_header              Host $host;
            proxy_ssl_server_name         on;
            proxy_ssl_verify              on;
            proxy_ssl_trusted_certificate /etc/nginx/certs/upstream-ca.pem;
            proxy_pass                    https://auth_origin_upstream;
        }
    }
}
```

配置中有三处细节须留意。第一，`real_ip_recursive on` 配合受控的 `set_real_ip_from` 可防止攻击者伪造 `X-Forwarded-For` 假 IP 绕过 `limit_req_zone`。第二，NGINX `limit_req` 遇到空字符串 Key 时静默不计费，因此 `/api/v1/login` 除由可信边缘剥离客户端伪造的 `X-Login-Account-Hash` 并重新计算注入外，还显式拒绝空头请求，确保 `edge_login_acct` 不会被绕过。第三，两处 HTTPS 上游转发均开启了 `proxy_ssl_verify on` 与受信任 CA 证书校验（NGINX 默认关闭上游证书验证）。

### 5.2 CI 门禁代码：启发式 ReDoS 预检 + 核验 7 天 Log-Only 影子误杀率

在自定义 WAF 正则规则合入生产 GitOps 仓库前，CI 流水线可运行以下纯标准库 Python 预检脚本。需明确边界：基于正则字符串的启发式扫描无法完备证明线性复杂度，例如 `((a+))+`、`(a|aa)+$` 等隐蔽回溯结构仍可能漏检；线性时间保障依赖运行时锁定 RE2 或 Rust `regex` 线性引擎并在 CI 中执行真实 `re2.compile(pat)` 编译校验（若历史运行时仍为 PCRE，则须叠加 `regexploit`/`recheck` 自动机 ReDoS 分析器与最坏输入压测）。下列脚本承担第一道低成本预检，并校验 7 天影子观测窗口、最小样本量与合法误杀率上限（`<= 0.01%`）：

```python
#!/usr/bin/env python3
"""WAF rule CI pre-check: heuristic backtracking scan + 7-day Log-Only false-positive rate gate."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

# 启发式预检高危构造（不替代运行时 RE2/Rust regex 线性引擎或自动机 ReDoS 分析器）
FORBIDDEN_CONSTRUCTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("numbered/named backreference (unsupported by linear NFA/RE2)", re.compile(r"(?<!\\)(?:\\\\)*(\\[1-9]|\(\?P=)")),
    ("lookaround assertion (unsupported by linear NFA/RE2)", re.compile(r"\(\?(?:[=!]|<[=!])")),
    ("nested quantifier heuristic e.g. (a+)+ or (a{1,5})+", re.compile(r"\([^)]*(?<!\\)[+*{}][^)]*\)[+*{]")),
    ("multiple unbounded wildcards e.g. .*(?:.*=.*)", re.compile(r"\.[*+].*\.[*+]")),
)


def audit_rule_patterns(patterns: list[dict[str, str]]) -> list[str]:
    errors: list[str] = []
    for item in patterns:
        rule_id = item["id"]
        pat = item["pattern"]
        try:
            re.compile(pat)
        except re.error as exc:
            errors.append(f"[{rule_id}] invalid regex syntax: {exc}")
            continue
        for reason, detector in FORBIDDEN_CONSTRUCTS:
            if detector.search(pat):
                errors.append(f"[{rule_id}] rejected ({reason}): {pat}")
    return errors


def evaluate_shadow_logs(
    shadow_report: dict[str, object],
    max_fp_pct: float = 0.01,
    min_days: int = 7,
    min_benign_samples: int = 100_000,
) -> tuple[bool, float, str]:
    obs_days = int(shadow_report.get("observation_days", 0))
    events = shadow_report.get("events", [])
    total_benign = sum(1 for e in events if not e.get("confirmed_attack", False))
    false_hits = sum(
        1 for e in events if (not e.get("confirmed_attack", False)) and e.get("rule_matched", False)
    )
    if obs_days < min_days:
        return False, 100.0, f"observation window {obs_days}d < required {min_days}d"
    if total_benign < min_benign_samples:
        return False, 100.0, f"benign sample count {total_benign} < required {min_benign_samples}"
    fp_pct = (false_hits / total_benign) * 100.0
    if fp_pct > max_fp_pct:
        return False, round(fp_pct, 5), f"Log-Only FP rate {fp_pct:.5f}% exceeds {max_fp_pct}% gate"
    return True, round(fp_pct, 5), "ok"


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: waf_ci_gate.py <rules_and_shadow_report.json>", file=sys.stderr)
        return 2
    spec_path = Path(sys.argv[1])
    if not spec_path.exists():
        print(f"ERROR: file not found: {spec_path}", file=sys.stderr)
        return 2
    payload = json.loads(spec_path.read_text(encoding="utf-8"))
    errs = audit_rule_patterns(payload.get("rules", []))
    ok_fp, fp_pct, msg = evaluate_shadow_logs(payload.get("shadow_report", {}))
    if errs or not ok_fp:
        for e in errs:
            print("ERROR:", e, file=sys.stderr)
        if not ok_fp:
            print(f"ERROR: {msg}", file=sys.stderr)
        return 1
    print(f"PASS: WAF rules passed heuristic pre-check (verify with runtime RE2/Rust regex) and 7d FP rate = {fp_pct}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### 5.3 【示意】算例推演：分布式代理撞库叠加全站误开 JS 挑战引发 API 断流

以下为基于算例 3 与算例 5 构造的示意场景，不指向特定真实机构。

- **20:00（攻击发起，异步限速 40 倍漏放）**：某跨境零售站点月度 SLO 为 `99.95%`（错误预算 `21.6 分钟`），峰值流量 `1,000,000 QPS`。攻击者租用覆盖全球 `20` 个城市 POP 的住宅代理池，对 `/api/v1/login` 发动凭据填充。边缘虽配置了单 Key `100 req/s` 限流规则，但底层是单 POP 本地异步固定窗口。攻击者跨 20 POP 贴着整秒边界发包，按算例 5 测算打出 `4,000 req/s`（`40.0×` 漏放）。源站认证数据库的密码验证池 CPU 升至 100%，登录 P99 从 `120 ms` 升至 `8.2 s`。
- **20:08（应急错切全站开关，引发次生 API 断流）**：值班人员未按 Host 与 Path 拆分流量域，直接在主域名 `shop.example.com` 根节点开启全站强制浏览器 JS 挑战。30 秒内无头脚本撞库量下降约九成、认证库 CPU 回落，但 iOS/Android 原生 App 的全部 `/api/*` 订单与加购请求、以及外部支付网关发往 `/webhooks/payment` 的扣款成功回调，因无法执行 HTML/JS 挑战页而集体收到 `403` 挑战响应。按算例 3 估算，核心业务误杀率超过 `40%`，持续 `10 分钟` 即消耗相当于全站中断 `4 分钟` 以上的错误预算，同时引发大量待支付订单滞留与对账修复工单。
- **20:18–20:35（拆轨止血与长期加固）**：值班经理关闭根域名全局挑战并执行三路止血。第一，仅针对浏览器的 `/login` 与 `/register` HTML 表单路径启用无感 Turnstile 挑战。第二，将 `/webhooks/payment` 独立至专属子域名 `hooks.example.com`，配置 HMAC 签名校验与支付方出口 IP 白名单，与所有 Bot 挑战隔离。第三，对 `/api/v1/login` 启用预分片滑动窗口限流，按账号哈希与 IP `/24` 网段双键计数，将漏放倍率从 `40×` 压回 `1.25×`；同时确认源站入口 NGINX 保留了 `edge_login_acct` 独立硬令牌桶，防止边缘同步滞后再次过载数据库。

归结而言，边缘安全层运行在每条请求的同步热路径上，须同时守住四条边界。协议状态机层按 `RST_STREAM` 速率与单周期新流预算及时 `GOAWAY` 断连。WAF 层以线性自动机（RE2 / Rust `regex`）、扫描体上限与跨 POP 灰度消除 ReDoS 自锁。规则发布跑满 7 天 Log-Only / Count 影子观测并把浏览器挑战与 API/Webhook 鉴权拆轨。清洗与限速层以 Anycast 局部 BGP 泄洪、预分片滑动窗口加源站令牌桶，以及源站 CIDR 与 mTLS 回源校验补全防线。

![边缘 WAF、Bot 防护与 DDoS 清洗上线前六项架构门禁](assets/11-edge-waf-bot-ddos-mitigation/fig-09.svg)

---

## 第 6 章 · 边缘 WAF、Bot 与 DDoS 清洗生产排障与变更 Runbook

值班排查边缘安全层故障时，切忌在未查明根因前全局关闭 WAF（会立刻暴露源站）或盲目开启全站挑战（会打断 API 与 Webhook）。以下 12 项清单按「协议流控 → 正则自锁 → 误杀定位 → 限速与回源防绕过 → 应急降级」排序，逐项可验证、可留痕。

- [ ] **#1 核验边缘与源站代理的 HTTP/2 Rapid Reset（CVE-2023-44487）补丁版本与流控基线**：确认自建边缘或源站前哨 NGINX/Envoy 已合入 CVE-2023-44487 安全补丁，且显式收紧 `http2_max_concurrent_streams`、`keepalive_requests` 与 `reset_timedout_connection`，不存在无限制默认值。
  ```bash
  nginx -v 2>&1 && sudo nginx -T 2>&1 | grep -En 'http2_max_concurrent_streams|keepalive_requests|reset_timedout_connection'
  ```
- [ ] **#2 区分 HTTP/2 Rapid Reset 协议打击与普通 L7 应用洪峰**：当边缘代理 CPU 冲顶但源站 QPS 与 2xx 吞吐偏低时，采集 Envoy 的 HTTP/2 Codec 统计（`http2.rx_reset`、`http2.tx_reset`、`http2.goaway_sent`、`http2.streams_active`）及 HCM 早重置计数 `downstream_rq_too_many_premature_resets` 增速，判定是否遭遇单连接流取消放大攻击。
  ```bash
  # 若边缘/前哨使用 Envoy，按 filter 读取本地 admin 端口 HTTP/2 流重置与早重置熔断计数器
  curl -fsS 'http://127.0.0.1:9901/stats?filter=(http2\.(rx_reset|tx_reset|goaway_sent|streams_active|inbound_empty_frames_flood)|downstream_rq_too_many_premature_resets)'
  ```
- [ ] **#3 强制所有自定义 WAF 正则通过 CI 线性复杂度门禁并锁定无回溯引擎**：确认边缘 WAF 运行在 Google RE2 或 Rust `regex` 等线性自动机之上；每次新增或微调规则前运行 `waf_ci_gate.py` 启发式预检并结合真实 `re2.compile()` 校验，避免 2019-07-02 式全球 ReDoS 自锁。
- [ ] **#4 所有托管规则升级、OWASP CRS 偏执度上调与新拦截规则先跑满 7 天影子模式**：在 Cloudflare Log-Only 或 AWS WAF Count Mode 下覆盖周中与周末峰值流量，抽样复核富文本、GraphQL、JWT Cookie 与移动端 UA 命中日志，确认合法误杀率 `< 0.01%` 后再按 1% → 10% → 100% 金丝雀切换拦截，且影子模式同样先单 POP 灰度再扩全网。
- [ ] **#5 用 POSIX `awk` 一键聚合过去 1 小时 `403` 拦截的 Top 规则 ID 与受影响路径，精准止血误杀**：接到误杀反馈时先按时间窗定位单条肇事规则 ID 与具体 URI，对特定参数做精准豁免或仅将该条规则切回 Log-Only，不粗暴关闭全站 WAF。
  ```bash
  # 假设第 1 列为 Unix 秒级时间戳，第 4 列为 status，第 7 列为 uri，第 9 列为 waf_rule_id（仅统计过去 1 小时）
  SINCE=$(( $(date +%s) - 3600 ))
  LC_ALL=C awk -F'\t' -v since="$SINCE" '$1 + 0 >= since && $4 == "403" && $9 != "-" && $9 != "" { k = $9 " " $7; c[k]++ } END { for (k in c) printf "%8d  %s\n", c[k], k }' /var/log/edge/waf.tsv | sort -rn | head -n 20
  ```
- [ ] **#6 自动化探测原生 App API 与第三方支付 Webhook 是否被浏览器挑战误伤**：通过无 JS 执行能力的 `curl` 以真实 `POST` + JSON 请求体定期探活独立回调域名与核心 API，校验响应头中不存在 `cf-mitigated: challenge` 等边缘挑战标记且不返回挑战 HTML 页面。
  ```bash
  curl -sS -X POST -H 'Content-Type: application/json' -d '{}' -D - -o /dev/null -A "PaymentWebhookProbe/1.0" https://hooks.example.com/webhooks/payment | grep -iE '^(HTTP/|cf-mitigated:|x-waf-action:|content-type:)'
  ```
- [ ] **#7 核查 Verified Bots 白名单与己方合成拨测放行状态**：每次收紧 Bot Score 拦截阈值前后，校验 Googlebot、Bingbot 及全球合成监控探针的 2xx 成功率与抓取频次，防止误封引发搜索引擎收录下跌或监控失明。
- [ ] **#8 对高危认证与短信写接口部署「边缘预分片滑动窗口 + 源站硬令牌桶」双层限速**：核查 `/api/v1/login`、`/api/v1/sms/send` 等接口不能仅依赖单 POP 异步固定窗口限速，须在边缘启用按账号哈希与 `/24` 网段的全局聚合或预分片限速，并在源站入口配置独立硬并发上限。
- [ ] **#9 定期从非白名单外部主机渗透测试源站公网 IP 防绕过**：直接向源站真实 IP 发起携带业务 `Host` 头的 HTTPS 探针，验证是否被安全组 ACL 丢弃（连接超时/拒绝，`curl` 非 0 退出）或因缺回源 mTLS 客户端证书被拒（Envoy/HAProxy 在 TLS 握手阶段中止，NGINX `ssl_verify_client on` 会完成握手并返回 HTTP `400` / 内部码 `496` `No required SSL certificate was sent`）；若返回任何 `2xx/3xx/401/403/404` 业务响应，按 P0 漏洞修复。
  ```bash
  # 使用 RFC 5737 示例 IP 演示，执行时替换为实际源站公网 IP；预期超时失败或返回 NGINX mTLS 400 (496)
  curl -skS --max-time 5 --resolve shop.example.com:443:203.0.113.10 -D - -o /dev/null -w "http=%{http_code}\n" https://shop.example.com/healthz || echo "BLOCKED_AT_TCP_OR_TLS_AS_EXPECTED"
  ```
- [ ] **#10 监控 Anycast 区域 POP 局部带宽水位并按季度演练 BGP 热点泄洪**：除全球清洗总量面板外，单独设置单城市或区域 POP 集群入向利用率 `> 70%` 告警；季度演练中核实 BGP 社区属性或 AS-Path Prepending 能否将热点过载流量平滑分流至邻近大枢纽 POP。
- [ ] **#11 校验大文件上传与媒体流路由已设置正文扫描字节上限**：确认对象存储直传、视频上传与长连接流式接口在 WAF 策略中限定同步正文检查上限（`8–16 KiB`）或走签名直传豁免，防止合法大载荷耗尽边缘内存与 CPU。
- [ ] **#12 演练独立控制面的「1 分钟 WAF 规则紧急降级与回滚」**：确认值班手册包含不依赖完整 CI/CD 构建的单规则转 Log-Only 与全局版本回退指令，且执行该操作的控制面 API 与被保护业务域名完全解耦，保证坏规则锁死全站时也能在 1 分钟内止血。

---

## 参考文献

[1] John Graham-Cumming (Cloudflare Blog). Details of the Cloudflare outage on July 2, 2019 (2019) [https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)

[2] Cloudflare Security Team (Cloudflare Blog). HTTP/2 Rapid Reset: deconstructing the record-breaking attack (2023) [https://blog.cloudflare.com/technical-breakdown-http2-rapid-reset-ddos-attack/](https://blog.cloudflare.com/technical-breakdown-http2-rapid-reset-ddos-attack/)

[3] Google Cloud Security Team (Google Cloud Blog). How it works: The novel HTTP/2 'Rapid Reset' DDoS attack (2023) [https://cloud.google.com/blog/products/identity-security/how-it-works-the-novel-http2-rapid-reset-ddos-attack](https://cloud.google.com/blog/products/identity-security/how-it-works-the-novel-http2-rapid-reset-ddos-attack)

[4] Amazon Web Services (AWS Security Blog). How AWS protects customers from DDoS events (2023) [https://aws.amazon.com/blogs/security/how-aws-protects-customers-from-ddos-events/](https://aws.amazon.com/blogs/security/how-aws-protects-customers-from-ddos-events/)

[5] CISA. HTTP/2 Rapid Reset Vulnerability, CVE-2023-44487 (2023) [https://www.cisa.gov/news-events/alerts/2023/10/10/http2-rapid-reset-vulnerability-cve-2023-44487](https://www.cisa.gov/news-events/alerts/2023/10/10/http2-rapid-reset-vulnerability-cve-2023-44487)

[6] CVE Program. CVE-2023-44487 Official Record (2023) [https://www.cve.org/CVERecord?id=CVE-2023-44487](https://www.cve.org/CVERecord?id=CVE-2023-44487)

[7] M. Thomson, C. Benfield (IETF). RFC 9113: HTTP/2 (2022) [https://datatracker.ietf.org/doc/html/rfc9113](https://datatracker.ietf.org/doc/html/rfc9113)

[8] Russ Cox. Regular Expression Matching Can Be Simple And Fast (but is slow in Java, Perl, PHP, Python, Ruby, ...) (2007) [https://swtch.com/~rsc/regexp/regexp1.html](https://swtch.com/~rsc/regexp/regexp1.html)

[9] Google. RE2: Fast, safe, thread-friendly regular expression library (2026) [https://github.com/google/re2](https://github.com/google/re2)

[10] Rust Project. regex crate documentation — Linear-time finite automata search (2026) [https://docs.rs/regex/latest/regex/](https://docs.rs/regex/latest/regex/)

[11] OWASP Foundation. OWASP Core Rule Set (CRS) Documentation (2026) [https://coreruleset.org/docs/](https://coreruleset.org/docs/)

[12] OWASP Foundation. Regular expression Denial of Service — ReDoS (2026) [https://community.owasp.org/attacks/Regular_expression_Denial_of_Service_-_ReDoS](https://community.owasp.org/attacks/Regular_expression_Denial_of_Service_-_ReDoS)

[13] Cloudflare. Cloudflare WAF Documentation (2026) [https://developers.cloudflare.com/waf/](https://developers.cloudflare.com/waf/)

[14] Cloudflare. Rate Limiting Rules Documentation (2026) [https://developers.cloudflare.com/waf/rate-limiting-rules/](https://developers.cloudflare.com/waf/rate-limiting-rules/)

[15] Cloudflare. Turnstile Documentation (2026) [https://developers.cloudflare.com/turnstile/](https://developers.cloudflare.com/turnstile/)

[16] Cloudflare. DDoS Protection Documentation (2026) [https://developers.cloudflare.com/ddos-protection/](https://developers.cloudflare.com/ddos-protection/)

[17] Cloudflare. Bot Management Documentation (2026) [https://developers.cloudflare.com/bots/](https://developers.cloudflare.com/bots/)

[18] Yuchen Wu, Andrew Hauck (Cloudflare Blog). How we built Pingora, the proxy that connects Cloudflare to the Internet (2022) [https://blog.cloudflare.com/how-we-built-pingora-the-proxy-that-connects-cloudflare-to-the-internet/](https://blog.cloudflare.com/how-we-built-pingora-the-proxy-that-connects-cloudflare-to-the-internet/)

[19] Amazon Web Services. AWS WAF Developer Guide (2026) [https://docs.aws.amazon.com/waf/latest/developerguide/waf-chapter.html](https://docs.aws.amazon.com/waf/latest/developerguide/waf-chapter.html)

[20] Amazon Web Services. AWS Shield Developer Guide (2026) [https://docs.aws.amazon.com/waf/latest/developerguide/shield-chapter.html](https://docs.aws.amazon.com/waf/latest/developerguide/shield-chapter.html)

[21] Fastly. Next-Gen WAF Documentation (2026) [https://www.fastly.com/documentation/guides/next-gen-waf/](https://www.fastly.com/documentation/guides/next-gen-waf/)

[22] Google Cloud Security Team (Google Cloud Blog). Google Cloud mitigated largest DDoS attack, peaking above 398 million rps (2023) [https://cloud.google.com/blog/products/identity-security/google-cloud-mitigated-largest-ddos-attack-peaking-above-398-million-rps](https://cloud.google.com/blog/products/identity-security/google-cloud-mitigated-largest-ddos-attack-peaking-above-398-million-rps)

---

上一篇：[EDGE-10｜边缘计算与流量治理｜边缘状态同步与全球一致性：边缘 KV 最终一致延迟、Durable Objects 单点与读写分裂](./10-edge-state-kv-consistency.md) · [目录](./README.md) · 下一篇：[EDGE-12｜边缘计算与流量治理｜流媒体与大文件边缘分发：HLS/DASH 分片对齐、ABR 码率震荡与低延迟直播护源](./12-streaming-media-edge-delivery.md)
