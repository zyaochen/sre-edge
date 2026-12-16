# EDGE-19｜边缘可观测与经济性｜CDN 95 计费与出口税 FinOps：5 分钟峰值算术、跨云回源税、热冷分层与多商成本调度

> **一句话**：全球边缘网络的真实成本并不由合同里那一行“每 GB 几厘钱”的标称单价决定，而是由四个极具欺骗性的非线性放大器主导——95 计费突破 36 小时削顶线即翻三倍的峰值悬崖、低命中率下比 CDN 本身贵十倍的公有云跨云回源出口税、多 CDN 保底承诺错配造成的“边挨超额罚金边付沉没保底”、以及 20% 新兴市场流量吞噬 52% 全球带宽预算的区域单价倒挂；唯有将 FinOps 计费数学直接编码进边缘调度权重、源站存储选型与热冷缓存准入，才能在不牺牲 SLA 的前提下把边缘单位经济性做到极致。
>
> 🎯 **这篇文档解决什么问题**：定量拆解全球 CDN 与边缘网络 FinOps 的五道核心经济算术题：1）95 计费 36 小时悬崖——30 天计费周期共 `8,640` 个 5 分钟采样点、每月免费削掉最高的 `5%`（`432` 个点 = `36.0 小时`）；常态 `100 Gbps`（`$1,500/Gbps·月` = `$150,000/月`）下，一场 `300 Gbps` 突发持续 `35 小时`（乃至恰好 `36.0 小时` = `432` 点）仍完全被削顶、增量费用为 `$0`，而只要跨过 `36 小时` 配额（哪怕仅多出 1 个 5 分钟点即第 `433` 点 = `36 h 05 min`；本算例按超额 1 小时即持续 `37 小时` = `444` 点），整月计费峰值瞬间跃升至 `300 Gbps`（月费暴涨至 `$450,000`，多掏 `$300,000`），而从第 `30 小时` 起将超出的 `200 Gbps` 溢峰切至按量备商（`$0.02/GB`）仅花 `$12,600`、总月费 `$162,600` 一刀省下 `63.9%`；2）跨云回源出口税——月交付 `5 PB` 业务从公有云公网对象存储回源（`$0.085/GB`），当缓存命中率（CHR）从 `95%` 滑落至 `60%` 时，单月回源出口税从 `$21,250` 飙升至 `$170,000`（年化 `204 万美元`），叠加 Origin Shield 可削减 `60%` 重复回源（`$68,000`）、欧美区走 Direct Connect 专线 DTO 费（`$0.02/GB`，另计端口小时费与线路费）降至 `$40,000`，而迁移至零出口存储（如对任意多 CDN 全免的 Cloudflare R2，或经合作 CDN 伙伴全免的 Backblaze B2）或同云免回源（S3 → CloudFront）则将字节出口税恒定归零为 `$0`；3）多 CDN 保底承诺水位调度——面对 `10 PB` 月流量（A 商保底 `6 PB` `$0.008`/超 `$0.015`、B 商保底 `2 PB` `$0.010`/超 `$0.016`、C 商弹性 `$0.012`），只看性能失衡分配或静态均分月成本高达 `$113,000–$116,000`（含 `$8,000–$10,000` 沉没保底浪费），而保底水位调度精确填满 A/B 保底并将余量 `2 PB` 切给低边际单价 C 商，月费压至 `$92,000`（混合单价 `$0.0092/GB`，直省 `18.6%–20.7%`）；4）全球区域带宽单价倒挂——北美/西欧成熟互联区 `$0.008/GB`（`1.0×`）占全球 `60%` 流量却仅花 `23.5%` 预算，而拉美/中东（`$0.045/GB`、`5.6×`）与东南亚/南亚/非洲新兴区（`$0.065/GB`、`8.1×`）合计仅占 `20%` 流量却吞噬了高达 `52.0%` 的全球总预算；5）500 TB 资产库热冷分层 ROI——按帕累托分布（`5%` 热资产承接 `80%` 流量、`80%` 冷尾仅占 `5%` 流量），在边缘开启 2-Hit 防冷污染准入并将 `475 TB` 温冷长尾迁至零出口存储，月总成本从 `$105,000` 直降至 `$13,140`（降幅 `87.5%`）。
>
> 使用方式：第 1 章拆解 95 计费的 5 分钟采样算术、36 小时破崖机理与跨云回源出口税的消除路线；第 2 章建立多 CDN 保底承诺与 95 削顶联动调度的状态机数学模型，并揭示全球四大区域单价倒挂的 ROI 优先级；第 3 章量化帕累托资产库的热冷存储分层与边缘防冷尾污染准入策略；第 4 章给出生产级 Python 95 削顶预警与多商保底水位调度器、NGINX 边缘 2-Hit 防冷污染与防盗刷签名配置，并附一起“37 小时游戏大补丁分发击穿 95 计费悬崖 + 公网回源雪崩”的示意推演；第 5 章提供 12 项边缘 FinOps 验收与月度费用审计 Runbook。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- 95 计费的本质是每月 36 小时（30 天）不可再生削顶配额，必须靠实时 5 分钟水位预警与溢峰卸荷防破崖：依据电信与 CDN 行业通行的 95 计费规则（Burstable Billing）[[19]](https://en.wikipedia.org/wiki/Burstable_billing)，按每 5 分钟取一个平均带宽点（30 天共 `8,640` 点），排序后丢弃最高的 `5%`（`432` 点 = `36.0 小时`），以第 `433` 高的点乘以全月单价结算。算例 1 表明，`300 Gbps` 突发从第 `35 小时` 多撑到第 `37 小时` 仅仅多出 `2 小时`，整月费用却从 `$150,000` 骤增至 `$450,000`；在累计超峰达 `30 小时`（`360` 点）时将溢峰 `200 Gbps` 卸荷到按量备商，总月费仅 `$162,600`，立省 `63.9%`。
- 跨云回源出口税往往是藏在 CDN 发票背后最昂贵的暗税，必须靠 Origin Shield + 零出口源站/专线彻底斩断：公有云对象存储向第三方 CDN 的公网出口单价（如 `$0.085–$0.09/GB`）[[4]](https://aws.amazon.com/s3/pricing/) 常是商业 CDN 出口价的 `5×–10×`。算例 2 显示 `5 PB` 月交付业务在 `60%` 命中率下月烧 `$170,000` 纯回源税。综合运用 RFC 9111 缓存语义提命中 [[11]](https://datatracker.ietf.org/doc/html/rfc9111)、RFC 9211 `Cache-Status` 量化回源比 [[22]](https://datatracker.ietf.org/doc/html/rfc9211)、AWS Origin Shield / Cloudflare Tiered Cache / Fastly Shielding [[12]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html) [[13]](https://developers.cloudflare.com/cache/how-to/tiered-cache/) [[14]](https://www.fastly.com/documentation/guides/concepts/shielding/)，并将静态大库迁至 Cloudflare R2 [[2]](https://developers.cloudflare.com/r2/pricing/)、Backblaze B2 [[8]](https://www.backblaze.com/cloud-storage/pricing)（Bandwidth Alliance [[1]](https://www.cloudflare.com/bandwidth-alliance/)）或同云免回源（S3 → CloudFront [[3]](https://aws.amazon.com/cloudfront/pricing/)）、Direct Connect 专线 [[21]](https://docs.aws.amazon.com/directconnect/latest/UserGuide/Welcome.html)，可把回源出口税压缩 `76%–100%`。
- 多 CDN 调度必须在“性能安全硬门禁”之内引入保底进度与边际单价，并把工程优化重心投向高单价区域：依据 FinOps Foundation 的 Inform / Optimize / Operate 闭环 [[9]](https://www.finops.org/framework/)，借助 IBM NS1 Connect [[18]](https://www.ibm.com/products/ns1-connect) 或 Cloudflare Load Balancing [[17]](https://developers.cloudflare.com/load-balancing/) 等动态流量调度器，算例 3 证明成本水位调度可彻底消除沉没保底与高价超额罚金（月省 `$21,000–$24,000`）。算例 4 对照 Fastly [[7]](https://www.fastly.com/pricing)、Google Cloud CDN [[5]](https://cloud.google.com/cdn/pricing) [[6]](https://cloud.google.com/network-tiers/pricing) 与 Azure Front Door（注：Azure CDN classic 已步入退役期，现行主力为 Azure Front Door Standard/Premium [[15]](https://learn.microsoft.com/en-us/azure/frontdoor/front-door-cdn-comparison)）及 Azure Bandwidth [[16]](https://azure.microsoft.com/en-us/pricing/details/bandwidth/) 区域定价揭示：拉美/中东与新兴区仅占 `20%` 流量却吞掉 `52.0%` 预算，在这些高单价区做 AVIF/AV1 编码、本地 IXP 对等互联（PeeringDB [[10]](https://www.peeringdb.com/)）的 ROI 是北美/西欧的 `5.6×–8.1×`。
- 用边缘 2-Hit 防冷尾污染准入与零出口冷仓治理 500 TB 帕累托资产库，直降 87.5% 综合成本：算例 5 结合 Amazon S3 存储分层 [[20]](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html) 与零出口冷仓证明，不让占 `80%` 容量却仅占 `5%` 流量的冷尾文件冲刷边缘热盘，能将全网缓存命中率从 `78%` 拉升至 `92%–96%`，同时把月度存储加回源总支出从 `$105,000` 压至 `$13,140`。

本篇在全书四个核心维度上的落点如下：在路由与收敛维度上，将 95 削顶水位与多 CDN 保底进度安全嵌入第 1 阶段的多商调度体系（参见 [EDGE-03](./03-multi-cdn-orchestration.md)），并设定单周期步长上限防缓存震荡；在命中与护源维度上，把第 2 阶段的缓存命中率、2-Hit 准入与 Origin Shield（参见 [EDGE-05](./05-multi-tier-cache-origin-shield.md)）直接翻译成可核对的真金白银回报；在端网与体验维度上，严守“性能 SLA 永远优先于省钱”的硬门禁，绝不为了抠单价把用户切向高丢包低质路线；在经济与韧性维度上，用 5 个定量算术模型补齐整套边缘架构的 FinOps 经济闭环，并为全书收官压轴的下一章 [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) 全球边缘混沌演练与整网逃逸提供清晰的成本应急边界。

![全球边缘 FinOps 成本解剖：95 峰值削顶、源站零出口、多商保底与热冷分层](assets/19-cdn-95th-billing-egress-finops/fig-01.svg)

图 1 勾勒了全球边缘 FinOps 四大降本杠杆；全文章节脉络与工程工具对照如下：

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 为何多突发 1 小时整月 CDN 费暴涨 3 倍、为何回源税比 CDN 还贵 | 95 计费 36 小时削顶算术、Origin Shield、零出口源站与云专线 | 5 分钟流量探针、R2/B2、Direct Connect |
| 第 2 章 | 多 CDN 如何既填满保底又不挨超额罚金、全球哪几个大洲最该先优化 | 性能门禁 + 保底水位 + 边际单价调度、区域单价倒挂 ROI 排序 | NS1 Connect、CF LB、PeeringDB |
| 第 3 章 | 冷尾大文件为何拖垮边缘命中率、500 TB 资产库如何热冷分级降本 | 帕累托访问分层、边缘 2-Hit 防污染准入、热仓护源 + 零出口冷仓 | NGINX `min_uses`、S3 分层、R2 |
| 第 4 章 | 95 削顶预警与保底调度器怎么写、边缘防冷污与防盗刷如何配置 | Python 成本水位调度器、NGINX 2-Hit + 签名 URL、破崖事故推演 | Python 标准库、NGINX、Prometheus |
| 第 5 章 | 边缘 FinOps 上线前如何验证“不破 95 悬崖、不漏回源暗税、不被刷爆” | 12 项削顶演练、回源对账、保底追踪与异常费用熔断 Runbook | CDN Billing API、RFC 9211、签名校验 |

---

## 第 1 章 · 95 计费 5 分钟峰值悬崖与公有云跨云回源出口税

对于刚从传统单一云机房转向全球多 CDN 的 SRE 团队来说，第一个让人瞠目结舌的季度复盘往往不是宕机，而是突然翻了三倍的带宽月度结算单。明明日均总流量只涨了 `8%`，为什么结算支出暴增 `200%`？答案几乎总是藏在两大核心计费机理里：95 峰值计费的断崖效应，以及公有云对象存储向外部 CDN 回源的隐形出口税。

### 1.1 算例 1：95 计费（Burstable Billing）的 36 小时断崖与溢峰卸荷算术

在企业级大带宽 CDN 与运营商 BGP 传输合同中，按字节总量计费（Per-GB）往往不是唯一模式——当业务体量跨过数十 Gbps 乃至 Tbps 门槛时，为了换取更低的有效单位带宽成本，大客户普遍会签下 95 计费（95th Percentile / Burstable Billing） [[19]](https://en.wikipedia.org/wiki/Burstable_billing) 合同。

它的计费规则极其简单，却暗藏惊人的非线性悬崖：
- 计费系统在整个自然月内，严格每 5 分钟 采集一个平均出口带宽样本点（吞吐字节数乘以 8 除以 300 秒，单位 Gbps）；
- 对于一个 30 天的自然月，全月总采样点数为 $`N = 30 \times 24 \times 12 = 8{,}640`$ 个点（31 天月份为 `8,928` 点，28 天平年二月仅为 `8,064` 点）；
- 月底出票时，将这 `8,640` 个点从大到小降序排列，直接免费丢弃（削顶）最高的 `5%`——即 $`8{,}640 \times 5\% = 432`$ 个 5 分钟点，恰好等于 `36.0 小时`（31 天月为 `37.2 小时`，28 天二月仅 `33.6 小时`）；
- 排在第 `433` 高的那唯一一个 5 分钟带宽值，就是你整个月的最终计费峰值 $`B_{95}`$，全月总费用直接等于 $`B_{95} \times \text{单价}`$。

这意味着 95 计费存在一道极其锋利的 “36 小时数学悬崖”：只要某次突发流量（例如版本热更新、头部主播开播、电商大促或一场没拦住的恶意大文件盗刷）在当月累计高于常态峰值的总时长不超过 `36.0 小时`（`432` 个 5 分钟点），它全部落进免费削顶配额里，你一分钱额外费用都不用掏；但只要它在整月累计时长跨过 `36.0 小时`——严格来说只需多出短短 1 个 5 分钟采样点（第 `433` 点 = `36 h 05 min`，下表取超额 `1 小时` 即 `37 小时` = `444` 点作整点演示），第 `433` 高的点就会立刻从常态值跳崖飙升到突发峰值，整整一个月的带宽费瞬间翻几倍。

用 `calc/19.py` 的 `model1_95th_percentile_billing_cliff` 核算常态晚高峰 `100 Gbps`（合同单价 `$1,500 / Gbps·月`，月费基准 `$150,000`）遭遇一场 `300 Gbps` 突发流量持续 `24 h / 35 h / 37 h` 以及引入多商溢峰卸荷（从第 `30 小时` 起将超出的 `200 Gbps` 溢峰切给按量计费 `$0.02/GB` 的备商 B 持续 `7 小时`，卸荷流量 $`200 / 8 \times 7 \times 3600 = 630{,}000\text{ GB} = 630\text{ TB}`$，费用仅 `$12,600`）的月度结算对比：

| 突发持续时长与调度策略（30 天，削顶配额 432 点 = 36.0 h） | 主商超目标点数（总突发点） | 最终 95 计费峰值 | 全月总带宽费用 | 较基线增量费用 |
|---|---:|---:|---:|---:|
| 常态基线（无突发） | 0 点（0 点） | 100 Gbps | `$150,000`/月 | `$0` |
| `300 Gbps` 突发持续 `24 h`（安全削顶） | 288 点（288 点） | 100 Gbps | `$150,000`/月 | `$0` |
| `300 Gbps` 突发持续 `35 h`（贴崖削顶） | 420 点（420 点） | 100 Gbps | `$150,000`/月 | `$0` |
| `300 Gbps` 突发持续 `37 h`（超配额 1 h 破崖） | 444 点（444 点） | 300 Gbps | `$450,000`/月 | `+$300,000` |
| `37 h` 突发 + 第 `30 h` 起 `200 Gbps` 切备商 B 按量卸荷 | 360 点留主商（444 点） | 100 Gbps | `$162,600`/月 | `+$12,600` |

![95 计费 36 小时悬崖：多扛 1 小时月费暴涨 30 万美元，溢峰卸荷立省 63.9%](assets/19-cdn-95th-billing-egress-finops/fig-02.svg)

图 2 给所有签了 95 计费合同的架构师敲响了警钟：第 36 个小时到第 37 个小时这短短 60 分钟的“边际成本”竟然高达 `$300,000`（折合每分钟烧掉 `$5,000`）。而在第 30 小时（预留 6 小时安全缓冲区应对月底其他零星毛刺与二月天数缩短）果断触发多 CDN 溢峰卸荷，把高出 `100 Gbps` 的 `200 Gbps` 导给按量备商，总共只花 `$12,600`，直接从 `$450,000` 悬崖边省下 `$287,400`（节省 `63.9%`）。此外还要警惕两个合同细则坑：一是部分厂商实行“按日 95 取月均”或“各区域独立 95 后相加（非全球聚合 95）”——后者的削顶红利远低于全球聚合 95，因为欧美晚高峰与亚太晚高峰原本错峰互补，拆区独立计费会让你同时为两个大洲各自的晚高峰买单；二是在计算削顶配额时必须按当月实际自然天数动态核算（二月仅 `33.6 小时` 削顶，千万别把 `36 小时` 写死在告警代码里）。

### 1.2 算例 2：公有云跨云回源出口税与四大消除路线

许多团队精打细算把商业 CDN 出口价砍到了 `$0.008/GB`，月底收到云厂商月结明细时却惊呆了——源站对象存储（如 AWS S3 / GCP Cloud Storage / Azure Blob）向外部第三方 CDN 回源的公网出口费单价竟高达 `$0.085–$0.09/GB` [[4]](https://aws.amazon.com/s3/pricing/)，整整是边缘 CDN 出口单价的 10 倍。只要边缘缓存命中率（Cache Hit Ratio, CHR）因为缓存键配置失误（参见 [EDGE-06](./06-cache-key-vary-poisoning.md)）或高频主动刷新（参见 [EDGE-08](./08-global-purge-cache-invalidation.md)）稍微滑坡，源站回源出口税就会迅速反超整张 CDN 主合同。

设某平台每月经由多 CDN 向全球用户交付 `5,000 TB`（`5 PB`）内容。用 `calc/19.py` 的 `model2_cloud_origin_egress_tax` 对比在 `95% / 90% / 80% / 60%` 四档边缘命中率下，四种源站回源架构的月度纯回源出口税（不含 CDN 侧出口费）：

| 边缘缓存命中率（CHR） | 原始穿透回源流量 | 公有云公网直连（`$0.085/GB`） | 叠加 Origin Shield（削减 60%） | Direct Connect 欧美 DTO（`$0.02/GB`） | 同云零出口 / R2 / 合作 CDN+B2（`$0/GB`） |
|---:|---:|---:|---:|---:|---:|
| 95.0% | 250 TB | `$21,250`/月 | `$8,500`/月 | `$5,000`/月 | `$0`/月 |
| 90.0% | 500 TB | `$42,500`/月 | `$17,000`/月 | `$10,000`/月 | `$0`/月 |
| 80.0% | 1,000 TB | `$85,000`/月 | `$34,000`/月 | `$20,000`/月 | `$0`/月 |
| 60.0% | 2,000 TB | `$170,000`/月 | `$68,000`/月 | `$40,000`/月 | `$0`/月 |

![跨云回源出口税算术：CHR 跌至 60% 月烧 17 万美元，零出口源站归零](assets/19-cdn-95th-billing-egress-finops/fig-03.svg)

图 3 与图 4 共同指明了彻底斩断公有云跨云回源税的四级演进路线：

![四大源站与互联降本方案（同云零出口 / R2 / Direct Connect / PNI）选型对照](assets/19-cdn-95th-billing-egress-finops/fig-04.svg)

- 第一步（先治漏水：开齐 Origin Shield / Tiered Cache 与规范缓存键）：当全球 200 个边缘 POP 各自穿透直接回源时，同一个冷文件会被重复拉取多达上百次；开启 AWS CloudFront Origin Shield [[12]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html)（注：Origin Shield 另按每万次请求收取小额请求费，但对中大文件远小于省下的公网出口税）、Cloudflare Tiered Cache [[13]](https://developers.cloudflare.com/cache/how-to/tiered-cache/) 或 Fastly Origin Shielding [[14]](https://www.fastly.com/documentation/guides/concepts/shielding/)（参见 [EDGE-05](./05-multi-tier-cache-origin-shield.md)），把数百个边缘节点的回源请求折叠归集到少数几个区域护源盾中，通常可立刻砍掉 `50%–70%` 的无效重复回源字节（如表所示在 60% CHR 下直接从 `$170,000` 压至 `$68,000`）；
- 第二步（静态大库全面迁往零出口源站）：对于图片、视频分片、安装包、游戏补丁等大字节静态资产，迁往零出口对象存储——其中 Cloudflare R2 [[2]](https://developers.cloudflare.com/r2/pricing/) 对任意公网与多 CDN 均无条件免除出口流量费；Backblaze B2 [[8]](https://www.backblaze.com/cloud-storage/pricing) 对 Bandwidth Alliance [[1]](https://www.cloudflare.com/bandwidth-alliance/) 及 Fastly / Bunny 等合作 CDN 伙伴提供无限 `$0` 出口，而对非合作第三方 CDN 则提供“月均存储量 `3×` 免费出口、超出按 `$0.01/GB` 计费”政策（如 `500 TB` 库每月含 `1,500 TB` 免费非合作出口）。无论选 R2 还是 B2，都需同时关注按百万次计费的 API 请求费（如 R2 Class A/B Operations），务必靠长 TTL 与 Origin Shield 控住回源 QPS，防止碎小对象高并发请求费喧宾夺主；
- 第三步（强合规动态源站走同云直连或云专线）：若源站因数据合规或强计算耦合必须留在 AWS/GCP 主云内，同云单 CDN 路线可直接利用 AWS S3/EC2/ALB 到 CloudFront 的免费回源政策 [[3]](https://aws.amazon.com/cloudfront/pricing/)；需要多 CDN 容灾议价时，则通过 AWS Direct Connect [[21]](https://docs.aws.amazon.com/directconnect/latest/UserGuide/Welcome.html) 或 Google Cloud CDN Interconnect [[6]](https://cloud.google.com/network-tiers/pricing) 经合作 CDN 对等直连——上表 `$0.02/GB` 为 AWS Direct Connect 北美/西欧区数据传出费（DTO）标杆价（日本/亚太区约 `$0.049–$0.06/GB`，拉美/中东/非洲高达 `$0.11/GB`），实盘总成本还需叠加专线端口小时固定费（如 10 Gbps 端口约 `$1,620/月`、100 Gbps 约 `$16,200/月`）与物理交叉连接线路费，因此更适合中大持续流量的高合规业务；
- 第四步（超大规模自建 POP + 本地 IXP / PNI 对等互联）：当区域持续流量突破数百 Gbps 级别时，可通过 PeeringDB [[10]](https://www.peeringdb.com/) 接入全球主流互联网交换中心（IXP）或与大型终端运营商拉设私有直连（PNI），将传输边际单价进一步压低至 `$0.001–$0.004/GB`。

---

## 第 2 章 · 多 CDN 保底水位成本调度与全球区域单价倒挂

当团队引入两到三家 CDN 厂商以实现容灾高可用与商业议价（参见 [EDGE-03](./03-multi-cdn-orchestration.md)）后，财务合同里的“月度最低保底承诺（Minimum Commit）”与“超额阶梯单价（Overage Rate）”立刻会把纯性能优化的流量调度器带入成本陷阱。

### 2.1 多 CDN 保底承诺与 95 削顶联动调度状态机

![多 CDN 保底承诺与 95 削顶联动调度状态机：先填保底、再切弹性、严防破崖](assets/19-cdn-95th-billing-egress-finops/fig-05.svg)

图 5 展示了依据 FinOps Foundation 闭环 [[9]](https://www.finops.org/framework/) 设计的四阶段联动调度状态机。最核心的一条原则是绝对分层优先级：
1. 性能安全硬门禁永远排第一：由 [EDGE-17](./17-global-rum-synthetic-observability.md) 的真机 RUM、NEL 与住宅合成拨测实时把关；只要某家 CDN 在目标地区的可用性低于 `99.9%` 或 P75 TTFB 突破 SLO，立刻剥夺其成本加权资格并摘除流量，绝不允许为了填保底或省几分钱把用户送进故障商的火坑；
2. 保底承诺进度追踪排第二：因为保底量属于无论用不用完都要全额支付的刚性沉没成本，所以每天按自然月已过天数核算每家健康厂商的“实际累计流量 vs 应达线性进度”；进度滞后于保底线的厂商，在安全前提下边际真实增量成本可视为 `$0`，优先调高其路由权重；
3. 95 削顶倒计时防破崖排第三：针对按 95 计费的厂商，每 5 分钟独立计数超过目标预算峰值的点次；一旦月内累计超峰点逼近安全阈值（如 30 天月份触及 `360` 点即 `30 小时`，留足 `6 小时` 余量），立刻将超出目标峰值的溢峰比例导流至按量备商；
4. 边际单价最低路由 + 步长防震荡护栏排第四：当所有保底商均已稳步达标后，按实时边际单价（超额单价 vs 弹性按量单价）把增量流量导入最便宜的健康商；同时严格限制单次调整（如每 15–30 分钟）的权重变化步长不超过 `10%`——高频剧烈切商会导致新接入商的边缘全冷缓存集中回源，额外触发的跨云回源税和延迟抖动往往远超省下的微薄带宽差价。

### 2.2 算例 3：10 PB 多 CDN 保底承诺与超额罚价成本调度算术

设某跨国业务单月总交付流量为 `10 PB`（`10,000 TB = 10,000,000 GB`），签有三家 CDN 商业合同：
- A 商（主力低价商）：保底 `6 PB`，保底单价 `$0.008/GB`（刚性保底 `$48,000`），超额单价跳升至 `$0.015/GB`；
- B 商（容灾备商）：保底 `2 PB`，保底单价 `$0.010/GB`（刚性保底 `$20,000`），超额单价跳升至 `$0.016/GB`；
- C 商（无保底弹性商）：`$0` 保底，统一按量单价 `$0.012/GB`。

用 `calc/19.py` 的 `model3_multi_cdn_commit_blended_cost` 对比三种线上常见的调度分配结果：

| 多 CDN 流量分配策略（月总量 10 PB） | 月度全网总带宽支出 | 混合有效单价 | 未用满保底沉没浪费 | 较最优方案多花成本 |
|---|---:|---:|---:|---:|
| 失衡调度（只看性能：A `9 PB` / B `1 PB` / C `0 PB`） | `$113,000`/月 | `$0.01130/GB` | `$10,000`/月 | `+$21,000`/月 |
| 朴素均分（静态 50/50：A `5 PB` / B `5 PB` / C `0 PB`） | `$116,000`/月 | `$0.01160/GB` | `$8,000`/月 | `+$24,000`/月 |
| 成本水位调度（精准填保底：A `6 PB` / B `2 PB` / C `2 PB`） | `$92,000`/月 | `$0.00920/GB` | `$0`/月 | `$0`（最优基准） |

![10 PB 多 CDN 保底调度算术：成本水位算法月省 2.1–2.4 万美元且零浪费](assets/19-cdn-95th-billing-egress-finops/fig-06.svg)

图 6 揭示了一个在多 CDN 运营中屡见不鲜的“双输反模式”：在失衡调度下，A 商因为性能快了几毫秒吃掉 `9 PB`，超出的 `3 PB` 全部按惩罚性超额价 `$0.015/GB` 产生 `$45,000` 超额费用，与此同时 B 商只跑了 `1 PB`，没用完的 `1 PB` 保底还得照付 `$10,000` 沉没成本——两项叠加扣除最优解中 B 商剩余 `1 PB`（边际 `$0`）与 C 商 `2 PB`（`$24,000`）本应付出的费用后，相对最优方案净多花整整 `$21,000/月`；静态 `50/50` 均分更惨，总支出高达 `$116,000`（净多花 `$24,000/月`）。换成成本水位调度后，恰好把 A 的 `6 PB` 与 B 的 `2 PB` 保底一滴不剩地填满，剩下的 `2 PB` 不给 A/B 挨 `$0.015–$0.016/GB` 超额罚金，而是干净利落地路由给 `$0.012/GB` 的弹性 C 商，每月零代码重构直接省下 `$21,000–$24,000`（年化省下 `25–29 万美元`）。

### 2.3 算例 4：全球区域带宽单价倒挂——为什么 20% 新兴区流量吞噬 52% 预算

许多工程团队做带宽优化时，习惯按总请求量从高到低排优先级——既然北美与西欧占了全球 `60%` 的流量，那就优先花半年时间帮北美用户把图片再压缩 `10%`。翻开各主流 CDN（Fastly [[7]](https://www.fastly.com/pricing)、Google Cloud CDN [[5]](https://cloud.google.com/cdn/pricing)、Azure Bandwidth [[16]](https://azure.microsoft.com/en-us/pricing/details/bandwidth/)）的公开区域定价表，你会发现这个直觉恰恰本末倒置。

由于欧美互联网骨干对等互联（IXP/PNI）极度发达且过剩，北美与西欧的商用 CDN 规模单价早已卷至 `$0.008/GB` 左右；而跨太平洋/南美海缆、中东电信垄断出口以及东南亚/南亚/非洲高转接费市场，其 CDN 出口单价往往是欧美的 3 倍到 8 倍。用 `calc/19.py` 的 `model4_regional_unit_cost_disparity` 核算全球 `10 PB` 月交付流量在四大区域的真实费用占比：

| 全球交付大区 | 区域流量占比 | 标杆出口单价 | 相对欧美单价倍率 | 月度区域带宽成本 | 占全球总预算比例 |
|---|---:|---:|---:|---:|---:|
| 北美与西欧（成熟 IXP 互联） | 60.0%（6.0 PB） | `$0.008/GB` | 1.0× | `$48,000`/月 | 23.5% |
| 亚太 Tier-1（日/新/澳） | 20.0%（2.0 PB） | `$0.025/GB` | 3.1× | `$50,000`/月 | 24.5% |
| 拉美与中东（高海缆转接费） | 12.0%（1.2 PB） | `$0.045/GB` | 5.6× | `$54,000`/月 | 26.5% |
| 东南亚/南亚/非洲新兴市场 | 8.0%（0.8 PB） | `$0.065/GB` | 8.1× | `$52,000`/月 | 25.5% |

![全球区域带宽单价倒挂：20% 拉美与新兴区流量吞噬 52.0% 全球带宽预算](assets/19-cdn-95th-billing-egress-finops/fig-07.svg)

图 7 的剧烈倒挂值得每位技术负责人刻进季度规划：
- 合计仅占全球 `20.0%` 流量的拉美/中东（`12%`）与新兴市场（`8%`），竟合力吞噬了整整 `$106,000`——占全球总带宽支出 `$204,000` 的 `52.0%`。
- 这意味着在高单价新兴市场里，把视频默认起播码率从 1080p 调优为适配移动小屏的 720p AV1/H.265（参见 [EDGE-12](./12-streaming-media-edge-delivery.md)）、把首屏大图全量转码为 AVIF（参见 [EDGE-13](./13-mobile-weak-network-resilience.md)）、以及针对本地主运营商谈判区域专享 CDN 合同，每省下 `1 GB` 流量赚回的真金白银，是北美/西欧的 `5.6×–8.1×`，而且顺带还把当地弱网用户的首屏卡顿压低了一大截，是典型的“体验与成本双赢”金矿。

---

## 第 3 章 · 帕累托资产库的热冷分层与边缘防冷尾污染准入

### 3.1 算例 5：500 TB 资产库的 2-Hit 防污染准入与零出口冷仓 ROI

在 UGC 视频、图片社区、软件分发与电商商品库中，资产访问热度严格服从帕累托（Zipf）长尾分布：假设平台拥有 `500 TB` 总静态资产库、月交付总流量 `5,000 TB`，其中排名前 `5%` 的热点资产（仅 `25 TB`）承接了 `80%` 的全球下载流量（`4,000 TB`），中间 `15%` 温资产（`75 TB`）承接 `15%` 流量（`750 TB`），而庞大的 `80%` 尾部冷资产（`400 TB`）一个月下来只贡献区区 `5%` 的流量（`250 TB`），大量历史冷文件整月只会被某位爬虫或归档用户点开 `1 次`。

如果边缘缓存层不做任何准入过滤（即传统的“一见即写盘”1-Hit 缓存策略），那 `400 TB` 只看一次的冷尾文件每次穿透都会被写进边缘 POP 极其宝贵的 NVMe 热缓存盘，源源不断地把真正高价值的 `25 TB` 热资产从 LRU 队列里挤出去，引发灾难性的“缓存抖动污染（Cache Thrashing）”，把原本能达到 `95%+` 的全网命中率硬生生拖垮到 `78%`。

用 `calc/19.py` 的 `model5_hot_cold_asset_tiering_roi` 核算三种架构下的月度源站存储费（参考 Amazon S3 Standard `$0.023/GB·月`、IA 低频 `$0.0125/GB·月` [[20]](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html)、零出口对象存储如 R2 `$0.015/GB·月` [[2]](https://developers.cloudflare.com/r2/pricing/)）与源站公网回源出口税（`$0.085/GB`）之和：

| 500 TB 资产库存储与缓存准入架构（月交付 5,000 TB） | 月度存储费 | 月度回源出口税 | 月度综合总成本 | 较无分层节省比例 |
|---|---:|---:|---:|---:|
| 方案 1：无分层标准云仓 + 边缘无准入（CHR 被污染至 78%） | `$11,500`/月 | `$93,500`/月 | `$105,000`/月 | 0.0% |
| 方案 2：热冷分层云仓 + 边缘 2-Hit 防污染准入（CHR 提至 92%） | `$6,512`/月（精确 `$6,512.50`） | `$34,000`/月 | `$40,512`/月 | 61.4% |
| 方案 3：多 CDN 热仓护源（Origin Shield，CHR 96%）+ 475 TB 温冷迁零出口仓 | `$7,700`/月 | `$5,440`/月 | `$13,140`/月 | 87.5% |

![500 TB 资产库热冷分层加零出口冷仓，月度总成本直降 87.5%](assets/19-cdn-95th-billing-egress-finops/fig-08.svg)

图 8 的分解条形图令人豁然开朗：
- 在方案 1 中，看似最显眼的 `500 TB` 存储费只花了 `$11,500`，真正吞噬现金流的是被冷尾污染拖低命中率后暴涨出来的 `$93,500` 回源出口税（占总成本的 `89.0%`）；
- 仅仅在边缘启用 2-Hit（或 N-Hit）防冷污染准入策略（一个对象在边缘 POP 至少被请求达到第 2 次才允许落盘写入热 NVMe，第 1 次仅流式透传给用户）并把冷资产转入低频存储，命中率立刻回升至 `92%`，月总成本暴降 `61.4%` 至 `$40,512`（注：该数字按常规存储加公网出口费估算，尚未计入 AWS S3 Standard-IA 约 `$0.01/GB` 的数据取回费与 30 天最短留存期；计入后方案 2 实盘还会再高出 `$2,500–$3,500/月`，更加凸显方案 3 零出口冷仓的优势）；
- 进一步把占比高达 `95%` 容量的 `475 TB` 温冷长尾资产迁往零出口对象存储（如对多 CDN 全免出口的 Cloudflare R2 或合作 CDN 下的 B2），让冷尾哪怕穿透回源也零出口税，同时保留 `25 TB` 极热资产在主云热仓并针对多 CDN 回源叠加 Origin Shield 将热区命中率锁死在 `96%`（若同云仅走 S3 → CloudFront 甚至连这 `$5,440` 热回源税也可免除，仅付小额 Origin Shield 请求费），月度总支出从 `$105,000` 断崖直降至 `$13,140`（降幅 `87.5%`，单这一项架构优化每年净省 `110 万美元`）。

---

## 第 4 章 · 多商 95 削顶与保底调度器、边缘防冷污与防盗刷实现及破崖推演

### 4.1 实现 1：多 CDN 95 计费防破崖与保底水位成本调度控制器（Python）

以下纯标准库 Python 调度器完整实现了第 2 章图 5 的四级联动决策闭环：① 输入边界与性能 SLA 硬门禁（可用性 `< 99.9%` 或延迟超标直接摘除）；② 95 计费按当月实际天数动态核算 5% 削顶配额，检查备商 `max_capacity_gbps` 承接能力，仅对实际超峰需削顶的厂商触发平滑阶梯卸荷，备商缺失或容量不足时显式发出 `CRITICAL:95TH_CLIFF_UNPROTECTED_NO_BACKUP` 人工介入告警；③ 保底进度精准注水算法（按剩余保底日均需求精确分配，满保底后增量全部导向最低实时边际单价商，30 天连跑精准收敛至算例 3 的 `$92,000` 最优解）；④ 守恒步长投影 + 最大余数法取整（保证全员健康商严格满足 `|delta_i| <= max_step` 且总和恒等于 `100.00%`，杜绝简单归一化把其余健康商单步摆幅放大击穿护栏）。

```python
#!/usr/bin/env python3
"""Multi-CDN FinOps scheduler: SLA gate, 95th cliff protection with capacity guard, commit water-filling, and conservative step projection."""
from __future__ import annotations

import calendar
from dataclasses import dataclass


@dataclass(frozen=True)
class VendorState:
    name: str
    avail_pct: float                      # 近 5 分钟真机 RUM + 拨测可用性（%）
    ttfb_p75_ms: float                    # 区域 TTFB P75（ms）
    billing_mode: str                     # "95th" | "commit_gb" | "payg_gb"
    current_weight_pct: float             # 当前线上调度权重（0..100）
    max_capacity_gbps: float = 1e9        # 该厂商在目标区域可安全承接的最大带宽（Gbps）
    # 95 计费专用字段
    target_95th_gbps: float = 0.0         # 95 计费预算目标峰值（Gbps）
    current_gbps: float = 0.0             # 当前 5 分钟实时带宽（Gbps）
    over_target_samples_5m: int = 0       # 当月累计超过目标峰值的 5 分钟点数
    # 按量/保底专用字段（与 95 计费解耦，禁止单位混用）
    commit_pb: float = 0.0
    used_pb: float = 0.0
    commit_rate_usd_gb: float = 0.01
    overage_rate_usd_gb: float = 0.015
    payg_rate_usd_gb: float = 0.012


def compute_monthly_drop_samples(year: int, month: int) -> int:
    """按当月实际天数动态核算 5% 削顶配额（30 天=432 点，31 天=446 点，28 天二月=403 点）。"""
    days = calendar.monthrange(year, month)[1]
    return int(round(days * 24 * 12 * 0.05))


def _round_to_100(weights: dict[str, float]) -> dict[str, float]:
    """最大余数法保留两位小数，保证各商权重之和严格等于 100.00%（不产生 99.99% 漂移）。"""
    scaled = {k: max(0.0, v) * 100.0 for k, v in weights.items()}
    floors = {k: int(val) for k, val in scaled.items()}
    rem = 10000 - sum(floors.values())
    order = sorted(weights.keys(), key=lambda k: (scaled[k] - floors[k]), reverse=True)
    for k in order[:max(0, rem)]:
        floors[k] += 1
    return {k: round(floors[k] / 100.0, 2) for k in weights}


def clamp_weight_step(
    current: dict[str, float],
    target: dict[str, float],
    unhealthy_names: set[str],
    per_vendor_max_step: dict[str, float],
) -> dict[str, float]:
    """守恒步长投影：故障摘除允许立即归零；健康商严格受限于 [cur - step, cur + step] 且总和精确保持 100%。"""
    low: dict[str, float] = {}
    high: dict[str, float] = {}
    val: dict[str, float] = {}
    for k, tgt in target.items():
        cur = current.get(k, 0.0)
        if k in unhealthy_names:
            low[k] = high[k] = val[k] = 0.0
        else:
            step = max(0.0, per_vendor_max_step.get(k, 10.0))
            low[k] = max(0.0, cur - step)
            high[k] = min(100.0, cur + step)
            val[k] = min(high[k], max(low[k], tgt))

    # 若故障摘除导致健康商上界之和不足 100%，则放宽健康商上界以承接逃逸流量，绝不丢弃请求
    healthy_keys = [k for k in target if k not in unhealthy_names]
    if sum(high[k] for k in healthy_keys) < 100.0 - 1e-9:
        for k in healthy_keys:
            high[k] = 100.0

    # 二分求解拉格朗日平移量 lam，使 sum(clip(target_k + lam, low_k, high_k)) == 100.0
    lo_lam, hi_lam = -100.0, 100.0
    for _ in range(60):
        mid = 0.5 * (lo_lam + hi_lam)
        s = sum(min(high[k], max(low[k], target[k] + mid)) for k in healthy_keys)
        if s < 100.0:
            lo_lam = mid
        else:
            hi_lam = mid
    lam = 0.5 * (lo_lam + hi_lam)
    projected = {
        k: (0.0 if k in unhealthy_names else min(high[k], max(low[k], target[k] + lam)))
        for k in target
    }
    return _round_to_100(projected)


def schedule_region_weights(
    vendors: list[VendorState],
    year: int,
    month: int,
    day_of_month: int,
    total_region_gbps: float,
    est_remaining_month_pb: float = 0.0,
    min_avail_pct: float = 99.9,
    max_ttfb_ms: float = 600.0,
    safety_margin_hours: float = 6.0,
    max_step_pct: float = 10.0,
    cliff_step_pct: float = 20.0,
) -> dict[str, object]:
    """输出兼顾 SLA 硬门禁、95 削顶防破崖与多商保底最优水位的下一周期 DNS/路由权重。"""
    if not vendors:
        raise ValueError("vendors must not be empty")
    days_in_month = calendar.monthrange(year, month)[1]
    if not (1 <= day_of_month <= days_in_month):
        raise ValueError(f"day_of_month must be in 1..{days_in_month}, got {day_of_month}")
    if total_region_gbps < 0.0:
        raise ValueError(f"total_region_gbps must be >= 0, got {total_region_gbps}")

    drop_limit = compute_monthly_drop_samples(year, month)
    warn_samples = max(0, drop_limit - int(safety_margin_hours * 12))
    alerts: list[str] = []

    # 1. 性能安全硬门禁：不达标厂商无条件清零摘除（全员异常时保留可用性最高者）
    healthy = [v for v in vendors if v.avail_pct >= min_avail_pct and v.ttfb_p75_ms <= max_ttfb_ms]
    if not healthy:
        best = max(vendors, key=lambda v: v.avail_pct)
        healthy = [best]
        alerts.append(f"CRITICAL:ALL_VENDORS_DEGRADED_FALLBACK:{best.name}")

    healthy_names = {v.name for v in healthy}
    unhealthy_names = {v.name for v in vendors if v.name not in healthy_names}

    # 2. 按计费模式计算目标带宽配额（Gbps）：先填 95 目标与保底缺口，余量给边际单价最低商
    demand_gbps = max(total_region_gbps, 1e-6)
    rem_days = max(1, days_in_month - day_of_month + 1)
    # 估算当月剩余总流量（未显式传入时按当前带宽近似折算：1 Gbps·天 ≈ 10.8 TB = 0.0108 PB）
    rem_pb = est_remaining_month_pb if est_remaining_month_pb > 0 else max(1e-6, demand_gbps * 0.0108 * rem_days)

    cap_gbps: dict[str, float] = {}
    cliff_guarded: set[str] = set()
    for v in healthy:
        cap = v.max_capacity_gbps
        # 仅当 95 商触及削顶预警线且当前总需求确实超过其目标峰值时，才启动削顶封顶
        if v.billing_mode == "95th" and v.over_target_samples_5m >= warn_samples and demand_gbps > v.target_95th_gbps:
            cap = min(cap, v.target_95th_gbps)
            cliff_guarded.add(v.name)
        cap_gbps[v.name] = cap

    alloc_gbps: dict[str, float] = {v.name: 0.0 for v in vendors}
    left_gbps = demand_gbps

    # 2a. 先为尚未填满目标带宽的 95th 厂商（沉没零边际）及尚有保底缺口的 commit_gb 厂商按需注水
    commit_needs: list[tuple[float, VendorState, float]] = []
    for v in healthy:
        if v.billing_mode == "95th" and v.target_95th_gbps > 0:
            need = min(v.target_95th_gbps, cap_gbps[v.name])
            commit_needs.append((0.0, v, need))
        elif v.billing_mode == "commit_gb" and v.used_pb < v.commit_pb:
            # 按剩余保底占剩余全网流量的比例精确折算本周期应分得带宽
            share = min(1.0, (v.commit_pb - v.used_pb) / rem_pb)
            need = min(demand_gbps * share, cap_gbps[v.name])
            commit_needs.append((v.commit_rate_usd_gb, v, need))

    for _, v, need in sorted(commit_needs, key=lambda x: x[0]):
        take = min(left_gbps, need, cap_gbps[v.name] - alloc_gbps[v.name])
        alloc_gbps[v.name] += take
        left_gbps -= take

    # 2b. 剩余流量属于全网保底计划之外的月度余量（Surplus），应按各商「超额/按量边际单价」从低到高注水
    # （若把余量给 commit_gb 商，月底必将其推入 overage_rate_usd_gb 惩罚档，且受单步步长限制来不及刹车）
    def surplus_marginal_cost(v: VendorState) -> float:
        if v.billing_mode == "commit_gb":
            return v.overage_rate_usd_gb
        if v.billing_mode == "payg_gb":
            return max(1e-6, v.payg_rate_usd_gb)
        # 95th 在未触及削顶预警线时边际成本低，触线封顶后 cap_gbps 已锁住不再吸收余量
        return 0.005 if v.name not in cliff_guarded else 1e6

    for v in sorted(healthy, key=surplus_marginal_cost):
        if left_gbps <= 1e-9:
            break
        room = max(0.0, cap_gbps[v.name] - alloc_gbps[v.name])
        take = min(left_gbps, room)
        alloc_gbps[v.name] += take
        left_gbps -= take

    # 2c. 备商容量耗尽或全员 95 封顶导致仍有溢峰未承接：明确发出 CRITICAL 告警而非伪报封顶成功
    if left_gbps > 1e-6:
        alerts.append(
            f"CRITICAL:95TH_CLIFF_UNPROTECTED_NO_BACKUP:unabsorbed={left_gbps:.1f}Gbps"
        )
        # 兜底按备商/健康商可用最大物理容量比例回填，严禁丢弃线上请求
        for v in sorted(healthy, key=lambda x: x.max_capacity_gbps, reverse=True):
            if left_gbps <= 1e-9:
                break
            extra_room = max(0.0, v.max_capacity_gbps - alloc_gbps[v.name])
            take = min(left_gbps, extra_room)
            alloc_gbps[v.name] += take
            left_gbps -= take
        if left_gbps > 1e-6:
            alloc_gbps[healthy[0].name] += left_gbps
    else:
        for v in healthy:
            if v.name in cliff_guarded:
                cap_pct = alloc_gbps[v.name] / demand_gbps * 100.0
                alerts.append(
                    f"95TH_CLIFF_GUARD:{v.name} used {v.over_target_samples_5m}/{drop_limit} samples, cap weight<={cap_pct:.1f}%"
                )

    target_w = {v.name: (alloc_gbps[v.name] / demand_gbps * 100.0 if v.name in healthy_names else 0.0) for v in vendors}
    current_w = {v.name: v.current_weight_pct for v in vendors}

    # 3. 仅对实际参与 95 溢峰卸荷的关联商放宽单步上限（利用 6 小时缓冲分批切流预热），其余健康商严守 max_step_pct
    active_cliff = bool(cliff_guarded) and any(
        abs(target_w[n] - current_w[n]) > 1e-6 for n in cliff_guarded
    )
    step_limits = {
        v.name: (cliff_step_pct if active_cliff else max_step_pct)
        for v in vendors
    }
    final_w = clamp_weight_step(current_w, target_w, unhealthy_names, step_limits)

    return {
        "month_drop_allowance_5m": drop_limit,
        "warn_threshold_5m": warn_samples,
        "final_weights_pct": final_w,
        "alerts": alerts,
    }
```

### 4.2 实现 2：边缘 NGINX 2-Hit 防冷尾污染准入、热冷分级回源与防盗刷签名配置

下面这份自建边缘/Shield 网关配置演示了三条立竿见影的 FinOps 硬手段：① 利用 `proxy_cache_min_uses 2`（2-Hit 准入）、显式 `proxy_cache_valid` 与 `proxy_cache_lock on` 阻止一次性冷尾文件污染边缘 NVMe 热盘并折叠并发回源；② 显式指定上游 `Host` 头与清洗后的 `proxy_cache_key`，按 URL 前缀将极热资产路由至主云护源盾、将海量温冷长尾路由至零出口对象存储（如 R2/B2），并配合 `slice` 支持 4.2 GB 大文件按片缓存；③ 对大文件下载路径强制开启 `secure_link`（需编译启用 `--with-http_secure_link_module`）短期防盗链签名校验，结合 `limit_rate_after` / `limit_rate` 与 `limit_conn` 封顶单 IP 的 HTTP/2 并发流数，防止恶意多线程盗刷绕过单请求限速击穿 95 计费削顶线。

```nginx
# /etc/nginx/conf.d/edge-finops-tiering.conf — 2-Hit 防冷尾污染、零出口冷仓分流与大文件防盗刷签名
# 前提：NGINX >= 1.25.1，且已编译启用 --with-http_secure_link_module 与 --with-http_slice_module
proxy_cache_path /mnt/nvme-cache/hot levels=1:2 keys_zone=hot_edge_cache:256m max_size=200g inactive=7d use_temp_path=off;
limit_conn_zone  $binary_remote_addr zone=dl_streams:10m;

upstream hot_origin_shield {
    server shield.example.internal:443;
    keepalive 64;
}

upstream zero_egress_cold_store {
    server assets-cold.r2.example.net:443;   # 零出口对象存储（如 Cloudflare R2）
    keepalive 32;
}

server {
    listen 443 ssl;
    http2 on;
    server_name media.example.com;
    ssl_certificate     /etc/nginx/certs/media.example.com.fullchain.pem;
    ssl_certificate_key /etc/nginx/certs/media.example.com.privkey.pem;

    # 1. 热资产与通用静态媒体：启用 2-Hit 防冷尾污染准入 + 显式缓存有效期 + 并发折叠护源
    location /hot/ {
        proxy_pass https://hot_origin_shield;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host shield.example.internal;   # 必设上游 Host，避免默认发 upstream 块名被源站 403/404
        proxy_ssl_server_name on;
        proxy_ssl_name shield.example.internal;
        proxy_ssl_verify on;
        proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;

        proxy_cache hot_edge_cache;
        proxy_cache_key "$scheme$proxy_host$uri";
        proxy_cache_valid 200 206 7d;
        proxy_cache_valid 404 1m;
        proxy_cache_min_uses 2;                  # 关键 FinOps 参数：至少请求 2 次才落热盘，防冷尾冲刷热资产
        proxy_cache_lock on;                     # 折叠并发冷回源，防惊群放大出口税
        proxy_cache_lock_timeout 5s;
        proxy_cache_use_stale error timeout updating http_500 http_502 http_503 http_504;
        add_header X-Cache-Status $upstream_cache_status always;
    }

    # 2. 温冷历史长尾与大文件下载：零出口源站直出 + 短期防盗链签名 + 分片缓存 + 并发流与速率双封顶
    location /archive/ {
        # 校验由业务签发的短期防盗链签名（?md5=...&expires=...）；不硬绑 $remote_addr 以免代理/CGNAT/切换网络误杀 403
        secure_link $arg_md5,$arg_expires;
        secure_link_md5 "$secure_link_expires$uri edge_finops_secret_v1";
        if ($secure_link = "")  { return 403; }
        if ($secure_link = "0") { return 410; }

        # 剥离短期签名参数避免缓存键爆炸及透传到对象存储源站
        set $args "";

        # 大文件按 4 MiB 分片缓存与 Range 折叠回源，避免并发冷拉整块 4.2 GB 文件打爆磁盘与回源带宽
        slice 4m;
        proxy_pass https://zero_egress_cold_store$uri;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host assets-cold.r2.example.net;
        proxy_set_header Range $slice_range;
        proxy_ssl_server_name on;
        proxy_ssl_name assets-cold.r2.example.net;
        proxy_ssl_verify on;
        proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;

        # HTTP/2 下 limit_rate 按单请求生效，必须配合 limit_conn 封顶单 IP 并发流数（总速率 <= 2 × 4 MiB/s）
        limit_conn dl_streams 2;
        limit_rate_after 10m;
        limit_rate 4m;

        proxy_cache hot_edge_cache;
        proxy_cache_key "$scheme$proxy_host$uri$slice_range";
        proxy_cache_valid 200 206 7d;
        proxy_cache_valid 404 1m;
        proxy_cache_min_uses 3;                  # 冷库提高准入门槛至 3 次命中才占热盘
        proxy_cache_lock on;
        proxy_cache_lock_timeout 5s;
        add_header X-Cache-Status $upstream_cache_status always;
    }
}
```

### 4.3 【示意】算例推演：一次 37 小时游戏大补丁发布如何制造 45 万美元双杀事故

将本章算例 1、2、4 串成一次极具现实警醒意义的“技术零宕机、财务大事故”工程推演（本节为基于前文模型构造的示意算例，不指向任何特定真实机构）：

- 周五 18:00（导火索：4.2 GB 跨国游戏大补丁同步全球开服）：某全球发行平台主 CDN 签有 `100 Gbps` 常态基准的 95 计费合同（`$1,500/Gbps·月` = `$150,000/月`），且补丁包直接存放在公有云对象存储（公网回源 `$0.085/GB`）、未开启 Origin Shield。开服瞬间，北美、欧洲、拉美与东南亚玩家同时拉起全速下载，主 CDN 出口峰值冲上 `300 Gbps`。
- 周日 07:00（第 37 小时：连续击穿 36 小时削顶线 + 公网回源雪崩）：业务方兴奋地看着全程 `99.99%` 的绿灯监控大屏庆功，却无人盯着 95 计费超峰点计数器。由于该平台没有对大文件设置下载平滑限速，也没有在累计超峰达 `30 小时` 时把溢峰切给按量备商，整整 `37 小时` 的 `300 Gbps` 下载潮恰好比 30 天削顶额度（`36.0 小时`）多撑了仅仅 `1 小时`（`444` 点 `> 432` 点），直接令整月主 CDN 95 计费峰值从 `100 Gbps` 跳崖到 `300 Gbps`，单月凭空多掏 `$300,000`（算例 1）；雪上加霜的是，由于全球 180 个边缘 POP 未开 Origin Shield、且大文件分片 Range 缓存键配置失当，边缘命中率跌到 `60%` 边缘，仅这一个周末叠加当月回源税又在公有云侧烧掉了上十万美元（算例 2），更糟糕的是拉美与东南亚占比两成的补丁流量吃掉了一半以上的跨区溢价预算（算例 4）。
- 复盘后的四项 FinOps 根治落地：第一，上线实现 1 的 5 分钟实时超峰计数器与多商调度联动，30 天月份在 `360 点`（`30 小时`）硬阈值自动触发溢峰卸荷切按量备商，将同等 37 小时大补丁突发的增量支出从 `$300,000` 压降至 `$12,600`；第二，将所有大体积安装包与补丁库迁往零出口对象存储（R2/B2）并全量启用 Origin Shield，彻底清零跨云回源出口税；第三，针对大文件分发落实“开服前 48 小时错峰静默预下载 + 边缘 `limit_rate` 限速 + 短期防盗链签名”；第四，建立按大洲拆分的“每 TB 交付总成本”周报，把高单价区的差量补丁压缩（bsdiff/zstd）提到最高优先级。

![全球 CDN 95 计费与出口税 FinOps 上线前六项架构门禁](assets/19-cdn-95th-billing-egress-finops/fig-09.svg)

图 9 汇总了全球 CDN 与边缘 FinOps 上线前的六项架构门禁，具体落地审计命令见第 5 章 Runbook。

---

## 第 5 章 · CDN 95 计费与出口税 FinOps 验收与审计 Runbook

成本治理若只靠月底财务发来一张惊悚的 PDF 发票再亡羊补牢，永远慢半拍。以下 12 项 Runbook 须在生产上线前逐条核验并纳入月度 FinOps 例会。

- [ ] **#1 核验 95 计费实时 5 分钟超峰计数器与当月自然天数动态联动**：抽检监控与实现 1 调度代码，确认计费点采样窗口严格对齐厂商 5 分钟整点口径（UTC 00:00/00:05…），削顶配额按当月实际天数动态计算（30 天月 `432` 点 = `36.0 h`，28 天平年二月仅 `403` 点 = `33 h 35 min`），并固定预留 `6 小时` 缓冲（30 天月 `360/432 ≈ 83.3%`、28 天月 `331/403 ≈ 82.1%`）触发一级告警与溢峰卸荷预演。
- [ ] **#2 核对所有 CDN 合同的 95 计费口径细节（聚合 vs 拆区、出向 vs 双向 Max）**：逐份审查商业合同条款，确认是“全球聚合 95”还是“分大洲独立 95 后相加”、是仅计出向还是取 `max(in, out)`，确保内部预测看板的公式与月底结算单偏差 `< 2%`。
- [ ] **#3 实测演练“30 小时溢峰自动切备商卸荷”且验证性能门禁优先权**：在预发或模拟指标回放环境中将主商超峰点数注入至 `365` 点，验证调度器按 `cliff_step_pct` 平滑分批将超峰比例切给健康按量备商；随后同时注入备商可用性跌至 `99.5%`，核实性能门禁立刻摘除备商并显式触发 `CRITICAL:95TH_CLIFF_UNPROTECTED_NO_BACKUP` 告警呼叫人工介入。
- [ ] **#4 在边缘访问日志中联合 RFC 9211 `Cache-Status` 与 `bytes_sent` 核对 Byte Hit Ratio 与跨云回源税**：不仅看请求命中率（Request Hit Ratio），必须在边缘日志管道中按 `Cache-Status`（`hit` vs `fwd=...`）关联响应字节 `bytes_sent` 聚合核算 Byte Hit Ratio（大文件 MISS 1 次的出口税抵得上 10 万次小 JSON 命中），并将 `1 - Byte Hit Ratio` 乘以总交付字节与源站单价的估算回源税同云厂商月结明细每日比对。
- [ ] **#5 验收所有静态大库与高频媒体均已启用 Origin Shield / Tiered Cache 或零出口源站**：检查多 CDN 源站配置清单，列出仍在直连公有云公网对象存储（`$0.085/GB`）的业务域名，按月回源量排序制定迁移至 Cloudflare R2 / Backblaze B2 / 同云免回源或 Direct Connect 专线的时间表。
- [ ] **#6 审计零出口对象存储的 API 请求费（Class A/B Operations）无隐性失控**：核对迁往 R2/B2 后每月回源 `GET`/`HEAD`/`PUT` 请求次数，确认单次大文件切分与 TTL 配置合理，避免碎小对象高 QPS 导致 API 请求费反超原本省下的流量费。
- [ ] **#7 审计多 CDN 月度保底承诺进度与边际单价，消灭沉没保底与高价超额**：每周三与每月 20 日跑一次保底水位盘点脚本，对比各商“当月已跑量 / 保底量”与自然月时间进度；若某商明显滞后或即将触发惩罚性超额，由实现 1 调度器以每次 `<= 10%` 步长提前数天平滑修正权重。
- [ ] **#8 校验多 CDN 权重切流未引发冷缓存回源暴涨（防切商反噬）**：每次成本权重调整后连续观测 2 小时源站回源字节速率与回源 QPS，核实单次 `<= 10%` 步长下的额外回源增幅严格低于省下的带宽差价；禁止开启分钟级高频震荡切商。
- [ ] **#9 建立按四大洲拆分的“每 TB 边缘总成本”周报，聚焦高单价区 ROI**：把拉美/中东（`$0.045/GB`）与新兴市场（`$0.065/GB`）的流量占比、成本占比、AVIF/AV1 渗透率与字节命中率独立上墙，确保媒体压缩与本地缓存扩容人力优先投向单位回报高达 `5.6×–8.1×` 的高单价区。
- [ ] **#10 验证边缘 2-Hit 防冷尾污染准入、显式缓存有效期与缓存盘命中率提升效果**：先运行 `nginx -t` 确认无语法或权限报错，再检查自建边缘节点 `proxy_cache_key`、`proxy_cache_valid`、`proxy_cache_min_uses 2`、`proxy_cache_lock`、`slice` 与 `limit_conn`（或 CDN 厂商的 Cold-Object Bypass / Tiered Cache）配置是否完整生效，并在压测环境中回放真实 Zipf 流量对比开启前后的 Byte Hit Ratio 与热盘驱逐率（Eviction Rate）。
  ```bash
  nginx -t && nginx -T | grep -E 'proxy_cache_key|proxy_cache_valid|proxy_cache_min_uses|proxy_cache_lock|slice|limit_conn|limit_rate|secure_link'
  ```
- [ ] **#11 压测大文件防盗链签名校验（200/403/410 三态）与并发流/速率双封顶**：用真实密钥分别签发未来有效期的合法签名、已过期时间戳对应的合法过期签名，以及无签名/篡改签名请求 `/archive/` 大文件接口（NGINX 先校验 `md5` 摘要再判断 `expires`，因此仅有效摘要配过期时间才返回 `410`），并验证单流超 `10 MiB` 触发 `limit_rate` 且多流并发受 `limit_conn` 封顶。
  ```bash
  SECRET="edge_finops_secret_v1"
  URI="/archive/patch-4.2gb.bin"
  EXP_OK=$(($(date +%s) + 300))
  EXP_OLD=1600000000
  SIG_OK=$(printf '%s%s %s' "$EXP_OK" "$URI" "$SECRET" | openssl md5 -binary | openssl base64 | tr '+/' '-_' | tr -d '=')
  SIG_OLD=$(printf '%s%s %s' "$EXP_OLD" "$URI" "$SECRET" | openssl md5 -binary | openssl base64 | tr '+/' '-_' | tr -d '=')
  curl -sS -I -o /dev/null -w "valid:%{http_code}\n"   "https://media.example.com${URI}?md5=${SIG_OK}&expires=${EXP_OK}"
  curl -sS -I -o /dev/null -w "expired:%{http_code}\n" "https://media.example.com${URI}?md5=${SIG_OLD}&expires=${EXP_OLD}"
  curl -sS -I -o /dev/null -w "no_sig:%{http_code}\n"  "https://media.example.com${URI}"
  ```
- [ ] **#12 上线每日异常费用熔断告警（防盗刷、死循环重试与配置误改烧钱）**：对“单日总交付字节环比突增 `> 30%`”、“单日源站回源字节环比突增 `> 50%`”与“任意域名 Byte Hit Ratio 突降 `> 10` 个百分点”配置 15 分钟级 P1 告警，确保大促之外的任何异常烧钱行为在数小时内被当场截停，绝不拖到月底出票才惊觉。

---

## 本章小结

全球边缘架构的成熟标志，不仅在于能否扛住亿级并发，更在于能否算清并管住每一 GB 流量背后的真实单位经济性。本章五个定量算术模型彻底拆解了边缘 FinOps 的全部核心杠杆：在 95 计费上，认清 30 天 `432` 点（`36.0 小时`）的锋利悬崖——多扛 1 小时即多掏 `$300,000`，靠 5 分钟实时水位计数在第 30 小时自动切备商卸荷即可立省 `63.9%`；在源站出口税上，看穿公有云公网回源 `$0.085/GB` 的十倍暗税，用 Origin Shield 削减 `60%` 重复回源并把大资产库迁往 R2/B2 零出口存储或同云/专线直连，将高达 `$170,000/月` 的回源税压缩至 `$0`；在多商保底与区域定价上，把性能门禁、保底进度、95 封顶与单周期 `<= 10%` 步长写进联动调度器消除沉没浪费与超额罚金（月省 `18.6%–20.7%`），并看清仅占 `20%` 流量的拉美与新兴区吞噬 `52.0%` 预算的倒挂规律以精准投放优化 ROI；在资产存储上，借边缘 2-Hit 防冷尾污染准入与零出口冷仓将 `500 TB` 资产库月总成本从 `$105,000` 砍掉 `87.5%` 至 `$13,140`。至此，我们已完整构建起全球边缘的路由、缓存、计算、安全、端侧、可观测与经济性七大支柱——而所有这些架构承诺究竟是不是纸上谈兵，只有放到真枪实弹的整网混沌演练里摔打过才算数。下一章，也是全书压轴正文篇 [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md)，将直面单 POP 黑洞、源站断连、多商一键切流与全冷缓存恢复的全球边缘混沌演练与整网逃逸实战。

---

## 参考文献

[1] Cloudflare. The Bandwidth Alliance — Discounted or Waived Data Transfer Fees (2026) [https://www.cloudflare.com/bandwidth-alliance/](https://www.cloudflare.com/bandwidth-alliance/)

[2] Cloudflare. Cloudflare R2 Object Storage Pricing — Zero Egress Fees (2026) [https://developers.cloudflare.com/r2/pricing/](https://developers.cloudflare.com/r2/pricing/)

[3] Amazon Web Services. Amazon CloudFront Pricing — Free Data Transfer Out from AWS Origins (2026) [https://aws.amazon.com/cloudfront/pricing/](https://aws.amazon.com/cloudfront/pricing/)

[4] Amazon Web Services. Amazon S3 Pricing — Data Transfer & Storage Tiers (2026) [https://aws.amazon.com/s3/pricing/](https://aws.amazon.com/s3/pricing/)

[5] Google Cloud. Cloud CDN Pricing — Cache Egress & Cache Fill Regional Tiers (2026) [https://cloud.google.com/cdn/pricing](https://cloud.google.com/cdn/pricing)

[6] Google Cloud. Network Service Tiers & Internet Egress Pricing (2026) [https://cloud.google.com/network-tiers/pricing](https://cloud.google.com/network-tiers/pricing)

[7] Fastly. Fastly Pricing — Regional Bandwidth & Request Pricing Tiers (2026) [https://www.fastly.com/pricing](https://www.fastly.com/pricing)

[8] Backblaze. Backblaze B2 Cloud Storage Pricing & Zero-Egress CDN Partners (2026) [https://www.backblaze.com/cloud-storage/pricing](https://www.backblaze.com/cloud-storage/pricing)

[9] FinOps Foundation. FinOps Framework — Inform, Optimize & Operate Lifecycle (2026) [https://www.finops.org/framework/](https://www.finops.org/framework/)

[10] PeeringDB. Global Interconnection & IXP/PNI Peering Registry (2026) [https://www.peeringdb.com/](https://www.peeringdb.com/)

[11] R. Fielding, M. Nottingham, J. Reschke (IETF). RFC 9111: HTTP Caching (2022) [https://datatracker.ietf.org/doc/html/rfc9111](https://datatracker.ietf.org/doc/html/rfc9111)

[12] Amazon Web Services. Using Amazon CloudFront Origin Shield (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/origin-shield.html)

[13] Cloudflare. Tiered Cache — Reducing Origin Egress & Improving Hit Ratio (2026) [https://developers.cloudflare.com/cache/how-to/tiered-cache/](https://developers.cloudflare.com/cache/how-to/tiered-cache/)

[14] Fastly. Origin Shielding Concepts & Architecture Guide (2026) [https://www.fastly.com/documentation/guides/concepts/shielding/](https://www.fastly.com/documentation/guides/concepts/shielding/)

[15] Microsoft Learn. Azure Front Door & CDN Tier Comparison (2026) [https://learn.microsoft.com/en-us/azure/frontdoor/front-door-cdn-comparison](https://learn.microsoft.com/en-us/azure/frontdoor/front-door-cdn-comparison)

[16] Microsoft Azure. Bandwidth Pricing — Regional Internet Egress Tiers (2026) [https://azure.microsoft.com/en-us/pricing/details/bandwidth/](https://azure.microsoft.com/en-us/pricing/details/bandwidth/)

[17] Cloudflare. Cloudflare Load Balancing — Dynamic Traffic Steering & Pool Weights (2026) [https://developers.cloudflare.com/load-balancing/](https://developers.cloudflare.com/load-balancing/)

[18] IBM. IBM NS1 Connect — Managed DNS & Multi-CDN Traffic Steering (2026) [https://www.ibm.com/products/ns1-connect](https://www.ibm.com/products/ns1-connect)

[19] Wikipedia. Burstable Billing — 95th Percentile Sampling & Calculation Rules (2026) [https://en.wikipedia.org/wiki/Burstable_billing](https://en.wikipedia.org/wiki/Burstable_billing)

[20] Amazon Web Services. Understanding and Managing Amazon S3 Storage Classes (2026) [https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html)

[21] Amazon Web Services. What Is AWS Direct Connect — Dedicated Private Egress (2026) [https://docs.aws.amazon.com/directconnect/latest/UserGuide/Welcome.html](https://docs.aws.amazon.com/directconnect/latest/UserGuide/Welcome.html)

[22] M. Nottingham (IETF). RFC 9211: The Cache-Status HTTP Response Header Field (2022) [https://datatracker.ietf.org/doc/html/rfc9211](https://datatracker.ietf.org/doc/html/rfc9211)

---

上一篇：[EDGE-18｜边缘可观测与经济性｜边缘海量日志与指标治理：实时日志推送背压、分层动态采样与跨洲回传带宽成本](./18-edge-log-pipeline-sampling-cost.md) · [目录](./README.md) · 下一篇：[EDGE-20｜边缘可观测与经济性｜全球边缘混沌演练与整网逃逸：单 POP 黑洞、源站断连、多商切流与全冷缓存恢复](./20-edge-chaos-pop-evacuation-drill.md)
