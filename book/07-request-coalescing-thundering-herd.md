# EDGE-07｜缓存与源站防线｜请求合并与回源惊群治理：Collapsed Forwarding、stale-while-revalidate 与热点失效防雪崩

> **一句话**：热点对象在边缘过期的那一毫秒，成千上万路并发未命中会同时扑向源站形成回源惊群（Cache Stampede / Thundering Herd）；治理惊群靠的是把「TTL 抖动错峰、stale-while-revalidate 异步刷新、L1+L2 两级请求合并、Hit-for-Miss 防串行化与 stale-if-error 故障兜底」串成一条闭环，少任何一环都会在高峰期要么打穿源站、要么把私有接口 P99 锁成 6 秒长队。
>
> 🎯 **这篇文档解决什么问题**：定量拆解全球边缘缓存失效瞬间反复引发的四类高发故障：1）120 个边缘 POP 同时承接某热点新闻/商品页过期，`30,000 RPS` 流量在 `400 ms` 源站处理窗内汇聚成 `12,000` 路并发直冲数据库，靠 L1+L2 两级请求合并可将瞬时回源压缩 `3,000×–12,000×` 至 `1–4` 路；2）带登录 Cookie 或 `Cache-Control: private` 的不可缓存动态页误入请求合并队列且缺少 Hit-for-Miss / Hit-for-Pass 保护，导致 `50` 个并发用户被迫串行排队，尾延迟从 `120 ms` 放大 `50×` 至 `6,000 ms`；3）短 TTL（`5–15 s`）高频刷新的热点接口即便开了请求合并，同步等待刷新仍会把 P99 拉到 `203–301 ms`，启用 RFC 5861 `stale-while-revalidate` 即可压回 `8 ms`（并避开 `s-maxage` 隐式禁用 SWR 的语义坑）；4）10,000 个整点批量上架对象设了相同的 `300 s` TTL，每 5 分钟爆发一次 `10,000 QPS`（峰均比 `300×`）的锯齿脉冲，仅加 `±10%` 均匀抖动即可削峰 `98.33%`。
>
> 使用方式：第 1 章用排队论与 Little 定律建立回源惊群与两级 Collapsed Forwarding 削峰模型；第 2 章拆解不可缓存响应误走合并引发的请求串行化爆炸与 Varnish/Fastly/NGINX 防串行原语；第 3 章解析 RFC 5861 `stale-while-revalidate` 与 `stale-if-error` 的异步刷新、故障续命与 `s-maxage` 语义陷阱；第 4 章推导 TTL 均匀抖动与 VLDB 2015 XFetch 概率提前刷新对批量同步过期的削峰机制；第 5 章复盘 Facebook NSDI 2013 Memcache Lease 公开实测数据与一起复合示意故障推演；值班排障可直接翻到第 6 章 Runbook。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **单层合并随 POP 数量线性放大，L1+L2 两级合并才能把惊群压到个位数**：按 Little 定律，热点对象在单 POP 到达率 `250 RPS`、源站响应耗时 `400 ms` 时，单 POP 并发未命中达 `100` 路，全网 `120` 个 POP 叠加就是 `12,000` 路并发回源（峰值 `30,000 RPS`）。开启 L1 边缘请求合并（Collapsed Forwarding）可将回源并发压 `100.0×` 至 `120` 路，但每扩一倍 POP 源站承压就翻一倍；叠加热区 `4` 个区域 Origin Shield 或单全局 Shield 做 L2 二级合并后，源站瞬时并发直降至 `4` 路或 `1` 路（总削峰 `3,000.0×` 至 `12,000.0×`，见算例 1）[[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/) [[16]](https://developers.cloudflare.com/cache/how-to/tiered-cache/) [[18]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html)。
- **请求合并最危险的副作用不是漏合并，而是不可缓存响应触发的请求串行化（Request Serialization）**：当边缘对同一 URL 的并发请求加锁合并、却在回源后发现源站返回 `Set-Cookie` 或 `Cache-Control: private / no-store` 时，排队中的后续请求无法复用该响应，只能逐个唤醒回源 [[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/)。在单次源站耗时 `120 ms`、同 POP 并发 `50` 路的模型中，缺乏 Hit-for-Miss / Hit-for-Pass 保护会把最差延迟放大 `50.0×` 至 `6,000.0 ms`（均值 `3,060.0 ms`），启用 `pass` 或 Varnish Hit-for-Miss（`beresp.uncacheable = true`，默认 `120 s` TTL）后延迟回归 `120.0 ms`（削减 `98.0%`，见算例 2）[[11]](https://www.varnish-software.com/developers/tutorials/varnish-builtin-vcl/)。
- **`stale-while-revalidate` 可在窗口内消除热点过期同步等待，但要注意 `s-maxage` 隐式禁用与 NGINX 配套开关**：在单 POP `200 RPS`、边缘命中 `8 ms`、源站耗时 `350 ms` 的短 TTL 热点页上，即使开启了请求合并，每次过期窗口仍有 `70.0` 个前台请求被同步卡住；当 TTL 为 `5 s` 或 `15 s` 时，阻塞占比达 `7.00%` 与 `2.333%`，P99 被抬至 `301.14 ms` 与 `203.43 ms`。配置 RFC 5861 `stale-while-revalidate` 后，只要过期窗口内持续有请求触发后台刷新，前台即可零阻塞返回陈旧副本（Cloudflare 日志记为 `UPDATING`），P99 稳在 `8.0 ms`（见算例 3）[[1]](https://datatracker.ietf.org/doc/html/rfc5861) [[14]](https://developers.cloudflare.com/cache/concepts/revalidation/)。落地时须避开两处常见暗坑：一是 Cloudflare 开启 Origin Cache Control 时，响应同时带 `s-maxage`（RFC 9111 蕴含 `proxy-revalidate`）会导致 SWR 被静默禁用 [[15]](https://developers.cloudflare.com/cache/concepts/cache-control/)；二是 NGINX 开启 `proxy_cache_background_update on`（1.11.10 引入）时需配套允许更新期返回陈旧副本（`proxy_cache_use_stale updating` 或响应头 `stale-while-revalidate`）才会触发异步刷新 [[12]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)。
- **批量对象过期靠 TTL 抖动 / XFetch 错峰，源站 5xx 宕机靠 `stale-if-error` 续命**：对 `10,000` 个统一定时发布、`TTL = 300 s` 的对象，无抖动齐步过期会形成 `10,000.0 QPS`（峰均比 `300.0×`）的回源巨峰；叠加 `±10%` 或 `±20%` 均匀抖动即可将峰值压至 `166.67 QPS`（削峰 `98.33%`）与 `83.33 QPS`（削峰 `99.17%`，见算例 4）[[21]](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)。在源站持续 `30 min` 的 `500/502/503/504` 故障期（热区缓存占比 `85%`、默认 TTL `60 s`），不配 `stale-if-error` 时整窗读可用率仅 `1.42%`；配置 `stale-if-error=1800` 以上可将读可用率托底至 `85.00%`，而价格/库存/支付等强时效接口则应显式下发 `stale-if-error=0`（见算例 5）[[1]](https://datatracker.ietf.org/doc/html/rfc5861) [[15]](https://developers.cloudflare.com/cache/concepts/cache-control/)。

本篇在全书四个核心维度上的落点如下：在路由与收敛维度上，解释多 POP 并发请求如何借 L1→L2 Shield 分层汇聚收拢全局回源扇出；在命中与护源维度上，定量刻画请求合并、TTL 抖动与 XFetch 提前刷新对源站并发尖峰与数据库过载的抑制能力；在端网与体验维度上，揭示不可缓存响应串行化与同步过期等待对终端 P99 尾延迟的成倍放大，并用 SWR 与 Hit-for-Miss 消除前台卡顿；在经济与韧性维度上，用 RFC 5861 `stale-if-error` 分级兜底与 RFC 9211 `Cache-Status` `collapsed` 参数建立可验证的抗惊群发布基线。

![防回源惊群需靠错峰、异步刷新、两级合并与陈旧兜底四层协作](assets/07-request-coalescing-thundering-herd/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 热点过期为何瞬间打穿源站、为何单层合并仍不够 | Little 定律、L1/L2 Collapsed Forwarding、Origin Shield | Fastly Shielding、CloudFront Origin Shield |
| 第 2 章 | 开启合并后动态接口 P99 为何放大到数秒 | 请求串行化、Varnish Hit-for-Miss、Fastly Hit-for-Pass、NGINX 锁超时 | Varnish VCL、Fastly VCL、NGINX |
| 第 3 章 | 如何消除热点刷新卡顿并在源站 5xx 时保活读流量 | RFC 5861 SWR / SIE、`s-maxage` 语义冲突、NGINX 后台更新 | `Cache-Control`、Cloudflare Revalidation |
| 第 4 章 | 整点大批量上架或重启缓存后为何周期性锯齿过载 | TTL 均匀抖动、VLDB 2015 XFetch 概率提前刷新、负缓存护栏 | 边缘脚本、应用层抖动算法 |
| 第 5 章 | 真实大规模缓存惊群削峰效果与复合故障如何演化 | Facebook NSDI 2013 Lease 实测与热页/私有页复合示意推演 | USENIX NSDI 2013、RFC 9211 |
| 第 6 章 | 值班排查惊群尖峰、串行化慢请求或 SWR 失效怎么做 | 12 项量化检查清单与可复现并发探测命令 | `curl`、RFC 9211 `Cache-Status`、日志查询 |

---

## 第 1 章 · 回源惊群机理与两级 Collapsed Forwarding 削峰算术

当一个高并发热门对象（例如体育决赛实时比分页、大促主会场 JSON 或突发新闻首页）的 `max-age` 在全球边缘节点到期时，缓存从「热命中」跌回「未命中」的瞬间，所有恰好落在单次源站处理时长 $`L`$ 内的并发请求都会发现缓存无效。如果没有协调机制，边缘代理会把这批并发请求原封不动地全部透传回中心源站——这就是缓存工程中破坏力极强的回源惊群（Cache Stampede，亦称 Thundering Herd 或 Dog-pile Effect）。

### 1.1 算例 1：从 12,000 路直穿到 1 路回源的两级合并削峰

设一个全球站点拥有 $`M = 120`$ 个活跃边缘 POP，某一热点对象在每个 POP 的到达速率为 $`r = 250\text{ RPS}`$（全网合计 $`30{,}000\text{ RPS}`$），源站生成并返回该对象的平均响应时间为 $`L = 0.4\text{ s}`$（`400 ms`）。按排队论中的 Little 定律，在源站返回首个新副本前的 $`0.4\text{ s}`$ 空窗期内，单个 POP 累积的在途未命中请求数为：

$$
C_{\mathrm{pop}} = r \cdot L = 250 \times 0.4 = 100\text{ 路}
$$

如果边缘和汇聚层没有任何合并机制，全球 `120` 个 POP 将在同一 `400 ms` 窗口内向源站砸出 $`M \cdot C_{\mathrm{pop}} = 12{,}000`$ 路在途并发请求（瞬时峰值 `30,000.0 RPS`）。而源站处理 `12,000` 路并发时响应时间 $`L`$ 又会因 CPU 争抢和数据库连接池打满从 `0.4 s` 恶化到数秒，进一步拉长空窗期并接纳更多未命中请求，形成不可逆的正反馈雪崩。

请求合并（Request Coalescing / Collapsed Forwarding）的核心思想是「同键加锁、单路回源、结果广播」：同一边缘节点收到针对同一缓存键的多路并发未命中时，仅放行第 1 路请求回源，将其余并发请求挂入内存等待队列（Waitinglist）；待第 1 路拿到可缓存响应并写入缓存后，一次性把响应副本分发给队列中全部等待者 [[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/) [[9]](https://www.fastly.com/documentation/guides/concepts/cache/) [[17]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RequestAndResponseBehaviorCustomOrigin.html)。主流代理实现包括 Squid 的 `collapsed_forwarding` [[20]](https://www.squid-cache.org/Doc/config/collapsed_forwarding/)、Apache Traffic Server 的 Read-While-Writer / `open_read_retry` [[19]](https://docs.trafficserver.apache.org/en/latest/admin-guide/configuration/cache-basics.en.html)、NGINX 的 `proxy_cache_lock` [[12]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html) 以及 Fastly / Cloudflare / AWS CloudFront 默认启用的边缘请求合并 [[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/) [[17]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RequestAndResponseBehaviorCustomOrigin.html)。

按 `calc/07.py` 算例 1 对比四种合并拓扑在热点过期瞬间的源站峰值承压：

| 合并拓扑模式 | 源站瞬时并发回源数 | 源站峰值回源速率 | 相对无合并削峰倍数 | 回源并发削减比例 |
|---|---:|---:|---:|---:|
| 无请求合并（全量穿透） | 12,000.0 路 | 30,000.0 RPS | 1.0× | 0.00% |
| 仅 L1 边缘合并（120 POP） | 120.0 路 | 300.0 RPS | 100.0× | 99.00% |
| L1 + 4 区域 Origin Shield | 4.0 路 | 10.0 RPS | 3,000.0× | 99.97% |
| L1 + 单全局 Origin Shield | 1.0 路 | 2.5 RPS | 12,000.0× | 99.99% |

![两级请求合并可将 12,000 路惊群并发压至 1–4 路回源](assets/07-request-coalescing-thundering-herd/fig-02.svg)

图 2 揭示了一条常被低估的容量规律：只做 L1 单层合并时，源站的惊群并发与边缘 POP 数量成正比。当 CDN 供应商把全球 POP 从 60 个扩建到 250 个，或者业务同时接入多商 CDN 时，单个热点对象过期就足以从全球弹出数百路同步回源；若同一秒有 20 个热点对象同时过期，中心源站立刻面对数千路同步重计算。引入区域 L2 Origin Shield（如 Cloudflare Tiered Cache [[16]](https://developers.cloudflare.com/cache/how-to/tiered-cache/)、AWS CloudFront Origin Shield [[18]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html) 或 Fastly Shielding [[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/)）做二级合并后，在缓存键一致且 Shield 健康的前提下，无论边缘扩展到多少个 L1 POP，单对象过期时的源站并发都可稳定收敛在 L2 Shield 数量级别（如 `4` 路或 `1` 路）。

### 1.2 合并日志归因与锁超时逃逸边界

线上排查合并是否生效，要读懂不同 CDN 的日志口径：
- **AWS CloudFront**：对共享同一缓存键的并发请求自动执行 Request Collapsing，在访问日志的 `x-edge-result-type` 字段中，第 1 路真正回源的请求记为 `Miss`，其余被合并复用该次响应的并发请求记为 `Hit` [[17]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RequestAndResponseBehaviorCustomOrigin.html)。如果不同请求因为带了未剥离的追踪参数或 Cookie 导致缓存键不同，CloudFront 不会合并，日志会呈现成片 `Miss`。
- **RFC 9211 `Cache-Status` 标准参数**：规范专门定义了布尔参数 `collapsed`，用于向排障人员明示当前请求在回源转发前与另一路在途请求发生了合并（例如 `Cache-Status: edge-pop; fwd=miss; collapsed; stored`）[[4]](https://datatracker.ietf.org/doc/html/rfc9211)。
- **NGINX `proxy_cache_lock_timeout` 与 `proxy_cache_lock_age` 逃逸护栏**：NGINX 的 `proxy_cache_lock` 默认处于 `off` 状态，显式开启后有两个关键保底参数默认值均为 `5s` [[12]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)：当第 1 路回源耗时超过 `proxy_cache_lock_age`（默认 `5s`，NGINX 1.7.8 引入）时，NGINX 会再放行 1 路探针回源，避免首路卡死拖垮全部队列；当等待请求自身排队超过 `proxy_cache_lock_timeout`（默认 `5s`）时，该请求会直接解锁穿透回源（且本次响应不写入缓存）。因此，如果源站慢接口 P99 耗时超过 `5 s` 却保留默认锁参数，高峰期锁会集体超时失效、反过来把惊群瞬间全部放进源站。

---

## 第 2 章 · 请求合并的致命暗礁：不可缓存响应引发的请求串行化

请求合并在生产中屡屡引发副作用，最常见的根源在于将不可缓存流量误拉进等待队列，引发请求串行化（Request Serialization）[[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/)。

### 2.1 算例 2：无 Hit-for-Miss 时 50 并发延迟放大 50 倍至 6,000 ms

设想这样一个高频故障场景：某动态商品详情或用户会话接口 `/api/me/feed` 没有在边缘请求阶段提前声明绕过缓存（`pass`），边缘代理按常规把同时到达的 `N` 个请求按相同 URL 键放入合并等待队列，只放第 1 个请求回源。`120 ms` 后源站返回响应，但响应头带有 `Cache-Control: private, no-store` 或 `Set-Cookie`（不可存入共享缓存）。此时边缘无法用第 1 个响应满足队列里的第 2 至第 `N` 个请求；如果没有写入「短时不可缓存标记」，第 2 个请求出队再单独加锁回源 `120 ms`，第 3 个请求等第 2 个完成后再回源 `120 ms`……原本完全可以并行在 `120 ms` 内全部完成的 `N` 个独立请求，被硬生生排成了首尾相接的单车道长龙。

在单次源站处理时间 $`L = 120\text{ ms}`$ 下，第 $`k`$ 个请求的端到端等待耗时为 $`k \cdot L`$，队列最差（末位）延迟与平均延迟分别为：

$$
T_{\max}(N) = N \cdot L, \qquad T_{\mathrm{mean}}(N) = \frac{N + 1}{2}\cdot L
$$

按 `calc/07.py` 算例 2 量化不同同 POP 并发度 $`N`$ 下的串行化恶化程度：

| 同 POP 并发请求数 ($`N`$) | 无 Hit-for-Miss 最差延迟 | 无 Hit-for-Miss 平均延迟 | 启用 Hit-for-Miss 延迟 | 最差延迟放大倍数 | 启用后尾延迟削减 |
|---:|---:|---:|---:|---:|---:|
| 1 | 120.0 ms | 120.0 ms | 120.0 ms | 1.0× | 0.0% |
| 5 | 600.0 ms | 360.0 ms | 120.0 ms | 5.0× | 80.0% |
| 10 | 1,200.0 ms | 660.0 ms | 120.0 ms | 10.0× | 90.0% |
| 25 | 3,000.0 ms | 1,560.0 ms | 120.0 ms | 25.0× | 96.0% |
| 50 | 6,000.0 ms | 3,060.0 ms | 120.0 ms | 50.0× | 98.0% |

![不可缓存响应误走合并会令 50 并发最差延迟放大至 6,000 ms](assets/07-request-coalescing-thundering-herd/fig-03.svg)

图 3 解释了一类极为迷惑的线上慢查询现象：源站监控指标一切正常（单次处理稳定 `120 ms`、CPU 很闲），但终端和边缘日志里的接口 P99 却放大到 `3,000–6,000 ms` 甚至触发 504 超时。核心原因正是边缘代理把不可缓存响应锁在了合并队列里逐个放行。

### 2.2 Varnish Hit-for-Miss、Fastly Hit-for-Pass 与 NGINX 防串行工程配置

为了兼顾「可缓存热对象合并护源」与「不可缓存对象并发直通不排队」，主流边缘缓存代理都设计了专门的反串行原语：

![主流边缘代理的请求合并、防串行与异步刷新原语对照](assets/07-request-coalescing-thundering-herd/fig-04.svg)

- **请求阶段前置绕过（Pass on Request）**：凡是确定为私有动态路由（如 `/api/checkout`、`/account/*`）或携带登录 Cookie/`Authorization` 头的请求，在查缓存前直接走 `pass` 绕过合并锁。Varnish 6.0 LTS 内置 VCL 正是采用这一保守安全策略：标准非 `GET`/`HEAD` 方法（如 `POST`/`PUT`/`DELETE`）或携带 `Authorization`/`Cookie` 的请求默认 `return (pass)`（非标准方法则 `return (pipe)`）[[11]](https://www.varnish-software.com/developers/tutorials/varnish-builtin-vcl/)。
- **响应阶段动态立牌（Hit-for-Miss / Hit-for-Pass）**：当一个原本看似可缓存的 URL 在回源后意外返回了 `Set-Cookie`、`Cache-Control: private / no-store / no-cache`、`Vary: *` 或零 TTL 时，Varnish 内置 VCL 会在 `vcl_backend_response` 中向缓存写入一条特殊的 Hit-for-Miss 占位对象（`set beresp.ttl = 120s; set beresp.uncacheable = true;`），立刻唤醒整个 waitinglist 中全部等待请求并行直通源站；并且在接下来 `120 s` 内后续请求命中该占位符时不再排队加锁，同时仍保留「一旦源站后来改返可缓存响应即可立刻恢复缓存」的灵活性；Fastly VCL 则提供早期同源的 `hit-for-pass` 机制（`vcl_fetch` 中 `return(pass)` 写入标记），同样可立刻唤醒等待队列并发直通源站，但区别在于命中 `hit-for-pass` 的请求在该标记过期前一律强制 `pass` 且不会重新写入缓存 [[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/) [[9]](https://www.fastly.com/documentation/guides/concepts/cache/) [[11]](https://www.varnish-software.com/developers/tutorials/varnish-builtin-vcl/)。
- **NGINX 避免对动态路径全局误开 `proxy_cache_lock`**：NGINX 缺少原生 Hit-for-Miss 占位对象，如果对混合了私有响应的 `location` 开启 `proxy_cache_lock on`，一旦某个路由返回 `Cache-Control: private` 或 `Set-Cookie`，并发请求会反复串行化直至触发 `proxy_cache_lock_timeout`。正确做法是按路由严格切分可缓存静态/公开接口与私有动态接口，或通过 `proxy_cache_bypass` 与 `proxy_no_cache` 显式绕开携带登录态 Cookie 的请求 [[12]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)。

---

## 第 3 章 · `stale-while-revalidate` 与 `stale-if-error`：异步刷新与源站故障续命

即便做好了 L1+L2 两级请求合并与 Hit-for-Miss 防串行，传统同步缓存刷新仍有两个无法回避的体验与韧性短板：其一，每次对象过期瞬间，哪怕只放 1 路请求回源，该 POP 内恰好落在源站耗时 $`L`$ 内的所有前台用户仍要同步干等；其二，一旦中心源站发生短暂 `500/502/503/504` 故障或网络中断，边缘刷新失败后只能向全部正常用户直接透出 5xx 报错。

Mark Nottingham 在 2010 年发布的 RFC 5861（*HTTP Cache-Control Extensions for Stale Content*）用两个轻量级指令优雅地解耦了这两件事（Fastly、Cloudflare 等主流 CDN 均在缓存生命周期控制中原生实现了这两条陈旧响应语义）[[1]](https://datatracker.ietf.org/doc/html/rfc5861) [[8]](https://www.fastly.com/documentation/guides/concepts/cache/stale/)：
- **`stale-while-revalidate=<seconds>`（RFC 5861 §3）**：允许缓存在对象过期后的指定秒数内，立即将已有陈旧副本返回给前台用户，同时在后台异步发起单路条件验证（`If-None-Match` / `If-Modified-Since` [[3]](https://datatracker.ietf.org/doc/html/rfc9110)）或全量刷新；
- **`stale-if-error=<seconds>`（RFC 5861 §4）**：当后台或前台刷新遇到源站错误（包括网络中断、DNS 失败或 `500`、`502`、`503`、`504` HTTP 状态码）时，允许缓存在额外容忍窗口内继续使用已有陈旧副本兜底服务。

### 3.1 算例 3：短 TTL 热点页开启 SWR 将 P99 从 301 ms 压回 8 ms

考虑一个高频更新的新闻首页或实时榜单接口：单 POP 流量 `200 RPS`，边缘内存命中延迟 `8.0 ms`，源站回源耗时 `350.0 ms`（`0.35 s`）。每次 TTL 过期时，在 `0.35 s` 同步回源窗口内会有 `70.0` 个并发前台请求进入合并队列等待源站返回。按 `calc/07.py` 算例 3 对比不同 TTL 下「仅同步合并刷新」与「开启 SWR 异步刷新」的阻塞比例和 P99 延迟：

| 边缘 TTL | 单周期总请求数 | 同步合并每周期阻塞数 | 同步阻塞请求占比 | 同步刷新 P99 延迟 | SWR 异步刷新 P99 |
|---:|---:|---:|---:|---:|---:|
| 5 s | 1,000.0 | 70.0 | 7.000% | 301.14 ms | 8.00 ms |
| 15 s | 3,000.0 | 70.0 | 2.333% | 203.43 ms | 8.00 ms |
| 30 s | 6,000.0 | 70.0 | 1.167% | 56.86 ms | 8.00 ms |
| 60 s | 12,000.0 | 70.0 | 0.583% | 8.00 ms | 8.00 ms |
| 300 s | 60,000.0 | 70.0 | 0.117% | 8.00 ms | 8.00 ms |

![短 TTL 热点页开启 SWR 可将 P99 延迟从 301 ms 压回 8 ms](assets/07-request-coalescing-thundering-herd/fig-05.svg)

图 5 给出了一条非常实用的工程判据：当 TTL 缩短到 `30 s` 以下（尤其 `5–15 s` 的准实时内容）时，同步等待占比突破 `1%`，P99 延迟立刻从个位数毫秒跳升到 `57–301 ms`（最差 `350 ms`）。开启 `Cache-Control: public, max-age=15, stale-while-revalidate=60` 后，只要在 `60 s` 的 SWR 窗口内持续有请求到达并触发后台异步验证，过期后的首条及并发请求都会立即以 `8.0 ms` 拿到陈旧副本（在 Cloudflare 上标记为 `UPDATING` [[14]](https://developers.cloudflare.com/cache/concepts/revalidation/)），前台阻塞数降为 `0`（但按 RFC 5861 §3.1，若流量稀疏超出 SWR 窗口或后台验证未在窗口内完成，后续请求仍会回退为同步阻塞）[[1]](https://datatracker.ietf.org/doc/html/rfc5861) [[22]](https://web.dev/articles/stale-while-revalidate)。

但 SWR 在主流 CDN 和代理上落盘时有三条高频踩坑点：
1. **Cloudflare 上 `s-maxage` 与 `stale-while-revalidate` 的隐式互斥**：Cloudflare 官方文档明确指出，按 RFC 9111 语义，`s-maxage` 隐含了 `proxy-revalidate`（共享缓存过期后未完成再验证不得直接提供陈旧副本）[[2]](https://datatracker.ietf.org/doc/html/rfc9111)；因此在启用 Origin Cache Control 时，如果源站同时返回 `s-maxage=30, stale-while-revalidate=60`，Cloudflare 会禁用 `stale-while-revalidate`，改为前台同步阻塞等待 [[15]](https://developers.cloudflare.com/cache/concepts/cache-control/)。此外，Cloudflare 启用 `Always Online` 功能时同样会忽略 `stale-while-revalidate` 与 `stale-if-error` 指令 [[15]](https://developers.cloudflare.com/cache/concepts/cache-control/)。
2. **NGINX 成对开启后台更新与陈旧响应**：自 NGINX 1.11.10（2017 年发布）起提供 `proxy_cache_background_update on;`，官方文档明确提示需同时允许在更新期间使用陈旧响应——常见做法是在 `proxy_cache_use_stale` 中加入 `updating`（或在源站响应头返回 `stale-while-revalidate`，但响应头优先级低于 `proxy_cache_use_stale` 指令），否则不会向客户端先返回陈旧副本 [[12]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html) [[13]](https://docs.nginx.com/nginx/admin-guide/content-cache/content-caching/)。
3. **Varnish Grace Mode 对应异步刷新**：Varnish 用对象级 `beresp.grace`（默认受运行时参数 `default_grace` 控制）在 TTL 过期后直接返回陈旧对象并由后台线程发起异步回源；如果后端探针标记源站不健康，Varnish 会沿用整个 `grace` 窗口持续托底读流量 [[10]](https://www.varnish.org/docs/users-guide/vcl-grace/)。

下面是一份可直接参考的 NGINX 异步刷新 + 防惊群 + 故障续命配置片段（限定于明确公开可缓存路由）：

```nginx
proxy_cache_path /var/cache/nginx/edge levels=1:2 keys_zone=pub_cache:256m
                 max_size=50g inactive=24h use_temp_path=off;

server {
    location /public-catalog/ {
        # 含登录态 Cookie 或 Authorization 的请求显式绕过缓存与合并锁，防止串行化与串号
        proxy_cache_bypass           $http_authorization $cookie_session;
        proxy_no_cache               $http_authorization $cookie_session;

        proxy_cache                  pub_cache;
        proxy_cache_key              $scheme$host$uri$is_args$args;
        proxy_cache_revalidate       on;
        # 请求合并：根据源站慢请求 P99 合理设定锁超时（避免默认 5s 过早击穿）
        proxy_cache_lock             on;
        proxy_cache_lock_age         8s;
        proxy_cache_lock_timeout     10s;
        # 成对开启：异步后台更新 + 更新中/源站 5xx/超时期间返回陈旧副本
        proxy_cache_background_update on;
        proxy_cache_use_stale        error timeout updating http_500 http_502 http_503 http_504;

        proxy_http_version           1.1;
        proxy_set_header             Connection "";
        proxy_set_header             Host $host;
        proxy_ssl_server_name        on;
        add_header X-Edge-Cache      $upstream_cache_status always;
        proxy_pass                   https://origin_pool;
    }
}
```

### 3.2 算例 5：源站 30 分钟 5xx 故障期 `stale-if-error` 的续命算术

设某内容型站点在边缘已缓存 `85.0%` 的热门读流量（剩余 `15.0%` 为长尾冷对象或不可缓存动态写请求），对象基础 `TTL = 60 s`（在随机时刻发生故障时，已缓存热对象的平均剩余新鲜时长为 `30.0 s`）。当中心源站发生持续 `30 min`（`1,800 s`）的 `502/503` 宕机时，按 `calc/07.py` 算例 5 核算四种 `stale-if-error` 窗口下的全窗可读可用率：

| `stale-if-error` 配置 | 热对象有效覆盖时长 | 30 分钟故障期读可用率 | 故障期不可用占比 | 最大可能数据陈旧度 |
|---|---:|---:|---:|---:|
| `0 s`（关闭陈旧兜底） | 30.0 s | 1.42% | 98.58% | 0.00 min |
| `300 s`（5 分钟） | 330.0 s | 15.58% | 84.42% | 5.00 min |
| `1,800 s`（30 分钟） | 1,800.0 s | 85.00% | 15.00% | 30.00 min |
| `86,400 s`（24 小时） | 1,800.0 s | 85.00% | 15.00% | 30.00 min（最长 24 h） |

![30 分钟源站 5xx 故障期，SIE 可将读可用率从 1.4% 托底至 85%](assets/07-request-coalescing-thundering-herd/fig-07.svg)

图 7 的工程取舍十分清晰：对新闻文章、商品基础详情、帮助中心与配置目录这类「宁可看半小时前旧版、不要看白屏 502」的读路径，应当在 `Cache-Control` 或边缘规则中配置足够覆盖常见源站切流/回滚 RTO 的 `stale-if-error`（如 `1800` 至 `86400` 秒）；但对于实时库存、金融报价、订单支付状态和防超卖校验接口，需显式下发 `stale-if-error=0`（Cloudflare 明确支持通过 `stale-if-error=0` 关闭特定对象的陈旧报错回退 [[15]](https://developers.cloudflare.com/cache/concepts/cache-control/)），防止源站宕机期间继续把过期价格或虚假库存展示给用户造成资损。

---

## 第 4 章 · 齐步过期治理：TTL 抖动、XFetch 概率提前刷新与负缓存护栏

第 1–3 章解决的是「单个热点对象过期瞬间有几千人同时来读」的垂直惊群；生产中还有另一类破坏力同样惊人的水平惊群——批量对象齐步过期。例如：每天整点定时脚本批量刷新的 `10,000` 个类目页、全站一次 `Purge All` 后在 `1 秒` 内同时被重新回填的热点工作集，或者重启中心缓存集群后被同一波流量集中灌入的对象，它们都携带完全一致的 `TTL = 300 s`，每过整整 5 分钟就会在全网同时亮起一片同步回源巨峰。

### 4.1 算例 4：±10% 至 ±20% TTL 抖动削去 98% 以上周期尖峰

对 `10,000` 个基础 `TTL = 300 s` 的批量对象，其长期稳态平均刷新速率仅为 $`10{,}000 / 300 = 33.33\text{ QPS}`$。如果完全不加抖动，所有 `10,000` 个对象在到期那一秒齐步穿透，瞬时回源峰值高达 `10,000.0 QPS`（峰均比高达 `300.0×`）。如果为每个对象在写入缓存时附加均匀随机抖动 $`\mathrm{TTL}_{\mathrm{eff}} = \mathrm{TTL} \cdot (1 + U(-p, +p))`$，将过期事件打散在宽为 $`2 \cdot p \cdot \mathrm{TTL}`$ 的时间窗内（与 AWS Builders' Library 阐述的退避抖动去同步原理同源 [[21]](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)），按 `calc/07.py` 算例 4 可得削峰曲线：

| TTL 均匀抖动幅度 ($`\pm p`$) | 过期分散时间窗 | 过期脉冲峰值回源 QPS | 峰均比（对比 33.33 QPS） | 相对无抖动削峰比例 |
|---|---:|---:|---:|---:|
| 无抖动（0.0%） | 1.0 s | 10,000.00 | 300.0× | 0.00% |
| ±5.0% | 30.0 s | 333.33 | 10.0× | 96.67% |
| ±10.0% | 60.0 s | 166.67 | 5.0× | 98.33% |
| ±20.0% | 120.0 s | 83.33 | 2.5× | 99.17% |
| ±50.0% | 300.0 s | 33.33 | 1.0× | 99.67% |

![±10% 至 ±20% TTL 抖动即可削去 98% 以上齐步过期脉冲](assets/07-request-coalescing-thundering-herd/fig-06.svg)

只需在源站下发 `max-age`（或在边缘计算层重写对象 TTL）时加入微小的 `±10%` 到 `±20%` 均匀抖动，无需任何跨节点锁通信，就能把 `300×` 的周期性回源尖峰直接抹掉 `98.33%–99.17%`。

### 4.2 VLDB 2015 XFetch 概率提前刷新与 404/5xx 负缓存边界

除了给固定 TTL 加抖动，Andrea Vattani、Flavio Chierichetti 与 Keegan Lowenstein 在 VLDB 2015 发表的经典论文 *Optimal Probabilistic Cache Stampede Prevention* 中提出了无需分布式锁、零协调开销的 XFetch（eXponential fetch）概率提前刷新算法 [[5]](https://www.vldb.org/pvldb/vol8/p886-vattani.pdf)。

XFetch 在缓存条目中额外记录上次重新计算该对象花费的时长 $`\delta`$（Delta）以及过期时间戳 $`t_{\mathrm{expiry}}`$。每当一次命中读取到达时，客户端或边缘节点独立采样一个 $`(0, 1]`$ 均匀随机数 $`u`$，若满足：

$$
t_{\mathrm{now}} - \delta \cdot \beta \cdot \ln(u) \ge t_{\mathrm{expiry}}
$$

则在对象尚未真正过期前就提前触发重新计算并覆盖缓存（其中调节参数 $`\beta > 0`$ 默认取 `1.0`；增大 $`\beta`$ 会更早触发刷新以进一步降低惊群概率，代价是略微缩短有效缓存寿命）。该公式的巧妙之处在于两点：越靠近过期时刻、或者重新计算耗时 $`\delta`$ 越昂贵的对象，被提前选中的概率呈指数上升；且在任意高并发速率下都能在无锁前提下以理论最优的方式避免过期瞬间的集体踩踏 [[5]](https://www.vldb.org/pvldb/vol8/p886-vattani.pdf)。

同时，对热点缺失路径（如热门商品下架后返回 `404 Not Found`）的惊群防护，还需在边缘配合短时负缓存（Negative Caching）与并发限流：
- 对确定性 `404`/`410` 静态缺页设置 `10–60 s` 短负缓存，防止爬虫或热点死链持续穿透打爆源站；
- 避免对 `400`/`403`/`500`/`502`/`503`/`504` 设置长公共缓存（如 EDGE-06 所述，会诱发错误状态码缓存投毒 CPDoS）；对短暂 `5xx` 应当依靠 `stale-if-error` 兜底旧副本 + 边缘回源熔断限流，而不是把 `500` 页面缓存给全球用户。

![回源惊群与请求合并上线前六项核验门禁](assets/07-request-coalescing-thundering-herd/fig-09.svg)

---

## 第 5 章 · 公开实测数据与复合故障推演

![从 RFC 5861 到 Facebook Lease 与 XFetch：惊群治理四里程碑](assets/07-request-coalescing-thundering-herd/fig-08.svg)

### 5.1 【公开事件·审计报告】Facebook NSDI 2013 Memcache Thundering Herd 与 Lease 实测削峰

- **背景与发表**：Rajesh Nishtala 等人在 USENIX NSDI 2013 发表 *Scaling Memcache at Facebook*，系统披露了超大规模 Web 架构中高速读写热点键引发的缓存惊群（Thundering Herd）问题 [[6]](https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala)。
- **机制与实测数据**：当某个热点键同时遭遇高频写入失效与海量读取时，每次写入使缓存失效后，成千上万路并发读取立即穿透缓存涌向后端数据库。Facebook 引入了轻量级的 Lease（租约）机制：默认对每个键（per key）每 10 秒仅发放 1 枚 64 位租约令牌给未命中客户端以限流回源并协同回填（窗口内其余请求收到短暂等待通知后再重试，同时令牌校验可阻止过期写入覆写新值）。论文公开的一周生产缓存未命中观测数据显示：未启用 Lease 时，易发惊群键集合的后端数据库峰值查询速率高达 `17K/s`；启用 Lease 限流后，数据库峰值查询速率降至 `1.3K/s`（削峰超过 `13×`）[[6]](https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala)。虽然该观测发生在中心 Memcache 层，但其核心数学结构与边缘 CDN 的 L1/L2 Request Coalescing 高度同构——论文指出数据库通常按峰值负载规划容量，压住失效瞬间的瞬时峰值直接决定了整套系统的生存边界。

### 5.2 【示意】短 TTL 热点惊群叠加私有接口误走合并引发双线雪崩

以下为按机制构造的示意场景，数字为 `calc/07.py` 算例推演结果。

某全球资讯与电商混合平台在重大赛事直播前做了两项边缘变更：1）为了加速实时榜单更新，将赛事首页 `/live/board` 的边缘 `TTL` 从 `60 s` 压低至 `5 s`，且响应头同时写了 `s-maxage=5, stale-while-revalidate=30`（未核验 CDN 在 Origin Cache Control 下 `s-maxage` 对 SWR 的禁用行为），同时仅保留了 120 个 L1 POP 合并而关闭了区域 Origin Shield；2）工程师在自建汇聚层 NGINX 上全局打开了 `proxy_cache_lock on;` 并将 `proxy_cache_lock_timeout` 调大至 `10s`（为覆盖慢查询），却未把携带登录 Cookie 的 `/api/user/card` 排除在外。

- **故障爆发**：开赛瞬间 `/live/board` 流量冲到单 POP `250 RPS`（全网 `30,000 RPS`），因 `s-maxage` 令 SWR 失效，每 5 秒同步刷新一次；120 个 POP 每次过期都向源站弹出 `120` 路同步回源（`300.0 RPS`），加上整点同步发布的 `10,000` 个赛程子页无 TTL 抖动，在整 5 分钟刻度形成 `10,000.0 QPS`（峰均比 `300.0×`）的巨大脉冲，把源站 `RT` 从 `120 ms` 推升至 `350–400 ms` 以上，前台榜单 P99 抬升至 `301–351 ms` 以上并触发大面积 502（因未配 `stale-if-error`，按全站热区占比 `85%`、默认基线 `TTL = 60 s` 测算，30 分钟波动期全站读可用率降至 `1.42%`）。
- **次生串行化雪崩**：与此同时，访问 `/api/user/card` 的登录用户由于响应携带 `Set-Cookie` 不可缓存，却被全局 `proxy_cache_lock on` 锁在等待队列中串行执行，50 路并发时末位用户等待长达 `6,000.0 ms`（放大 `50.0×`），触发客户端超时重试，把汇聚层 worker 连接池彻底耗尽。
- **根治动作**：1）对 `/live/board` 启用 `4` 区域 Origin Shield 实现 L1+L2 两级合并（瞬时并发从 `120` 路压到 `4` 路，较无合并总削峰 `3,000.0×`），将响应头改为 `CDN-Cache-Control: max-age=5, stale-while-revalidate=30, stale-if-error=1800` 并实测确认出现 `UPDATING` 状态，前台 P99 压回 `8.0 ms`；2）对 `10,000` 个批量赛程页加 `±20%` TTL 抖动，回源脉冲从 `10,000 QPS` 直降至 `83.33 QPS`（削峰 `99.17%`）；3）在 NGINX 配置中对携带 `Cookie`/`Authorization` 的 `/api/user/*` 路由显式绕过 `proxy_cache` 与合并锁（并在 Varnish/Fastly 层启用 Hit-for-Miss / Hit-for-Pass），私有接口 P99 立即回落至 `120.0 ms`。

---

## 第 6 章 · Runbook：请求合并、串行化慢请求与 SWR/SIE 排障清单

- [ ] **1. 确认热点路径是否启用 L1+L2 两级请求合并**：在中心源站访问日志按 1 秒窗口聚合同一热点 URL 的回源请求数，对照全局活跃 POP 数 `M` 与区域 Shield 数 `S`；判定：单个热点对象过期瞬间源站 1 秒内收到远超 `S`（甚至逼近或超过 `M`）的并发回源请求时，立即核查 CDN 是否开启了 Request Collapsing 与 Tiered Cache / Origin Shield，并排查是否因未归一化的 Query/Cookie 导致缓存键分裂从而无法合并。
- [ ] **2. 主动压测验证边缘请求合并与 RFC 9211 `collapsed` 状态**：先确认测试参数（或唯一路径段）已纳入缓存键并固定单个边缘节点 IP，对预发环境隔离 URL 发起 20 路并发未命中 `GET` 请求：`u="https://<staging_domain>/public/test?k=collapse-$(date +%s)"; seq 1 20 | xargs -P 20 -I{} curl -sS --resolve "<staging_domain>:443:<edge_ip>" -D - -o /dev/null "$u" | tr -d '\r' | grep -iE '^(http/|cache-status:|x-cache|cf-cache-status|x-edge-result-type)' | sort | uniq -c`；判定：源站日志出现接近 20 条回源记录（而非 1 条）说明请求合并未生效，需开启合并或检查该 URL 是否因参数剥离失效或命中 `pass` / `bypass` 规则。
- [ ] **3. 快速定位「源站很快但边缘 P99 线性放大」的请求串行化故障**：挑一条慢接口固定单边缘节点做单并发 vs 20 并发对比压测：`for n in 1 20; do echo "=== N=$n ==="; seq 1 $n | xargs -P $n -I{} curl -sS --resolve "<staging_domain>:443:<edge_ip>" -o /dev/null -w "%{time_total}\tcode=%{http_code}\tappconnect=%{time_appconnect}\n" -b "session=<test_cookie>" "https://<staging_domain>/api/user/card" | sort -n | tail -n 3; done`；判定：确认状态码均为 `200`、源站单次耗时平稳（如 `120 ms`），但扣除 `appconnect` 握手耗时后 20 并发最大耗时呈近似线性放大（> `5×` 单并发耗时）且响应含 `private`/`no-store`/`Set-Cookie` 时，确诊为不可缓存请求串行化，立即对认证/私有路径开启 `pass` 与 Hit-for-Miss / Hit-for-Pass，或关闭该 `location` 的 `proxy_cache_lock`。
- [ ] **4. 审计 Varnish / Fastly 内置防串行规则是否被自定义 VCL 误覆盖**：检查自定义 `vcl_recv` 与 `vcl_backend_response` 代码是否提前 `return` 跳过了默认 VCL 的 `Cookie`/`Authorization` `pass` 逻辑或 `beresp.uncacheable = true`（Hit-for-Miss / Hit-for-Pass）分支；判定：若自定义逻辑在 `Set-Cookie` 或 `private/no-store` 响应上未设置 `uncacheable`/`hit-for-pass` 直接 `deliver`，立即补回默认防串行分支。
- [ ] **5. 核查 NGINX `proxy_cache_lock` 与后台更新的成对配置**：执行 `sudo nginx -T | grep -vE '^\s*#' | grep -nE '^\s*(server_name|location|proxy_cache_(lock|background_update|use_stale|bypass|no_cache))\b'`（不屏蔽 stderr 以免吞掉权限或语法报错）；判定：同一 `location` 作用域内出现以下任一缺陷即刻修正——1）开了 `proxy_cache_background_update on` 却漏掉 `proxy_cache_use_stale ... updating`（且源站未发 `stale-while-revalidate`）；2）源站慢请求 P99 已超 `5 s` 却仍用默认 `proxy_cache_lock_timeout 5s` / `proxy_cache_lock_age 5s`；3）对含私有会话且无 `proxy_cache_bypass`/`proxy_no_cache` 保护的动态 `location` 误开了 `proxy_cache_lock on`。
- [ ] **6. 验证 `stale-while-revalidate` 是否真实异步生效（排查 `s-maxage` 冲突）**：固定单边缘节点对短 TTL 公开资源连续间隔探测（在 `max-age` 过期前后各测一次），观察过期后首条请求的扣除握手后 TTFB 与状态头：`for i in 1 2 3; do echo "--- #$i ---"; curl -sS --resolve "<domain>:443:<edge_ip>" -D - -o /dev/null -w "code=%{http_code} appconnect=%{time_appconnect} ttfb=%{time_starttransfer}\n" "https://<domain>/live/board" | tr -d '\r' | grep -iE '^(http/|cache-control:|cdn-cache-control:|cloudflare-cdn-cache-control:|surrogate-control:|age:|cf-cache-status:|x-cache|x-edge-cache:|cache-status:|code=)'; sleep <ttl_plus_1>; done`；判定：对象过期后首条请求扣除 `appconnect` 的 TTFB 跳升至源站耗时，且返回 `EXPIRED`/`MISS` 而非 `UPDATING`/`STALE`（或 `Age` 超出 `max-age` 的异步命中）时，优先检查响应头是否同时混用了 `s-maxage` 与 `stale-while-revalidate`（在 Cloudflare Origin Cache Control 下会静默禁用 SWR）或是否误开了 Always Online。
- [ ] **7. 核查批量对象的周期性锯齿回源脉冲（诊断齐步过期）**：在监控面板查看源站 QPS 过去 2 小时的 1 秒粒度曲线；判定：每间隔固定 TTL（如每 `300 s` 或整点）出现峰均比 > `5×` 的尖锐回源毛刺时，检查对应批量发布或缓存写入逻辑，立即加入 `±10%–20%` TTL 均匀抖动（或对高算力热点引入 XFetch 概率提前刷新）。
- [ ] **8. 核查 `stale-if-error` 分级清单（防漏配与防误配）**：对核心读路径与交易/库存路径分别检查 `Cache-Control` / `CDN-Cache-Control` 响应头；判定：1）新闻/目录/静态展示页缺少 `stale-if-error`（源站抖动即全站 5xx）时补配 `1800–86400 s`；2）实时库存、报价、支付与订单状态接口未显式写 `stale-if-error=0` 且边缘存在全局 SIE 兜底时，立即补加 `stale-if-error=0` 与 `private, no-store`。
- [ ] **9. 演练验证源站 503 时的边缘陈旧续命是否真有效**：在预发环境对已缓存热页构造源站强制返回 `503 Service Unavailable`，等待对象 `max-age` 过期后再发起请求：`curl -sS -D - -o /dev/null "https://<staging_domain>/public/hot" | tr -d '\r' | grep -iE '^(http/|cache-control:|cdn-cache-control:|age:|cf-cache-status:|x-cache|x-edge-cache:|cache-status:)'`；判定：在 `stale-if-error` 窗口内返回 `503` 而非 `200 OK` + `STALE` 时，排查边缘错误页拦截规则、Cloudflare `Always Online` 开关，或源站是否返回了 `no-store`/`must-revalidate`/`stale-if-error=0` 导致陈旧副本不可复用。
- [ ] **10. 检查热点 404 缺失路径与 5xx 负缓存护栏**：在源站日志按状态码筛选过去 10 分钟 Top 20 `404` URL 与全部缓存中的 `5xx` 规则；判定：单条死链造成源站 `404` 回源 > `100 QPS` 时开启 `10–60 s` 短时 404 负缓存；若发现任何针对 `500/502/503/504` 的长期公共缓存配置（> `5 s`），立即清零并改由 `stale-if-error` 兜底。
- [ ] **11. 监控源站回源连接池与边缘回源并发上限**：检查边缘向源站池配置的并发连接上限与超时参数（如 NGINX `max_conns`、`proxy_connect_timeout`、`proxy_read_timeout` 及 HTTP/1.1 `keepalive`）；判定：当突发惊群导致源站侧活跃在途连接（`ESTABLISHED`）逼近源站 `max_connections` 的 `70%` 时，在边缘开启回源并发熔断（超出阈值对可读路径优先降级返陈旧副本或静态兜底页），防止源站连接池打满；若边缘侧 `TIME_WAIT` 逼近本机临时端口池（`ip_local_port_range`）上限，则优先核查 upstream keepalive 是否失效。
- [ ] **12. 线上突发回源惊群的 3 分钟止血顺序**：1）先检查边缘监控区分「单热点过期惊群」「批量齐步过期」还是「私有请求串行化」；2）若为单热点/批量惊群导致源站 5xx 占比跳升，立即在边缘临时拉长该前缀的 `stale-if-error` 与 `stale-while-revalidate`（或临时开启边缘静态兜底）止住源站失血；3）确认 Origin Shield / L2 Tiered Cache 处于健康启用状态，对异常回源前缀施加阶梯 TTL 抖动；4）若为串行化慢请求，立刻把对应动态前缀切换为 `pass`/`bypass` 并回滚最近的 `proxy_cache_lock` 变更。

---

## 延伸阅读

- [EDGE-05｜缓存与源站防线｜多层 CDN 缓存与 Origin Shield：命中率退化放大、淘汰算法与源站保护护栏](./05-multi-tier-cache-origin-shield.md) — L1/L2 多层缓存拓扑选址、单点 Shield 故障兜底与 `CDN-Cache-Control`。
- [EDGE-06｜缓存与源站防线｜缓存键设计与缓存投毒防线：查询参数爆炸、Vary 碎片化与 Web Cache Deception](./06-cache-key-vary-poisoning.md) — 缓存键分裂导致请求无法合并的根因，以及 `5xx` 缓存投毒风险边界。
- [EDGE-08｜缓存与源站防线｜全局瞬时失效与版本化缓存：Purge 广播一致性、Surrogate-Key 级联与不可变资产策略](./08-global-purge-cache-invalidation.md) — 全站 `Purge All` 诱发全球齐步惊群的规避与不可变资产策略。
- [EDGE-14｜端侧与移动韧性｜端侧重试、熔断与优雅降级：客户端重试风暴、本地退避抖动与首屏静态兜底开关](./14-client-retry-backoff-degradation.md) — 串行化超时引发客户端同步重试的亚稳态放大治理。
- [SRE-Data · 缓存击穿、穿透与分布式锁](https://zyaochen.github.io/sre-data/) — 中心机房 Redis / Memcached 层的 Lease、互斥锁与防击穿设计。
- [SRE-Control · 过载保护、并发限流与回源背压](https://zyaochen.github.io/sre-control/) — 源站入口并发准入控制与自适应限流理论。

---

## 参考文献

[1] M. Nottingham. RFC 5861: HTTP Cache-Control Extensions for Stale Content, Independent Submission (2010) [https://datatracker.ietf.org/doc/html/rfc5861](https://datatracker.ietf.org/doc/html/rfc5861)

[2] R. Fielding, M. Nottingham, J. Reschke. RFC 9111: HTTP Caching, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9111](https://datatracker.ietf.org/doc/html/rfc9111)

[3] R. Fielding, M. Nottingham, J. Reschke. RFC 9110: HTTP Semantics, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

[4] M. Nottingham. RFC 9211: The Cache-Status HTTP Response Header Field, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9211](https://datatracker.ietf.org/doc/html/rfc9211)

[5] Andrea Vattani, Flavio Chierichetti, Keegan Lowenstein. Optimal Probabilistic Cache Stampede Prevention, Proceedings of the VLDB Endowment (2015) [https://www.vldb.org/pvldb/vol8/p886-vattani.pdf](https://www.vldb.org/pvldb/vol8/p886-vattani.pdf)

[6] Rajesh Nishtala, Hans Fugal, Steven Grimm, Marc Kwiatkowski, Herman Lee, Harry C. Li, Ryan McElroy, Mike Paleczny, Daniel Peek, Paul Saab, David Stafford, Tony Tung, Venkateshwaran Venkataramani. Scaling Memcache at Facebook, USENIX NSDI (2013) [https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala](https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala)

[7] Fastly. Request collapsing — Fastly Documentation (2026) [https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/)

[8] Fastly. Lifetime and revalidation — Fastly Documentation (2026) [https://www.fastly.com/documentation/guides/concepts/cache/stale/](https://www.fastly.com/documentation/guides/concepts/cache/stale/)

[9] Fastly. Caching content with Fastly — Fastly Documentation (2026) [https://www.fastly.com/documentation/guides/concepts/cache/](https://www.fastly.com/documentation/guides/concepts/cache/)

[10] Varnish Cache. Grace mode and keep — Varnish Users Guide (2026) [https://www.varnish.org/docs/users-guide/vcl-grace/](https://www.varnish.org/docs/users-guide/vcl-grace/)

[11] Varnish Software. Varnish built-in VCL (Varnish Cache 6.0 LTS) — Developer Portal (2026) [https://www.varnish-software.com/developers/tutorials/varnish-builtin-vcl/](https://www.varnish-software.com/developers/tutorials/varnish-builtin-vcl/)

[12] NGINX. Module ngx_http_proxy_module Documentation (2026) [https://nginx.org/en/docs/http/ngx_http_proxy_module.html](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)

[13] F5 / NGINX. NGINX Content Caching — Admin Guide (2026) [https://docs.nginx.com/nginx/admin-guide/content-cache/content-caching/](https://docs.nginx.com/nginx/admin-guide/content-cache/content-caching/)

[14] Cloudflare. Revalidation — Cloudflare Cache (CDN) Documentation (2026) [https://developers.cloudflare.com/cache/concepts/revalidation/](https://developers.cloudflare.com/cache/concepts/revalidation/)

[15] Cloudflare. Origin Cache Control — Cloudflare Cache (CDN) Documentation (2026) [https://developers.cloudflare.com/cache/concepts/cache-control/](https://developers.cloudflare.com/cache/concepts/cache-control/)

[16] Cloudflare. Tiered Cache — Cloudflare Cache (CDN) Documentation (2026) [https://developers.cloudflare.com/cache/how-to/tiered-cache/](https://developers.cloudflare.com/cache/how-to/tiered-cache/)

[17] Amazon Web Services. Request and response behavior for custom origins (Simultaneous requests / Request collapsing) — Amazon CloudFront Developer Guide (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RequestAndResponseBehaviorCustomOrigin.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RequestAndResponseBehaviorCustomOrigin.html)

[18] Amazon Web Services. Use Amazon CloudFront Origin Shield — Amazon CloudFront Developer Guide (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html)

[19] Apache Traffic Server. HTTP Proxy Caching — Administrator's Guide (2026) [https://docs.trafficserver.apache.org/en/latest/admin-guide/configuration/cache-basics.en.html](https://docs.trafficserver.apache.org/en/latest/admin-guide/configuration/cache-basics.en.html)

[20] Squid Cache. collapsed_forwarding Configuration Directive (2026) [https://www.squid-cache.org/Doc/config/collapsed_forwarding/](https://www.squid-cache.org/Doc/config/collapsed_forwarding/)

[21] Marc Brooker (AWS Builders' Library). Timeouts, retries, and backoff with jitter (2019) [https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)

[22] Jeff Posnick (web.dev). Keeping things fresh with stale-while-revalidate (2019) [https://web.dev/articles/stale-while-revalidate](https://web.dev/articles/stale-while-revalidate)

---

上一篇：[EDGE-06｜缓存与源站防线｜缓存键设计与缓存投毒防线：查询参数爆炸、Vary 碎片化与 Web Cache Deception](./06-cache-key-vary-poisoning.md) · [目录](./README.md) · 下一篇：[EDGE-08｜缓存与源站防线｜全局瞬时失效与版本化缓存：Purge 广播一致性、Surrogate-Key 级联与不可变资产策略](./08-global-purge-cache-invalidation.md)
