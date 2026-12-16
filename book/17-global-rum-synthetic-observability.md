# EDGE-17｜边缘可观测与经济性｜全球 RUM 与合成拨测体系：真机埋点偏差、地区样本加权、TTFB/LCP 归因与假绿盲区

> **一句话**：面向全球亿级用户的边缘网络里，最危险的故障不是监控告警响个不停，而是“机房大盘一片全绿、客服电话却被打爆”的假绿盲区；拆穿假绿的唯一途径，是把页面内 JS RUM、浏览器带外 Network Error Logging（NEL）、住宅末梢与机房双轨合成拨测、以及带 `Server-Timing` 和 RFC 9211 `Cache-Status` 的边缘实时日志四维互证，用“国家 × 重点 ASN × POP”切片加权告警替代全球均值，并以分层加权叠加错误 100% 尾部采样守住统计精度与上报成本平衡。
>
> 🎯 **这篇文档解决什么问题**：定量拆解全球边缘可观测体系的五类核心工程盲区：1）页面内 JS RUM 幸存者偏差——当 `80%` 失败死在 DNS/TCP/TLS 或白屏前时，真实 `5% / 10% / 20%` 中断在 JS RUM 里仅报出 `1.04% / 2.17% / 4.76%`（低估 `4.2×–4.8×`，全档位 `4.2×–5.0×`），须靠带外 W3C NEL 与边缘日志补盲；2）全球混合均值稀释单地区瘫痪——占全球 `3%` 流量的国家遭遇 `15%` 严重中断时，全球表观可用性仍达 `99.531%`（混合错误率仅 `0.469%`）；3）Core Web Vitals LCP 四段归因——同样 `3.25–3.60 s` 慢首屏，边缘穿透站点 TTFB 占 `60.0%`（`1,950 ms`），前端阻塞站点加载与渲染延迟占 `73.6%`（`2,650 ms`），须借 `Timing-Allow-Origin`、`Server-Timing` 与 RFC 9211 `Cache-Status` 精准定责；4）机房拨测假绿鸿沟——骨干专线 TTFB P75（`65 ms`）较住宅探针（`240 ms`、`3.7×`）、成熟市场 4G/5G RUM（`520 ms`、`8.0×`）与新兴弱网 RUM（`1,380 ms`、`21.2×`）严重失真；5）采样精度与成本——`10 万 PV/h` 切片统一 `0.1%` 采样时 `1%` 错误率 95% CI 半宽达 `±1.95%`（`5%` 故障达 `±4.27%`），地区分层加权叠加错误/慢页 `100%` 尾部采样可将误差压至 `±0.20%` 并省九成流量。
>
> 使用方式：第 1 章剖析 JS RUM 幸存者偏差（W3C NEL + `Report-To`）与“国家 × ASN × POP”切片告警；第 2 章以 Core Web Vitals（LCP/INP/CLS）及辅助诊断指标 TTFB 贯通端边源毫秒级归因；第 3 章厘清机房拨测、住宅探针、真机 RUM 与 CrUX 分工并量化地区分层加权采样；第 4 章提供 JS `sendBeacon` 采集、NGINX 头部模板、Python 结果分层异常检测器及单国假绿推演；第 5 章给出 12 项验收与排障 Runbook。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- JS RUM 盲区高达八成，必须由带外 W3C NEL（`Report-To`）与边缘日志互证：Google SRE Book 第 6 章强调黑盒与白盒监控结合 [[22]](https://sre.google/sre-book/monitoring-distributed-systems/)。按算例 1，`80%` 失败死在脚本加载前，令真实 `20%` 中断在 JS RUM 仅显 `4.76%`（低估 `4.20×`）。部署隔离域名的 W3C NEL [[12]](https://w3c.github.io/network-error-logging/) 与 Reporting API [[11]](https://developer.mozilla.org/en-US/docs/Web/API/Reporting_API)，联动边缘流日志（如 Fastly Streaming Logs [[21]](https://www.fastly.com/documentation/guides/integrations/streaming-logs/)），才能照亮冰山下盲区。
- 禁止以全球混合均值做 P0 告警，必须按“国家 × 重点 ASN × POP”切片独立判定：算例 2 证明占全球 `3%` 流量的国家遭遇 `15%` 严重中断时全球混合可用性仍有 `99.531%`。只有下沉至核心切片并配合结果分层置信下界与断崖保护，才能避免单国瘫痪漏报。
- LCP 四段拆解叠加三枚标准响应头实现端边源一跳定责：按 Web Vitals 标准（Core Web Vitals P75：LCP `<= 2.5 s`、2024 年 3 月取代 FID 的 INP `<= 200 ms`、CLS `<= 0.1`；辅助诊断指标 TTFB `<= 800 ms`）[[1]](https://web.dev/articles/vitals) [[2]](https://web.dev/articles/lcp) [[3]](https://web.dev/articles/ttfb) [[4]](https://web.dev/articles/inp)，`web.dev` 将 LCP 拆成四段 [[5]](https://web.dev/articles/optimize-lcp)。算例 3 显示同为 `3.3–3.6 s` 慢页，边缘穿透死在 TTFB（`60.0%`），前端阻塞死在加载与渲染延迟（`73.6%`）。打通 Navigation/Resource Timing [[6]](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceNavigationTiming) [[7]](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceResourceTiming) [[18]](https://w3c.github.io/navigation-timing/)、`Timing-Allow-Origin` [[9]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Timing-Allow-Origin)、`Server-Timing` [[8]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Server-Timing) [[13]](https://w3c.github.io/server-timing/) 与 RFC 9211 `Cache-Status` [[16]](https://datatracker.ietf.org/doc/html/rfc9211)，即可瞬间定责。
- 机房拨测、住宅探针、RUM 与 CrUX 各司其职，采样遵循“地区分层加权 + 异常 100% 尾部”：算例 4 揭示机房拨测（`65 ms`）与真机弱网（`520–1,380 ms`）间 `8.0×–21.2×` 假绿鸿沟；CrUX 属 28 天滞后滚动窗口 [[14]](https://developer.chrome.com/docs/crux/)、Lighthouse 属实验室审计 [[15]](https://developer.chrome.com/docs/lighthouse/overview/)。算例 5 表明 `0.1%` 均匀采样误差高达 `±1.95%`（`5%` 故障下 `±4.27%`），须按超大型主区 `1%–2%`、中型核心 `5%–10%`、中小国家 `25%–100%` 叠加错误/慢页 `100%` 尾部采样，并经 `navigator.sendBeacon()` 离页异步上报 [[10]](https://developer.mozilla.org/en-US/docs/Web/API/Navigator/sendBeacon) [[17]](https://github.com/GoogleChrome/web-vitals) [[19]](https://docs.datadoghq.com/real_user_monitoring/) [[20]](https://developers.cloudflare.com/analytics/web-analytics/)。

本篇贯通全书四维主线：路由收敛靠 NEL 与切片告警照亮末梢黑洞；命中护源借 `Cache-Status` 与 `Server-Timing` 量化边缘穿透；端网体验用四段归因与 `sendBeacon` 终结跨端甩锅；经济韧性以 5 个算术模型平衡采样精度与上报成本，并衔接下一章 [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) 的边缘日志治理。

![全球边缘四维可观测闭环：真机 RUM、带外 NEL、合成拨测与边缘日志](assets/17-global-rum-synthetic-observability/fig-01.svg)

图 1 展示了消灭全球边缘假绿的四维遥测互证闭环；全文各章对应的问题与落地机制见下表：

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 为何用户打不开页面时 RUM 曲线反而一片绿灯、单国瘫痪为何全球不报警 | 幸存者偏差量化、带外 W3C NEL、国家×ASN×POP 加权切片 | Reporting API、NEL、边缘实时日志 |
| 第 2 章 | 同样 3.5 s 慢首屏到底怪 CDN 还是怪前端 JS、跨域静态资源为何计时全 0 | LCP 四段拆解、`Timing-Allow-Origin`、`Server-Timing`、`Cache-Status` | `web-vitals`、W3C Timing、RFC 9211 |
| 第 3 章 | 机房拨测为何总比真机快 8–20 倍、全球 0.1% 采样为何漏报中小国家故障 | 机房+住宅双轨拨测、CrUX/RUM 职责切分、分层加权+尾部 100% 采样 | Lighthouse、CrUX、Datadog/CF RUM |
| 第 4 章 | 离页零丢失 RUM、NEL/TAO 边缘头与地区加权检测器怎么写、假绿故障如何复盘 | JS `sendBeacon` 采集、NGINX 头部模板、Python 加权检测、假绿推演 | Browser API、NGINX、Python 标准库 |
| 第 5 章 | 边缘可观测体系上线前如何验证“真能报出 DNS 黑洞、不丢离页埋点、不漏小国” | 12 项 NEL、TAO、切片告警、采样与合成探针校验清单 | `curl`、DevTools、合成注入、NEL 演练 |

---

## 第 1 章 · 真机埋点幸存者偏差与全球大盘的假绿盲区

对于单数据中心内的传统后端微服务，Google SRE Book 第 6 章的“四大黄金信号（延迟、流量、错误、饱和度）”通常能由服务端监控直接捕获 [[22]](https://sre.google/sre-book/monitoring-distributed-systems/)。但业务走向跨数百个边缘 POP、数千家运营商 ASN 与亿级移动终端的全球边缘架构后，服务端视角会出现巨大盲区：运营商递归 DNS 污染、海缆中断后的 Anycast 黑洞（参见 [EDGE-01](./01-anycast-bgp-edge-ingress.md)）、中间盒丢弃 TLS 1.3（参见 [EDGE-04](./04-edge-tls-quic-http3.md)）或缺失中间证书导致旧终端握手失败时，请求压根没抵达边缘网关，服务端错误率仍是 `0.00%`。

### 1.1 算例 1：页面内 JS RUM 的幸存者偏差——为什么 80% 严重故障会隐身

许多团队在前端嵌入 RUM（Real User Monitoring）JS SDK 来补最后一公里视野，却常忽略页面内 JS RUM 的统计学陷阱——幸存者偏差（Survivorship Bias）。一条访问要被 JS RUM 记录并上报，必须依次闯过六关：DNS 解析、TCP/QUIC 建连、TLS 握手、主 HTML 返回 `200 OK`、RUM JS 脚本下载执行成功、以及离页信标抵达采集网关。但凡死在前五关，JS 毫无运行机会，活下来上报的恰恰全是“幸存者”。

设真实访问失败率为 $`f`$，死在脚本执行前的网络/白屏盲区比例为 $`b`$（典型 DNS/路由/TLS 事故中常达 $`b = 0.80`$，仅余 20% 属于页面加载后的异步 XHR/子资源报错）。成功访问占比 $`1 - f`$，JS RUM 可见失败仅剩 $`f(1 - b)`$，表观错误率 $`f_{\mathrm{rum}}`$ 被压缩为：

$$
f_{\mathrm{rum}} = \frac{f(1 - b)}{(1 - f) + f(1 - b)} = \frac{f(1 - b)}{1 - f \cdot b}
$$

用 `calc/17.py` 的 `model1_rum_survivorship_bias`（$`b = 0.80`$）核算不同故障烈度下真实与表观错误率的剧烈背离：

| 区域真实访问错误率 $`f`$ | 带外 NEL + 边缘日志真实观测 | 页面内 JS RUM 表观错误率 | JS RUM 相对真实故障低估倍率 |
|---:|---:|---:|---:|
| 1.00% | 1.00% | 0.20% | 4.96× |
| 2.00% | 2.00% | 0.41% | 4.92× |
| 5.00% | 5.00% | 1.04% | 4.80× |
| 10.00% | 10.00% | 2.17% | 4.60× |
| 20.00% | 20.00% | 4.76% | 4.20× |

![JS RUM 幸存者偏差：80% 失败死在脚本前，20% 真实故障仅报出 4.8%](assets/17-global-rum-synthetic-observability/fig-02.svg)

图 2 揭示的代价惊人：单国 `20%` 用户彻底白屏时，纯 JS RUM 错误率仅 `4.76%`，甚至碰不到 `5.0%` 告警线；`5%` 中度断网也只显 `1.04%`。此外还叠加两重失真：广告拦截器屏蔽商业或 `/analytics` 上报接口（Cloudflare Web Analytics 等无 Cookie 轻量信标可降低拦截率 [[20]](https://developers.cloudflare.com/analytics/web-analytics/)，仍救不了主文档白屏）；以及弱网用户 4 秒未打开即划走标签页，沿用 `window.onload`/`unload` 的旧 SDK 会丢失最痛苦的慢速受害者，令 LCP 曲线“越卡越好看”。

### 1.2 用 W3C NEL、Reporting API 与边缘实时日志补全冰山下的 80% 盲区

要彻底打破“脚本跑不起来就无法报错”的死循环，必须把故障感知下沉到浏览器网络栈原生层与边缘接入层，形成三轨互补：

第一轨是 W3C Network Error Logging（NEL）[[12]](https://w3c.github.io/network-error-logging/) 与 Reporting API [[11]](https://developer.mozilla.org/en-US/docs/Web/API/Reporting_API)。NEL 的设计极为精巧：当客户端此前成功访问过你的主域名 `www.example.com` 时，边缘网关随正常 HTTP 响应下发 `Report-To` 响应头（Reporting API v0 的 origin 级持久化端点组——务须特别注意，按 W3C NEL 与 Chromium 官方实现，NEL **必须**依赖 `Report-To` 持久化端点组才能在网络断开、文档未加载时路由报告，Reporting API v1 的文档级 `Reporting-Endpoints` 头仅服务于 CSP/COOP/COEP/Deprecation/Crash 等文档级报告而不支持 NEL，绝不可删除 `Report-To`）和 `NEL` 策略头，告知浏览器“在未来 `max_age` 秒（例如 `86400` 秒即 24 小时）内，凡是发往本域名及子域名的网络请求，若遇到失败则以 `failure_fraction: 1.0`（100%）概率、若成功则以 `success_fraction: 0.01`（1%）概率，由浏览器内核在后台异步打包发往指定的独立采集端点”。

这一机制的威力在于，哪怕第二天早上某国运营商发生 TCP 建连超时、TLS 证书链校验失败或边缘网关返回 `502`/`503` 空响应，页面 JS 一个字节都没下载到，Chromium 系浏览器（Chrome、Edge、Android WebView 等占据全球海量移动与桌面份额的内核）依然会在网络稍后恢复或通过备用路由，将包含精确错误码（如 `dns.name_not_resolved`、`tcp.timed_out`、`tls.cert.authority_invalid`、`http.error`）、目标边缘 POP IP、耗时 `elapsed_time` 与请求方法/状态的 JSON 报告带外送达。同时必须清楚 W3C NEL 的一项同 IP 隐私降级保护规则：当失败请求解析出的服务器 IP 与最初注册该 NEL 策略时的服务器 IP 不一致（例如遭遇 DNS 投毒指向未知 IP、或多 CDN/Anycast 切换导致终端命中了不同网段 IP）时，浏览器为防止跨网络探测隐私，会强制将报告降级为 `phase: "dns", type: "dns.address_changed"` 并清空 `status_code` 与 `elapsed_time`；在排障中，大规模突发的 `dns.address_changed` 恰恰是识别地区 DNS 劫持或路由飘移的强信号，只是不能指望它再附带后续 HTTP/TLS 明细。

部署 NEL 必须恪守三条生产纪律：
- 接收域名物理与基础设施硬隔离：NEL 报告的目标端点（如 `https://nel-ingest.example-telemetry.net/v1/nel`）必须使用与主站完全不同的根域名、不同的权威 DNS 托管商以及不同的 CDN/云厂商入口。如果图省事把接收端点挂在 `www.example.com/nel` 或同一家 CDN 上，一旦主站 DNS 或主 CDN 故障，NEL 报告本身也会同步撞墙丢失。
- 严格区分成功采样率与失败采样率：`failure_fraction` 建议设为 `1.0`（或高流量大区 `0.5–1.0`）以捕捉全量网络黑洞；而 `success_fraction` 千万不可设为 `1.0`，否则每一次静态图片与接口成功访问都会额外翻倍制造一条上报，迅速打爆 NEL 接收网关，生产环境通常将 `success_fraction` 设为 `0.005–0.01`（仅用于提供按地区/ASN 换算失败率的近似分母参考，或直接用 `0.0` 并由边缘日志提供成功分母）。
- 认清跨浏览器覆盖边界：截至 2026 年，W3C NEL 在 Chromium 生态支持最完善，但在 Safari/WebKit 与 Firefox 上覆盖度有限，因此绝不能只靠 NEL 单打独斗，必须用面向 iOS 原生 SDK 的网络层探针（记录底层 `NSURLSessionTaskMetrics` 错误）与第 3 章的住宅合成拨测补齐 Safari/iOS 生态视野。

第二轨是边缘实时流日志（如 Fastly Real-Time Streaming Logs [[21]](https://www.fastly.com/documentation/guides/integrations/streaming-logs/) 或各主流 CDN 的 Logpush/实时日志管道）。虽然边缘日志同样看不到“DNS 根本没解析到本 POP”的彻底失联，但凡请求抵达了边缘 TLS 终结层，无论是 `499` 客户端提前掐断、TLS 握手失败、边缘 WAF 误拦截（参见 [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md)）还是源站 `502`/`504` 超时，边缘日志都会在秒级全量吐出，并且附带精准的客户端 `ASN`、`country`、`POP` 与缓存状态。将边缘日志的“分地区流量同比突降检测”与 NEL 的“DNS/TCP/TLS 报错激增”联动起来——只要某国边缘入站 QPS 突降 15% 且 NEL 里 `dns.*` 或 `tcp.*` 同步飙升，即可在 2 分钟内铁板钉钉锁定为运营商末梢或路由层故障，彻底消除 JS RUM 幸存者偏差。

### 1.3 算例 2：单地区 15% 严重中断被全球混合大盘稀释的辛普森陷阱

即便团队把边缘日志、NEL 与 JS RUM 全部接齐，如果告警规则仍然停留在“全球混合错误率 `> 0.5%`”或“全球整体可用性 `< 99.5%`”的粗放时代，就会掉进第二道假绿陷阱——大盘稀释与辛普森悖论（Simpson's Paradox）。

全球业务的流量分布极度不均匀：往往北美、西欧或一两个本土大区就吃掉了 60%–75% 的总请求量，而东南亚、拉美、中东或欧洲单个非英语国家，哪怕拥有数百万活跃付费用户，在全球总 QPS 中占比也常常只有 `1%–5%`。设某平台正常地区的稳态基线错误率为 `0.02%`（即健康可用性高达 `99.98%`），此时某占全球流量份额为 $`w`$ 的单一国家或省级主运营商突发严重网络故障，该地区真实访问错误率飙升至 `15.0%`（接近每 6 次点击就有 1 次彻底失败，业务体验已经瘫痪）。全球混合大盘的表观错误率满足加权线性关系：

$$
e_{\mathrm{global}} = (1 - w) \cdot 0.02\% + w \cdot 15.0\%
$$

用 `calc/17.py` 的 `model2_regional_simpson_weighting` 精确计算不同流量占比下的全球表观指标：

| 故障地区占全球流量份额 $`w`$ | 该地区真实错误率 | 全球混合大盘表观错误率 | 全球混合表观可用性 | 常规 `99.5%` 全局告警表现 |
|---:|---:|---:|---:|---|
| 1.0%（中型单国/单一省网） | 15.00% | 0.170% | 99.830% | 完全沉默（假绿） |
| 3.0%（区域大国主运营商） | 15.00% | 0.469% | 99.531% | 完全沉默（假绿） |
| 5.0%（头部海外市场） | 15.00% | 0.769% | 99.231% | 勉强触发低级预警 |
| 15.0%（大洲级核心大区） | 15.00% | 2.267% | 97.733% | 触发全局 P0 告警 |

![单地区 15% 严重中断被全球大盘稀释：占 3% 流量时全球表观错误仅 0.47%](assets/17-global-rum-synthetic-observability/fig-03.svg)

图 3 直击要害：占全球 `3%` 流量的大型市场遭遇 `15%` 严重中断时，全球表观可用性仍挂在 `99.531%`，碰不到 `99.5%` 告警线；跨洋路由切歪令该国 TTFB 飙至 2,500 ms 时，全球混合 P75 甚至纹丝不动。更隐蔽的是“失联自愈假象”：慢网国家因 DNS 阻断流量归零后，全球混合 P75 反而瞬间“变快”200 ms。

根治规范有两条：1）下沉至“Top 30 核心国家 × Top 3–5 重点 ASN × 边缘 POP”三维切片（长尾归入各洲 `OTHER` 桶防高基数爆炸，详见 [EDGE-18](./18-edge-log-pipeline-sampling-cost.md)）；2）对每个核心切片独立核算错误率、P75 TTFB 与环比流量跌幅，采用威尔逊置信下界（Wilson Score Lower Bound）与最小样本门禁防小样本抖动，任一核心切片破线即绕过全球均值直接告警。

---

## 第 2 章 · Core Web Vitals（TTFB / LCP / INP）四段归因与端边源标头贯通

解决“能否发现故障”后，第二座大山是“发现变慢后 3 分钟内定责边缘、后端还是前端”。跨国团队最耗心力的扯皮往往是三方各自大盘全绿、真机 LCP P75 却躺在 `3.5 s` 红色区。

### 2.1 Core Web Vitals 统一体验标尺：LCP、INP、CLS 与 TTFB

行业通用标尺 Google Core Web Vitals [[1]](https://web.dev/articles/vitals) 按真实页面加载的 P75（而非易被离群值拉偏的均值）分移动端与桌面端评估：

| 指标 | 度量维度 | 良好（Good） | 需改进（Needs Improvement） | 较差（Poor） | 与边缘网络的核心关联 |
|---|---|---|---|---|---|
| LCP（最大内容绘制）[[2]](https://web.dev/articles/lcp) | 首屏加载感知速度 | `<= 2.5 s` | `2.5 s – 4.0 s` | `> 4.0 s` | 受 TTFB、主图/字体 CDN 吞吐、预加载与压缩影响 |
| INP（交互到下次绘制）[[4]](https://web.dev/articles/inp) | 全生命周期交互响应度 | `<= 200 ms` | `200 ms – 500 ms` | `> 500 ms` | 2024 年 3 月取代 FID；主受前端 JS 长任务影响，边缘脚本注入过重亦可恶化 |
| CLS（累计布局偏移）[[1]](https://web.dev/articles/vitals) | 视觉稳定性 | `<= 0.1` | `0.1 – 0.25` | `> 0.25` | 边缘插广告、未定尺寸图片或慢字体回退（FOUT）易诱发跳动 |
| TTFB（首字节时间）[[3]](https://web.dev/articles/ttfb) | 端到源站响应底座 | `<= 800 ms` | `800 ms – 1,800 ms` | `> 1,800 ms` | 重定向、DNS、TCP/QUIC、TLS、边缘命中与回源耗时的总和 |

INP 自 2024 年 3 月取代仅测首次点击延迟的 FID [[4]](https://web.dev/articles/inp)，覆盖整个生命周期所有交互的“输入延迟 + 回调处理 + 下一帧绘制”；在边缘 Worker（参见 [EDGE-09](./09-edge-compute-isolate-wasm.md)）中滥注入第三方同步脚本会同时拖垮 INP 与 LCP 渲染延迟。

### 2.2 算例 3：LCP 四段拆解归因——同样 3.5 s 慢首屏，根因天壤之别

Google `web.dev/articles/optimize-lcp` 的四段拆解法 [[5]](https://web.dev/articles/optimize-lcp) 借助浏览器原生 `PerformanceNavigationTiming` [[6]](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceNavigationTiming) [[18]](https://w3c.github.io/navigation-timing/) 与 `PerformanceResourceTiming` [[7]](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceResourceTiming)，将导航起点到最大首屏元素上屏的总耗时严格切为互不重叠、加总恒等于总 LCP 的四段：

1. TTFB（`nav.responseStart`）：涵盖重定向、DNS、TCP/QUIC、TLS、边缘命中/回源与源站渲染；
2. Resource Load Delay（`res.startTime - nav.responseStart`）：收到 HTML 后迟迟未发起 LCP 资源请求的空白等待（常见于 URL 藏在异步 JS、`<head>` 同步阻塞脚本或缺失 `<link rel="preload" fetchpriority="high">`）；
3. Resource Load Duration（`res.responseEnd - res.startTime`）：LCP 资源下载耗时，取决于体积压缩（AVIF/WebP、DPR 裁剪，参见 [EDGE-13](./13-mobile-weak-network-resilience.md)）、静态 CDN 命中率与接入网带宽；
4. Element Render Delay（`lcpEntry.startTime - res.responseEnd`）：资源已下完却被 SPA 水合长任务、阻塞 CSSOM 或业务骨架屏逻辑扣留未上屏的延迟。

用 `calc/17.py` 的 `model3_lcp_four_subparts_attribution` 对比三类典型站点：

| 站点运行特征 | TTFB | 资源加载延迟 | 资源下载耗时 | 元素渲染延迟 | 总 LCP | TTFB 占比 | 前端阻塞占比（加载+渲染延迟） |
|---|---:|---:|---:|---:|---:|---:|---:|
| 健康边缘达标站点 | 550 ms | 180 ms | 820 ms | 200 ms | 1,750 ms | 31.4% | 21.7% |
| 边缘缓存穿透站点（源站拖垮） | 1,950 ms | 220 ms | 850 ms | 230 ms | 3,250 ms | 60.0% | 13.8% |
| 前端主线程阻塞站点（JS 拖垮） | 350 ms | 1,200 ms | 600 ms | 1,450 ms | 3,600 ms | 9.7% | 73.6% |

![LCP 四段精准归因：同样 3.3–3.6 s 慢页，根因可差在 TTFB 60% 或前端 74%](assets/17-global-rum-synthetic-observability/fig-04.svg)

图 4 把扯皮会变成 3 分钟定责会：边缘穿透站点的 `1,950 ms` TTFB 占了 `60.0%`，前端再怎么拆包也救不了，必须直奔缓存键膨胀（[EDGE-06](./06-cache-key-vary-poisoning.md)）与 Origin Shield（[EDGE-05](./05-multi-tier-cache-origin-shield.md)）；前端阻塞站点 TTFB 仅 `350 ms`（`9.7%`），加载与渲染两段阻塞却吃掉 `2,650 ms`（`73.6%`），加再多 CDN 也无济于事，必须靠服务端 HTML 直出 preload 与拆减水合长任务。注意按 W3C Navigation Timing Level 2 与 `web.dev/articles/ttfb` [[3]](https://web.dev/articles/ttfb) [[18]](https://w3c.github.io/navigation-timing/)，导航级总 TTFB 是 `nav.responseStart - nav.startTime`（含建连，与四段加总严丝合缝），而 `nav.responseStart - nav.requestStart` 仅是纯请求等待耗时，埋点须同时上报避免混用。

### 2.3 端边源零断点归因：`Timing-Allow-Origin`、`Server-Timing` 与 RFC 9211 `Cache-Status`

![端到源站零断点归因链：TAO、Server-Timing 与 Cache-Status](assets/17-global-rum-synthetic-observability/fig-05.svg)

把 LCP 拆出 TTFB 和资源下载后，还差最后两块拼图才能打通图 5 所示的端到源站全链路火焰图：第一，为什么线上很多站点的静态 CDN 图片在 RUM 里 `responseStart`、`domainLookupStart` 全是 `0`？第二，当 `TTFB = 1,950 ms` 时，怎么知道里面多少毫秒花在无线弱网 RTT、多少花在边缘 WAF/Worker、多少花在边缘回源跨洋传输、多少花在源站数据库查询？答案在于严格配置三枚标准化 HTTP 响应头。

第一枚：`Timing-Allow-Origin`（TAO）响应头 [[7]](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceResourceTiming) [[9]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Timing-Allow-Origin)。绝大多数全球站点为了避免静态资源请求附带主域臃肿 Cookie 并提升连接并发，会把图片、CSS、JS、字体放在独立静态域名（如 `cdn.example.net`），而主文档在 `www.example.com`。出于防范跨域隐私探测与跨站侧信道计时攻击（例如通过探测登录态才返回的大响应耗时反推用户是否已登录某敏感网站），W3C Resource Timing 规范强制规定：凡是跨域子资源响应若未携带匹配当前页面 Origin 的 `Timing-Allow-Origin` 头，浏览器必须将它的 `redirectStart/End`、`domainLookupStart/End`、`connectStart/End`、`secureConnectionStart`、`requestStart`、`responseStart`、`transferSize` 以及 `serverTiming` 数组全部归零或置空。需要注意的是，无 TAO 时浏览器仍保留粗粒度的 `res.startTime` 与 `res.responseEnd`，因此前端仍能大致算出 LCP 四段轮廓，却完全丧失对静态 CDN 的 DNS/TCP/TLS 握手拆解、资源 TTFB（`responseStart`）、真实传输字节与边缘 `Server-Timing` 的观测能力。正确做法是在所有公开静态资产域名上显式下发精确源白名单（如 `Timing-Allow-Origin: https://www.example.com`；面向任意来源的纯公共无状态静态库则可配 `*`），同时切忌在依赖用户 Cookie 鉴权的私有敏感 API 上随意配 `*`。

第二枚：W3C `Server-Timing` 响应头 [[8]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Server-Timing) [[13]](https://w3c.github.io/server-timing/)。浏览器天生只能看到自己到边缘 POP 这一段的时间戳，看不见边缘盒子内部以及边缘到源站的耗时。`Server-Timing` 允许边缘与源站用极简的逗号分隔语法，把服务端内部各阶段耗时直接带回给浏览器，例如：

```http
Server-Timing: pop;desc="sin01", waf;dur=3.4, cache;desc="MISS", origin-rtt;dur=142.8, app;dur=1530.2
```

浏览器原生解析该头部并挂载到 `PerformanceNavigationTiming.serverTiming` 与 `PerformanceResourceTiming.serverTiming` 只读数组中（同样受跨域 `Timing-Allow-Origin` 安全检查约束），官方 `web-vitals` 库（attribution build）[[17]](https://github.com/GoogleChrome/web-vitals) 或自研 RUM 脚本只需几行代码就能将其原样打包上报。在工程落地 `Server-Timing` 时必须守住两条安全与性能底线：其一，绝不可把源站私网 IP、数据库主机名、精确 SQL 语句、集群内部微服务名等敏感拓扑信息写入 `desc` 字段（公网任何用户打开浏览器 DevTools Network 面板的 Timing 标签页都能一眼看穿），仅暴露经过脱敏的固定枚举阶段名与毫秒数；其二，控制单响应 `Server-Timing` 长度在 200 字节以内，避免拖累 HTTP/2 HPACK 头部压缩效率。

第三枚：RFC 9211 `Cache-Status` 响应头 [[16]](https://datatracker.ietf.org/doc/html/rfc9211)。在多 CDN 混合调度架构下（参见 [EDGE-03](./03-multi-cdn-orchestration.md)），长期以来的痛点是各家厂商私有缓存头各自为政——有的吐 `X-Cache: Hit from cloudfront`，有的吐 `CF-Cache-Status: REVALIDATED`，有的吐 `X-Cache-Hits: 42`，导致 RUM 端与日志分析管道不得不维护一堆脆弱的正则适配表。IETF 于 2022 年正式发布的 RFC 9211 定义了基于结构化字段（RFC 8941）的统一多跳缓存状态头，例如：

```http
Cache-Status: OriginShield; hit; ttl=840, EdgePOP; fwd=miss; fwd-status=200; key="v2:home:en"
```

它从源站方向到客户端方向有序记录每一跳缓存节点究竟是直接命中（`hit`）、回源转发（`fwd=miss` / `fwd=stale` / `fwd=bypass`）、折叠合并（`collapsed`）还是剩余生存时间（`ttl`）。在边缘网关与自研反代层统一输出或归一化为 RFC 9211 `Cache-Status` 后，RUM 与边缘日志只需按一个统一字段即可将全球 TTFB 曲线一键拆分为“边缘命中（Edge HIT）”、“区域护源盾命中（Shield HIT）”与“直穿源站（Origin MISS）”三条互不干扰的基线——回源变慢还是边缘变慢，一秒见分晓。

---

## 第 3 章 · 合成拨测假绿鸿沟、CrUX 定位与分层加权采样算术

### 3.1 算例 4：骨干机房专线拨测的 21 倍假绿鸿沟与四大全球监测工具分工

真机 RUM 叠加 NEL 虽然最贴近真实用户，却有两个不可替代的先天局限：第一，在预发环境上线前、新开拓海外市场冷启动期、或者凌晨 3 点低谷时段几乎没有真实用户流量时，RUM 缺乏样本，无法主动巡检并提前拦住路由或证书配置失误；第二，真实用户的机型、网络制式、后台并发负载瞬息万变，很难在“严格控制变量”的前提下对 A/B 两家 CDN 厂商做长期公平的性能基准横评。因此，全球边缘可观测体系离不开主动合成拨测（Synthetic Monitoring）的加持。

但在实际采购与建设合成拨测时，一个反复重演的昂贵误区是：完全依赖部署在 AWS/GCP/阿里云等骨干数据中心里的云主机探针，把机房 BGP 专线测出来的漂亮数字当成用户真实体验。云机房服务器连着万兆对等互联光纤，本地 DNS 极度干净、几乎零丢包、零无线信道唤醒延迟、且 CPU 算力充沛；而真实全球移动用户正处在地铁基站切换、晚高峰小区共享宽带拥塞、廉价手机单核低主频解码、以及运营商本地递归 DNS 丢包重试的残酷环境里。

用 `calc/17.py` 的 `model4_synthetic_probe_blind_spot` 展示同一全球业务站点，在四种不同观测视角下的 TTFB P75 与 P95 尾延迟示意落差：

| 监测视角与接入环境 | TTFB P75 耗时 | TTFB P95 尾延迟 | 相对机房专线 P75 倍率 | 典型盲区与工程定位 |
|---|---:|---:|---:|---|
| 骨干机房云主机拨测（BGP 专线） | 65 ms | 120 ms | 1.0× | 万兆直连无空口丢包，严重高估用户体验；仅适合源站存活与骨干 Anycast 基线巡检 |
| 商业住宅宽带拨测（Last-Mile） | 240 ms | 480 ms | 3.7× | 穿透本地运营商末梢 DNS 与接入网，能抓到地方 ISP 路由绕行、DNS 污染与中间盒劫持 |
| 成熟市场 4G/5G 真机 RUM | 520 ms | 1,280 ms | 8.0× | 真实反映蜂窝 RRC 无线状态唤醒、基站排队拥塞与终端 TLS 建连耗时 |
| 新兴市场弱网拥塞真机 RUM | 1,380 ms | 3,450 ms | 21.2× | 真实反映高丢包率、跨洲长 RTT、老旧终端算力瓶颈与剧烈长尾 |

![机房专线拨测假绿鸿沟：真实 4G/5G TTFB 是机房的 8 倍，新兴弱网达 21 倍](assets/17-global-rum-synthetic-observability/fig-06.svg)

图 6 的倍率悬殊足以惊醒所有“只看机房拨测看板”的团队：机房拨测测出的 `65 ms` 距离成熟市场移动真机 RUM（`520 ms`）整整隔着 `8.0×` 的鸿沟，距离新兴市场弱网真机 RUM（`1,380 ms`）更隔着 `21.2×` 的天堑。更致命的是，当某个国家某家居民宽带运营商发生局部 DNS 污染、省级出口拥塞或中间盒丢包时，部署在同城云数据中心 BGP 专线上的探针根本不走那条居民末梢链路，测出来照样一片绿灯。

因此，合成拨测必须实行“骨干机房探针 + 商业住宅末梢（Last-Mile）探针”双轨并行，并且拨测脚本必须遵守三项防失真细节：
- 使用被测当地运营商原生分配的本地递归 DNS（而非硬编码 `8.8.8.8` 或 `1.1.1.1`），否则永远测不到地方 ISP 递归 DNS 污染或 EDNS Client Subnet（ECS）调度偏差（参见 [EDGE-02](./02-dns-global-traffic-routing.md)）；
- 区分冷连接（Cold Connection，新建 DNS+TCP/QUIC+TLS）与复用连接（Warm Connection）两套指标，避免连接池长连接掩盖首包握手故障；
- 对页面级关键业务（如首页加载、登录、下单结算）配置基于真实无头浏览器的多步事务拨测，而不是只发一个 `HTTP HEAD /healthz` 了事——很多静态资源 CDN 失效或第三方 JS 死循环白屏，`HEAD /healthz` 照样返回 `200 OK`。

与此同时，研发、产品与运维团队经常把 Chrome CrUX（Chrome User Experience Report）[[14]](https://developer.chrome.com/docs/crux/)、Lighthouse [[15]](https://developer.chrome.com/docs/lighthouse/overview/)、自建/商业 RUM（如 Datadog RUM [[19]](https://docs.datadoghq.com/real_user_monitoring/)）与带外 NEL 的职责混为一谈。图 7 清晰划定了全球四大主流监测手段的采集范围、盲区与响应时效：

![四大全球监测手段（JS RUM / NEL / 合成拨测 / CrUX）的盲区与时效对照](assets/17-global-rum-synthetic-observability/fig-07.svg)

两条职责边界红线：第一，绝不可拿 Chrome CrUX 做灰度门禁或线上告警——CrUX 是 **28 天滚动窗口的 P75 滞后统计** [[14]](https://developer.chrome.com/docs/crux/)，只适合月度/季度北极星与跨竞品评估；第二，绝不可拿 Lighthouse 单机实验室跑分替代真机 RUM——Lighthouse 擅长放进 CI/CD 拦截超大未压缩图片、阻塞脚本与 CLS 回归 [[15]](https://developer.chrome.com/docs/lighthouse/overview/)，却模拟不了全球运营商末梢路由与真实多步交互 INP。

### 3.2 算例 5：全球统一 0.1% 采样的统计失明 vs 地区分层加权 + 异常 100% 尾部采样

当全球日 PV 跨过数亿量级，全量上报 RUM 信标（单条约 `1.5–3 KiB`）会迅速制造数 TB 级入湖与存储开销（详见 [EDGE-18](./18-edge-log-pipeline-sampling-cost.md)）。但粗暴将全球采样率一刀切拧到 `0.1%`，会让所有中小国家与单一运营商切片陷入严重“统计失明”。

设单切片每小时 `100,000` PV，均匀采样率 $`s`$ 下每小时仅采到 $`n = 100,000 \cdot s`$ 条；对真实发生率 $`p`$，95% 置信水平（$`z = 1.96`$）下正态近似半宽为：

$$
E_{95\%} = 1.96 \sqrt{\frac{p(1 - p)}{n}}
$$

用 `calc/17.py` 的 `model5_rum_sampling_ci_precision`（单条 `1.5 KiB`）核算四档采样率的精度与流量（注：`n = 100, p = 0.01` 时 $`np = 1 < 5`$，Wald 近似下界截断至 `0%`，此处仅作量级直觉对比，生产告警须用第 4 章 Wilson / Delta 置信区间）：

| 均匀采样率 | 单切片每小时样本数 | 1.0% 基线错误率 95% CI 半宽 | 5.0% 故障错误率 95% CI 半宽 | 单切片每日上报流量 | 工程告警可用性评估 |
|---:|---:|---:|---:|---:|---|
| 100.0% | 100,000 条 | ±0.06% | ±0.14% | 3.433 GiB | 精度极高，但高流量大区总成本沉重 |
| 10.0% | 10,000 条 | ±0.20% | ±0.43% | 0.343 GiB | 省去 90% 流量，仍能精准区分 1% 与 2% |
| 1.0% | 1,000 条 | ±0.62% | ±1.35% | 0.034 GiB | 噪声逼近信号，易触发误报与漏报 |
| 0.1% | 100 条 | ±1.95% | ±4.27% | 0.003 GiB | 误差超过指标本身，彻底丧失区域告警能力 |

![区域切片 0.1% 均匀采样误差达 ±1.95% 失明，10% 采样压至 ±0.20%](assets/17-global-rum-synthetic-observability/fig-08.svg)

图 8 算清了代价：`0.1%` 采样下 `1%` 基线误差半宽高达 `±1.95%`（`5%` 故障更达 `±4.27%`），完全丧失区分告警能力；`10%` 采样则立省九成流量（`3.433 → 0.343 GiB/d`）并把误差锁在 `±0.20%`。

因此成熟平台采用“地区分层加权采样 + 异常 100% 尾部采样”：
- 按地区动态配额：边缘按 GeoIP 注入阶梯采样率 $`s_r`$——超大型主区 `1%–2%`、中型核心市场 `5%–10%`、中小国家 `25%–100%`，保证每个核心切片每小时稳守 `5,000–10,000+` 条黄金样本；
- 携带反比权重 $`w_i = 1 / s_r`$（Horvitz-Thompson 估计量）：无论跨区汇总大盘还是单切片内部计算 LCP/INP/TTFB P75，只要混入尾部异常样本，都必须按 `sample_weight` 加权求和与算加权分位数（或仅基于 `in_baseline_sample` 均匀基线子集算 P75），防止权重 `1.0` 的 `100%` 慢页样本令 P75 虚高；
- 异常 `100%` 尾部采样（`w_i = 1.0`）：凡遇 JS 未捕获异常、`5xx`/超时、跨域 TAO 缺失或 `LCP > 4.0 s` / `INP > 500 ms` / `TTFB > 1.8 s`，无视常规采样率全量上报（错误率分子计权重 `1.0`，分母计加权还原总请求），兼得九成节流与低频致命异常零漏采。

---

## 第 4 章 · RUM 归因采集、NEL/Server-Timing 边缘配置与地区假绿检测实现

理论和算术模型必须落到真正经得起浏览器隐私策略、跨域限制与生产并发考验的代码与配置上。本章提供端侧采集、边缘响应头注入与后端切片异常检测三段可直接落地的参考实现，并用一次完整的假绿故障推演串起全链路闭环。

### 4.1 实现 1：端侧四段 LCP/TTFB 归因与 `visibilitychange` + `sendBeacon` 零阻塞上报（JavaScript）

下面这份零外部依赖的轻量 RUM 脚本精准实现了现代浏览器性能工程的关键细节：
- 同时注册 `largest-contentful-paint` 与 `resource` 两个带 `buffered: true` 的 `PerformanceObserver`，用滚动映射保存资源计时条目（避免超过默认 250 条 resource buffer 溢出），并按时间戳倒序匹配 `<= lcpEntry.startTime` 的真实请求；
- 严格扣除预渲染激活偏移 `nav.activationStart || 0` 并按 `GoogleChrome/web-vitals` 算法对 `lcpRequestStart` 与 `lcpResponseEnd` 做区间钳制，确保即便在 103 Early Hints / Service Worker 预取或渐进视频场景下四段加总也严格等于总 LCP；同时仅对跨域资源（`URL.origin !== location.origin`）判断 `responseStart === 0` 以标记 `tao_missing`（绝不误把同源内存缓存或 `data:` URI 当成 TAO 缺失触发 100% 上报风暴），且无 TAO 时依然复用 `res.startTime` 与 `res.responseEnd` 算出完整四段 LCP；
- 同时监听 `visibilitychange`（`hidden`）、`pagehide` 以及 BFCache 复访时的 `pageshow`（`event.persisted === true` 重置状态），彻底抛弃破坏 BFCache 的 `unload` 事件，且避免用户在首屏未完成时短暂切后台锁死真实 LCP 上报；
- 检查 `navigator.sendBeacon()` 布尔返回值（超 64 KiB 队列上限或被拒时会返回 `false`）并在失败时降级至 `fetch(..., { keepalive: true })`，用 `text/plain;charset=UTF-8` 规避 CORS `OPTIONS` preflight 预检，并对 `REGION_SAMPLE_RATE` 做 `(0, 1]` 合法性护栏与单切片均匀基线抽样标记 `in_baseline_sample`。

```javascript
/* rum-attribution.js — 4-part LCP/TTFB + Server-Timing attribution with stratified & 100% tail sampling */
const RUM_ENDPOINT = 'https://rum-ingest.example-telemetry.net/v1/beacon';
// 由边缘按国家切片动态注入：超大型主区 0.01–0.02，中型核心市场 0.05–0.10，中小国家 0.25–1.00
const REGION_SAMPLE_RATE = Math.min(1.0, Math.max(0.001, 0.10));

let latestLcpEntry = null;
let reported = false;
const resourceEntries = [];

function initObservers() {
  if (!('PerformanceObserver' in window)) return;
  try {
    const lcpObs = new PerformanceObserver((list) => {
      const entries = list.getEntries();
      if (entries.length > 0) latestLcpEntry = entries[entries.length - 1];
    });
    lcpObs.observe({ type: 'largest-contentful-paint', buffered: true });

    const resObs = new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        resourceEntries.push(entry);
        if (resourceEntries.length > 500) resourceEntries.shift();
      }
    });
    resObs.observe({ type: 'resource', buffered: true });
  } catch (_err) {
    // 旧版浏览器不支持 buffered observer 时静默降级，绝不干扰主业务执行
  }
}

initObservers();

function findMatchingResource(url, lcpStartTime) {
  for (let i = resourceEntries.length - 1; i >= 0; i -= 1) {
    const e = resourceEntries[i];
    if (e.name === url && (e.requestStart || e.startTime) <= lcpStartTime) {
      return e;
    }
  }
  const fallback = performance.getEntriesByName(url, 'resource');
  for (let i = fallback.length - 1; i >= 0; i -= 1) {
    if ((fallback[i].requestStart || fallback[i].startTime) <= lcpStartTime) return fallback[i];
  }
  return null;
}

function collectLcpAttribution() {
  const nav = performance.getEntriesByType('navigation')[0];
  if (!nav) return null;

  const activationStart = nav.activationStart || 0;
  const ttfbTotalMs = Math.max(0, nav.responseStart - activationStart);
  const ttfbWaitMs = Math.max(0, nav.responseStart - nav.requestStart);
  const dnsMs = Math.max(0, nav.domainLookupEnd - nav.domainLookupStart);
  const tcpMs = Math.max(0, nav.connectEnd - nav.connectStart);
  const tlsMs = nav.secureConnectionStart > 0 ? Math.max(0, nav.connectEnd - nav.secureConnectionStart) : 0;

  let lcpMs = null;
  let loadDelayMs = 0;
  let loadDurationMs = 0;
  let renderDelayMs = 0;
  let taoMissing = false;

  if (latestLcpEntry) {
    lcpMs = Math.max(0, latestLcpEntry.startTime - activationStart);
    if (latestLcpEntry.url) {
      const res = findMatchingResource(latestLcpEntry.url, latestLcpEntry.startTime);
      if (res) {
        let isCrossOrigin = false;
        try {
          isCrossOrigin = new URL(res.name, location.href).origin !== location.origin;
        } catch (_e) {
          isCrossOrigin = false;
        }
        // 仅跨域资源的 responseStart === 0 才代表缺少 Timing-Allow-Origin（排除同源缓存与 data:/blob: URI）
        taoMissing = isCrossOrigin && res.responseStart === 0 && res.startTime > 0;
        // 无论是否缺 TAO，按 web-vitals 规范用激活偏移与区间钳制算出严格相加等于 lcpMs 的四段
        const lcpRequestStart = Math.max(ttfbTotalMs, (res.requestStart || res.startTime) - activationStart);
        const lcpResponseEnd = Math.min(lcpMs, Math.max(lcpRequestStart, res.responseEnd - activationStart));
        loadDelayMs = Math.max(0, lcpRequestStart - ttfbTotalMs);
        loadDurationMs = Math.max(0, lcpResponseEnd - lcpRequestStart);
        renderDelayMs = Math.max(0, lcpMs - lcpResponseEnd);
      }
    } else {
      renderDelayMs = Math.max(0, lcpMs - ttfbTotalMs);
    }
  }

  const serverTiming = (nav.serverTiming || []).map((st) => ({
    name: st.name,
    dur: Math.round(st.duration * 10) / 10,
    desc: st.description,
  }));

  return {
    ttfb_total_ms: Math.round(ttfbTotalMs),
    ttfb_wait_ms: Math.round(ttfbWaitMs),
    dns_ms: Math.round(dnsMs),
    tcp_ms: Math.round(tcpMs),
    tls_ms: Math.round(tlsMs),
    lcp_ms: lcpMs !== null ? Math.round(lcpMs) : null,
    load_delay_ms: Math.round(loadDelayMs),
    load_duration_ms: Math.round(loadDurationMs),
    render_delay_ms: Math.round(renderDelayMs),
    tao_missing: taoMissing,
    server_timing: serverTiming,
  };
}

function flushRumBeacon(isFinalUnload) {
  if (reported) return;
  // 若仅是首屏尚未完成时的短暂切后台，暂不永久锁死，待 pagehide 或有效 LCP 到齐后上报
  if (!isFinalUnload && !latestLcpEntry) return;
  const payload = collectLcpAttribution();
  if (!payload) return;
  reported = true;

  const isTailAnomaly =
    (payload.lcp_ms !== null && payload.lcp_ms > 4000) ||
    payload.ttfb_total_ms > 1800 ||
    payload.tao_missing;
  const inBaselineSample = Math.random() < REGION_SAMPLE_RATE;

  if (!isTailAnomaly && !inBaselineSample) return;
  payload.sample_weight = isTailAnomaly ? 1.0 : Number((1.0 / REGION_SAMPLE_RATE).toFixed(2));
  payload.is_tail_anomaly = isTailAnomaly;
  payload.in_baseline_sample = inBaselineSample;

  const body = JSON.stringify(payload);
  // text/plain 规避跨域 OPTIONS preflight；sendBeacon 超 64 KiB 返回 false 时降级 fetch keepalive
  let sent = false;
  if (navigator.sendBeacon && body.length <= 60000) {
    sent = navigator.sendBeacon(RUM_ENDPOINT, new Blob([body], { type: 'text/plain;charset=UTF-8' }));
  }
  if (!sent) {
    fetch(RUM_ENDPOINT, { method: 'POST', body, keepalive: true, mode: 'no-cors' }).catch(() => {});
  }
}

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden') flushRumBeacon(false);
});
window.addEventListener('pagehide', () => flushRumBeacon(true));
window.addEventListener('pageshow', (event) => {
  if (event.persisted) {
    // BFCache 复访时重置上报状态，确保新一轮停留体验可正常采样
    reported = false;
  }
});
```

### 4.2 实现 2：边缘网关注入 `NEL` / `Report-To` / `TAO` / `Server-Timing` 配置（NGINX）与结果分层切片检测器（Python）

边缘接入层负责一次性配齐四枚可观测响应头。注意四个容易踩坑的 NGINX 生产细节：第一，`add_header` 在子 `location` 块里一旦重新声明就会覆盖外层 `server` 块的所有 `add_header`，因此把公共 `Report-To` + `NEL` 头抽到独立 snippet 在主站与独立静态域名各 `location` 显式 `include`（注意主站 `include_subdomains: true` 仅覆盖 `*.example.com`，不覆盖独立根域 `cdn.example.net`）；第二，`http2 on;` 语法需 NGINX `>= 1.25.1`（旧版写 `listen 443 ssl http2;`），且两个 `server` 块必须配置真实 TLS 证书路径；第三，`upstream keepalive 64;` 必须与 `proxy_http_version 1.1;`、`proxy_set_header Connection "";` 配套使用，否则长连接池彻底失效；第四，NGINX 内置 `$upstream_header_time` 单位是秒、多段重试以逗号分隔、建连失败时为 `"-"` 或空串，通过 `js_import` / `js_set $server_timing_hdr`（njs）安全累加换算为合法毫秒浮点值，缺失时省略 `;dur=` 参数防止生成非法 `Server-Timing` 语法，并在静态域代理缓存场景下按 `$upstream_cache_status` 动态输出 RFC 9211 `Cache-Status`。

```nginx
# /etc/nginx/njs/timing.js — 将 $upstream_header_time（秒，可能为空/"-"/逗号多段）安全转为脱敏 Server-Timing
# export default {
#   header(r) {
#     const raw = r.variables.upstream_header_time || '';
#     const ms = raw.split(',').map(s => parseFloat(s.trim())).filter(n => !Number.isNaN(n)).reduce((a, b) => a + b * 1000, 0);
#     return ms > 0 ? `pop;desc="sin01", origin;dur=${ms.toFixed(1)}` : 'pop;desc="sin01"';
#   }
# };

# /etc/nginx/snippets/edge-nel-headers.conf — 必须保留 Report-To（origin 级持久化组）以使 W3C NEL 生效
add_header Report-To '{"group":"nel-group","max_age":86400,"endpoints":[{"url":"https://nel-ingest.example-telemetry.net/v1/nel"}]}' always;
add_header NEL '{"report_to":"nel-group","max_age":86400,"include_subdomains":true,"success_fraction":0.01,"failure_fraction":1.0}' always;
# Reporting-Endpoints (v1) 仅用于 CSP/COOP/Deprecation 等文档级报告，不支持 NEL，二者并存不可互代
add_header Reporting-Endpoints 'doc-reports="https://nel-ingest.example-telemetry.net/v1/doc-reports"' always;

# 在 http {} 块声明 njs 变量与 RFC 9211 Cache-Status 映射
js_import timing from /etc/nginx/njs/timing.js;
js_set $server_timing_hdr timing.header;

map $upstream_cache_status $rfc9211_cache_status {
    HIT     "EdgeCDN; hit";
    STALE   "EdgeCDN; hit; fwd=stale";
    MISS    "EdgeCDN; fwd=miss";
    BYPASS  "EdgeCDN; fwd=bypass";
    default "EdgeCDN; fwd=bypass";
}

upstream web_origin {
    server web-origin.example.internal:443;
    keepalive 64;
}

# 1. 主站动态/HTML 边缘入口（http2 on; 需 NGINX >= 1.25.1）
server {
    listen 443 ssl;
    http2 on;
    server_name www.example.com;
    ssl_certificate     /etc/nginx/certs/www.example.com.fullchain.pem;
    ssl_certificate_key /etc/nginx/certs/www.example.com.privkey.pem;

    location / {
        include /etc/nginx/snippets/edge-nel-headers.conf;

        proxy_pass https://web_origin;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_ssl_server_name on;
        proxy_ssl_name web-origin.example.internal;
        proxy_ssl_verify on;
        proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;

        # 仅暴露脱敏阶段名与耗时（单位 ms），严禁泄露源站私网 IP 或内部拓扑细节
        add_header Server-Timing $server_timing_hdr always;
        add_header Cache-Status  $rfc9211_cache_status always;
    }
}

# 2. 独立静态 CDN 域名：同时下发 NEL（独立根域）、精确源白名单 TAO、Server-Timing 与 Cache-Status
server {
    listen 443 ssl;
    http2 on;
    server_name cdn.example.net;
    ssl_certificate     /etc/nginx/certs/cdn.example.net.fullchain.pem;
    ssl_certificate_key /etc/nginx/certs/cdn.example.net.privkey.pem;

    location /assets/ {
        root /var/www/static;
        include /etc/nginx/snippets/edge-nel-headers.conf;
        # 仅对 2xx/3xx 成功静态资源下发 TAO 与 immutable 缓存，防止 404 响应被长期污染
        add_header Timing-Allow-Origin "https://www.example.com";
        add_header Server-Timing "pop;desc=\"sin01\", static;dur=0.8";
        add_header Cache-Control "public, max-age=31536000, immutable";
        add_header Cache-Status "EdgeCDN; hit";
        try_files $uri =404;
    }
}
```

下面这份纯 Python 标准库编写的“国家 × ASN × POP”结果分层切片异常检测器，专门针对“正常样本按地区权重 $`w_{\mathrm{ok}} = 1/s_r`$ 抽样、错误样本按 $`w_{\mathrm{err}} = 1.0`$ 全量尾部采样”的统计结构做了严格修正：由于权重与结果强相关，直接套用假设独立权重的 Kish 有效样本量会在头部大区低采样率场景下造成严重漏报，在高错误率场景下又欠保守；因此改用基于两层独立计数（$`\hat{O} = n_{\mathrm{ok}} w_{\mathrm{ok}}`$、$`\hat{E} = n_{\mathrm{err}} w_{\mathrm{err}}`$）的 Delta Method 精确方差推导与等效样本量，并额外加入“全灭快速通道（`raw_ok_samples == 0 and raw_err_samples > 0`）”与“核心切片估算流量环比骤降检测（防失联黑洞被 `min_raw_samples` 静默跳过）”两条生命线。

```python
#!/usr/bin/env python3
"""Regional slice (country x ASN x POP) outcome-stratified anomaly detector preventing Simpson's masking."""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class SliceBucket:
    country: str
    asn: str
    pop: str
    raw_ok_samples: int
    raw_err_samples: int
    ok_sample_weight: float      # 例如 10% 采样 -> 10.0，1% 采样 -> 100.0
    err_sample_weight: float     # 异常 100% 尾部采样 -> 1.0
    expected_est_reqs: float = 0.0  # 同周期历史基线估算请求量，用于捕捉全灭/流量骤降黑洞


def wilson_lower_bound(successes: float, total: float, z: float = 1.959964) -> float:
    """计算二项比例的 Wilson 95% 置信下界，避免小样本偶发噪声导致误报抖动。"""
    if total <= 0:
        return 0.0
    p = min(1.0, max(0.0, successes / total))
    denom = 1.0 + (z * z) / total
    center = p + (z * z) / (2.0 * total)
    margin = z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)
    return max(0.0, (center - margin) / denom)


def stratified_effective_n(bucket: SliceBucket) -> float:
    """基于结果分层尾部采样的 Delta Method 精确方差推导等效样本量 n_eff。

    在泊松到达 + 独立结果分层抽样下：
      Var(est_ok)  = n_ok * w_ok^2,   Var(est_err) = n_err * w_err^2
      Var(p_hat)   = (est_ok^2 * Var(est_err) + est_err^2 * Var(est_ok)) / est_total^4
                   = p*(1-p) * [p * w_ok + (1-p) * w_err] / est_total
    与二项方差 p*(1-p)/n_eff 令其相等，即得精确等效样本量：
      n_eff = est_total / (p * w_ok + (1 - p) * w_err)
    当 w_err = 1.0 时化简为 n_eff = est_total / (1 + (w_ok - 1) * p)，兼顾低采样大区灵敏度与高错误率保守性。
    """
    est_ok = bucket.raw_ok_samples * bucket.ok_sample_weight
    est_err = bucket.raw_err_samples * bucket.err_sample_weight
    est_total = est_ok + est_err
    if est_total <= 0:
        return 0.0
    p = est_err / est_total
    deff = p * bucket.ok_sample_weight + (1.0 - p) * bucket.err_sample_weight
    return (est_total / deff) if deff > 0 else 0.0


def evaluate_global_and_slices(
    slices: list[SliceBucket],
    slice_err_slo_pct: float = 2.0,
    min_raw_samples: int = 200,
    volume_drop_alert_ratio: float = 0.50,
) -> dict[str, object]:
    """同时输出全球混合表观可用性与独立区域切片告警（含全灭/断崖流量保护），戳穿全球大盘假绿。"""
    total_est_reqs = 0.0
    total_est_errs = 0.0
    alerts: list[dict[str, object]] = []

    for s in slices:
        if s.ok_sample_weight <= 0 or s.err_sample_weight <= 0:
            raise ValueError(f"sample weights must be positive for slice {s.country}:{s.asn}:{s.pop}")
        if s.raw_ok_samples < 0 or s.raw_err_samples < 0:
            raise ValueError(f"raw sample counts must be non-negative for slice {s.country}:{s.asn}:{s.pop}")

        est_ok = s.raw_ok_samples * s.ok_sample_weight
        est_err = s.raw_err_samples * s.err_sample_weight
        est_total = est_ok + est_err
        total_est_reqs += est_total
        total_est_errs += est_err

        slice_id = f"{s.country}:{s.asn}:{s.pop}"
        raw_n = s.raw_ok_samples + s.raw_err_samples

        # 生命线 1：防失联黑洞导致流量骤降并掉出 min_raw_samples 门禁
        if s.expected_est_reqs >= 1000 and est_total < s.expected_est_reqs * volume_drop_alert_ratio:
            alerts.append(
                {
                    "slice": slice_id,
                    "alert_type": "volume_drop_blackout",
                    "est_total_reqs": round(est_total, 0),
                    "expected_est_reqs": round(s.expected_est_reqs, 0),
                }
            )
            continue

        # 生命线 2：全灭快速告警（0 成功样本 + 真实报错），不被 min_raw_samples 静默吞掉
        if s.raw_ok_samples == 0 and s.raw_err_samples >= 10:
            alerts.append(
                {
                    "slice": slice_id,
                    "alert_type": "total_failure_fastpath",
                    "est_error_rate_pct": 100.0,
                    "raw_err_samples": s.raw_err_samples,
                }
            )
            continue

        if raw_n < min_raw_samples or est_total <= 0:
            continue

        est_err_rate = est_err / est_total
        n_eff = stratified_effective_n(s)
        lb_err_pct = wilson_lower_bound(est_err_rate * n_eff, n_eff) * 100.0
        if lb_err_pct >= slice_err_slo_pct:
            alerts.append(
                {
                    "slice": slice_id,
                    "alert_type": "error_rate_slo_breach",
                    "est_error_rate_pct": round(est_err_rate * 100.0, 2),
                    "wilson_lb_pct": round(lb_err_pct, 2),
                    "effective_n": round(n_eff, 1),
                    "est_total_reqs": round(est_total, 0),
                }
            )

    global_err_pct = (total_est_errs / total_est_reqs * 100.0) if total_est_reqs > 0 else 0.0
    return {
        "global_blended_avail_pct": round(100.0 - global_err_pct, 3),
        "global_blended_err_pct": round(global_err_pct, 3),
        "slice_alerts": alerts,
    }
```

### 4.3 【示意】算例推演：一场单国运营商中间盒异常为何让全球监控绿灯长明 2 小时

为了把第 1–3 章的定量模型与实现串成鲜活的排障直觉，下面推演一次极具代表性的“三块大屏全绿、一国用户瘫痪 2 小时”故障（本节为基于前文模型构造的工程算例，不指向任何特定真实机构）：

- 09:00:00（导火索：某南美主要居民运营商省网出口中间盒规则故障）：该运营商承载约占全球业务总流量 `3%` 的活跃终端。当日上午其核心宽带汇聚网关推送了一批错误的深度包检测与路由过滤规则，导致访问主站 `www.example.com` 的 TLS 1.3 握手连接随机重置与建连失败率飙升至 `15.0%`；而侥幸通过重连回退到备用路由的剩余用户被迫绕行北美迈阿密边缘 POP，真机 TTFB P75 从原本的 `260 ms` 暴涨至 `1,450 ms`。
- 09:00–11:00（三重假绿齐响：机房拨测绿、JS RUM 绿、全球大盘绿）：值班 SRE 的三块主监控面板在整整 2 小时内居然一盏红灯都没亮。第一重假绿来自合成拨测——所有拨测探针全部署在圣保罗与迈阿密的云主机 BGP 机房专线里，根本不经过该居民宽带运营商末梢网关，测出的 TTFB P75 稳稳保持在 `65 ms` 满屏绿色（算例 4）；第二重假绿来自页面内 JS RUM——因为 `80%` 的失败发生在 TLS 握手阶段、页面 JS 从未执行，该国单切片在纯 JS RUM 里呈现出的表观错误率被幸存者偏差压低到仅 `~3.4%`（接近算例 1 规律），被值班人员当成当地日常弱网抖动忽略；第三重假绿来自全球均值大盘——即便边缘日志看到了该地区入站连接有局部异常与微跌，换算进全球混合可用性后，占 `3%` 流量的 `15%` 故障仅仅把全球混合错误率从 `0.02%` 拉高到 `0.469%`，全球可用性依然高达 `99.531%`（算例 2），连 `99.5%` 的全球红线都没碰到。直到 11:00 当地社交网络投诉与客服工单彻底挤爆值班群，团队拉取单国运营商日志才如梦初醒。
- 复盘后的四项根治落地：第一，主域名与静态域名全量启用 W3C NEL（配齐 `Report-To` 持久化组）并将接收端点部署在独立权威 DNS 与异构 CDN 托管的 `nel-ingest.example-telemetry.net`，把死在 DNS/TCP/TLS 阶段的 80% 盲区全部照亮；第二，把纯云机房拨测改造为“骨干机房 + 前 20 个核心市场 Top 3 居民宽带 Last-Mile 末梢探针”双轨体系，且强制探针走当地运营商原生递归 DNS；第三，部署实现 2 中的“国家 × 重点 ASN × POP”结果分层切片检测器，结合 Delta Method 等效样本量、Wilson 置信下界与流量断崖保护，让占全球 `3%` 流量的单国异常在 3 分钟内独立呼叫值班；第四，主站与静态 CDN 全面打通 `Timing-Allow-Origin`、`Server-Timing` 与 RFC 9211 `Cache-Status`，此后同类跨洲绕行与缓存穿透故障的 MTTD 与定责时间双双压缩至 5 分钟以内。

![全球 RUM 与合成拨测体系上线前六项架构门禁](assets/17-global-rum-synthetic-observability/fig-09.svg)

图 9 汇总了上线全球边缘可观测体系前必须逐条过关的六项架构门禁，可直接映射到第 5 章的 12 条可验证 Runbook 清单。

---

## 第 5 章 · 全球 RUM 与合成拨测演练与排障 Runbook

监控系统最危险的失职，不是平时漏画一条装饰性折线，而是在真正发生跨国断网时陪着业务一起装绿。以下 12 项 Runbook 应在边缘可观测体系上线前逐条实测打钩，并纳入季度假绿对抗演练。

- [ ] **#1 核验主站、核心二级路由及独立静态域名已正确下发 `Report-To` 与 `NEL`，且接收域名 DNS 与 CDN 物理双隔离**：用 `curl` 分别抓取主站首页、核心二级路由与静态域名 `cdn.example.net` 的响应头，确认必需的 `Report-To` 为合法 JSON 且其 `group` 名与 `NEL` 中 `report_to` 严格一致、`failure_fraction` 为 `1.0`、`success_fraction <= 0.01`，并核查权威 NS、CNAME 链与接入 IP/ASN 均与主业务完全解耦。
  ```bash
  for u in https://www.example.com/ https://www.example.com/checkout https://cdn.example.net/assets/hero.avif; do
    echo "=== $u ==="; curl -sS -D - -o /dev/null "$u" | grep -iE '^(HTTP/|report-to:|nel:|reporting-endpoints:)'
  done
  dig +short NS example-telemetry.net && dig +short CNAME nel-ingest.example-telemetry.net && dig +short A nel-ingest.example-telemetry.net
  ```
- [ ] **#2 核验所有独立静态 CDN 域名按白名单下发 `Timing-Allow-Origin` 与 `Server-Timing`，杜绝跨域资源计时全零**：携带合法主站 `Origin` 与非法第三方 `Origin` 分别抓取 LCP 主图与核心 JS 响应头，确认合法 Origin 获准下发 `Timing-Allow-Origin` 且非法 Origin 不被放行；在 Chrome DevTools 勾选 Disable cache 后检查跨域资源 `responseStart > 0` 与 `serverTiming` 字段非空。
  ```bash
  curl -sS -D - -o /dev/null -H "Origin: https://www.example.com" https://cdn.example.net/assets/hero.avif | grep -iE '^(HTTP/|timing-allow-origin:|cache-status:|server-timing:)'
  ```
- [ ] **#3 审计 `Server-Timing` 与 RFC 9211 `Cache-Status` 响应头零敏感拓扑泄露**：抽检公网各入口返回的 `Server-Timing` 头，确认 `dur` 全部为合法毫秒浮点数，且绝不暴露源站私网 IP、数据库主机名、SQL 片段或调试栈；核实多 CDN 厂商统一映射至 RFC 9211 `Cache-Status` 口径。
- [ ] **#4 验证 RUM 埋点采用 `visibilitychange`（`hidden`）+ `pagehide` + `pageshow`（BFCache 复位）+ `sendBeacon`**：在 Chrome DevTools 的 Application → Back/forward cache 面板测试往返导航，确认未注册 `unload` 监听器且 BFCache 复访正常恢复采样；抓包核实 `sendBeacon` 采用 `text/plain` 载荷、无多余 `OPTIONS` CORS preflight 预检且离页送达率 `> 95%`。
- [ ] **#5 实测演练同 IP“TLS 握手失败与 503 白屏”及异 IP `dns.address_changed` 两类带外 NEL 报告**：在预发域名成功加载一次种下 NEL 策略后，先在**相同服务器 IP** 下临时切换测试过期证书或直出 503，核实 Chrome 5 分钟内将精确的 `tls.cert.*` 与 `http.error` 报告送达独立 `nel-ingest` 端点；再单独改 `/etc/hosts` 切至另一测试 IP 制造失败，验证浏览器按 W3C 隐私规则触发 `dns.address_changed` 降级上报。
- [ ] **#6 审计实时告警规则已下沉至“国家 × 重点 ASN × POP”切片，覆测低采样中度故障与全灭黑洞**：用回放数据依次模拟三类场景——占全球 `3%` 流量的切片错误率升至 `15%`、`1%` 采样大区（`N = 50,000`）出现 `3.0%` 中度错误率、以及某国 DNS 黑洞致估算流量骤降 `> 50%` 或 `raw_ok = 0`——验收实现 2 类型的结果分层检测器在 `5 分钟` 内全部精准告警且低峰小样本无误报。
- [ ] **#7 校验地区分层采样权重在跨区汇总与单切片内部分位数计算中均无偏还原**：对比边缘实时访问日志请求数与 RUM 经 `sample_weight` 还原后的估算请求数（剔除已知爬虫与广告拦截器后偏差应 `< 15%`）；注入 `LCP > 4.0 s` 的测试请求，确认其在 `1%` 采样大区以 `sample_weight = 1.0` 全量入库，且核验单切片按 `sample_weight` 计算的加权 P75（或 `in_baseline_sample` 均匀子集 P75）未被 `100%` 尾部慢页人为拉偏。
- [ ] **#8 校验 LCP 四段归因大盘支持按 `Cache-Status`（Edge HIT / Shield HIT / Origin MISS）一键分组下钻**：检查核心性能面板是否同时展示 TTFB、资源加载延迟、资源下载耗时与元素渲染延迟四段堆叠图，确保研发一眼即可分辨边缘缓存穿透与前端主线程阻塞。
- [ ] **#9 审计全球合成拨测节点清单，强制包含核心市场住宅宽带 Last-Mile 探针与本地递归 DNS**：盘点在跑拨测节点所属 ASN，剔除“全部堆在美欧云数据中心”的假绿盲区；核对探针 DNS 设置，确保拨测经由当地运营商默认递归 DNS 解析而非硬编码公共 DNS。
- [ ] **#10 核查发布门禁与值班手册，严禁拿 28 天滞后的 Chrome CrUX 当实时告警或灰度拦截器**：确认 CI/CD 代码合并门禁使用 Lighthouse 实验室回归审计、线上发布灰度与值班告警使用分钟级 RUM + NEL + 合成拨测，而 CrUX 仅进入月度体验评审与竞品对标报表。
- [ ] **#11 分别压测 JS RUM 端侧零重试熔断与 NEL 独立采集网关对浏览器内核批量重试的限流隔离**：验证 RUM/NEL 上报域名与主站完全隔离连接池；当 RUM 采集网关返回 `429`/`503` 时确认前端 JS 静默丢弃、零重试风暴；同时在 NEL 独立接收网关上针对 Chromium 内核内置退避重传队列做好峰值限流与平滑丢弃，绝不反向耗尽后端日志通道或波及主业务。
- [ ] **#12 开展季度“假绿盲区”盲测对抗演练（GameDay）**：在不提前告知值班 SRE 的前提下，在金丝雀测试域模拟“单国 10% 丢包 + 机房拨测白名单放行”的经典假绿故障，实测值班团队借助 NEL、Last-Mile 探针与地区切片告警发现并准确定责的端到端 MTTD 是否控制在 `10 分钟` 以内。

---

## 本章小结

全球边缘可观测体系的第一课，是对“大盘全绿”保持本能的统计学怀疑。本章五个定量模型串起消灭假绿的完整闭环：页面内 JS RUM 因幸存者偏差漏掉八成脚本前故障，须由独立域名的 W3C NEL（`Report-To`）与边缘日志补盲；单国 `15%` 严重中断会被全球均值稀释至 `0.469%`，须按“国家 × ASN × POP”切片辅以结果分层 Delta Method 置信下界与流量断崖保护；LCP 四段拆解叠加 `Timing-Allow-Origin`、`Server-Timing` 与 RFC 9211 `Cache-Status` 一跳区分边缘回源穿透（`60.0%` TTFB）与前端阻塞（`73.6%`）；机房与住宅双轨拨测弥合 `8.0×–21.2×` 假绿鸿沟并厘清 CrUX/Lighthouse 定位；地区分层加权采样叠加异常 `100%` 尾部采样（含单切片加权分位数还原）将误差压回 `±0.20%` 并节省九成流量。下一章 [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) 将直面全球边缘海量实时日志的推送背压、高基数指标爆炸与跨洲回传成本治理。

---

## 参考文献

[1] Google Chrome Developers (web.dev). Web Vitals (2026) [https://web.dev/articles/vitals](https://web.dev/articles/vitals)

[2] Google Chrome Developers (web.dev). Largest Contentful Paint (LCP) (2026) [https://web.dev/articles/lcp](https://web.dev/articles/lcp)

[3] Google Chrome Developers (web.dev). Time to First Byte (TTFB) (2026) [https://web.dev/articles/ttfb](https://web.dev/articles/ttfb)

[4] Google Chrome Developers (web.dev). Interaction to Next Paint (INP) (2026) [https://web.dev/articles/inp](https://web.dev/articles/inp)

[5] Google Chrome Developers (web.dev). Optimize Largest Contentful Paint — Four Sub-Parts Breakdown (2026) [https://web.dev/articles/optimize-lcp](https://web.dev/articles/optimize-lcp)

[6] MDN Web Docs. PerformanceNavigationTiming API (2026) [https://developer.mozilla.org/en-US/docs/Web/API/PerformanceNavigationTiming](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceNavigationTiming)

[7] MDN Web Docs. PerformanceResourceTiming API (2026) [https://developer.mozilla.org/en-US/docs/Web/API/PerformanceResourceTiming](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceResourceTiming)

[8] MDN Web Docs. Server-Timing HTTP Response Header (2026) [https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Server-Timing](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Server-Timing)

[9] MDN Web Docs. Timing-Allow-Origin HTTP Response Header (2026) [https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Timing-Allow-Origin](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Timing-Allow-Origin)

[10] MDN Web Docs. Navigator: sendBeacon() Method (2026) [https://developer.mozilla.org/en-US/docs/Web/API/Navigator/sendBeacon](https://developer.mozilla.org/en-US/docs/Web/API/Navigator/sendBeacon)

[11] MDN Web Docs. Reporting API (2026) [https://developer.mozilla.org/en-US/docs/Web/API/Reporting_API](https://developer.mozilla.org/en-US/docs/Web/API/Reporting_API)

[12] W3C Web Performance Working Group. Network Error Logging (NEL) Specification (2026) [https://w3c.github.io/network-error-logging/](https://w3c.github.io/network-error-logging/)

[13] W3C Web Performance Working Group. Server Timing Specification (2026) [https://w3c.github.io/server-timing/](https://w3c.github.io/server-timing/)

[14] Chrome Developers. Overview of CrUX (Chrome User Experience Report) (2026) [https://developer.chrome.com/docs/crux/](https://developer.chrome.com/docs/crux/)

[15] Chrome Developers. Introduction to Lighthouse (2026) [https://developer.chrome.com/docs/lighthouse/overview/](https://developer.chrome.com/docs/lighthouse/overview/)

[16] M. Nottingham (IETF). RFC 9211: The Cache-Status HTTP Response Header Field (2022) [https://datatracker.ietf.org/doc/html/rfc9211](https://datatracker.ietf.org/doc/html/rfc9211)

[17] GoogleChrome. web-vitals Official Library (2026) [https://github.com/GoogleChrome/web-vitals](https://github.com/GoogleChrome/web-vitals)

[18] W3C Web Performance Working Group. Navigation Timing Level 2 Specification (2026) [https://w3c.github.io/navigation-timing/](https://w3c.github.io/navigation-timing/)

[19] Datadog. Real User Monitoring (RUM) Documentation (2026) [https://docs.datadoghq.com/real_user_monitoring/](https://docs.datadoghq.com/real_user_monitoring/)

[20] Cloudflare. Cloudflare Web Analytics Documentation (2026) [https://developers.cloudflare.com/analytics/web-analytics/](https://developers.cloudflare.com/analytics/web-analytics/)

[21] Fastly. Streaming Logs — Real-Time Edge Log Delivery (2026) [https://www.fastly.com/documentation/guides/integrations/streaming-logs/](https://www.fastly.com/documentation/guides/integrations/streaming-logs/)

[22] Google SRE Book (Chapter 6). Monitoring Distributed Systems (2016) [https://sre.google/sre-book/monitoring-distributed-systems/](https://sre.google/sre-book/monitoring-distributed-systems/)

---

上一篇：[EDGE-16｜端侧与移动韧性｜端侧离线优先与冲突同步：本地存储配额、断网写入队列回放风暴与弱网状态合并](./16-offline-first-sync-conflict.md) · [目录](./README.md) · 下一篇：[EDGE-18｜边缘可观测与经济性｜边缘海量日志与指标治理：实时日志推送背压、分层动态采样与跨洲回传带宽成本](./18-edge-log-pipeline-sampling-cost.md)
