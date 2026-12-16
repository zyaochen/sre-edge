# EDGE-14｜端侧与移动韧性｜端侧重试、熔断与优雅降级：客户端重试风暴、本地退避抖动与首屏静态兜底开关

> 面对偶发弱网丢包，客户端重试能够抬高单次请求成功率；但在服务端过载或边缘闪断期间，百万台终端的无约束同步重试会在数秒内把 2 分钟短时抖动放大成持续 1 小时的级联过载。端侧与边缘协同抗过载依赖四项机制：单一入口层重试配 10% 比例预算、采用 Full Jitter 退避并遵守 `Retry-After`、借助 Google SRE 自适应节流与 gRPC 令牌桶在端侧主动削峰，以及用 `Idempotency-Key` 保护写操作、用预渲染首屏快照与边缘 `stale-if-error` 托底可读可用性。
>
> 本文通过 5 个定量模型界定端侧抗过载边界：4 层嵌套重试（`256×`）对比单层 `10%` 预算（`1.10×`）；10 万终端同步脉冲（`1,000 k req/s`）对比 Full Jitter 削峰（`25 k req/s`）；Google SRE `K = 2` 自适应节流在 `10%` 接受率时拦截 `79.99%`、在 `0%` 时拦截 `99.99%`；gRPC 令牌桶临界错误率 `9.09%`；以及 `15 分钟` 源站故障下静态首屏把 `99.95%` 月度错误预算消耗从 `69.44%` 压至 `5.56%`。文中公开资料核对于 2026 年 12 月。

## 核心结论

- **多层独立重试呈指数放大，单层重试配合比例预算才能封顶流量倍率**：AWS Builders' Library 与 Google SRE Book 均指出，若调用链的每一层（移动端、边缘网关、BFF、微服务）各自独立配置 `r = 3` 次重试，底层最坏请求倍率为 $`(1 + r)^L`$ [[2]](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/) [[4]](https://sre.google/sre-book/addressing-cascading-failures/)。按 `calc/14.py` 算例 1 核算，`L = 2` 时放大 `16×`，`L = 3` 时放大 `64×`，`L = 4` 时达到 `256×`。Google SRE 建议把单客户端重试总量限制在正常请求量的 `10%` 以内 [[5]](https://sre.google/sre-book/handling-overload/)。Envoy 同样通过 `retry_budget`（默认按活跃并发 `20%`、文档示例 `25%`，叠加默认 `min_retry_concurrency = 3` 的低量保护）限制集群放大 [[7]](https://www.envoyproxy.io/docs/envoy/latest/configuration/upstream/cluster_manager/cluster_circuit_breakers)。仅在靠近入口的单层执行 `10%` 预算重试，可将总放大倍率封顶在 `1.10×`，较 4 层无预算重试降低 `232.7×`。
- **无抖动退避会制造周期性同步脉冲，Full Jitter 叠加 `Retry-After` 是护源首选**：Marc Brooker（AWS, 2015）的仿真表明，纯指数退避只拉长相邻两轮撞击的间隔，并不削减并发峰值。对比 Full Jitter、Equal Jitter 与 Decorrelated Jitter，Full Jitter 在 `[0, min(cap, base × 2^k)]` 区间均匀随机取值，相对无抖动与 Equal Jitter 全面占优；相对 Decorrelated Jitter，其服务端竞争工作量更低、完成耗时略长，综合护源表现最佳 [[1]](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)。按算例 2 对 `100,000` 台同时断连的手机逐轮核算，无抖动 `100 ms` 同步脉冲每轮均打满 `1,000 k req/s`，Full Jitter 第 1 轮压降至 `200 k req/s`，第 4 轮压降至 `25 k req/s`（单轮削峰 `40.0×`）。服务端下发 `Retry-After` 响应头（`503` 依 RFC 9110、`429` 依 RFC 6585）时，客户端应优先遵守该等待下界并叠加正向随机抖动 [[9]](https://datatracker.ietf.org/doc/html/rfc9110) [[13]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Retry-After)。
- **客户端自适应节流与令牌桶预算可在端侧阻断过载自激，非幂等写请求禁止无键重试**：按算例 3 核算 Google SRE Book 第 21 章客户端自适应节流公式（`K = 2`）[[5]](https://sre.google/sre-book/handling-overload/)，后端接受率 `>= 50%` 时本地零拒绝，跌至 `25%` 时本地拒发 `50%`，后端全断（`0%`）时拒发 `99.99%`。按算例 4 核算 gRPC `retryThrottling` 令牌桶（`maxTokens = 10`、`tokenRatio = 0.1`，令牌 `<= 5.0` 停发重试）[[8]](https://grpc.io/docs/guides/retry/)，临界错误率为 `9.09%`；错误率升至 `30%` 时，仅需 `22` 次请求即可停止重试。涉及扣款、下单等非幂等 `POST` 写操作，只有在客户端持久化唯一 `Idempotency-Key` 且服务端完成原子去重与参数指纹校验后，才允许自动重试 [[11]](https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-idempotency-key-header) [[12]](https://docs.stripe.com/api/idempotent_requests)。
- **静态稳定性与四级首屏兜底开关，在源站宕机时保住月度 SLO**：遵循 AWS Static Stability 原则，系统应依赖预先生成的静态产物，而非在故障期间动态拼装降级页 [[3]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)。工程上可将边缘 RFC 5861 `stale-if-error` [[10]](https://datatracker.ietf.org/doc/html/rfc5861) [[21]](https://www.fastly.com/documentation/guides/concepts/edge-state/cache/stale/)、边缘虚拟排队（Cloudflare Waiting Room [[19]](https://developers.cloudflare.com/waiting-room/)）与浏览器 Service Worker 离线兜底 [[14]](https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API) [[15]](https://web.dev/articles/offline-fallback-page) 串联部署。算例 5 显示，面对 `15 分钟` 核心动态源站故障，无降级架构会消耗 `99.95%` 月度错误预算的 `69.44%`，回源冲击达 `400 k req/s`；启用首屏静态兜底与客户端节流后，只读浏览可用性守在 `92.0%`，月度错误预算消耗压至 `5.56%`，回源流量压至 `1,600 req/s`。

本篇在全书四个核心维度上的落点如下：路由与收敛侧联动边缘 `429/503 + Retry-After` 信号、边缘虚拟排队（Waiting Room）与端侧自适应节流，建立负反馈控制路径；命中与护源侧用单层重试、10% 重试预算、gRPC 令牌桶与 RFC 5861 `stale-if-error` 阻止短时抖动演变为持续过载；端网与体验侧用非核心模块熔断、边缘静态快照与 Service Worker 本地骨架避免故障期白屏；经济与韧性侧通过 5 个定量模型与 12 条演练 Runbook 建立“安全重试、自动削峰、静态托底”的端侧基线。

![端侧反雪崩四道闸门：幂等边界、全抖动退避、重试预算与静态首屏兜底](assets/14-client-retry-backoff-degradation/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 看似温和的“重试 3 次”为何把故障流量放大 256 倍、写重试为何重复扣款 | 嵌套重试乘法爆炸、单层 10% 预算、`Idempotency-Key` 原子去重 | RFC 9110、Stripe/HTTPAPI 幂等键 |
| 第 2 章 | 指数退避为何仍制造周期性波峰脉冲、客户端如何配合边缘限流 | Full / Equal / Decorrelated Jitter、`Retry-After` 协议协同 | AWS Jitter 公式、MDN `Retry-After` |
| 第 3 章 | 后端过载时如何让百万手机自动收手、尾延迟对冲（Hedging）红线在哪 | SRE 客户端节流（`K=2`）、gRPC 令牌桶、三态熔断、Hedged 预算 | Google SRE Book、gRPC、Envoy、R4j |
| 第 4 章 | 动态源站中断 15 分钟，如何保住 92% 首屏可读且不耗尽 SLO | AWS 静态稳定性、边缘 `stale-if-error`、Waiting Room、Service Worker | RFC 5861、Fastly/Cloudflare、SW API |
| 第 5 章 | 韧性客户端与 Service Worker 兜底怎么写、2 分钟抖动如何演变成 45 分钟宕机 | Python 综合韧性客户端、SW 超时静态兜底、零点大促级联过载推演 | Python 标准库、Web Service Worker |
| 第 6 章 | 发版前如何演练“503 恢复抗重试洪峰”与静态兜底切换 | 12 项量化演练、故障注入与幂等核验清单 | `curl`、故障注入、RUM 错误码聚合 |

---

## 第 1 章 · 客户端重试风暴的放大模型与幂等性约束

在单机弱网视角下（参见 [EDGE-13](./13-mobile-weak-network-resilience.md)），“请求失败就自动重试两次”看起来收益明确：无线空口偶发 1% 丢包时，重试 2 次就能把单次成功率从 `99%` 拉升到 `99.9999%`。

但当视角从 1 台手机放大到 100 万台并发在线终端，且失败原因从随机空口丢包变成边缘或源站过载返回 `503` 或超时时，同一段重试逻辑会变成强烈的正反馈放大器，引发客户端重试风暴（Retry Storm）[[4]](https://sre.google/sre-book/addressing-cascading-failures/)。此时服务端已因 CPU 饱和或数据库连接池耗尽而无力承接。客户端每补发一条重试请求，都无法抬高成功率，反而继续挤占接入线程、排队内存与 TLS 握手算力，促使服务端返回更多超时、激发更多重试，直到系统陷入“重启即再次被打满”的亚稳态失效（Metastable Failure）。

### 1.1 算例 1：4 层调用链各配 3 次重试为何放大 256 倍

现代边缘到源站的调用链通常跨越多支团队维护的四个层级：移动端网络库（第 1 层）、边缘代理/API 网关（第 2 层）、BFF 聚合服务（第 3 层）与底层核心交易或库存微服务（第 4 层）。若每层都在各自 SDK 或配置中默认设置“最多重试 3 次（共 4 次尝试）”，底层核心服务响应变慢突破各层超时后，上层的每次重试都会触发下层完整的 4 次尝试，总放大倍率沿深度 $`L`$ 呈指数增长：

$$
A_{\mathrm{unbounded}}(L, r) = (1 + r)^L
$$

用 `calc/14.py` 的 `model1_nested_retry_amplification` 对比每层 `r = 3` 次无预算嵌套重试、每层加装 `10%` 重试预算（Google SRE Book 建议上限 [[5]](https://sre.google/sre-book/handling-overload/)），以及“仅在单一入口层实施 `10%` 预算重试”三种方案在深度 `L = 1..4` 下的底层流量倍率：

| 调用链深度 $`L`$ | 每层 3 次无预算重试 $`(1+3)^L`$ | 每层 10% 重试预算 $`(1.1)^L`$ | 单层 10% 重试预算（推荐） | 推荐方案相对无预算降载 |
|---:|---:|---:|---:|---:|
| 1 层（仅 App） | 4.00× | 1.100× | 1.10× | 3.6× |
| 2 层（App → 边缘） | 16.00× | 1.210× | 1.10× | 14.5× |
| 3 层（App → 边缘 → BFF） | 64.00× | 1.331× | 1.10× | 58.2× |
| 4 层（App → 边缘 → BFF → 核心库） | 256.00× | 1.464× | 1.10× | 232.7× |

![4 层调用链各配 3 次无预算重试放大 256 倍，单层 10% 预算锁在 1.1 倍](assets/14-client-retry-backoff-degradation/fig-02.svg)

图 2 给出了两条工程约束：
1. **禁止每一层独立配置重试**：按照 AWS Builders' Library 的实践建议 [[2]](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)，整条调用链只应在单一明确层级（如靠近用户端的移动端 SDK 或边缘网关，两者二选一）执行受控重试，并通过 `X-Retry-Attempt` 请求头或链路截止时间 Deadline 向下透传。其余中间层默认关闭自动重试，收到错误后快速向上透传明确状态码。
2. **用比例预算替代固定每请求次数上限**：哪怕只有一层开启重试，如果所有请求同时失败且每条重试 3 次，总流量仍会翻到 `4×`。应将重试总量与近期成功吞吐或活跃并发绑定为重试预算（Retry Budget）：Google SRE 推荐上限为 `10%` [[5]](https://sre.google/sre-book/handling-overload/)，Envoy 的 `retry_budget` 默认按当前活跃并发的 `20%` 计算，并配合默认 `min_retry_concurrency = 3` 保护低并发窗口 [[7]](https://www.envoyproxy.io/docs/envoy/latest/configuration/upstream/cluster_manager/cluster_circuit_breakers)。这样偶发 1% 抖动时受影响请求有充足重试机会，而全局故障期重试总量最多增加 `10%–20%`，不会演变为级联过载。

### 1.2 可重试错误白名单与非幂等写请求的 `Idempotency-Key` 契约

无约束重试除导致服务端过载外，还会引发直接资损：重复扣款、重复建单、重复发短信与重复扣库存。制定端侧重试策略前须明确两道边界：

1. **状态码与错误类型白名单**：
   - **允许自动重试**：TCP/QUIC 建连失败（报文尚未抵达应用层）、连接重置、读写超时（仅限幂等请求或带幂等键的写请求）、HTTP `408 Request Timeout`、`429 Too Many Requests`、`502 Bad Gateway`、`503 Service Unavailable`、`504 Gateway Timeout`。
   - **禁止自动重试**：所有非瞬态 `4xx` 客户端错误（如 `400`、`401`、`403`、`404`、`422`）重复发送只会消耗边缘 WAF 算力；TLS 证书校验失败（多为劫持或 Captive Portal，见 [EDGE-13](./13-mobile-weak-network-resilience.md)）与业务逻辑已明确拒绝的 `500` 内部断言异常同样不得重试。
2. **RFC 9110 幂等语义与 `Idempotency-Key` 校验流程**：依据 RFC 9110 §9.2.1–§9.2.2，语义幂等方法包含 `PUT`、`DELETE` 及 4 个安全方法 `GET`、`HEAD`、`OPTIONS`、`TRACE`（业务客户端通常不启用 `TRACE`，且服务端实现必须遵守幂等语义），而创建资源的 `POST` 天生非幂等 [[9]](https://datatracker.ietf.org/doc/html/rfc9110)。移动弱网下经常出现这样的场景：手机发出 `POST /v1/orders` 扣款请求，服务端落库扣款成功，但回程响应在电梯口丢失，手机随即触发读超时。
   参考 Stripe 的生产实践 [[12]](https://docs.stripe.com/api/idempotent_requests) 与 IETF HTTPAPI `Idempotency-Key` 草案 [[11]](https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-idempotency-key-header)，关键写接口在开启自动重试前须落实四步契约：
   - 客户端在用户点击“提交”创建业务意图时，生成随机 UUIDv4 作为 `Idempotency-Key` 并随本地表单持久化。后续重试复用同一 Key，仅在用户主动修改金额或商品发起新意图时才重新生成。
   - 服务端写网关或核心服务在事务内对 `(tenant_id, user_id, idempotency_key)` 原子加锁，并保存请求核心参数的规范化哈希指纹（Request Payload Fingerprint）。
   - 服务端若发现同一 `Idempotency-Key` 已成功落库，先比对参数指纹：一致则原样重放当初缓存的 `200`/`201` 响应体以避免重复扣款；指纹不一致（客户端误用旧 Key 提交不同金额）则立即返回 `422 Unprocessable Content` 阻断错单。
   - 若前一笔同键请求仍在处理中，服务端返回 `409 Conflict` 或短暂挂起等待，阻止并发双写竞态。

![非幂等写请求端侧安全重试闭环：客户端 Idempotency-Key 与服务端指纹校验](assets/14-client-retry-backoff-degradation/fig-03.svg)

---

## 第 2 章 · 本地退避抖动算法与 `Retry-After` 协议协同

明确“谁来重试、最多试多少”后，决定边缘接入层能否平稳渡过闪断的下一个变量是“隔多久再重试”。

### 2.1 算例 2：纯指数退避的同步共振与 Full Jitter 40 倍削峰

不少客户端实现只写了指数退避 `sleep = min(cap, base * 2^attempt)`，却省去了随机抖动（Jitter）。设想 `100,000` 台在线手机在 `t = 0` 秒同时遭遇 `1.5 s` 的边缘 POP 路由闪断或源站连接池重建，每台手机均执行 `base = 0.5 s`、`cap = 8.0 s` 的纯指数退避：
- `t = 0.5 s`：100,000 台手机在同一时间窗发起第 1 轮重试，边缘再次过载。
- `t = 1.5 s`（再等 `1.0 s`）：100,000 台手机再次同步发起第 2 轮重试。
- `t = 3.5 s`（再等 `2.0 s`）：100,000 台手机第三次同步抵达边缘。

缺少随机抖动的指数退避只拉长了相邻两波冲击的间隔，每一波的并发峰值高度没有下降。Marc Brooker 在 AWS 文章《Exponential Backoff and Jitter》中对比了三种抖动算法 [[1]](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)：

1. **Full Jitter（全抖动，综合护源推荐）**：
   $$t_k = \mathrm{random}\Big(0,\ \min(\mathrm{cap},\ \mathrm{base} \cdot 2^k)\Big)$$
   将退避时刻均匀铺展在整个 `[0, upper]` 区间，最大限度打散集群同步共振。按 Marc Brooker 的仿真结果，Full Jitter 在服务端总工作量与总完成耗时上均优于无抖动与 Equal Jitter；相对 Decorrelated Jitter，其服务端竞争工作量更低、总体完成耗时略长，是保护脆弱边缘与源站的首选。
2. **Equal Jitter（半固定半抖动）**：
   $$v_k = \min(\mathrm{cap},\ \mathrm{base} \cdot 2^k),\quad t_k = \frac{v_k}{2} + \mathrm{random}\Big(0,\ \frac{v_k}{2}\Big)$$
   保留一半的最小等待时间，避免出现接近 `0 ms` 的极短重试。代价是分散窗口缩窄一半，单轮理论均摊峰值速率为 Full Jitter 的 `2×`。
3. **Decorrelated Jitter（去相关抖动）**：
   $$t_0 = \mathrm{base},\quad t_k = \min\Big(\mathrm{cap},\ \mathrm{random}(\mathrm{base},\ 3 \cdot t_{k-1})\Big)$$
   从初值 `t_0 = base` 出发，以上一次实际睡眠时长作为下一轮上限基底。它同样能打散同步，在长链条重试中完成耗时略快于 Full Jitter，但服务端竞争工作量略高。

下面用 `calc/14.py` 的 `model2_sync_backoff_vs_full_jitter` 核算 `100,000` 台受影响手机在前 4 轮重试中的单轮独立峰值（假设无抖动同步脉冲集中在 `100 ms = 0.1 s` 时钟误差窗内抵达，`base = 0.5 s`、`cap = 8.0 s`）。该表不计 100% 持续失败时的跨轮重叠；即便计入全失败跨轮重叠，Full Jitter 第 1 轮 `[0, 0.5 s]` 与第 2 轮 `[0, 1.5 s]` 在 `t ≈ 0.45 s` 附近的合峰值约 `~308 k req/s`，仍低于 Equal Jitter 的 `400 k req/s` 与无抖动的 `1,000 k req/s`：

| 重试轮次 | 退避上限 $`v_k`$（s） | 无抖动同步脉冲峰值（100 ms 窗） | Equal Jitter 均摊峰值 | Full Jitter 均摊速率 | Full Jitter 相对无抖动削峰 |
|---:|---:|---:|---:|---:|---:|
| 第 1 轮（`k=0`） | 0.50 s | 1,000.0 k req/s | 400.0 k req/s | 200.0 k req/s | 5.0× |
| 第 2 轮（`k=1`） | 1.00 s | 1,000.0 k req/s | 200.0 k req/s | 100.0 k req/s | 10.0× |
| 第 3 轮（`k=2`） | 2.00 s | 1,000.0 k req/s | 100.0 k req/s | 50.0 k req/s | 20.0× |
| 第 4 轮（`k=3`） | 4.00 s | 1,000.0 k req/s | 50.0 k req/s | 25.0 k req/s | 40.0× |

![10 万台手机同步退避峰值达 1,000 k req/s，Full Jitter 第 4 轮压至 25 k](assets/14-client-retry-backoff-degradation/fig-04.svg)

图 4 表明，到第 4 轮重试时，Full Jitter 可把 `1,000 k req/s` 的同步尖刺削平 `40.0×` 至 `25 k req/s`，为边缘与源站留出恢复窗口。实现层面须注意随机源选择：不要用设备启动时刻、系统秒级时间戳或固定常量做伪随机数种子，否则同批启动的十万台设备仍会产生近似同步波峰。生产客户端应直接调用操作系统加密安全随机源（如 `os.urandom`、`secrets`、`SecRandomCopyBytes`）。

### 2.2 端网协同：优先尊重 `Retry-After` 响应头并加正向随机抖动

当边缘 WAF 限速器返回 `429 Too Many Requests`（RFC 6585 §4）或过载源站主动卸载返回 `503 Service Unavailable` 时，服务端比单台手机更清楚全局恢复窗口的长度。RFC 9110 §10.2.3（`503`/`3xx`）与 RFC 6585 §4（`429`）定义了标准的 `Retry-After` 响应头 [[9]](https://datatracker.ietf.org/doc/html/rfc9110) [[13]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Retry-After)，支持两种合法格式：
- **非负整数秒数（`delay-seconds`）**：如 `Retry-After: 30`。
- **IMF-fixdate 绝对 GMT 时间戳（`HTTP-date`）**：如 `Retry-After: Wed, 16 Dec 2026 12:05:00 GMT`。

端侧网络库解析 `Retry-After` 时应遵循三条协同规则：
1. **以 `Retry-After` 为退避下界并叠加随机正向抖动**：若边缘向一万台手机统一返回 `Retry-After: 10`，客户端准时在第 10 秒同步回访就会制造二次尖峰。客户端应在下界上叠加随机正向偏移：`retry_after + random(0, min(5.0, retry_after * 0.25))`，边缘也可在响应生成时注入微小随机值。
2. **解析 `HTTP-date` 时防范端侧时钟偏移**：部分用户手机的系统时间被手动调偏数小时或跨时区未同步，直接计算 `HTTP-date - local_time` 可能得到负数或长达数小时的等待。正确做法是用响应自带的 `Date` 头与 `Retry-After` 求服务端时钟差（仅缺 `Date` 头时才回落本地时钟），并以 `max_retry_after = 60 s` 等客户端上限封顶；超长维护窗口直接向 UI 返回“服务繁忙”。
3. **整体超时预算（Deadline）高于退避重试**：单次用户交互有固定等待上限（如支付或首屏加载总预算 `8 s`）。若计算出的下一轮退避时间已超出剩余 Deadline，客户端应立即放弃重试并触发降级或错误提示，避免发出一条返回后已被 UI 丢弃的无效请求。

---

## 第 3 章 · 本地自适应节流、重试预算令牌桶、熔断与 Hedging 边界

抖动退避打散了请求的时间分布，但如果源站进入长达数分钟的持续过载，仅靠退避无法在总量上替后端减压。此时需要在端侧与边缘网关引入基于实时反馈的主动流量削减机制。

### 3.1 算例 3：Google SRE 客户端自适应节流（Client-Side Throttling）

Google SRE Book 第 21 章（Handling Overload）给出了一套无需服务端显式发信号、在客户端本地就能自动抑制过载的自适应节流算法 [[5]](https://sre.google/sre-book/handling-overload/) [[6]](https://sre.google/workbook/managing-load/)。每个客户端或边缘接入实例在最近滑动时间窗（如 `2 分钟`）内只维护两个计数器：`requests`（应用层提交的总请求尝试数，必须包含被本地节流直接拒绝的请求）和 `accepts`（后端成功接受的请求数，不含超时、`5xx` 与 `429`）。

这里有一条关键约束：本地已拒绝的请求必须继续计入 `requests`（不增加 `accepts`）。如果不计入，节流生效后真实发往后端的流量减少、`requests` 缩水，分子会归零并把全量请求重新放回后端，引发剧烈振荡；后端全断时，2 分钟滑窗清空也会周期性放出全量洪峰。每次发起新请求前，客户端按以下概率在本地拒发：

$$
P_{\mathrm{reject}} = \max\left(0,\ \frac{\mathrm{requests} - K \cdot \mathrm{accepts}}{\mathrm{requests} + 1}\right)
$$

其中乘数 `K`（Google 生产默认推荐 `K = 2.0`）决定触发门限：后端接受率不低于 `1 / K = 50%` 时，分子非正、`P_reject = 0`，客户端 100% 放行且无误拒绝。后端接受率跌破 `50%` 后，客户端按线性比例在本地概率性直接失败，不再发包上网络。分母的 `+ 1` 确保即便后端全断（`accepts = 0`），仍保留约 `1 / (requests + 1)` 的探活流量；一旦后端恢复并返回成功响应，`accepts` 随之上扬，带动全网流量平滑恢复。

用 `calc/14.py` 的 `model3_google_sre_client_throttling`（观测窗 `10,000` 次请求，`K = 2.0`）核算出响应曲线：

| 后端真实接受率 | 客户端本地拒发概率 $`P_{\mathrm{reject}}`$ | 实际放行至后端的流量占比 | 运行阶段特征 |
|---:|---:|---:|---|
| 80.0% | 0.00% | 100.00% | 健康与轻度抖动：零误杀 |
| 50.0% | 0.00% | 100.00% | 触发临界点（`1 / K`） |
| 40.0% | 20.00% | 80.00% | 过载初现：平滑削峰 20% |
| 25.0% | 50.00% | 50.00% | 中度过载：砍半入向压力 |
| 10.0% | 79.99% | 20.01% | 重度过载：本地拦截八成 |
| 0.0% | 99.99% | 0.01% | 全挂态：仅留 1 次探活防自激 |

![Google SRE 客户端节流（K=2）：后端接受率跌至 10% 时本地主动拦截 80%](assets/14-client-retry-backoff-degradation/fig-05.svg)

图 5 体现的是连续平滑的负反馈特性。相比“全通或全断”的硬熔断器，自适应节流不会在阈值附近剧烈来回切换，且在边缘网关（如 BFF 调源站）和高频客户端中的实现不到 30 行代码。

### 3.2 算例 4：gRPC `retryThrottling` 令牌桶的 9.09% 临界错误率

如果业务希望后端部分过载时继续放行正常首包请求，仅停发额外的自动重试与 Hedging，gRPC 官方规范的 `retryThrottling` 令牌桶是最轻量的端侧控制手段 [[8]](https://grpc.io/docs/guides/retry/)。

按 gRPC 默认示例参数：`maxTokens = 10`（按 gRFC A6 须为 `(0, 1000]` 范围内的整数），`tokenRatio = 0.1`：
- 令牌桶初始满额为 `10`。
- 每发生 1 次可重试服务端失败（可重试状态码或超时），扣减 `1.0` 个令牌，最低降至 `0`。
- 每完成 1 次成功 RPC，补充 `0.1` 个令牌，上限为 `maxTokens = 10`；非重试业务错误（如 `INVALID_ARGUMENT` 或 HTTP `4xx`）按规范既不扣减也不补充令牌。
- 当令牌数 `token_count <= maxTokens / 2`（即 `<= 5.0`）时，客户端立即停止全部自动重试与 Hedging，直到正常首包成功把令牌补回 `> 5.0` 才重新开启重试。

用 `calc/14.py` 的 `model4_grpc_retry_token_budget` 推导该令牌桶的确定性期望漂移平衡点：令单次请求期望净增量 $`(1 - e) \times 0.1 - e \times 1.0 = 0`$，解得精确平衡错误率 $`e^* = \frac{0.1}{1.1} \approx 9.09\%`$。下表“停止重试所需请求数”为忽略满桶 `10` 上界截断与随机方差的确定性平均漂移估算 `ceil(5.0 / -drift)`。在真实带反射上界的随机游走中，即便恰好处于 `9.09%` 临界点，连续失败波动仍会在约 200–300 次 RPC 内间歇触发短时停发重试；在 `15%` 错误率下，蒙特卡洛均值（约 `69` 次）也略快于确定性估算（`77` 次）：

| 服务端真实错误率 $`e`$ | 每 100 次 RPC 净令牌漂移 | 确定性期望漂移跌至 `<= 5.0` 步数估算 | 行为结论 |
|---:|---:|---:|---|
| 1.00% | +8.90 | 不触发（持续回血） | 偶发弱网抖动，畅通重试 |
| 5.00% | +4.50 | 不触发（持续回血） | 局部小波动，维持满桶 |
| 9.09% | 0.00 | 平衡临界（随机波动可间歇触发） | 重试收支平衡边界 |
| 15.00% | -6.50 | 77 次 RPC（随机均值约 69 次） | 数秒内自动关闭重试 |
| 30.00% | -23.00 | 22 次 RPC | 迅速熔断重试护源 |
| 50.00% | -45.00 | 12 次 RPC | 极速收手，仅留正常首包 |

### 3.3 三态熔断器与 Hedged Requests（尾延迟对冲）的适用边界

![三类主流客户端重试预算与熔断机制的触发信号、粒度与防雪崩边界对照](assets/14-client-retry-backoff-degradation/fig-06.svg)

结合图 6 的对比，还有两类常被误用的端侧机制需要明确边界：
1. **三态熔断器（Circuit Breaker: Closed → Open → Half-Open）**：由 Martin Fowler 总结 [[18]](https://martinfowler.com/bliki/CircuitBreaker.html)，经 Netflix Hystrix [[16]](https://github.com/Netflix/Hystrix/wiki/How-it-Works) 与 Resilience4j [[17]](https://resilience4j.readme.io/docs/circuitbreaker) 推广。熔断器适合部署在边缘网关、BFF 或客户端对非核心辅助模块（如猜你喜欢、评论计数、红点通知）的调用上：当滑窗内失败率或慢调用占比超标（如 `>= 50%` 且最小样本数 `>= 20`），状态切入 `Open` 并在 0 ms 内返回本地默认值，冷却后放行少量 `Half-Open` 探针。在单台低频手机 App 上对核心接口套用硬熔断器则要谨慎：单用户在 1 分钟内可能只发起 3 次点击，样本极小。如果手机刚出电梯连续 2 次超时就将全 App 锁定 60 秒，用户 2 秒后进入 5G 满格区仍会被端侧阻断。因此手机端熔断器应与 OS 切网回调联动：收到 `NWPathMonitor` 或 `NetworkCallback` 通知网络恢复后，立即将 `Open` 态重置为 `Half-Open` 探测。
2. **Hedged Requests（尾延迟对冲请求）的预算红线**：Jeff Dean 与 Luiz André Barroso 在《The Tail at Scale》中指出，针对只读幂等请求，若首包等待超过接口 P95 耗时仍未返回，可向另一副本并发发出一条对冲请求（Hedged Request），取先返回者并取消另一条。该策略仅增加约 `5%` 的额外负载，即可将 P99.9 尾延迟砍掉一半以上 [[22]](https://research.google/pubs/the-tail-at-scale/)。但在移动端与边缘落地时容易失控：不设 P95 触发门槛直接全量双发会让正常期流量翻倍；若未将 Hedging 与重试纳入同一套 `<= 5%–10%` 令牌桶预算（gRPC 已将 Hedging 计入 `retryThrottling` 桶 [[8]](https://grpc.io/docs/guides/retry/)），轻度拥塞抬高 P95 后所有请求都会双发，把局部拥塞迅速推向级联过载。

---

## 第 4 章 · 首屏静态稳定性与四级优雅降级开关

重试预算、抖动退避和客户端节流能防止故障放大，但无法替代已经宕机的源站数据库。核心动态源站因机房断网、主从切换或错误配置持续返回 `500/503` 时，决定产品表现为“白屏不可用”还是“保留浏览检索、仅暂缓下单”的，是首屏静态兜底与分层降级开关。

### 4.1 静态稳定性原则与算例 5：保住 92% 首屏可读性，省下 63.9% 月度错误预算

AWS Builders' Library 文章《Static stability using Availability Zones》提出了静态稳定性（Static Stability）原则 [[3]](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)：依赖发生故障时，系统能够继续运行，无需调用控制面执行动态变更、临时扩容或实时拼装降级响应。

落到全球边缘与端侧首屏场景，意味着不要等源站数据库故障后才动态渲染降级页，也不要把降级开关的读取绑定在已故障的动态 API 集群上。系统健康期，后台定时任务（如每 5 分钟）应把全站热门首页、类目榜单和 Top 10,000 热门商品详情预渲染为静态 JSON 与 HTML 快照，写入独立对象存储。边缘侧再经 `stale-if-error` 或边缘路由将快照缓存在全球 POP 中，典型方案包括 Fastly Stale [[21]](https://www.fastly.com/documentation/guides/concepts/edge-state/cache/stale/) 与 RFC 5861 `Cache-Control: public, max-age=60, stale-while-revalidate=300, stale-if-error=86400` [[10]](https://datatracker.ietf.org/doc/html/rfc5861)。对于公开宣传页或纯内容资讯站点，还可辅以 Cloudflare Always Online 作公开页面兜底；它集成 Internet Archive Wayback Machine 公开归档，不适用于私有或高频交易 JSON API [[20]](https://developers.cloudflare.com/cache/about/always-online/)。

下面用 `calc/14.py` 的 `model5_static_fallback_budget_protection` 量化一个 `100,000 QPS`、月度 SLO `99.95%`（30 天允许错误预算 `21.6 分钟`）的核心站点，在持续 `15 分钟` 的源站动态数据库故障中的表现。算例设只读浏览与详情占 `92%`，强实时下单/扣款写流量占 `8%`。对于这 `8%` 写流量，按算例 3 中后端存有 10% 部分接受态或节流收敛期 `20%` 放行上限计算，回源峰值为 `100,000 × 8% × 20% = 1,600 req/s`；若后端处于 0% 全断稳态，Google SRE `K = 2` 节流会将回源进一步压至 `~0.01%` 探活：

| 架构降级策略 | 故障期有效可读可用性 | 等价全站中断时长 | 消耗整月错误预算占比 | 打向故障源站峰值 QPS |
|---|---:|---:|---:|---:|
| 强耦合无降级 + 客户端 3 次重试 | 0.0% | 15.00 min | 69.44% | 400,000.0 req/s |
| 边缘 `stale-if-error` + 首屏静态兜底 + 客户端节流 | 92.0% | 1.20 min | 5.56% | 1,600.0 req/s（`8% × 20%`） |

![15 分钟动态源站故障下，静态首屏兜底把错误预算消耗从 69.4% 压至 5.6%](assets/14-client-retry-backoff-degradation/fig-07.svg)

图 7 显示了静态兜底的两项直接收益：
1. **守住可用性与月度错误预算**：同样是 15 分钟源站中断，强耦合首页直接白屏，消耗整月 `69.44%` 的可用性预算。部署边缘静态快照后，`92%` 的浏览与检索请求命中边缘 `200 OK` 静态数据，等价全站中断缩短至 `1.20 分钟`（消耗 `5.56%` 月度预算），绝大多数用户不会察觉后端正在执行主库切换。
2. **源站回源压力下降 250 倍，缩短 MTTR**：无降级模式下，`400,000 req/s` 的客户端重试流量会在数据库重启拉起时再次将其压满。静态兜底叠加客户端节流后，仅余 `8%` 写流量在 `20%` 放行上限下折合 `1,600 req/s`（全断稳态低至极微探活）抵达源站，DBA 得以在低负载下平稳完成主库恢复与连接池预热。

### 4.2 四级渐进降级开关：从动态个性化平滑退守到端侧本地骨架

![首屏静态兜底四级渐进降级开关：从动态个性化平滑退守到端侧本地快照](assets/14-client-retry-backoff-degradation/fig-08.svg)

面向大规模终端的产品通常将首屏与核心入口拆分为四级可演练的渐进降级开关（Level 0 至 Level 3 逐级卸载后端依赖）：
- **Level 0（全功能动态态）**：主数据、个性化推荐、实时评论和营销弹窗全部正常拉取。每类非核心卡片均配置独立短超时（`200–400 ms`）与舱壁隔离，防止非关键的营销红点接口以 5 秒超时阻塞整个首页渲染。
- **Level 1（非核心模块局部熔断）**：推荐引擎、优惠券弹窗或实时评论延迟抬升时，由边缘降级配置或端侧熔断器一键隐藏非关键模块或退回静态热门榜单，将源站算力集中留给核心商品详情与支付结算。
- **Level 2（边缘陈旧快照 + 虚拟排队削峰）**：源站动态服务大面积返回 `5xx` 或大促流量超出源站承载上限时，只读入口自动触发边缘 RFC 5861 `stale-if-error`（或切换至对象存储预渲染首屏 JSON）。写入口切换至边缘虚拟队列（如 Cloudflare Waiting Room [[19]](https://developers.cloudflare.com/waiting-room/)），让超出容量的抢购用户在边缘排队页看到明确的“预计等待 2 分钟”提示而非满屏 502，同时维持源站恒定吞吐。
- **Level 3（端侧本地静态兜底骨架）**：公网链路中断、边缘域名不可达或设备进入无信号的飞机与地铁隧道时，客户端需在 `1–2 s` 网络超时后接管首屏渲染。Web 端通过 Service Worker 离线模式（MDN Service Worker API [[14]](https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API) 与 web.dev 方案 [[15]](https://web.dev/articles/offline-fallback-page)）、原生 App 通过本地 SQLite 缓存加内置骨架数据包，展示上次成功缓存的内容与离线提示条，避免白屏或浏览器离线报错页（离线写同步与冲突收敛见 [EDGE-16](./16-offline-first-sync-conflict.md)）。

---

## 第 5 章 · 端侧韧性代码实现与零点大促级联过载推演

### 5.1 实现 1：融合 SRE 自适应节流、gRPC 令牌桶、Full Jitter、`Retry-After` 与幂等键的端侧客户端

以下纯标准库 Python 实现将第 1–3 章的机制收敛为一个线程安全的客户端骨架：第一，用 `threading.Lock` 与 `O(1)` 计数维护 Google SRE `K = 2.0` 客户端自适应节流，并在本地拒绝时同步写入 `requests` 窗口以防止滑窗清空诱发振荡。第二，维护线程安全的 gRPC 风格重试预算令牌桶（`maxTokens = 10`、`tokenRatio = 0.1`、`<= 5.0` 停发重试），严格遵循 gRFC A6：仅成功 RPC 补充令牌，非重试 4xx 不增不减，而 500 服务端崩溃计入过载节流失败但不自动重试。第三，非幂等 `POST` 未提供非空 `Idempotency-Key` 时禁用重试，拦截 `ssl.SSLCertVerificationError` 禁止重试，并统一透传 `X-Retry-Attempt` 请求头。第四，优先解析 `Retry-After`（校验 ASCII 数字、无时区日期补 UTC、基于服务端 `Date` 头抵消端侧时钟漂移，并叠加正向抖动），再结合 `secrets` 真随机源执行 Full Jitter 与整体 `deadline_s` 裁剪。需注意 `urllib.request.urlopen` 的 `timeout` 仅覆盖单次 socket I/O 阻塞而非整包读取总墙钟耗时，高并发生产服务建议改用支持总超时控制的异步客户端或分块读校验 `deadline`。

```python
#!/usr/bin/env python3
"""Resilient edge HTTP client: thread-safe SRE K=2 throttling, gRPC retry token bucket, Full Jitter, Retry-After & Idempotency-Key."""
from __future__ import annotations

import collections
import datetime
import email.utils
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

RETRYABLE_STATUS = frozenset({408, 429, 502, 503, 504})
IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "PUT", "DELETE", "OPTIONS"})


def _rand_uniform(low: float, high: float) -> float:
    """使用加密安全随机源，避免多端同秒启动产生伪随机同步波峰。"""
    if high <= low:
        return low
    return low + (high - low) * (secrets.randbits(53) / (1 << 53))


def parse_retry_after_seconds(headers, max_wait_s: float = 60.0) -> float | None:
    """解析 Retry-After（支持 ASCII delay-seconds 与 HTTP-date，优先用服务端 Date 头并补齐 UTC 时区）。"""
    raw = headers.get("Retry-After") if headers else None
    if not raw:
        return None
    raw = raw.strip()
    try:
        if raw.isascii() and raw.isdigit():
            return min(max_wait_s, float(int(raw)))
        target_dt = email.utils.parsedate_to_datetime(raw)
        if target_dt.tzinfo is None:
            target_dt = target_dt.replace(tzinfo=datetime.timezone.utc)
        date_hdr = headers.get("Date")
        if date_hdr:
            ref_dt = email.utils.parsedate_to_datetime(date_hdr)
            if ref_dt.tzinfo is None:
                ref_dt = ref_dt.replace(tzinfo=datetime.timezone.utc)
            ref_ts = ref_dt.timestamp()
        else:
            ref_ts = time.time()
        delta = max(0.0, target_dt.timestamp() - ref_ts)
        return min(max_wait_s, delta)
    except (TypeError, ValueError, OverflowError):
        return None


@dataclass
class AdaptiveThrottler:
    """Google SRE Book Ch.21 Thread-Safe Client-Side Throttling (K=2.0, O(1) accepts counter)."""

    window_s: float = 120.0
    k_multiplier: float = 2.0

    def __post_init__(self) -> None:
        self._lock = threading.Lock()
        self._events: collections.deque[tuple[float, bool]] = collections.deque()
        self._accepts: int = 0

    def _evict_locked(self, now: float) -> None:
        cutoff = now - self.window_s
        while self._events and self._events[0][0] < cutoff:
            _, ok = self._events.popleft()
            if ok:
                self._accepts -= 1

    def allow_or_record_rejection(self) -> bool:
        """返回 True 表示放行；若触发本地节流则立刻将本次拒绝计入 requests 窗口，防止滑窗清空引发振荡。"""
        with self._lock:
            now = time.monotonic()
            self._evict_locked(now)
            reqs = len(self._events)
            if reqs == 0:
                return True
            p_rej = max(0.0, (reqs - self.k_multiplier * self._accepts) / (reqs + 1.0))
            if _rand_uniform(0.0, 1.0) < p_rej:
                self._events.append((now, False))
                return False
            return True

    def record(self, accepted: bool) -> None:
        with self._lock:
            now = time.monotonic()
            self._evict_locked(now)
            self._events.append((now, accepted))
            if accepted:
                self._accepts += 1


@dataclass
class RetryTokenBucket:
    """Thread-safe gRPC retryThrottling token bucket (maxTokens=10 int, tokenRatio=0.1, stop <= 5.0)."""

    max_tokens: int = 10
    token_ratio: float = 0.1

    def __post_init__(self) -> None:
        self._lock = threading.Lock()
        self.tokens: float = float(self.max_tokens)

    def allow_retry(self) -> bool:
        with self._lock:
            return self.tokens > (self.max_tokens / 2.0)

    def on_success(self) -> None:
        with self._lock:
            self.tokens = min(float(self.max_tokens), self.tokens + self.token_ratio)

    def on_failure(self) -> None:
        with self._lock:
            self.tokens = max(0.0, self.tokens - 1.0)


def resilient_request(
    url: str,
    method: str = "GET",
    body: bytes | None = None,
    idempotency_key: str | None = None,
    throttler: AdaptiveThrottler | None = None,
    retry_bucket: RetryTokenBucket | None = None,
    max_retries: int = 3,
    base_s: float = 0.5,
    cap_s: float = 8.0,
    deadline_s: float = 10.0,
) -> tuple[int, bytes]:
    method_u = method.upper()
    clean_idem_key = idempotency_key.strip() if idempotency_key else ""
    # 非幂等写请求缺非空 Idempotency-Key 时严格禁用自动重试，杜绝重复扣款
    can_retry_method = (method_u in IDEMPOTENT_METHODS) or bool(clean_idem_key)
    effective_max_retries = max_retries if can_retry_method else 0

    deadline = time.monotonic() + deadline_s
    last_exc: Exception | None = None

    # 应用层单次调用前先过自适应节流门禁（内部已原子记入本地拒绝）
    if throttler and not throttler.allow_or_record_rejection():
        raise RuntimeError("locally throttled by Google SRE adaptive throttler (backend overloaded)")

    for attempt in range(effective_max_retries + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0.05:
            break

        headers = {
            "User-Agent": "SRE-Edge-ResilientClient/1.0",
            "X-Retry-Attempt": str(attempt),
        }
        if clean_idem_key:
            headers["Idempotency-Key"] = clean_idem_key

        req = urllib.request.Request(url, data=body, headers=headers, method=method_u)
        retry_after_s: float | None = None
        retryable = False
        try:
            with urllib.request.urlopen(req, timeout=min(5.0, remaining)) as resp:
                data = resp.read()
                if throttler:
                    throttler.record(True)
                if retry_bucket:
                    retry_bucket.on_success()
                return resp.status, data
        except urllib.error.HTTPError as exc:
            last_exc = exc
            retryable = exc.code in RETRYABLE_STATUS
            # 所有 5xx（含 500）与 429/408 均视为后端过载或异常，不可记为 accepted=True
            is_backend_overload = (exc.code >= 500) or (exc.code in {408, 429})
            retry_after_s = parse_retry_after_seconds(exc.headers)
            if throttler:
                throttler.record(not is_backend_overload)
            # 严格按 gRFC A6：可重试错误扣令牌，业务 4xx（非重试错误）既不扣减也不补充令牌
            if retry_bucket and (retryable or exc.code >= 500):
                retry_bucket.on_failure()
            if not retryable:
                raise
        except ssl.SSLCertVerificationError:
            # TLS 证书校验失败多为劫持或 Captive Portal，严格禁止自动重试
            raise
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, ssl.SSLCertVerificationError):
                raise
            last_exc = exc
            retryable = True
            if throttler:
                throttler.record(False)
            if retry_bucket:
                retry_bucket.on_failure()
        except (TimeoutError, OSError) as exc:
            last_exc = exc
            retryable = True
            if throttler:
                throttler.record(False)
            if retry_bucket:
                retry_bucket.on_failure()

        if attempt >= effective_max_retries or not retryable:
            break
        if retry_bucket and not retry_bucket.allow_retry():
            raise RuntimeError("retry aborted: retryThrottling token bucket <= maxTokens/2") from last_exc

        # Full Jitter 退避，并优先尊重服务端 Retry-After + 正向随机抖动
        upper_s = min(cap_s, base_s * (2 ** attempt))
        sleep_s = _rand_uniform(0.0, upper_s)
        if retry_after_s is not None:
            sleep_s = max(sleep_s, retry_after_s + _rand_uniform(0.0, min(5.0, retry_after_s * 0.25)))

        if time.monotonic() + sleep_s >= deadline:
            break
        time.sleep(sleep_s)

    raise RuntimeError(f"request failed before deadline after attempts: {last_exc}") from last_exc
```

代码中有一处生产常见边界：`HTTPError` 分支把“是否自动重试”“是否计入过载节流失败”与“是否增减令牌桶”三个维度拆开处理。全部 `5xx`（含 `500`）与 `429`/`408` 都向 `AdaptiveThrottler` 记为 `accepted=False`，避免服务端 `500` 绕过节流。普通的业务 `400`/`404`/`422` 属于后端正常响应，记为 `accepted=True` 防止 404 误限流全站；同时按 gRFC A6 对 `retry_bucket` 既不扣减也不调用 `on_success()`，避免异常客户端借 4xx 为重试令牌桶充水。

### 5.2 实现 2：Web 端 Service Worker 首屏静态兜底与超时回退缓存模板

以下浏览器 Service Worker 脚本落地第 4.2 节的 Level 3 端侧静态兜底：安装期预缓存轻量离线骨架 `/fallback-home.html` 与 `/fallback-home.json`；激活期清理旧版兜底缓存。需注意 `skipWaiting()`、`clients.claim()` 加清理旧缓存仅适用于独立的静态兜底命名空间，不可与业务打包 JS chunk 共用同一缓存名，否则已打开的旧标签页懒加载 chunk 时会返回 404。脚本按公开只读路径白名单（如 `/`、`/home`、`/api/v1/home-public`）拦截 `GET`，放行 `/checkout`、`/orders`、`/account` 等带登录态的私有页面，且写缓存前校验 `resp.type === 'basic'` 与 `Cache-Control` 不含 `private` 或 `no-store`。`fetchWithTimeout` 设 `2,500 ms` 响应头超时（TTFB），写缓存经 `event.waitUntil(...catch(...))` 异步收尾；若浏览器配额清理导致 `cache.match` 返回 `undefined`，则回退内联合成 `new Response(...)`，确保 `event.respondWith` 始终交付合法响应。

```javascript
/* sw-static-fallback.js — Allowlisted public Network-First with TTFB timeout & safe fallback */
const CACHE_VERSION = 'edge-static-fallback-v3';
const STATIC_FALLBACK_HTML = '/fallback-home.html';
const STATIC_FALLBACK_JSON = '/fallback-home.json';
const PUBLIC_NAV_PATHS = new Set(['/', '/home']);
const NETWORK_TIMEOUT_MS = 2500;

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_VERSION)
      .then((cache) => cache.addAll([STATIC_FALLBACK_HTML, STATIC_FALLBACK_JSON]))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((k) => k.startsWith('edge-static-fallback-') && k !== CACHE_VERSION).map((k) => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

async function fetchWithTimeout(request, timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(request, { signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

function isCacheablePublic200(resp) {
  if (!resp || resp.status !== 200 || resp.type !== 'basic') return false;
  const cc = (resp.headers.get('Cache-Control') || '').toLowerCase();
  return !cc.includes('no-store') && !cc.includes('private');
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  const url = new URL(req.url);

  // 仅拦截同源公开只读路径白名单，严格放行所有写请求及 /checkout、/orders、/account 等登录态页面
  if (req.method !== 'GET' || url.origin !== self.location.origin) return;
  const isPublicNav = req.mode === 'navigate' && PUBLIC_NAV_PATHS.has(url.pathname);
  const isHomeReadApi = url.pathname === '/api/v1/home-public';
  if (!isPublicNav && !isHomeReadApi) return;

  event.respondWith((async () => {
    const cache = await caches.open(CACHE_VERSION);
    try {
      const resp = await fetchWithTimeout(req, NETWORK_TIMEOUT_MS);
      if (isCacheablePublic200(resp)) {
        event.waitUntil(cache.put(req, resp.clone()).catch(() => {}));
        return resp;
      }
      if (resp && resp.status < 500) {
        return resp;
      }
      throw new Error(`upstream ${resp ? resp.status : 'empty'}`);
    } catch (_err) {
      const cached = await cache.match(req);
      if (cached) return cached;
      const fallback = await cache.match(isHomeReadApi ? STATIC_FALLBACK_JSON : STATIC_FALLBACK_HTML);
      if (fallback) return fallback;
      // 兜底缓存被浏览器磁盘清理策略驱逐时，返回内联合成响应，绝不向 respondWith 返回 undefined
      return isHomeReadApi
        ? new Response(JSON.stringify({ degraded: true, items: [] }), {
            status: 503,
            headers: { 'Content-Type': 'application/json; charset=utf-8' },
          })
        : new Response('<!doctype html><meta charset="utf-8"><title>服务繁忙</title><p>当前访问量较大，请稍后刷新。</p>', {
            status: 503,
            headers: { 'Content-Type': 'text/html; charset=utf-8' },
          });
    }
  })());
});
```

### 5.3 【示意】算例推演：零点大促 2 分钟 DB 抖动经 4 层无抖动重试演变为 45 分钟级联过载

下面将本章算例 1、2、3、5 串成一次高发级联故障推演（本节为基于前文模型构造的工程算例，不指向特定真实机构）：

- **00:00:00（导火索：2 分钟主库锁等待）**：某跨境零售平台零点大促开启，稳态入口 `100,000 QPS`。整点清结算脚本与大促热点叠加，核心商品动态价数据库出现 `2 分钟` 短暂锁等待，下游 P99 从 `40 ms` 升至 `3.5 s`，触发上游 `2.0 s` 超时返回 `504`。
- **00:00:15（4 层嵌套重试叠加无抖动同步共振）**：审计显示，iOS/Android SDK、边缘反代网关、Node.js BFF 与 Java 商品聚合服务四层各自独立配置了“默认重试 3 次”，移动端采用无抖动的 `1 s / 2 s / 4 s` 指数退避。按算例 1 与算例 2，15 秒内打向底层商品服务与数据库的并发请求被放大数十至上百倍，且每逢整秒就有数十万同步重试脉冲同时涌向边缘。
- **00:02:00–00:45:00（主库恢复后陷入亚稳态失效）**：DBA 在 `00:02` 终止慢查询清除了锁等待，但系统已进入亚稳态失效（Metastable Failure）。源站集群重启刚一放开入口，积压的重试洪峰在 3 秒内再次占满新实例的连接池。由于首页动态价接口缺少静态兜底，全站 App 首页呈现白屏报错。运维最终在边缘强行限流丢弃 90% 流量才卸掉积压，总中断耗时 `45 分钟`，耗尽当月错误预算。
- **复盘后的四项改造**：第一，取消 BFF 与微服务中间层的自动重试，只在边缘/端侧单点保留 `10%` 预算重试（算例 1：最坏倍率从 `256×` 降至 `1.10×`）。第二，双端 SDK 切换为加密安全随机源的 Full Jitter 退避，优先遵守 `Retry-After` 并内置 Google SRE `K = 2` 自适应节流与 gRPC `retryThrottling` 令牌桶（算例 2–4）。第三，所有下单与支付 `POST` 强制校验 `Idempotency-Key` 与参数哈希指纹。第四，首页与热门商品详情每 5 分钟预渲染静态快照推送对象存储并开启边缘 `stale-if-error=86400`，Web 与 App 同步接入本地骨架兜底。在次季度 `15 分钟` 主库全断演练中，92% 浏览流量保持可用，主库恢复后 `30 秒` 内系统平稳自愈（算例 5）。

![端侧重试、熔断与优雅降级上线前六项架构门禁](assets/14-client-retry-backoff-degradation/fig-09.svg)

---

## 第 6 章 · 端侧重试、熔断与优雅降级演练与排障 Runbook

客户端代码随 App 发版落到千万台手机后，无法像后端微服务那样 1 分钟回滚。以下 12 项 Runbook 聚焦发版前门禁验收、边缘动态调控和定期 `503` 恢复演练。

- [ ] **#1 调用链重试审计：梳理各层重试配置清单，清除中间层嵌套重试**：拉通移动端 SDK、边缘网关、BFF 与下游 RPC（gRPC/HTTP）配置，逐层核对重试次数，确保除单一指定重试层外其余中间层默认 `max_retries = 0`（并透传上游 Deadline），消除 $`(1+r)^L`$ 指数放大隐患。
- [ ] **#2 核验边缘网关与客户端均已启用比例重试预算（`<= 10%–20%`）**：检查 Envoy `retry_budget`（`budget_percent` 与 `min_retry_concurrency`）、gRPC `retryThrottling`（`maxTokens` 与 `tokenRatio`）以及自研移动 SDK 重试令牌桶已生效，杜绝全局故障时全量请求无约束翻倍重放。
  ```bash
  # 若边缘使用 Envoy，先查 cluster 级 retry_budget 生效配置，再核对实时重试与溢出计数
  curl -fsS 'http://127.0.0.1:9901/config_dump?resource=dynamic_active_clusters' | grep -A 6 'retry_budget'
  curl -fsS 'http://127.0.0.1:9901/stats?filter=upstream_rq_(total|retry$|retry_(overflow|limit_exceeded|success))'
  ```
- [ ] **#3 审计所有写接口（`POST` 下单/支付/领券）的 `Idempotency-Key` 端网契约**：用自动化集成测试对核心写接口连续发送两次相同 `Idempotency-Key` 请求，验证均返回 `200`/`201` 且响应一致、数据库仅写入 1 条记录；再发送“同键但篡改金额”请求，验证服务端返回 `422` 拒绝。
  ```bash
  KEY=$(python3 -c 'import uuid; print(uuid.uuid4())')
  curl -sS -w "\nstatus=%{http_code}\n" -X POST -H "Idempotency-Key: $KEY" -H "Content-Type: application/json" -d '{"sku":"A1","qty":1}' https://api.example.com/v1/orders
  curl -sS -w "\nstatus=%{http_code}\n" -X POST -H "Idempotency-Key: $KEY" -H "Content-Type: application/json" -d '{"sku":"A1","qty":1}' https://api.example.com/v1/orders
  # 验证篡改参数但复用旧键时被 422 拦截
  curl -sS -o /dev/null -w "tamper_status=%{http_code}\n" -X POST -H "Idempotency-Key: $KEY" -H "Content-Type: application/json" -d '{"sku":"A1","qty":9}' https://api.example.com/v1/orders
  ```
- [ ] **#4 验证端侧退避使用真随机源 Full Jitter 且绝不自动重试非瞬态 `4xx`**：通过本地 Mock 代理对测试机连续返回 `400`/`401`/`403`/`404`/`422`，确认客户端发出请求次数严格等于 `1`（零重试）；连续返回 `503` 时抓包核实多台模拟客户端的重试间隔均匀铺开，无整秒同步波峰。
- [ ] **#5 核验边缘 `429`/`503` 响应携带标准 `Retry-After` 头且客户端优先遵守**：探测限流与过载响应头，确认同时提供 `Date` 与 `Retry-After`；并在客户端测试中故意将测试机本地时钟调快/调慢 2 小时，验证基于 `HTTP-date` 的退避计算不会因时钟偏移失灵。
  ```bash
  curl -sS -D - -o /dev/null https://api.example.com/v1/rate-limit-test | grep -iE '^(HTTP/|date:|retry-after:|x-ratelimit-)'
  ```
- [ ] **#6 确认客户端自适应节流（`K = 2`）把业务 `4xx` 视为正常响应且把 `500` 计入过载失败**：在客户端单测中连续注入 100 次 `404 Not Found` 后紧跟正常请求，验证 `AdaptiveThrottler.allow_or_record_rejection()` 始终返回 `True`；注入 100 次 `500`/`503` 后验证放行率平滑压至 `~1%` 且本地拒绝被同步记入窗口。
- [ ] **#7 校验移动端熔断器与操作系统切网事件联动**：在真机测试中先于黑洞 Wi-Fi 触发客户端局部熔断至 `Open` 态，随后立即切换至正常 5G 网络，验证熔断器在收到 `NWPathMonitor` / `NetworkCallback` 通知后立刻转入 `Half-Open` 探测恢复，不会让用户傻等 60 秒冷却期。
- [ ] **#8 审计所有 Hedged Requests 配置，严守 P95 触发延迟与 `<= 5%` 共享预算**：核查存在并发对冲读请求的客户端与网关模块，确保仅针对严格幂等只读接口、延迟触发阈值不低于历史 P95 且共享 `retryThrottling` 令牌桶（一旦过载立即自动停发对冲请求）。
- [ ] **#9 校验边缘只读首屏接口已配置 RFC 5861 `stale-if-error` 且静态预渲染任务持续健康**：抓取边缘首屏与商品详情公共 API 的响应头，确认包含足够覆盖故障窗口的 `stale-if-error`（如 `86400`），并监控预渲染静态快照对象在对象存储中的最近更新时间戳（过期 `> 15 min` 告警）。
  ```bash
  curl -sS -D - -o /dev/null https://api.example.com/v1/home-public | grep -iE '^(HTTP/|cache-control:|age:|etag:|x-edge-cache:)'
  ```
- [ ] **#10 季度混沌演练：“源站强返 `503` 两分钟后突然放开”，验收无自激过载恢复**：在预发或小流量金丝雀 POP 演练持续 2 分钟的源站全 `503` 注入，观测三项指标：故障期边缘是否切换静态兜底保住只读首屏；故障期打向源站的总 QPS 是否被端侧节流压至正常值的 `< 20%`；解除故障后 `60 秒` 内系统是否平滑恢复、无二次重试冲击过载。
- [ ] **#11 核验浏览器 Service Worker 离线兜底脚本不缓存错误页/登录页且版本清理干净**：在 Chrome DevTools Network 面板切换 Offline 并通过本地代理或测试网关注入 `503`，确认公开首屏在 `2.5 s` 内呈现可读静态快照，`/checkout`/`/account` 等私有页与写接口不被错误缓存或错替首页，且切回在线刷新后立即恢复实时数据、无缓存 `500/404` 残留。
- [ ] **#12 在边缘与端侧 RUM 埋点分离统计“原始请求”与“重试请求”及“本地节流拒绝”**：确认客户端统一携带 `X-Retry-Attempt: 0|1|2...` 上报日志，并按 `attempt > 0` 占比设置全局重试比 `> 5%` 早期预警，让值班 SRE 在重试放大初期即可在边缘下发 `Retry-After` 与静态兜底开关止血。

端侧重试、熔断与降级的核心，是从单台终端“尽量抬高单次成功率”转向百万终端“避免联手压垮边缘与源站”。落地时可按四道防线组合：用单层 `10%` 重试预算和 `Idempotency-Key` 封顶流量倍率并阻断重复扣款；用加密真随机 Full Jitter 与 `Retry-After` 削平同步峰值；用 Google SRE `K = 2` 节流与 gRPC 令牌桶在过载初期自动收手；用边缘 `stale-if-error`、预渲染快照、虚拟排队和 Service Worker 本地骨架守住 `92%` 首屏可读性与月度错误预算。

上述机制都随客户端版本下发并长期运行在用户设备上。下一篇 [EDGE-15](./15-client-release-hotfix-longtail.md) 转向发布与长尾治理：如何借助灰度分桶、旧版本协议兼容、动态配置下发与端侧 Kill Switch 管控发出去就收不回来的千万级旧版客户端。

---

## 参考文献

[1] Marc Brooker (AWS Architecture Blog). Exponential Backoff and Jitter (2015) [https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)

[2] Marc Brooker (Amazon Builders' Library). Timeouts, retries, and backoff with jitter (2019) [https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)

[3] Becky Weiss, Mike Furr (Amazon Builders' Library). Static stability using Availability Zones (2019) [https://aws.amazon.com/builders-library/static-stability-using-availability-zones/](https://aws.amazon.com/builders-library/static-stability-using-availability-zones/)

[4] Google SRE Book (Chapter 22). Addressing Cascading Failures (2016) [https://sre.google/sre-book/addressing-cascading-failures/](https://sre.google/sre-book/addressing-cascading-failures/)

[5] Google SRE Book (Chapter 21). Handling Overload — Client-Side Throttling & Per-Client Retry Budgets (2016) [https://sre.google/sre-book/handling-overload/](https://sre.google/sre-book/handling-overload/)

[6] Google SRE Workbook. Managing Load (2018) [https://sre.google/workbook/managing-load/](https://sre.google/workbook/managing-load/)

[7] Envoy Proxy. Circuit breaking — Retry Budget Documentation (2026) [https://www.envoyproxy.io/docs/envoy/latest/configuration/upstream/cluster_manager/cluster_circuit_breakers](https://www.envoyproxy.io/docs/envoy/latest/configuration/upstream/cluster_manager/cluster_circuit_breakers)

[8] gRPC Project. gRPC Retry & Retry Throttling Guide (2026) [https://grpc.io/docs/guides/retry/](https://grpc.io/docs/guides/retry/)

[9] R. Fielding, M. Nottingham, J. Reschke (IETF). RFC 9110: HTTP Semantics — Idempotent Methods & Retry-After (2022) [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

[10] M. Nottingham (IETF). RFC 5861: HTTP Cache-Control Extensions for Stale Content (2010) [https://datatracker.ietf.org/doc/html/rfc5861](https://datatracker.ietf.org/doc/html/rfc5861)

[11] Jayadeba Jena, Sanjay Dalal, Dmitrii Tishkin (IETF HTTPAPI Draft). The Idempotency-Key HTTP Header Field (2026) [https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-idempotency-key-header](https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-idempotency-key-header)

[12] Stripe. Idempotent requests — Stripe API Reference (2026) [https://docs.stripe.com/api/idempotent_requests](https://docs.stripe.com/api/idempotent_requests)

[13] MDN Web Docs. Retry-After HTTP response header (2026) [https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Retry-After](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Retry-After)

[14] MDN Web Docs. Service Worker API (2026) [https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API](https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API)

[15] Google Chrome Developers (web.dev). Create an offline fallback page (2026) [https://web.dev/articles/offline-fallback-page](https://web.dev/articles/offline-fallback-page)

[16] Netflix. Hystrix Wiki — How it Works (Circuit Breaker & Fallback) (2018) [https://github.com/Netflix/Hystrix/wiki/How-it-Works](https://github.com/Netflix/Hystrix/wiki/How-it-Works)

[17] Resilience4j. CircuitBreaker Documentation (2026) [https://resilience4j.readme.io/docs/circuitbreaker](https://resilience4j.readme.io/docs/circuitbreaker)

[18] Martin Fowler. CircuitBreaker (2014) [https://martinfowler.com/bliki/CircuitBreaker.html](https://martinfowler.com/bliki/CircuitBreaker.html)

[19] Cloudflare. Cloudflare Waiting Room Documentation (2026) [https://developers.cloudflare.com/waiting-room/](https://developers.cloudflare.com/waiting-room/)

[20] Cloudflare. Always Online — Cloudflare Cache Documentation (2026) [https://developers.cloudflare.com/cache/about/always-online/](https://developers.cloudflare.com/cache/about/always-online/)

[21] Fastly. Serving stale content — Lifetime and revalidation (2026) [https://www.fastly.com/documentation/guides/concepts/edge-state/cache/stale/](https://www.fastly.com/documentation/guides/concepts/edge-state/cache/stale/)

[22] Jeffrey Dean, Luiz André Barroso. The Tail at Scale, Communications of the ACM, Vol. 56, No. 2 (2013) [https://research.google/pubs/the-tail-at-scale/](https://research.google/pubs/the-tail-at-scale/)

---

上一篇：[EDGE-13｜端侧与移动韧性｜移动端弱网与网络切换韧性：蜂窝/Wi-Fi 黑洞、QUIC 连接迁移、Happy Eyeballs 与断点续传](./13-mobile-weak-network-resilience.md) · [目录](./README.md) · 下一篇：[EDGE-15｜端侧与移动韧性｜前端与移动端发布韧性：灰度分桶、旧版本长尾协议兼容、动态下发与端侧 Kill Switch](./15-client-release-hotfix-longtail.md)
