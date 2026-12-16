# EDGE-18｜边缘可观测与经济性｜边缘海量日志与指标治理：实时日志推送背压、分层动态采样与跨洲回传带宽成本

> 在千万 QPS 级全球边缘网络中，原始访问日志的带宽与处理开销常常超过业务分发本身。若将每个边缘 POP 的未压缩 JSON 全量跨洲直传中心集群，可观测管道会从三个方向冲击线上系统：单月数百万美元跨洲传输支出、高基数标签耗尽 TSDB 内存，以及同步推送背压反向阻塞业务代理。
>
> 可落地的治理方案是四级漏斗：边缘本地聚合低基数指标、分层动态采样保留 100% 故障召回、非阻塞 NVMe 持久化盘缓冲配 RFC 8878 Zstd 限速批传，以及区域就地热温冷 Parquet 归档。文中公开资料核对于 2026 年 12 月。

## 核心结论

- **指标在边缘就地低基数聚合，原始日志不跨洲全量直传**：Google SRE Book 第 6 章指出，高频实时告警应依托低成本白盒聚合指标，原始请求日志仅用于排障下钻与合规审计 [[22]](https://sre.google/sre-book/monitoring-distributed-systems/)。算例 1 测算显示，千万 QPS 集群全量 JSON 跨洲直传单月带宽费达 `$1,658,880`。叠加 RFC 8878 Zstd L3（`6.5×`）[[12]](https://datatracker.ietf.org/doc/html/rfc8878) [[13]](https://facebook.github.io/zstd/)、分层动态采样与区域对象存储就地冷存后，月度跨洲传输费可压降 `326.6×–650.0×`，降至 `$2,552–$5,079`。
- **严守 TSDB 与日志流标签低基数上限，路径模板化、长尾 ASN 收口**：Prometheus 与 Grafana Loki 均将无界高基数标签列为生产头号风险 [[9]](https://prometheus.io/docs/practices/naming/) [[10]](https://prometheus.io/docs/concepts/data_model/) [[16]](https://grafana.com/docs/loki/latest/get-started/labels/cardinality/)。算例 2 表明，把原始 URL 路径、客户端 IP 或 `request_id` 写入指标标签，会使活跃时间序列从 `2,000` 条涨至 `1 亿–20 亿` 条，对应内存升至 `763 GiB–14.9 TiB` 并引发集群 OOM。高维明细应留在非索引日志正文或 Parquet 归档中，多 POP 聚合指标须配合 Recording Rules 预计算 [[11]](https://prometheus.io/docs/prometheus/latest/configuration/recording_rules/)。
- **日志推送管道必须物理旁路隔离，配齐 NVMe 盘缓冲、三档降级与排空限速**：无论使用 OpenTelemetry Collector [[6]](https://opentelemetry.io/docs/collector/resiliency/) [[21]](https://opentelemetry.io/docs/specs/otlp/)、Vector [[7]](https://vector.dev/docs/reference/configuration/global-options/) 还是 Fluent Bit [[8]](https://docs.fluentbit.io/manual/administration/backpressure)，都不能允许下游 Kafka/ClickHouse 拥堵反压主业务代理 Worker [[14]](https://kafka.apache.org/documentation/)。算例 3 显示，单 POP 全量归档流靠 `256 MiB` 纯内存队列仅撑 `21.8 s`。配置 `50 GiB` 本地 NVMe 盘缓冲并在 `50%` 水位触发 `2%` 异常降级模式后，可撑过 `30.9 小时` 断连；中心恢复时须施加单节点排空限速，防止回灌过载。
- **以分层动态采样替代均匀头部采样，以 7+23+335 天 Parquet 分层压降 97.1% 存储 TCO**：参考 OpenTelemetry 采样原理 [[5]](https://opentelemetry.io/docs/concepts/sampling/) 与 Datadog 采集索引解耦思路 [[15]](https://docs.datadoghq.com/logs/log_configuration/indexes/)，算例 4 表明分层动态采样仅留存 `0.87%` 总日志量，却保留 `100.0%` 的 5xx 排障召回，优于丢掉 `99%` 5xx 样本的均匀 `1%` 采样。算例 5 表明结合 Amazon S3 Lifecycle 分层 [[19]](https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-transition-general-considerations.html) 与 Apache Parquet 列式 Zstd 压缩 [[20]](https://parquet.apache.org/docs/file-format/data-pages/compression/)，365 天合规留存年化存储费可从 `$3,650,000` 降至 `$107,380`。

本篇在全书四个核心维度上的落点如下。在路由与收敛维度，通过边缘就地汇聚低基数指标与区域对象存储落地，消除全球 POP 跨洲回传单中心的带宽瓶颈。在命中与护源维度，将 RFC 9211 缓存命中状态以低基数枚举直接沉淀为秒级指标，避免为了统计命中率去扫描 PB 级原始日志。在端网与体验维度，通过非阻塞旁路与三档水位降级确保可观测管道抖动不增加用户延迟。在经济与韧性维度，通过五个定量模型将边缘遥测总支出压至边缘基础设施总成本的 `3%–5%` 以内，为 [EDGE-19](./19-cdn-95th-billing-egress-finops.md) 的全球 CDN 95 计费与出口税 FinOps 提供输入。

![边缘海量日志与指标四级漏斗：本地聚合、分层采样、Zstd 压缩与冷热分层](assets/18-edge-log-pipeline-sampling-cost/fig-01.svg)

图 1 展示了千万 QPS 边缘访问日志的四级治理漏斗，各章内容与工具对应关系如下：

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 千万 QPS 边缘日志跨洲直传有多贵、为何多加一个标签就耗尽 TSDB 内存 | 带宽/Zstd 算术、高基数膨胀模型、路径模板化与长尾收口 | Zstd (RFC 8878)、Prometheus、Loki |
| 第 2 章 | 中心日志集群抖动为何反向阻塞边缘流量、四大传输管道如何选型 | 非阻塞旁路、NVMe 磁盘环形缓冲、三档水位降级与排空限速 | Vector、Fluent Bit、OTel、Logpush |
| 第 3 章 | 均匀 1% 采样丢光 5xx 怎么办、365 天合规日志如何压降 97% 存储费 | 分层动态采样、TraceID 哈希一致性、热/温/冷 Parquet 分层 | OTel Sampling、S3 Lifecycle、Parquet |
| 第 4 章 | 边缘日志治理配置和动态采样背压控制器怎么写、背压故障如何演化 | Vector 生产 TOML、Python 动态采样背压引擎、阻塞过程推演 | Vector VRL、Python 标准库、Kafka |
| 第 5 章 | 边缘可观测管道上线前如何验证“断网不堵业务、加标签不爆内存” | 12 项断连压测、高基数门禁、排空限速与 TCO 核对 Runbook | `vector`、Prometheus API、S3/Parquet |

---

## 第 1 章 · 千万 QPS 边缘日志跨洲传输成本与高基数 TSDB 内存溢出

上一章 [EDGE-17](./17-global-rum-synthetic-observability.md) 解决了如何借助四维互证看清真实用户体验。当平台把全球边缘接入的实时日志管道全量打开后，会紧接着面对容量与成本约束。在边缘层，每次静态图片请求、API 预检、HLS 视频分片请求与公网恶意扫描都会产出一条结构化访问日志，对应流量特征见 [EDGE-12](./12-streaming-media-edge-delivery.md) 与 [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md)。当规模达到千万 QPS 且不做治理直接推回中心集群时，可观测管道的成本与故障风险会超过业务 CDN 本身。

### 1.1 算例 1：1,000 万 QPS 边缘日志的日体积、Zstd 压缩与跨洲传输成本

取一个中大型全球边缘集群作为基线：全球入口流量 `10,000,000 req/s`（1,000 万 QPS），单条完整结构化 JSON 访问日志平均占用 `800 B`。每条日志包含时间戳、POP、国家/ASN、TLS 协议、URL、状态码、缓存状态、上下游耗时、User-Agent 与 TraceID。按云厂商流量与对象存储通行的十进制字节口径（`1 GB = 10^9 B`、`1 TB = 10^12 B`），该集群每秒产生 `8.00 GB/s` 原始日志，单日总量如下：

$$
V_{\mathrm{raw,day}} = 10{,}000{,}000 \times 800 \times 86{,}400 = 6.912 \times 10^{14}\text{ B} = 691.20\text{ TB/day}
$$

按 30 天折算，单月原始日志量达 `20,736 TB`（超过 `20 PB`）。参照 AWS EC2 与 Google Cloud 公开的跨区/跨洲网络传输定价基准 [[17]](https://aws.amazon.com/ec2/pricing/on-demand/) [[18]](https://cloud.google.com/vpc/network-pricing)，跨大洲公网或骨干回传标杆单价通常为 `$0.08/GB`，同洲跨可用区或同洲跨区标杆约 `$0.02/GB`。下文用 `calc/18.py` 的 `model1_edge_log_volume_compression_cost` 对比四种架构的日/月传输体积与月度费用。测算设定异常与慢请求占总流量 `1.0%` 并做 `100%` 留存，其余 `99.0%` 正常请求按 `1.0%` 采样，合计留存 `1.99%`；结构化访问日志经 RFC 8878 Zstd L3 [[12]](https://datatracker.ietf.org/doc/html/rfc8878) [[13]](https://facebook.github.io/zstd/) 压缩后实测压缩比为 `6.5×`：

| 日志回传与压缩架构 | 日回传体积 | 月回传体积（30 天） | 跨洲传输费（`$0.08/GB`） | 同洲传输费（`$0.02/GB`） | 较全量直传压降倍率 |
|---|---:|---:|---:|---:|---:|
| 全量未压缩 JSON 跨洲直传 | 691.20 TB | 20,736.00 TB | `$1,658,880`/月 | `$414,720`/月 | 1.0× |
| 全量 Zstd L3（6.5×）压缩跨洲回传 | 106.34 TB | 3,190.15 TB | `$255,212`/月 | `$63,803`/月 | 6.5× |
| 分层动态采样（1% 正常 + 100% 异常）+ Zstd 跨洲 | 2.12 TB | 63.48 TB | `$5,079`/月 | `$1,270`/月 | 326.6× |
| 区域就地冷归档 + 仅跨洲回传 100% 异常流（Zstd） | 1.06 TB | 31.90 TB | `$2,552`/月 | `$638`/月 | 650.0× |

![千万 QPS 边缘日志跨洲直传月耗 166 万美元，分层加 Zstd 压至 5,079 美元](assets/18-edge-log-pipeline-sampling-cost/fig-02.svg)

图 2 量化了这四个阶段的跨洲传输成本变化：
- 仅在边缘日志代理开启 RFC 8878 Zstd L3 批量流式压缩，即可在无信息损失的前提下削减 `84.6%` 出口带宽，将单月跨洲传输费从 `$1,658,880` 降至 `$255,212`。与 `gzip` 相比，Zstd 压缩率更高、吞吐快数倍，且支持预训练访问日志字段字典 [[13]](https://facebook.github.io/zstd/)。
- 进一步在边缘本地完成指标预聚合，只将 `1%` 正常样本与 `100%` 异常/慢请求经 Zstd 压缩回传中心，月度跨洲传输支出可压降 `326.6×`，降至 `$5,079/月`。
- 若合规审计要求保留全量原始访问明细，不应将欧洲、东南亚、南美 POP 的日志跨洲拉回北美单中心，而应就地写入各大洲本地云区域对象存储。这一做法同时规避跨洲传输税并满足 GDPR 等数据本地化驻留要求；中心集群仅跨洲拉取低基数聚合指标与 `100%` 异常明细流，月传输费降至 `$2,552`，较全量直传压降 `650.0×`。

### 1.2 算例 2：高基数标签扩张如何耗尽 TSDB 内存

为了避免跨洲搬运海量日志，工程团队通常先想到在边缘把日志聚合成 Prometheus 指标上报。这一方向正确，但在落地时常因沿用日志排查思维，把动态字段写入指标标签（Label），引发高基数故障。

按 Prometheus 数据模型 [[10]](https://prometheus.io/docs/concepts/data_model/)，一个指标名与所有标签键值对的每种唯一组合，都会在内存中独立分配一条活跃时间序列（Active Time Series）。在典型生产节点上，单条序列的倒排索引、采样块缓冲与元数据合计约占 `8 KiB` 内存，不同压缩率与标签长度下常见区间为 `4–12 KiB`。Grafana Loki 采用类似机制，每个唯一标签组合对应一条独立日志流（Stream），流数暴增同样会耗尽 Ingester 内存与块索引 [[16]](https://grafana.com/docs/loki/latest/get-started/labels/cardinality/)。

设全球边缘网络包含 `100` 个 POP、`5` 类状态码枚举（`2xx`/`3xx`/`4xx`/`5xx`/`499`）与 `4` 种接入协议（`h1`/`h2`/`h3`/`ws`），合规基线仅产生 `100 × 5 × 4 = 2,000` 条活跃序列。用 `calc/18.py` 的 `model2_high_cardinality_tsdb_explosion` 计算叠加不同维度后的笛卡尔积膨胀：

| 指标标签组合（Label Schema） | 活跃时间序列数 | 相对基线放大倍率 | 估算 TSDB 内存需求 | 线上运行后果 |
|---|---:|---:|---:|---|
| 合规基线：`pop × status_class × proto` | 2,000 条 | 1× | 15.63 MiB（0.015 GiB） | 亚毫秒聚合，告警零延迟 |
| 叠加 Top-200 运营商 ASN（其余归 `OTHER`） | 400,000 条 | 200× | 3.052 GiB | 可控上限，须配合 Recording Rules 预聚合 |
| 误加原始 `url_path`（仅 5 万唯一路径/小时） | 100,000,000 条 | 50,000× | 762.939 GiB | 超出常规 TSDB 节点内存并触发 OOM |
| 误加 `client_ip` / `request_id`（100 万/小时） | 2,000,000,000 条 | 1,000,000× | 15,258.789 GiB（14.90 TiB） | 超出单集群存储上限，导致监控不可用 |

![边缘高基数标签爆炸：误加 URL 或 IP 令 TSDB 内存飙至 763 GiB 乃至 14.9 TiB](assets/18-edge-log-pipeline-sampling-cost/fig-03.svg)

图 3 给出了边缘指标 CI 校验必须守住的基数红线。边缘网关直接面对公网扫描器与爬虫，攻击者一分钟即可构造数百万条随机 URL 路径（如 `/wp-login-938412`）与随机 `User-Agent`。若监控直接将原始 `request_uri` 写入指标标签，即便只有 `500 QPS` 的小规模扫描，也能在十分钟内通过高基数膨胀耗尽核心监控集群内存。

生产级低基数治理遵循四条硬规范 [[9]](https://prometheus.io/docs/practices/naming/) [[11]](https://prometheus.io/docs/prometheus/latest/configuration/recording_rules/)：
- 采用有界路由模板（Route Template）归一化路径：在边缘代理或路由表中，将 `/api/v1/users/982341/orders/4421` 规整为枚举路由名 `/api/v1/users/:id/orders/:oid`。未命中已知路由白名单的 404 扫描路径一律折叠为统一标签 `route="unmatched"`。
- 对高维地理与运营商标签实施 Top-N 截断收口：只保留贡献 `95%` 流量的 Top-200 运营商 ASN，其余数万个长尾 ASN 统一映射为 `asn="OTHER"`。
- 在 Prometheus / VictoriaMetrics 侧配置 Recording Rules [[11]](https://prometheus.io/docs/prometheus/latest/configuration/recording_rules/)：将跨 100 个 POP 的细粒度计数器定时预聚合成洲级与业务域级指标，降低大屏实时查询开销。
- 禁止无界字段进入索引标签：凡涉及 `client_ip`、`request_id`、`trace_id`、`user_id`、`raw_url` 等无界高基数字段，均不得进入 TSDB 指标或 Loki 流标签。这些明细只能存放在结构化日志正文与冷归档 Parquet 列中，借助 ClickHouse 或 Athena 按需扫描下钻。

---

## 第 2 章 · 实时日志推送背压隔离、磁盘环形缓冲与四大传输通道选型

海量日志带来的另一类高危故障是反向阻塞主业务。在多起全球 CDN 与自建边缘 POP 事故中，初始诱因仅是中心 Kafka 集群磁盘满或跨洲专线抖动，却沿着同步日志推送管道逐级回传背压。结果是原本健康的边缘代理 Worker 线程池或内存被耗尽，进而引发全网业务 `503`。

### 2.1 算例 3：单 POP 断连续航测算：256 MiB 内存队列仅能支撑 21.8 秒

考察一座区域大型边缘 POP，以向区域对象存储或中心集群直推全量归档日志流作为最坏压力基准。该节点承载 `100,000 req/s`（10 万 QPS），单条原始日志 `800 B`。经 Zstd L3（`6.5×`）压缩后，每秒净产率为 `12.31 MB/s`，按 `1 MiB = 1,048,576 B` 折合 `11.74 MiB/s`。一旦下游消费端（如 Kafka Broker [[14]](https://kafka.apache.org/documentation/)、ClickHouse 或 OTel Collector [[6]](https://opentelemetry.io/docs/collector/resiliency/)）不可达或严重限流，边缘本地日志代理能支撑多久不丢报错、不耗尽内存？若管道在常态下已开启第 3 章的 `~1%` 分层采样，续航时间会按采样倒数同比放大数十倍。

用 `calc/18.py` 的 `model3_push_backpressure_buffer_runway` 测算四种缓冲架构的断连续航时长。第 4 档按两阶段累加：前 `50%` 即 `25 GiB` 按全速 `11.74 MiB/s` 填满，耗时 `36.4 min`。触及 `50%` 水位后自动将 `2xx` 采样归零，仅保留 `2%` 异常日志；剩余 `25 GiB` 按 `0.25 MB/s` 持续写入 `30.3 h`，合计 `1,853.9 min = 30.9 h`：

| 边缘日志代理缓冲与降级策略 | 降级/净写入速率 | 中心断连可扛时长（秒） | 中心断连可扛时长（分钟/小时） | 抗故障能力评估 |
|---|---:|---:|---:|---|
| 256 MiB 纯内存队列（无磁盘缓冲） | 12.31 MB/s | 21.8 s | 0.4 min | 极脆；一次中心滚动重启即爆队列触发丢包或阻塞 |
| 2 GiB 纯内存队列（无磁盘缓冲） | 12.31 MB/s | 174.5 s | 2.9 min | 仅吸收短暂网络闪断，扛不住常规集群切换 |
| 50 GiB 本地 NVMe 持久化磁盘缓冲（全量） | 12.31 MB/s | 4,362.1 s | 72.7 min（1.2 h） | 从容扛过中心集群主备切换、升级与短时海缆抖动 |
| 50 GiB NVMe + 50% 水位触发 2% 应急降级 | 0.25 MB/s（后半程） | 111,232.9 s | 1,853.9 min（30.9 h） | 前 25 GiB 撑 36.4 min、后 25 GiB 撑 30.3 h 零丢 5xx |

![单 POP 断连续航：256 MiB 内存撑 21.8 秒，50 GiB 盘缓冲降级扛 30.9 小时](assets/18-edge-log-pipeline-sampling-cost/fig-04.svg)

图 4 表明，单纯调大内存 `sending_queue` 无法抵御中心集群故障。在十万 QPS 单 POP 全量吞吐下，即便给 Fluent Bit 的 `Mem_Buf_Limit` [[8]](https://docs.fluentbit.io/manual/administration/backpressure) 或 OpenTelemetry Collector 批处理队列分配 `2 GiB` 内存，也只能撑 `2.9 分钟`。而一次真实的中心集群故障转移、跨洲路由收敛或磁盘扩容通常需要 `15–45 分钟`。

### 2.2 非阻塞旁路、三档水位降级与恢复期防踩踏限速

![边缘实时日志推送背压隔离链路：独立旁路、持久化盘缓冲与三档熔断降级](assets/18-edge-log-pipeline-sampling-cost/fig-05.svg)

要避免可观测管道拖累主业务，需按图 5 建立四道隔离与降级防线：
- 第一道防线（主业务零阻塞旁路隔离）：边缘代理（NGINX/Envoy/自研代理）严禁同步写跨网 TCP 日志插座，也不得在共享同步锁内直写无缓冲磁盘。访问日志应投递至进程内无锁环形缓冲或独立 Unix Domain Socket（配 `O_NONBLOCK` 丢弃策略），由独立的本地边车代理异步消费，例如 Vector [[7]](https://vector.dev/docs/reference/configuration/global-options/)、Fluent Bit [[8]](https://docs.fluentbit.io/manual/administration/backpressure) 或 OTel Collector [[6]](https://opentelemetry.io/docs/collector/resiliency/)。边车进程僵死或队列触顶时，主业务线程原子自增 `edge_log_dropped_total` 指标并丢弃低优 2xx 日志，不阻塞线上请求。
- 第二道防线（50 GiB 独立分区 NVMe 持久化盘缓冲）：为边缘日志代理挂载独立目录或独立配额的本地 NVMe 磁盘作为持久化 FIFO 缓冲。具体实现可用 Vector 的 `buffer.type = "disk"`（DiskV2）或 OTel 的 `file_storage` persistent queue。严禁与根分区 `/` 或边缘 HTTP 缓存目录共用同一无配额挂载点，防止日志写满磁盘后连带破坏节点缓存写入或 SSH 登录。
- 第三道防线（三档水位自动熔断降级）：持续监测本地磁盘缓冲占用水位。水位低于 `50%` 时保持常态流与 Zstd 批传。水位进入 `50%–85%` 区间后，上游采样控制器自动触发应急降级，将正常 2xx 采样率归零，仅保留 `~2%` 的 `5xx`、慢请求与限速 `429` 核心日志，使单 POP 全量归档断连续航从 `72.7 分钟` 延长 `25.5×` 至 `30.9 小时`。水位超过 `85%` 时切入保命模式：Vector 盘缓冲通过 FIFO `drop_newest` 阻断上游反压，上游采样器仅放行限速 5xx；自研环形缓冲可按优先级淘汰旧普通块，同时低带宽聚合指标继续走独立通道保活。
- 第四道防线（恢复期防二次踩踏排空限速）：中心 Kafka 或 ClickHouse 恢复连通时，全球 100 座 POP 本地盘里已积压数十 GiB 日志。若不限速，100 个代理同时全速回灌，会制造常态 `10×–20×` 的写入峰值，再次打垮刚恢复的中心集群，这一机理与 [EDGE-16](./16-offline-first-sync-conflict.md) 的离线队列回放风暴一致。工程解法是在边缘代理 Sink 侧强制配置令牌桶排空限速（单节点上限不超过常态发送速率的 `2×` 并加随机抖动），同时将实时 `5xx` 异常流与历史积压归档流拆分为两个独立 Sink，防止实时告警被积压队列头阻塞。

### 2.3 四大边缘可观测传输通道选型对照

在混合使用商业 CDN（见 [EDGE-03](./03-multi-cdn-orchestration.md)）与自建 POP 的架构中，不同厂商的日志通道在延迟、采样灵活性、压缩与计费模型上差异明显。图 6 对比了 Cloudflare Logpush [[1]](https://developers.cloudflare.com/logs/logpush/)、Fastly Streaming Logs [[2]](https://www.fastly.com/documentation/guides/integrations/streaming-logs/)、AWS CloudFront Real-Time Logs [[3]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/real-time-logs.html) [[4]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/AccessLogs.html) 与自建 OTel/Vector 管道的定位：

![四大边缘可观测传输通道（Logpush / Fastly / CloudFront RT / OTel）选型对照](assets/18-edge-log-pipeline-sampling-cost/fig-06.svg)

图 6 的核心选型原则是不要用单一日志管道同时承接秒级告警与 365 天全量合规审计。以 AWS CloudFront 为例，Real-Time Logs 可在数秒内将采样日志推入 Kinesis Data Streams，但按每百万条日志行计费；在千万 QPS 站点上开启 `100%` 采样会迅速推高月度费用。更合理的架构是拆为快慢双轨。快轨使用边缘低基数指标加分层采样实时流，如 CloudFront RT 低采样过滤或 Fastly/Vector 实时异常流，支撑秒级监控与排障。慢轨使用批量标准日志，如 Cloudflare Logpush 或 CloudFront Standard Logs v2 [[4]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/AccessLogs.html)，直写同洲区域对象存储承接温冷归档。

---

## 第 3 章 · 分层动态采样算术与 365 天冷热分层 Parquet 存储 TCO

控制住跨洲传输与推送背压之后，决定可观测预算能否长期可控的还有两道算术题：第一，如何设计采样策略，在压缩成本的同时保住故障排障证据；第二，如何对已落盘的压缩日志做冷热分层，压低 365 天合规留存的存储支出。

### 3.1 算例 4：均匀 1% 头部采样与自适应分层动态采样的召回率对比

设全球边缘集群的常态请求构成如下：`99.0%` 为正常快响应（2xx/3xx 且耗时达标）、`0.5%` 为客户端 4xx 或 WAF/Bot 拦截、`0.3%` 为高延迟慢请求（`TTFB > 1 s` 或回源穿透）、`0.2%` 为服务端 5xx 或上游超时故障。用 `calc/18.py` 的 `model4_tiered_dynamic_sampling_recall_cost` 定量对比四种采样策略的总日志留存占比与 5xx 故障证据召回率：

| 边缘日志采样策略 | 总日志留存占比 | 5xx 故障证据召回率 | 相对全量成本压降倍率 | 排障工程价值评估 |
|---|---:|---:|---:|---|
| 全量 100% 留存（无采样） | 100.00% | 100.0% | 1.0× | 证据完备，但千万 QPS 下传输与索引成本不可承受 |
| 全网均匀 1% 头部采样 | 1.00% | 1.0% | 100.0× | 99% 的关键 5xx 报错被随机丢弃，长尾低频缺陷无法复现 |
| 分层静态采样（2xx 1% / 4xx 10% / 慢 50% / 5xx 100%） | 1.39% | 100.0% | 71.9× | 仅比 1% 多留 0.39% 日志，5xx 故障召回率提升至 100% |
| 自适应动态采样（常态 2xx 0.5% / 4xx 5% / 慢 50% / 5xx 100%） | 0.87% | 100.0% | 114.9× | 比均匀 1% 更省成本，且单 POP 异常时自动提档保上下文 |

![均匀 1% 采样丢掉 99% 致命 5xx，分层动态采样仅留 0.87% 却保 100% 召回](assets/18-edge-log-pipeline-sampling-cost/fig-07.svg)

图 7 说明了均匀头部采样的核心缺陷：系统把 `99%` 的采样额度耗费在重复的 `200 OK` 静态资源命中日志上，却将排障最依赖的 `99%` 的 `502`/`504` 现场随机丢弃。边缘代理处理完单个请求吐出访问日志时，状态码与总耗时均已确定，天然具备零缓冲内存开销的准尾部结果判定能力，这与 OpenTelemetry 尾部基于结果判定 [[5]](https://opentelemetry.io/docs/concepts/sampling/) 及 Datadog 索引排除过滤器 [[15]](https://docs.datadoghq.com/logs/log_configuration/indexes/) 的思路一致。具体落地包含三项机制：
- 按结果分层：常态下 `5xx`（含上游超时与 TLS 异常）强制 `100%` 留存，慢请求（`> 1 s`）留存 `50%`，`4xx`（含 `429` 限流与 WAF 拦截）留存 `5%`，普通 `2xx/3xx` 快请求留存 `0.5%`。综合留存占比压至 `0.87%`，低于均匀 `1%` 采样，成本压降 `114.9×`。
- 基于 `trace_id` 的确定性一致性哈希采样：在多跳边缘链路（Edge POP → Origin Shield → 源站）中，若每一跳独立用 `random.random()` 抽 `0.5%`，正常请求三跳全中的联合概率仅剩 $`0.005^3 = 1.25 \times 10^{-7}`$。正确做法是对 W3C `traceparent` 中的 `trace_id` 做确定性哈希（如 `blake2b` 取前 8 字节映射到 `[0, 1)`）并与采样阈值比较，保证多跳同采或同弃。对于缺失或空字符串 `trace_id`，必须退回随机 UUID，避免所有无追踪头请求落入同一哈希桶。
- 单 POP 故障自适应提档与速率封顶：当滑动窗口检测到某个 POP 的 5xx 比例突破 `2%` 时，仅对该故障 POP 将 `2xx` 采样率从 `0.5%` 临时提档至 `5%`，持续 10 分钟后自动回落，以便排障人员对照同期正常请求的缓存键与上游路由，且各 POP 状态严格隔离。同时须为每类分层设置绝对速率上限（例如单 POP 5xx 日志上限 `5,000 条/秒`），防止全站 503 故障时 `100%` 异常留存冲垮日志管道；触发封顶后总量统计应以独立低基数指标为准，避免截断样本扭曲日志加权核算。

### 3.2 算例 5：365 天合规留存的热/温/冷三层架构与 Parquet 列式压缩 TCO

经过分层采样与 Zstd 压缩后，大规模业务每月仍会沉淀可观的日志存量，包括 100% 异常流、安全审计流与采样基线流。设平台每 30 天新增 `100 TB`（日均 `3.333 TB/day`）流式 Zstd 压缩边缘日志，合规审计要求保留 `365 天`，稳态满载总存量为 `1,216.67 TB`。

线上查询分布高度偏斜：`95%` 以上的实时排障与指标下钻仅访问最近 `7 天` 数据；`4%` 的周/月度复盘与安全溯源访问 `8–30 天` 数据；其余 `335 天` 历史日志一年仅在监管审计或偶发安全调查时按需扫描少数几次。按云存储公开标杆定价 [[19]](https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-transition-general-considerations.html)，热索引集群 SSD 含双副本与索引元数据约 `$0.25/GB·月`（`$250/TB·月`），对象存储标准温层约 `$0.023/GB·月`（`$23/TB·月`），冷归档层约 `$0.004/GB·月`（`$4/TB·月`）。将超过 7 天的行式 JSON-Zstd 批转为列式 Apache Parquet + Zstd [[20]](https://parquet.apache.org/docs/file-format/data-pages/compression/) 后，借助 POP、状态码、域名、路由模板等低基数重复列的字典与 RLE 编码，可在 Zstd 基础上再获 `2.0×` 压缩，并使按列查询扫描字节数降低 `10×` 以上。用 `calc/18.py` 的 `model5_hot_warm_cold_log_storage_tco` 测算 365 天稳态成本：

| 365 天边缘日志冷热分层架构（100 TB/30 天基准） | 满载稳态月成本 | 年化存储 TCO | 较全热节省比例 | 较全热压降倍率 |
|---|---:|---:|---:|---:|
| 方案 A：365 天全热 SSD 索引集群（无分层） | `$304,167`/月 | `$3,650,000`/年 | 0.0% | 1.0× |
| 方案 B：热 30 天 + 温对象存储 335 天（行式 Zstd） | `$50,683`/月 | `$608,200`/年 | 83.3% | 6.0× |
| 方案 C：热 7 天 + 温 23 天 + 冷 335 天（Parquet 2×） | `$8,948`/月 | `$107,380`/年 | 97.1% | 34.0× |

![365 天边缘日志冷热分层叠加 Parquet 压缩，年化存储 TCO 直降 97.1%](assets/18-edge-log-pipeline-sampling-cost/fig-08.svg)

图 8 显示了冷热分层的成本差异。在 `100 TB/30 天` 规模下，可将架构从全年全热改为三层存储。热层 7 天留在 ClickHouse/OpenSearch SSD 本地 TTL，温层 23 天落入 S3 Standard Parquet。冷层 335 天由对象存储 Lifecycle 在入桶满 23 天后自动转入 S3 Glacier Parquet，满 358 天到期清理。这一改造将年化存储支出从 `$3,650,000` 压降 `97.1%` 至 `$107,380`，年省超过 `354 万美元`。工程落地需注意文件粒度：Parquet 文件应按时间与区域分区并合并为 `128–512 MiB` 的大对象，避免每分钟写入大量几十 KiB 的小文件，否则对象存储的 `PUT` 请求费与元数据打开开销会抵消冷存收益。

---

## 第 4 章 · 边缘日志背压缓冲管道、动态采样控制器与阻塞故障推演

### 4.1 实现 1：Vector 边缘日志聚合、低基数规整、NVMe 磁盘缓冲与 Zstd 限速回传配置（TOML）

以下生产级 Vector（Datadog 开源 Rust 观测管道）[[7]](https://vector.dev/docs/reference/configuration/global-options/) 配置模板用于自建边缘 POP 节点，已按 Vector v0.4x Schema 与 VRL 静态类型规则校验。配置包含三项关键约束。第一，通过独立目录挂载 `50 GiB` NVMe 持久化盘缓冲（`buffer.type = "disk"` 对应 DiskV2），并设置 `when_full = "drop_newest"` 阻断下游反压。第二，将业务指标拆分为路由模板与 Top-N 运营商 ASN 两条独立低基数计数器，避免 6 标签全笛卡尔积膨胀，同时接入 `internal_metrics` 监控缓冲水位与丢弃计数。第三，VRL 拦截空字符串 `trace_id`（回退 `uuid_v4()`）并用 `to_int!(crc(tid))` 解析；HTTP Sink 使用 `encoding.codec = "json"`、`framing.method = "newline_delimited"` 与 `compression = "zstd"`，并按采样后常态流量配齐 `2×` 恢复期排空限速。

```toml
# /etc/vector/edge-pop-pipeline.toml — 边缘 POP 旁路采集、低基数双指标、NVMe 缓冲与 Zstd 限速回传
data_dir = "/mnt/nvme-obs-buffer/vector"  # 必须挂载独立分区/配额，严禁与 / 或缓存盘共享空间

[sources.edge_access_uds]
type = "socket"
mode = "unix_datagram"
path = "/run/edge-proxy/access-log.sock"  # unix_datagram 无顶层 max_length，受内核 SO_RCVBUF 约束；反代非阻塞写

[sources.vector_internal]
type = "internal_metrics"
scrape_interval_secs = 10                 # 暴露 buffer 占用、discarded_events 等核心背压可观测指标

[transforms.parse_and_normalize]
type = "remap"
inputs = ["edge_access_uds"]
source = '''
  . = parse_json!(.message)
  status = to_int!(.status)
  .status_class = if status >= 500 { "5xx" } else if status == 499 { "499" } else if status >= 400 { "4xx" } else if status >= 300 { "3xx" } else { "2xx" }
  # 严格路径模板化：消除数字 ID 与随机扫描路径，守住 TSDB 低基数红线
  raw_path = to_string(.path) ?? "/"
  .route = if starts_with(raw_path, "/api/v1/items/") {
    "/api/v1/items/:id"
  } else if starts_with(raw_path, "/assets/") {
    "/assets/:file"
  } else if raw_path == "/" || raw_path == "/healthz" {
    raw_path
  } else {
    "unmatched"
  }
  top_asns = ["AS15169", "AS13335", "AS4134", "AS4837", "AS7922"]
  asn_str = to_string(.client_asn) ?? "OTHER"
  .asn_bucket = if includes(top_asns, asn_str) { asn_str } else { "OTHER" }
  .is_slow = (to_float(.ttfb_ms) ?? 0.0) >= 1000.0
'''

# 轨道 A：拆分为「路由维度」与「运营商 ASN 维度」两条低基数全量指标，避免 6 标签全笛卡尔积膨胀
[transforms.edge_low_card_metrics]
type = "log_to_metric"
inputs = ["parse_and_normalize"]
[[transforms.edge_low_card_metrics.metrics]]
type = "counter"
field = "status_class"
name = "edge_requests_by_route_total"
tags.pop = "{{pop}}"
tags.status_class = "{{status_class}}"
tags.proto = "{{proto}}"
tags.cache_status = "{{cache_status}}"
tags.route = "{{route}}"
[[transforms.edge_low_card_metrics.metrics]]
type = "counter"
field = "status_class"
name = "edge_requests_by_asn_total"
tags.pop = "{{pop}}"
tags.status_class = "{{status_class}}"
tags.asn_bucket = "{{asn_bucket}}"

[sinks.prometheus_exporter]
type = "prometheus_exporter"
inputs = ["edge_low_card_metrics", "vector_internal"]
address = "127.0.0.1:9598"

# 轨道 B：按状态码与耗时分层采样（5xx 100% / 慢请求 50% / 4xx 5% / 2xx 0.5%），拦截空 trace_id
[transforms.stratified_sampler]
type = "remap"
inputs = ["parse_and_normalize"]
source = '''
  raw_tid = string(.trace_id) ?? ""
  tid = if is_empty(raw_tid) { uuid_v4() } else { raw_tid }
  # crc() 返回非负十进制整数字符串；用 to_int!() 解析并取模 [0, 10000) 保证跨跳一致性
  bucket = mod(to_int!(crc(tid)), 10000)
  keep = if .status_class == "5xx" {
    .sample_weight = 1.0
    true
  } else if .is_slow == true {
    .sample_weight = 2.0
    bucket < 5000
  } else if .status_class == "4xx" || .status_class == "499" {
    .sample_weight = 20.0
    bucket < 500
  } else {
    .sample_weight = 200.0
    bucket < 50
  }
  if !keep { abort }
'''

# 轨道 B 出口：独立 50 GiB NVMe 持久化缓冲 + Zstd 压缩 + 恢复期防踩踏令牌桶限速
[sinks.regional_log_ingest]
type = "http"
inputs = ["stratified_sampler"]
uri = "https://log-ingest-eu.example-telemetry.net/v1/edge-logs"
encoding.codec = "json"
framing.method = "newline_delimited"
compression = "zstd"
batch.max_bytes = 2097152          # 2 MiB 未压缩批次（经 6.5x Zstd 压缩后约 320 KiB/请求）
batch.timeout_secs = 5
request.concurrency = 4
request.rate_limit_duration_secs = 1
request.rate_limit_num = 1         # 单 POP 排空上限 2 MiB/s 未压缩（约 0.31 MiB/s 压缩，约为 0.87% 采样常态的 ~2.8x）
buffer.type = "disk"
buffer.max_size = 53687091200      # 50 GiB 本地 NVMe DiskV2 FIFO 持久化缓冲
buffer.when_full = "drop_newest"   # 极端满载宁丢新日志绝不反向阻塞源头 UDS 与主业务
```

### 4.2 实现 2：边缘单 POP 隔离分层动态采样与三档背压降级控制器（Python）

对于自研边缘日志代理或网关 Sidecar，下面这份纯 Python 标准库控制器实现了线程安全的采样与背压状态机。其核心逻辑包括四部分：按 `event.pop` 隔离滑动窗口 5xx 自动提档；空 `trace_id` 退回随机 UUID；5xx 绝对速率封顶并标注 `rate_capped`；以及三档磁盘水位降级，且降级期 429 保持低采样加限速，防止限流事件反推日志量放大。

```python
#!/usr/bin/env python3
"""Thread-safe per-POP edge log governor: deterministic stratified sampling, isolated 5xx auto-boost, and 3-tier backpressure shedding."""
from __future__ import annotations

import hashlib
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field


@dataclass(frozen=True)
class AccessLogEvent:
    trace_id: str
    status: int
    ttfb_ms: float
    pop: str


@dataclass(frozen=True)
class SampleDecision:
    keep: bool
    sample_weight: float
    tier_reason: str
    rate_capped: bool = False


@dataclass
class _PopWindowState:
    recent_outcomes: deque[int] = field(default_factory=lambda: deque(maxlen=2000))
    recent_5xx_sum: int = 0
    boost_until: float = 0.0
    sec_epoch: int = 0
    sec_5xx_kept: int = 0
    sec_429_kept: int = 0


class EdgeLogGovernor:
    """结合单 POP 隔离故障提档、确定性采样、雪崩速率封顶与三档水位背压降级的边缘日志治理器。"""

    def __init__(
        self,
        max_5xx_per_sec: int = 5000,
        max_429_per_sec: int = 500,
        spike_5xx_ratio: float = 0.02,
        boost_duration_s: float = 600.0,
        window_size: int = 2000,
    ) -> None:
        self._lock = threading.Lock()
        self._max_5xx_per_sec = max_5xx_per_sec
        self._max_429_per_sec = max_429_per_sec
        self._spike_5xx_ratio = spike_5xx_ratio
        self._boost_duration_s = boost_duration_s
        self._window_size = window_size
        self._pop_states: dict[str, _PopWindowState] = {}
        self._buffer_fill_ratio = 0.0  # 由后台盘监控线程刷新 [0.0, 1.0]

    def update_buffer_fill_ratio(self, fill_ratio: float) -> None:
        with self._lock:
            self._buffer_fill_ratio = min(1.0, max(0.0, fill_ratio))

    @staticmethod
    def _deterministic_unit(trace_id: str) -> float:
        """对非空 trace_id 做确定性哈希映射到 [0, 1)；缺失/空串安全退回随机 UUID 防止全撞同桶。"""
        effective_id = trace_id.strip() if trace_id else ""
        if not effective_id:
            effective_id = uuid.uuid4().hex
        digest = hashlib.blake2b(effective_id.encode("utf-8"), digest_size=8).digest()
        return int.from_bytes(digest, "big") / float(1 << 64)

    def _get_pop_state_locked(self, pop: str) -> _PopWindowState:
        st = self._pop_states.get(pop)
        if st is None:
            st = _PopWindowState(recent_outcomes=deque(maxlen=self._window_size))
            self._pop_states[pop] = st
        return st

    def _record_outcome_locked(self, st: _PopWindowState, is_5xx: bool, now: float) -> bool:
        if len(st.recent_outcomes) == st.recent_outcomes.maxlen:
            st.recent_5xx_sum -= st.recent_outcomes[0]
        val = 1 if is_5xx else 0
        st.recent_outcomes.append(val)
        st.recent_5xx_sum += val
        if len(st.recent_outcomes) >= 200:
            if (st.recent_5xx_sum / len(st.recent_outcomes)) >= self._spike_5xx_ratio:
                st.boost_until = max(st.boost_until, now + self._boost_duration_s)
        return now < st.boost_until

    def decide(self, event: AccessLogEvent, now: float | None = None) -> SampleDecision:
        ts = time.monotonic() if now is None else now
        is_5xx = event.status >= 500
        is_429 = event.status == 429
        is_4xx = 400 <= event.status < 500
        is_slow = event.ttfb_ms >= 1000.0
        u = self._deterministic_unit(event.trace_id)

        with self._lock:
            st = self._get_pop_state_locked(event.pop)
            boosted = self._record_outcome_locked(st, is_5xx, ts)
            fill = self._buffer_fill_ratio

            sec = int(ts)
            if sec != st.sec_epoch:
                st.sec_epoch = sec
                st.sec_5xx_kept = 0
                st.sec_429_kept = 0

            # 水位 >= 85%：极危保命，仅保留限速后的 5xx（其余全丢，指标独立保活）
            if fill >= 0.85:
                if is_5xx:
                    if st.sec_5xx_kept < self._max_5xx_per_sec:
                        st.sec_5xx_kept += 1
                        capped = st.sec_5xx_kept >= self._max_5xx_per_sec
                        return SampleDecision(True, 1.0, "critical_shed_5xx_only", rate_capped=capped)
                    return SampleDecision(False, 0.0, "critical_shed_5xx_cap", rate_capped=True)
                return SampleDecision(False, 0.0, "critical_shed_drop")

            # 水位 50%–85%：应急降级，2xx 归零，保留限速 5xx、慢请求 50%、429 压至 2% 且限速防限流风暴放大
            if fill >= 0.50:
                if is_5xx:
                    if st.sec_5xx_kept < self._max_5xx_per_sec:
                        st.sec_5xx_kept += 1
                        capped = st.sec_5xx_kept >= self._max_5xx_per_sec
                        return SampleDecision(True, 1.0, "degraded_5xx", rate_capped=capped)
                    return SampleDecision(False, 0.0, "degraded_5xx_cap", rate_capped=True)
                if is_slow:
                    return SampleDecision(True, 2.0, "degraded_slow_50pct") if u < 0.50 else SampleDecision(False, 0.0, "degraded_slow_drop")
                if is_429 and u < 0.02 and st.sec_429_kept < self._max_429_per_sec:
                    st.sec_429_kept += 1
                    return SampleDecision(True, 50.0, "degraded_429_2pct")
                return SampleDecision(False, 0.0, "degraded_drop_non_critical")

            # 水位 < 50%：常态单 POP 自适应分层采样（故障提档期仅该 POP 2xx 由 0.5% 抬至 5.0%）
            if is_5xx:
                if st.sec_5xx_kept < self._max_5xx_per_sec:
                    st.sec_5xx_kept += 1
                    capped = st.sec_5xx_kept >= self._max_5xx_per_sec
                    return SampleDecision(True, 1.0, "normal_5xx_100pct", rate_capped=capped)
                return SampleDecision(False, 0.0, "normal_5xx_rate_cap", rate_capped=True)
            if is_slow:
                return SampleDecision(True, 2.0, "normal_slow_50pct") if u < 0.50 else SampleDecision(False, 0.0, "normal_slow_drop")
            if is_4xx:
                return SampleDecision(True, 20.0, "normal_4xx_5pct") if u < 0.05 else SampleDecision(False, 0.0, "normal_4xx_drop")

            rate_2xx = 0.05 if boosted else 0.005
            tag = "boosted_2xx_5pct" if boosted else "normal_2xx_0.5pct"
            if u < rate_2xx:
                return SampleDecision(True, round(1.0 / rate_2xx, 1), tag)
            return SampleDecision(False, 0.0, "normal_2xx_drop")
```

### 4.3 【示意】算例推演：跨洲日志中心维护阻塞边缘 POP 主业务过程

将算例 1、3、4 串成一次示意推演，展示可观测背压如何向上游扩散（本节基于前文模型构造，不指向任何特定真实机构）：

- 14:00:00（中心日志集群专线抖动与 Kafka 写入限流）：某全球平台将 80 座海外边缘 POP 的实时访问日志未经采样，直接通过同步 TCP syslog/HTTP 推向北美中心 Kafka 集群。每台边缘代理仅配 `256 MiB` 纯内存发送队列，未启用磁盘缓冲。当日 14:00，跨太平洋海缆检修叠加中心 Kafka 磁盘压缩，写入延迟从 `50 ms` 升至 `12 s`。
- 14:00:22（内存缓冲填满并反向阻塞主代理 Worker）：按算例 3，承压 `10 万 QPS` 的新加坡边缘 POP 在 `21.8 秒` 内填满 `256 MiB` 内存队列。由于边缘代理采用同步阻塞式 TCP 日志插件且未配 `drop_newest` 断路器，工作线程在处理完用户请求后阻塞在等待日志 Socket 可写。30 秒内所有 Worker 连接槽耗尽，原本健康的新加坡与东京 POP 开始返回大面积 `503` 与连接超时，一次本应无感的中心日志维护演变为亚太区 P0 故障。
- 14:35:00（恢复期二次过载）：运维重启中心 Kafka 集群后，未限速的边缘积压重传集中涌向中心，Kafka 恢复 4 分钟即再次因 CPU 满载不可用。
- 复盘后的四项改造：第一，改用实现 1 的非阻塞本地 UDS 旁路与独立分区 `50 GiB` NVMe 持久化磁盘缓冲（`when_full = "drop_newest"`），把单节点全量归档断连续航从 `21.8 秒` 延至 `72.7 分钟`，叠加 `50%` 水位应急降级后延至 `30.9 小时`。第二，上线实现 2 的单 POP 隔离分层动态采样与 Zstd L3 压缩，在亚太、欧洲、北美就地写对象存储 Parquet 冷归档，中心只收聚合指标与 `100%` 异常流，将月度跨洲传输费压降超过 `300×`。第三，在边缘代理 Sink 侧加装 `request.rate_limit_num` 恢复期排空令牌桶限速。第四，建立“可观测总成本不超过边缘总支出 `5%`”与“断连注入演练零影响主流量”两项上线门禁。

![边缘海量日志与指标治理上线前六项架构门禁](assets/18-edge-log-pipeline-sampling-cost/fig-09.svg)

图 9 汇总了边缘日志与指标治理体系上线前的六项架构门禁，落地验证命令见第 5 章 Runbook。

---

## 第 5 章 · 边缘日志背压、高基数与冷热归档验收 Runbook

边缘可观测管道须在中心失联、恶意扫描与恢复重放三类异常工况下压测通过，方可投产。以下 12 项 Runbook 应在上线前逐条验收。

- [ ] **#1 实测演练中心日志集群断网 15 分钟，验证主业务 P99 延迟与可用性零受影响**：在压测边缘 POP 上阻断日志目标端口与全部解析 IPv4/IPv6 地址，并用 `-I OUTPUT 1` 置于首条以同步拦截已建连 keep-alive 长连接，演练结束立即 `-D` 清理。持续压测主业务 15 分钟，确认 `200 OK` 零下跌、本地 NVMe 缓冲平稳增长且未占用根分区 `/`。
  ```bash
  # 在隔离测试 POP 注入出站阻断（优先拦截至所有已解析 IPv4/IPv6，演练完用 -D 清理）
  for ip in $(dig +short A log-ingest-eu.example-telemetry.net); do sudo iptables -I OUTPUT 1 -d "$ip" -p tcp --dport 443 -j DROP; done
  for ip6 in $(dig +short AAAA log-ingest-eu.example-telemetry.net); do sudo ip6tables -I OUTPUT 1 -d "$ip6" -p tcp --dport 443 -j DROP; done
  df -h / /mnt/nvme-obs-buffer && curl -sS http://127.0.0.1:9598/metrics | grep -E 'edge_requests_by_|vector_buffer_'
  ```
- [ ] **#2 验证边缘代理磁盘缓冲独立挂载配额与 `when_full = "drop_newest"` 生效**：向测试 POP 灌入超出缓冲上限的模拟日志流。确认写满配额时代理立即丢弃新低优日志并暴露丢弃计数指标，进程内存平稳无 OOM，宿主机其他服务与 HTTP 缓存盘不受影响。
- [ ] **#3 实测三档水位自动降级与恢复期排空限速，防止二次过载**：缓冲水位跨过 `50%` 时，确认 `2xx` 采样自动归零，仅留限速 `5xx`、慢请求与低采样 `429`。恢复中心连通后，用 `iftop` 或 `sar -n DEV` 实测单 POP 回灌带宽严格低于令牌桶上限，且独立通道的实时异常流不被积压队列阻塞。
- [ ] **#4 审计 Prometheus / Loki 全量边缘指标标签基数，清零无界动态标签**：拉取线上 TSDB 基数 Top-20 榜单，必须带 `?limit=20` 并完整解析 `labelValueCountByLabelName` 与 `seriesCountByMetricName`，切忌用 `| head` 截断。确认边缘指标均不含 `url_path`、`query`、`client_ip`、`user_id`、`request_id` 等无界字段，单集群总活跃时间序列控制在预算上限内（如 `< 50 万` 条）。
  ```bash
  curl -sS "http://prometheus.example.internal:9090/api/v1/status/tsdb?limit=20" | python3 -c "import sys,json; d=json.load(sys.stdin)['data']; print('top_metrics:', d['seriesCountByMetricName'][:10]); print('top_labels:', d['labelValueCountByLabelName'][:10])"
  ```
- [ ] **#5 注入 10 万条随机 404 扫描 URL 压测路径模板化约束**：向边缘测试节点发送带随机 UUID 路径与随机 Query 参数的 404 请求，核实指标侧 `route` 标签全部折叠为 `"unmatched"`，新增活跃时间序列数为 `0`。
- [ ] **#6 校验多跳 TraceID 确定性哈希采样一致性**：在同一非空 `trace_id` 下连续穿透 Edge POP、Origin Shield 与源站测试路由，验证普通 2xx 采样命中与丢弃在三跳间 100% 一致。同时构造 1,000 条空 `trace_id` 请求，确认落盘比例贴近目标采样率而非全留或全丢。
- [ ] **#7 校验分层采样下 `5xx` 100% 召回、单 POP 提档隔离与大故障速率封顶**：在测试 POP A 注入 `100` 条 `502`/`504` 请求，确认 `100/100` 全量留存且健康 POP B 的 `2xx` 采样率不受波及。随后注入 `20,000 QPS` 全量 `503`，确认 `max_5xx_per_sec` 封顶生效并触发 `rate_capped` 标记。
- [ ] **#8 校验边缘 Zstd 压缩比、批次大小与 CPU 开销平衡**：检查 Vector 或 Fluent Bit 线上监控，确认平均批次压缩比达到 `5×–8×`（单批聚合 `2–4 MiB`、超时 `5 s`），日志代理在峰值 QPS 下的 CPU 占用低于整机算力的 `5%`。
- [ ] **#9 审计跨洲日志传输路径，确保普通全量合规日志就地写入区域对象存储**：核查欧洲、亚太、美洲三大区域 POP 的日志目标桶地域配置，确认普通合规访问日志全部写入同洲对象存储（零跨洲传输费），仅低基数指标与 `100%` 异常流跨洲汇总。
- [ ] **#10 核验热索引 7 天 TTL、对象存储 23+335 天 Lifecycle 规则与 Parquet 文件大小**：核对热索引集群（ClickHouse/OpenSearch）的 7 天分区过期 TTL 配置，以及对象存储桶 Lifecycle 策略（温 23 天转 Glacier 冷层、满 358 天即总龄 365 天到期清理）。抽检归档桶 Parquet 对象大小，确认均值位于 `128–512 MiB` 区间，避免碎小文件推高请求费。
  ```bash
  aws s3api get-bucket-lifecycle-configuration --bucket edge-logs-eu-archive
  aws s3api list-objects-v2 --bucket edge-logs-eu-archive --prefix "dt=2026-12-01/" --max-items 50 --query 'Contents[].Size'
  ```
- [ ] **#11 核验采样权重还原与边缘指标口径一致性**：对比边缘低基数指标 `edge_requests_by_route_total` 与采样日志经 `sample_weight` 加权求和的估算总量，在非 `rate_capped` 稳态窗口下验证偏差 `< 5%`。同时核查报表未把未加权采样日志数直接当作真实 QPS。
- [ ] **#12 月度可观测 FinOps 成本巡检（守住 3%–5% 上限）**：按月核算边缘日志跨洲传输费、实时推送行费（如 CloudFront RT）、热索引集群资源费与冷存储费之和，计算其占全球边缘/CDN 总支出的比例。单月超过 `5%` 或环比上升 `> 20%` 时，优先排查新业务是否误开 100% 全量日志或误加高基数标签。

把跨洲传输、标签基数、推送背压与冷热存储四道关口都纳入定量门禁后，边缘可观测支出即可稳定控制在边缘总成本的 `3%–5%` 以内，且不会因中心抖动反向冲击线上流量。控制住可观测成本后，全球边缘网络真正的支出大头在于公网带宽与跨云回源；下一章 [EDGE-19](./19-cdn-95th-billing-egress-finops.md) 将拆解 CDN 95 计费峰值算术、跨云回源出口税与多商成本调度。

---

## 参考文献

[1] Cloudflare. Cloudflare Logpush Documentation (2026) [https://developers.cloudflare.com/logs/logpush/](https://developers.cloudflare.com/logs/logpush/)

[2] Fastly. Real-Time Streaming Logs Documentation (2026) [https://www.fastly.com/documentation/guides/integrations/streaming-logs/](https://www.fastly.com/documentation/guides/integrations/streaming-logs/)

[3] Amazon Web Services. Amazon CloudFront Real-Time Logs Developer Guide (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/real-time-logs.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/real-time-logs.html)

[4] Amazon Web Services. Amazon CloudFront Standard Logs (Access Logs) Developer Guide (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/AccessLogs.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/AccessLogs.html)

[5] OpenTelemetry. Sampling Concepts — Head vs Tail Sampling (2026) [https://opentelemetry.io/docs/concepts/sampling/](https://opentelemetry.io/docs/concepts/sampling/)

[6] OpenTelemetry. OpenTelemetry Collector Resiliency & Backpressure Guide (2026) [https://opentelemetry.io/docs/collector/resiliency/](https://opentelemetry.io/docs/collector/resiliency/)

[7] Datadog Vector. Vector Observability Pipeline Configuration Reference (2026) [https://vector.dev/docs/reference/configuration/global-options/](https://vector.dev/docs/reference/configuration/global-options/)

[8] Fluent Bit. Backpressure & Storage Buffering Manual (2026) [https://docs.fluentbit.io/manual/administration/backpressure](https://docs.fluentbit.io/manual/administration/backpressure)

[9] Prometheus. Metric and Label Naming Best Practices (2026) [https://prometheus.io/docs/practices/naming/](https://prometheus.io/docs/practices/naming/)

[10] Prometheus. Data Model — Time Series and Cardinality (2026) [https://prometheus.io/docs/concepts/data_model/](https://prometheus.io/docs/concepts/data_model/)

[11] Prometheus. Recording Rules Configuration Guide (2026) [https://prometheus.io/docs/prometheus/latest/configuration/recording_rules/](https://prometheus.io/docs/prometheus/latest/configuration/recording_rules/)

[12] Y. Collet & M. Kucherawy (IETF). RFC 8878: Zstandard Compression and the 'application/zstd' Media Type (2021) [https://datatracker.ietf.org/doc/html/rfc8878](https://datatracker.ietf.org/doc/html/rfc8878)

[13] Meta (Facebook). Zstandard (zstd) Real-Time Compression Algorithm & Benchmarks (2026) [https://facebook.github.io/zstd/](https://facebook.github.io/zstd/)

[14] Apache Software Foundation. Apache Kafka Documentation — Producer Batching, Compression & Buffering (2026) [https://kafka.apache.org/documentation/](https://kafka.apache.org/documentation/)

[15] Datadog. Log Indexes, Exclusion Filters & Retention Documentation (2026) [https://docs.datadoghq.com/logs/log_configuration/indexes/](https://docs.datadoghq.com/logs/log_configuration/indexes/)

[16] Grafana Labs. Grafana Loki — Labels and Cardinality Best Practices (2026) [https://grafana.com/docs/loki/latest/get-started/labels/cardinality/](https://grafana.com/docs/loki/latest/get-started/labels/cardinality/)

[17] Amazon Web Services. AWS EC2 & Data Transfer Pricing (2026) [https://aws.amazon.com/ec2/pricing/on-demand/](https://aws.amazon.com/ec2/pricing/on-demand/)

[18] Google Cloud. VPC Network Pricing — Inter-Region & Cross-Continent Transfer (2026) [https://cloud.google.com/vpc/network-pricing](https://cloud.google.com/vpc/network-pricing)

[19] Amazon Web Services. Amazon S3 Lifecycle Transition Considerations & Storage Classes (2026) [https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-transition-general-considerations.html](https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-transition-general-considerations.html)

[20] Apache Software Foundation. Apache Parquet File Format — Data Page Compression (2026) [https://parquet.apache.org/docs/file-format/data-pages/compression/](https://parquet.apache.org/docs/file-format/data-pages/compression/)

[21] OpenTelemetry. OpenTelemetry Protocol (OTLP) Specification (2026) [https://opentelemetry.io/docs/specs/otlp/](https://opentelemetry.io/docs/specs/otlp/)

[22] Google SRE Book (Chapter 6). Monitoring Distributed Systems (2016) [https://sre.google/sre-book/monitoring-distributed-systems/](https://sre.google/sre-book/monitoring-distributed-systems/)

---

上一篇：[EDGE-17｜边缘可观测与经济性｜全球 RUM 与合成拨测体系：真机埋点偏差、地区样本加权、TTFB/LCP 归因与假绿盲区](./17-global-rum-synthetic-observability.md) · [目录](./README.md) · 下一篇：[EDGE-19｜边缘可观测与经济性｜CDN 95 计费与出口税 FinOps：5 分钟峰值算术、跨云回源税、热冷分层与多商成本调度](./19-cdn-95th-billing-egress-finops.md)
