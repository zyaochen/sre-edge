# EDGE-11｜边缘计算与流量治理｜边缘 L7 WAF、Bot 防护与 DDoS 清洗：规则误杀、ReDoS 自锁与清洗容量过载

> **一句话**：边缘安全层运行在每一条生产请求的同步热路径上，防护面一旦设计失衡就会先于业务源站成为全网单点故障；守住边缘防护的工程底线，是在低成本的协议流状态机层先掐断 HTTP/2 Rapid Reset 不对称放大，在 WAF 层锁定线性时间自动机与 7 天影子模式阻断 ReDoS 自锁与误杀烧干预算，在限速与清洗层用预分片滑动窗口、Anycast 局部泄洪和源站 mTLS 回源锁死补齐最后一块短板。
>
> 🎯 **这篇文档解决什么问题**：定量拆解边缘 L7 WAF、Bot 管理与 DDoS 清洗上线和应急期间最致命的五类工程陷阱：1）CVE-2023-44487 HTTP/2 Rapid Reset 通过连续发送 `HEADERS + RST_STREAM` 绕过 `SETTINGS_MAX_CONCURRENT_STREAMS` 并发上限，在单连接 `10 Mbps` 上行算例下仅 20,000 条肉鸡连接即可打出 `312.5 M RPS` 并以 `30.0×` 不对称 CPU 放大打满 `46,875` 个服务端核（对照 2023-10 Google `398M`、Cloudflare `201M`、AWS `155M` RPS 联合披露）；2）回溯型正则引擎在恶意或畸形长输入下会出现高次多项式乃至 $`O(2^n)`$ 指数自旋，算例中输入长度从 `n = 20` 增至 `n = 30` 时单次匹配从 `10.49 ms` 攀升至 `10,737.42 ms`（线性自动机 RE2 / Rust `regex` 始终低于 `0.02 ms`），复盘 2019-07-02 Cloudflare 一条处于 `simulate` 影子模式、含 `.*(?:.*=.*)` 的 XSS 规则如何 3 分钟打满全球 POP CPU 引发 `27 minutes` 全网 HTTP `502`；3）在百万 QPS 核心站点上，未经 Log-Only / Count 影子观测就全量切 Block 的 WAF 规则即便只有 `1.0%` 误杀率，每分钟也会误伤 `60 万` 请求，仅 `36 小时` 就耗尽 `99.95%` 月度错误预算（`99.99%` 仅 `7.2 小时`）；4）全球 `30 Tbps` Anycast 总容量不等于任意单区都能接住区域热点洪峰——`12 Tbps` 洪峰下 `40%` 流量集中落入 20 个 POP 时局部负载跃升至 `160%` 溢出 `1.8 Tbps`；5）多 POP 异步独立固定窗口限流在跨 20 POP 住宅代理池撞库时漏放峰值可达目标上限的 `40.0×`（跨 50 POP 达 `100.0×`），且全站通配开启 JS 挑战会瞬间打断原生移动 App 与支付 Webhook。
>
> 使用方式：第 1 章从分层成本倒挂规律拆解 HTTP/2 Rapid Reset（CVE-2023-44487）的协议流状态机机理与三家云厂商 2023-10 联合披露；第 2 章对比回溯正则与 Thompson NFA 线性自动机（Google RE2 / Rust `regex`）的复杂度悬崖，并复盘 2019-07-02 Cloudflare 全球 WAF ReDoS 27 分钟中断；第 3 章量化 WAF 误杀率对月度 SLO 错误预算的吞噬速度，划清 OWASP CRS 托管规则、浏览器无感挑战（Turnstile）与 API/Webhook 白名单的流量隔离边界；第 4 章剖析中心清洗与 Anycast 局部热点过载、分布式 Botnet 跨 POP 限速漏放及源站公网 IP 防绕过架构；第 5 章给出生产级 NGINX HTTP/2 流控 + 路径隔离 + mTLS 锁死配置、CI 静态 ReDoS/影子误杀门禁代码，以及一起住宅代理撞库叠加全站误开 JS 挑战的复合示意推演；值班排障直接跳至第 6 章 12 项 Runbook 清单。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **协议层流取消攻击打破了并发流上限，需在连接状态机层按 Reset 速率断连**：RFC 9113 定义的 `SETTINGS_MAX_CONCURRENT_STREAMS` 只限制同时打开的并发流数，未约束客户端发出 `HEADERS` 后立即发 `RST_STREAM` 的循环速率 [[7]](https://datatracker.ietf.org/doc/html/rfc9113)。2023 年 10 月 CISA、Cloudflare、Google Cloud 与 AWS 同步披露 CVE-2023-44487 实战峰值分别达到 `201M`、`398M` 与 `155M` RPS [[2]](https://blog.cloudflare.com/technical-breakdown-http2-rapid-reset-ddos-attack/) [[3]](https://cloud.google.com/blog/products/identity-security/how-it-works-the-novel-http2-rapid-reset-ddos-attack) [[4]](https://aws.amazon.com/blogs/security/how-aws-protects-customers-from-ddos-events/) [[5]](https://www.cisa.gov/news-events/alerts/2023/10/10/http2-rapid-reset-vulnerability-cve-2023-44487)。按 `calc/11.py` 算例 1 核算，单条 `10 Mbps` 连接发送 `80 B` 帧对即可打出 `15,625 RPS`（为正常 `100 流 / 50 ms` 连接上限 `2,000 RPS` 的 `7.812×`），伴随 `30.0×` 的服务端 CPU 放大，20,000 条肉鸡连接足以打出 `312.5 M RPS` 并吃满 `46,875` 个服务端核；根治方式是限制单连接 `RST_STREAM` 速率与单周期新建流预算，超限立刻回发 `GOAWAY` 并断开 TCP。
- **回溯型正则引擎是边缘热路径上的定时炸弹，引擎线性化与跨 POP 灰度发布缺一不可**：Russ Cox 的经典评测指出，病理模式在回溯引擎（PCRE/Perl）下呈 $`O(2^n)`$ 指数耗时，而在 Thompson NFA（Google RE2 / Rust `regex`）下保持严格线性 $`O(n)`$（29 字符输入仅约 `20 microseconds`）[[8]](https://swtch.com/~rsc/regexp/regexp1.html) [[9]](https://github.com/google/re2) [[10]](https://docs.rs/regex/latest/regex/)。算例 2 显示当输入长度从 `n = 15` 增至 `n = 30`，回溯耗时从 `0.33 ms` 跃升至 `10,737.42 ms`（`715,827.9×` 于线性引擎）。2019 年 7 月 2 日 Cloudflare 在 `13:42 UTC` 自动化下发一条处于 `simulate`（仅记录不拦截）模式、含相邻通配 `.*(?:.*=.*)` 的 XSS 规则后，3 分钟内全球 POP CPU 冲至 100%，引发持续 `27 minutes` 的全网 HTTP `502` 中断（`14:07 UTC` 触发全局熔断、`14:09 UTC` 恢复）——这条复盘证明影子模式只能防规则误杀，却防不住同步路径 ReDoS 自锁，直接推动了线性正则引擎与分阶段跨 POP 灰度的落地 [[1]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。
- **WAF 误杀率与流量域错配对高可用 SLO 具有秒级毁灭力**：按算例 3 对 `1,000,000 QPS` 核心站点核算，`1.0%` 误杀率每分钟误伤 `60 万` 正常请求，仅 `36.0 小时` 就耗干 `99.95%` 月度错误预算（`99.99%` 仅 `7.2 小时`）；`5.0%` 误杀率更是 `7.2 小时` / `1.44 小时` 即宣告当月违约。因此所有托管规则升级（如 OWASP CRS 偏执度上调）与自定义拦截规则应先跑满 7 天 Log-Only（Cloudflare）或 Count Mode（AWS WAF）将误杀压至 `< 0.01%`，并将浏览器页面挑战（无感 Turnstile）与 `/api/*`、`/webhooks/*` 密钥/mTLS 路径彻底拆轨 [[11]](https://coreruleset.org/docs/) [[13]](https://developers.cloudflare.com/waf/) [[15]](https://developers.cloudflare.com/turnstile/) [[19]](https://docs.aws.amazon.com/waf/latest/developerguide/waf-chapter.html)。
- **Anycast 总量不等于局部安全，异步本地限速防不住分布式代理池，且源站暴露公网 IP 会让全套清洗失效**：算例 4 表明面对 `12 Tbps` 洪峰，2 座 `4 Tbps` 中心清洗中心直接 `150%` 过载溢出 `4.0 Tbps`，200 个 Anycast POP（总计 `30 Tbps`）均衡吸收仅 `40%` 负载，但若 `40%` 攻击（`4.8 Tbps`）集中落入单区 20 POP（区域容量 `3.0 Tbps`），局部仍会 `160%` 过载溢出 `1.8 Tbps`。算例 5 进一步表明，当全球限速目标为 `100 req/s` 而攻击者跨 20 个 POP 使用异步固定窗口发包时，跨秒边界漏放峰值达 `4,000 req/s`（`40.0×`），改用预分片配额 + 滑动窗口可将漏放压稳在 `1.25×`（`125 req/s`），同时源站应通过边缘回源 CIDR 白名单与 mTLS 双向证书锁死直连绕过通道 [[14]](https://developers.cloudflare.com/waf/rate-limiting-rules/) [[16]](https://developers.cloudflare.com/ddos-protection/) [[20]](https://docs.aws.amazon.com/waf/latest/developerguide/shield-chapter.html)。

本篇在全书四个核心维度上的落点如下：在路由与收敛维度上，定量对比中心 BGP 引流清洗与全球 Anycast 就近吸收在区域热点集中时的局部溢出与 BGP 泄洪边界；在命中与护源维度上，确立 L3/L4 XDP 丢包、HTTP/2 协议流控、线性 WAF 与源站 mTLS 回源锁死四重护源防线，避免防护层自身演变为回源或断流放大器；在端网与体验维度上，拆解全站 JS 挑战与高偏执度 CRS 对原生 App、第三方 Webhook 及合法爬虫的误伤机理，建立无感挑战与 API 鉴权双轨架构；在经济与韧性维度上，复盘 2019-07-02 WAF ReDoS 与 2023-10 CVE-2023-44487 两次全行业标杆事件，用 5 个可复现数学模型与 12 条 Runbook 锁死防护变更爆炸半径。

![边缘 L7 防护四重流水线：先在低成本协议层拦截，再进入高成本规则与行为判定](assets/11-edge-waf-bot-ddos-mitigation/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 并发流上限设为 100 为何仍被小僵尸网络打出亿级 RPS | HTTP/2 Rapid Reset（CVE-2023-44487）、`RST_STREAM` 预算、30× CPU 放大 | RFC 9113、Envoy/NGINX/Pingora 流控 |
| 第 2 章 | 一条未灰度 XSS 正则为何 3 分钟就能打死全网边缘 CPU | 回溯引擎 $`O(2^n)`$ vs Thompson NFA $`O(n)`$、2019-07-02 复盘 | Google RE2、Rust `regex`、CI 静态扫描 |
| 第 3 章 | WAF 误杀率 1% 多快烧干 SLO、为何应急开挑战会打断支付回调 | 错误预算耗尽模型、OWASP CRS 异常积分、Turnstile vs API 拆轨 | Log-Only / Count Mode、Verified Bots |
| 第 4 章 | 30 Tbps 边缘为何还会局部丢包、限速 100 req/s 为何漏放 4,000 | Anycast 热点泄洪、预分片滑动窗口、源站 CIDR + mTLS 防绕过 | BGP Communities、Authenticated Origin Pulls |
| 第 5 章 | 生产代理怎么配、CI 怎么拦坏正则、撞库+误切开关怎么演化 | NGINX 流控与双层限速模板、Python 静态门禁、复合示意推演 | `nginx -T`、Python CI Gate |
| 第 6 章 | 值班遭遇 `502` CPU 自锁、`403` 误杀潮或源站被打穿怎么止血 | 12 项量化排障清单与 POSIX `awk` 规则聚合命令 | `curl`、`awk`、Envoy `/stats`、紧急 Bypass |

---

## 第 1 章 · 分层卸压定律与 HTTP/2 Rapid Reset 协议放大

把 WAF、Bot 治理与 DDoS 清洗从中心机房推向全球边缘接入点（参见 [EDGE-01](./01-anycast-bgp-edge-ingress.md) 与 [EDGE-04](./04-edge-tls-quic-http3.md)），本质上是拿边缘的分布式网络带宽与就近算力去换取源站机房的存活时间。然而边缘节点自身的每瓦算力与单核事件循环同样有限。在亿级 RPS 洪峰下，边缘架构能否扛住攻击取决于一条冷酷的分层成本倒挂定律：越靠近网络底层的丢弃操作，单包成本越低；反之，如果把本应在网卡或协议解析阶段掐断的恶意流放进了完整的 L7 规则引擎、JSON 解析器或 Bot 评分模型，安全组件自身就会先于源站耗尽 CPU。

在正常请求生命周期中，边缘节点对每个请求的算力支出逐层跃升两个数量级：
- 网卡与内核 XDP/eBPF 层处理一个畸形 TCP SYN 或 UDP 反射包，仅消耗数十至数百纳秒；
- TLS 终止与 HTTP/2 帧头解码、HPACK 状态表更新消耗数十至数百微秒；
- 完整执行一套包含数百条规则的 L7 WAF 正则扫描、请求体解压与 Bot 行为打分，耗时跃升至毫秒级。

2023 年秋季横扫全球互联网的 HTTP/2 Rapid Reset 攻击之所以打破了所有既有防御假设，正是因为它精准击中了第一层与第二层之间的协议状态机盲区。

### 1.1 RFC 9113 流状态机漏洞：并发流配额为何被瞬间架空

RFC 9113 定义的 HTTP/2 协议引入了单 TCP 连接上的多路复用流（Stream）机制，以解决 HTTP/1.1 的应用层队头阻塞问题 [[7]](https://datatracker.ietf.org/doc/html/rfc9113)。为了防止单个恶意客户端把服务端内存和后端工作队列撑爆，服务端会在连接建立初期通过 `SETTINGS` 帧向客户端通告 `SETTINGS_MAX_CONCURRENT_STREAMS` 参数（主流边缘网关与 Web 服务器常见默认值为 `100`）。

在正常的浏览器或 App 访问模型下，这个并发槽位限制配合利特尔法则天然构成了单连接请求速率的物理天花板：若服务端处理一次请求并回传响应的平均耗时为 $`R`$，单连接最大并发流数为 $`C`$，则客户端在遵守协议前提下能够持续维持的请求吞吐上限为：

$$
\lambda_{\mathrm{normal}} = \frac{C}{R}
$$

取典型生产参数 $`C = 100`$、$`R = 50\text{ ms} = 0.05\text{ s}`$，单条正常 HTTP/2 连接的理论吞吐上限只有 `2,000 RPS`。因此早期许多网关管理员误以为，只要设好了单 IP 连接数上限和 `MAX_CONCURRENT_STREAMS = 100`，单台肉鸡就翻不起大浪。

问题出在 RFC 9113 同时赋予了客户端另一项合法能力：任意时刻发送 `RST_STREAM` 帧主动取消一个处于 `open` 或 `half-closed` 状态的流 [[7]](https://datatracker.ietf.org/doc/html/rfc9113)。这项机制原本是为了让浏览器在用户快速切换标签页或取消大图加载时，及时告知服务器停发无用数据。但协议规范既没有要求客户端等待服务端确认响应后才能发送 `RST_STREAM`，也没有限制客户端在单条连接上一秒内最多允许取消多少次流。

攻击者将这两条合规规则拼在一起，造出了高效率的 Rapid Reset 循环 [[2]](https://blog.cloudflare.com/technical-breakdown-http2-rapid-reset-ddos-attack/) [[3]](https://cloud.google.com/blog/products/identity-security/how-it-works-the-novel-http2-rapid-reset-ddos-attack)：
1. 建立一条正常的 TLS 1.3 + HTTP/2 连接，顺利通过所有 L3/L4 SYN Cookie 与 TLS 握手检查；
2. 在同一个 TCP 发送缓冲区里连续塞入成批的 `HEADERS` 帧（开启流 ID 1, 3, 5, ...）并紧跟对应流 ID 的 `RST_STREAM` 帧；
3. 客户端本地视这些流瞬间转为 `closed` 状态，已占并发槽位立即归零，无需等待任何 `50 ms` 往返 RTT，可以按本地网卡上行速率的极限连续发射下一批流；
4. 边缘服务端在收到这批 TCP 分段时，仍然不得不按顺序完成 TLS 记录解密、HTTP/2 帧解析、HPACK 动态表解码、路由与策略匹配、分配请求上下文结构（部分代理在收到 `HEADERS` 时已经向源站或内部上游发起异步派发），紧接着读到 `RST_STREAM` 又要执行流取消、释放内存以及向上游传播取消信号。

客户端完全消除了 RTT 约束，把原本受“服务端响应时间”节流的请求速率，转换成了纯粹受“客户端网卡上行带宽”支配的发射速率；而服务端不仅没有因为流被取消而省事，反而背负了创建加销毁的双倍状态机开销。

### 1.2 【公开事故】2023 年 10 月 CVE-2023-44487 全球联合披露实测峰值

2023 年 10 月 10 日，美国网络安全与基础设施安全局（CISA）与 Cloudflare、Google Cloud、Amazon Web Services 同步发布安全通告与技术复盘，联合披露代号为 CVE-2023-44487 的 HTTP/2 Rapid Reset 零日协议利用潮 [[2]](https://blog.cloudflare.com/technical-breakdown-http2-rapid-reset-ddos-attack/) [[3]](https://cloud.google.com/blog/products/identity-security/how-it-works-the-novel-http2-rapid-reset-ddos-attack) [[4]](https://aws.amazon.com/blogs/security/how-aws-protects-customers-from-ddos-events/) [[5]](https://www.cisa.gov/news-events/alerts/2023/10/10/http2-rapid-reset-vulnerability-cve-2023-44487) [[6]](https://www.cve.org/CVERecord?id=CVE-2023-44487)。三家全球头部边缘基础设施提供商公开的实测攻击峰值，直接改写了互联网应用层 DDoS 的历史量级：

- **Google Cloud**：在其 2023 年 10 月同期公告与技术拆解中披露，2023 年 8 月观测到多波 Rapid Reset 攻击，其中一次持续两分钟的峰值超过 `398 million` RPS（为前一年 `46 million` RPS 公开记录的 7.5 倍以上）；Google 依靠全球边缘负载均衡架构（GLB）与紧急部署的协议层流控缓解将洪峰拦截在边缘，未演变为面向客户的全局中断 [[3]](https://cloud.google.com/blog/products/identity-security/how-it-works-the-novel-http2-rapid-reset-ddos-attack) [[22]](https://cloud.google.com/blog/products/identity-security/google-cloud-mitigated-largest-ddos-attack-peaking-above-398-million-rps)。
- **Cloudflare**：在其技术报告中披露成功抵御了超过 `201 million` RPS 的攻击峰值（接近其 2023 年 2 月 `71 million` RPS 历史记录的三倍）。尤为关键的是，Cloudflare 明确指出发起这场破纪录打击的并非数百万台设备的庞大物联网僵尸网络，而是规模仅约 `20,000` 台受控主机的僵尸网络（`merely 20,000 machines`），全靠 Rapid Reset 的单连接放大倍数打出了史无前例的请求密度 [[2]](https://blog.cloudflare.com/technical-breakdown-http2-rapid-reset-ddos-attack/)。
- **AWS**：在安全博客中确认 2023 年 8 月底通过 Amazon CloudFront 与 AWS Shield 自动缓解了最高 `155 million` RPS 的 HTTP/2 Rapid Reset 攻击事件 [[4]](https://aws.amazon.com/blogs/security/how-aws-protects-customers-from-ddos-events/)。

这组实测数字说明了一个重要事实：在 Rapid Reset 之前，攻击者要打出 2 亿至 4 亿 RPS，需要调动极难维护的超大规模肉鸡群；而利用协议状态机不对称放大后，仅凭万级规模的云主机或代理节点即可对全球一线边缘网络形成核弹级 CPU 压力。

### 1.3 算例 1：量化 Rapid Reset 的单连接放大与 30 倍 CPU 不对称消耗

运行 `calc/11.py` 中的 `model1_http2_rapid_reset_amplification`，从第一性原理复现万级连接如何打出三亿级 RPS 并打穿服务端核数。设定如下可复核参数：
- 正常 HTTP/2 连接基线：`MAX_CONCURRENT_STREAMS = 100`，上游平均响应时间 `50 ms`，理论稳态上限为 `2,000.0 RPS`；
- Rapid Reset 攻击帧载荷：利用 HPACK 静态表索引压缩请求头后，单对 `HEADERS + RST_STREAM` 帧连同帧头封装仅占约 `80 B`（`640 bits`）；
- 单肉鸡上行带宽：取保守的 `10 Mbps`（`10,000,000 bps`），则单条攻击连接仅凭上行发包即可维持 $`10{,}000{,}000 / 640 = 15{,}625.0\text{ RPS}`$，是正常连接上限的 `7.812×`；
- 双向算力不对称系数：攻击端批量拼装复用静态字节缓冲，构造一对帧耗 CPU 约 `0.005 ms`；而边缘代理需执行 TLS 解密、帧解析、HPACK 解码、流状态表插入、路由匹配与立即清理取消，单对帧耗服务端 CPU 约 `0.15 ms`，形成高达 `30.0×` 的单请求 CPU 不对称放大（每秒消耗服务端满载核数 = $`\text{Total RPS} \times 0.15\text{ ms} / 1000`$）。

| 肉鸡并发连接数 | Rapid Reset 实发吞吐（M RPS） | 正常 HTTP/2 稳态上限（M RPS） | 服务端满载消耗核数（按 0.15 ms/req） |
|---:|---:|---:|---:|
| 1 | 0.016 | 0.002 | 2.3 核 |
| 100 | 1.562 | 0.200 | 234.4 核 |
| 1,000 | 15.625 | 2.000 | 2,343.8 核 |
| 10,000 | 156.250 | 20.000 | 23,437.5 核 |
| 20,000 | 312.500 | 40.000 | 46,875.0 核 |

![HTTP/2 Rapid Reset 下 20,000 条肉鸡连接即可打出 312.5 M RPS](assets/11-edge-waf-bot-ddos-mitigation/fig-02.svg)

从表中可以看到，仅仅 `10,000` 条 `10 Mbps` 攻击连接就能生成 `156.25 M RPS`（直接贴合 AWS 实测的 `155M`），`20,000` 条连接即达 `312.50 M RPS`（落在 Cloudflare `201M` 与 Google `398M` 之间），且在未做协议层阻断的情况下需要 `46,875` 个服务端 CPU 核心全速空转才能吞下这波无效解析。

### 1.4 协议状态机护栏：从单一并发计数转向取消率与帧预算治理

CVE-2023-44487 披露后，业界主流边缘代理与协议栈（NGINX、Envoy、HAProxy、Go `golang.org/x/net/http2`、Cloudflare Pingora [[18]](https://blog.cloudflare.com/how-we-built-pingora-the-proxy-that-connects-cloudflare-to-the-internet/) 与各大云边缘负载均衡）形成了统一的四项状态机治理基线：
1. **单连接 `RST_STREAM` 速率与占比熔断**：为每条 HTTP/2 连接维护滑动窗口内的流取消计数。正常用户偶尔取消页面加载，单连接 `RST_STREAM` 比例极低；当某条连接在短窗口内连续取消流超过硬阈值（例如数秒内超过几十至上百次，或零响应即取消的流比例异常），边缘代理不再逐一处理，直接发送 `GOAWAY`（错误码 `ENHANCE_YOUR_CALM`，`0x0b`）并强制关闭底层 TCP 连接，必要时协同 L4 防火墙将该来源 IP 压入短时黑洞；
2. **单周期累计新建流上限**：不再仅检查瞬时活跃流数，同时约束单条连接在单个事件循环周期或秒级窗口内新创建的累计流总数（例如已打补丁的 NGINX 将单个事件循环内新流创建数封顶为 `2 × http2_max_concurrent_streams`（NGINX 自身默认并发流值为 `128`），并配合 `keepalive_requests` 限制整条长连接生命周期内的总请求数）；
3. **推迟上游派发与响应前取消抑制**：对于出现高频取消迹象的灰名单连接，边缘网关在确认请求头完整且流未被同一 TCP 包内后续帧立即取消前，暂缓向后端源站派发请求，避免将边缘协议噪声放大为源站应用线程池与数据库连接的级联泄漏；
4. **向 HTTP/3（QUIC）演进时保留同类帧预算**：HTTP/3 虽然用独立的 QUIC 流消除了 TCP 队头阻塞（见 [EDGE-04](./04-edge-tls-quic-http3.md)），但同样具备 `RESET_STREAM` 与 `STOP_SENDING` 帧；边缘 QUIC 协议栈同样需要配置单连接流重置速率上限与总流创建预算，防止旧瓶装新酒的协议层 CPU 消耗战。

---

## 第 2 章 · 正则引擎复杂度悬崖与 WAF ReDoS 全球自锁

守住了协议层状态机，合法的 HTTP 请求就会顺着同步流水线进入 L7 WAF 规则引擎。与网络层防火墙只需比对五元组不同，WAF 要对变长且充满攻击变形的 URI、Query 参数、Cookie、Header 以及 JSON/Form 请求体执行模式匹配。在很长一段时期里，规则编写者习惯直接复用 Perl 兼容正则表达式（PCRE），却忽视了一个致命的理论与实现分水岭：同一种正则语法，在两类引擎底层的最坏时间复杂度相差指数级。

### 2.1 回溯算法 O(2^n) 与 Thompson NFA O(n) 的数学分野

Russ Cox 在 2007 年发表的《Regular Expression Matching Can Be Simple And Fast》系统性地解剖了这两类引擎的本质差异 [[8]](https://swtch.com/~rsc/regexp/regexp1.html)：

- **回溯型引擎（Backtracking，常见于 PCRE、Perl、Python 标准 `re`、JavaScript V8 `RegExp`、早期 NGINX/ModSecurity 默认配置）**：将正则表达式编译为深度优先搜索树。当遇到分支或贪婪量词（`*`、`+`、`?`）时，引擎先尝试吞下尽可能多的字符；如果后续字符匹配失败，就沿调用栈一步步回退并尝试另一种切分组合。这种实现之所以流行，是因为它很容易扩展出反向引用（`\1`）和任意前瞻/后顾环视（`(?=...)`）等超越形式语言定义“正则语言”的特性。然而代价极其昂贵：一旦模式包含嵌套量词（如 `(a+)+$`）或相邻重叠贪婪通配（如 `.*(?:.*=.*)`），面对不匹配的长输入，引擎会穷举高次多项式乃至指数级 $`O(2^n)`$ 条失败切分路径 [[8]](https://swtch.com/~rsc/regexp/regexp1.html) [[12]](https://community.owasp.org/attacks/Regular_expression_Denial_of_Service_-_ReDoS)。Russ Cox 用 `a?^n a^n` 匹配长度为 `n` 的字符串 `a^n` 做基准测试，当 `n = 29` 时，Perl 回溯引擎耗时已超过 `60 秒`（而在 `n = 100` 时外推耗时超过 $`10^{15}`$ 年）。
- **有限自动机引擎（Thompson NFA / 懒构造 DFA，代表实现为 Google RE2 与 Rust `regex` crate）**：放弃反向引用与通用环视，严格遵循 Ken Thompson 1968 年提出的非确定有限自动机并行状态集推进算法。每读取输入字符串的一个字节，引擎同步更新当前可能处于的所有自动机状态集合，绝不回头重复扫描已读字符 [[8]](https://swtch.com/~rsc/regexp/regexp1.html) [[9]](https://github.com/google/re2) [[10]](https://docs.rs/regex/latest/regex/)。因此无论恶意攻击者如何精心构造输入，单次搜索的最坏时间复杂度严格锁定在线性 $`O(m \times n)`$（$`m`$ 为表达式状态数，$`n`$ 为输入字节数）。在同样的 `n = 29` 病理测试中，Thompson NFA 仅需约 `20 microseconds` 即可给出结果 [[8]](https://swtch.com/~rsc/regexp/regexp1.html)。

### 2.2 算例 2：从本地单元测试“毫秒级”到线上“锁核 10 秒”的指数悬崖

用 `calc/11.py` 的 `model2_redos_backtracking_vs_nfa` 定量对比这两种引擎在不同恶意输入长度下的表现。假设回溯引擎单步极快（每步仅 `10 ns`），耗时按 $`2^n \times 10\text{ ns}`$ 增长；线性自动机单字符状态维护常数开销相对更高（每字符 `500 ns`），耗时按 $`n \times 500\text{ ns}`$ 增长：

| 恶意输入长度 $`n`$ | 回溯引擎单次耗时（ms） | 线性自动机 RE2 / Rust `regex`（ms） | 回溯相对劣化倍数 |
|---:|---:|---:|---:|
| 15 | 0.3277 | 0.0075 | 43.7× |
| 20 | 10.4858 | 0.0100 | 1,048.6× |
| 25 | 335.5443 | 0.0125 | 26,843.5× |
| 30 | 10,737.4182 | 0.0150 | 715,827.9× |
| 35 | 343,597.3837 | 0.0175 | 19,634,136.2× |

![回溯正则在输入长度 n=25 时单次匹配达 335.5 ms，线性 NFA 仅 0.013 ms](assets/11-edge-waf-bot-ddos-mitigation/fig-03.svg)

这张对照表精准解释了为什么回溯型 ReDoS 几乎总是能逃过传统人工 Review 与简单单元测试：
1. 在开发机上用 `15` 个字符的 XSS 样例验证规则正误时，回溯引擎只花 `0.33 ms`，开发者根本察觉不到任何卡顿；
2. 长度加到 `20` 时耗时刚到 `10.49 ms`，在单并发测试里依然波澜不惊；
3. 可只要输入长度跨过 `25` 来到 `30`（这在真实生产环境的 JWT Cookie、OAuth `state` 参数或富文本字段里随处可见），单次匹配骤然跃升至 `10,737.42 ms`（`10.74 秒`），是线性引擎（`0.015 ms`）的 `71.6 万倍`；到 `35` 字符时单次匹配更是高达 `343.6 秒`（`5.73 分钟`）。

现代边缘反向代理普遍采用高并发非阻塞事件循环（单 Worker 线程靠 epoll/kqueue 同时承载数千条活跃 TCP/TLS 连接）。一旦一条同步 WAF 正则把 Worker 线程钉死在 CPU 密集型回溯循环里超过几百毫秒，这颗核心上的所有连接就会集体停止读包、触发上游或客户端超时，并引发前端重试雪崩（见 [EDGE-14](./14-client-retry-backoff-degradation.md)）。

### 2.3 【公开事故】2019-07-02 Cloudflare 全球 WAF ReDoS 27 分钟全网 502 复盘

边缘安全史上最著名的自锁事故发生在 2019 年 7 月 2 日。Cloudflare CTO John Graham-Cumming 随后发布了极其坦诚的逐分钟技术复盘 [[1]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)：

- **13:42 UTC（触发源）**：工程师向全球边缘 WAF 托管规则集推送了一次常规微调，目标是提升对特定 XSS 变种的检出率。这条新规则中包含了相邻重叠贪婪通配片段 `.*(?:.*=.*)`（等价于 `.*.*=.*`，在 `=` 左侧连续叠加了两段可任意切分的 `.*`，在不含 `=` 的普通长 HTTP 载荷上会触发高次多项式级灾难性回溯）。
- **13:45 UTC（3 分钟全局打满）**：由于当时边缘 WAF 依然运行在基于 PCRE/Lua 的回溯正则引擎上，且自动化规则发布流水线未针对此次微调实施跨区域慢速金丝雀，规则瞬间同步至全球所有边缘 POP。无需外部攻击者介入，公网上大量正常的普通 HTTP 请求立刻触发灾难性回溯，全球边缘服务器的 CPU 使用率在几分钟内统一冲顶至 100%。
- **13:42–14:09 UTC（持续 27 分钟全球 HTTP 502，且规则本就处于 simulate 影子模式）**：这次事故最容易被忽略的教训是，该条规则上线时本就设为仅记录不拦截的 `simulate`（Log-Only）模式；然而影子模式同样需要在同步热路径上执行正则匹配，并不能阻挡 CPU 耗尽。结果全网边缘工作线程被 WAF 回溯占满，全球流量损失约 80% 并大面积返回 `502 Bad Gateway`。工程团队在 `14:00 UTC` 定位到 WAF 根因、`14:07 UTC` 执行全局紧急绕过开关（Global WAF Termination），至 `14:09 UTC` 全球流量与 CPU 恢复正常，随后于 `14:52 UTC` 带着修正规则重新启用 WAF，核心中断持续 `27 minutes` [[1]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。
- **架构级根治**：这次事故成为边缘安全架构的分水岭。Cloudflare 在复盘中直接落地了四项硬工程改造：将 WAF 核心正则引擎迁移至无回溯的线性时间自动机引擎（RE2 / Rust `regex` 体系），在规则 CI 中加入自动性能剖析与回溯复杂度门禁，强制所有规则变更走分阶段跨 POP 灰度发布而非一次性全网推送，并为控制面 Dashboard/API 建立绕开自身同步代理的紧急逃生链路 [[1]](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/)。此外，在更广泛的边缘代理演进中，Cloudflare 于 2022 年推出了多线程 Rust 上游代理 Pingora 替代传统多进程 NGINX，从代理架构层面进一步降低了单进程绑核阻塞与内存开销（并非 2019-07-02 复盘的直接动作，但同属提升边缘同步热路径韧性的长期工程路线）[[18]](https://blog.cloudflare.com/how-we-built-pingora-the-proxy-that-connects-cloudflare-to-the-internet/)。

![2019-07-02 全球 WAF ReDoS 事故因果链：一条未灰度正则 3 分钟打满全网 POP CPU](assets/11-edge-waf-bot-ddos-mitigation/fig-04.svg)

### 2.4 防御 WAF 自锁的四道工程护栏

把 2019-07-02 复盘翻译成可执行的日常工程标准，任何运行在边缘同步路径上的 WAF 引擎都应同时具备四道护栏：
1. **底层引擎硬约束为线性自动机**：统一使用 Google RE2 [[9]](https://github.com/google/re2) 或 Rust `regex` [[10]](https://docs.rs/regex/latest/regex/) 等保证 $`O(m \times n)`$ 时间复杂度的引擎；若历史系统暂时离不开 PCRE/ModSecurity，则在引擎层面开启硬性的回溯步数上限（如 PCRE `match_limit` / `match_limit_recursion`）并在 CI 阶段用静态分析器一票否决所有包含嵌套量词与双 `.*` 的规则；
2. **输入扫描长度硬封顶**：即使在线性 $`O(n)`$ 引擎下，对一个 `50 MB` 视频或图片上传请求的整个正文跑 300 条正则依然会拖垮内存与 CPU。边缘 WAF 应显式限定同步正文检查上限（通常为 `8 KiB` 至 `16 KiB`），大文件上传、二进制流和媒体分片（参见 [EDGE-12](./12-streaming-media-edge-delivery.md)）应走签名直传并跳过正文正则扫描；
3. **规则热更新与核心二进制同级灰度**：安全规则配置禁止一步推全网。先在单金丝雀 POP 启用 Log-Only 观测 CPU P99 增幅与匹配耗时分布，确认单核耗时增量 `< 0.2 ms` 后再按 1% → 10% → 50% → 100% 跨洲推进；
4. **独立于业务域名的紧急熔断开关**：WAF 控制面与紧急降级（Bypass / Log-Only）指令通道不能寄生在受同一套 WAF 规则保护的公网域名之下，否则一旦规则自锁引发全网 `502`，值班工程师连登录控制台点回滚按钮的入口都会一并锁死。

---

## 第 3 章 · 规则误杀错误预算与 Bot 防护的流量域隔离

如果说 ReDoS 是边缘安全层对自身算力的“剧烈自毁”，那么规则误杀（False Positive）与挑战策略错配则是对业务可用性的“慢性失血”。安全团队在面对外部扫描或突发爬虫时，往往习惯于追求更高的检出率（Recall），而低估了哪怕 0.5%–1.0% 的误杀率对高可用 SLO 与核心交易转化造成的冲击。

### 3.1 算例 3：百万 QPS 站点下，1% WAF 误杀多快耗尽月度错误预算

按 SRE 错误预算标准口径，一个 30 天自然月共有 `43,200 分钟`（`720 小时`）：
- 承诺月度 SLO `99.95%` 的核心接入层，全月允许的失败请求占比仅为 `0.05%`（折合全站完全不可用 `21.6 分钟`）；
- 承诺月度 SLO `99.99%` 的金融或核心认证网关，全月允许的失败请求占比更收窄至 `0.01%`（折合全站完全不可用 `4.32 分钟`）。

使用 `calc/11.py` 的 `model3_waf_false_positive_budget` 核算，在一个稳态流量为 `1,000,000 QPS` 的全球边缘站点上，若某条新切至 Block 模式的 WAF 规则对合法请求产生了 `fp%` 的误杀率，其每分钟误伤请求数为 $`10^6 \times \frac{\text{fp}}{100} \times 60`$，彻底烧干整月 100% 错误预算的时间为：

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

这组数字清晰划出了安全规则准入的量化红线：
- 对 `99.99%` SLO 服务而言，哪怕只有 `0.01%`（万分之一）的误杀率，持续运行 30 天也会单独吃掉整月 100% 的错误预算，根本没有留给网络抖动、证书轮换或源站发布的任何余量；
- 如果一条未经影子观测的托管规则带着 `1.0%` 误杀率全量上线，每分钟就有 `60 万` 次合法请求被边缘直接拦成 `403`，仅 `36.0 小时`（`99.99%` 站点仅 `7.2 小时`）整月错误预算即清零；
- 一旦误杀率达到 `5.0%`（例如误把某款主流移动操作系统新版 User-Agent 或新版 GraphQL 查询字段判成注入攻击），`99.95%` 站点撑不过 `7.2 小时`，`99.99%` 站点仅 `86.4 分钟` 就宣告当月违约。

更棘手的是，边缘 WAF 误杀在很多监控大盘上具有极强的“统计隐身性”：如果业务的可用性指标只统计 `HTTP 5xx` 占比而把 `HTTP 403` 归入“客户端错误”，那么即便 WAF 误杀了 5% 的正常下单请求，服务端 `5xx` 面板依然一片翠绿，只有业务成单率、客服投诉或端侧 RUM 指标（见 [EDGE-17](./17-global-rum-synthetic-observability.md)）会发出刺耳告警。因此核心接入层 SLO 的错误定义应将“WAF 规则引发的异常 `403/429` 增量”单独纳入异常监控并设置突变告警。

### 3.2 OWASP CRS 偏执等级、异常积分与三类防护机制选型

在开源与托管 WAF 领域，OWASP Core Rule Set（CRS）是最广泛采用的规则基线 [[11]](https://coreruleset.org/docs/)。为了在检出覆盖与误杀风险之间取得平衡，OWASP CRS 引入了两项核心设计：
- **偏执等级（Paranoia Level, PL1–PL4）**：PL1 为默认生产基线，覆盖高置信度 SQLi、XSS 与路径穿越，极少误杀；PL2 覆盖更多编码绕过，需要少量针对性排除；PL3 与 PL4 非常激进，会将许多正常标点符号、Base64 字符串、富文本 HTML 标签、Markdown 内容与复杂 GraphQL 查询打上高风险标签，直接开启极易引发大面积误杀 [[11]](https://coreruleset.org/docs/)。
- **异常积分模式（Anomaly Scoring）**：单条规则命中后不立刻粗暴阻断，而是按严重度（Critical = 5, Error = 4, Warning = 3, Notice = 2）累加本次请求的异常总分，只有当总分超过设定阈值（默认入向阈值 `5`）时才执行拦截。配合 Fastly Next-Gen WAF 等现代信号评分体系 [[21]](https://www.fastly.com/documentation/guides/next-gen-waf/)，运维人员能精细地对特定参数（例如只豁免 `/cms/article` 的 `body` 字段中的某条 XSS 子规则）做最小化例外，而不是整站关闭 SQLi 防护。

当攻击主角从载荷注入切换为自动化爬虫、抢购脚本与凭据填充时，仅靠正则特征几乎无效，因为高级 Bot 发出的请求在语法上完全合法。边缘平台因此演化出三类截然不同的防护机制，它们的误杀边界与适用流量域决不能混为一谈：

![三类边缘 WAF 与 Bot 防护机制的误杀特征、算力成本与 API 兼容性对照](assets/11-edge-waf-bot-ddos-mitigation/fig-06.svg)

1. **托管正则 WAF 与 OWASP CRS（Cloudflare WAF [[13]](https://developers.cloudflare.com/waf/) / AWS WAF [[19]](https://docs.aws.amazon.com/waf/latest/developerguide/waf-chapter.html) / Fastly Next-Gen WAF [[21]](https://www.fastly.com/documentation/guides/next-gen-waf/)）**：强项在于拦截协议畸形、已知 CVE 利用载荷与经典注入攻击。安全发布铁律是先进入 Log-Only（Cloudflare）或 Count Mode（AWS WAF）影子观测满 7 天，覆盖完整业务周期（含大促、定时报表与移动端发版），确认合法误报清理完毕后再渐进切 Block。
2. **浏览器环境挑战与无感 Turnstile**：早期全网滥用的交互式图形 CAPTCHA（“找出所有红绿灯”）会显著拖累真实用户的登录与注册转化，且在移动弱网下极易加载失败。现代边缘防护倾向于使用隐私友好且无感执行的浏览器信号挑战（如 Cloudflare Turnstile [[15]](https://developers.cloudflare.com/turnstile/)），在后台通过轻量级工作量证明与浏览器运行时完整性检测签发一次性令牌，绝大多数人类用户无感知放行。但它有一条不可逾越的硬边界：只能部署在面向浏览器的 HTML 表单与页面入口，绝不可覆盖原生移动 App API、CLI 客户端、定时任务接口和第三方支付/物流回调 Webhook。非浏览器客户端不会执行 JavaScript 挑战脚本，任何误套用的全站挑战开关都会在数秒内造成 API 100% 断流。
3. **行为指纹、Verified Bots 白名单与确定性 API 鉴权**：面对 API 流量与高仿真无头浏览器，Bot Management 综合评估 TLS 握手指纹（JA3/JA4）、HTTP/2 `SETTINGS` 帧序、IP/ASN 历史声誉以及鼠标/请求节律生成 Bot Score [[17]](https://developers.cloudflare.com/bots/)。上线这类概率模型时有两项必备约束：第一，显式启用并定期核验 Verified Bots 白名单（确保 Googlebot、Bingbot、社交媒体预览抓取器与己方拨测探针不受低分拦截，防止 SEO 收录大幅下跌与监控失明）；第二，所有面向外部集成商和移动端的 API 路径应以确定性凭证（HMAC 签名、短期 OAuth Token、mTLS 证书或客户端完整性证明如 App Attest / Play Integrity）为主防线，当机器学习评分模型出现漂移或误判时能立即平滑降级至确定性限流。

---

## 第 4 章 · DDoS 清洗容量陷阱、分布式限速漏放与源站防绕过

当对抗升级为数十 Gbps 至十余 Tbps 的混合洪峰，或者攻击者花钱租用分布在全球几十个城市的合法住宅代理池（Residential Proxies）发起慢速分布式撞库时，边缘防线会遭遇三类最容易被架构图掩盖的系统性盲区：总量错觉下的局部热点过载、异步本地限速的跨 POP 放大漏放，以及源站公网 IP 泄露引发的绕过打击。

### 4.1 算例 4：中心清洗中心 vs Anycast 边缘均衡与区域热点打穿

在边缘云普及之前，企业抵御大流量 DDoS 的标准架构是“按需 BGP 引流至中心清洗中心（Scrubbing Center）”：日常业务直连源站机房，当监测到链路拥塞时，通过 BGP 宣告把目标 `/24` 网段引流至云端或运营商的少数几座大型清洗中心，洗净后再经 GRE 隧道或专线回注源站。这种架构不仅有分钟级切换窗口与回绕 RTT 恶化问题，还会迅速撞上中心化清洗池的总带宽天花板。

现代 Always-On Anycast 边缘（如 Cloudflare DDoS Protection [[16]](https://developers.cloudflare.com/ddos-protection/) 与 AWS Shield + CloudFront [[20]](https://docs.aws.amazon.com/waf/latest/developerguide/shield-chapter.html)）在全球数百个 POP 同时广播相同的 Anycast 前缀，利用互联网原生 BGP 最短路径把来自全球的攻击包就近吸入最近的边缘节点，在网卡和 XDP 层完成无状态清洗。然而，Anycast 并非天然免疫局部过载。

运行 `calc/11.py` 的 `model4_anycast_vs_central_scrubbing`，模拟一场 `12.0 Tbps` 的 L3/L4+L7 混合洪峰在三种拓扑下的负载余量：
- **场景 A（中心清洗中心）**：2 座中心，每座 `4.0 Tbps`，总可用容量 `8.0 Tbps` → 面对 `12.0 Tbps` 洪峰利用率高达 `150.0%`，直接溢出丢弃 `4.0 Tbps`，全站链路拥塞瘫痪；
- **场景 B（Anycast 边缘均衡吸收）**：200 个全球 POP，假设单 POP 平均清洗能力 `150 Gbps`，全网总名义容量达 `30.0 Tbps` → 若攻击流量在全球均匀分布，全网平均利用率仅 `40.0%`，零溢出，源站纹丝不动；
- **场景 C（Anycast 单热点区集中）**：现实中的僵尸网络往往集中在特定洲际区域（例如受控设备或租用云节点扎堆在单一洲或少数运营商）。假设 `12.0 Tbps` 中有 `40%`（`4.8 Tbps`）集中压向同一地理区域内的 `20` 个 POP（该区域总容量仅 `20 × 150 Gbps = 3.0 Tbps`）→ 尽管全网其他 180 个 POP 还空着 `19.8 Tbps` 余量，该热点区利用率瞬间跃升至 `160.0%`，局部溢出 `1.8 Tbps`，导致整个区域内的正常用户同步大面积丢包。

| 防护架构场景 | 入向攻击流量（Tbps） | 可用清洗容量（Tbps） | 容量利用率（%） | 溢出丢弃量（Tbps） |
|---|---:|---:|---:|---:|
| 中心清洗中心（2 座 × 4 Tbps） | 12.00 | 8.00 | 150.00% | 4.00 |
| Anycast 边缘均衡吸收（200 POP × 150 Gbps） | 12.00 | 30.00 | 40.00% | 0.00 |
| Anycast 单热点区集中（40% 流量落 20 POP） | 4.80 | 3.00 | 160.00% | 1.80 |

![12 Tbps 洪峰下 Anycast 均衡吸收余量充裕，但区域热点集中仍会打穿局部 POP](assets/11-edge-waf-bot-ddos-mitigation/fig-07.svg)

算例 4 打破了“全球总量够大就高枕无忧”的幻想。要化解 Anycast 局部热点过载，边缘流量工程需要两项配合（呼应 [EDGE-01](./01-anycast-bgp-edge-ingress.md) 与 [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md)）：
1. **单 POP 级容量水位监控与自动 BGP 泄洪**：监控大盘绝不能只看全球总带宽利用率，而要按城市/区域 POP 集群设置入向网卡 `> 70%` 告警；当某一边缘小 POP 面临带宽饱和时，通过 BGP AS-Path Prepending、局部撤回前缀或携带运营商流量工程社区属性（BGP Communities），把过载子网的流量主动导流至邻近拥有数 Tbps 冗余的超大型枢纽 POP 消化；
2. **多 CDN 逃生平面与分级丢弃**：对承接超大规模业务或对单区域连续性有极端要求的核心服务，结合多 CDN 调度（见 [EDGE-03](./03-multi-cdn-orchestration.md)）作为清洗能力溢出时的跨厂商泄洪阀，并在单 POP 内部按“先 XDP 丢畸形/反射包 → 再断异常 HTTP/2 Reset 连接 → 最后按优先级保护核心交易 API”的顺序实施优雅降级。

### 4.2 算例 5：跨 POP 异步限速与固定窗口边界带来的 40 倍漏放

与动辄数 Tbps 的暴力洪水不同，针对 `/api/v1/login`、短信验证码 `/api/v1/sms/send`、抢券与搜索接口的 L7 精准打击往往流量不大，却能靠消耗昂贵的 bcrypt/Argon2 密码哈希或数据库行锁把源站迅速拖死。

边缘限流（如 Cloudflare Rate Limiting Rules [[14]](https://developers.cloudflare.com/waf/rate-limiting-rules/) 与 AWS WAF Rate-Based Rules [[19]](https://docs.aws.amazon.com/waf/latest/developerguide/waf-chapter.html)）的根本挑战在于跨洲分布式状态同步（参见 [EDGE-10](./10-edge-state-kv-consistency.md)）：受限于 `80–230 ms` 的跨洲光速 RTT，边缘节点不可能为每一条请求都去同步加锁一个全球中心计数器。为了保持毫秒级延迟，许多默认或自建边缘限流实现退而求其次，采用“各 POP 内存本地独立计数 + 异步周期同步”，甚至采用最简单的固定时间窗口（Fixed Window，例如每自然秒清零一次计数器）。

运行 `calc/11.py` 的 `model5_distributed_ratelimit_leakage` 核算这一妥协在分布式住宅代理攻击下的真实漏洞。假设业务要求对同一个目标登录账号（或同一 API Key）实施全局上限 `100 req/s`，而攻击者利用分布在 `M ∈ {1, 5, 10, 20, 50}` 个不同城市 POP 的代理节点同时发包：
- **本地独立未同步漏放**：在跨 POP 汇总同步尚未完成的首个周期内，每个活跃 POP 均按完整阈值 `100 req/s` 放行，单窗口全局放行量直接膨胀为 `M × 100 req/s`；
- **固定窗口跨秒边界双倍突刺**：若计数器按整秒边界重置，攻击者只需在第 `0.95 s` 打满 `100` 次、紧接着在第 `1.05 s` 再次打满 `100` 次，就能在 `100 ms` 瞬时脉冲内（对应跨边界 1 秒滑动窗口内）拿到 `2.0×` 额度，叠加多 POP 效应后峰值漏放高达 `2 × M × 100 req/s`；
- **预分片配额 + 滑动窗口（200 ms 高频增量校准）**：改为按 POP 活跃权重动态下发局部令牌租约（Local Quota Reservation），单 POP 未申请到新租约时不得擅自放行完整全局上限，并用近似滑动窗口（Sliding Window Log / 加权双窗计数）消除跨秒边界脉冲。需要留意一个分布式边界：当全局限额较低而活跃 POP 达 50 个（单 POP 均摊仅 `2 req/s`，每 `200 ms` 步长不足 `1` 个令牌）时，静态给每个 POP 预留本地桶仍会放大漏放；要将全局峰值稳定压在算例所示的 `1.25×`（`125 req/s`）以内，应采用近零默认本地配额按需申请短租约，或将热点账号/Token 锚定至分片单线程 Actor（以少量首包延迟换取全局精确限流）。

| 攻击跨越的 POP 数量 | 异步独立本地单窗放行（req/s） | 异步固定窗口跨边界峰值（req/s） | 预分片 + 滑动窗口（req/s） | 固定窗口漏放倍率 |
|---:|---:|---:|---:|---:|
| 1 | 100.0 | 200.0 | 125.0 | 2.0× |
| 5 | 500.0 | 1,000.0 | 125.0 | 10.0× |
| 10 | 1,000.0 | 2,000.0 | 125.0 | 20.0× |
| 20 | 2,000.0 | 4,000.0 | 125.0 | 40.0× |
| 50 | 5,000.0 | 10,000.0 | 125.0 | 100.0× |

![20 POP 分布式攻击下异步固定窗口限流漏放达 40 倍，预分片滑动窗口稳在 1.25 倍](assets/11-edge-waf-bot-ddos-mitigation/fig-08.svg)

表中的数字解释了许多线上“明明配了边缘限速，源站认证库还是被打挂”的悬案：住宅代理池轻松覆盖 `20` 至 `50` 个全球城市，异步固定窗口把原本 `100 req/s` 的保护阀瞬间放宽到了 `4,000–10,000 req/s`（`40×–100×`）。因此工程上有两条硬配置：
1. **分清限流维度与同步级别**：对面向单一 IP 的粗粒度防刷，本地单 POP 滑动窗口已经足够（单个 IP 通常经 Anycast 路由到同一个 POP）；但对面向账号 ID、手机号、优惠券码或 API Token 这类可被全球代理池并发冲击的核心写接口，应启用具备全局热点聚合或预分片租约的分布式限流（或者直接把该实体的计数锚定到分片单线程 Actor，见 [EDGE-10](./10-edge-state-kv-consistency.md)）；
2. **源站入口永远保留最后一道硬令牌桶**：边缘限流负责削掉 95% 以上的噪声，但源站网关侧仍需维护基于自身真实并发承受能力的本地限流与自适应过载保护，确保即便边缘跨 POP 漏放 2–5 倍，源站数据库依然稳守存活线。

### 4.3 源站防绕过：清洗体系最常被遗漏的致命后门

花重金买齐 Anycast DDoS 清洗、企业级 WAF 与 Bot 防护之后，最令人扼腕的失效方式是“攻击流量压根没经过边缘”。公网扫描器只需检索以下任意一条公开痕迹，就能还原出未迁移过的源站真实公网 IP：
- 历史 DNS A/AAAA 解析快照（接入 CDN 之前的解析记录）；
- 证书透明度日志（Certificate Transparency Logs）里泄露的同域子域名（如 `direct.example.com`、`mail.example.com` 或未过边缘的测试域名）；
- 业务自身发出的外呼请求（如用户提交头像 URL 触发源站 SSRF 抓取，或邮件服务器 SPF 记录里的出站 IP）。

只要源站防火墙仍对 `0.0.0.0/0` 开放 `80/443`，攻击者直接用 `Host: shop.example.com` 向源站 IP 发起 L4 SYN Flood 或 L7 打击，整套边缘防线就会瞬间沦为摆设。彻底封死绕过后门需要三步闭环：
1. **源站安全组/ACL 仅放行边缘回源 CIDR 段**（若通过云厂商托管前缀列表如 AWS Managed Prefix List 自动同步边缘 IP 变动，避免人工漏更新导致回源断流）；
2. **回源链路强制双向 TLS（Authenticated Origin Pulls / mTLS）**：即便攻击者租用了同一家云边缘厂商的其它账号把流量指向你的源站 IP，由于无法提供绑定你专属租户的客户端证书（或边缘注入的轮换共享密钥），源站在 TLS 握手阶段即可直接拒绝；
3. **更换已暴露的旧源站公网 IP（或走私网隧道回源）**：若老源站 IP 早已记入公网历史库，在开启 ACL 白名单的同时对新接入服务优先采用专用回源隧道（如 Cloudflare Tunnel / AWS PrivateLink / 专线直连），让源站彻底不持有公网入向 IP。

---

## 第 5 章 · 生产配置模板、CI 门禁代码与复合事故推演

理论与算例只有落进配置文件、CI 流水线和故障演练里才具备防御力。下面给出两份可直接落地的生产级参考实现，随后结合全章算例复盘一起高发的复合次生故障。

### 5.1 生产配置：源站前哨 NGINX 抗 HTTP/2 Rapid Reset、路径拆轨限速与 mTLS 回源锁死

本配置面向部署在公网边缘之后的源站前哨网关（Origin Gateway / Origin Shield；若用于直接面向公网用户的自建边缘，需移除下文的 `ssl_verify_client on` 并按实际 L4 代理拓扑调整 `set_real_ip_from`），要求使用已合入 CVE-2023-44487 补丁的 NGINX `>= 1.25.3` 主线或 `1.26.0+` 稳定版（若使用发行版回移补丁的 `1.24.x`/`1.22.x` 维护分支，需将 `http2 on;` 改回 `listen 443 ssl http2;`），且 `edge-origin-pull-ca.pem` 应为租户专属私有 CA 而非云厂商多租户共享默认 CA，集中体现四项关键防御：① HTTP/2 并发流与长连接总请求数护栏；② 仅信任边缘回源网段提取真实客户端 IP（防客户端伪造 `X-Forwarded-For` 绕过限速）；③ 源站侧强制校验边缘回源 mTLS 证书封死直连绕过；④ 第三方 Webhook 与核心登录写接口独立限速且彻底隔绝浏览器 JS 挑战。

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

配置中有三处容易忽略的细节值得注意：第一，`real_ip_recursive on` 配合受控的 `set_real_ip_from` 可以防止攻击者在请求头里自己伪造 `X-Forwarded-For: 1.2.3.4` 每次换假 IP 绕过 `limit_req_zone`；第二，NGINX 官方约定 `limit_req` 遇到空字符串 Key 时静默不计费，因此 `/api/v1/login` 除由可信边缘剥离客户端伪造的 `X-Login-Account-Hash` 并重新计算注入外，还显式拒绝空头请求，确保 `edge_login_acct` 不会被静默绕过；第三，两处 HTTPS 上游转发均开启了 `proxy_ssl_verify on` 与受信任 CA 证书校验（NGINX 默认关闭上游证书验证）。

### 5.2 CI 门禁代码：启发式 ReDoS 预检 + 核验 7 天 Log-Only 影子误杀率

在把任何自定义 WAF 正则规则合并入生产 GitOps 仓库前，CI 流水线可运行以下纯标准库 Python 预检脚本。需要明确说明工程边界：基于正则字符串的启发式扫描无法完备证明线性复杂度（例如 `((a+))+`、`(a|aa)+$` 等隐蔽回溯结构仍可能漏检）；真正的线性时间保障来自于**运行时锁定 RE2 / Rust `regex` 线性引擎并在 CI 中执行真实 `re2.compile(pat)` 编译验证**（若历史运行时仍为 PCRE，则需叠加 `regexploit`/`recheck` 自动机 ReDoS 分析器与最坏输入压测）。下列脚本承担第一道低成本启发式预检，并强制校验 7 天影子观测窗口、最小样本量与合法误杀率红线（`<= 0.01%`）：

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

### 5.3 【示意】算例推演：分布式住宅代理撞库叠加全站误开 JS 挑战的双重次生事故

把本章算例 3 与算例 5 的机理拼接起来，复盘一次在电商与社交平台大促期间高度典型、且几乎每一步都出自“本意想救火却越救越糟”的工程算例（本节为基于前文模型构造的示意场景，不指向特定真实机构）：

- **20:00（攻击发起，异步限速 40 倍漏放）**：某跨境零售站点月度 SLO 为 `99.95%`（错误预算 `21.6 分钟`），峰值总流量 `1,000,000 QPS`。攻击者租用覆盖全球 `20` 个城市 POP 的住宅代理池，对 `/api/v1/login` 发动凭据填充。研发团队早先在边缘配置了单 Key `100 req/s` 的限流规则，误以为已足够兜底；但底层使用的是单 POP 本地异步固定窗口，攻击者跨 20 POP 贴着整秒边界发包，按算例 5 瞬间打出 `4,000 req/s`（`40.0×` 漏放）。源站身份认证数据库的密码验证池 CPU 立刻被打至 100%，登录接口 P99 延迟从 `120 ms` 恶化至 `8.2 s`。
- **20:08（应急处置错切全站开关，引发次生全断）**：值班人员看到认证库告警急于止血，未按 Host/Path 拆分流量域，直接在主域名 `shop.example.com` 根节点一键打开了“全站强制浏览器 JS 挑战”。30 秒内住宅代理发出的无头脚本撞库量确实跌去九成，认证库 CPU 回落；但几乎同一时刻，iOS/Android 原生 App 的所有 `/api/*` 订单与加购请求、以及外部支付网关发往 `/webhooks/payment` 的异步扣款成功回调，因无法执行 HTML/JS 挑战页而集体收到 `403` 挑战响应。按算例 3 估算，此时相当于核心业务误杀率瞬间超过 `40%`，即便只持续短短 `10 分钟`，消耗掉的错误预算就相当于全站完全中断 `4 分钟` 以上，且外部支付回调大批失败引发订单状态长时间停留在“待支付”，带来比撞库本身大十倍的客诉与对账修复工单。
- **20:18–20:35（正确拆轨止血与长期加固）**：值班经理立刻关闭根域名全局挑战，执行三路精准止血：① 仅针对浏览器的 `/login` 与 `/register` HTML 表单路径启用无感 Turnstile 挑战；② 将 `/webhooks/payment` 独立到专属子域名 `hooks.example.com` 并配置 HMAC 签名校验 + 支付方出口 IP 白名单，与所有 Bot 挑战策略永久隔离；③ 对 `/api/v1/login` 启用预分片滑动窗口限流（按账号哈希 + IP `/24` 网段双键计数，将漏放倍率从 `40×` 压回 `1.25×`），同时确认源站入口 NGINX 保留了 `edge_login_acct` 独立硬令牌桶，防止任何边缘同步滞后再次击穿数据库。

![边缘 WAF、Bot 防护与 DDoS 清洗上线前六项架构门禁](assets/11-edge-waf-bot-ddos-mitigation/fig-09.svg)

---

## 第 6 章 · 边缘 WAF、Bot 与 DDoS 清洗生产排障与变更 Runbook

值班排查边缘安全层故障时，最忌讳在未分清根因前盲目全局关闭整个 WAF（会立刻暴露源站）或盲目开启全站挑战（会瞬间打断 API 与 Webhook）。下面 12 项清单按“协议流控 → 正则自锁 → 误杀定位 → 限速与回源防绕过 → 应急降级”排序，逐项可验证、可留痕。

- [ ] **#1 核验边缘与源站代理的 HTTP/2 Rapid Reset（CVE-2023-44487）补丁版本与流控基线**：确认自建边缘或源站前哨 NGINX/Envoy 已合入 CVE-2023-44487 安全补丁，且显式收紧 `http2_max_concurrent_streams`、`keepalive_requests` 与 `reset_timedout_connection`，不存在无限制默认值。
  ```bash
  nginx -v 2>&1 && sudo nginx -T 2>&1 | grep -En 'http2_max_concurrent_streams|keepalive_requests|reset_timedout_connection'
  ```
- [ ] **#2 区分 HTTP/2 Rapid Reset 协议打击与普通 L7 应用洪峰**：当边缘代理 CPU 冲顶但源站 QPS 与 2xx 吞吐反而偏低时，立即采集 Envoy 的 HTTP/2 Codec 统计（`http2.rx_reset`、`http2.tx_reset`、`http2.goaway_sent`、`http2.streams_active`）及 HCM 早重置计数 `downstream_rq_too_many_premature_resets` 增速，快速判定是否遭遇单连接流取消放大攻击。
  ```bash
  # 若边缘/前哨使用 Envoy，按 filter 读取本地 admin 端口 HTTP/2 流重置与早重置熔断计数器
  curl -fsS 'http://127.0.0.1:9901/stats?filter=(http2\.(rx_reset|tx_reset|goaway_sent|streams_active|inbound_empty_frames_flood)|downstream_rq_too_many_premature_resets)'
  ```
- [ ] **#3 强制所有自定义 WAF 正则通过 CI 线性复杂度门禁并锁定无回溯引擎**：确认边缘 WAF 引擎运行在 Google RE2 / Rust `regex` 等线性时间自动机之上；每次新增或微调规则前运行 `waf_ci_gate.py` 启发式预检并结合真实 `re2.compile()` 校验，彻底堵死 2019-07-02 式全球 ReDoS 自锁。
- [ ] **#4 所有托管规则大版本升级、OWASP CRS 偏执度上调与新拦截规则先跑满 7 天影子模式**：在 Cloudflare Log-Only 或 AWS WAF Count Mode 下覆盖周中与周末峰值流量，抽样复核富文本、GraphQL、JWT Cookie 与移动端 UA 命中日志，确认合法误杀率 `< 0.01%` 后再按 1% → 10% → 100% 金丝雀切换拦截（并牢记 2019-07-02 教训：影子模式同样先单 POP 灰度再扩全网）。
- [ ] **#5 用 POSIX `awk` 一键聚合过去 1 小时 `403` 拦截的 Top 规则 ID 与受影响路径，精准止血误杀**：接到误杀反馈时先按时间窗过滤并定位单条肇事规则 ID 与具体 URI，对特定参数做精准豁免或仅将该条规则切回 Log-Only，绝不粗暴关闭全站 WAF。
  ```bash
  # 假设第 1 列为 Unix 秒级时间戳，第 4 列为 status，第 7 列为 uri，第 9 列为 waf_rule_id（仅统计过去 1 小时）
  SINCE=$(( $(date +%s) - 3600 ))
  LC_ALL=C awk -F'\t' -v since="$SINCE" '$1 + 0 >= since && $4 == "403" && $9 != "-" && $9 != "" { k = $9 " " $7; c[k]++ } END { for (k in c) printf "%8d  %s\n", c[k], k }' /var/log/edge/waf.tsv | sort -rn | head -n 20
  ```
- [ ] **#6 自动化探测原生 App API 与第三方支付 Webhook 是否被浏览器挑战误伤**：通过无 JavaScript 执行能力的 `curl` 以真实 `POST` + JSON 请求体定期探活独立回调域名与核心 API，校验响应头中不存在 `cf-mitigated: challenge` 等边缘挑战标记且不返回挑战 HTML 页面。
  ```bash
  curl -sS -X POST -H 'Content-Type: application/json' -d '{}' -D - -o /dev/null -A "PaymentWebhookProbe/1.0" https://hooks.example.com/webhooks/payment | grep -iE '^(HTTP/|cf-mitigated:|x-waf-action:|content-type:)'
  ```
- [ ] **#7 核查 Verified Bots 白名单与己方合成拨测放行状态**：每次收紧 Bot Score 拦截阈值前后，校验 Googlebot、Bingbot 及全球合成监控探针的 2xx 成功率与抓取频次，避免误封引发搜索引擎收录大跌或监控失明。
- [ ] **#8 对高危认证与短信写接口部署“边缘预分片滑动窗口 + 源站硬令牌桶”双层限速**：核查 `/api/v1/login`、`/api/v1/sms/send` 等接口不能只靠单 POP 异步固定窗口限速，既要在边缘启用按账号哈希与 `/24` 网段的全局聚合/预分片限速，也要在源站入口配置独立硬并发上限。
- [ ] **#9 定期从非白名单外部主机渗透测试源站公网 IP 防绕过**：直接向源站真实 IP 发起携带业务 `Host` 头的 HTTPS 探针，验证是否被安全组 ACL 丢弃（连接超时/拒绝，`curl` 非 0 退出）或因缺少回源 mTLS 客户端证书被拒（Envoy/HAProxy 在 TLS 握手阶段中止，而 NGINX `ssl_verify_client on` 会完成握手并返回 HTTP `400` / 内部码 `496` `No required SSL certificate was sent`）；若返回任何 `2xx/3xx/401/403/404` 业务响应则立即按 P0 漏洞修复。
  ```bash
  # 使用 RFC 5737 示例 IP 演示，执行时替换为实际源站公网 IP；预期超时失败或返回 NGINX mTLS 400 (496)
  curl -skS --max-time 5 --resolve shop.example.com:443:203.0.113.10 -D - -o /dev/null -w "http=%{http_code}\n" https://shop.example.com/healthz || echo "BLOCKED_AT_TCP_OR_TLS_AS_EXPECTED"
  ```
- [ ] **#10 监控 Anycast 区域 POP 局部带宽水位并按季度演练 BGP 热点泄洪**：除全球清洗总量面板外，单独设置单城市/区域 POP 集群入向利用率 `> 70%` 告警；在季度演练中核实 BGP 社区属性或 AS-Path Prepending 能否将热点过载流量平滑分流至邻近大枢纽 POP。
- [ ] **#11 校验大文件上传与媒体流路由已设置正文扫描字节上限**：确认对象存储直传、视频上传与长连接流式接口在 WAF 策略中限定了同步正文检查上限（`8–16 KiB`）或走签名直传豁免，防止合法大载荷撑爆边缘内存与 CPU。
- [ ] **#12 演练独立控制面的“1 分钟 WAF 规则紧急降级与回滚”**：确认值班手册包含不依赖完整 CI/CD 构建的单规则转 Log-Only 与全局版本回退指令，且执行该操作的控制面 API 与被保护的业务域名完全解耦，保证即便坏规则锁死全站也能在 1 分钟内止血。

---

## 本章小结

把 WAF、Bot 防护与 DDoS 清洗推到全球边缘，从来不是给源站加一层零代价的“免费盾牌”，而是在每一条生产请求的同步热路径上部署了一套高危分布式计算引擎。从协议层到架构层，四个刚性规律决定了防线能否在实战中既拦住敌人又不伤及自己：第一，CVE-2023-44487 揭示了仅靠 `MAX_CONCURRENT_STREAMS` 拦不住 HTTP/2 Rapid Reset 的 `30.0×` CPU 不对称放大，协议状态机层需要按 `RST_STREAM` 速率与单周期新流预算及时 `GOAWAY` 断连；第二，2019-07-02 全球 `27 minutes` 的 `502` 中断复盘用惨痛代价证明回溯正则的 $`O(2^n)`$ 悬崖随时会反噬全网，只有强制线性自动机（RE2 / Rust `regex`）+ 扫描体上限 + 金丝雀发布才能根除 ReDoS 自锁；第三，高可用站点的月度错误预算容不下拍脑袋的拦截规则，`1.0%` 误杀即可在 `36 小时` 内烧光 `99.95%` 预算，7 天 Log-Only/Count 影子验证与“浏览器无感挑战 vs API/Webhook 确定性鉴权”拆轨是守住 SLO 的硬前提；第四，面对区域热点 DDoS、跨 20 POP 住宅代理池的 `40×` 异步固定窗口漏放以及源站公网 IP 泄露，唯有将 Anycast 局部 BGP 泄洪、预分片滑动窗口叠加源站兜底令牌桶以及源站 CIDR + mTLS 回源锁死连成闭环，边缘安全层才算真正站稳脚跟。下一章 [EDGE-12](./12-streaming-media-edge-delivery.md) 将转向全球边缘流量中带宽占比最大、对卡顿与切片缓存最敏感的场景——拆解 HLS/DASH 点播与低延迟直播在边缘的分片调度、预取与抗抖动工程。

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
