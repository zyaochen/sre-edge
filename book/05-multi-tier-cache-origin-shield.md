# EDGE-05｜缓存与源站防线｜多层 CDN 缓存与 Origin Shield：命中率退化放大、淘汰算法与源站保护护栏

> **一句话**：CDN 护源的生死线从来不是边缘命中率本身，而是「穿透率 `1 - CHR`」——当请求命中率从 `99%` 跌到 `90%`，源站看到的回源量放大的是整整 `10×`；要把百座边缘 POP 的回源扇出锁死在源站容量红线以内，需要靠 L1 内存/闪存分层、抗扫描准入算法、双区域 Origin Shield 汇聚以及切片对齐的 Range 缓存协同防线。
>
> 🎯 **这篇文档解决什么问题**：把多层 CDN 缓存落地中最常见的四类反直觉事故拆透并给出定量护栏：1）大盘边缘命中率从 `99%` 微降到 `95%`，研发觉得只差 4 个百分点，源站却瞬间 502——因为穿透回源已经放大了 `5×`，跌到 `80%` 更是放大 `20×`；2）边缘 POP 扩容翻倍，源站压力没减反增、NVMe 磁盘不到一年成批报废——因为边缘节点增多打散了单 POP 流量，而传统 1-Hit LRU 把 36.8% 的一次性长尾对象全部写进闪存，跑出 `4.95 DWPD` 把企业盘活活磨穿；3）上了单座 Origin Shield 后平时源站很清闲，某天 Shield 故障触发 Fail-Open 绕过，60 座 POP 同时直连源站打出 `60×` 回源风暴；4）100 MiB 短视频或安装包没配 Range 切片缓存，用户滑走前只看 3 MiB，边缘却次次回源拉满 100 MiB，造成 `33.33×` 带宽与出口费浪费。
>
> 使用方式：第 1 章讲穿透率非线性放大与 L1+L2（Origin Shield）串联公式；第 2 章拆解 Zipf 一次性对象污染、2-Hit/TinyLFU/S3-FIFO 准入与边缘 RAM/NVMe 寿命算术；第 3 章讲 Origin Shield 选址、单点绕过 60× 扇出与 `CDN-Cache-Control` 层次化 TTL 解耦；第 4 章讲大对象 Range 分片缓存对齐与持久化长尾缓存（Cache Reserve）；第 5 章复盘 Cloudflare 2022-10-25 Tiered Cache 公开事故、Wikimedia 公开运维架构分工及一则复合示意故障推演（图 9 同步对照 Meta 闪存缓存三代论文演进）；值班排障可直接翻到第 6 章 Runbook。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **命中率每跌几个百分点，源站承受的是乘数级回源冲击**：在 `500,000 QPS` 总流量下，边缘请求命中率（CHR）为 `99.0%` 时源站仅承受 `5,000.0 QPS`（`1.0×`）；CHR 跌到 `98.0%` 回源立刻翻倍至 `10,000.0 QPS`（`2.0×`），跌到 `95.0%` 放大 `5.0×`（`25,000.0 QPS`），跌到 `90.0%` 放大 `10.0×`（`50,000.0 QPS`），跌到 `80.0%` 放大 `20.0×`（`100,000.0 QPS`）；而在 L1（`85.0%`）后串联一层 L2 Origin Shield（`80.0%`），联合命中率跃升至 `97.0%`，回源从 `75,000.0 QPS` 直削 `80.0%` 至 `15,000.0 QPS`（见算例 1）[[4]](https://developers.cloudflare.com/cache/how-to/tiered-cache/) [[7]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html)。
- **一次性长尾对象既稀释命中率又磨穿边缘 NVMe，2-Hit 准入可一次双赢**：Zipf(`s=0.9`) 20 万对象、100 万次请求中，`36.8%` 的独立对象在窗口内仅访问一次（one-hit wonders）；相对见一次即写盘的 1-Hit LRU，改用 2-Hit 准入（如 NGINX `proxy_cache_min_uses 2` [[10]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)）或 TinyLFU / S3-FIFO [[17]](https://doi.org/10.1145/3600006.3613147) [[18]](https://doi.org/10.1145/3149371)，既把 CHR 从 `59.81%` 提升至 `63.13%`（`+3.33 pp`），又将写盘次数从 `401,945` 压低 `76.5%` 至 `94,462`（见算例 2）。
- **闪存寿命是边缘缓存的硬物理约束**：一台 `40 Gbps`（`5.0 GB/s`，日出向 `432.0 TB`）边缘节点配 `15.36 TB` 读密集型企业 NVMe（标称 1 DWPD / 5 年），RAM 承接 `65%` 热读（`3.25 GB/s`）、NVMe 承接 `35%`（`1.75 GB/s`）；若采用 1-Hit 随机写（主机日写 `34.56 TB`，即 `2.25` Host DWPD；乘以 FTL 写放大 `2.2` = `76.03 TB/天` NAND 写），NAND 等效日均全盘写入高达 `4.95 DWPD`，按 WAF=1.0 擦写预算折算寿命压缩至 `1.01 年`；叠加准入过滤与顺序聚合（如 RIPQ / Kangaroo / Baleen [[15]](https://www.usenix.org/conference/fast15/technical-sessions/presentation/tang) [[16]](https://www.usenix.org/conference/fast24/presentation/wong) [[19]](https://doi.org/10.1145/3477132.3483568)）后，主机日写降至 `12.10 TB`（`0.79` Host DWPD）、NAND 日写降至 `16.93 TB`（NAND 等效 `1.10 DWPD`），折算盘龄延回 `4.54 年`（见算例 4）。
- **Origin Shield 虽能把 60 座 POP 扇出压成 1 路，但也引入新的上层单点风险**：60 座边缘 POP 每秒 200 个热点到期时，单座 Shield 可把源站回源从 `12,000 QPS` 压至 `200 QPS`（`60.0×` 汇聚），双区域 Shield 压至 `400 QPS`（`30.0×`）；但若单座 Shield 故障且所有 L1 节点 Fail-Open 直连源站，回源会瞬间反扑 `60.0×`（见算例 3）。Cloudflare 2022 年 10 月 25 日 Tiered Cache 软件缺陷事故持续近 6 小时、峰值约 `5%` 请求返 HTTP 530，但直接命中本地 POP L1 缓存的请求完全不受影响 [[9]](https://blog.cloudflare.com/partial-cloudflare-outage-on-october-25-2022/)。
- **大文件 Range 请求不做切片缓存会产生 33 倍回源浪费**：对 `100 MiB` 大对象，若用户平均只看前 `3 MiB` 即滑走，整包缓存回源 `100.0 MiB`（`33.33×` 浪费）；启用 NGINX `slice 1m`（1 MiB 切片 [[11]](https://nginx.org/en/docs/http/ngx_http_slice_module.html)）把回源精准压至 `3.0 MiB`（`1.00×`），且每文件仅占 `100` 个缓存键、3 次子请求，避免 `256 KiB` 过细切片带来的 4 倍元数据膨胀（`400` 键、`12` 子请求，见算例 5）。

本篇在全书四个核心维度上的落点如下：在路由与收敛维度上，解释 Origin Shield 选址为何要靠近源站而非靠近用户以收敛跨洲扇出；在命中与护源维度上，建立 CHR/BHR 区分、L1+L2 联合命中率、抗扫描准入算法与 Range 切片对齐的完整定量底座；在端网与体验维度上，阐明 RFC 9213 `CDN-Cache-Control` 如何把浏览器端短缓存与边缘长缓存解耦；在经济与韧性维度上，核算边缘 NVMe 擦写寿命（DWPD）、Cache Reserve 长尾持久存储及 Shield 故障降级对成本与源站存活的约束。

![多层 CDN 缓存靠 L1 热内存、L2 护盾与持久化长尾三层护源](assets/05-multi-tier-cache-origin-shield/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 命中率降 5 点为何打挂源站、两级缓存怎么算联合命中 | 穿透率 `1-CHR` 放大、L1+L2 串联公式、CHR vs BHR | `curl -I`、CDN 分层命中报表 |
| 第 2 章 | 边缘扩容为何命中反降、SSD 为何一年磨穿 | Zipf 1-Hit 污染、TinyLFU/S3-FIFO/AdaptSize、RAM+NVMe DWPD | NGINX `proxy_cache_min_uses`、`smartctl` |
| 第 3 章 | Origin Shield 放哪、挂了怎么办、浏览器和 CDN TTL 怎么拆 | Shield 选址与双活、RFC 9213 `CDN-Cache-Control` | CloudFront Shield、Fastly Shielding |
| 第 4 章 | 短视频和安装包回源流量为何是出向的十几倍 | RFC 9110 Range GET、NGINX `slice 1m`、Cache Reserve | `curl -r`、NGINX `ngx_http_slice_module` |
| 第 5 章 | 真实上层缓存故障和开源超大 CDN 分层长什么样 | Cloudflare 2022 Tiered Cache、Wikimedia/Meta 实践与示意推演 | 官方复盘、ATS/Varnish 统计 |
| 第 6 章 | 值班排查回源突然翻倍、530 激增或磁盘 IO 打满怎么查 | 12 项量化检查清单、分层定界与安全降级动作 | `curl`、`smartctl`、`iostat`、缓存头诊断 |

---

## 第 1 章 · 命中率退化的非线性放大与多层串联算术

在边缘 SRE 的日常沟通里，最容易引发误判的指标是「边缘命中率」：业务方看到大盘 CHR 从 `99%` 降到 `95%` 往往觉得无伤大雅，却忘了源站容量是按穿透率 `1 - CHR` 而非命中率 `CHR` 来规划的。此外，请求命中率（CHR）与字节命中率（BHR）在对象体积差异悬殊的站点上经常严重背离。

### 1.1 CHR 与 BHR 的工程分岔：先看清谁在消耗源站

在衡量多层 HTTP 缓存（RFC 9111 [[1]](https://datatracker.ietf.org/doc/html/rfc9111)）效率时，两个指标必须分开看：

- **请求命中率（CHR, Cache/Request Hit Ratio）**：由边缘直接响应的请求数占总请求数的比例，决定源站承受的 QPS、连接数与 CPU 算力压力。
- **字节命中率（BHR, Byte Hit Ratio）**：由边缘直接响应的字节数占总出向字节数的比例，决定源站机房的出网带宽与云对象存储回源出口税（详见 EDGE-19）。

典型分岔出现在「图文混排」或「接口 + 大文件」同域名站点：假设 `95%` 的请求是 5 KiB 的热点 JSON/小图标（CHR 高达 `98%`），而 `5%` 的请求是 50 MiB 的冷门高清视频或模型分片（几乎全穿透），此时站点的 CHR 看起来高达 `93%`，BHR 却可能跌破 `10%`——源站 QPS 毫无压力，源站出口带宽与云出网账单却已彻底打穿。

### 1.2 算例 1：穿透率非线性放大曲线与 L1+L2 联合护源公式

设全站总请求为 $`Q_{\mathrm{total}} = 500{,}000\text{ QPS}`$，稳态基线请求命中率为 $`H_0 = 99.0\%`$，对应稳态源站回源为 $`Q_{\mathrm{origin,0}} = 500{,}000 \times 0.01 = 5{,}000.0\text{ QPS}`$。当边缘命中率退化至 $`H`$ 时，源站相对稳态的回源放大倍数为：

$$
\mathrm{Amp}(H) = \frac{1 - H}{1 - H_0}
$$

如果在边缘 L1 POP（命中率 $`h_1`$）之后再串联一层汇聚缓存 L2 Origin Shield（对穿过 L1 的未命中请求实现命中率 $`h_2`$），两级联合命中率与最终抵达源站的回源 QPS 满足串联穿透公式：

$$
H_{\mathrm{joint}} = 1 - (1 - h_1)(1 - h_2), \qquad Q_{\mathrm{origin}} = Q_{\mathrm{total}} \cdot (1 - h_1)(1 - h_2)
$$

按 `calc/05.py` 算例 1 计算单层退化曲线及 L1(`85.0%`) + L2(`80.0%`) 串联护源效果：

| 边缘 CHR ($`H`$) | 穿透率 ($`1 - H`$) | 单层直连源站回源 QPS | 相对 99% 基线放大倍数 | 叠加 80% 吸收的 L2 Shield 后回源 QPS |
|---:|---:|---:|---:|---:|
| 99.0% | 1.0% | 5,000.0 | 1.0× | 1,000.0 |
| 98.0% | 2.0% | 10,000.0 | 2.0× | 2,000.0 |
| 95.0% | 5.0% | 25,000.0 | 5.0× | 5,000.0 |
| 90.0% | 10.0% | 50,000.0 | 10.0× | 10,000.0 |
| 80.0% | 20.0% | 100,000.0 | 20.0× | 20,000.0 |

![命中率从 99% 跌到 80% 看似只降 19 点，源站回源已放大 20 倍](assets/05-multi-tier-cache-origin-shield/fig-02.svg)

图 2 清晰展示了为什么高命中率站点（CHR ≥ 98%）对回源波动极其脆弱：从 `99%` 跌到 `98%` 只是一个百分点的细微抖动，源站承载的 QPS 就翻了一倍；跌到 `90%` 就是 `10.0×` 冲击；跌到 `80%` 直接给出 `20.0×` 重击。对于平时按 `2×–3×` 峰值余量规划的源站，哪怕大盘 CHR 依然保持在看似光鲜的 `95%`，源站早已进入过载雪崩。

而在边缘 POP 数量从 20 座扩张到 200 座时，单 POP 分摊到的流量稀释了 10 倍，长尾对象在单个小 POP 内两次访问间隔容易超过淘汰周期，导致 L1 命中率自然跌落到 `80%–85%`。此时串联一层 Origin Shield 汇聚全部 POP 的未命中请求（Cloudflare 称为 Tiered Cache [[4]](https://developers.cloudflare.com/cache/how-to/tiered-cache/)，Fastly 称为 Shielding [[6]](https://www.fastly.com/documentation/guides/concepts/shielding/)，AWS 称为 Origin Shield [[7]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html)），把原本散落在 200 座 POP 里的零星访问重新汇聚成高密度工作集：即便 L1 只有 `85.0%`（穿透 `75,000.0 QPS`），只要 L2 对穿透流量实现 `80.0%` 命中，联合命中率便跃升至 `97.0%`，抵达源站的流量直接削减 `80.0%` 至 `15,000.0 QPS`。

![L1 与 L2 Origin Shield 串联把联合命中率从 85% 推升至 97%](assets/05-multi-tier-cache-origin-shield/fig-03.svg)

---

## 第 2 章 · 抗扫描准入算法与边缘 NVMe 寿命算术

在真实互联网 CDN 流量中，对象流行度高度倾斜（近似 Zipf 分布），同时夹杂着爬虫扫描、一次性分享链接和长尾历史图片。经典教材里的 LRU（最近最少使用）算法在边缘生产环境中表现糟糕，原因不仅是多核锁竞争，更在于它对「一生只访问一次」的对象毫无免疫力。

### 2.1 算例 2：Zipf 一次性对象污染与 2-Hit 准入的双重收益

Meta 在 SOSP 2013 对全球照片缓存系统的经典实证研究揭示了 CDN 流量「头部极热、尾部极长」的结构特征 [[20]](https://doi.org/10.1145/2517349.2522722)。按 `calc/05.py` 算例 2 构造一个标准解析 Zipf(`s = 0.9`) 工作负载：对象池 $`N = 200{,}000`$、观测窗口 $`W = 1{,}000{,}000`$ 次请求、单节点缓存槽位 $`C = 10{,}000`$（占全集 5%）。在窗口内按泊松到达模型精确计算：

- 全窗口被访问过的独立对象中，高达 `36.8%` 是只出现过 1 次的一次性长尾对象（one-hit wonders）。
- **1-Hit 无准入 LRU**：所有未命中对象见一次即强行插入缓存头部并写入磁盘，不仅产生 `401,945` 次磁盘写入，还会把有效热区槽位挤压至约 65%（`6,500` 槽），最终请求命中率被拉低到 `59.81%`。
- **2-Hit 准入过滤（例如 NGINX `proxy_cache_min_uses 2` [[10]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)）**：首次访问仅在极轻量的元数据表或布隆过滤器中登记、不写缓存体，第二次访问仍穿透回源并准入缓存，第三次起命中；热区 10,000 槽不再受一次性扫描驱逐，在 `calc/05.py` 解析模型中计入 2-Hit 相对 1-Hit 额外多付的一次冷准入未命中（`1.00 pp`）后，CHR 净升 `3.33` 个百分点至 `63.13%`，同时窗口独立对象写盘次数下界锐减至 `94,462` 次（直降 `76.5%`，不含非热区对象淘汰后的重复写入）。

![2-Hit 准入滤除 36.8% 一次性对象，写盘降 76.5% 且命中升 3.33 点](assets/05-multi-tier-cache-origin-shield/fig-04.svg)

学术界与工业界过去十年在「准入 + 淘汰」上形成了一条清晰的演进谱系，用来在极低内存元数据开销下取代传统 LRU：

![边缘缓存淘汰与准入算法在抗扫描、内存开销与多核扩展间权衡](assets/05-multi-tier-cache-origin-shield/fig-05.svg)

- **W-TinyLFU（ACM ToS 2017）**：用紧凑的 Count-Min Sketch 频率草图估算候选对象与即将被驱逐受害者的历史频次，只有频次更高的对象才获准进入主缓存，大幅降低扫描污染 [[18]](https://doi.org/10.1145/3149371)。
- **S3-FIFO（ACM SOSP 2023）**：用三条简单的先进先出队列（约 10% 容量的 Small 试用队列、90% 的 Main 主队列与 Ghost 幽灵队列）替代链表重排——一次性对象在 Small 队列尾直接被快速驱逐，热对象命中时仅原子递增 2-bit 访问计数器（上限 3）、无需加全局锁挪动链表指针，在大规模 Web 缓存轨迹上既抗扫描又具备极佳的多核可扩展性 [[17]](https://doi.org/10.1145/3600006.3613147)。
- **AdaptSize（USENIX NSDI 2017）与 Baleen（USENIX FAST 2024）**：CDN 对象体积横跨几百字节到几百 MiB，AdaptSize 通过动态调节体积准入概率阻止少数超大冷对象挤走成千上万个热点小对象，显著提升热对象内存缓存（HOC）的 OHR [[14]](https://www.usenix.org/conference/nsdi17/technical-sessions/presentation/berger)；Baleen 则针对闪存缓存引入基于访问片段（Episodes）的机器学习准入与预取，直接以磁盘写率与后端负载为约束优化目标 [[16]](https://www.usenix.org/conference/fast24/presentation/wong)。

### 2.2 算例 4：边缘 RAM + NVMe 分层带宽与 SSD 物理寿命（DWPD）预算

现代边缘缓存节点普遍采用「热内存（RAM）+ 大容量闪存（NVMe SSD）」两级存储（例如 Wikimedia 用前端 Varnish 管内存热区与合并请求，后端接 Apache Traffic Server 管磁盘存储 [[12]](https://docs.trafficserver.apache.org/en/latest/admin-guide/storage/index.en.html) [[13]](https://wikitech.wikimedia.org/wiki/CDN)）。但边缘运维很容易只盯住网卡打满 40 Gbps，忽略了闪存物理擦写寿命（DWPD, Drive Writes Per Day）才是更隐蔽的硬件天花板。

按 `calc/05.py` 算例 4 核算一台满载 `40 Gbps`（`5.0 GB/s`，每日总出向 `432.0 TB`）的边缘节点：
- 内存热区承接 `65%` 字节命中（`3.25 GB/s` 零磁盘读），NVMe 承接余下 `35%`（`1.75 GB/s` 读，对两块 PCIe Gen4 企业级 NVMe 十分轻松，盘阵总容量 `2 × 7.68 TB = 15.36 TB`，读密集型额定 `1.0 DWPD / 5 年`）。
- **1-Hit 无准入随机写**：假设占出向字节 `8%` 的未命中对象全部直接写盘，主机日写入达 `34.56 TB/天`（按 JEDEC JESD218B 主机写口径即 `2.25` Host DWPD）；叠加小对象随机写引发的 SSD FTL 内部垃圾回收写放大（WAF 取 `2.2`），实际 NAND 日写入高达 `76.03 TB/天`，等效 NAND 写入 `4.95 DWPD`——若按顺序参考基线（WAF = 1.0）对应的 `1.0 DWPD / 5 年` NAND 擦写预算折算，这批企业级 NVMe 仅 `1.01 年` 就会耗尽擦写周期成批报废。
- **2-Hit 准入 + 顺序分段聚合（RIPQ / Kangaroo 思路 [[15]](https://www.usenix.org/conference/fast15/technical-sessions/presentation/tang) [[19]](https://doi.org/10.1145/3477132.3483568)）**：准入过滤把主机写入压低至原来的 35%（`12.10 TB/天`，即 `0.79` Host DWPD），并在内存写缓冲聚合为大块顺序刷盘将 FTL 写放大压至 `1.4`，实际 NAND 日写入降至 `16.93 TB/天`（NAND 等效 `1.10 DWPD`），按同一 NAND 擦写预算折算盘龄延回 `4.54 年`，匹配服务器 4–5 年服役周期（注：企业盘标称 DWPD 按 JEDEC JESD218B 为主机写口径且已按标准随机负载内含参考 WAF，日常 SMART 主机写巡检见第 6 章 Runbook #6）。

![准入过滤加顺序聚合把边缘 NVMe 寿命从 1.01 年延至 4.54 年](assets/05-multi-tier-cache-origin-shield/fig-07.svg)

这也解释了为什么 Apache Traffic Server 支持直接操作裸块设备（Raw Disk，每卷至少 `128 MB`）并用环形日志顺序写入磁盘，同时在单盘彻底损坏时将其标为坏盘继续用剩余盘对外服务 [[12]](https://docs.trafficserver.apache.org/en/latest/admin-guide/storage/index.en.html)——目的正是压制随机小写入对闪存 FTL 的摧残。

---

## 第 3 章 · Origin Shield 选址、单点扇出风险与层级化 TTL 解耦

Origin Shield（或称 L2 汇聚缓存、Upper-Tier Cache）是全球边缘和中心源站之间的「防洪坝」，但这座大坝修在什么位置、大坝本身故障了怎么泄洪、以及各层缓存该设多长的 TTL，每一个决定都直接牵动源站存亡。

### 3.1 选址原则：靠近源站，而不是靠近用户

新手配置 Origin Shield 常犯的错误，是按用户分布把 Shield 设在用户最多的海外大区（例如源站在美东 `us-east-1`，却把 Shield 设在欧洲法兰克福）。AWS CloudFront Origin Shield 官方文档给出了明确选址原则：把 Origin Shield 放在距离中心源站延迟最低的区域 [[7]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html)。原因有三：

- **最大化全球收敛度**：如果全球 60 座 POP 统一汇聚到靠近源站的 1 座（或 2 座）Shield，任何热门对象在全球只向源站回源 1 次；如果按用户所在大洲拆成 6 座分散的 Shield，全球回源次数立刻放大 6 倍。
- **利用 CDN 私有高速骨干**：边缘 POP 到 Origin Shield 走的是 CDN 厂商优化过长连接与路由的高吞吐私有骨干网，而 Shield 到源站处于同地域低延迟段，既省掉了跨洲源站回源的 TCP 慢启动与丢包重传，又把源站回源连接池规模收束在极少数出口 IP 段上。
- **同云低出口费**：当源站位于某公有云区域时，把 Origin Shield 设在同一云区域（或配合带宽联盟/私有专线直连）还能显著降低云出口流量费（见 EDGE-19）。

### 3.2 算例 3：Origin Shield 故障绕过的 60 倍扇出风暴

Origin Shield 越有效，业务对它的隐性依赖就越深。按 `calc/05.py` 算例 3 建模：假设全球有 $`M = 60`$ 座边缘 POP，每秒有 `200` 个热门对象在各 POP 同时到达 TTL 过期需要回源刷新（即便单 POP 内部已经启用请求合并，每座 POP 仍需发出 1 次刷新请求）：

| Shield 拓扑形态 | 稳态源站回源 QPS | Shield 全量绕过（Fail-Open）峰值 QPS | 故障瞬时回源放大倍数 |
|---|---:|---:|---:|
| 无 Shield（60 POP 直连源站） | 12,000.0 | 12,000.0 | 1.0×（常态即承压） |
| 单座 Origin Shield 汇聚 | 200.0 | 12,000.0 | 60.0× |
| 双区域 Origin Shield 互备汇聚 | 400.0 | 12,000.0（全绕过）/ 瞬时单区切换可控 | 30.0×（单座故障由另一座承接） |

![单 Origin Shield 故障绕过可让 60 座 POP 向源站打出 60 倍扇出](assets/05-multi-tier-cache-origin-shield/fig-06.svg)

图 6 点出了一个极易踩中的架构盲区：许多团队上了单座 Origin Shield 后，看见源站日常只有 `200 QPS` 回源，顺手把源站实例缩容到只能扛 `1,500 QPS`。结果某天该 Shield 机房断电或升级报错，L1 POP 触发「Shield 不可用则 Fail-Open 直连源站」的容错路径，60 座 POP 在 1 秒内同时直扑源站打出 `12,000 QPS`（放大 `60.0×`），瞬间把缩容后的源站连环击穿。

破解这一风险需要三条硬约束：一是采用主备双区域 Shield（单座 Shield 故障优先切向第二座 Shield 而非全部直连源站），二是把源站针对回源路径的限流熔断与 `stale-if-error` 续命提前配好（见 EDGE-07），三是定期在容量评审中按「Shield 失效时的最大允许回源 QPS」而非稳态 200 QPS 留存源站弹性预案。

### 3.3 RFC 9213 `CDN-Cache-Control`：把浏览器 TTL 与边缘 TTL 彻底解耦

传统 `Cache-Control: public, max-age=3600` 的最大痛点，是它同时约束了用户浏览器与 CDN 边缘节点：设短了（例如 `60 s`）虽然用户能及时看到更新，却让 CDN 每分钟反复回源打穿源站；设长了（例如 `86400 s`）虽然护住了源站，一旦发错版本，哪怕把 CDN 全球 Purge 干净，已经缓存在用户浏览器里长达 24 小时的旧页面也根本撤不回来。

IETF 在 2022 年正式发布的 RFC 9213（Targeted HTTP Cache Control） 定义了标准响应头 `CDN-Cache-Control` 与面向特定 CDN 的命名约定（各厂商据此扩展专有细化头，如 `Cloudflare-CDN-Cache-Control`），让源站可以在同一份 HTTP 响应里给不同层级的缓存下发截然不同的生存期 [[3]](https://datatracker.ietf.org/doc/html/rfc9213)：

```http
Cache-Control: public, max-age=60
CDN-Cache-Control: public, max-age=86400, stale-while-revalidate=300, stale-if-error=86400
```

上面这两行响应头把职责拆得干干净净：浏览器最多缓存 60 秒（保证用户侧快速感知内容更新），CDN 边缘与 Origin Shield 则可安心缓存 24 小时（随时可通过 EDGE-08 的全局 Instant Purge 实现百毫秒至秒级主动失效），并在源站故障时最长续命 24 小时。

---

## 第 4 章 · 大对象 Range 切片对齐与持久化长尾缓存

静态小文件遵循「整包拉取、整包缓存」的简单规则，但一旦对象体积来到数十 MiB 乃至数 GiB（短视频、App 安装包、游戏补丁、AI 模型权重），整包缓存会引发灾难性的带宽放大与内存驱逐。

### 4.1 算例 5：Range GET 切片粒度（`slice`）的带宽与键数权衡

HTTP Range 请求（RFC 9110 §14 [[2]](https://datatracker.ietf.org/doc/html/rfc9110)）允许客户端只拉取大文件的一段字节区间（返回 `206 Partial Content`）。但在边缘代理侧，如果未开启分片切片缓存，第一次收到 `Range: bytes=0-1048575` 时，代理往往为了把完整对象放进缓存而向源站发起无 Range 的整包回源。AWS CloudFront 的 Range GET 文档还特别提示了两处容易静默退化成整包传输的坑：一是客户端请求的多个 Range 必须严格递增且不重叠，二是若源站对 Range 响应返回 `Transfer-Encoding: chunked`（缺少精确 `Content-Length`），边缘会退回向客户端发送整个对象 [[8]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RangeGETs.html)。

NGINX 从 1.9.8 起提供 `ngx_http_slice_module`，把大对象自动拆成固定大小（如 `slice 1m`）的对齐子请求，并将 `$slice_range` 写入 `proxy_cache_key` 实现按块独立缓存 [[11]](https://nginx.org/en/docs/http/ngx_http_slice_module.html)。但切片大小不能拍脑袋定：太粗会浪费回源字节，太细会撑爆缓存键元数据与回源子请求开销。按 `calc/05.py` 算例 5 核算一个 `100 MiB` 大视频对象、用户在短视频滑动或进度条试看中仅消费前 `3 MiB` 时的五种配置对比：

| 分片缓存配置 | 回源拉取字节 | 回源冗余倍数 | 消费 3 MiB 的子请求数 | 100 MiB 对象总缓存键数 | 工程权衡结论 |
|---|---:|---:|---:|---:|---|
| 整包缓存（无 Slice） | 100.0 MiB | 33.33× | 1 | 1 | 出口带宽与源站回源严重浪费 |
| `slice 8 MiB` | 8.0 MiB | 2.67× | 1 | 13 | 适合连续安装包下载，短视频偏粗 |
| `slice 2 MiB` | 4.0 MiB | 1.33× | 2 | 50 | 长视频与大型分发资产折中档 |
| `slice 1 MiB`（推荐） | 3.0 MiB | 1.00× | 3 | 100 | 短视频与常规大对象默认基线 |
| `slice 256 KiB` | 3.0 MiB | 1.00× | 12 | 400 | 元数据键与子请求数放大 4 倍 |

![100 MiB 对象前 3 MiB 预览下，slice 1 MiB 兼顾零回源浪费与低键数](assets/05-multi-tier-cache-origin-shield/fig-08.svg)

图 8 清晰划出了 `1 MiB–2 MiB` 的工程甜点区：相比整包缓存把 `33.33×` 的回源浪费一键清零，又比 `256 KiB` 省掉 75% 的缓存键内存索引与回源子请求握手。典型 NGINX 切片与 2-Hit 准入组合配置如下：

```nginx
proxy_cache_path /var/cache/nginx/media levels=1:2 keys_zone=media_zone:512m
                 max_size=200g inactive=24h use_temp_path=off;

location /media/ {
    slice                 1m;
    proxy_cache           media_zone;
    proxy_cache_key       "$scheme$proxy_host$uri$is_args$args$slice_range";
    proxy_cache_min_uses  2;
    proxy_set_header      Range $slice_range;
    proxy_cache_valid     200 206 12h;
    proxy_cache_use_stale error timeout updating http_500 http_502 http_503 http_504;
    proxy_pass            https://origin_shield_pool;
}
```

### 4.2 L3 持久化长尾缓存（Cache Reserve）与回源出口税重构

即便有了 L1 POP 和 L2 Origin Shield，长尾内容（例如历史商品高清图、几年前的播客音频、小众安装包）受限于 SSD 物理容量，几天没被访问依然会被淘汰；下一次再被访问时，又得穿越公有云出口回到中心对象存储付费拉取一遍。

为此，现代边缘平台在 L2 之后引入了「L3 持久化上层缓存」（典型代表为 Cloudflare Cache Reserve，底层建在零出口费对象存储 R2 之上 [[5]](https://developers.cloudflare.com/cache/advanced-configuration/cache-reserve/)）：把可缓存的静态长尾对象持久化锁在边缘侧云对象库中，免受本地 SSD 容量淘汰影响。当源站存放在高出口费公有云（如每 GB 出网 0.05–0.09 美元）且长尾静态资产重复拉取率较高时，L3 持久化缓存能把「按次反复支付云出口税」转变为「单次入库 + 极低静态存储费」，彻底改写多层缓存的 FinOps 账单（详细账单算术见 EDGE-19）。

---

## 第 5 章 · 典型故障与公开事故：上层缓存缺陷与超大规模分层实践

![Cloudflare 2022 Tiered Cache 故障与 Wikimedia 两级分工的实战启示](assets/05-multi-tier-cache-origin-shield/fig-09.svg)

### 5.1 【公开事故】Cloudflare 2022-10-25 Tiered Cache 软件缺陷引发近 6 小时 HTTP 530

- **时间与影响**：2022 年 10 月 25 日 `08:40 UTC` 起，Cloudflare 开始缓慢灰度一套包含缺陷的 CDN 组件升级；`14:22 UTC` 当变更推进至最大核心机房时，使用 Tiered Cache、Cloudflare Images 或 Bandwidth Alliance 的站点出现大量 HTTP 530 错误，峰值波及全网约 `5%` 请求，总计影响持续近 `6` 小时 [[9]](https://blog.cloudflare.com/partial-cloudflare-outage-on-october-25-2022/)。
- **恢复经过**：初期排查一度受同期内部 DNS 系统发布干扰，直到 `17:03 UTC` 在亚特兰大单个数据中心完成该 CDN 组件回滚并验证 530 错误立降后，启动加速全网回滚；`18:04 UTC` 全部上层节点（Upper Tiers）完成回滚且故障影响结束，全网回滚总计耗时 `87` 分钟于 `18:30 UTC` 全部完成 [[9]](https://blog.cloudflare.com/partial-cloudflare-outage-on-october-25-2022/)。
- **关键架构观察**：官方复盘明确记录了一个极具价值的细节——能够直接由本地边缘数据中心缓存（L1 Local Cache）命中的请求完全不受本次故障影响 [[9]](https://blog.cloudflare.com/partial-cloudflare-outage-on-october-25-2022/)。这从正面印证了多层缓存的故障隔离价值：L1 的高命中率不仅平时省回源，更在上层 L2 汇聚层受损时天然为绝大多数热门请求撑起一把保护伞。

### 5.2 公开运维架构实践：Wikimedia CDN 的 Varnish + Apache Traffic Server 两级分工

维基媒体基金会（Wikimedia Foundation）在公开的 Wikitech CDN 运维文档中完整披露了其全球多层缓存分工 [[13]](https://wikitech.wikimedia.org/wiki/CDN)：
- **前端层（Varnish）**：部署在每个边缘 POP 最外侧，专注高频热对象内存缓存与并发回源请求合并（Request Coalescing），直接吸收热点词条突发流量，不承担大容量冷盘 IO。
- **后端层（Apache Traffic Server, ATS）**：承接 Varnish 穿透后的大容量磁盘缓存（自 2020 年 4 月起 ATS 后端 TTL 上限封顶 `24 h`），ATS 未命中与 HTTP 304 续期请求才最终回源至 MediaWiki 应用集群 [[13]](https://wikitech.wikimedia.org/wiki/CDN)。
- **工程启示**：把「极速纯内存热区 + 并发合并」与「大容量持久盘存储」拆给两类最擅长的引擎，可以避免磁盘慢 IO 阻塞前端内存快路径，让两层各自按最优参数独立调优。

### 5.3 【示意】单 Origin Shield 绕过叠加 1-Hit 扫描导致源站打穿与盘阵磨损

以下为按机制构造的示意场景，数字为 `calc/05.py` 算例推演结果。

某全球媒体平台在 60 座边缘 POP 后挂载了单座 Origin Shield，平时热点每秒 200 次到期在 Shield 汇聚后源站仅承压 `200 QPS`，源站因此被缩容至 `2,500 QPS` 容量上限；同时边缘 POP 使用传统 1-Hit LRU 未开启准入过滤，单台 `40 Gbps` 节点配 `15.36 TB` 读密集型 NVMe：
- **慢杀伤（NVMe 提前报废）**：全网约 `36.8%` 一次性爬虫与长尾对象见一次即写盘，单节点主机日写达 `34.56 TB`、NAND 实际日写 `76.03 TB`（`4.95 DWPD`），服役刚满 12 个月（理论寿命 `1.01 年`），多座 POP 的 NVMe 集中触发介质磨损告警并陆续只读下线，造成边缘 CHR 从 `99.0%` 跌落至 `90.0%`（源站回源放大 `10.0×`）。
- **快雪崩（Shield 绕过 60× 扇出）**：在更换故障盘期间，单座 Origin Shield 因配置回滚短暂不可用，60 座 POP 触发 Fail-Open 绕过 Shield 直连源站，回源瞬间从 `200 QPS` 冲向 `12,000 QPS`（放大 `60.0×`），瞬间击穿仅有 `2,500 QPS` 余量的源站。
- **根治动作**：将单 Shield 改造为双区域互备 Shield 并在源站前补齐边缘回源限流与 `stale-if-error`；边缘缓存全量开启 2-Hit/S3-FIFO 准入与顺序写聚合，把 NVMe 擦写压回 `1.10 DWPD`（盘龄延回 `4.54 年`）；对 `100 MiB` 媒体文件统一启用 `slice 1m`，同时清零 `33.33×` 的 Range 整包回源浪费。

---

## 第 6 章 · Runbook：多层缓存退化、Origin Shield 故障与边缘盘寿命排障清单

- [ ] **1. 区分 CHR 与 BHR 双指标定界回源放大类型**：从边缘监控同时拉取过去 1 小时全站及 Top 10 域名的 `CHR`（请求命中率）与 `BHR`（字节命中率），计算穿透放大倍数 `(1 - CHR_now) / (1 - CHR_base)`；判定：CHR 跌破基线造成穿透放大 ≥ `2.0×`（例如 `99% → 98%`）查源站 QPS/CPU 瓶颈；CHR 稳定而 BHR 跌超 `10 pp` 优先查大文件 Range 切片失效或长尾冷体回源。
- [ ] **2. 分层剥离 L1 POP 与 L2 Origin Shield 命中归因**：对疑似回源飙升的路径直连测试两层缓存响应头：`curl -sSI "https://<domain>/<path>" | grep -iE '^(http/|age:|cache-control:|cdn-cache-control:|x-cache|cf-cache-status|x-served-by)'`；判定：L1 频繁 `MISS` 但 L2 `HIT` 说明边缘扩容碎片化或单 POP 容量不足；L1 与 L2 同时 `MISS` 说明存在不可缓存头（如 `Set-Cookie`/`Cache-Control: private`）或缓存键分裂（转查 EDGE-06）。
- [ ] **3. 核查 Origin Shield 活跃状态与双区兜底路径**：确认所有边缘 POP 当前指向的 Shield 节点健康状态及回源入口 IP 分布（统计源站接入日志中来自 Shield IP 段 vs 非 Shield 边缘 POP IP 段的占比）；判定：非 Shield 边缘 POP 直连源站占比超过 `5%`（触发 Fail-Open 绕过）且源站 QPS 逼近安全线 `80%` 时，立即切换至备用区域 Shield 并启用源站回源保护限流。
- [ ] **4. 审计 `CDN-Cache-Control` 与浏览器 `Cache-Control` 解耦状态**：抽检 HTML、静态资源与高频 API 的响应头是否按 RFC 9213 分离浏览器与 CDN 缓存期：`curl -sSI "https://<domain>/<path>" | grep -iE '^(cache-control|cdn-cache-control|surrogate-control):'`；判定：静态或半静态高 QPS 路径同时下发 `max-age <= 60` 且缺少 `CDN-Cache-Control` / `s-maxage` 时，补齐分层缓存头以消除每分钟同步回源。
- [ ] **5. 检查边缘缓存准入策略与一次性对象污染占比**：在自建边缘节点检查 NGINX `proxy_cache_min_uses`（默认 `1`）或 ATS/Varnish 准入策略，并统计访问日志中 1 小时内仅出现 1 次的 URL 占比；判定：一次性 URL 占比 > `30%` 且仍使用 `proxy_cache_min_uses 1` 或纯 LRU 时，将准入阈值调至 `2` 或启用 S3-FIFO / TinyLFU 准入策略。
- [ ] **6. 每日巡检边缘节点 NVMe SMART 擦写度与实际 DWPD**：在自建边缘节点采集闪存磨损与日写入量：`smartctl -A /dev/nvme0n1 | grep -iE 'Percentage Used|Data Units Written|Media and Data Integrity Errors'`，结合 24 小时增量换算实际 `DWPD = daily_written_tb / drive_tb`；判定：实测主机写对应 DWPD 持续 > `0.8 × 标称 DWPD` 或 `Percentage Used > 75%` 时，立即检查准入过滤与小文件写放大并排期换盘。
- [ ] **7. 监测边缘内存热区与磁盘读 IO 分层比例**：检查单节点 `iostat -x 1 5` 磁盘利用率、队列深度与缓存代理的 RAM 命中率（如 ATS 由 `proxy.process.cache.ram_cache.hits` 与 `proxy.process.cache.ram_cache.misses` 计算 RAM 查找命中率，或结合访问日志统计 RAM 字节命中率）；判定：RAM 命中率跌破 `50%` 或 NVMe `await > 10 ms`、`%util > 85%` 时，扩容热对象内存配比或引入 AdaptSize 类体积上限拒绝超大冷对象挤占 RAM。
- [ ] **8. 验证大对象 Range 请求切片对齐与 `Transfer-Encoding` 合规性**：对 > `10 MiB` 的媒体/安装包发分段 GET 请求检验：`curl -sS -D - -o /dev/null -r 0-1048575 "https://<domain>/<big_file>" | grep -iE '^(http/|content-range:|content-length:|transfer-encoding:|x-cache)'`；判定：返回 `200 OK` 整包而非 `206 Partial Content`，或源站返回 `Transfer-Encoding: chunked` 导致边缘无法切片时，立即核查源站 `Content-Length` 与边缘 `slice 1m` / `$slice_range` 键配置。
- [ ] **9. 排查意外破坏可缓存性的源站响应头泄漏**：对回源日志中 `MISS`/`BYPASS` 占比最高的 Top 20 静态 URI 检查源站原始响应头；判定：静态资源响应中混入 `Set-Cookie`、`Cache-Control: no-store/private` 或 `Vary: *` 时，在源站清除或在边缘规则显式剥离（安全前提下仅限公共静态资产，防止私有响应误缓存，见 EDGE-06）。
- [ ] **10. 校验 Origin Shield 与源站之间的连接复用与超时梯度**：核对三层超时配置（L1→L2 超时 > L2→Origin 超时），并检查源站对 Shield IP 段的白名单放行与连接池上限；判定：L1 到 L2 超时小于 L2 到源站超时（引发 L1 提前断连重试导致重复回源）或源站防火墙误限速 Shield 单一出口 IP 时，立即拉齐超时梯度并放宽 Shield 出口白名单。
- [ ] **11. 评估长尾冷资产接入持久化 L3 缓存的盈亏平衡**：统计 30 天内从源站云对象存储重复回源 ≥ `2` 次且体积 > `1 MiB` 的冷尾静态资产总回源流量与月出口账单；判定：单月冷尾重复回源出口费超过 L3 持久化存储月费（如 Cache Reserve / R2）`2×` 以上时，开启持久化上层缓存封堵重复出口税。
- [ ] **12. 定期演练 Origin Shield 降级切换与本地 L1 兜底验证**：每季度在非高峰窗模拟单座 Shield 下线，观测 L1 是否按预期优先切往备用 Shield（而非全量 Fail-Open 直连源站），并核验本地 L1 已缓存热门对象在 Shield 异常期间保持 `200 HIT`；判定：切换期间源站回源 QPS 增幅超过安全红线 `80%` 或热点 L1 命中请求出现 5xx 时，立即修正降级路由与 `stale-if-error` 策略。

---

## 延伸阅读

- [EDGE-03｜全球接入与路由｜多 CDN 融合与实时切换：健康探测防震荡、权重收敛闭环与单商退化逃逸](./03-multi-cdn-orchestration.md) — 多商切换冷缓存回源浪涌与温热双活护源算术。
- [EDGE-06｜缓存与源站防线｜缓存键设计与缓存投毒防线：查询参数爆炸、Vary 碎片化与 Web Cache Deception](./06-cache-key-vary-poisoning.md) — 缓存键基数膨胀、`Vary` 污染与私有响应误缓存防线。
- [EDGE-07｜缓存与源站防线｜请求合并与回源惊群治理：Collapsed Forwarding、stale-while-revalidate 与热点失效防雪崩](./07-request-coalescing-thundering-herd.md) — 同 POP 与 Shield 侧并发回源合并及异步刷新机制。
- [EDGE-08｜缓存与源站防线｜全局瞬时失效与版本化缓存：Purge 广播一致性、Surrogate-Key 级联与不可变资产策略](./08-global-purge-cache-invalidation.md) — 配合长 `CDN-Cache-Control` TTL 的百毫秒级精准失效体系。
- [EDGE-19｜边缘可观测与经济性｜CDN 95 计费与出口税 FinOps：5 分钟峰值算术、跨云回源税、热冷分层与多商成本调度](./19-cdn-95th-billing-egress-finops.md) — BHR 下跌触发的云出口税叠加与 L3 持久化账单模型。
- [SRE-Data · 内存缓存高可用：Redis 异常与缓存雪崩](https://zyaochen.github.io/sre-data/14-redis-cache-anomalies/) — 中心机房数据层内存缓存的击穿、穿透与淘汰边界。

---

## 参考文献

[1] R. Fielding, M. Nottingham, J. Reschke. RFC 9111: HTTP Caching, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9111](https://datatracker.ietf.org/doc/html/rfc9111)

[2] R. Fielding, M. Nottingham, J. Reschke. RFC 9110: HTTP Semantics, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

[3] S. Ludin, M. Nottingham, Y. Wu. RFC 9213: Targeted HTTP Cache Control, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9213](https://datatracker.ietf.org/doc/html/rfc9213)

[4] Cloudflare. Tiered Cache — Cloudflare Cache (CDN) Documentation (2026) [https://developers.cloudflare.com/cache/how-to/tiered-cache/](https://developers.cloudflare.com/cache/how-to/tiered-cache/)

[5] Cloudflare. Cache Reserve — Cloudflare Cache (CDN) Documentation (2026) [https://developers.cloudflare.com/cache/advanced-configuration/cache-reserve/](https://developers.cloudflare.com/cache/advanced-configuration/cache-reserve/)

[6] Fastly. Shielding — Fastly Documentation (2026) [https://www.fastly.com/documentation/guides/concepts/shielding/](https://www.fastly.com/documentation/guides/concepts/shielding/)

[7] Amazon Web Services. Use Amazon CloudFront Origin Shield — Amazon CloudFront Developer Guide (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html)

[8] Amazon Web Services. How CloudFront processes partial requests for an object (range GETs) (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RangeGETs.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RangeGETs.html)

[9] Cloudflare. Partial Cloudflare outage on October 25, 2022 (2022) [https://blog.cloudflare.com/partial-cloudflare-outage-on-october-25-2022/](https://blog.cloudflare.com/partial-cloudflare-outage-on-october-25-2022/)

[10] NGINX. Module ngx_http_proxy_module Documentation (2026) [https://nginx.org/en/docs/http/ngx_http_proxy_module.html](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)

[11] NGINX. Module ngx_http_slice_module Documentation (2026) [https://nginx.org/en/docs/http/ngx_http_slice_module.html](https://nginx.org/en/docs/http/ngx_http_slice_module.html)

[12] Apache Software Foundation. Cache Storage — Apache Traffic Server Documentation (2026) [https://docs.trafficserver.apache.org/en/latest/admin-guide/storage/index.en.html](https://docs.trafficserver.apache.org/en/latest/admin-guide/storage/index.en.html)

[13] Wikimedia Foundation. CDN — Wikitech Documentation (2026) [https://wikitech.wikimedia.org/wiki/CDN](https://wikitech.wikimedia.org/wiki/CDN)

[14] Daniel S. Berger, Ramesh K. Sitaraman, Mor Harchol-Balter. AdaptSize: Orchestrating the Hot Object Memory Cache in a Content Delivery Network, USENIX NSDI (2017) [https://www.usenix.org/conference/nsdi17/technical-sessions/presentation/berger](https://www.usenix.org/conference/nsdi17/technical-sessions/presentation/berger)

[15] Linpeng Tang, Qi Huang, Wyatt Lloyd, Sanjeev Kumar, Kai Li. RIPQ: Advanced Photo Caching on Flash for Facebook, USENIX FAST (2015) [https://www.usenix.org/conference/fast15/technical-sessions/presentation/tang](https://www.usenix.org/conference/fast15/technical-sessions/presentation/tang)

[16] Daniel Lin-Kit Wong, Hao Wu, Carson Molder, Sathya Gunasekar, Jimmy Lu, Snehal Khandkar, Abhinav Sharma, Daniel S. Berger, Nathan Beckmann, Gregory R. Ganger. Baleen: ML Admission & Prefetching for Flash Caches, USENIX FAST (2024) [https://www.usenix.org/conference/fast24/presentation/wong](https://www.usenix.org/conference/fast24/presentation/wong)

[17] Juncheng Yang, Yazhuo Zhang, Ziyue Qiu, Yao Yue, Rashmi Vinayak. FIFO queues are all you need for cache eviction, ACM SOSP (2023) [https://doi.org/10.1145/3600006.3613147](https://doi.org/10.1145/3600006.3613147)

[18] Gil Einziger, Roy Friedman, Ben Manes. TinyLFU: A Highly Efficient Cache Admission Policy, ACM Transactions on Storage (2017) [https://doi.org/10.1145/3149371](https://doi.org/10.1145/3149371)

[19] Sara McAllister, Benjamin Berg, Julian Tutuncu-Macias, Juncheng Yang, Sathya Gunasekar, Jimmy Lu, Daniel S. Berger, Nathan Beckmann, Gregory R. Ganger. Kangaroo: Caching Billions of Tiny Objects on Flash, ACM SOSP (2021) [https://doi.org/10.1145/3477132.3483568](https://doi.org/10.1145/3477132.3483568)

[20] Qi Huang, Ken Birman, Robbert van Renesse, Wyatt Lloyd, Sanjeev Kumar, Harry C. Li. An analysis of Facebook photo caching, ACM SOSP (2013) [https://doi.org/10.1145/2517349.2522722](https://doi.org/10.1145/2517349.2522722)

---

上一篇：[EDGE-04｜全球接入与路由｜边缘 TLS 卸载与 QUIC/HTTP/3：会话票据轮换、0-RTT 重放护栏与弱网传输退化](./04-edge-tls-quic-http3.md) · [目录](./README.md) · 下一篇：[EDGE-06｜缓存与源站防线｜缓存键设计与缓存投毒防线：查询参数爆炸、Vary 碎片化与 Web Cache Deception](./06-cache-key-vary-poisoning.md)
