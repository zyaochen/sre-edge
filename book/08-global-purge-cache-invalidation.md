# EDGE-08｜缓存与源站防线｜全局瞬时失效与版本化缓存：Purge 广播一致性、Surrogate-Key 级联与不可变资产策略

> **一句话**：内容更新既不能全靠短 TTL 牺牲源站护盾，也不能把全站 `Purge All` 当成日常发布按钮；全球边缘缓存失效的工程正解，是把 90% 的静态资产变成带内容哈希的永久不可变对象（原子切 HTML 指针），再把其余需要即时下架或联动的动态页交给「Surrogate-Key 定向标签 + Soft Purge 软清 + 百毫秒级多播控制面」。
>
> 🎯 **这篇文档解决什么问题**：定量拆解全球内容发布与紧急失效中反复酿成事故的四类根因：1）仅改动全站 `2%` 的商品页却随手触发全站 `Purge All`，令 `100,000 QPS` 站点的源站回源从 `4,000 QPS`（`2.62 Gbps`）瞬间放大 `25.0×` 至 `100,000 QPS`（`65.54 Gbps`），而改用 `Surrogate-Key + Soft Purge + SWR` 可把峰值回源削减 `95.98%` 至 `4,020 QPS`；2）中心控制器分批直推 `300` 个 POP 导致 Purge 全球 P99 传播拖到 `2,315 ms` 且易形成队列积压，而两层区域中继树或去中心多播发布订阅可将 P99 压至 `120–150 ms`（对标 Cloudflare 2024 Coreless Purge 全球 P50 < `150 ms` 实测）；3）单个边缘对象塞入 `32` 个高基数 `Surrogate-Key`，`500 万` 对象单 POP 反向索引内存就会膨胀到 `9,765.62 MiB`（`9.54 GiB`），甚至触发 Fastly `16 KB` 头截断导致漏清；4）前端发布先覆盖或删除旧版静态包再切换 `index.html`，在 `480 s`（8 分钟）缓存重叠窗内即给 `10,000 PV/min` 站点制造 `80,000` 次脚本/样式 404 白屏。
>
> 使用方式：第 1 章定量对比 `Purge All`、前缀清除、`Surrogate-Key` 硬清与 `Soft Purge` 的回源冲击与广播拓扑延迟；第 2 章拆解 `Surrogate-Key` / `Cache-Tag` 反向索引内存算术、截断限额与 Varnish `Purge` vs `Ban` 机制；第 3 章详解 RFC 8246 不可变版本化资产（`immutable`）与「传新→切入口→留旧 ≥ 7 天」三步原子发布规范；第 4 章解析多级控制面限流、Origin Shield 双层同步清除与发布权限红线；第 5 章复盘 Facebook 与 Firefox 49 联合实测（静态资源请求削减 `60%`）、Cloudflare 2024 Coreless Purge（P50 < `150 ms`）公开工程数据及一起复合示意事故推演；值班排障可直接翻到第 6 章 Runbook。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **全站 `Purge All` 等同于主动制造全球冷启动风暴，日常发布应走定向标签 + Soft Purge**：Cloudflare 官方文档明确警告，触发 `Purge everything` 后全区域缓存内容会同时清空，随后全部请求都会直接穿透源站 [[8]](https://developers.cloudflare.com/cache/how-to/purge-cache/purge-everything/)。在 `100,000 QPS`、稳态 CHR `96%`（回源 `4,000 QPS` / `2.62 Gbps`，平均对象 `80 KiB`）的站点上，当仅改动 `2%` 内容时，全站 `Purge All` 会把源站峰值推到 `100,000 QPS`（`25.0×`，`65.54 Gbps`）；改用 `Surrogate-Key` 硬清为 `5,920 QPS`（`1.48×`），叠加 Fastly `Soft Purge`（将对象标为 stale 而非直接删除）与 `stale-while-revalidate` 异步刷新后，回源峰值仅 `4,020 QPS`（`1.005×`，较 `Purge All` 削减 `95.98%`，见算例 1）[[12]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/soft-purges/)。
- **百毫秒级全球 Purge 依赖分层或去中心多播，而非中心控制面轮询**：在 `300` 个全球 POP 的模型中，单中心控制器按每批 `20` 连接跨洲直推（`120 ms` RTT）需要 `15` 轮，P50 为 `915.0 ms`、遇单次丢包重试 P99 达 `2,315.0 ms`；改用两层区域中继广播树（`10` 中继 × `30` POP）或去中心多播发布订阅后，P99 分别降至 `150.0 ms`（提速 `15.43×`）与 `120.0 ms`（提速 `19.29×`，见算例 2）。Cloudflare 在 2024 年公开的 *Coreless Purge* 架构实测中，将按 tag、hostname 和 prefix 的全球 Purge P50 延迟压到了 `150 ms` 以内，较 2022 年 5 月改善 `90%` [[5]](https://blog.cloudflare.com/instant-purge/)。
- **`Surrogate-Key` / `Cache-Tag` 反向索引有明确内存与协议头上限，滥打高基数标签会反噬命中率**：按每条反向索引项 `64 B` 测算，单 POP 存放 `100 万` 对象时，`4` 标签/对象仅占 `244.14 MiB`，升至 `32` 标签/对象即膨胀至 `1,953.12 MiB`（`1.91 GiB`）；到 `500 万` 对象 × `32` 标签时高达 `9,765.62 MiB`（`9.54 GiB`，见算例 4）。同时 Fastly 规定单个 `Surrogate-Key` token 不得超过 `1 KB`、整个头长度上限 `16 KB`，超限后当前及后续标签会被直接忽略 [[11]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/working-with-surrogate-keys/)。
- **静态资产首选「内容哈希文件名 + RFC 8246 `immutable`」将失效问题转化为版本指针切换**：AWS CloudFront、MDN 与 web.dev 均建议频繁变更的静态文件采用版本化文件名而非高频 Invalidation [[13]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Invalidation.html) [[18]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Caching) [[19]](https://web.dev/articles/http-cache)。在日均 `2 亿` 静态请求（`45%` 刷新重复访问 = `9,000 万` 次 304 验证）的站点中，采用内容哈希 + `max-age=31536000, immutable`（按 `85%` 浏览器生效覆盖计）每日可省下 `7,650 万` 次条件验证与 `62.67 GB` 纯协议头流量（见算例 5），与 2017 年 Facebook 联合 Firefox 49 / Chrome 将服务器静态资源请求削减 `60%` 的真实数据同向印证 [[1]](https://datatracker.ietf.org/doc/html/rfc8246) [[16]](https://engineering.fb.com/2017/01/26/web/this-browser-tweak-saved-60-of-requests-to-facebook/) [[17]](https://hacks.mozilla.org/2017/01/using-immutable-caching-to-speed-up-the-web/)。发布时严格按「传新资产→切 HTML→旧版至少保留 ≥ 7 天」执行，可覆盖 `480 s` 缓存重叠窗及 `3,600 s` SPA 长会话，基本消除发布期 404 错配白屏（见算例 3）。

本篇在全书四个核心维度上的落点如下：在路由与收敛维度上，拆解全球 300 POP 级 Purge 控制面从中心直连向分层/去中心多播演进的收敛延迟与丢包重试边界；在命中与护源维度上，定量对比 `Purge All`、`Surrogate-Key` 硬清与 `Soft Purge + SWR` 对源站回源 QPS、带宽及边缘索引内存的截然不同影响；在端网与体验维度上，阐明内容哈希 + `immutable` 消除浏览器 304 往返的体感收益，以及双版本共存期避免 SPA 懒加载 404 白屏的硬顺序；在经济与韧性维度上，结合 CloudFront Invalidation 计费与 Fastly `100,000 purges/hour` 限额给出低成本、可审计的失效治理门禁。

![内容更新首选不可变版本化，次选标签 Soft Purge，禁日常全清](assets/08-global-purge-cache-invalidation/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 误发 `Purge All` 冲击有多大、百毫秒全球 Purge 怎么做到 | 回源放大算术、`Soft Purge`、区域中继树与 Coreless 多播 | Cloudflare Instant Purge、Fastly Soft Purge |
| 第 2 章 | `Surrogate-Key` 为何漏清、Varnish `Ban` 为何拖慢读延迟 | 反向索引内存模型、`16 KB` 截断上限、`Purge` vs `Ban Lurker` | Fastly Surrogate-Key、Cloudflare Cache-Tag、Varnish |
| 第 3 章 | 如何告别静态资源频繁 Purge 与发布期 404 白屏 | 内容哈希、RFC 8246 `immutable`、三步原子发布与双版本保留窗 | 构建器 Fingerprinting、对象存储生命周期 |
| 第 4 章 | 控制面限流排队、L1/L2 清除顺序与权限失控怎么治理 | Shield 双层同步、批合并去重、CloudFront 失效配额与审批隔离 | CDN Purge API、CI/CD 权限分层 |
| 第 5 章 | Facebook 减负 60% 与 Cloudflare 150 ms Purge 的真实经验 | Meta/Mozilla 2017 实测、Cloudflare 2024 Coreless 与示意推演 | Engineering at Meta、Cloudflare Blog |
| 第 6 章 | 值班排查旧内容清不掉、回源脉冲或前端发布 404 怎么做 | 12 项量化排障清单与端到端 Purge/版本验证命令 | `curl`、RFC 9211 `Cache-Status`、Purge API |

---

## 第 1 章 · 全局 Purge 爆炸半径与百毫秒广播控制面

HTTP 缓存失效的原生协议机制（RFC 9111 §4.4）仅覆盖同源非安全方法（如 `POST`/`PUT`/`DELETE`）经由同一缓存代理时的局部自动失效 [[2]](https://datatracker.ietf.org/doc/html/rfc9111)；但在全球分布式 CDN 中，内容写入发生在中心源站或 CMS 后台，写流量根本不经过全球几百个边缘 POP。于是 CDN 厂商需要构建一套独立于数据面之外的全球 Purge 控制面（如 Cloudflare Purge Cache [[6]](https://developers.cloudflare.com/cache/how-to/purge-cache/) 与 Fastly Purging [[9]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/)），把失效指令从 API 入口在百毫秒至数秒内广播到每一个 L1 边缘节点与 L2 Origin Shield。

### 1.1 算例 1：`Purge All` vs `Prefix` vs `Surrogate-Key` 与 `Soft Purge` 的回源冲击

内容运营最容易犯的运维错误，是把「全站清空（Purge All / Purge Everything）」当作发布后的常规保底操作。Cloudflare 文档在 `Purge everything` 页面中醒目提醒：全站清空会一次性移除该 Zone 的全部缓存对象，导致接下来的所有用户请求瞬间穿透回源站，仅建议在明确需要全量重置且源站具备承压余量时使用 [[8]](https://developers.cloudflare.com/cache/how-to/purge-cache/purge-everything/)。

设某内容与电商站点总边缘流量为 `100,000 QPS`，稳态请求命中率 `CHR = 96%`（稳态回源 `4,000.0 QPS`），平均响应对象大小 `80 KiB`（稳态回源带宽 `2.62 Gbps`，按十进制 $`10^9\text{ bps}`$ 与 $`1\text{ KiB} = 1{,}024\text{ B}`$ 计）。某次日常内容发布实际只修改了占总流量 `2%` 的商品详情页（`2,000 QPS`），按 `calc/08.py` 算例 1 对比五种失效动作引发的瞬时源站冲击：

| 失效策略（针对 2% 内容变更） | 瞬时源站回源 QPS | 相对稳态放大倍数 | 瞬时回源带宽 | 较 `Purge All` 削峰比例 |
|---|---:|---:|---:|---:|
| 稳态基线（无 Purge） | 4,000.0 | 1.000× | 2.62 Gbps | 96.00% |
| `Surrogate-Key + Soft Purge + SWR`（推荐） | 4,020.0 | 1.005× | 2.63 Gbps | 95.98% |
| `Surrogate-Key` 硬清（仅清 2% 对象） | 5,920.0 | 1.480× | 3.88 Gbps | 94.08% |
| `Prefix` 前缀硬清（波及 15% 流量） | 18,400.0 | 4.600× | 12.06 Gbps | 81.60% |
| 全站 `Purge All`（100% 冷清） | 100,000.0 | 25.000× | 65.54 Gbps | 0.00% |

![仅改动 2% 内容时，Purge All 会把源站回源放大 25 倍](assets/08-global-purge-cache-invalidation/fig-02.svg)

图 2 的对比一眼分高下：同样只改了 `2%` 的页面，全站 `Purge All` 会把源站瞬间推向 `25.0×` 过载（`65.54 Gbps`），相当于人为对自家源站发起一场满负载 DDoS 攻击；而采用 `Surrogate-Key + Soft Purge` 后，Fastly（或同类支持软失效的 CDN）并不会把对象从边缘物理删除，而是将其剩余 TTL 标记为过期（`stale`）[[12]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/soft-purges/)。后续请求抵达时，边缘立即走 EDGE-07 的 `stale-while-revalidate`（结合条件请求 `If-None-Match` [[3]](https://datatracker.ietf.org/doc/html/rfc9110)）在后台单路平滑拉取新版；哪怕源站恰好此刻短暂返回 5xx，边缘仍能靠 `stale-if-error` 兜底展示旧版而不至于全站白屏。

### 1.2 算例 2：300 POP 全球 Purge 广播拓扑的 P50 / P99 延迟拆解

当合规紧急下架或遭遇 EDGE-06 的缓存投毒需要真正「百毫秒级全球同步清除」时，Purge 控制面的网络拓扑决定了 P99 生效窗口。按 `calc/08.py` 算例 2，对全球 `300` 个 POP 对比三种控制面广播架构（设本地索引落盘生效 `15 ms`）：

| 全球 Purge 广播拓扑（300 POP） | 全球 P50 传播延迟 | 全球 P99 延迟（含重试） | 单节点最大扇出 | P99 较中心直连提速 |
|---|---:|---:|---:|---:|
| 中心控制器分批直连（20 并发/轮，120 ms 跨洲 RTT） | 915.0 ms | 2,315.0 ms | 300.0 | 1.00× |
| 两层区域中继广播树（10 区域中继 × 30 POP） | 100.0 ms | 150.0 ms | 30.0 | 15.43× |
| 去中心多播发布订阅（就近入口免跨洲回中心） | 70.0 ms | 120.0 ms | 30.0 | 19.29× |

![两层区域中继与去中心多播可将 300 POP Purge P99 压至 150 ms 内](assets/08-global-purge-cache-invalidation/fig-03.svg)

图 3 背后对应的正是现代 CDN Purge 控制面的真实演进方向：早期架构把全球 API 请求统一汇聚到单一中心数据库落盘后再向数百个 POP 扇出，一旦中心队列抖动或出现跨洋丢包，P99 动辄拖到数秒甚至数十秒；新一代去中心架构（如 Cloudflare 2024 年发布的 Coreless Purge [[5]](https://blog.cloudflare.com/instant-purge/)）让 Purge 指令在距调用方最近的边缘节点就地接入多播发布订阅网络，借区域中继并行扩散并在各 POP 内存索引中原子生效，将全球按 tag/hostname/prefix 清除的中位延迟压到了 `150 ms` 以内。

---

## 第 2 章 · `Surrogate-Key` 反向索引算术、截断上限与 Varnish `Ban` 陷阱

在内容管理、新闻聚合与电商系统中，一次底层数据更新往往同时影响成百上千个不同路径的缓存页：比如修改了某款商品价格，需要同步刷新该商品详情页 `/item/8821`、它所属的类目列表页 `/cat/phones`、首页推荐 JSON `/api/home` 以及多语言镜像页。靠业务代码手动拼接所有受影响 URL 去逐条调用 URL Purge 几乎不可维护；为此现代 CDN 普遍提供内容标签失效（Fastly 称为 `Surrogate-Key` [[11]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/working-with-surrogate-keys/)，Cloudflare 称为 `Cache-Tag` [[7]](https://developers.cloudflare.com/cache/how-to/purge-cache/purge-by-tags/)）。

![三大缓存失效模式：硬清、Soft Purge 与 Varnish Ban 对照](assets/08-global-purge-cache-invalidation/fig-04.svg)

### 2.1 算例 4：反向索引内存膨胀与 `16 KB` 静默截断红线

源站在返回 HTTP 响应时附带空格（Fastly `Surrogate-Key`）或逗号（Cloudflare `Cache-Tag`）分隔的标签头，例如：

```http
HTTP/1.1 200 OK
Cache-Control: public, max-age=3600, stale-while-revalidate=300
Surrogate-Key: item-8821 cat-phones brand-acme home-featured
```

边缘节点在写入对象缓存的同时，需要在本地维护一张反向映射索引（Tag → Object Hash 列表），这样当收到 `PURGE key=item-8821` 时才能在 $`O(\text{关联对象数})`$ 时间内定位并失效所有关联对象。这张反向索引驻留在宝贵的边缘节点内存中，其空间随「缓存对象数 $`N`$ × 每对象平均标签数 $`K`$」线性膨胀。按 `calc/08.py` 算例 4（单条索引项及哈希桶元数据保守按 `64 B` 计，以 `1 MiB = 1,048,576 B` 核算）：

| 单 POP 缓存对象规模 ($`N`$) | 4 标签/对象占用内存 | 12 标签/对象占用内存 | 32 标签/对象占用内存 |
|---:|---:|---:|---:|
| 100k 对象 | 24.41 MiB | 73.24 MiB | 195.31 MiB |
| 500k 对象 | 122.07 MiB | 366.21 MiB | 976.56 MiB |
| 1,000k（1M）对象 | 244.14 MiB | 732.42 MiB | 1,953.12 MiB |
| 5,000k（5M）对象 | 1,220.70 MiB | 3,662.11 MiB | 9,765.62 MiB |

![500 万对象各绑 32 个标签时，单 POP 反向索引耗内存 9.54 GiB](assets/08-global-purge-cache-invalidation/fig-05.svg)

图 5 与一线文档共同划定了标签设计的三条硬红线：
1. **严格控制每对象标签数量与基数（推荐 ≤ 8–12 个业务聚合标签）**：把列表页中 200 个商品的明细 ID 全部塞进一个 `Surrogate-Key` 响应头，不仅在自建代理上会瞬间吃掉数 GiB 内存挤压热对象池，在托管 CDN 上还会撞上协议头截断红线——Fastly 官方明确限制单个 `Surrogate-Key` token 不超过 `1 KB`、整个 `Surrogate-Key` 响应头总长度不超过 `16 KB`，一旦触顶，正在解析的当前 token 及之后的所有 token 会被静默忽略，结果就是排在后面的商品更新时永远清不掉该列表页 [[11]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/working-with-surrogate-keys/)。
2. **边缘对外下发前剥离内部标签头**：Fastly 会在向终端浏览器下发响应前自动移除 `Surrogate-Key` 头 [[11]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/working-with-surrogate-keys/)；如果使用自建 Varnish/NGINX 或其他网关，需在出站阶段手动剥离内部标签头，防止向外部泄露内部数据库主键、租户 ID 或内容关系拓扑。
3. **聚合层与明细层分离**：列表页只绑定类目/频道级标签（如 `cat-phones`、`feed-tech`），不在一页里堆砌上百个明细 SKU 标签；精细价格或库存则剥离成独立小 JSON 片段或走短 TTL + SWR。

### 2.2 自建 Varnish 的 `Purge` vs `Ban` 与 `Ban Lurker` 性能边界

在自建边缘缓存（尤其是 Varnish Cache）中，精准单对象失效与批量模式失效分别对应两种底层机制 [[15]](https://www.varnish.org/docs/users-guide/purging/)：
- **`Purge`（哈希精准清除）**：对特定 URL 发起 `HTTP PURGE` 请求（在 `vcl_recv` 中经 ACL 白名单鉴权后 `return (purge)`），Varnish 直接按哈希定位该对象并连同其全部 `Vary` 变体立即释放内存，时间复杂度 $`O(1)`$，几乎零副作用 [[15]](https://www.varnish.org/docs/users-guide/purging/)。
- **`Ban`（规则链表模式匹配）**：当需要按正则或自定义头（如 `ban obj.http.x-cache-tag ~ item-8821`）批量失效时，Varnish 不会立刻全量扫描缓存，而是把这条 ban 表达式追加到全局 ban list 链表；后续读请求命中旧对象时，需要逐条检查时间戳晚于该对象的所有 ban 规则。如果运维脚本每分钟高频写入大量非 lurker-friendly 的 `req.*` ban 规则，ban list 会持续拉长并拖慢每一次缓存命中。工程上需确保 ban 表达式只引用 `obj.*` 属性（如 `obj.http.x-url`、`obj.http.x-cache-tag`），这样后台 Ban Lurker 线程才能异步扫描并回收过期对象与旧 ban 规则，保持 ban list 长度接近于零 [[15]](https://www.varnish.org/docs/users-guide/purging/)。

---

## 第 3 章 · 不可变版本化资产（RFC 8246 `immutable`）与三步原子发布

缓存工程里最优雅的失效策略，就是让 90% 的静态资源（JS、CSS、字体、图片、Wasm 包）根本不需要失效。只要构建工具为每个静态文件按内容计算哈希指纹（如 `app.9f4c2a1e.js`），任何 1 字节代码修改都会生成全新的 URL；在各自生命周期内，旧 URL 始终指向旧版本内容，新 URL 指向新版本内容 [[18]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Caching) [[19]](https://web.dev/articles/http-cache)。AWS CloudFront 官方文档在失效章节开篇即明确建议：对于频繁更新的文件，优先采用版本化文件名（Versioned File Names）替代主动调用 Invalidation [[13]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Invalidation.html)。

### 3.1 算例 5：RFC 8246 `immutable` 削减 85% 浏览器刷新 304 验证

即便把带内容哈希的静态资源设了 `Cache-Control: public, max-age=31536000`（1 年），在没有 `immutable` 扩展之前，只要用户按下浏览器刷新按钮（Reload），传统浏览器依然会对页面引用的几十个未过期静态资源逐一发出带 `If-None-Match` 的条件请求，等待边缘或源站返回一堆 `304 Not Modified` [[1]](https://datatracker.ietf.org/doc/html/rfc8246) [[17]](https://hacks.mozilla.org/2017/01/using-immutable-caching-to-speed-up-the-web/)。

Patrick McManus（Mozilla）于 2017 年 9 月推动发布 Standards Track 规范 RFC 8246（*HTTP Immutable Responses*）：响应头携带 `Cache-Control: public, max-age=31536000, immutable` 即向客户端承诺「该资源在其新鲜度生命周期内绝不会原地变更」，浏览器即便在用户显式刷新页面时也无需发起条件验证，直接从本地磁盘/内存缓存零网络往返加载 [[1]](https://datatracker.ietf.org/doc/html/rfc8246)。

按 `calc/08.py` 算例 5 核算一个日均 `200,000,000` 次静态资源访问（其中 `45%` 为活跃用户重复刷新或回访，对应 `90,000,000` 次条件验证，单次 304 往返请求/响应头按 `0.8 KiB` 计）的站点收益：

| 静态资产缓存策略 | 日均 304 条件验证请求 | 平均验证 QPS | 日均协议头往返流量 | 免验证本地直出削减率 |
|---|---:|---:|---:|---:|
| 传统短 TTL（10 min）+ `ETag` 验证 | 90.00 M次/日 | 1,041.67 QPS | 73.73 GB/日 | 0.0% |
| 内容哈希 + `immutable`（按 85% 覆盖计） | 13.50 M次/日 | 156.25 QPS | 11.06 GB/日 | 85.0%（省 76.50 M次 / 62.67 GB） |

![内容哈希加 immutable 可削减 85% 静态刷新 304 验证请求](assets/08-global-purge-cache-invalidation/fig-07.svg)

注意一条对应反面红线：不要给不带内容哈希的入口文件（如 `index.html`、`manifest.json` 或 `sw.js`）加上 `immutable` 或长 `max-age`——一旦浏览器把没有哈希的 `index.html` 锁在本地缓存 1 年，服务端即便对全球 CDN 反复执行 Purge，终端用户依然会在本地运行旧版本前端。入口 HTML 应当采用 `Cache-Control: public, max-age=0, must-revalidate`（浏览器端始终轻验证）叠加 `CDN-Cache-Control: max-age=300, stale-while-revalidate=120`（边缘短缓存，发布时按 URL/Tag 精准 `Soft Purge`）。

### 3.2 算例 3：三步原子发布与旧版资产 ≥ 7 天保留窗口

采用「入口 HTML + 不可变哈希静态资产」分离模式后，生产发布中最常踩穿的事故叫发布错配白屏（Asset Skew / Split-Brain Deploy）：
- **错误顺序 A（先切 HTML 再传新资产）**：新 `index.html` 已经上线并指向 `app.b2c3.js`，对象存储还没传完新包，用户请求直接命中 `404`（如果边缘还开了 404 负缓存，甚至会把缺页锁死几分钟）；
- **错误顺序 B（上传新资产的同时同步覆盖或删除旧资产）**：正在缓存期内的旧 `index.html` 依然指向旧版 `app.a1b2.js`，或者已经打开 SPA 单页应用长达半小时的用户点击了某个懒加载路由去拉旧版 `chunk-pay.a1b2.js`，结果全线 404 白屏。

按 `calc/08.py` 算例 3 量化最小安全双版本保留窗：设入口 HTML 边缘 `TTL = 300 s`、`SWR = 120 s`、浏览器 `max-age = 60 s`，三者叠加的缓存重叠窗口即达 `480.0 s`（`8.0 min`）；在 `10,000 PV/min` 的站点上，如果发布瞬间同步删掉旧版静态包，仅这 8 分钟就会造成 `80,000.0` 次页面加载失败。再叠加单页应用用户平均停留 `3,600 s`（1 小时）的按需分块加载长尾，理论最小安全保留时长达 `4,080.0 s`（`68.0 min`）。考虑到部分桌面标签页跨天停留及回滚需要，工程落地基线应当把旧版本带哈希资产在对象存储保留至少 7 天（推荐 14–30 天，配合对象存储生命周期规则自动清理）。

![不可变资产发布需严格按「传新资产→切入口→留旧 ≥ 7 天」三步走](assets/08-global-purge-cache-invalidation/fig-06.svg)

下面是一份清晰区分不可变静态包与入口 HTML 缓存策略的 NGINX 边缘配置片段（基于 `ngx_http_proxy_module` [[20]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)，HTTPS 回源已配齐 SNI、Host 与 HTTP/1.1 Keep-Alive）：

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

## 第 4 章 · 控制面限流、L1/L2 双层清零与失效权限红线

当业务从单站点扩展到多租户 CMS、自动化价格同步与多商 CDN 协同（见 EDGE-03）时，Purge 控制面自身就会成为高危故障源，需守住四条架构边界：

1. **防控制面 API 限流与队列积压（Batch + Deduplicate）**：主流 CDN 均对 Purge 控制面设有速率与配额上限——例如 Fastly 对 URL 和 Surrogate-Key Purge 的每客户平均限额为 `100,000 purges/hour`，而 `Purge All` 还会占用全局 API 限流配额 [[10]](https://www.fastly.com/documentation/guides/full-site-delivery/purging/getting-started-with-purging/)；AWS CloudFront 的 Invalidation 也按路径计费（每账号每月含 1,000 条免费路径，通配符如 `/*` 计 1 条路径）并设限额 [[13]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Invalidation.html) [[14]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/PayingForInvalidation.html)。如果上游商品库发生批量回刷（例如一分钟改了 50 万条记录），每条 DB 变更事件直接同步发一条 Purge HTTP 请求会瞬间把控制面限流打爆、导致真正紧急的失效指令排在几小时的队尾。正确做法是在源站与 CDN 之间加一层失效聚合网关（Purge Coalescer）：按 `1–3 s` 滑动窗口对重复 `Surrogate-Key` 去重或收敛为粗粒度聚合标签以节省配额（Fastly 与 CloudFront 批量请求中每个独立 key/path 仍逐条计入限额或计费），并合并打包以降低 HTTP API 调用频次，同时预留高优急救通道给安全下架与投毒止血专用。
2. **L1 边缘与 L2 Origin Shield 的清除顺序（防回填旧内容）**：在多层缓存拓扑（见 EDGE-05）中，如果只清除了 L1 边缘 POP 而忘记清（或晚清了）L2 Origin Shield，L1 在失效后第一毫秒回源 L2 就会把旧内容重新拉回来并重新锁满一个完整 TTL。自建两级缓存执行清除时，顺序应当是「先清 L2 Origin Shield，确认生效后再清 L1 边缘 POP」；托管 CDN（如 Fastly Shielding / Cloudflare Tiered Cache）的全局 Purge API 会自动在两层同步失效，但多商 CDN 架构下编排器仍需并发通知全部在役供应商。
3. **区分「发布刷新（Soft Purge）」与「安全删除（Hard Purge）」权限隔离**：CI/CD 与内容运营后台的 API Token 仅授予按白名单域名/标签执行 `Soft Purge` 的最小权限；能够触发 `Purge All` 或全前缀 Hard Purge 的高危权限需剥离出日常自动化流水线，纳入双人审批与全量审计日志。
4. **验证清除结果不靠「猜」，靠 RFC 9211 `Cache-Status` 与 `Age` 闭环**：每一次紧急 Purge 下发后，通过固定边缘 IP 拨测核对响应 `Age` 归零、`ETag` 切换或 `Cache-Status` 出现 `fwd=miss` / `stored` [[4]](https://datatracker.ietf.org/doc/html/rfc9211)，确保没有因为 URL 规范化差异（如尾部斜杠、大小写、编码参数）造成「API 返回 200 但实际缓存键没对上」的假清除。

![全局失效与不可变版本化发布六项工程门禁](assets/08-global-purge-cache-invalidation/fig-09.svg)

---

## 第 5 章 · 公开工程实践与复合事故推演

![从 RFC 8246 到标签 Soft Purge 与 150 ms Coreless Purge 的三阶段演进](assets/08-global-purge-cache-invalidation/fig-08.svg)

### 5.1 【公开事件·审计报告】Facebook 联合 Firefox 49（`immutable`）与 Chrome 刷新优化削减 60% 静态资源请求

- **背景与发表**：2017 年 1 月 26 日，Facebook 工程师 Nate Schloss 与 Ben Maurer 在 Engineering at Meta 公开文章 *This browser tweak saved 60% of requests to Facebook* [[16]](https://engineering.fb.com/2017/01/26/web/this-browser-tweak-saved-60-of-requests-to-facebook/)，同日 Mozilla 的 Patrick McManus 在 Mozilla Hacks 同步发布 *Using Immutable Caching To Speed Up The Web* [[17]](https://hacks.mozilla.org/2017/01/using-immutable-caching-to-speed-up-the-web/)，该实践随后于 2017 年 9 月沉淀为 IETF Standards Track 规范 RFC 8246 [[1]](https://datatracker.ietf.org/doc/html/rfc8246)。
- **核心实测与启示**：Facebook 早就采用带内容哈希的 URI 版本化静态资产策略，但他们观测到社交信息流用户频繁刷新页面，导致浏览器向服务器发送海量本无必要的条件验证（`304 Not Modified`）请求。在推动 Firefox 49 率先支持 `Cache-Control: immutable` 并与 Chrome 协同改进刷新缓存机制后，发往 Facebook 服务器的静态资源请求直接减少了 `60%`，页面加载速度同步大幅改善 [[16]](https://engineering.fb.com/2017/01/26/web/this-browser-tweak-saved-60-of-requests-to-facebook/) [[17]](https://hacks.mozilla.org/2017/01/using-immutable-caching-to-speed-up-the-web/)。这组公开数据从根本上改变了前端与边缘协作范式：用不可变 URI 配合 `immutable` 消灭条件验证，比把精力花在扩容 304 处理集群和调短 TTL 划算一个数量级。

### 5.2 【公开事件·审计报告】Cloudflare 2024 Coreless Purge 将全球多维 Purge 延迟压入 150 ms

- **背景与实测**：2024 年，Cloudflare 工程师 Alex Krivit、Tim Kornhammar 与 Connor Harwood 在 *Coreless Purge* 系列第三篇 *Instant Purge: invalidating cached content in under 150ms* 中公开了其全球去中心失效控制面演进结果：按 cache-tags、hostnames 与 prefixes 发起的全球 Purge 延迟中位数（P50）压至 `150 ms` 以内，相比 2022 年 5 月的旧架构实现 `90%` 延迟改善 [[5]](https://blog.cloudflare.com/instant-purge/)。
- **工程启示**：控制面去掉中心单点瓶颈后，业务才能真正摆脱「不敢设长 TTL 怕内容改不掉」的心理包袱——只有当定向标签 Purge 稳定在百毫秒级，线上才敢放心地把商品/资讯页边缘 TTL 设到数小时乃至数天，把稳态 CHR 推上 `96%+` 的护源甜区。

### 5.3 【示意】误触发全站 `Purge All` 叠加前端早删旧静态包引发双杀故障

以下为按机制构造的示意场景，数字为 `calc/08.py` 算例推演结果。

某全球电商站点稳态总流量 `100,000 QPS`、边缘 CHR `96%`（稳态回源 `4,000.0 QPS` / `2.62 Gbps`，平均对象 `80 KiB`），入口 HTML 设了 `300 s` 边缘 TTL、`120 s` SWR 与 `60 s` 浏览器 `max-age`，日均 PV 折合高峰 `10,000 PV/min`。大促前一次只涉及 `2%` 商品页与一套新版前端 JS 的例行发布中，流水线存在两处隐患：1）前端构建脚本开启了对象存储 `sync --delete` 同步模式，上传新版 `app.b2c3.js` 时顺手删掉了旧版 `app.a1b2.js`；2）发布脚本收尾步骤图省事，没有按 `Surrogate-Key` 软清，而是直接调用了全站 `Purge All`。

- **故障爆发**：`Purge All` 落地的第一秒，全站 `100%` 边缘对象冷清，源站回源 QPS 从 `4,000.0` 瞬间放大 `25.0×` 冲上 `100,000.0 QPS`，回源带宽从 `2.62 Gbps` 放大至 `65.54 Gbps`，把中心源站出口链路和应用集群瞬间打满；与此同时，尽管全站发了 Purge，但浏览器本地 `60 s` 缓存与尚未完成传播的边缘节点仍持有旧版 `index.html`（叠加 `sync --delete` 删除旧资产期间的 `480.0 s` 缓存重叠窗），高峰 `10,000 PV/min` 下数万名用户加载 `app.a1b2.js` 遭遇 `404` 页面白屏（完整 8 分钟重叠窗可触发 `80,000.0` 次失败），长尾已打开页面的 SPA 结算懒加载同样报错。
- **根治动作**：1）移除前端发布脚本里的 `--delete`，严格按「先传带哈希新资产 + 拨测 200 → 再发布新 `index.html` → 旧资产借对象存储生命周期保留 `≥ 7 天`」执行，并给全部带哈希静态资产下发 `Cache-Control: public, max-age=31536000, immutable`（日省 `7,650 万` 次 304 验证与 `62.67 GB` 头流量）；2）撤销 CI/CD 的 `Purge All` 权限，仅保留经聚合网关去重的 `Surrogate-Key + Soft Purge + SWR` 接口，同等 `2%` 内容更新的回源峰值从 `100,000 QPS` 降至 `4,020.0 QPS`（削减 `95.98%`）。

---

## 第 6 章 · Runbook：全局 Purge 一致性、标签截断与版本化发布排障清单

- [ ] **1. 核查内容更新后「Purge 返回成功但用户仍看旧页」的四大根因**：固定单个边缘 IP 对比响应头与 `ETag`：`curl -sS --resolve "<domain>:443:<edge_ip>" -D - -o /dev/null "https://<domain><path>" | tr -d '\r' | grep -iE '^(http/|etag:|last-modified:|age:|cache-control:|cdn-cache-control:|cache-status:|cf-cache-status:|x-cache)'`；判定：依次排查——1）`Age` 仍在递增说明 Purge 未命中真实缓存键（核对 Query 排序、大小写、协议 `http`/`https` 或末尾 `/` 差异）；2）`Age` 已归零但 `ETag` 仍是旧值说明只清了 L1 没清 L2 Origin Shield（立刻补清 L2 后再清 L1）；3）边缘已返回新 `ETag` 但用户仍看旧版说明浏览器本地 `max-age` 未过期或误加了 `immutable`。
- [ ] **2. 排查 `Surrogate-Key` / `Cache-Tag` 长度超限静默截断**：从源站直连拉取典型列表页的标签头，按首个冒号拆分并严格按字节统计与汇总多行同名头：`curl -sS -D - -o /dev/null "https://<origin_host>/cat/phones" | tr -d '\r' | LC_ALL=C awk '{p=index($0,":"); if(p>0){k=substr($0,1,p-1); lk=tolower(k); gsub(/^[ \t]+|[ \t]+$/,"",lk); if(lk=="surrogate-key"||lk=="cache-tag"){v=substr($0,p+1); gsub(/^[ \t]+|[ \t]+$/,"",v); b=length(v); s=v; sep=(lk=="surrogate-key"?"[ \t]+":"[, \t]+"); gsub(lk=="surrogate-key"?/^[ \t]+|[ \t]+$/:/^[, \t]+|[, \t]+$/,"",s); n=(s==""?0:split(s,a,sep)); m=0; for(i=1;i<=n;i++) if(length(a[i])>m) m=length(a[i]); tot_b+=b; tot_n+=n; if(m>tot_m) tot_m=m; print k, "bytes="b, "tags="n, "max_token="m}}} END{if(tot_n>0) print "TOTAL", "bytes="tot_b, "tags="tot_n, "max_token="tot_m}'`；判定：单行 `bytes` 逼近或超过 `16,384`（Fastly `16 KB` 上限）、`max_token > 1,024`（Fastly `1 KB` / Cloudflare `1,024 B` 单标签上限）或汇总 `tags > 32`（Cloudflare 单对象硬上限为 `1,000` 个）时，立即重构为粗粒度聚合标签（每对象 `≤ 8–12` 个），防止尾部标签被截断漏清及单 POP 内存膨胀。
- [ ] **3. 检查对外响应是否泄露内部 `Surrogate-Key` / `Cache-Tag` 头**：通过公网边缘域名探测：`curl -sS -D - -o /dev/null "https://<domain>/item/8821" | tr -d '\r' | grep -iE '^(surrogate-key|cache-tag|x-cache-tag):'`；判定：匿名公网响应中出现内部标签头时，立即在边缘出站阶段剥离该响应头，避免泄露内部数据主键与关联关系。
- [ ] **4. 审计自建 Varnish 的 Ban List 堆积与 Ban Lurker 健康度**：在 Varnish 节点执行 `varnishstat -1 -f 'MAIN.bans*' && varnishadm ban.list | head -n 20`（间隔数秒复采对比增量）；判定：活跃规则数 `MAIN.bans - MAIN.bans_completed` 持续增长（> `500`）、`MAIN.bans_req > 0`（或 `ban.list` 中大量未带 `C` 标记且含 `req.` 的条目），且 `MAIN.bans_lurker_tested` 两次采样无增长时，说明有脚本写入了含 `req.*` 的非 lurker-friendly ban 规则，立即改写为仅引用 `obj.*` 属性的表达式，避免拖慢缓存命中读路径。
- [ ] **5. 核对前端静态资产是否真正启用了内容哈希 + `immutable`**：分别检查入口 HTML 与其引用的 JS/CSS 响应头：`curl -sS -D - -o /dev/null "https://<domain>/" | tr -d '\r' | grep -iE '^(http/|cache-control:|cdn-cache-control:|etag:)'` 与 `curl -sS -D - -o /dev/null "https://<domain>/assets/app.<hash>.js" | tr -d '\r' | grep -iE '^(http/|cache-control:|etag:)'`；判定：出现以下任一反模式立即修复——1）无哈希的 `index.html` / `sw.js` 误带 `immutable` 或长 `max-age`（> `60 s`）；2）带内容哈希的 JS/CSS 缺少 `max-age=31536000, immutable`。
- [ ] **6. 检查对象存储与前端 CI/CD 是否存在误删旧版资产隐患**：审查前端构建部署流水线脚本及对象存储 Bucket 生命周期策略；判定：流水线包含 `aws s3 sync --delete` / `rclone sync` 等同步删除旧版哈希文件的命令，或旧版本资产保留时长不足 `7 天` 时，立即移除 `--delete` 并改用 Bucket 生命周期规则在 `≥ 7–30 天` 后自动清理旧版资产。
- [ ] **7. 核查发布期 404 白屏是否被边缘长负缓存锁死**：对刚发布的新资产 URL 探测状态码与 `Age`：`curl -sS --resolve "<domain>:443:<edge_ip>" -D - -o /dev/null "https://<domain>/assets/app.<new_hash>.js" | tr -d '\r' | grep -iE '^(http/|age:|cache-control:|cf-cache-status:|x-cache|cache-status:)'`；判定：对象存储已有文件但边缘仍持续返回 `404` 且 `Age > 0`，立即对该资产 URL 执行单条 Hard Purge，并将静态资源路径的 `404` 负缓存时长压至 `≤ 5–10 s` 且修正发布顺序为「先传新资产确认 200 再切 HTML」。
- [ ] **8. 审计 Purge 控制面调用频率与队列堆积**：查询过去 24 小时 CDN Purge API 调用日志，按调用方 Token、方式（URL / Tag / Prefix / All）与状态码（`200` / `429`）汇总；判定：出现任何 `429 Too Many Requests` 或单小时调用逼近配额（如 Fastly `100,000/h`）的 `50%` 时，在源站侧上线 `1–3 s` 滑动窗口去重与批量合并的 Purge Coalescer，并限制批处理任务速率。
- [ ] **9. 审计 `Purge All` 权限边界与误操作护栏**：列举所有持有 CDN API Token 的 CI/CD 流水线、CMS 后台与个人账号权限矩阵；判定：日常发布或运营 Token 持有 `Purge All` 权限时立即降权，仅保留按指定 Zone/Tag 执行 `Soft Purge` 的最小权限；`Purge All` 收归带双人审批的独立应急凭证。
- [ ] **10. 验证多商 CDN 环境下跨商 Purge 编排同步率**：对同时挂在多家 CDN 上的测试 URL 触发一次联动 Purge，随后分别固定各商边缘 IP 探测 `ETag` 与 `Age`；判定：任一供应商延迟显著落后（> `10 s`）或因标签语法差异（Fastly 空格分隔 `Surrogate-Key` vs Cloudflare 逗号分隔 `Cache-Tag`）导致静默失效时，立即在统一 Purge 编排器补齐格式适配器与失败重试告警。
- [ ] **11. 演练合规紧急下架（Hard Purge）的全球端到端 P99 生效时长**：在预发隔离路径写入含 `canary-v1` 内容的页面并预热至少 3 个跨洲 POP（如美西、欧洲、亚太），替换源站内容为 `canary-v2` 后执行单次 Hard Purge 并每秒跨洲拨测；判定：任一区域超过 SLA（如 `5 s`）仍读到 `canary-v1` 时，核查该区域是否存在未接入 Purge 广播的二级自建代理或客户端长 TTL。
- [ ] **12. 误发全站 `Purge All` 引发源站回源雪崩时的 3 分钟应急止血**：按顺序执行：1）立即冻结所有后续 Purge 任务与批处理内容同步作业，防止二次冷清；2）确认 L1+L2 Origin Shield 处于启用与健康状态以通过两级请求合并压住单热点并发（见 EDGE-07）；3）对可降级的高耗资源动态读路径，在边缘临时拉长 `TTL` 与 `stale-while-revalidate` 或切换为边缘静态兜底页，待源站 CPU/连接池回落至 `60%` 以下再逐步恢复正常缓存头。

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
