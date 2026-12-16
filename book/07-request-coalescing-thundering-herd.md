# EDGE-07｜缓存与源站防线｜请求合并与回源惊群治理：Collapsed Forwarding、stale-while-revalidate 与热点失效防雪崩

> **核心主张**：热点对象在边缘过期后，多路并发未命中会同时涌向中心源站形成回源惊群（Cache Stampede / Thundering Herd）。抑制惊群需要把 TTL 抖动错峰、`stale-while-revalidate` 异步刷新、L1+L2 两级请求合并、Hit-for-Miss 防串行化与 `stale-if-error` 故障兜底串联起来，缺任何一环都会在高峰期过载源站，或把私有接口 P99 拖成数秒长队。
>
> **问题边界**：本篇拆解全球边缘缓存失效引发的四类高发故障——多 POP 热点过期并发放大、不可缓存动态响应误入合并队列引发的请求串行化、短 TTL 同步刷新导致的 P99 抖动，以及批量对象同步过期的周期回源脉冲。

## 核心结论

- **单层合并随 POP 数量线性放大，L1+L2 两级合并才能把惊群压到个位数**：按 Little 定律，热点对象在单 POP 到达率 `250 RPS`、源站耗时 `400 ms` 时，单 POP 并发未命中达 `100` 路。全网 `120` 个 POP 叠加就是 `12,000` 路并发回源，峰值达 `30,000 RPS`。开启 L1 边缘请求合并（Collapsed Forwarding）可将回源并发压缩 `100.0×` 至 `120` 路，但 POP 数量翻倍时源站承压也会翻倍。叠加 `4` 个区域 Origin Shield 或单全局 Shield 做 L2 二级合并后，源站瞬时并发降至 `4` 路或 `1` 路，总削峰 `3,000.0×` 至 `12,000.0×`（见算例 1）[[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/) [[16]](https://developers.cloudflare.com/cache/how-to/tiered-cache/) [[18]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html)。
- **请求合并最危险的副作用在于不可缓存响应触发的请求串行化（Request Serialization）**：边缘对同一 URL 的并发请求加锁合并后，若源站返回 `Set-Cookie` 或 `Cache-Control: private / no-store`，排队中的后续请求无法复用该响应，只能逐个唤醒回源 [[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/)。在单次源站耗时 `120 ms`、同 POP 并发 `50` 路的模型中，缺乏 Hit-for-Miss 或 Hit-for-Pass 保护会把最差延迟放大 `50.0×` 至 `6,000.0 ms`，均值升至 `3,060.0 ms`。启用 `pass` 或 Varnish Hit-for-Miss（`beresp.uncacheable = true`，默认 `120 s` TTL）后，延迟回到 `120.0 ms`，尾延迟削减 `98.0%`（见算例 2）[[11]](https://www.varnish-software.com/developers/tutorials/varnish-builtin-vcl/)。
- **`stale-while-revalidate` 可消除过期窗口内的同步等待，但需避开 `s-maxage` 语义冲突与 NGINX 配置遗漏**：在单 POP `200 RPS`、边缘命中 `8 ms`、源站耗时 `350 ms` 的短 TTL 热点页上，即使开了请求合并，每次过期仍有 `70.0` 个前台请求被同步阻塞。TTL 为 `5 s` 或 `15 s` 时，阻塞占比达 `7.00%` 与 `2.333%`，P99 被抬至 `301.14 ms` 与 `203.43 ms`。配置 RFC 5861 `stale-while-revalidate` 后，只要窗口内持续有请求触发后台刷新，前台即可无阻塞返回陈旧副本，Cloudflare 日志记为 `UPDATING`，P99 稳在 `8.0 ms`（见算例 3）[[1]](https://datatracker.ietf.org/doc/html/rfc5861) [[14]](https://developers.cloudflare.com/cache/concepts/revalidation/)。落地有两处常见陷阱。一是在 Cloudflare 开启 Origin Cache Control 时，响应同带 `s-maxage` 会按 RFC 9111 隐含 `proxy-revalidate`，导致 SWR 被静默禁用 [[15]](https://developers.cloudflare.com/cache/concepts/cache-control/)。二是 NGINX 开启 `proxy_cache_background_update on`（1.11.10 引入）后，必须配套 `proxy_cache_use_stale updating` 或响应头 `stale-while-revalidate` 允许更新期返回陈旧副本，否则不会触发异步刷新 [[12]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)。
- **批量对象过期靠 TTL 抖动与 XFetch 错峰，源站 5xx 故障靠 `stale-if-error` 兜底**：对 `10,000` 个定时发布、`TTL = 300 s` 的对象，无抖动同步过期会形成 `10,000.0 QPS`（峰均比 `300.0×`）的回源尖峰。叠加 `±10%` 或 `±20%` 均匀抖动后，峰值分别压至 `166.67 QPS`（削峰 `98.33%`）与 `83.33 QPS`（削峰 `99.17%`，见算例 4）[[21]](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)。在源站持续 `30 min` 的 `500/502/503/504` 故障期（热区缓存占比 `85%`、默认 TTL `60 s`），未配 `stale-if-error` 时整窗读可用率仅 `1.42%`。配置 `stale-if-error=1800` 以上可将读可用率维持在 `85.00%`；价格、库存、支付等强时效接口则应显式下发 `stale-if-error=0`（见算例 5）[[1]](https://datatracker.ietf.org/doc/html/rfc5861) [[15]](https://developers.cloudflare.com/cache/concepts/cache-control/)。

从全书四个工程维度看，本篇在路由与收敛层说明多 POP 并发如何经 L1 与 L2 Shield 分层汇聚收拢全局回源扇出。在命中与护源层定量刻画请求合并、TTL 抖动与 XFetch 提前刷新对源站并发尖峰的抑制效果。在端网与体验层拆解不可缓存串行化与同步过期等待对 P99 尾延迟的放大机理，并以 SWR 和 Hit-for-Miss 消除前台卡顿。在经济与韧性层用 RFC 5861 `stale-if-error` 分级兜底和 RFC 9211 `Cache-Status` `collapsed` 参数建立可验证的抗惊群发布基线。

![防回源惊群需靠错峰、异步刷新、两级合并与陈旧兜底四层协作](assets/07-request-coalescing-thundering-herd/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 热点过期为何过载源站、为何单层合并仍不够 | Little 定律、L1/L2 Collapsed Forwarding、Origin Shield | Fastly Shielding、CloudFront Origin Shield |
| 第 2 章 | 开启合并后动态接口 P99 为何放大到数秒 | 请求串行化、Varnish Hit-for-Miss、Fastly Hit-for-Pass、NGINX 锁超时 | Varnish VCL、Fastly VCL、NGINX |
| 第 3 章 | 如何消除热点刷新卡顿并在源站 5xx 时保活读流量 | RFC 5861 SWR / SIE、`s-maxage` 语义冲突、NGINX 后台更新 | `Cache-Control`、Cloudflare Revalidation |
| 第 4 章 | 整点批量上架或重启缓存后为何周期性锯齿过载 | TTL 均匀抖动、VLDB 2015 XFetch 概率提前刷新、负缓存边界 | 边缘脚本、应用层抖动算法 |
| 第 5 章 | 大规模缓存惊群实测削峰效果与复合故障如何演化 | Facebook NSDI 2013 Lease 实测与热页/私有页复合示意推演 | USENIX NSDI 2013、RFC 9211 |
| 第 6 章 | 值班排查惊群尖峰、串行化慢请求或 SWR 失效怎么做 | 12 项量化检查清单与可复现并发探测命令 | `curl`、RFC 9211 `Cache-Status`、日志查询 |

---

## 第 1 章 · 回源惊群机理与两级 Collapsed Forwarding 削峰算术

当高并发热门对象（如体育决赛比分页、大促主会场 JSON 或突发新闻首页）的 `max-age` 在全球边缘节点到期时，缓存从热命中退回未命中。此时，所有落在单次源站处理时长 $`L`$ 内的并发请求都会判定缓存失效。若缺少协调机制，边缘代理会把这批未命中请求原封不动地透传回中心源站，形成回源惊群（Cache Stampede，亦称 Thundering Herd 或 Dog-pile Effect）。

### 1.1 算例 1：从 12,000 路并发到 1 路回源的两级合并削峰

设一个全球站点拥有 $`M = 120`$ 个活跃边缘 POP，某一热点对象在每个 POP 的到达速率为 $`r = 250\text{ RPS}`$（全网合计 $`30{,}000\text{ RPS}`$），源站生成并返回该对象的平均响应时间为 $`L = 0.4\text{ s}`$（`400 ms`）。按排队论中的 Little 定律，在源站返回首个新副本前的 $`0.4\text{ s}`$ 空窗期内，单个 POP 累积的在途未命中请求数为：

$$
C_{\mathrm{pop}} = r \cdot L = 250 \times 0.4 = 100\text{ 路}
$$

如果边缘和汇聚层没有合并机制，全球 `120` 个 POP 将在同一 `400 ms` 窗口内向源站发出 $`M \cdot C_{\mathrm{pop}} = 12{,}000`$ 路在途并发请求，瞬时峰值达 `30,000.0 RPS`。源站处理 `12,000` 路并发时，CPU 争抢和数据库连接池耗尽会把响应时间 $`L`$ 从 `0.4 s` 拉长到数秒。空窗期进一步拉长并吸纳更多未命中请求，引发正反馈级联过载。

请求合并（Request Coalescing / Collapsed Forwarding）的机制是同键加锁、单路回源、结果广播。同一边缘节点收到针对同一缓存键的多路并发未命中时，仅放行第 1 路请求回源，其余并发请求挂入内存等待队列（Waitinglist）。待第 1 路拿到可缓存响应并写入缓存后，节点一次性把响应副本分发给队列中全部等待者 [[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/) [[9]](https://www.fastly.com/documentation/guides/concepts/cache/) [[17]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RequestAndResponseBehaviorCustomOrigin.html)。主流代理实现包括 Squid 的 `collapsed_forwarding` [[20]](https://www.squid-cache.org/Doc/config/collapsed_forwarding/)、Apache Traffic Server 的 Read-While-Writer 与 `open_read_retry` [[19]](https://docs.trafficserver.apache.org/en/latest/admin-guide/configuration/cache-basics.en.html)、NGINX 的 `proxy_cache_lock` [[12]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)，以及 Fastly、Cloudflare 与 AWS CloudFront 默认启用的边缘请求合并 [[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/) [[17]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RequestAndResponseBehaviorCustomOrigin.html)。

按 `calc/07.py` 算例 1 对比四种合并拓扑在热点过期时刻的源站峰值承压：

| 合并拓扑模式 | 源站瞬时并发回源数 | 源站峰值回源速率 | 相对无合并削峰倍数 | 回源并发削减比例 |
|---|---:|---:|---:|---:|
| 无请求合并（全量穿透） | 12,000.0 路 | 30,000.0 RPS | 1.0× | 0.00% |
| 仅 L1 边缘合并（120 POP） | 120.0 路 | 300.0 RPS | 100.0× | 99.00% |
| L1 + 4 区域 Origin Shield | 4.0 路 | 10.0 RPS | 3,000.0× | 99.97% |
| L1 + 单全局 Origin Shield | 1.0 路 | 2.5 RPS | 12,000.0× | 99.99% |

![两级请求合并可将 12,000 路惊群并发压至 1–4 路回源](assets/07-request-coalescing-thundering-herd/fig-02.svg)

图 2 揭示了一条常被低估的容量规律：只做 L1 单层合并时，源站的惊群并发与边缘 POP 数量成正比。当 CDN 供应商把全球 POP 从 60 个扩建到 250 个，或业务接入多商 CDN 时，单个热点对象过期就会从全球弹出数百路同步回源。若同一秒有 20 个热点对象同时过期，中心源站立刻面对数千路同步重计算。引入区域 L2 Origin Shield 做二级合并后，常见实现包括 Cloudflare Tiered Cache [[16]](https://developers.cloudflare.com/cache/how-to/tiered-cache/)、AWS CloudFront Origin Shield [[18]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html) 和 Fastly Shielding [[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/)。在缓存键一致且 Shield 健康的前提下，无论边缘扩展到多少个 L1 POP，单对象过期时的源站并发都稳定收敛在 L2 Shield 数量级别，例如 `4` 路或 `1` 路。

### 1.2 合并日志归因与锁超时逃逸边界

线上排查合并是否生效，要区分不同 CDN 的日志口径：
- **AWS CloudFront**：对共享同一缓存键的并发请求自动执行 Request Collapsing。在访问日志的 `x-edge-result-type` 字段中，第 1 路真正回源的请求记为 `Miss`，其余被合并复用该次响应的并发请求记为 `Hit` [[17]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RequestAndResponseBehaviorCustomOrigin.html)。如果请求携带了未剥离的追踪参数或 Cookie，缓存键发生分裂，CloudFront 不会合并，日志会呈现成片 `Miss`。
- **RFC 9211 `Cache-Status` 标准参数**：规范定义了布尔参数 `collapsed`，用于明示当前请求在回源转发前与另一路在途请求发生了合并，例如响应头 `Cache-Status: edge-pop; fwd=miss; collapsed; stored` [[4]](https://datatracker.ietf.org/doc/html/rfc9211)。
- **NGINX `proxy_cache_lock_timeout` 与 `proxy_cache_lock_age` 超时边界**：NGINX 的 `proxy_cache_lock` 默认为 `off`，显式开启后有两个关键超时参数，默认值均为 `5s` [[12]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)。第 1 路回源耗时超过 `proxy_cache_lock_age`（默认 `5s`，NGINX 1.7.8 引入）时，NGINX 会再放行 1 路探针回源，避免首路卡死拖垮全部队列。等待请求自身排队超过 `proxy_cache_lock_timeout`（默认 `5s`）时，该请求会直接解锁穿透回源，且本次响应不写入缓存。如果源站慢接口 P99 耗时超过 `5 s` 却保留默认锁参数，高峰期锁会集体超时失效，把等待队列集中放进源站。

---

## 第 2 章 · 不可缓存响应触发请求合并串行化与防串行原语

请求合并在生产中引发副作用，最常见的根源是将不可缓存流量拉进等待队列，引发请求串行化（Request Serialization）[[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/)。

### 2.1 算例 2：无 Hit-for-Miss 时 50 并发延迟放大 50 倍至 6,000 ms

考虑一个高发故障场景：某动态商品详情或用户会话接口 `/api/me/feed` 未在边缘请求阶段声明绕过缓存（`pass`）。边缘代理把同时到达的 `N` 个请求按相同 URL 键放入合并等待队列，只放第 1 个请求回源。`120 ms` 后源站返回响应，但响应头带有 `Cache-Control: private, no-store` 或 `Set-Cookie`，无法存入共享缓存。此时边缘无法用第 1 个响应满足队列里的第 2 至第 `N` 个请求。如果未写入短时不可缓存标记，第 2 个请求出队后再单独加锁回源 `120 ms`，第 3 个请求等第 2 个完成后再回源 `120 ms`。原本可并行在 `120 ms` 内完成的 `N` 个独立请求，被迫排成首尾相接的单车道长队。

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

图 3 解释了一类容易误判的线上慢查询现象：源站监控一切正常，单次处理稳定在 `120 ms` 且 CPU 负载很低，但终端和边缘日志里的接口 P99 放大到 `3,000–6,000 ms` 甚至触发 504 超时。根因正是边缘代理把不可缓存响应锁在了合并队列里逐个放行。

### 2.2 Varnish Hit-for-Miss、Fastly Hit-for-Pass 与 NGINX 防串行工程配置

为了兼顾可缓存热对象合并护源与不可缓存对象并发直通，主流边缘缓存代理都提供了专门的反串行原语：

![主流边缘代理的请求合并、防串行与异步刷新原语对照](assets/07-request-coalescing-thundering-herd/fig-04.svg)

- **请求阶段前置绕过（Pass on Request）**：凡确定为私有动态路由（如 `/api/checkout`、`/account/*`）或携带登录 Cookie、`Authorization` 头的请求，在查缓存前直接走 `pass` 绕过合并锁。Varnish 6.0 LTS 内置 VCL 采用这一保守策略：非 `GET`/`HEAD` 标准方法（如 `POST`/`PUT`/`DELETE`）或携带 `Authorization`/`Cookie` 的请求默认 `return (pass)`，非标准方法则 `return (pipe)` [[11]](https://www.varnish-software.com/developers/tutorials/varnish-builtin-vcl/)。
- **响应阶段动态立牌（Hit-for-Miss / Hit-for-Pass）**：当看似可缓存的 URL 回源后意外返回 `Set-Cookie`、`Cache-Control: private / no-store / no-cache`、`Vary: *` 或零 TTL 时，Varnish 内置 VCL 会在 `vcl_backend_response` 中写入一条 Hit-for-Miss 占位对象，即 `set beresp.ttl = 120s; set beresp.uncacheable = true;`。该操作立刻唤醒 waitinglist 中全部等待请求并发直通源站。在接下来的 `120 s` 内，后续请求命中占位符时不再加锁排队；一旦源站恢复返回可缓存响应，也能立刻重新写入缓存。Fastly VCL 则提供同源的 `hit-for-pass` 机制，在 `vcl_fetch` 中用 `return(pass)` 写入标记并唤醒等待队列。区别在于，命中 `hit-for-pass` 的请求在标记过期前一律强制 `pass`，不会在过期前重新写入缓存 [[7]](https://www.fastly.com/documentation/guides/concepts/cache/request-collapsing/) [[9]](https://www.fastly.com/documentation/guides/concepts/cache/) [[11]](https://www.varnish-software.com/developers/tutorials/varnish-builtin-vcl/)。
- **NGINX 避免对动态路径全局误开 `proxy_cache_lock`**：NGINX 缺少原生 Hit-for-Miss 占位对象。若对混合了私有响应的 `location` 开启 `proxy_cache_lock on`，一旦某条路由返回 `Cache-Control: private` 或 `Set-Cookie`，并发请求会反复串行化直至触发 `proxy_cache_lock_timeout`。工程上应按路由严格切分公开可缓存接口与私有动态接口，并通过 `proxy_cache_bypass` 与 `proxy_no_cache` 显式绕开携带登录态 Cookie 的请求 [[12]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)。

---

## 第 3 章 · `stale-while-revalidate` 异步刷新与 `stale-if-error` 故障兜底

即使做好了 L1+L2 两级请求合并与 Hit-for-Miss 防串行，同步缓存刷新仍有两块体验与韧性短板。其一，对象过期后，即便只放 1 路请求回源，该 POP 内落在源站耗时 $`L`$ 内的所有前台用户仍要同步等待。其二，中心源站出现短暂 `500/502/503/504` 故障或网络中断时，边缘刷新失败后只能把 5xx 错误透传给正常用户。

Mark Nottingham 在 2010 年发布的 RFC 5861（HTTP Cache-Control Extensions for Stale Content）用两个扩展指令把这两件事解耦，Fastly、Cloudflare 等主流 CDN 均原生实现了这两条陈旧响应语义 [[1]](https://datatracker.ietf.org/doc/html/rfc5861) [[8]](https://www.fastly.com/documentation/guides/concepts/cache/stale/)：
- **`stale-while-revalidate=<seconds>`（RFC 5861 §3）**：允许缓存在对象过期后的指定秒数内，立即将已有陈旧副本返回给前台用户，同时在后台异步发起单路条件验证（`If-None-Match` / `If-Modified-Since` [[3]](https://datatracker.ietf.org/doc/html/rfc9110)）或全量刷新；
- **`stale-if-error=<seconds>`（RFC 5861 §4）**：当后台或前台刷新遇到源站错误（包括网络中断、DNS 失败或 `500`、`502`、`503`、`504` 状态码）时，允许缓存在额外容忍窗口内继续返回已有陈旧副本兜底服务。

### 3.1 算例 3：短 TTL 热点页开启 SWR 将 P99 从 301 ms 压回 8 ms

考虑一个高频更新的新闻首页或实时榜单接口：单 POP 流量 `200 RPS`，边缘内存命中延迟 `8.0 ms`，源站回源耗时 `350.0 ms`（`0.35 s`）。每次 TTL 过期时，在 `0.35 s` 同步回源窗口内会有 `70.0` 个并发前台请求进入合并队列等待源站返回。按 `calc/07.py` 算例 3 对比不同 TTL 下同步合并刷新与 SWR 异步刷新的阻塞比例和 P99 延迟：

| 边缘 TTL | 单周期总请求数 | 同步合并每周期阻塞数 | 同步阻塞请求占比 | 同步刷新 P99 延迟 | SWR 异步刷新 P99 |
|---:|---:|---:|---:|---:|---:|
| 5 s | 1,000.0 | 70.0 | 7.000% | 301.14 ms | 8.00 ms |
| 15 s | 3,000.0 | 70.0 | 2.333% | 203.43 ms | 8.00 ms |
| 30 s | 6,000.0 | 70.0 | 1.167% | 56.86 ms | 8.00 ms |
| 60 s | 12,000.0 | 70.0 | 0.583% | 8.00 ms | 8.00 ms |
| 300 s | 60,000.0 | 70.0 | 0.117% | 8.00 ms | 8.00 ms |

![短 TTL 热点页开启 SWR 可将 P99 延迟从 301 ms 压回 8 ms](assets/07-request-coalescing-thundering-herd/fig-05.svg)

图 5 给出了一条明确的工程判据：当 TTL 缩至 `30 s` 以下（尤其是 `5–15 s` 的准实时内容）时，同步等待占比突破 `1%`，P99 延迟立刻从个位数毫秒跳升到 `57–301 ms`，最差达 `350 ms`。配置 `Cache-Control: public, max-age=15, stale-while-revalidate=60` 后，只要 `60 s` SWR 窗口内持续有请求到达并触发后台异步验证，过期后的首条及并发请求都会立即以 `8.0 ms` 拿到陈旧副本，Cloudflare 日志中标记为 `UPDATING` [[14]](https://developers.cloudflare.com/cache/concepts/revalidation/)，前台阻塞数降为 `0`。按 RFC 5861 §3.1，若流量稀疏超出 SWR 窗口或后台验证未在窗口内完成，后续请求仍会回退为同步阻塞 [[1]](https://datatracker.ietf.org/doc/html/rfc5861) [[22]](https://web.dev/articles/stale-while-revalidate)。

在主流 CDN 和代理上落地 SWR 时，需留意三条常见陷阱：
1. **Cloudflare 上 `s-maxage` 与 `stale-while-revalidate` 的隐式互斥**：按 RFC 9111 语义，`s-maxage` 隐含 `proxy-revalidate`，要求共享缓存过期后未完成再验证不得直接提供陈旧副本 [[2]](https://datatracker.ietf.org/doc/html/rfc9111)。因此 Cloudflare 官方文档指出，启用 Origin Cache Control 时，若源站同时返回 `s-maxage=30, stale-while-revalidate=60`，Cloudflare 会禁用 `stale-while-revalidate`，改为前台同步阻塞等待 [[15]](https://developers.cloudflare.com/cache/concepts/cache-control/)。此外，Cloudflare 启用 `Always Online` 功能时同样会忽略 `stale-while-revalidate` 与 `stale-if-error` 指令 [[15]](https://developers.cloudflare.com/cache/concepts/cache-control/)。
2. **NGINX 成对开启后台更新与陈旧响应**：NGINX 自 1.11.10（2017 年发布）起提供 `proxy_cache_background_update on;`。官方文档提示需同时允许在更新期间使用陈旧响应，常见做法是在 `proxy_cache_use_stale` 中加入 `updating`，或由源站返回 `stale-while-revalidate` 响应头，且响应头优先级低于 `proxy_cache_use_stale` 指令；否则不会向客户端先返回陈旧副本 [[12]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html) [[13]](https://docs.nginx.com/nginx/admin-guide/content-cache/content-caching/)。
3. **Varnish Grace Mode 对应异步刷新**：Varnish 用对象级 `beresp.grace`（默认受运行时参数 `default_grace` 控制）在 TTL 过期后直接返回陈旧对象并由后台线程发起异步回源。如果后端探针标记源站不健康，Varnish 会沿用整个 `grace` 窗口持续兜底读流量 [[10]](https://www.varnish.org/docs/users-guide/vcl-grace/)。

下面是一份可直接参考的 NGINX 异步刷新、请求合并与故障兜底配置片段（限定于明确公开可缓存路由）：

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

### 3.2 算例 5：源站 30 分钟 5xx 故障期 `stale-if-error` 的可用率测算

设某内容型站点在边缘已缓存 `85.0%` 的热门读流量，其余 `15.0%` 为长尾冷对象或不可缓存动态写请求。对象基础 `TTL = 60 s`，随机时刻发生故障时已缓存热对象的平均剩余新鲜时长为 `30.0 s`。当中心源站发生持续 `30 min`（`1,800 s`）的 `502/503` 宕机时，按 `calc/07.py` 算例 5 核算四种 `stale-if-error` 窗口下的全窗可读可用率：

| `stale-if-error` 配置 | 热对象有效覆盖时长 | 30 分钟故障期读可用率 | 故障期不可用占比 | 最大可能数据陈旧度 |
|---|---:|---:|---:|---:|
| `0 s`（关闭陈旧兜底） | 30.0 s | 1.42% | 98.58% | 0.00 min |
| `300 s`（5 分钟） | 330.0 s | 15.58% | 84.42% | 5.00 min |
| `1,800 s`（30 分钟） | 1,800.0 s | 85.00% | 15.00% | 30.00 min |
| `86,400 s`（24 小时） | 1,800.0 s | 85.00% | 15.00% | 30.00 min（最长 24 h） |

![30 分钟源站 5xx 故障期，SIE 可将读可用率从 1.4% 托底至 85%](assets/07-request-coalescing-thundering-herd/fig-07.svg)

图 7 的工程取舍清晰：对新闻文章、商品基础详情、帮助中心与配置目录这类容许短时旧版的读路径，应在 `Cache-Control` 或边缘规则中配置能覆盖常见源站切流与回滚 RTO 的 `stale-if-error`（如 `1800` 至 `86400` 秒）。但对于实时库存、金融报价、订单支付状态和防超卖校验接口，应显式下发 `stale-if-error=0`。Cloudflare 支持通过 `stale-if-error=0` 关闭特定对象的陈旧报错回退 [[15]](https://developers.cloudflare.com/cache/concepts/cache-control/)，防止源站宕机期间继续向用户展示过期价格或虚假库存。

---

## 第 4 章 · 批量同步过期治理：TTL 抖动、XFetch 提前刷新与负缓存边界

前几章解决的是单个热点对象过期后并发读取引发的垂直惊群。生产中还有另一类破坏力相当的水平惊群：批量对象同步过期。典型场景包括整点定时脚本批量刷新的 `10,000` 个类目页、全站一次 `Purge All` 后在 `1 秒` 内同时重新回填的热点工作集，以及重启中心缓存集群后被同一波流量灌入的对象。它们携带相同的 `TTL = 300 s`，每过 5 分钟就会在全网同时产生一片同步回源脉冲。

### 4.1 算例 4：±10% 至 ±20% TTL 抖动削去 98% 以上周期尖峰

对 `10,000` 个基础 `TTL = 300 s` 的批量对象，其长期稳态平均刷新速率仅为 $`10{,}000 / 300 = 33.33\text{ QPS}`$。若不加抖动，全部 `10,000` 个对象在到期那一秒同步穿透，回源峰值达 `10,000.0 QPS`，峰均比高达 `300.0×`。为每个对象在写入缓存时附加均匀随机抖动 $`\mathrm{TTL}_{\mathrm{eff}} = \mathrm{TTL} \cdot (1 + U(-p, +p))`$，即可把过期事件分散到宽为 $`2 \cdot p \cdot \mathrm{TTL}`$ 的时间窗内。该做法与 AWS Builders' Library 阐述的退避抖动去同步原理同源 [[21]](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)，按 `calc/07.py` 算例 4 可得削峰曲线：

| TTL 均匀抖动幅度 ($`\pm p`$) | 过期分散时间窗 | 过期脉冲峰值回源 QPS | 峰均比（对比 33.33 QPS） | 相对无抖动削峰比例 |
|---|---:|---:|---:|---:|
| 无抖动（0.0%） | 1.0 s | 10,000.00 | 300.0× | 0.00% |
| ±5.0% | 30.0 s | 333.33 | 10.0× | 96.67% |
| ±10.0% | 60.0 s | 166.67 | 5.0× | 98.33% |
| ±20.0% | 120.0 s | 83.33 | 2.5× | 99.17% |
| ±50.0% | 300.0 s | 33.33 | 1.0× | 99.67% |

![±10% 至 ±20% TTL 抖动即可削去 98% 以上齐步过期脉冲](assets/07-request-coalescing-thundering-herd/fig-06.svg)

只需在源站下发 `max-age` 或边缘计算层重写对象 TTL 时加入 `±10%` 到 `±20%` 的均匀抖动，无需跨节点锁通信，就能把 `300×` 的周期回源尖峰削减 `98.33%–99.17%`。

### 4.2 VLDB 2015 XFetch 概率提前刷新与 404/5xx 负缓存边界

除了给固定 TTL 加抖动，Andrea Vattani、Flavio Chierichetti 与 Keegan Lowenstein 在 VLDB 2015 论文 *Optimal Probabilistic Cache Stampede Prevention* 中提出了无锁、零协调开销的 XFetch（eXponential fetch）概率提前刷新算法 [[5]](https://www.vldb.org/pvldb/vol8/p886-vattani.pdf)。

XFetch 在缓存条目中额外记录上次重新计算该对象花费的时长 $`\delta`$（Delta）以及过期时间戳 $`t_{\mathrm{expiry}}`$。每当一次命中读取到达时，客户端或边缘节点独立采样一个 $`(0, 1]`$ 均匀随机数 $`u`$，若满足：

$$
t_{\mathrm{now}} - \delta \cdot \beta \cdot \ln(u) \ge t_{\mathrm{expiry}}
$$

则在对象尚未真正过期前提前触发重算并覆盖缓存。调节参数 $`\beta > 0`$ 默认取 `1.0`；增大 $`\beta`$ 会更早触发刷新以进一步降低惊群概率，代价是略微缩短有效缓存寿命。该公式的核心特性有两点：越临近过期时刻，或者重算耗时 $`\delta`$ 越昂贵的对象，被提前选中的概率呈指数上升；在任意高并发速率下都能在无锁前提下以理论最优的方式避免过期踩踏 [[5]](https://www.vldb.org/pvldb/vol8/p886-vattani.pdf)。

对热点缺失路径（如热门商品下架后返回 `404 Not Found`）的惊群防护，还需在边缘配合短时负缓存（Negative Caching）与并发限流：
- 对确定性 `404`、`410` 静态缺页设置 `10–60 s` 短负缓存，防止爬虫或热点死链持续穿透消耗源站算力；
- 避免对 `400`、`403`、`500`、`502`、`503`、`504` 设置长公共缓存，否则会诱发错误状态码缓存投毒（CPDoS，见 EDGE-06）。面对短暂 `5xx`，应依靠 `stale-if-error` 兜底旧副本与边缘回源熔断限流，而非把 `500` 页面缓存给全球用户。

![回源惊群与请求合并上线前六项核验门禁](assets/07-request-coalescing-thundering-herd/fig-09.svg)

---

## 第 5 章 · 公开实测数据与复合故障推演

![从 RFC 5861 到 Facebook Lease 与 XFetch：惊群治理四里程碑](assets/07-request-coalescing-thundering-herd/fig-08.svg)

### 5.1 【公开事件·审计报告】Facebook NSDI 2013 Memcache Thundering Herd 与 Lease 实测削峰

- **背景与发表**：Rajesh Nishtala 等人在 USENIX NSDI 2013 发表 *Scaling Memcache at Facebook*，披露了超大规模 Web 架构中热点键高速读写引发的缓存惊群问题 [[6]](https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala)。
- **机制与实测数据**：当热点键同时遭遇高频写入失效与海量读取时，每次写入清空缓存后，大量并发读取立即穿透涌向后端数据库。Facebook 为此引入了轻量级 Lease（租约）机制：默认对每个键每 10 秒仅发放 1 枚 64 位租约令牌给未命中客户端，用于限流回源并协同回填；窗口内其余请求收到短暂等待通知后再重试，令牌校验同时阻止过期写入覆写新值。论文公开的一周生产未命中观测显示：未启用 Lease 时，易发惊群键集合的后端数据库峰值查询速率达 `17K/s`；启用 Lease 后，数据库峰值降至 `1.3K/s`，削峰超过 `13×` [[6]](https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala)。该观测虽位于中心 Memcache 层，但数学结构与边缘 CDN 的 L1/L2 Request Coalescing 同构。数据库容量通常按峰值负载规划，压住失效脉冲峰值直接决定了系统的承载边界。

### 5.2 【示意】短 TTL 热点过期叠加私有接口误走合并引发并发过载

以下为按机制构造的示意场景，数字来自 `calc/07.py` 算例推演。

某全球资讯与电商平台在赛事直播前做了两项边缘变更。一是将赛事首页 `/live/board` 的边缘 `TTL` 从 `60 s` 压低至 `5 s`，响应头同时写了 `s-maxage=5, stale-while-revalidate=30`，未核验 CDN 在 Origin Cache Control 下 `s-maxage` 对 SWR 的禁用行为，且只保留 120 个 L1 POP 合并而关闭了区域 Origin Shield。二是在自建汇聚层 NGINX 上全局打开 `proxy_cache_lock on;` 并把 `proxy_cache_lock_timeout` 调至 `10s`，却未把携带登录 Cookie 的 `/api/user/card` 排除在外。

- **故障爆发**：开赛时 `/live/board` 流量冲到单 POP `250 RPS`（全网 `30,000 RPS`）。因 `s-maxage` 令 SWR 失效，该页每 5 秒同步刷新一次，120 个 POP 每次过期向源站发出 `120` 路同步回源（`300.0 RPS`）。叠加整点发布的 `10,000` 个无 TTL 抖动赛程子页，每 5 分钟产生一次 `10,000.0 QPS`（峰均比 `300.0×`）的脉冲。源站 `RT` 从 `120 ms` 升至 `350–400 ms` 以上，榜单 P99 抬升至 `301–351 ms` 以上并引发大面积 502。由于未配 `stale-if-error`，按全站热区占比 `85%`、基线 `TTL = 60 s` 测算，30 分钟波动期内全站读可用率跌至 `1.42%`。
- **次生串行化过载**：与此同时，访问 `/api/user/card` 的登录用户因响应携带 `Set-Cookie` 不可缓存，被全局 `proxy_cache_lock on` 锁在等待队列里串行执行。50 路并发时末位用户等待长达 `6,000.0 ms`（放大 `50.0×`），触发客户端超时重试并耗尽汇聚层 worker 连接池。
- **根治动作**：第一，对 `/live/board` 启用 `4` 个区域 Origin Shield 实现 L1+L2 两级合并，并发从 `120` 路压至 `4` 路（总削峰 `3,000.0×`）。同时将响应头改为 `CDN-Cache-Control: max-age=5, stale-while-revalidate=30, stale-if-error=1800` 并实测确认出现 `UPDATING` 状态，前台 P99 回到 `8.0 ms`。第二，对 `10,000` 个批量赛程页加入 `±20%` TTL 抖动，回源脉冲从 `10,000 QPS` 降至 `83.33 QPS`（削峰 `99.17%`）。第三，在 NGINX 配置中对携带 `Cookie`、`Authorization` 的 `/api/user/*` 显式绕过 `proxy_cache` 与合并锁，并在 Varnish/Fastly 层启用 Hit-for-Miss / Hit-for-Pass，私有接口 P99 回落至 `120.0 ms`。

---

## 第 6 章 · Runbook：请求合并、串行化慢请求与 SWR/SIE 排障清单

- [ ] **1. 确认热点路径是否启用 L1+L2 两级请求合并**：在源站访问日志按 1 秒窗口聚合同一热点 URL 的回源数，对照全球活跃 POP 数 `M` 与区域 Shield 数 `S`。判定：单热点过期后 1 秒内源站收到远超 `S`（甚至逼近或超过 `M`）的并发回源时，核查 CDN 是否开启 Request Collapsing 与 Tiered Cache / Origin Shield，并排查未归一化的 Query 或 Cookie 是否导致缓存键分裂。
- [ ] **2. 主动压测验证边缘请求合并与 RFC 9211 `collapsed` 状态**：先确认测试参数或唯一路径段已纳入缓存键并固定单个边缘 IP，对预发隔离 URL 发起 20 路并发未命中 `GET` 请求：`u="https://<staging_domain>/public/test?k=collapse-$(date +%s)"; seq 1 20 | xargs -P 20 -I{} curl -sS --resolve "<staging_domain>:443:<edge_ip>" -D - -o /dev/null "$u" | tr -d '\r' | grep -iE '^(http/|cache-status:|x-cache|cf-cache-status|x-edge-result-type)' | sort | uniq -c`。判定：源站日志出现接近 20 条回源记录而非 1 条时，说明请求合并未生效，需开启合并或检查该 URL 是否因参数剥离失效、命中 `pass` 或 `bypass` 规则。
- [ ] **3. 快速定位「源站很快但边缘 P99 线性放大」的请求串行化故障**：挑一条慢接口固定单边缘节点做单并发与 20 并发对比压测：`for n in 1 20; do echo "=== N=$n ==="; seq 1 $n | xargs -P $n -I{} curl -sS --resolve "<staging_domain>:443:<edge_ip>" -o /dev/null -w "%{time_total}\tcode=%{http_code}\tappconnect=%{time_appconnect}\n" -b "session=<test_cookie>" "https://<staging_domain>/api/user/card" | sort -n | tail -n 3; done`。判定：状态码均为 `200`、源站单次耗时平稳（如 `120 ms`），但扣除 `appconnect` 握手后 20 并发最大耗时呈近似线性放大（> `5×` 单并发耗时）且响应含 `private`、`no-store` 或 `Set-Cookie` 时，确诊为请求串行化；立即对认证与私有路径开启 `pass` 与 Hit-for-Miss / Hit-for-Pass，或关闭该 `location` 的 `proxy_cache_lock`。
- [ ] **4. 审计 Varnish / Fastly 内置防串行规则是否被自定义 VCL 误覆盖**：检查自定义 `vcl_recv` 与 `vcl_backend_response` 是否提前 `return`，跳过默认 VCL 的 `Cookie`/`Authorization` `pass` 逻辑或 `beresp.uncacheable = true`（Hit-for-Miss / Hit-for-Pass）分支。判定：自定义逻辑在 `Set-Cookie` 或 `private`/`no-store` 响应上未设 `uncacheable` 或 `hit-for-pass` 就直接 `deliver` 时，立即补回默认防串行分支。
- [ ] **5. 核查 NGINX `proxy_cache_lock` 与后台更新的成对配置**：执行 `sudo nginx -T | grep -vE '^\s*#' | grep -nE '^\s*(server_name|location|proxy_cache_(lock|background_update|use_stale|bypass|no_cache))\b'`（保留 stderr 以防吞掉权限或语法报错）。判定：同一 `location` 内存在任一缺陷即刻修正：1）开了 `proxy_cache_background_update on` 却漏配 `proxy_cache_use_stale ... updating` 且源站未发 `stale-while-revalidate`；2）源站慢请求 P99 超 `5 s` 仍用默认 `proxy_cache_lock_timeout 5s` / `proxy_cache_lock_age 5s`；3）对含私有会话且无 `proxy_cache_bypass` / `proxy_no_cache` 保护的动态 `location` 误开 `proxy_cache_lock on`。
- [ ] **6. 验证 `stale-while-revalidate` 是否真实异步生效（排查 `s-maxage` 冲突）**：固定单边缘节点在 `max-age` 过期前后连续探测，观察过期后首条请求扣除握手后的 TTFB 与状态头：`for i in 1 2 3; do echo "--- #$i ---"; curl -sS --resolve "<domain>:443:<edge_ip>" -D - -o /dev/null -w "code=%{http_code} appconnect=%{time_appconnect} ttfb=%{time_starttransfer}\n" "https://<domain>/live/board" | tr -d '\r' | grep -iE '^(http/|cache-control:|cdn-cache-control:|cloudflare-cdn-cache-control:|surrogate-control:|age:|cf-cache-status:|x-cache|x-edge-cache:|cache-status:|code=)'; sleep <ttl_plus_1>; done`。判定：过期后首条请求扣除 `appconnect` 的 TTFB 跳升至源站耗时，且返回 `EXPIRED`/`MISS` 而非 `UPDATING`/`STALE`（或 `Age` 超出 `max-age` 的异步命中）时，优先检查响应头是否混用 `s-maxage` 与 `stale-while-revalidate`（Cloudflare Origin Cache Control 下会静默禁用 SWR）或误开 Always Online。
- [ ] **7. 核查批量对象的周期性锯齿回源脉冲（诊断同步过期）**：在监控面板查看源站 QPS 过去 2 小时的 1 秒粒度曲线。判定：每间隔固定 TTL（如 `300 s` 或整点）出现峰均比 > `5×` 的回源毛刺时，检查对应批量发布或缓存写入逻辑，加入 `±10%–20%` TTL 均匀抖动，或对高算力热点引入 XFetch 概率提前刷新。
- [ ] **8. 核查 `stale-if-error` 分级清单（防漏配与防误配）**：分别检查核心读路径与交易/库存路径的 `Cache-Control` / `CDN-Cache-Control` 响应头。判定：1）新闻、目录、静态展示页缺少 `stale-if-error` 时补配 `1800–86400 s`；2）实时库存、报价、支付与订单状态接口未显式声明 `stale-if-error=0` 且边缘存在全局 SIE 兜底时，立即补加 `stale-if-error=0` 与 `private, no-store`。
- [ ] **9. 演练验证源站 503 时的边缘陈旧兜底是否生效**：在预发环境对已缓存热页构造源站强制返回 `503 Service Unavailable`，待 `max-age` 过期后探测：`curl -sS -D - -o /dev/null "https://<staging_domain>/public/hot" | tr -d '\r' | grep -iE '^(http/|cache-control:|cdn-cache-control:|age:|cf-cache-status:|x-cache|x-edge-cache:|cache-status:)'`。判定：在 `stale-if-error` 窗口内返回 `503` 而非 `200 OK` + `STALE` 时，排查边缘错误页拦截规则、Cloudflare `Always Online` 开关，或源站是否返回了 `no-store`/`must-revalidate`/`stale-if-error=0` 导致陈旧副本不可复用。
- [ ] **10. 检查热点 404 缺失路径与 5xx 负缓存边界**：在源站日志按状态码筛选过去 10 分钟 Top 20 `404` URL 与全部 `5xx` 缓存规则。判定：单条死链造成源站 `404` 回源 > `100 QPS` 时开启 `10–60 s` 短时 404 负缓存；若发现针对 `500/502/503/504` 的长期公共缓存配置（> `5 s`），立即清零并改由 `stale-if-error` 兜底。
- [ ] **11. 监控源站回源连接池与边缘回源并发上限**：检查边缘向源站池配置的并发连接上限与超时参数（如 NGINX `max_conns`、`proxy_connect_timeout`、`proxy_read_timeout` 及 HTTP/1.1 `keepalive`）。判定：突发惊群导致源站侧 `ESTABLISHED` 连接逼近 `max_connections` 的 `70%` 时，在边缘开启回源并发熔断，超出阈值对可读路径优先返回陈旧副本或静态兜底页；若边缘侧 `TIME_WAIT` 逼近本机 `ip_local_port_range` 上限，优先核查 upstream keepalive 是否失效。
- [ ] **12. 线上突发回源惊群的 3 分钟止血顺序**：1）查边缘监控区分单热点过期惊群、批量同步过期还是私有请求串行化；2）若为单热点或批量惊群导致源站 5xx 上升，立即在边缘临时拉长该前缀的 `stale-if-error` 与 `stale-while-revalidate`，或临时开启边缘静态兜底止住回源增长；3）确认 Origin Shield / L2 Tiered Cache 健康启用，对异常回源前缀施加阶梯 TTL 抖动；4）若为串行化慢请求，立即将对应动态前缀切为 `pass`/`bypass` 并回滚最近的 `proxy_cache_lock` 变更。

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
