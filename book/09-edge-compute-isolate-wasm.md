# EDGE-09｜边缘计算与流量治理｜边缘计算沙箱运行时：V8 Isolate 与 Wasm 冷启动、CPU 墙钟限额与多租户隔离边界

> **核心主张**：全球数百个边缘 POP 既装不下传统容器与微虚机的常驻内存开销，也承受不了百毫秒级冷启动。进程内轻沙箱（V8 Isolate 或 WebAssembly）把单机密度放大 `16×–32×`、将冷启动压至亚毫秒到毫秒级，但也带来了 `128 MB` 内存上限、CPU 与墙钟双预算分计、单请求 `6` 并发出站连接排队、递归自调用放大及同进程 Spectre 侧信道隔离五道硬约束。
>
> **问题边界**：本篇定量拆解边缘计算上线后最易触发线上故障的五类运行时边界——多租户内存超售 OOM、CPU Time 与 Wall-Clock Time 分计超限、出站连接槽位分批与响应体内存滞留、无跳数递归回环，以及同进程多租户隔离。

## 核心结论

- **边缘计算选用 V8 Isolate 与 WebAssembly 源于冷启动与密度双重物理约束**：在单台 `64 GiB` 边缘宿主机基线下，传统容器（冷启动 `450 ms`、单实例常驻 `64 MiB`）仅能常驻 `1,024` 个实例。AWS Firecracker microVM 在 USENIX NSDI 2020 论文中的公开基线为最小启动 ≤ `125 ms`、虚拟化开销 ≤ `5 MiB`、单机创建速率 `150` microVM/s [[13]](https://www.usenix.org/conference/nsdi20/presentation/agache) [[14]](https://firecracker-microvm.github.io/)；叠加轻运行时按 `32 MiB` 计，单机可常驻 `2,048` 个实例。进程内轻沙箱 V8 Isolate（`~5 ms` 启动、按 `4 MiB` 常驻计）与 Wasmtime AOT 实例（`~0.5 ms`、按 `2 MiB` 计）则将单机密度推高至 `16,384`（`16.0×`）与 `32,768`（`32.0×`，见算例 1）[[1]](https://developers.cloudflare.com/workers/reference/how-workers-works/) [[8]](https://www.fastly.com/documentation/guides/compute/developer-guides/sandbox-lifecycle/)。Cloudflare 还通过在 TLS 握手阶段按 SNI 预热 V8 Isolate，使终端感知冷启动趋近于零 [[5]](https://blog.cloudflare.com/eliminating-cold-starts-with-cloudflare-workers/)。
- **高超售边缘池抗不住同步大包缓冲，6.68% 租户并发达到上限即触发主机 OOM**：Cloudflare Workers 对单个 Isolate 设定 `128 MB` 内存上限 [[2]](https://developers.cloudflare.com/workers/platform/limits/)。在 `48 GiB` 计算池承载 `4,000` 活跃租户（稳态 `4 MiB`、上限 `128 MiB`，名义超售比 `10.42×`）的模型中，稳态占用率仅 `32.55%`。一旦 `6.68%`（`267.4` 个）租户同时把大响应体读入内存达到 `128 MiB`，宿主机计算池即触达 `100%`；并发比例升至 `8%` 时占用率冲到 `113.28%`，触发批量强驱逐（见算例 2）。因此边缘函数处理响应体应坚持流式管道（`ReadableStream` / `TransformStream`），避免整包 `await resp.text()`。
- **CPU Time 与 Wall-Clock Time 严格分离，且受单请求 6 并发出站连接约束**：按 Cloudflare Workers 限额，等待下游 `fetch()`、KV 或数据库 I/O 的墙钟时间不计入 CPU Time；Free 计划单请求 CPU 上限 `10 ms`，Paid 默认 `30 s`、最高 `5 min` [[2]](https://developers.cloudflare.com/workers/platform/limits/)。但本地同步解析大 JSON、压缩或复杂正则会直接消耗 CPU 配额：按 `80 MiB/s` 线性解析吞吐计，`1,024 KiB`（1 MiB）JSON 需 `12.50 ms` CPU，即超过 `10 ms` 限额（见算例 4）。同时每条请求最多保持 `6` 条并发出站连接（Free 最多 `50` 子请求、Paid `10,000` 子请求）：`K = 6` 路下游并发可将均值从串行 `214.0 ms` 压低 `81.78%` 至 `39.0 ms`；`K = 12` 超出 6 并发槽位后会被拆为 2 批，P99 从 `84.0 ms` 翻倍至 `164.0 ms`（见算例 3）[[2]](https://developers.cloudflare.com/workers/platform/limits/) [[3]](https://developers.cloudflare.com/workers/configuration/placement/)。
- **防递归自环与同进程侧信道（Spectre）隔离是边缘多租户的安全底线**：一条缺少跳数限制的二路递归回环（每跳 `20 ms`、扇出 `2`）在 `320 ms`（16 跳）内即可将单条请求放大至 `131,071` 次；设最大跳数 `max_hops = 3` 可将最坏放大封顶在 `15` 次，削减 `99.99%`（见算例 5）。在隔离层，进程内沙箱与邻租户共享虚拟地址空间或 CPU 微架构缓存，平台依靠 V8 Sandbox [[15]](https://v8.dev/blog/sandbox)、Wasmtime 内存保护页与 Spectre 边界缓解 [[11]](https://docs.wasmtime.dev/security.html)、执行期时钟冻结、禁原生代码及异常行为迁移隔离构建多层次防线 [[4]](https://developers.cloudflare.com/workers/reference/security-model/) [[16]](https://v8.dev/blog/spectre) [[20]](https://spectreattack.com/spectre.pdf)。

从全书四个工程维度看，本篇在路由与收敛层说明边缘节点就近执行与 Smart Placement（多跳 I/O 场景向数据源侧迁移）的延迟权衡。在命中与护源层剖析子请求扇出、未关闭响应体滞留以及递归回环对源站和配额的冲击。在端网与体验层量化冷启动预热、子请求分批与 CPU 超限中断对 TTFB 和可用率的影响。在经济与韧性层以超售临界模型、流式内存管控和多租户安全边界建立兼顾密度与隔离的发布门禁。

![边缘计算需依次过冷启动预热、CPU/内存预算与循环熔断四道关](assets/09-edge-compute-isolate-wasm/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 边缘 POP 为何放弃容器改用 V8 Isolate / Wasm | 冷启动拆解、TLS SNI 预热、单机实例密度对比 | Cloudflare Workers、Fastly Compute、Firecracker |
| 第 2 章 | 墙钟很短为何报 CPU 超限、多租户为何批量 OOM | CPU vs Wall-Clock 分计、内存超售临界、流式处理 | `ReadableStream`、Wasm 线性内存剖析 |
| 第 3 章 | 并行子请求超 6 路为何延迟翻倍、自调用如何耗尽配额 | 6 并发出站池、`body.cancel()`、Smart Placement、跳数熔断 | `Promise.all`、限流并发池、`X-Edge-Hops` |
| 第 4 章 | 同进程多租户如何抵御内存破坏与 Spectre 侧信道 | V8 Sandbox、Wasmtime 内存保护页、WASI 能力边界、时钟冻结 | `workerd`、Wasmtime、V8 Sandbox |
| 第 5 章 | Firecracker 与 V8 沙箱的公开工程基线与故障推演 | NSDI 2020 Firecracker、V8 Sandbox (2024) 与复合示意推演 | USENIX NSDI、V8 Blog、Wasmtime Docs |
| 第 6 章 | 值班排查 1102 CPU 超限、OOM、连接泄露与递归回环 | 12 项量化检查清单与可复现本地/边缘压测命令 | `wrangler`、`curl`、边缘日志剖析 |

---

## 第 1 章 · 为何边缘放弃容器转向 V8 Isolate 与 WebAssembly

在中心云数据中心，一台裸金属宿主机通常只服务少数长期在线的重型微服务，容器（OCI Container）或微虚机几百毫秒的冷启动和几十 MiB 的常驻内存可由常驻池摊薄。把计算下沉到全球 `200–300` 个边缘 POP 后，前提反转：每个 POP 的机柜功率与内存容量远小于中心大区，却需要随时响应数万乃至数百万租户的长尾突发流量。平台既无法在每个 POP 为每个租户常驻 Docker 容器，也不能让首条用户请求干等 450 ms 等待容器拉起。

### 1.1 算例 1：传统容器、Firecracker microVM、V8 Isolate 与 Wasm 密度对比

四种隔离技术构成了从硬件虚拟化到进程内轻沙箱的连续谱：
- **传统容器（Container）**：共享宿主机内核，但每个实例需要独立进程树、语言运行时（如 Node.js 或 Python 解释器）与文件系统命名空间，冷启动常见在数百毫秒级，单实例常驻基线约 `64 MiB`。
- **Firecracker microVM**：AWS 在 USENIX NSDI 2020 论文中公开的轻量级 KVM 虚拟化方案，裁去传统 QEMU 冗余设备模型，将最小启动压至 ≤ `125 ms`、虚拟化内存开销压至 ≤ `5 MiB`、单机创建速率达 `150` microVM/s [[13]](https://www.usenix.org/conference/nsdi20/presentation/agache) [[14]](https://firecracker-microvm.github.io/)。叠加客户机内核与精简运行时后，单实例常驻按 `32 MiB` 示意。
- **V8 Isolate（Cloudflare Workers / `workerd` [[1]](https://developers.cloudflare.com/workers/reference/how-workers-works/) [[7]](https://github.com/cloudflare/workerd)）**：在同一宿主进程内共享一份 V8 引擎二进制，仅为每个租户分配独立 JS 堆与执行上下文（Isolate），启动耗时缩至 `~5 ms`、轻常驻内存约 `4 MiB`。Cloudflare 在 TLS 握手收到客户端 `SNI` 扩展时即异步预热目标 Isolate，使 HTTP 请求抵达时沙箱已就绪，终端感知冷启动趋近 `0 ms` [[5]](https://blog.cloudflare.com/eliminating-cold-starts-with-cloudflare-workers/)。
- **WebAssembly 沙箱（Fastly Compute / Wasmtime [[8]](https://www.fastly.com/documentation/guides/compute/developer-guides/sandbox-lifecycle/) [[12]](https://docs.wasmtime.dev/stability-tiers.html) [[21]](https://webassembly.github.io/spec/core/)）**：将 Rust、Go 或编译型 JS 提前（AOT）编译为原生机器码，在每次请求到来时实例化独立线性内存（Linear Memory），实例化耗时压至亚毫秒级（`~0.5 ms`）、单实例轻量基线约 `2 MiB`。默认配置下每请求独立沙箱、用完即销毁，消除了跨请求全局变量污染；若为摊薄重初始化显式开启 opt-in 可复用沙箱，则同样须禁止在全局变量中存放用户态数据 [[8]](https://www.fastly.com/documentation/guides/compute/developer-guides/sandbox-lifecycle/) [[9]](https://www.fastly.com/documentation/guides/compute/developer-guides/)。

按 `calc/09.py` 算例 1 对比单台 `64 GiB`（`65,536 MiB`）内存预算下四类运行时的理论常驻密度：

| 运行时沙箱形态 | 典型冷启动耗时 | 单实例常驻基线 | 64 GiB 静态密度 | 相对容器密度增益 |
|---|---:|---:|---:|---:|
| 传统容器（Container） | 450.0 ms | 64.0 MiB | 1,024.0 实例 | 1.00× |
| Firecracker microVM（NSDI 2020 基线） | 125.0 ms | 32.0 MiB | 2,048.0 实例 | 2.00× |
| V8 Isolate 沙箱（TLS 预热趋近 0 ms） | 5.0 ms | 4.0 MiB | 16,384.0 实例 | 16.00× |
| Wasm / Wasmtime AOT 实例 | 0.5 ms | 2.0 MiB | 32,768.0 实例 | 32.00× |

![边缘沙箱放弃容器转向 V8 Isolate 与 Wasm：换取 16–32 倍密度](assets/09-edge-compute-isolate-wasm/fig-02.svg)

### 1.2 商业边缘计算分档：轻量头改写 vs 全功能沙箱

并非所有边缘逻辑都需要同等规格的沙箱。AWS CloudFront 将边缘计算划分为两档 [[17]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cloudfront-functions.html) [[19]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/lambda-at-the-edge.html)：
- **CloudFront Functions（极轻级）**：面向 URL 重写、请求头规范化、JWT 轻校验与缓存键构造。单函数代码体积上限 `10 KB`、最大内存 `2 MB`、亚毫秒级执行，单次调用最多发起 `1` 次网络调用（超时 `1 s`）[[18]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cloudfront-limits.html)。
- **Lambda@Edge / Cloudflare Workers / Fastly Compute（全功能级）**：支持流式改写响应体、并发聚合多路后端接口与访问边缘 KV 存储。Cloudflare Workers 提供 `128 MB` 内存、Paid 计划最高 `10,000` 子请求与默认 `30 s`（上限 `5 min`）CPU Time [[2]](https://developers.cloudflare.com/workers/platform/limits/)。

![主流商业边缘计算平台的沙箱内核、配额上限与适用边界对照](assets/09-edge-compute-isolate-wasm/fig-07.svg)

---

## 第 2 章 · 多租户内存超售 OOM 边界与 CPU / 墙钟双预算分计

进入边缘轻沙箱之后，传统微服务带来的两个编码习惯会很快超限：一是把大响应体整包读入内存做字符串拼接或 `JSON.parse`；二是把接口总响应时间（Wall-Clock Time）当作平台限流考核的 CPU Time。

### 2.1 算例 2：10.4 倍超售边缘池在 6.68% 租户并发满载时触发 OOM

边缘计算的成本优势依赖高比例的内存统计复用。单台 `64 GiB` 宿主机为内核、反向代理与本地缓存预留 `16 GiB` 后，剩余 `48 GiB`（`49,152 MiB`）计算池常驻 `4,000` 个活跃租户。若每租户名义内存上限为 `128 MiB`（对标 Cloudflare Workers `128 MB` [[2]](https://developers.cloudflare.com/workers/platform/limits/)），名义总配额高达 `512,000 MiB`，超售比达 `10.42×`。稳态下每租户仅占用 `4 MiB`，总占用 `16,000 MiB`（`32.55%`）。

大促高峰或通用 SDK 升级若导致大量租户同时缓存大响应体达到 `128 MiB` 上限（每突发租户净增 `124 MiB`），按 `calc/09.py` 算例 2 可得出宿主机内存池的临界曲线：

| 并发达到 128 MiB 租户占比 | 突发租户数量 | 宿主机计算池已用内存 | 48 GiB 计算池占用率 | 节点健康状态 |
|---:|---:|---:|---:|---|
| 0.0%（全稳态） | 0.0 | 16,000.0 MiB | 32.55% | 安全 |
| 2.0% | 80.0 | 25,920.0 MiB | 52.73% | 安全 |
| 5.0% | 200.0 | 40,800.0 MiB | 83.01% | 触发高水位回收 |
| 6.68%（临界点） | 267.4 | 49,152.0 MiB | 100.00% | 达到计算池上限 |
| 8.0% | 320.0 | 55,680.0 MiB | 113.28% | 批量强驱逐 / OOM |
| 10.0% | 400.0 | 65,600.0 MiB | 133.46% | 宿主级内存耗尽 |

![10.4 倍超售节点只需 6.7% 租户并发冲顶即击穿 48 GiB 内存池](assets/09-edge-compute-isolate-wasm/fig-03.svg)

除宿主机超售外，单个 Isolate 自身受 `128 MB` 内存配额约束。该限额按 Isolate 而非单次请求计算，一个 Isolate 通常并发复用服务同一租户的多条请求。按 Cloudflare Workers 机制，Isolate 超过 `128 MB` 时运行时默认允许在途请求完成并为后续请求创建新 Isolate；但在极端高负载或单次缓冲直接超出限额（如 `Memory limit would be exceeded before EOF`）时，运行时会中止请求并返回 Error `1102`（`exceededMemory`）[[2]](https://developers.cloudflare.com/workers/platform/limits/)。控制内存水位应坚持全程流式化：转发大文件直接 `return fetch(req)` 透传 `ReadableStream`，改写 HTML 使用流式解析器（如 `HTMLRewriter`），避免把几十 MiB 载荷整包 `arrayBuffer()` 拉进 V8 堆内存。

### 2.2 算例 4：CPU Time 与 Wall-Clock Time 分计及 1 MiB JSON 解析超限

边缘运行时将单次请求耗时拆为两条独立计量维度（见 Cloudflare Workers Limits [[2]](https://developers.cloudflare.com/workers/platform/limits/)）：
- **CPU Time**：CPU 实际执行租户 JS 或 Wasm 指令消耗的活跃计算时间。等待下游 `fetch()`、KV 读取或数据库网络 I/O 期间挂起的时钟不计入 CPU Time。
- **Wall-Clock Time（墙钟时间）**：从请求进入边缘到响应末字节发送完毕的物理流逝时间。

线上因此常见一类容易误判的报错：接口平均墙钟耗时只有 `130 ms`，但错误率升高并报 `Exceeded CPU Time Limit`（如 Free 计划 `10 ms` 上限）。按 `calc/09.py` 算例 4，设下游网络等待 `120 ms`、边缘同步 JSON 解析吞吐 `80 MiB/s`、CPU 上限 `10 ms`：

| 单次同步解析 JSON 载荷 | 消耗 CPU Time | 端到端墙钟耗时 | 10 ms CPU 预算占比 | 执行判定 |
|---:|---:|---:|---:|---|
| 100 KiB | 1.22 ms | 121.22 ms | 12.21% | 正常通过 |
| 500 KiB | 6.10 ms | 126.10 ms | 61.04% | 高水位预警 |
| 800 KiB | 9.77 ms | 129.77 ms | 97.66% | 逼近硬限 |
| 1,024 KiB（1 MiB） | 12.50 ms | 132.50 ms | 125.00% | 触发 CPU 超限中断 |
| 2,048 KiB（2 MiB） | 25.00 ms | 145.00 ms | 250.00% | 持续超限中断 |

![同步解析 1 MiB JSON 即可耗尽 10 ms CPU 预算，而墙钟看似充裕](assets/09-edge-compute-isolate-wasm/fig-05.svg)

图 5 标明了边缘计算的适用边界：边缘沙箱擅长低 CPU、轻状态、贴近终端的路由改写、鉴权、缓存拼接与轻量 A/B 分桶。涉及大 JSON 全量反序列化、图片重编码、重密码学计算或灾难性回溯正则（详见 EDGE-11）时，不仅容易超出 CPU 预算，还会抢占宿主机同核 CPU 拖累邻租户尾延迟，应下沉中心计算集群或改用原生流式 API。

---

## 第 3 章 · 子请求扇出、6 并发连接槽位泄露与递归回环熔断

边缘函数绝大多数耗时都在发起下游 `fetch()` 子请求，如聚合源站 API、查边缘 KV 或写鉴权日志。但边缘网络栈对单次请求的出站并发与跳数设有硬上限。

### 3.1 算例 3：单请求 6 并发出站连接上限与 Smart Placement 选址

以 Cloudflare Workers 为例，每条入站请求任意时刻最多同时保持 `6` 条等待响应头的并发出站连接，超出的第 7 个请求进入滑动队列，等待任一已有连接返回响应头后补位 [[2]](https://developers.cloudflare.com/workers/platform/limits/)。按 `calc/09.py` 算例 3，设边缘自身 CPU `4 ms`、单个下游均值 `35 ms` / P99 `80 ms`，采用同质固定耗时整批锁步近似（不计多路并发的 $`E[\max]`$ 尾延迟放大与滑动窗口提前补位效应），对比串行 `await` 循环与 `Promise.all` 并行调用在不同子请求数 $`K`$ 下的端到端延迟：

| 下游子请求数 ($`K`$) | 并行分批数（6 连接上限） | 串行 `await` 均值耗时 | 并行 `Promise.all` 均值 | 并行分批 P99 耗时 | 并行较串行均值削减 |
|---:|---:|---:|---:|---:|---:|
| 1 | 1 批 | 39.0 ms | 39.0 ms | 84.0 ms | 0.00% |
| 3 | 1 批 | 109.0 ms | 39.0 ms | 84.0 ms | 64.22% |
| 6 | 1 批（上限） | 214.0 ms | 39.0 ms | 84.0 ms | 81.78% |
| 12 | 2 批 | 424.0 ms | 74.0 ms | 164.0 ms | 82.55% |
| 18 | 3 批 | 634.0 ms | 109.0 ms | 244.0 ms | 82.81% |

![并行子请求可将 6 路扇出均值压低 82%，超 6 路触发分批翻倍](assets/09-edge-compute-isolate-wasm/fig-04.svg)

围绕这 6 条并发槽位，线上反复出现两类隐蔽故障：
1. **未消费 `fetch()` 响应体导致流内存滞留与旧运行时连接槽耗尽**：常见写法是在 `const r = await fetch(url)` 探测状态码后，只读 `r.status` 便丢弃 `r` 而不处理 `r.body`。按 2026 年 Cloudflare Workers 现行机制，6 并发出站上限仅统计仍在等待响应头的连接，响应头到达后即释放槽位 [[2]](https://developers.cloudflare.com/workers/platform/limits/)。但未关闭的响应体仍会滞留底层流缓冲并推高 `128 MB` Isolate 内存水位，在旧版 Workers 运行时或部分其他平台还会占满并发连接槽导致后续 `fetch()` 阻塞。对不读取正文的响应，显式调用 `await r.body?.cancel()` 释放流缓冲仍是必要习惯。
2. **多跳串行跨洲数据库访问反比直连更慢（Smart Placement 边界）**：若终端在东京、中心数据库在美东（跨太平洋 RTT `150 ms`），边缘函数在东京 POP 对美东数据库做 `4` 次串行往返查询，仅跨洋等待就高达 `600 ms`。此时应启用类似 Cloudflare Smart Placement [[3]](https://developers.cloudflare.com/workers/configuration/placement/) 的调度策略，把多跳后端往返函数迁移至靠近数据源的节点执行，让客户端只走 `1` 次跨洋 RTT，函数与数据库在局域内完成 4 次毫秒级往返。

### 3.2 算例 5：无跳数限制的递归回环在 320 ms 内放大至 13.1 万请求

边缘函数常作为反向代理按路径或请求头拼接 URL 发起 `fetch()`。若路由配置失误导致 Worker A 在特定路径下向自己绑定的公网域名再次发起 2 路子请求（分支因子 $`b = 2`$、单跳 `20 ms`），且代码和网关均未封顶跳数，累计子请求数将按几何级数 $`S(d) = 2^{d+1} - 1`$ 增长（见 `calc/09.py` 算例 5）：

| 递归跳数深度 ($`d`$) | 经过时间（20 ms/跳） | 无保护累计生成请求数 | 设 `max_hops = 3` 封顶值 | 封顶削减比例 |
|---:|---:|---:|---:|---:|
| 0 跳（入口） | 0.0 ms | 1 次 | 1 次 | 0.00% |
| 3 跳（上限） | 60.0 ms | 15 次 | 15 次 | 0.00% |
| 4 跳 | 80.0 ms | 31 次 | 15 次 | 51.61% |
| 8 跳 | 160.0 ms | 511 次 | 15 次 | 97.06% |
| 12 跳 | 240.0 ms | 8,191 次 | 15 次 | 99.82% |
| 16 跳 | 320.0 ms | 131,071 次 | 15 次 | 99.99% |

![无跳数保护的二路边缘递归回环 320 ms 即放大至 13.1 万请求](assets/09-edge-compute-isolate-wasm/fig-06.svg)

下面是一份满足跳数熔断、流式透传、显式关闭未消费响应体与禁用全局用户态四项约束的边缘 Worker 示范代码，兼容标准 WinterCG / `workerd` [[7]](https://github.com/cloudflare/workerd) 接口：

```javascript
const MAX_EDGE_HOPS = 3;
const ALLOWED_ORIGIN_HOSTS = new Set(["api-origin.internal.example"]);

export default {
  async fetch(request, env, ctx) {
    // 1. 递归回环硬熔断：严格校验非负整数（防负数绕过）；公网入口应结合平台 CDN-Loop / CF-Worker 或 HMAC 签名防客户端伪造
    const rawHops = request.headers.get("X-Edge-Hops") ?? "0";
    if (!/^\d+$/.test(rawHops)) {
      return new Response("Invalid hop header", { status: 400 });
    }
    const hops = Number.parseInt(rawHops, 10);
    if (hops >= MAX_EDGE_HOPS) {
      return new Response("Edge loop detected", { status: 508 });
    }

    // 2. 出站目标白名单 + 锁定协议/端口，并禁自动跟随重定向防 3xx 绕过白名单
    const originHost = env?.ORIGIN_HOST || "api-origin.internal.example";
    if (!ALLOWED_ORIGIN_HOSTS.has(originHost)) {
      return new Response("Forbidden upstream", { status: 403 });
    }
    const targetUrl = new URL(request.url);
    targetUrl.protocol = "https:";
    targetUrl.hostname = originHost;
    targetUrl.port = "";

    // 3. 条件探测示范（生产勿在热路径逐请求探测）：未消费响应体放入 try/finally 显式 cancel() 释放流内存
    if (env?.ENABLE_ORIGIN_PROBE === "1") {
      const health = await fetch("https://api-origin.internal.example/healthz", {
        signal: AbortSignal.timeout(500),
      });
      try {
        if (!health.ok) return new Response("Origin degraded", { status: 503 });
      } finally {
        await health.body?.cancel();
      }
    }

    // 4. 透传 ReadableStream（GET/HEAD 不传 body，避免违反 Fetch 规范抛 TypeError）
    const outHeaders = new Headers(request.headers);
    outHeaders.set("X-Edge-Hops", String(hops + 1));
    const hasBody = request.method !== "GET" && request.method !== "HEAD";
    return fetch(targetUrl.toString(), {
      method: request.method,
      headers: outHeaders,
      body: hasBody ? request.body : undefined,
      redirect: "manual",
    });
  },
};
```

---

## 第 4 章 · 多租户进程内隔离：Spectre 侧信道、V8 Sandbox 与 Wasmtime 边界

V8 Isolate 和 WebAssembly 运行时把成百上千个互不信任的租户放进了同一台物理机乃至同一个操作系统进程的地址空间。核心安全命题随之从操作系统内核权限检查，转向微架构与内存破坏级多租户隔离。

![从 Spectre 披露到 Firecracker 与 V8 Sandbox：边缘隔离三阶段演进](assets/09-edge-compute-isolate-wasm/fig-08.svg)

### 4.1 Spectre 推测执行侧信道与多层次运行隔离

2018 年公开、2019 年发表于 IEEE S&P 的 Spectre 攻击（Kocher et al.）揭示了乱序执行 CPU 的根本风险：攻击者即便遵循语言类型安全与内存边界检查，也能诱导 CPU 沿错误分支推测执行，把同进程内其他租户的敏感字节编码进 CPU L1 Cache 命中时间差并窃取 [[20]](https://spectreattack.com/spectre.pdf)。V8 团队在 *A year with Spectre: a V8 perspective* 中明确指出，仅靠软件编译器插入屏障无法以可接受的性能代价消除进程内 Spectre 读取 [[16]](https://v8.dev/blog/spectre)。

为此，以 Cloudflare Workers Security Model [[4]](https://developers.cloudflare.com/workers/reference/security-model/) [[6]](https://blog.cloudflare.com/mitigating-spectre-and-other-security-threats-the-cloudflare-workers-security-model/) 与 Wasmtime Security [[11]](https://docs.wasmtime.dev/security.html) 为代表的边缘平台构建了四层隔离机制：
- **禁止任意原生机器码与本地高精度计时**：沙箱不加载不可信原生二进制，并冻结 JS 时钟。`Date.now()` 仅在发生 I/O 时推进、执行期间不递增，同时禁止多线程与共享内存以防自制计时线程，从而阻断沙箱本地测量纳秒级 Cache 命中时间差；远端网络计时风险则交由动态进程隔离与内存重排共同缓释 [[4]](https://developers.cloudflare.com/workers/reference/security-model/) [[6]](https://blog.cloudflare.com/mitigating-spectre-and-other-security-threats-the-cloudflare-workers-security-model/)。
- **V8 Sandbox（进程内内存破坏隔离）**：2024 年 4 月随 Chrome 123 纳入 VRP 的 V8 Sandbox 将 V8 堆与易受损坏的指针限制在受控沙箱地址区间内，防止 V8 引擎自身的内存破坏漏洞横向越界读写宿主进程内存 [[15]](https://v8.dev/blog/sandbox)。
- **Wasmtime 虚拟内存保护页与 Spectre 边界缓解**：Wasmtime 在 64 位平台上利用大块虚拟地址保留区与硬件保护页（Guard Pages）把 WebAssembly 线性内存越界访问转为硬件异常终止，释放后清零线性内存，并对间接函数表调用（`call_indirect`）、跳转表（`br_table`）及动态线性内存边界检查实施 Spectre 缓解 [[11]](https://docs.wasmtime.dev/security.html)。配合 WASI（WebAssembly System Interface）能力模型，沙箱默认零文件系统、零网络权限，仅显式授予所需句柄 [[22]](https://wasi.dev/)。
- **行为检测与进程级回退隔离**：运行时一旦检测到疑似侧信道探测的高频异常循环或可疑内存访问模式，即对可疑租户降速、冻结或将其迁移到独立操作系统进程与容器池执行 [[4]](https://developers.cloudflare.com/workers/reference/security-model/)。

### 4.2 应用层防串号约束：热复用 Isolate 禁用全局可变用户态

即便平台在运行时层完成了多租户隔离，同一租户自己的热复用 Isolate 若代码写法不当也会发生跨用户串号。V8 Isolate 为降低冷启动开销，会在同一租户的连续请求之间热复用全局模块作用域变量（如 `let currentUser = null`）。如果把当前登录用户的 Token、会话或查询结果存进模块顶层变量，高并发下 A 用户的请求写完 `currentUser` 挂起等待 `await fetch()` 时，B 用户的请求切入读走的便是 A 用户的隐私。Fastly Compute 在默认每请求独立 Wasm 沙箱模式下从运行时消除了跨请求全局内存残留，但开启 opt-in 可复用沙箱时同样须防范全局可变状态 [[8]](https://www.fastly.com/documentation/guides/compute/developer-guides/sandbox-lifecycle/)。在 V8 Isolate 上，全局作用域只应存放只读常量与预编译静态正则，所有请求态数据应收敛在函数局部作用域内。

![边缘计算函数上线前六项资源与安全门禁](assets/09-edge-compute-isolate-wasm/fig-09.svg)

---

## 第 5 章 · 公开工程基线与复合故障推演

### 5.1 【公开事件·审计报告】AWS Firecracker（NSDI 2020）与边缘多租户隔离架构分水岭

- **背景与实测数据**：Alexandru Agache、Marc Brooker 等 AWS 工程师在 USENIX NSDI 2020 发表 *Firecracker: Lightweight Virtualization for Serverless Applications*，披露了 AWS Lambda 与 Fargate 在多租户隔离与冷启动密度之间取得的硬件虚拟化基线。通过用 Rust 编写极简 VMM 并裁剪传统虚拟设备，Firecracker 将单 microVM 最小启动时间压至 `≤ 125 ms`，虚拟化内存开销压至 `≤ 5 MiB`，单主机每秒可创建 `150` 个 microVM [[13]](https://www.usenix.org/conference/nsdi20/presentation/agache) [[14]](https://firecracker-microvm.github.io/)。
- **架构启示**：Firecracker 划清了中心 Serverless 与全球边缘计算的工程边界。对需要运行任意原生二进制、依赖强硬件级隔离的中心函数，Firecracker microVM 是主流基线；但对分布在全球数百个 POP、需要在用户请求路径上叠加 `< 5 ms` 逻辑的边缘网关层，125 ms 启动与 32 MiB 级常驻依然偏重。这正是 Cloudflare Workers（V8 Isolate 加 TLS 预热 [[5]](https://blog.cloudflare.com/eliminating-cold-starts-with-cloudflare-workers/)）与 Fastly Compute（WebAssembly 沙箱 [[8]](https://www.fastly.com/documentation/guides/compute/developer-guides/sandbox-lifecycle/)）转向进程内轻沙箱，并以 V8 Sandbox [[15]](https://v8.dev/blog/sandbox) 和 Wasmtime 保护页 [[11]](https://docs.wasmtime.dev/security.html) 补齐隔离边界的原因。

### 5.2 【示意】边缘聚合函数同时触发响应体滞留、CPU 超限与递归回环

以下为按机制构造的示意场景，数字来自 `calc/09.py` 算例推演。

某全球内容平台把中心网关的 BFF 聚合接口迁至边缘 V8 Isolate。该平台单 Isolate 内存上限 `128 MB`，单请求并发出站连接 `6` 条，测试期沿用 `10 ms` CPU 预算。代码中埋有三处问题。第一，循环里并发发出 `12` 个下游探测请求，其中 6 个健康检查 `fetch()` 后只判断 `resp.ok` 而漏调 `resp.body.cancel()`。第二，拿到主数据源返回的 `1,024 KiB`（1 MiB）商品列表 JSON 后直接整包 `await resp.json()` 做过滤拼接。第三，灰度开关命中旧路径时，边缘路由将请求转发回自己的公网子域且未校验 `X-Edge-Hops`，每跳再扇出 2 个子请求。

- **故障爆发**：上线灰度 3 分钟后三类上限同时触及。第一，`12` 路并发下游子请求超出单请求 `6` 并发等待响应头上限，被迫拆为 2 批，同质分批上界 P99 从 `84.0 ms` 翻倍至 `164.0 ms`；6 个未关闭的健康检查响应体持续滞留流缓冲内存，在旧版运行时还会占满并发槽位阻塞后续调用。第二，同步解析 `1,024 KiB` JSON 消耗 `12.50 ms` CPU Time（占 `10 ms` 预算 `125.0%`），大量请求在墙钟仅 `132.5 ms` 时即报 `1102` CPU 超限中断。并发高峰下同 Isolate 缓存多份大载荷叠加未取消响应体很快超过 `128 MB` 内存上限，触发频繁 Isolate 轮换与 `1102`（`exceededMemory`）请求中止。第三，灰度命中自调用路径后，二路递归在 `320 ms`（16 跳）内将单条请求放大至 `131,071` 次，迅速耗尽日请求配额并塞满边缘回源队列。
- **根治动作**：第一，将下游子请求合并削减至 ≤ `6` 路并用 `Promise.all` 单批并发（均值压至 `39.0 ms`），对所有不读正文的响应强制执行 `await resp.body?.cancel()`。第二，大载荷 JSON 下沉中心服务裁剪字段或改用流式 `TransformStream`，将单请求 CPU 压回 `1.22 ms`（预算占比 `12.21%`），并评估多跳数据库场景切换 Smart Placement。第三，在边缘入口加入 `X-Edge-Hops` 跳数校验（`MAX_EDGE_HOPS = 3`，最坏放大封顶 `15` 次，削减 `99.99%`）与出站目标白名单，并在 CI 中用本地 `workerd` 运行时强制跑并发与超限回归测试。

---

## 第 6 章 · Runbook：边缘沙箱冷启动、CPU/OOM 超限、连接泄露与防环排障清单

- [ ] **1. 区分「CPU Time 超限」与「Wall-Clock 超时」两类报错**：在边缘日志平台按错误码分组统计过去 15 分钟异常（如 Cloudflare Workers 的 `exceededCpu` / `1102` vs 下游 `524`/`504` 超时），分别导出 `cpuTimeMs` 与 `wallTimeMs` 的 P50/P99。判定：`wallTimeMs` 偏小（如 < `300 ms`）而 `cpuTimeMs` 逼近或超出配额（`10 ms` / `30 s`）说明瓶颈在本地 JSON 解析、加解密或正则回溯；若 `cpuTimeMs < 2 ms` 而 `wallTimeMs` 达数秒，瓶颈在下游慢 I/O、跨洲串行 RTT 或 6 并发连接槽排队。
- [ ] **2. 本地复现并量化边缘函数内存峰值与流式改造验证**：用本地 `workerd` / `wrangler dev` 或 Fastly Compute 本地测试环境（`fastly compute serve` [[10]](https://www.fastly.com/documentation/guides/compute/developer-guides/testing/)）向目标路由灌入 `2 MiB` 与 `10 MiB` 测试响应体，记录并发 50 路时的进程 RSS 峰值。判定：处理 `10 MiB` 响应时单请求内存增量接近整包大小（说明存在 `await resp.text()` / `arrayBuffer()` 全量缓冲），改为 `ReadableStream` 透传或 `HTMLRewriter` 流式改写。
- [ ] **3. 静态代码扫描排查「未关闭 `fetch()` 响应体」内存与流泄露**：在边缘函数代码库运行正则审计：`grep -rnE -A 6 'await[[:space:]]+fetch\(' src/`。判定：凡发起 `fetch()` 后仅读取 `status`/`headers` 而未调用 `.text()`/`.json()`/`.arrayBuffer()`/`.body.cancel()` 的分支，均在 `try/finally` 中补齐 `await resp.body?.cancel();`，释放响应体流内存，并在旧版运行时或其他平台避免占满出站并发槽。
- [ ] **4. 审计边缘函数串行 `await` 与出站并发分批瓶颈**：检查 `src/` 中是否存在 `for (...) { await fetch(...); }` 串行网络循环，并统计单请求最大 `Promise.all` 子请求数 `K`。判定：存在串行循环改为受控并发池（并发度 ≤ `6`）；若业务依赖多次串行往返中心数据库（如 `K ≥ 3` 次跨洲 RTT），启用 Smart Placement 将计算调度至靠近数据源的节点。
- [ ] **5. 验证递归回环熔断（`X-Edge-Hops`）是否生效**：向预发边缘端点手工注入超限跳数头探测：`curl -sS -D - -o /dev/null -H "X-Edge-Hops: 3" "https://<staging_domain>/api/edge-proxy" | tr -d '\r' | grep -iE '^(http/|x-edge-hops:)'`。判定：未返回 `508 Loop Detected`（或平台等价拒绝码）而继续转发回源时，说明递归防环未生效，发布前补齐跳数校验与出站 Host 白名单。
- [ ] **6. 扫描 V8 Isolate 模块顶层作用域排查跨请求串号风险**：检查所有边缘脚本顶层 `let`、`var` 及可变 `Map`/`Set`/`Array` 对象：`grep -rnE '^(export[[:space:]]+)?(let|var)[[:space:]]+|new[[:space:]]+(Map|Set)\(' src/`。判定：若顶层可变变量在请求处理函数中写入了用户凭证、Cookie、租户上下文或请求头，重构为请求局部作用域，或迁移至每请求独立实例的 Wasm 运行时。
- [ ] **7. 核查边缘函数冷启动占比与跨区 P99 尾延迟毛刺**：对冷门地区 POP 连续发 5 次探测请求，对比首包与热包扣除握手后的 TTFB：`for i in 1 2 3 4 5; do curl -sS -o /dev/null -w "#$i code=%{http_code} appconnect=%{time_appconnect} ttfb=%{time_starttransfer}\n" "https://<domain>/edge-ping"; done`。判定：首条请求扣除 `appconnect` 后 TTFB 高出后续 4 次 `> 50 ms` 时，核查代码包体积是否过大（引入重型 npm 依赖或同步顶层初始化耗时过长），精简顶层导入并做树摇（Tree-shaking）。
- [ ] **8. 检查代码包体积与运行时硬配额余量**：构建后统计未压缩打包体积（如 Cloudflare Workers 运行 `wrangler deploy --outdir bundled/ --dry-run` 查看 `Total Upload`，官方仅考核未压缩包体 `64 MiB` 上限，不限 gzip）及环境变量数量，对照平台限额（AWS CloudFront Functions `10 KB` 代码 / `2 MB` 内存；Cloudflare Workers `64 MiB` 未压缩包 / `128 MB` Isolate 内存 / `64`（Free）–`128`（Paid）环境变量 [[2]](https://developers.cloudflare.com/workers/platform/limits/) [[18]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cloudfront-limits.html)）。判定：代码包或环境变量逼近平台限额 `70%` 时拆分重模块，避免发布期或扩容期超限。
- [ ] **9. 排查边缘正则与 JSON 解析的 CPU 热点输入**：用含 `500 KiB` 嵌套 JSON 与长重复字符（如 `aaaaaaaaaaaaaaaaaaaaaaaa!`）的边界测试集压测本地边缘沙箱并采集 `cpuTimeMs`。判定：单次请求 `cpuTimeMs` 超过预算 `50%` 时，将嵌套正则替换为线性自动机或字符串原生扫描（见 EDGE-11），大载荷解析移回源站或分块流式处理。
- [ ] **10. 审计边缘出站目标域名白名单（防 SSRF 与意外回源循环）**：检查边缘代码中所有动态拼接 `fetch(url)` 的入口参数来源（Query、Header、Cookie）。判定：允许用户输入直接决定出站 `hostname` 或协议（如 `http://169.254.169.254`）且无显式白名单校验时，判定为高危 SSRF 阻断上线，改为固定上游 Host 映射表。
- [ ] **11. 核查边缘计算平台多租户安全与计时边界假设**：若边缘函数运行加密签名、敏感令牌比对或自定义防重放逻辑，核查是否使用恒定时间比对与标准 Web Crypto API（如 `crypto.subtle.verify()`），而非手写 JS 字节循环或依赖 `Date.now()` 生成唯一 ID（JS `Date.now()` 仅为毫秒级，且在 Cloudflare Workers 等沙箱执行期间冻结于上次 I/O 时间戳，单次调用内反复读取会碰撞）。判定：存在手写非恒定时间密钥比对或依赖 `Date.now()` 造 ID 的代码时，改为 `crypto.subtle.verify()`（Cloudflare Workers 可用其扩展 `crypto.subtle.timingSafeEqual`，Node 兼容层用 `node:crypto` 的 `timingSafeEqual`，Wasm/Rust 用 `subtle` crate）与 `crypto.randomUUID()`。
- [ ] **12. 线上突发 1102/OOM 或递归风暴时的 3 分钟应急止血**：按顺序执行：1）在边缘路由控制台将该前缀的 Worker/Compute 路由回滚至上一稳定版本或临时切换为 `Bypass` 直通缓存与源站；2）确认发生自调用递归放大时，在 WAF 或边缘规则层对携带高跳数头或来源为自家边缘出口 ASN 的循环路径返回 `508` 阻断；3）拉取异常时间窗边缘尾日志确认根因（CPU、128 MB OOM 或 6 连接阻塞）并补入本地回归测试后再灰度重放。

---

## 延伸阅读

- [EDGE-08｜缓存与源站防线｜全局瞬时失效与版本化缓存：Purge 广播一致性、Surrogate-Key 级联与不可变资产策略](./08-global-purge-cache-invalidation.md) — 边缘函数改写缓存键与标签头时的失效协同。
- [EDGE-10｜边缘计算与流量治理｜边缘状态同步与全球一致性：边缘 KV 最终一致延迟、Durable Objects 单点与读写分裂](./10-edge-state-kv-consistency.md) — 在无状态边缘沙箱之上叠加全球 KV 与单线程 Actor 强一致状态的延迟与吞吐边界。
- [EDGE-11｜边缘计算与流量治理｜边缘 L7 WAF、Bot 防护与 DDoS 清洗：规则误杀、ReDoS 自锁与清洗容量过载](./11-edge-waf-bot-ddos-mitigation.md) — 灾难性回溯正则（ReDoS）耗尽边缘 CPU 配额的机理与线性自动机根治。
- [SRE-Runtime · 语言运行时内存模型、GC 停顿与并发调度](https://zyaochen.github.io/sre-runtime/) — 中心后端 JVM / Go / Node.js 运行时与边缘轻沙箱的资源模型对照。
- [SRE-Security · 多租户隔离、SSRF 防护与密码学工程基线](https://zyaochen.github.io/sre-security/) — 零信任边界与安全编码规范。

---

## 参考文献

[1] Cloudflare. How Workers works — Cloudflare Workers Documentation (2026) [https://developers.cloudflare.com/workers/reference/how-workers-works/](https://developers.cloudflare.com/workers/reference/how-workers-works/)

[2] Cloudflare. Limits — Cloudflare Workers Documentation (2026) [https://developers.cloudflare.com/workers/platform/limits/](https://developers.cloudflare.com/workers/platform/limits/)

[3] Cloudflare. Placement (Smart Placement) — Cloudflare Workers Documentation (2026) [https://developers.cloudflare.com/workers/configuration/placement/](https://developers.cloudflare.com/workers/configuration/placement/)

[4] Cloudflare. Security model — Cloudflare Workers Documentation (2026) [https://developers.cloudflare.com/workers/reference/security-model/](https://developers.cloudflare.com/workers/reference/security-model/)

[5] Cloudflare Blog. Eliminating cold starts with Cloudflare Workers (2020) [https://blog.cloudflare.com/eliminating-cold-starts-with-cloudflare-workers/](https://blog.cloudflare.com/eliminating-cold-starts-with-cloudflare-workers/)

[6] Cloudflare Blog. Mitigating Spectre and Other Security Threats: The Cloudflare Workers Security Model (2018) [https://blog.cloudflare.com/mitigating-spectre-and-other-security-threats-the-cloudflare-workers-security-model/](https://blog.cloudflare.com/mitigating-spectre-and-other-security-threats-the-cloudflare-workers-security-model/)

[7] Cloudflare. workerd: The JavaScript / Wasm runtime that powers Cloudflare Workers, GitHub (2026) [https://github.com/cloudflare/workerd](https://github.com/cloudflare/workerd)

[8] Fastly. Sandbox execution lifecycle — Fastly Compute Documentation (2026) [https://www.fastly.com/documentation/guides/compute/developer-guides/sandbox-lifecycle/](https://www.fastly.com/documentation/guides/compute/developer-guides/sandbox-lifecycle/)

[9] Fastly. Compute Developer Guides — Fastly Documentation (2026) [https://www.fastly.com/documentation/guides/compute/developer-guides/](https://www.fastly.com/documentation/guides/compute/developer-guides/)

[10] Fastly. Testing and debugging on the Compute platform — Fastly Documentation (2026) [https://www.fastly.com/documentation/guides/compute/developer-guides/testing/](https://www.fastly.com/documentation/guides/compute/developer-guides/testing/)

[11] Bytecode Alliance (Wasmtime). Security — Wasmtime Documentation (2026) [https://docs.wasmtime.dev/security.html](https://docs.wasmtime.dev/security.html)

[12] Bytecode Alliance (Wasmtime). Tiers of support — Wasmtime Documentation (2026) [https://docs.wasmtime.dev/stability-tiers.html](https://docs.wasmtime.dev/stability-tiers.html)

[13] Alexandru Agache, Marc Brooker, Andreea Florescu, Alexandra Iordache, Anthony Liguori, Rolf Neugebauer, Phil Piwonka, Diana-Maria Popa (Amazon Web Services). Firecracker: Lightweight Virtualization for Serverless Applications, USENIX NSDI (2020) [https://www.usenix.org/conference/nsdi20/presentation/agache](https://www.usenix.org/conference/nsdi20/presentation/agache)

[14] AWS Open Source. Firecracker MicroVM Project Documentation (2026) [https://firecracker-microvm.github.io/](https://firecracker-microvm.github.io/)

[15] V8 Team. The V8 Sandbox — V8 Blog (2024) [https://v8.dev/blog/sandbox](https://v8.dev/blog/sandbox)

[16] V8 Team. A year with Spectre: a V8 perspective — V8 Blog (2019) [https://v8.dev/blog/spectre](https://v8.dev/blog/spectre)

[17] Amazon Web Services. Customize at the edge with CloudFront Functions — Amazon CloudFront Developer Guide (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cloudfront-functions.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cloudfront-functions.html)

[18] Amazon Web Services. Quotas — Amazon CloudFront Developer Guide (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cloudfront-limits.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cloudfront-limits.html)

[19] Amazon Web Services. Customize at the edge with Lambda@Edge — Amazon CloudFront Developer Guide (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/lambda-at-the-edge.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/lambda-at-the-edge.html)

[20] Paul Kocher, Jann Horn, Anders Fogh, Daniel Genkin, Daniel Gruss, Werner Haas, Mike Hamburg, Moritz Lipp, Stefan Mangard, Thomas Prescher, Michael Schwarz, Yuval Yarom. Spectre Attacks: Exploiting Speculative Execution, IEEE Symposium on Security and Privacy (2019) [https://spectreattack.com/spectre.pdf](https://spectreattack.com/spectre.pdf)

[21] W3C WebAssembly Community Group. WebAssembly Core Specification (2026) [https://webassembly.github.io/spec/core/](https://webassembly.github.io/spec/core/)

[22] Bytecode Alliance. WASI (WebAssembly System Interface) Overview (2026) [https://wasi.dev/](https://wasi.dev/)

---

上一篇：[EDGE-08｜缓存与源站防线｜全局瞬时失效与版本化缓存：Purge 广播一致性、Surrogate-Key 级联与不可变资产策略](./08-global-purge-cache-invalidation.md) · [目录](./README.md) · 下一篇：[EDGE-10｜边缘计算与流量治理｜边缘状态同步与全球一致性：边缘 KV 最终一致延迟、Durable Objects 单点与读写分裂](./10-edge-state-kv-consistency.md)
