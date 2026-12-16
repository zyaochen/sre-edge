# EDGE-08｜缓存与源站防线｜全局瞬时失效与版本化缓存：Purge 广播一致性、Surrogate-Key 级联与不可变资产策略

> **核心主张**：内容更新既不能全靠短 TTL 削弱源站缓存保护，也不应把全站 `Purge All` 当作日常发布动作。全球边缘缓存失效的工程路径，是把约 90% 的静态资产转为带内容哈希的不可变对象、靠原子切换入口 HTML 完成升级，再将其余需即时更新或联动的动态页交给 `Surrogate-Key` 定向标签、`Soft Purge` 软清与百毫秒级多播控制面。
>
> **问题边界**：本篇拆解全球内容发布与紧急失效中反复引发事故的四类根因——全站 `Purge All` 的回源冲击、中心直推控制面的传播延迟与积压、`Surrogate-Key` 反向索引内存膨胀与 `16 KB` 截断，以及前端发布顺序错误导致的静态资产 404 白屏。

## 核心结论

- **全站 `Purge All` 等同于主动触发全球冷启动，日常发布应走定向标签加 Soft Purge**：Cloudflare 官方文档提示，执行 `Purge everything` 会一次性清空全区域缓存，后续请求全部穿透源站 [[8]](https://developers.cloudflare.com/cache/how-to/purge-cache/purge-everything/)。在 `100,000 QPS`、稳态 CHR `96%`（回源 `4,000 QPS` / `2.62 Gbps`，平均对象 `80 KiB`）的站点上，当仅改动 `2%` 内容时，全站 `Purge All` 会把源站峰值推到 `100,000 QPS`（`25.0×`，`65.54 Gbps`）。改用 `Surrogate-Key` 硬清后峰值为 `5,920 QPS`（`1.48×`）；若叠加 Fastly `Soft Purge`（将对象标为 stale 而非物理删除）与 `stale-while-revalidate` 异步刷新，回源峰值仅为 `4,020 QPS`（`1.005×`），较 `Purge All` 削减 `95.98%`（见算例 1）[[12]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/soft-purges/)。
- **百毫秒级全球 Purge 依赖分层或去中心多播，而非中心控制面分批直推**：在 `300` 个全球 POP 的模型中，单中心控制器按每批 `20` 连接跨洲直推（`120 ms` RTT）需要 `15` 轮，P50 为 `915.0 ms`，遇单次丢包重试时 P99 达 `2,315.0 ms`。改用两层区域中继广播树（`10` 中继 × `30` POP）或去中心多播发布订阅后，P99 分别降至 `150.0 ms`（提速 `15.43×`）与 `120.0 ms`（提速 `19.29×`，见算例 2）。Cloudflare 在 2024 年公开的 *Coreless Purge* 架构实测中，按 tag、hostname 和 prefix 发起的全球 Purge P50 延迟已压至 `150 ms` 以内，较 2022 年 5 月改善 `90%` [[5]](https://blog.cloudflare.com/instant-purge/)。
- **`Surrogate-Key` 与 `Cache-Tag` 反向索引有明确的内存与协议头上限，高基数标签会挤占缓存或截断漏清**：按每条反向索引项 `64 B` 测算，单 POP 存放 `100 万` 对象时，`4` 标签/对象仅占 `244.14 MiB`，升至 `32` 标签/对象即增至 `1,953.12 MiB`（`1.91 GiB`）。到 `500 万` 对象 × `32` 标签时高达 `9,765.62 MiB`（`9.54 GiB`，见算例 4）。同时 Fastly 规定单个 `Surrogate-Key` token 上限 `1 KB`、整个头长度上限 `16 KB`，超限后当前及后续标签会被直接忽略 [[11]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/working-with-surrogate-keys/)。
- **静态资产首选内容哈希文件名加 RFC 8246 `immutable`，将失效转化为版本指针切换**：AWS CloudFront、MDN 与 web.dev 均建议对频繁变更的静态文件采用版本化文件名而非高频 Invalidation [[13]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Invalidation.html) [[18]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Caching) [[19]](https://web.dev/articles/http-cache)。在日均 `2 亿` 静态请求（`45%` 刷新重复访问，折合 `9,000 万` 次 304 验证）的站点中，采用内容哈希加 `max-age=31536000, immutable`（按 `85%` 浏览器生效覆盖计）每日可省下 `7,650 万` 次条件验证与 `62.67 GB` 协议头流量（见算例 5）。这一测算与 2017 年 Facebook 联合 Firefox 49 与 Chrome 将服务器静态资源请求削减 `60%` 的实测结果方向一致 [[1]](https://datatracker.ietf.org/doc/html/rfc8246) [[16]](https://engineering.fb.com/2017/01/26/web/this-browser-tweak-saved-60-of-requests-to-facebook/) [[17]](https://hacks.mozilla.org/2017/01/using-immutable-caching-to-speed-up-the-web/)。发布时严格按「传新资产→切 HTML→旧版保留 ≥ 7 天」执行，可覆盖 `480 s` 缓存重叠窗及 `3,600 s` SPA 长会话，消除发布期 404 错配白屏（见算例 3）。

从全书四个工程维度看，本篇在路由与收敛层拆解 300 POP 级 Purge 控制面从中心直连向分层及去中心多播演进的延迟边界。在命中与护源层定量对比 `Purge All`、`Surrogate-Key` 硬清与 `Soft Purge + SWR` 对回源 QPS、带宽与索引内存的影响。在端网与体验层说明内容哈希与 `immutable` 消除 304 往返的收益，以及双版本保留窗避免 SPA 懒加载 404 的发布顺序。在经济与韧性层结合 CloudFront Invalidation 计费与 Fastly `100,000 purges/hour` 限额给出低成本、可审计的失效治理门禁。

![内容更新首选不可变版本化，次选标签 Soft Purge，禁日常全清](assets/08-global-purge-cache-invalidation/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 误发 `Purge All` 冲击有多大、百毫秒全球 Purge 怎么做到 | 回源放大算术、`Soft Purge`、区域中继树与 Coreless 多播 | Cloudflare Instant Purge、Fastly Soft Purge |
| 第 2 章 | `Surrogate-Key` 为何漏清、Varnish `Ban` 为何拖慢读延迟 | 反向索引内存模型、`16 KB` 截断上限、`Purge` vs `Ban Lurker` | Fastly Surrogate-Key、Cloudflare Cache-Tag、Varnish |
| 第 3 章 | 如何消除静态资源频繁 Purge 与发布期 404 白屏 | 内容哈希、RFC 8246 `immutable`、三步原子发布与双版本保留窗 | 构建器 Fingerprinting、对象存储生命周期 |
| 第 4 章 | 控制面限流排队、L1/L2 清除顺序与权限失控怎么治理 | Shield 双层同步、批合并去重、CloudFront 失效配额与审批隔离 | CDN Purge API、CI/CD 权限分层 |
| 第 5 章 | Facebook 减负 60% 与 Cloudflare 150 ms Purge 的真实经验 | Meta/Mozilla 2017 实测、Cloudflare 2024 Coreless 与示意推演 | Engineering at Meta、Cloudflare Blog |
| 第 6 章 | 值班排查旧内容清不掉、回源脉冲或前端发布 404 怎么做 | 12 项量化排障清单与端到端 Purge/版本验证命令 | `curl`、RFC 9211 `Cache-Status`、Purge API |

---

## 第 1 章 · 全局 Purge 回源冲击与百毫秒广播控制面

HTTP 缓存失效的原生协议机制（RFC 9111 §4.4）只覆盖同源非安全方法（如 `POST`、`PUT`、`DELETE`）经过同一缓存代理时的局部自动失效 [[2]](https://datatracker.ietf.org/doc/html/rfc9111)。但在全球分布式 CDN 中，内容写入发生在中心源站或 CMS 后台，写流量不经过全球数百个边缘 POP。因此 CDN 厂商需要一套独立于数据面的全球 Purge 控制面，例如 Cloudflare Purge Cache [[6]](https://developers.cloudflare.com/cache/how-to/purge-cache/) 与 Fastly Purging [[9]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/)，把失效指令从 API 入口在百毫秒至数秒内广播至每个 L1 边缘节点与 L2 Origin Shield。

### 1.1 算例 1：`Purge All` vs `Prefix` vs `Surrogate-Key` 与 `Soft Purge` 的回源冲击

内容运营最常见的运维失误，是把全站清空（`Purge All` / `Purge Everything`）当作发布后的保底动作。Cloudflare 文档在 `Purge everything` 页面中明确提醒：全站清空会一次性移除该 Zone 的全部缓存对象，导致随后的全部用户请求直接回源，只适用于明确需要全量重置且源站具备承压余量的场景 [[8]](https://developers.cloudflare.com/cache/how-to/purge-cache/purge-everything/)。

设某内容与电商站点总边缘流量为 `100,000 QPS`，稳态请求命中率 `CHR = 96%`，稳态回源 `4,000.0 QPS`。平均响应对象大小按 `80 KiB` 计，十进制 $`10^9\text{ bps}`$ 与 $`1\text{ KiB} = 1{,}024\text{ B}`$ 换算下，稳态回源带宽为 `2.62 Gbps`。若某次日常内容发布只修改了占总流量 `2%` 的商品详情页（`2,000 QPS`），按 `calc/08.py` 算例 1 可对比五种失效动作引发的源站峰值冲击：

| 失效策略（针对 2% 内容变更） | 瞬时源站回源 QPS | 相对稳态放大倍数 | 瞬时回源带宽 | 较 `Purge All` 削峰比例 |
|---|---:|---:|---:|---:|
| 稳态基线（无 Purge） | 4,000.0 | 1.000× | 2.62 Gbps | 96.00% |
| `Surrogate-Key + Soft Purge + SWR`（推荐） | 4,020.0 | 1.005× | 2.63 Gbps | 95.98% |
| `Surrogate-Key` 硬清（仅清 2% 对象） | 5,920.0 | 1.480× | 3.88 Gbps | 94.08% |
| `Prefix` 前缀硬清（波及 15% 流量） | 18,400.0 | 4.600× | 12.06 Gbps | 81.60% |
| 全站 `Purge All`（100% 冷清） | 100,000.0 | 25.000× | 65.54 Gbps | 0.00% |

![仅改动 2% 内容时，Purge All 会把源站回源放大 25 倍](assets/08-global-purge-cache-invalidation/fig-02.svg)

图 2 的差异很直观：同样只改了 `2%` 的页面，全站 `Purge All` 会把源站推向 `25.0×` 过载（`65.54 Gbps`），等同于对自家源站发起满负载回源冲击。改用 `Surrogate-Key + Soft Purge` 后，Fastly 等支持软失效的 CDN 不会把对象从边缘物理删除，而是将其剩余 TTL 标为过期（`stale`）[[12]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/soft-purges/)。后续请求抵达时，边缘立即按 EDGE-07 的 `stale-while-revalidate` 机制，结合条件请求 `If-None-Match` [[3]](https://datatracker.ietf.org/doc/html/rfc9110) 在后台单路拉取新版。即便源站恰好短暂返回 5xx，边缘仍能借 `stale-if-error` 返回旧版而不致全站报错。

### 1.2 算例 2：300 POP 全球 Purge 广播拓扑的 P50 / P99 延迟拆解

当合规紧急下架或遭遇 EDGE-06 的缓存投毒需要百毫秒级全球同步清除时，Purge 控制面的网络拓扑决定了 P99 生效窗口。按 `calc/08.py` 算例 2，设本地索引落盘生效耗时 `15 ms`，对全球 `300` 个 POP 对比三种控制面广播架构：

| 全球 Purge 广播拓扑（300 POP） | 全球 P50 传播延迟 | 全球 P99 延迟（含重试） | 单节点最大扇出 | P99 较中心直连提速 |
|---|---:|---:|---:|---:|
| 中心控制器分批直连（20 并发/轮，120 ms 跨洲 RTT） | 915.0 ms | 2,315.0 ms | 300.0 | 1.00× |
| 两层区域中继广播树（10 区域中继 × 30 POP） | 100.0 ms | 150.0 ms | 30.0 | 15.43× |
| 去中心多播发布订阅（就近入口免跨洲回中心） | 70.0 ms | 120.0 ms | 30.0 | 19.29× |

![两层区域中继与去中心多播可将 300 POP Purge P99 压至 150 ms 内](assets/08-global-purge-cache-invalidation/fig-03.svg)

图 3 对应了现代 CDN Purge 控制面的演进路径。早期架构把全球 API 请求统一汇聚到单一中心数据库落盘后再向数百个 POP 扇出，一旦中心队列抖动或出现跨洋丢包，P99 常拖到数秒甚至数十秒。新一代去中心架构（如 Cloudflare 2024 年发布的 Coreless Purge [[5]](https://blog.cloudflare.com/instant-purge/)）让 Purge 指令在距调用方最近的边缘节点接入多播发布订阅网络，经区域中继并行扩散并在各 POP 内存索引中原子生效，将按 tag、hostname 与 prefix 清除的全球中位延迟压至 `150 ms` 以内。

---

## 第 2 章 · `Surrogate-Key` 反向索引内存、截断上限与 Varnish `Ban` 开销

在内容管理、新闻聚合与电商系统中，一次底层数据更新往往同时影响成百上千个不同路径的缓存页。例如修改某款商品价格后，需要同步刷新商品详情页 `/item/8821`、所属类目列表页 `/cat/phones`、首页推荐 JSON `/api/home` 以及多语言镜像页。靠业务代码手动拼接全部受影响 URL 逐条调用 URL Purge 极难维护。为此主流 CDN 普遍提供内容标签失效机制：Fastly 称为 `Surrogate-Key` [[11]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/working-with-surrogate-keys/)，Cloudflare 称为 `Cache-Tag` [[7]](https://developers.cloudflare.com/cache/how-to/purge-cache/purge-by-tags/)。

![三大缓存失效模式：硬清、Soft Purge 与 Varnish Ban 对照](assets/08-global-purge-cache-invalidation/fig-04.svg)

### 2.1 算例 4：反向索引内存占用与 `16 KB` 截断上限

源站在返回 HTTP 响应时附带空格（Fastly `Surrogate-Key`）或逗号（Cloudflare `Cache-Tag`）分隔的标签头，例如：

```http
HTTP/1.1 200 OK
Cache-Control: public, max-age=3600, stale-while-revalidate=300
Surrogate-Key: item-8821 cat-phones brand-acme home-featured
```

边缘节点写入对象缓存的同时，会在本地维护一张反向映射索引（Tag → Object Hash 列表），使收到 `PURGE key=item-8821` 时能在 $`O(\text{关联对象数})`$ 时间内定位并失效全部关联对象。这张反向索引驻留在边缘节点内存中，空间随缓存对象数 $`N`$ 与每对象平均标签数 $`K`$ 的乘积线性增长。按 `calc/08.py` 算例 4，单条索引项及哈希桶元数据保守按 `64 B` 计，并以 `1 MiB = 1,048,576 B` 核算：

| 单 POP 缓存对象规模 ($`N`$) | 4 标签/对象占用内存 | 12 标签/对象占用内存 | 32 标签/对象占用内存 |
|---:|---:|---:|---:|
| 100k 对象 | 24.41 MiB | 73.24 MiB | 195.31 MiB |
| 500k 对象 | 122.07 MiB | 366.21 MiB | 976.56 MiB |
| 1,000k（1M）对象 | 244.14 MiB | 732.42 MiB | 1,953.12 MiB |
| 5,000k（5M）对象 | 1,220.70 MiB | 3,662.11 MiB | 9,765.62 MiB |

![500 万对象各绑 32 个标签时，单 POP 反向索引耗内存 9.54 GiB](assets/08-global-purge-cache-invalidation/fig-05.svg)

图 5 与一线文档共同划定了标签设计的三条约束：
1. **严格控制每对象标签数量与基数（推荐 ≤ 8–12 个业务聚合标签）**：把列表页中 200 个商品的明细 ID 全部塞进单个 `Surrogate-Key` 响应头，在自建代理上会快速消耗数 GiB 内存挤压热对象池，在托管 CDN 上还会触及协议头截断上限。Fastly 明确规定单个 `Surrogate-Key` token 上限为 `1 KB`、整个 `Surrogate-Key` 响应头上限为 `16 KB`；一旦超限，当前解析中的 token 及后续所有 token 会被静默忽略，排在后面的商品更新时无法清除该列表页 [[11]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/working-with-surrogate-keys/)。
2. **边缘对外下发前剥离内部标签头**：Fastly 会在向终端浏览器下发响应前自动移除 `Surrogate-Key` 头 [[11]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/working-with-surrogate-keys/)。自建 Varnish、NGINX 或其他网关须在出站阶段手动剥离内部标签头，防止向外部泄露数据库主键、租户 ID 或内容关系。
3. **聚合层与明细层分离**：列表页只绑定类目或频道级标签（如 `cat-phones`、`feed-tech`），不在单页内堆砌上百个明细 SKU 标签；精细价格或库存则拆分为独立小 JSON 片段，或采用短 TTL 加 SWR。

### 2.2 自建 Varnish 的 `Purge` vs `Ban` 与 `Ban Lurker` 性能边界

在自建边缘缓存（尤其是 Varnish Cache）中，单对象精准失效与批量模式失效分别对应两种底层机制 [[15]](https://www.varnish.org/docs/users-guide/purging/)：
- **`Purge`（哈希精准清除）**：对特定 URL 发起 `HTTP PURGE` 请求，在 `vcl_recv` 中经 ACL 白名单鉴权后执行 `return (purge)`。Varnish 直接按哈希定位该对象并连同全部 `Vary` 变体立即释放内存，时间复杂度 $`O(1)`$，几乎没有额外开销 [[15]](https://www.varnish.org/docs/users-guide/purging/)。
- **`Ban`（规则链表模式匹配）**：按正则或自定义头（如 `ban obj.http.x-cache-tag ~ item-8821`）批量失效时，Varnish 不会全量扫描缓存，而是将该 ban 表达式追加到全局 ban list 链表。后续读请求命中旧对象时，需逐条检查时间戳晚于该对象的所有 ban 规则。若运维脚本高频写入非 lurker-friendly 的 `req.*` ban 规则，ban list 会持续拉长并拖慢每次缓存命中。工程上应确保 ban 表达式仅引用 `obj.*` 属性（如 `obj.http.x-url`、`obj.http.x-cache-tag`），使后台 Ban Lurker 线程能够异步扫描回收过期对象与旧规则，让 ban list 长度保持在低位 [[15]](https://www.varnish.org/docs/users-guide/purging/)。

---

## 第 3 章 · 不可变版本化资产（RFC 8246 `immutable`）与三步原子发布

缓存失效成本最低的做法，是让 90% 的静态资源（JS、CSS、字体、图片、Wasm 包）不再需要主动失效。构建工具按文件内容计算哈希指纹（如 `app.9f4c2a1e.js`）后，任何 1 字节代码修改都会生成新的 URL。在各自生命周期内，旧 URL 始终对应旧版本内容，新 URL 对应新版本内容 [[18]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Caching) [[19]](https://web.dev/articles/http-cache)。AWS CloudFront 官方文档在失效章节开篇即建议：对于频繁更新的文件，优先采用版本化文件名替代主动调用 Invalidation [[13]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Invalidation.html)。

### 3.1 算例 5：RFC 8246 `immutable` 削减 85% 浏览器刷新 304 验证

即使给带内容哈希的静态资源设了 `Cache-Control: public, max-age=31536000`（1 年），在 `immutable` 扩展出现之前，只要用户点击浏览器刷新按钮，传统浏览器仍会对页面引用的几十个未过期静态资源逐一发出带 `If-None-Match` 的条件请求，等待边缘或源站返回 `304 Not Modified` [[1]](https://datatracker.ietf.org/doc/html/rfc8246) [[17]](https://hacks.mozilla.org/2017/01/using-immutable-caching-to-speed-up-the-web/)。

Patrick McManus（Mozilla）于 2017 年 9 月推动发布 Standards Track 规范 RFC 8246（HTTP Immutable Responses）：响应头携带 `Cache-Control: public, max-age=31536000, immutable` 表示该资源在新鲜度生命周期内不会原地变更。浏览器在用户显式刷新页面时无需发起条件验证，直接从本地磁盘或内存缓存零网络往返加载 [[1]](https://datatracker.ietf.org/doc/html/rfc8246)。

按 `calc/08.py` 算例 5 核算一个日均 `200,000,000` 次静态资源访问的站点收益：其中 `45%` 为活跃用户重复刷新或回访，对应 `90,000,000` 次条件验证，单次 304 往返请求与响应头按 `0.8 KiB` 计：

| 静态资产缓存策略 | 日均 304 条件验证请求 | 平均验证 QPS | 日均协议头往返流量 | 免验证本地直出削减率 |
|---|---:|---:|---:|---:|
| 传统短 TTL（10 min）+ `ETag` 验证 | 90.00 M次/日 | 1,041.67 QPS | 73.73 GB/日 | 0.0% |
| 内容哈希 + `immutable`（按 85% 覆盖计） | 13.50 M次/日 | 156.25 QPS | 11.06 GB/日 | 85.0%（省 76.50 M次 / 62.67 GB） |

![内容哈希加 immutable 可削减 85% 静态刷新 304 验证请求](assets/08-global-purge-cache-invalidation/fig-07.svg)

注意一条反面约束：不得给不带内容哈希的入口文件（如 `index.html`、`manifest.json` 或 `sw.js`）加上 `immutable` 或长 `max-age`。一旦浏览器把无哈希的 `index.html` 锁在本地缓存 1 年，服务端即便反复对全球 CDN 执行 Purge，终端仍会继续运行旧版前端。入口 HTML 应采用 `Cache-Control: public, max-age=0, must-revalidate`（浏览器端始终轻验证），叠加 `CDN-Cache-Control: max-age=300, stale-while-revalidate=120`（边缘短缓存），发布时按 URL 或 Tag 精准执行 `Soft Purge`。

### 3.2 算例 3：三步原子发布与旧版资产 ≥ 7 天保留窗口

采用入口 HTML 与不可变哈希静态资产分离模式后，生产发布最易触发的是发布错配白屏（Asset Skew / Split-Brain Deploy）：
- **错误顺序 A（先切 HTML 再传新资产）**：新 `index.html` 已上线并指向 `app.b2c3.js`，但对象存储尚未传完新包，用户请求直接命中 `404`。若边缘同时开启了 404 负缓存，还会把缺页结果锁定数分钟。
- **错误顺序 B（上传新资产的同时覆盖或删除旧资产）**：仍在缓存期内的旧 `index.html` 继续指向旧版 `app.a1b2.js`，或者已打开 SPA 单页应用半小时的用户点击懒加载路由去拉旧版 `chunk-pay.a1b2.js`，都会命中 `404` 导致白屏。

按 `calc/08.py` 算例 3 量化最小安全双版本保留窗：入口 HTML 边缘 `TTL = 300 s`、`SWR = 120 s`、浏览器 `max-age = 60 s`，三者叠加的缓存重叠窗口即达 `480.0 s`（`8.0 min`）。在 `10,000 PV/min` 的站点上，若发布时同步删除旧版静态包，仅这 8 分钟就会造成 `80,000.0` 次页面加载失败。再叠加单页应用用户平均停留 `3,600 s`（1 小时）的按需分块加载长尾，理论最小安全保留时长达 `4,080.0 s`（`68.0 min`）。考虑到桌面标签页跨天停留及回滚需要，工程落地基线应把旧版带哈希资产在对象存储保留至少 7 天（推荐 14–30 天，配合生命周期规则自动清理）。

![不可变资产发布需严格按「传新资产→切入口→留旧 ≥ 7 天」三步走](assets/08-global-purge-cache-invalidation/fig-06.svg)

下面是一份区分不可变静态包与入口 HTML 缓存策略的 NGINX 边缘配置片段，基于 `ngx_http_proxy_module` [[20]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)，HTTPS 回源已配齐 SNI、Host 与 HTTP/1.1 Keep-Alive：

```nginx
server {
    listen 443 ssl;
    http2  on;
    server_name www.example.com;

    # 1. 带内容哈希的不可变静态资源：1 年强缓存 + RFC 8246 immutable
    location ~* "^/assets/.+\.[0-9a-f]{8,16}\.(js|css|woff2|png|webp|svg)$" {
        proxy_cache            static_cache;
        proxy_cache_key        $scheme$host$uri;
        proxy_cache_valid      200 365d;
        proxy_cache_valid      404 5s;   # 极短 404 负缓存，防止上传竞争锁死新资产
        proxy_http_version     1.1;
        proxy_set_header       Connection "";
        proxy_set_header       Host $host;
        proxy_ssl_server_name  on;
        proxy_hide_header      Cache-Control;  # 剥离源站头避免重复；不加 always 防止 404/5xx 被 immutable 锁死
        add_header             Cache-Control "public, max-age=31536000, immutable";
        proxy_pass             https://asset_origin_pool;
    }

    # 2. 入口 HTML（覆盖 / 与 /index.html）：浏览器协商校验 + 边缘短缓存（开源 NGINX 以 X-Accel-Expires/proxy_cache_valid 控制边缘 TTL）
    location ~ ^/(index\.html)?$ {
        proxy_cache                   html_cache;
        proxy_cache_key               $scheme$host$uri;
        proxy_cache_valid             200 5m;
        proxy_cache_revalidate        on;
        proxy_cache_background_update on;
        proxy_cache_use_stale         error timeout updating http_500 http_502 http_503 http_504;
        proxy_http_version            1.1;
        proxy_set_header              Connection "";
        proxy_set_header              Host $host;
        proxy_ssl_server_name         on;
        proxy_hide_header             Cache-Control;  # 剥离源站边缘 TTL 头后再向浏览器下发协商头
        add_header                    Cache-Control "public, max-age=0, must-revalidate";
        proxy_pass                    https://web_origin_pool;
    }
}
```

---

## 第 4 章 · 控制面限流、L1/L2 清除顺序与失效权限隔离

当业务从单站点扩展到多租户 CMS、自动化价格同步与多商 CDN 协同（见 EDGE-03）时，Purge 控制面自身就会成为高危故障源，需守住四条架构边界：

1. **控制面 API 限流防护与批量去重（Batch + Deduplicate）**：主流 CDN 均对 Purge 控制面设有速率与配额上限。例如 Fastly 对 URL 和 Surrogate-Key Purge 的每客户平均限额为 `100,000 purges/hour`，`Purge All` 还会占用全局 API 限流配额 [[10]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/getting-started-with-purging/)。AWS CloudFront 的 Invalidation 按路径计费并设限额，每账号每月含 1,000 条免费路径，通配符如 `/*` 计 1 条路径 [[13]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Invalidation.html) [[14]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/PayingForInvalidation.html)。如果上游商品库发生批量回刷（例如一分钟更新 50 万条记录），每条 DB 变更直接同步发一条 Purge HTTP 请求会快速耗尽控制面限流，导致紧急失效指令排在数小时队尾。应在源站与 CDN 之间增设失效聚合网关（Purge Coalescer）：按 `1–3 s` 滑动窗口对重复 `Surrogate-Key` 去重或收敛为粗粒度聚合标签以节省配额（Fastly 与 CloudFront 批量请求中每个独立 key/path 仍逐条计入限额或计费），合并打包以降低 HTTP API 调用频次，并为安全下架与投毒止血预留高优急救通道。
2. **L1 边缘与 L2 Origin Shield 的清除顺序（防回填旧内容）**：在多层缓存拓扑（见 EDGE-05）中，若只清除 L1 边缘 POP 而遗漏或晚清 L2 Origin Shield，L1 失效后立即回源 L2 就会拉回旧内容并重新锁满一个完整 TTL。自建两级缓存的清除顺序应为先清 L2 Origin Shield、确认生效后再清 L1 边缘 POP。托管 CDN（如 Fastly Shielding、Cloudflare Tiered Cache）的全局 Purge API 会自动在两层同步失效；多商 CDN 架构下，编排器仍须并发通知全部在役供应商。
3. **发布刷新（Soft Purge）与安全删除（Hard Purge）权限隔离**：CI/CD 与内容运营后台的 API Token 仅授予按白名单域名或标签执行 `Soft Purge` 的最小权限。可触发 `Purge All` 或全前缀 Hard Purge 的高危权限须剥离出日常自动化流水线，纳入双人审批与全量审计日志。
4. **用 RFC 9211 `Cache-Status` 与 `Age` 核验清除结果**：每次紧急 Purge 下发后，应通过固定边缘 IP 拨测核对响应 `Age` 归零、`ETag` 切换或 `Cache-Status` 出现 `fwd=miss` / `stored` [[4]](https://datatracker.ietf.org/doc/html/rfc9211)。这能及时发现因 URL 规范化差异（尾部斜杠、大小写、编码参数）导致的 API 返回 200 但实际缓存键未命中的问题。

![全局失效与不可变版本化发布六项工程门禁](assets/08-global-purge-cache-invalidation/fig-09.svg)

---

## 第 5 章 · 公开工程实践与复合事故推演

![从 RFC 8246 到标签 Soft Purge 与 150 ms Coreless Purge 的三阶段演进](assets/08-global-purge-cache-invalidation/fig-08.svg)

### 5.1 【公开事件·审计报告】Facebook 联合 Firefox 49（`immutable`）与 Chrome 刷新优化削减 60% 静态资源请求

- **背景与发表**：2017 年 1 月 26 日，Facebook 工程师 Nate Schloss 与 Ben Maurer 在 Engineering at Meta 发布文章 *This browser tweak saved 60% of requests to Facebook* [[16]](https://engineering.fb.com/2017/01/26/web/this-browser-tweak-saved-60-of-requests-to-facebook/)。同日 Mozilla 的 Patrick McManus 在 Mozilla Hacks 同步发布 *Using Immutable Caching To Speed Up The Web* [[17]](https://hacks.mozilla.org/2017/01/using-immutable-caching-to-speed-up-the-web/)。该实践于 2017 年 9 月沉淀为 IETF Standards Track 规范 RFC 8246 [[1]](https://datatracker.ietf.org/doc/html/rfc8246)。
- **核心实测与启示**：Facebook 早已采用带内容哈希的 URI 版本化静态资产策略，但他们观测到信息流用户频繁刷新页面，导致浏览器向服务器发送大量不必要的 `304 Not Modified` 条件验证请求。在推动 Firefox 49 率先支持 `Cache-Control: immutable` 并与 Chrome 协同改进刷新缓存机制后，发往 Facebook 服务器的静态资源请求减少了 `60%`，页面加载速度同步提升 [[16]](https://engineering.fb.com/2017/01/26/web/this-browser-tweak-saved-60-of-requests-to-facebook/) [[17]](https://hacks.mozilla.org/2017/01/using-immutable-caching-to-speed-up-the-web/)。这组公开数据改变了前端与边缘的协作方式：用不可变 URI 配合 `immutable` 消除条件验证，比扩容 304 处理集群和缩短 TTL 更具成本优势。

### 5.2 【公开事件·审计报告】Cloudflare 2024 Coreless Purge 将全球多维 Purge 延迟压入 150 ms

- **背景与实测**：2024 年，Cloudflare 工程师 Alex Krivit、Tim Kornhammar 与 Connor Harwood 在 *Coreless Purge* 系列第三篇 *Instant Purge: invalidating cached content in under 150ms* 中公开了其全球去中心失效控制面的演进结果。按 cache-tags、hostnames 与 prefixes 发起的全球 Purge 延迟中位数（P50）压至 `150 ms` 以内，较 2022 年 5 月的旧架构改善 `90%` [[5]](https://blog.cloudflare.com/instant-purge/)。
- **工程启示**：控制面去除中心单点瓶颈后，业务才无需因为担心改不掉旧内容而被迫压短 TTL。只有定向标签 Purge 稳定在百毫秒级，线上才能放心地把商品和资讯页边缘 TTL 设到数小时乃至数天，把稳态 CHR 推上 `96%+`。

### 5.3 【示意】误触发全站 `Purge All` 叠加提前删除旧静态包引发回源过载与前端 404

以下为按机制构造的示意场景，数字来自 `calc/08.py` 算例推演。

某全球电商站点稳态总流量 `100,000 QPS`，边缘 CHR `96%`，稳态回源 `4,000.0 QPS` / `2.62 Gbps`（平均对象 `80 KiB`）。入口 HTML 设了 `300 s` 边缘 TTL、`120 s` SWR 与 `60 s` 浏览器 `max-age`，高峰访问量 `10,000 PV/min`。大促前一次仅涉及 `2%` 商品页与新版前端 JS 的例行发布中，流水线存在两处隐患：一是前端构建脚本开启了对象存储 `sync --delete`，上传新版 `app.b2c3.js` 时同步删除了旧版 `app.a1b2.js`；二是发布脚本收尾未按 `Surrogate-Key` 软清，而是直接调用了全站 `Purge All`。

- **故障爆发**：`Purge All` 落地后，全站 `100%` 边缘对象清空，源站回源 QPS 从 `4,000.0` 放大 `25.0×` 至 `100,000.0 QPS`，回源带宽从 `2.62 Gbps` 升至 `65.54 Gbps`，中心源站出口链路和应用集群随即过载。与此同时，尽管全站执行了 Purge，浏览器本地 `60 s` 缓存与尚未完成传播的边缘节点仍持有旧版 `index.html`。叠加 `sync --delete` 删旧资产期间的 `480.0 s` 缓存重叠窗，高峰 `10,000 PV/min` 下数万名用户请求 `app.a1b2.js` 遭遇 `404` 页面白屏（完整 8 分钟重叠窗可触发 `80,000.0` 次失败），长尾已打开页面的 SPA 结算懒加载同样报错。
- **根治动作**：第一，移除前端发布脚本里的 `--delete`，严格按「先传带哈希新资产并拨测 200 → 再发布新 `index.html` → 旧资产借对象存储生命周期保留 `≥ 7 天`」执行，并对全部带哈希静态资产下发 `Cache-Control: public, max-age=31536000, immutable`（日省 `7,650 万` 次 304 验证与 `62.67 GB` 头流量）。第二，撤销 CI/CD 的 `Purge All` 权限，仅保留经聚合网关去重的 `Surrogate-Key + Soft Purge + SWR` 接口，同等 `2%` 内容更新的回源峰值从 `100,000 QPS` 降至 `4,020.0 QPS`（削减 `95.98%`）。

---

## 第 6 章 · Runbook：全局 Purge 一致性、标签截断与版本化发布排障清单

- [ ] **1. 核查内容更新后「Purge 返回成功但用户仍看旧页」的三大根因**：固定单个边缘 IP 对比响应头与 `ETag`：`curl -sS --resolve "<domain>:443:<edge_ip>" -D - -o /dev/null "https://<domain><path>" | tr -d '\r' | grep -iE '^(http/|etag:|last-modified:|age:|cache-control:|cdn-cache-control:|cache-status:|cf-cache-status:|x-cache)'`。判定：依次排查：1）`Age` 仍在递增说明 Purge 未命中真实缓存键，需核对 Query 排序、大小写、协议 `http`/`https` 或末尾 `/` 差异；2）`Age` 已归零但 `ETag` 仍是旧值说明只清了 L1 未清 L2 Origin Shield，需先清 L2 再清 L1；3）边缘已返回新 `ETag` 但用户仍看旧版说明浏览器本地 `max-age` 未过期或误加了 `immutable`。
- [ ] **2. 排查 `Surrogate-Key` / `Cache-Tag` 长度超限静默截断**：从源站直连拉取典型列表页的标签头，按首个冒号拆分并按字节统计汇总多行同名头：`curl -sS -D - -o /dev/null "https://<origin_host>/cat/phones" | tr -d '\r' | LC_ALL=C awk '{p=index($0,":"); if(p>0){k=substr($0,1,p-1); lk=tolower(k); gsub(/^[ \t]+|[ \t]+$/,"",lk); if(lk=="surrogate-key"||lk=="cache-tag"){v=substr($0,p+1); gsub(/^[ \t]+|[ \t]+$/,"",v); b=length(v); s=v; sep=(lk=="surrogate-key"?"[ \t]+":"[, \t]+"); gsub(lk=="surrogate-key"?/^[ \t]+|[ \t]+$/:/^[, \t]+|[, \t]+$/,"",s); n=(s==""?0:split(s,a,sep)); m=0; for(i=1;i<=n;i++) if(length(a[i])>m) m=length(a[i]); tot_b+=b; tot_n+=n; if(m>tot_m) tot_m=m; print k, "bytes="b, "tags="n, "max_token="m}}} END{if(tot_n>0) print "TOTAL", "bytes="tot_b, "tags="tot_n, "max_token="tot_m}'`。判定：单行 `bytes` 逼近或超过 `16,384`（Fastly `16 KB` 上限）、`max_token > 1,024`（Fastly `1 KB` / Cloudflare `1,024 B` 单标签上限）或汇总 `tags > 32`（Cloudflare 单对象硬上限为 `1,000` 个）时，重构为粗粒度聚合标签（每对象 `≤ 8–12` 个），防止尾部标签被截断漏清及单 POP 内存膨胀。
- [ ] **3. 检查对外响应是否泄露内部 `Surrogate-Key` / `Cache-Tag` 头**：通过公网边缘域名探测：`curl -sS -D - -o /dev/null "https://<domain>/item/8821" | tr -d '\r' | grep -iE '^(surrogate-key|cache-tag|x-cache-tag):'`。判定：匿名公网响应中出现内部标签头时，立即在边缘出站阶段剥离该响应头，避免泄露内部数据主键与关联关系。
- [ ] **4. 审计自建 Varnish 的 Ban List 堆积与 Ban Lurker 健康度**：在 Varnish 节点执行 `varnishstat -1 -f 'MAIN.bans*' && varnishadm ban.list | head -n 20`，间隔数秒复采对比增量。判定：活跃规则数 `MAIN.bans - MAIN.bans_completed` 持续增长（> `500`）、`MAIN.bans_req > 0`（或 `ban.list` 中大量未带 `C` 标记且含 `req.` 的条目），且 `MAIN.bans_lurker_tested` 两次采样无增长时，说明脚本写入了含 `req.*` 的非 lurker-friendly ban 规则，立即改写为仅引用 `obj.*` 属性的表达式，避免拖慢缓存命中读路径。
- [ ] **5. 核对前端静态资产是否启用内容哈希加 `immutable`**：分别检查入口 HTML 与其引用的 JS/CSS 响应头：`curl -sS -D - -o /dev/null "https://<domain>/" | tr -d '\r' | grep -iE '^(http/|cache-control:|cdn-cache-control:|etag:)'` 与 `curl -sS -D - -o /dev/null "https://<domain>/assets/app.<hash>.js" | tr -d '\r' | grep -iE '^(http/|cache-control:|etag:)'`。判定：出现任一反模式即修复：1）无哈希的 `index.html` / `sw.js` 误带 `immutable` 或长 `max-age`（> `60 s`）；2）带内容哈希的 JS/CSS 缺少 `max-age=31536000, immutable`。
- [ ] **6. 检查对象存储与前端 CI/CD 是否存在误删旧版资产隐患**：审查前端部署流水线脚本及对象存储 Bucket 生命周期策略。判定：流水线包含 `aws s3 sync --delete` 或 `rclone sync` 等同步删除旧版哈希文件的命令，或旧版资产保留时长不足 `7 天` 时，移除 `--delete` 并改用 Bucket 生命周期规则在 `≥ 7–30 天` 后自动清理旧版资产。
- [ ] **7. 核查发布期 404 白屏是否被边缘长负缓存锁死**：对刚发布的新资产 URL 探测状态码与 `Age`：`curl -sS --resolve "<domain>:443:<edge_ip>" -D - -o /dev/null "https://<domain>/assets/app.<new_hash>.js" | tr -d '\r' | grep -iE '^(http/|age:|cache-control:|cf-cache-status:|x-cache|cache-status:)'`。判定：对象存储已有文件但边缘仍返回 `404` 且 `Age > 0` 时，对该资产 URL 执行单条 Hard Purge，将静态资源路径的 `404` 负缓存压至 `≤ 5–10 s`，并修正发布顺序为先传新资产确认 200 再切 HTML。
- [ ] **8. 审计 Purge 控制面调用频率与队列堆积**：查询过去 24 小时 CDN Purge API 调用日志，按调用方 Token、方式（URL / Tag / Prefix / All）与状态码（`200` / `429`）汇总。判定：出现 `429 Too Many Requests` 或单小时调用逼近配额（如 Fastly `100,000/h`）的 `50%` 时，在源站侧上线 `1–3 s` 滑动窗口去重与批量合并的 Purge Coalescer，并限制批处理任务速率。
- [ ] **9. 审计 `Purge All` 权限边界与误操作隔离**：列举所有持有 CDN API Token 的 CI/CD 流水线、CMS 后台与个人账号权限清单。判定：日常发布或运营 Token 持有 `Purge All` 权限时立即降权，仅保留按指定 Zone 或 Tag 执行 `Soft Purge` 的最小权限；`Purge All` 收归带双人审批的独立应急凭证。
- [ ] **10. 验证多商 CDN 环境下跨商 Purge 编排同步率**：对同时挂在多家 CDN 上的测试 URL 触发一次联动 Purge，随后分别固定各商边缘 IP 探测 `ETag` 与 `Age`。判定：任一供应商延迟落后超过 `10 s`，或因标签语法差异（Fastly 空格分隔 `Surrogate-Key` vs Cloudflare 逗号分隔 `Cache-Tag`）导致静默失效时，在统一 Purge 编排器补齐格式适配器与失败重试告警。
- [ ] **11. 演练合规紧急下架（Hard Purge）的全球端到端 P99 生效时长**：在预发隔离路径写入含 `canary-v1` 的页面并预热至少 3 个跨洲 POP（美西、欧洲、亚太），替换源站为 `canary-v2` 后执行单次 Hard Purge 并每秒跨洲拨测。判定：任一区域超过 SLA（如 `5 s`）仍读到 `canary-v1` 时，核查该区域是否存在未接入 Purge 广播的二级自建代理或客户端长 TTL。
- [ ] **12. 误发全站 `Purge All` 引发源站回源过载时的 3 分钟应急止血**：按顺序执行：1）冻结所有后续 Purge 任务与批处理内容同步作业，防止二次清空；2）确认 L1+L2 Origin Shield 处于启用与健康状态，以两级请求合并压住单热点并发（见 EDGE-07）；3）对可降级的高耗资源动态读路径，在边缘临时拉长 `TTL` 与 `stale-while-revalidate` 或切至边缘静态兜底页，待源站 CPU 和连接池回落至 `60%` 以下再逐步恢复正常缓存头。

---

## 延伸阅读

- [EDGE-05｜缓存与源站防线｜多层 CDN 缓存与 Origin Shield：命中率退化放大、淘汰算法与源站保护护栏](./05-multi-tier-cache-origin-shield.md) — L1/L2 多层缓存结构与 Origin Shield 选址，理解为何应先清 L2 再清 L1。
- [EDGE-06｜缓存与源站防线｜缓存键设计与缓存投毒防线：查询参数爆炸、Vary 碎片化与 Web Cache Deception](./06-cache-key-vary-poisoning.md) — 缓存键规范化对 Purge 精准命中的影响，以及投毒/串号后的紧急 Hard Purge 止血流程。
- [EDGE-07｜缓存与源站防线｜请求合并与回源惊群治理：Collapsed Forwarding、stale-while-revalidate 与热点失效防雪崩](./07-request-coalescing-thundering-herd.md) — `Soft Purge` 配合 `stale-while-revalidate` 与 `stale-if-error` 消除失效回源尖峰。
- [EDGE-15｜端侧与移动韧性｜前端与移动端发布韧性：灰度分桶、旧版本长尾协议兼容、动态下发与端侧 Kill Switch](./15-client-release-hotfix-longtail.md) — Service Worker 缓存锁死与前端旧版本长尾资产兼容治理。
- [SRE-Platform · 渐进式发布、不可变产物与回滚控制环](https://zyaochen.github.io/sre-platform/) — 不可变制品库与端到端发布门禁设计。

---

## 参考文献

[1] P. McManus. RFC 8246: HTTP Immutable Responses, IETF Standards Track (2017) [https://datatracker.ietf.org/doc/html/rfc8246](https://datatracker.ietf.org/doc/html/rfc8246)

[2] R. Fielding, M. Nottingham, J. Reschke. RFC 9111: HTTP Caching, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9111](https://datatracker.ietf.org/doc/html/rfc9111)

[3] R. Fielding, M. Nottingham, J. Reschke. RFC 9110: HTTP Semantics, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

[4] M. Nottingham. RFC 9211: The Cache-Status HTTP Response Header Field, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9211](https://datatracker.ietf.org/doc/html/rfc9211)

[5] Alex Krivit, Tim Kornhammar, Connor Harwood (Cloudflare Blog). Instant Purge: invalidating cached content in under 150ms (Coreless Purge Part 3) (2024) [https://blog.cloudflare.com/instant-purge/](https://blog.cloudflare.com/instant-purge/)

[6] Cloudflare. Purge cache — Cloudflare Cache (CDN) Documentation (2026) [https://developers.cloudflare.com/cache/how-to/purge-cache/](https://developers.cloudflare.com/cache/how-to/purge-cache/)

[7] Cloudflare. Purge cache by cache-tags — Cloudflare Cache (CDN) Documentation (2026) [https://developers.cloudflare.com/cache/how-to/purge-cache/purge-by-tags/](https://developers.cloudflare.com/cache/how-to/purge-cache/purge-by-tags/)

[8] Cloudflare. Purge everything — Cloudflare Cache (CDN) Documentation (2026) [https://developers.cloudflare.com/cache/how-to/purge-cache/purge-everything/](https://developers.cloudflare.com/cache/how-to/purge-cache/purge-everything/)

[9] Fastly. Purging — Fastly Full-Site Delivery Documentation (2026) [https://www.fastly.com/documentation/guides/full-site-delivery/purging/](https://www.fastly.com/documentation/guides/full-site-delivery/purging/)

[10] Fastly. Getting started with purging — Fastly Documentation (2026) [https://www.fastly.com/documentation/guides/full-site-delivery/purging/getting-started-with-purging/](https://www.fastly.com/documentation/guides/full-site-delivery/purging/getting-started-with-purging/)

[11] Fastly. Working with surrogate keys — Fastly Documentation (2026) [https://www.fastly.com/documentation/guides/full-site-delivery/purging/working-with-surrogate-keys/](https://www.fastly.com/documentation/guides/full-site-delivery/purging/working-with-surrogate-keys/)

[12] Fastly. Soft purges — Fastly Documentation (2026) [https://www.fastly.com/documentation/guides/full-site-delivery/purging/soft-purges/](https://www.fastly.com/documentation/guides/full-site-delivery/purging/soft-purges/)

[13] Amazon Web Services. Invalidate files to remove content — Amazon CloudFront Developer Guide (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Invalidation.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Invalidation.html)

[14] Amazon Web Services. Pay for file invalidation — Amazon CloudFront Developer Guide (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/PayingForInvalidation.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/PayingForInvalidation.html)

[15] Varnish Cache. Purging and banning — Varnish Users Guide (2026) [https://www.varnish.org/docs/users-guide/purging/](https://www.varnish.org/docs/users-guide/purging/)

[16] Nate Schloss, Ben Maurer (Engineering at Meta). This browser tweak saved 60% of requests to Facebook (2017) [https://engineering.fb.com/2017/01/26/web/this-browser-tweak-saved-60-of-requests-to-facebook/](https://engineering.fb.com/2017/01/26/web/this-browser-tweak-saved-60-of-requests-to-facebook/)

[17] Patrick McManus (Mozilla Hacks). Using Immutable Caching To Speed Up The Web (2017) [https://hacks.mozilla.org/2017/01/using-immutable-caching-to-speed-up-the-web/](https://hacks.mozilla.org/2017/01/using-immutable-caching-to-speed-up-the-web/)

[18] MDN Web Docs. HTTP caching (2026) [https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Caching](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Caching)

[19] Ilya Grigorik, Jeff Posnick (web.dev). Prevent unnecessary network requests with the HTTP Cache (2018) [https://web.dev/articles/http-cache](https://web.dev/articles/http-cache)

[20] NGINX. Module ngx_http_proxy_module Documentation (2026) [https://nginx.org/en/docs/http/ngx_http_proxy_module.html](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)

---

上一篇：[EDGE-07｜缓存与源站防线｜请求合并与回源惊群治理：Collapsed Forwarding、stale-while-revalidate 与热点失效防雪崩](./07-request-coalescing-thundering-herd.md) · [目录](./README.md) · 下一篇：[EDGE-09｜边缘计算与流量治理｜边缘计算沙箱运行时：V8 Isolate 与 Wasm 冷启动、CPU 墙钟限额与多租户隔离边界](./09-edge-compute-isolate-wasm.md)
