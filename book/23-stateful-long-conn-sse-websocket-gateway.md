# EDGE-23｜边缘计算与流量治理｜百万级有状态长连接网关：WebSocket、SSE 与 LLM 流式接入的排空与防惊群

> 传统边缘代理面对的是毫秒级即生即灭的无状态短请求，而 WebSocket、Server-Sent Events（SSE）与大语言模型（LLM）Token 流式接入把边缘节点改造成了动辄驻留数十分钟的百万级有状态长连接网关。流量形态一旦从“按 QPS 瞬时吞吐”转向“按并发连接持续驻留”，容量红线、背压传导与发布治理规律都会发生根本反转。
>
> 空闲连接看似每条只占 28 KiB，弱网慢消费写缓冲一旦膨胀，100 万连接的内存需求会从 26.70 GiB 跃升至 240.33 GiB；下游移动终端静默掉线若未在 15 秒内向上游推理引擎透传取消信号，单条僵死 SSE 流就会把宝贵的 GPU KV Cache 槽位锁死 924.6 秒；发布期被动等待自然衰减需要 199.3 分钟才能清到 1% 以下，而单 POP 重启瞬间的百万客户端无抖动同步重连则会同时打爆 450 核 TLS 握手 CPU 与 150 万 QPS 的 `Last-Event-ID` 补拉回源。文中公开标准与工程资料核对于 2026 年 12 月。

## 核心结论

- **百万级长连接定容必须区分空闲态与慢消费写态，并提前打通上游 64k 端口墙**：依据 Linux 内核网络参数文档 [[1]](https://www.kernel.org/doc/html/latest/networking/ip-sysctl.html) 与 Cloudflare 出口临时端口治理实践 [[2]](https://blog.cloudflare.com/how-to-stop-running-out-of-ephemeral-ports-and-start-to-love-long-lived-connections/)，算例 1 表明 100 万并发长连接在调优事件循环空闲态下仅需 26.70 GiB（每连接 28.0 KiB），但在 30% 慢消费写缓冲膨胀下升至 90.79 GiB，100% 活跃写态更飙升至 240.33 GiB（9.0× 膨胀）。若网关以 1:1 方式透传至单一上游 VIP:Port，按 Linux 默认端口段（28,232 个）且保留 20% 余量需要 45 个源 IP，即便扩至 `10240-65535`（55,296 个）仍需 23 个源 IP；改用上游 HTTP/2 复用（100 流/TCP 连接）可将源 IP 需求压回 1 个。
- **LLM 流式接入默认优先 SSE over HTTP/2-3，并用 256 KiB 写封顶加 15 秒取消传播保护 GPU 显存**：对照 RFC 6455 WebSocket [[3]](https://datatracker.ietf.org/doc/html/rfc6455)、WHATWG SSE 规范 [[4]](https://html.spec.whatwg.org/multipage/server-sent-events.html) 与 RFC 9113/9114 HTTP/2-3 [[5]](https://datatracker.ietf.org/doc/html/rfc9113) [[6]](https://datatracker.ietf.org/doc/html/rfc9114)，文本对话场景下 SSE 无需 HTTP/1.1 Upgrade 独占 TCP，天然多路复用且自带 `Last-Event-ID` 续传。针对运营商 CGNAT 的 30–120 秒老化窗 [[7]](https://datatracker.ietf.org/doc/html/rfc5382)，算例 3 证明 25 秒抖动应用层心跳在 100 万连接下仅耗 40,000 帧/s 与 38.4 Mbps 即可保活 30 秒级移动 NAT。算例 2 进一步证明，面对 50,000 条活跃 LLM SSE 流中的 10% 静默黑洞慢消费者，若不设写缓冲上限并放任 Linux 默认 `tcp_retries2=15`（924.6 秒）[[8]](https://man7.org/linux/man-pages/man7/tcp.7.html)，网关写积压将达 5.59 GiB 且上游显存槽位被僵死拖占 15.41×；施以 256 KiB 单流写封顶、15 秒写超时切断并经 `RST_STREAM` 与 Go `context.Canceled` [[9]](https://pkg.go.dev/context) 向上游透传取消，可将写缓冲压至 1.22 GiB 并秒级回收 GPU KV Cache。
- **有状态网关发布严禁硬重启或无限被动等待，须改用按连接年龄分桶的主动平滑排空**：遵循 Envoy 优雅排空架构 [[10]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/operations/draining) 与 RFC 9110/9113 机制 [[11]](https://datatracker.ietf.org/doc/html/rfc9110)，算例 4 显示在中位寿命 30 分钟的长连接池中，被动等待 30 分钟仍有 50.0% 旧连接滞留，等至 1% 以下耗时高达 199.3 分钟，高频发布将叠加多代旧池推高 1.328× 以上冗余成本。改为 10 分钟 10 桶按年龄自老到新分批下发 HTTP/2 `GOAWAY` 或 WebSocket Close `1001 Going Away` 并携带随机抖动 `Retry-After`，重连速率稳控在 1,666.7 conn/s，滚动峰值冗余系数收敛在 1.15× 以内。
- **防御百万级断线重连惊群须同时拦截 TLS 握手 CPU 风暴与状态补拉回源放大**：依据 AWS 指数退避与全抖动分析 [[12]](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)、RFC 8446 TLS 1.3 会话复用 [[13]](https://datatracker.ietf.org/doc/html/rfc8446) 与 Google SRE 过载保护准则 [[14]](https://sre.google/sre-book/handling-overload/)，算例 5 表明单 POP 瞬断 100 万连接后若客户端 1 秒齐射，将瞬时吞噬 450.0 个 TLS vCPU 核心并打出 150 万 QPS 的 `Last-Event-ID` 补拉回源。组合客户端截断指数退避与 Full Jitter、服务端 10,000 conn/s 令牌桶准入（超额返回 503 + 抖动 `Retry-After`）、跨节点同步的 85% TLS 1.3 会话复用以及上游补拉折叠（0.3×），可在 100 秒内平稳收复全部 100 万连接，峰值 TLS 算力降至 1.4 vCPU、源站补拉峰值压至 3,000 QPS。

本篇隶属本书第三阶段“边缘计算与流量治理”，在边缘函数运行时（[EDGE-09](./09-edge-compute-isolate-wasm.md)）、边缘状态一致性（[EDGE-10](./10-edge-state-kv-consistency.md)）、边缘抗洪清洗（[EDGE-11](./11-edge-waf-bot-ddos-mitigation.md)）与流媒体分发（[EDGE-12](./12-streaming-media-edge-delivery.md)）的基础上，补齐“百万级有状态实时流式接入网关”的完整工程拼图。它向上承接边缘 TLS 1.3 / QUIC 传输与票据密钥轮换（[EDGE-04](./04-edge-tls-quic-http3.md)）以及移动端弱网切网与重试退避纪律（[EDGE-13](./13-mobile-weak-network-resilience.md)、[EDGE-14](./14-client-retry-backoff-degradation.md)），向下为单 POP 优雅摘除与跨商混沌逃逸（[EDGE-01](./01-anycast-bgp-edge-ingress.md)、[EDGE-20](./20-edge-chaos-pop-evacuation-drill.md)）提供长连接排空与抗惊群的底层机制，所有定量算例均可由 `calc/23.py` 与 `tools/arith.py` 现场复算，并同步收录于 [EDGE-21](./21-edge-runbook-index.md) 与 [EDGE-22](./22-edge-arithmetic.md)。

![百万级有状态长连接网关全链路治理：内存限额、背压取消、分桶排空与防惊群](assets/23-stateful-long-conn-sse-websocket-gateway/fig-01.svg)

图 1 勾勒了有状态长连接网关的四道连续工程护栏，全文各章问题定位与工具对应如下：

| 章节 | 回答的线上问题 | 核心工程机制 | 首选工具与参数 |
|---|---|---|---|
| 第 1 章 | 100 万并发长连接究竟要吃多少内存、为何上游还没打满先报 `EADDRNOTAVAIL` | 四层内存拆分、`SSL_MODE_RELEASE_BUFFERS`、多源 IP 池与 H2 上游复用 | `ss -s`、`/proc/net/sockstat`、`ip_local_port_range` |
| 第 2 章 | LLM 流式接入该选 SSE 还是 WebSocket、慢消费者为何把网关内存与 GPU 显存一起拖垮 | SSE over H2/H3、25 秒抖动心跳、256 KiB 写封顶、15 秒写超时与 `RST_STREAM` 取消 | `TCP_USER_TIMEOUT`、Go `context`、Envoy 缓冲限额 |
| 第 3 章 | 发版为何 30 分钟排不空旧节点、单 POP 重启为何瞬间打出 450 核 TLS 与百万补拉回源 | 10 桶年龄主动排空、`GOAWAY`/Close 1001、Full Jitter + 令牌桶准入 + 补拉折叠 | Envoy Drain、STEK 会话票据、令牌桶限流器 |
| 第 4 章 | 内核 sysctl、NGINX/Envoy 零缓冲流式配置、年龄分桶排空器与 Go 取消传播代码怎么写 | 生产级 `sysctl.conf`、NGINX/Envoy 片段、Python 调度器、Go SSE 写超时透传 | Linux sysctl、NGINX、Envoy、Python/Go 标准库 |
| 第 5 章 | 百万长连接网关上线前如何验收“不 OOM、不耗尽端口、不断流显存泄漏、抗住重启惊群” | 12 项内核水位、端口余量、慢消费断连、平滑排空与惊群混沌压测清单 | `ss`、`nstat`、`curl`、压测发包工具 |

---

## 第 1 章 · 百万级长连接的内存预算、内核参数与出口端口边界

无状态 CDN 节点把绝大部分内存留给页面缓存和磁盘热对象，活跃连接数通常只是瞬时并发 QPS 与平均响应时间的乘积（按利特尔定律，10 万 QPS × 50 ms 响应仅占 5,000 条活跃 TCP 连接）。换成 IM 长连接、实时行情推送或 LLM 对话流式网关，情况彻底倒转：即便每秒净消息速率不高，100 万台终端同时在线就意味着网关必须常驻 100 万个内核 Socket、100 万份 TLS 对称加密上下文以及 100 万个用户态连接对象。只要内存、内核水位与出口五元组这三项资源里有任何一项估算失准，集群就会在晚高峰或弱网抖动期连环失守。

### 1.1 算例 1：百万并发长连接的四层内存拆解与慢消费写放大

评估百万级长连接网关的内存下限，不能只看压测工具在局域网里连上 100 万条空 Socket 后的 `free -h` 读数。每一条真实生产连接由四个层次叠加构成，而且空闲态与活跃流式写态的开销相差近一个数量级：

1. **Linux 内核协议栈对象（12 KiB 空闲 → 84 KiB 活跃写）**：内核为每条已建立连接维护 `struct sock`、`struct tcp_sock`、`struct file`、`struct inode`、`struct dentry` 及 epoll 就绪表项，基础结构开销约 4 KiB。大头在于收发环形缓冲 `sk_buff`——通过 `net.ipv4.tcp_rmem` 与 `net.ipv4.tcp_wmem` 控制初始、默认与最大字节数 [[1]](https://www.kernel.org/doc/html/latest/networking/ip-sysctl.html)。将初始读写缓冲压到 4 KiB 读 + 4 KiB 写并开启 `tcp_moderate_rcvbuf=1` 时，空闲连接内核总开销可收敛在 12 KiB 左右；一旦进入流式发送且对端接收窗口变慢，写缓冲动态扩至 64 KiB、读缓冲占 16 KiB，单连接内核态占用迅速跳至 84 KiB。
2. **TLS 1.3 会话与记录缓冲层（8 KiB 空闲 → 40 KiB 活跃写）**：现代边缘入口几乎全部强制 TLS 1.3（见 [EDGE-04](./04-edge-tls-quic-http3.md)）。每条连接在 OpenSSL/BoringSSL 中持有 `SSL` 结构体、AEAD 密钥调度状态与加解密记录缓冲（单个 TLS 记录上限 16 KiB，收发双向默认常驻 32 KiB+）。启用 `SSL_MODE_RELEASE_BUFFERS` 后，连接无读写数据时自动归还记录缓冲，空闲 TLS 内存可压至约 8 KiB；进入活跃流式吐字写态时，记录层缓冲重新分配并叠加加密帧队列，升至约 40 KiB。
3. **用户态网关与协程/缓冲层（8 KiB 调优空闲 → 72 KiB 未调优协程 / 128 KiB 活跃写队列）**：基于 epoll/kqueue/io_uring 的单线程事件循环模型（NGINX、Envoy、Netty 或 Go 配合 netpoll/epoller 优化），每条空闲连接仅需维护元数据、定时器槽位与回调指针，约 8 KiB。若采用朴素的“每连接读写双 Goroutine + 默认 `bufio.NewReaderSize/WriterSize`”，即便连接一言不发，两个协程栈、GC 指针扫描开销与常驻缓冲也会把单连接总内存（含内核与 TLS）推高到 72 KiB 左右。更棘手的是业务写队列：当上游 LLM 推理引擎或消息广播源持续产生数据而下游终端网络拥塞时，用户态写队列很快堆积到 128 KiB 甚至数 MiB。

设总并发连接数为 $`N`$，活跃慢消费写态占比为 $`a`$，单连接空闲总内存为 $`M_{\text{idle}}`$（28.0 KiB），单连接活跃慢消费写态总内存为 $`M_{\text{active}}`$（252.0 KiB），则集群总内存下限为：

$$
M_{\text{total}} = \frac{N \cdot \big[(1 - a)\, M_{\text{idle}} + a\, M_{\text{active}}\big]}{1024^2}\quad (\text{GiB})
$$

用 `calc/23.py` 中的 `model1_million_conn_memory_and_ports` 核算 100 万并发连接在五种典型运行画像下的总内存与 128 GiB 物理机（按 75% 即 96 GiB 网关安全红线，预留 OS 页缓存与突发峰值）最少节点需求：

| 运行画像（100 万并发长连接） | 活跃写占比 | 单连接均摊内存（KiB） | 100 万连接总内存（GiB） | 128 GiB 机型最少节点数（96 GiB 红线） |
|---|---:|---:|---:|---:|
| 调优事件循环 · 100% 空闲态（释放 TLS 缓冲） | 0.0% | 28.0 | 26.70 | 1 台 |
| 常规混部 · 10% 活跃流式写 / 90% 空闲 | 10.0% | 50.4 | 48.07 | 1 台 |
| 未调优双协程模型 · 100% 空闲态（每连接 72 KiB） | 0.0% | 72.0 | 68.66 | 1 台 |
| 弱网高峰 · 30% 慢消费写缓冲膨胀 / 70% 空闲 | 30.0% | 95.2 | 90.79 | 1 台（已逼近 96 GiB 红线） |
| 极端拥塞 · 100% 活跃慢消费者写缓冲占满 | 100.0% | 252.0 | 240.33 | 3 台 |

![百万长连接内存非线性膨胀：100% 慢消费写态较调优空闲态暴涨 9 倍至 240.33 GiB](assets/23-stateful-long-conn-sse-websocket-gateway/fig-02.svg)

图 2 直观揭示了生产环境最常见的定容错觉：在实验室空跑 100 万条安静连接时，26.70 GiB 让团队误以为一台 64 GiB 机器就能轻松托底；但上线后只要遇到运营商区域弱网或大促全员广播，活跃慢消费比例从 10% 爬到 30% 时内存即突破 90.79 GiB，全量写缓冲打满时更直冲 240.33 GiB（相对空闲态放大 9.0×）。

比直接 OOM 更隐蔽的杀手是 Linux 内核的 `net.ipv4.tcp_mem` 三水位机制（单位为 4 KiB 内存页，分别为 `low`、`pressure`、`high`）[[1]](https://www.kernel.org/doc/html/latest/networking/ip-sysctl.html)。内核在启动时通常按物理内存的约 4.6% / 6.2% / 9.3% 自动设定这组阈值——在 128 GiB 宿主机上，`tcp_mem` 的 `pressure` 线默认往往只有约 8 GiB、`high` 线约 12 GiB。当 100 万连接仅靠内核收发缓冲就吃掉超过 12 GiB 时，内核立刻进入全局内存压力态（`tcp_memory_pressure` 置位），频繁触发 `tcp_prune_queue` 与 `tcp_collapse` 强行折叠 `sk_buff`、收紧接收窗口甚至直接静默丢弃已经到达网卡的合法数据包。监控上会看到 CPU 软中断（`%si`）莫名飙升、尾延迟暴涨、重传率跳水，但整机 `free` 内存还剩一半以上。因此，百万长连接专用宿主机必须显式放大 `tcp_mem` 的三水位（例如 128 GiB 宿主机允许 TCP 协议栈使用 32–48 GiB 页上限），同时严控 `tcp_rmem`/`tcp_wmem` 的默认值避免单条慢连接贪婪扩张。

![单条百万级长连接的四层内存拆解与上游端口四元组瓶颈](assets/23-stateful-long-conn-sse-websocket-gateway/fig-03.svg)

图 3 同时标出了除内存之外另一组必调的内核队列与描述符阈值：

- **文件描述符硬上限（`fs.file-max`、`fs.nr_open` 与进程 `LimitNOFILE`）**：每条前端入站连接占 1 个 fd，若网关以 1:1 模式向后端建立独立 TCP 连接则再占 1 个 fd，加上日志、epoll 实例与管理端口，单机承载 50 万–100 万并发须将 `fs.nr_open` 与 systemd `LimitNOFILE` 设为 2,097,152（200 万）以上，避免突发连接直接报 `EMFILE`（Too many open files）。
- **全连接与半连接队列（`net.core.somaxconn`、`net.ipv4.tcp_max_syn_backlog`、`net.core.netdev_max_backlog`）**：Linux 现代内核虽已将 `somaxconn` 默认值从 128 提高至 4,096，但面对单 POP 重启后的每秒数万级重连洪峰，4,096 的全连接队列在不到 200 ms 内就会溢出并静默丢弃握手完成的 `ACK`（`TcpExtListenOverflows` 与 `TcpExtListenDrops` 计数跳增）。生产长连接网关须将 `somaxconn`、`tcp_max_syn_backlog` 与应用层 `listen(backlog)` 同步调至 65,535，并将 `netdev_max_backlog` 调至 65,535–262,144，配合网卡多队列 RSS 把软中断均匀打散到全部 CPU 核心。
- **连接追踪表 `nf_conntrack` 绕过**：在百万级有状态网关主机上启用状态防火墙 `nf_conntrack` 是典型的性能自杀。单条 conntrack 表项占约 320 B 不可换出内核内存且伴随哈希锁争用，默认 65,536–262,144 的 `nf_conntrack_max` 几秒内就会打满并开始丢包（`nf_conntrack: table full, dropping packet`）。边缘长连接网关应通过 `iptables -t raw -j NOTRACK` 或 nftables `notrack` 彻底旁路 conntrack，把包过滤交给前置无状态 XDP/eBPF 清洗层（见 [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md)）。

### 1.2 上游五元组源端口墙：64k 端口耗尽、多源 IP 池与 HTTP/2 复用

不少工程师排查边缘长连接瓶颈时，容易把“入站连接上限”和“出站连接上限”混为一谈。TCP 连接由五元组 `{protocol, src_ip, src_port, dst_ip, dst_port}` 唯一标识。

- **入站侧（客户端 → 边缘网关 `:443`）**：固定的是 `{dst_ip, dst_port}`，变化的是全球数百万用户的 `{src_ip, src_port}`。因此单一边缘网关 VIP 的 `:443` 端口理论上可同时承接远超 65,535 条甚至千万级入站 TCP 连接，完全不受 64k 端口数限制。
- **出站侧（边缘网关 → 上游后端 VIP:Port）**：当边缘网关作为反向代理，把 100 万条客户端 WebSocket 或 SSE 连接以 1:1 长连接透传给同一台后端负载均衡 VIP（固定 `dst_ip` 与 `dst_port`）时，五元组中只剩下 `{src_ip, src_port}` 可变。如果网关主机只有一个出口源 IP，能发起的最大并发出站 TCP 连接数立刻撞死在 `net.ipv4.ip_local_port_range` 天花板上。

Linux 默认 `ip_local_port_range` 为 `32768 60999`，仅有 28,232 个临时端口 [[1]](https://www.kernel.org/doc/html/latest/networking/ip-sysctl.html)。即便将其拓宽到 `10240 65535`，单源 IP 极限也只有 55,296 个端口；考虑 `TIME_WAIT` 回收窗口与哈希碰撞退化，工程安全利用率红线应压在 80%（每源 IP 44,236 条活跃连接）。更关键的是，若应用在调用 `connect()` 前显式 `bind()` 指定源 IP 而不设 `IP_BIND_ADDRESS_NO_PORT` socket 选项，内核会在不知道目标 IP 的阶段就提前独占一个本地端口，使同一个源端口连复用到不同上游实 IP 都做不到。Cloudflare 在其出口端口工程实践中指出，结合 `IP_BIND_ADDRESS_NO_PORT` 选项、多上游目标实 IP 直连以及多出口源 IP 轮询池，才能让 Linux 真正按完整四元组（源 IP + 源端口 + 目标 IP + 目标端口）释放端口空间 [[2]](https://blog.cloudflare.com/how-to-stop-running-out-of-ephemeral-ports-and-start-to-love-long-lived-connections/)。

用 `calc/23.py` 的 `model1_million_conn_memory_and_ports` 核算 100 万并发客户端长连接在四种上游出口拓扑下所需的网关出口源 IP 数：

| 网关至上游出口拓扑方案（100 万并发客户端） | 单源 IP 端口数 | 80% 安全可用端口/IP | 所需上游 TCP 连接数 | 理论最少源 IP | 80% 安全源 IP 数 |
|---|---:|---:|---:|---:|---:|
| Linux 默认范围 `32768-60999`（1:1 透传单上游 VIP） | 28,232 | 22,585 | 1,000,000 | 36 个 | 45 个 |
| 扩容范围 `10240-65535`（1:1 透传单上游 VIP） | 55,296 | 44,236 | 1,000,000 | 19 个 | 23 个 |
| 扩容范围 + `IP_BIND_ADDRESS_NO_PORT` 直连 4 台上游实 IP | 55,296 | 44,236 | 250,000 / 上游 IP | 5 个 | 6 个 |
| 边缘收敛 + 上游 HTTP/2 多路复用（100 流/TCP 连接） | 55,296 | 44,236 | 10,000 | 1 个 | 1 个 |

这张表给出了非常明确的架构选型结论：除非协议强制要求逐连接透明穿透，否则把 100 万客户端 TCP 连接 1:1 镜像到后端集群是最昂贵的做法——既需要维护 23–45 个附加出口源 IP（在云厂商网卡 ENI 辅助 IP 配额下极易触顶），又把百万级 TCP 状态复制给了后端业务节点。最优实践是在边缘网关终结面向公网的 WebSocket/SSE/H3 连接，边缘到源站之间改用少量常驻的 HTTP/2 或 gRPC 多路复用连接池（例如每条上游连接承载 100 条逻辑流），100 万并发终端只需 10,000 条上游 TCP 连接，单个出口源 IP 就能轻松承接且把源站 Socket 内存直接砍掉 99%。

### 1.3 公开工程实践与【示意】内存端口复合故障推演

- 【公开工程实践】Discord 500 万并发实时网关演进（2017）[[15]](https://discord.com/blog/how-discord-scaled-elixir-to-5-000-000-concurrent-users)：Discord 在公开技术复盘中详述了将 Elixir/BEAM 实时 WebSocket 网关扩展至 500 万并发用户时的内存与状态瓶颈。面对海量常驻会话，团队发现单连接默认进程堆与高频广播扇出极易推高内存碎片与调度延迟，通过引入可控进程回收、状态分片（Guild 级隔离）与按需释放空闲连接缓冲区，把百万级长连接的常驻开销控制在可预测边界内，避免广播波峰把整个节点拖入 GC 与内存雪崩。
- 【公开工程实践】Cloudflare 出口临时端口治理与 Pingora 长连接代理（2022）[[2]](https://blog.cloudflare.com/how-to-stop-running-out-of-ephemeral-ports-and-start-to-love-long-lived-connections/) [[16]](https://blog.cloudflare.com/how-we-built-pingora-the-proxy-that-connects-cloudflare-to-the-internet/)：Cloudflare 公开披露，当边缘节点以传统方式向源站建立海量长连接时，单靠扩大 `ip_local_port_range` 很快会在热点目标 IP 上触发 `EADDRNOTAVAIL` 端口耗尽；改用 `IP_BIND_ADDRESS_NO_PORT` 叠加多源 IP 池，并在自研 Rust 代理 Pingora 中实现跨 Worker 线程共享上游长连接池（告别传统多进程架构下每个 Worker 各自建池的碎片化浪费），显著压低了边缘到源站的连接复用成本与内存占用，据其公开披露 Pingora 相比原架构降低了约 70% CPU 与 67% 内存消耗。
- 【示意】一次 LLM 流式发布引发的端口与 `tcp_mem` 双击故障：假设某 AI 对话平台在单座边缘 POP 部署了 4 台 128 GiB 网关机，每台规划承接 25 万并发 SSE 长连接，并沿用旧的 1:1 上游透传模式指向内部单一推理网关 VIP。上线首周日均活跃仅 15 万连接时一切平稳；某次营销活动将单 POP 并发推至 40 万（单机 10 万），恰好叠加区域运营商晚高峰拥塞，30% 流式对话进入慢消费写态。单机首先在 2.8 万上游连接处触碰默认 `32768-60999` 临时端口墙，新对话大面积返回 `502 Bad Gateway`；运维紧急扩容出口 IP 后，10 万条连接瞬时涌入且慢消费写缓冲膨胀至 9.1 GiB 仅内核层就击穿了 8 GiB 的默认 `tcp_mem` 压力线，触发内核持续 `prune` 丢包，导致已有对话全部卡死断流。复盘后团队将上游改为 HTTP/2 100 流/连接复用（上游 TCP 连接从 10 万降至 1,000 条），同时按算例 1 重算 `tcp_mem` 与单流 256 KiB 写缓冲硬封顶，彻底消除两类瓶颈。

---

## 第 2 章 · 流式协议选型、CGNAT 保活与 LLM 慢消费者背压取消

解决了单机能装下 100 万条 Socket 之后，紧接着面临第二道考题：这条长连接上跑什么协议、怎么穿越千奇百怪的移动运营商 NAT 而不静默失联，以及当上游是按毫秒消耗 GPU 显存的 LLM 推理引擎时，如何防止极少数弱网慢消费者把整座网关和整排 GPU 集群拖死。

### 2.1 四大流式协议工程选型：WebSocket、SSE、HTTP/2-3 Stream 与 MQTT

边缘实时流式网关常见的接入协议有四类，各自的底层语义与边缘适配成本差异极大。

![四大实时流式接入协议选型：WebSocket、SSE、H2/H3 与 MQTT](assets/23-stateful-long-conn-sse-websocket-gateway/fig-04.svg)

对照图 4 的四维选型矩阵，工程落地中需要盯紧四个关键细节：

1. **WebSocket（RFC 6455）的全双工代价与 H2/H3 演进** [[3]](https://datatracker.ietf.org/doc/html/rfc6455)：传统 WebSocket 跑在 HTTP/1.1 `Upgrade: websocket` 之上，一旦握手升级成功，该条 TCP 连接即退化为独占全双工帧流——浏览器打开 6 个标签页就需要 6 条独立 TCP + TLS 连接，边缘网关无法对其做多路复用。RFC 8441（HTTP/2 Extended CONNECT）[[17]](https://datatracker.ietf.org/doc/html/rfc8441) 与 RFC 9220（HTTP/3 Extended CONNECT）[[18]](https://datatracker.ietf.org/doc/html/rfc9220) 允许把 WebSocket 封装为 HTTP/2 或 HTTP/3 中的一条逻辑流，大幅缩减连接数；但生产中仍需确认全路径 CDN、L7 代理与客户端浏览器均已协商 `SETTINGS_ENABLE_CONNECT_PROTOCOL=1`，否则会静默回退到 HTTP/1.1 独占连接。此外，RFC 6455 原生具备 `Ping (0x9)` / `Pong (0xA)` 保活与 `Close 1001 (Going Away)` 排空状态码，但不提供内置消息序号续传，断线重连后必须由业务协议自建游标。
2. **SSE（Server-Sent Events，WHATWG HTML Living Standard）为何是 LLM 文本流式接入的默认首选** [[4]](https://html.spec.whatwg.org/multipage/server-sent-events.html)：大语言模型对话呈现高度不对称的流量模式——客户端发起一次几 KB 的 `POST` Prompt 请求，服务端在接下来 10–90 秒内单向持续吐出数百至数千个 Token。SSE 本质上是 `Content-Type: text/event-stream` 的标准 HTTP 分块响应流，具有三项天然优势：第一，运行在 HTTP/2（RFC 9113）[[5]](https://datatracker.ietf.org/doc/html/rfc9113) 或 HTTP/3（RFC 9114）[[6]](https://datatracker.ietf.org/doc/html/rfc9114) 之上时，同一域名下的多路对话自动复用单条 TLS/QUIC 连接，消除浏览器 HTTP/1.1 经典的“同域名 6 连接上限”锁死；第二，因为是标准 HTTP 响应，穿透企业防火墙、透明代理和边缘 WAF 的成功率显著高于 WebSocket Upgrade；第三，规范原生定义了 `id:`、`retry:` 与重连请求头 `Last-Event-ID`，天然契合断线断点续传。需要留意的工程陷阱是：浏览器原生 `EventSource` API 仅支持 `GET` 请求且不支持自定义 `Authorization` 请求头，LLM 场景（需要 `POST` 传递长上下文与 Bearer Token）通常改用 `fetch()` ReadableStream 解析 SSE 帧并在客户端 SDK 中显式复刻 `Last-Event-ID` 与带抖动退避重连。
3. **HTTP/2-3 Stream 与 gRPC 流式**：在原生 App、桌面客户端与“边缘网关 → 中心源站”内部主干路上，直接采用 HTTP/2/3 原生流式帧（或 gRPC Bidirectional Streaming）能同时获得帧级多路复用、单流滑动窗口流控（RFC 9113 `WINDOW_UPDATE`）以及精准的 `RST_STREAM` 单流取消能力，单流慢消费不会像 HTTP/1.1 那样阻塞相邻业务，但须留意 HTTP/2 下如果把整条 TCP 连接的连接级流控窗口耗尽，仍会引发跨流队头阻塞；HTTP/3 基于 QUIC 独立流则彻底消除了传输层跨流队头阻塞，仅需保留对 4%–8% UDP/443 封锁网络的 Happy Eyeballs 回退（见 [EDGE-04](./04-edge-tls-quic-http3.md) 与 [EDGE-13](./13-mobile-weak-network-resilience.md)）。
4. **MQTT 5.0（OASIS）** [[19]](https://docs.oasis-open.org/mqtt/mqtt/v5.0/mqtt-v5.0.html)：针对极弱网 IoT 传感器或低功耗移动推送，MQTT 5.0 最小仅 2 字节固定包头，原生内建 Keep Alive、Session Expiry Interval、Reason Code 断开通知与遗嘱消息（LWT），在边缘常封装在 TLS 443 端口的 WebSocket 之上兼顾弱网省流量与防火墙穿透。

### 2.2 算例 2：LLM 流式 SSE 慢消费者写缓冲积压与 GPU 显存僵尸占坑

普通短请求一旦下游网络卡顿，边缘代理通常在几秒内读完源站响应并缓存到本地内存，源站立刻释放工作线程。LLM 流式推理彻底打破了这种隔离：单次长上下文生成（例如输出 4,800 个 Token，耗时 60 秒）期间，上游推理引擎（如 vLLM/TensorRT-LLM）必须在 GPU HBM 中持续锁定该请求的 KV Cache 块（在 16k–32k 上下文规模下，单条并发请求轻松占据 0.5–2.0 GiB 显存，此处取典型基准 1.0 GiB/流）。

设一座边缘流式网关当前承载 50,000 条并发活跃 LLM SSE 生成流，单流上游平均吐字速率为 80 tokens/s、每条 SSE JSON 封装帧约 250 B，即上游产生速率 $`R_{\text{gen}} = 20.0\text{ KB/s}`$（160 kbps），单次生成时长 $`D = 60\text{ s}`$。假设其中 10%（5,000 条流）的移动用户处于弱网、电梯切换或直接锁屏熄屏导致 TCP 静默黑洞。

若边缘网关既没有对单条流设置用户态写缓冲上限，又没有缩短底层写超时，后果会沿着两条路径同时爆发：

- **网关侧写缓冲膨胀（Write Buffer Bloat）**：每秒未能发出的净缺口字节 $`\Delta R = \max(0, R_{\text{gen}} - R_{\text{cli}})`$ 全部堆积在网关内存队列里。对完全黑洞（$`R_{\text{cli}} = 0`$）的客户端，60 秒内单流即积压 1,200 KB（1,171.9 KiB），5,000 条黑洞流瞬时吃掉 5.59 GiB 额外内存；若并发升至 50 万流且弱网比例抬升，网关会迅速被慢消费者拖向 OOM。
- **上游 GPU KV Cache 僵尸占坑（Zombie Slot Pinning）**：更致命的是连接断开的感知延迟。当手机突然断网或运营商 NAT 静默丢弃映射表项时，网关发出的最后一个数据包永远收不到 `ACK` 也不会收到 `RST`。在 Linux 默认参数 `net.ipv4.tcp_retries2 = 15` 下，内核会执行指数退避重传长达约 924.6 秒（15.4 分钟）才把该 Socket 判死并返回 `ETIMEDOUT` [[8]](https://man7.org/linux/man-pages/man7/tcp.7.html) [[20]](https://blog.cloudflare.com/when-tcp-sockets-refuse-to-die/)。如果边缘网关在写满内核 `SO_SNDBUF` 后只是阻塞等待写就绪而未主动超时断开，或者断开了前端连接却忘记向上游发送 HTTP/2 `RST_STREAM (CANCEL)` 取消信号，上游推理引擎就会傻傻地把 1.0 GiB 的 GPU KV Cache 槽位拖占至整条流异常超期，稳态下等效把僵尸显存占用倍率放大到 $`924.6 / 60 = 15.41\times`$。

用 `calc/23.py` 中的 `model2_llm_streaming_slow_consumer_backpressure` 精确对照五种下游速率与背压护栏下的网关内存与上游显存压力：

| 下游链路与网关背压策略（5 万活跃流中 5,000 条慢流） | 下游速率（KB/s） | 积压缺口（KB/s） | 单慢流缓冲（KiB） | 5k 慢流网关总缓冲（GiB） | 上游槽位占用时长（s） | 稳态僵尸占用倍率 | 等效显存占压（GiB） |
|---|---:|---:|---:|---:|---:|---:|---:|
| 正常链路（500 KB/s 下游，无积压） | 500.0 | 0.0 | 0.0 | 0.00 | 60.0 | 1.00× | 5,000.0 |
| 轻度拥塞（12 KB/s 下游，无缓冲封顶） | 12.0 | 8.0 | 468.8 | 2.24 | 60.0 | 1.00× | 5,000.0 |
| 弱网后台（2 KB/s 下游，无缓冲封顶） | 2.0 | 18.0 | 1,054.7 | 5.03 | 60.0 | 1.00× | 5,000.0 |
| 静默黑洞（0 KB/s，无封顶 + 默认 `tcp_retries2=15`） | 0.0 | 20.0 | 1,171.9 | 5.59 | 924.6 | 15.41× | 77,050.0 |
| 静默黑洞 + 256 KiB 写封顶 + 15 s 取消透传 | 0.0 | 20.0 | 256.0 | 1.22 | 15.0 | 0.25× | 1,250.0 |

![LLM 流式慢消费背压取消链：256 KiB 封顶加 15 s 释显存](assets/23-stateful-long-conn-sse-websocket-gateway/fig-05.svg)

图 5 给出了必须端到端闭环的三重慢消费者止损链，缺一不可：

1. **单流写缓冲硬封顶（`<= 256 KiB`）与零代理缓冲**：NGINX 必须对 SSE 路由显式配置 `proxy_buffering off` 或由上游返回 `X-Accel-Buffering: no`，Envoy 则通过 `per_connection_buffer_limit_bytes`（256 KiB）设防；应用层网关对每条流维护有界输出队列，一旦队列触达 256 KiB 且连续 15 秒无法完成有效 `Flush`，立即判定为不可恢复的慢消费者或黑洞并主动切断下游连接。
2. **内核 `TCP_USER_TIMEOUT` 兜底消灭 924 秒僵尸 Socket**：正如 Cloudflare 在《When TCP sockets refuse to die》一文中剖析的 [[20]](https://blog.cloudflare.com/when-tcp-sockets-refuse-to-die/)，当发送队列中存在未确认数据时，Linux 的 `SO_KEEPALIVE` 根本不会启动，真正生效的是 `tcp_retries2` 或 Socket 级选项 `TCP_USER_TIMEOUT` [[8]](https://man7.org/linux/man-pages/man7/tcp.7.html)。将流式网关每条连接的 `TCP_USER_TIMEOUT` 设为 15,000 ms（15 秒），即可强制内核在 15 秒未收到对端 `ACK` 时立即报错唤醒 epoll，把僵死连接检测时间缩短 61.6×。
3. **端到端取消信号透传（`RST_STREAM` → `context.Canceled` → 推理引擎 Abort）**：边缘网关在检测到下游关闭、写超时或触发 256 KiB 写封顶时，必须在毫秒级向上游发送 HTTP/2 `RST_STREAM (CANCEL)`（或关闭上游独立流）。中间调度层监听请求上下文 `ctx.Done()` [[9]](https://pkg.go.dev/context) 并向 LLM 推理引擎触发 `abort_request`，立即停止后续 Token 解码并归还 GPU KV Cache 显存块。若网关与推理集群之间存在额外 L7 负载均衡，还必须逐跳核验该代理是否开启“下游断开立即取消上游”（如 NGINX `proxy_ignore_client_abort off`），任何一跳把取消信号吞掉都会导致显存持续泄漏。

### 2.3 算例 3：运营商 CGNAT 老化窗与百万连接心跳开销权衡

维持长连接活性的最大外部敌人是终端与边缘之间的运营商级 NAT（CGNAT）、家用路由器与企业有状态防火墙。尽管 IETF RFC 5382（后续经 RFC 7857 修订）建议 NAT 设备对已建立 TCP 会话的空闲映射超时不得短于 2 小时 4 分钟 [[7]](https://datatracker.ietf.org/doc/html/rfc5382) [[21]](https://datatracker.ietf.org/doc/html/rfc7857)，但现实中的移动蜂窝 CGNAT 面临严重的公网 IPv4 地址枯竭，大量运营商实际将空闲 TCP 映射回收时间压到 30–120 秒（部分严苛企业防火墙甚至低至 30 秒）。与此同时，Linux 默认内核 `tcp_keepalive_time = 7200` 秒（2 小时）[[1]](https://www.kernel.org/doc/html/latest/networking/ip-sysctl.html)，对移动 CGNAT 而言完全形同虚设。

一旦 CGNAT 静默删除映射表项，客户端与网关双方都以为连接依然处于 `ESTABLISHED` 状态，直到某一方发包被 NAT 丢弃或回 `RST` 才察觉断链，形成“半开僵死连接（Half-Open Zombie Connection）”。靠应用层定期双向心跳（WebSocket `Ping/Pong` 帧、HTTP/2 `PING` 帧或 SSE 注释帧 `:keepalive\n\n`）可以同时完成两件事：在 CGNAT 老化前刷新映射计时器，以及在有限时间内检出半开死链。

心跳周期 $`T_{\text{hb}}`$ 的设定存在清晰的定量权衡：过密（如 5 秒）会在 100 万连接上制造 200,000 帧/s 的无效中断并反复唤醒手机基带射频耗尽电量；过疏（如 60–300 秒）则会大面积跌破 30 秒移动 CGNAT 老化线。用 `calc/23.py` 的 `model3_keepalive_nat_and_heartbeat_overhead` 核算 100 万并发连接（按单次 WebSocket Ping/Pong 往返 120 B 含 TCP/IP/TLS 封装，读超时 10 秒）在六档心跳周期下的全局资源开销与存活边界：

| 心跳周期 $`T_{\text{hb}}`$（s） | 全局心跳频率（帧/s） | 全局心跳带宽（Mbps） | 最坏死链检出时长（s） | 30 s 激进移动 CGNAT | 60 s 常规移动 CGNAT |
|---:|---:|---:|---:|---|---|
| 5 | 200,000.0 | 192.00 | 15.0 | 存活（基带耗电过高） | 存活 |
| 15 | 66,666.7 | 64.00 | 25.0 | 存活 | 存活 |
| 25 | 40,000.0 | 38.40 | 35.0 | 存活（推荐甜点） | 存活 |
| 60 | 16,666.7 | 16.00 | 70.0 | 断链（静默黑洞） | 临界/断链 |
| 120 | 8,333.3 | 8.00 | 130.0 | 断链（静默黑洞） | 临界/断链 |
| 300 | 3,333.3 | 3.20 | 310.0 | 断链（静默黑洞） | 临界/断链 |

![心跳保活与 CGNAT 权衡：25 s 周期仅耗 38.4 Mbps 保活 30 s NAT](assets/23-stateful-long-conn-sse-websocket-gateway/fig-06.svg)

图 6 指出了一条实用的工程甜点：**25 秒基准周期叠加 ±20% 随机抖动（20–30 秒区间）+ 10 秒 Pong 读超时**。它在 100 万并发连接上仅占用 40,000 帧/s 与 38.4 Mbps 带宽（不到单张 100G 网卡的 0.04%），却能稳稳保活 30 秒级移动 CGNAT 并在最坏 35 秒内剔除半开死链。落地时还须补上两条细节：

- **业务流量抑制冗余心跳（Activity-Based Reset）**：只要某条连接在过去 25 秒内已经收发过真实业务 Token 或消息帧，就自动重置其心跳计时器，无需额外发空包；LLM 活跃吐字阶段仅需在首字节等待（TTFT，如长推理思考阶段超过 15 秒无输出）时由网关向 SSE 流发送 `:ping\n\n` 注释帧，防止中间 CDN 或浏览器误判读取超时而中断生成。
- **防心跳同频共振**：禁止使用全局统一时钟整秒遍历全量连接群发心跳，必须按连接建立时间的哈希或随机偏移打散到时间轮（Timing Wheel）的 25 个槽位中，确保每秒精确平滑触发 1/25 的连接，避免网关 CPU 出现周期性尖刺。

---

## 第 3 章 · 发布期平滑排空、跨 POP 迁移与断线重连惊群防御

前两章解决的是“稳态跑得住”，但长连接网关在生产中最常翻车的时刻恰恰是“变化时刻”——每周多次的灰度发版、集群扩缩容、单 POP 计划维护摘流，以及毫无征兆的单机宕机或四层 LB 重启。短连接网关发版只需从上游摘除权重等 5 秒就能自然排空，长连接网关如果照搬这套运维惯性，要么发一次版卡 3 个小时、要么一刀切引发百万级重连雪崩。

### 3.1 算例 4：被动自然衰减长尾 vs 按连接年龄分桶的主动排空算术

在有状态网关中，客户端连接寿命往往服从长尾分布（以中位寿命 $`L_{\text{med}} = 30\text{ min}`$ 的指数模型作工程保守近似，衰减率 $`\lambda = \ln 2 / L_{\text{med}}`$）。当发布系统将旧版网关实例从 L4/Anycast 负载均衡权重中摘除（停止接收新连接）后，经过时间 $`t`$ 仍残留在旧池上的连接比例为：

$$
R_{\text{passive}}(t) = e^{-\lambda t} = 2^{-t / L_{\text{med}}}
$$

若发布节奏为每 $`T_{\text{deploy}}`$ 分钟发布一次，且旧池被动等待多代共存直至自然耗尽，则集群中同时在位的历史版本总容量冗余系数（含新池与前 $`G-1`$ 代旧池）为：

$$
F_{\text{multi-gen}} = \sum_{k=0}^{G-1} e^{-\lambda k T_{\text{deploy}}}
$$

用 `calc/23.py` 的 `model4_graceful_drain_dual_pool_redundancy` 核算 100 万并发、中位寿命 30 分钟场景下“被动自然衰减”与“按连接年龄分桶主动排空”的定量差距：

| 被动等待时长 $`t`$（min） | 旧池残余连接占比 | 旧池残余连接数（条） | 单次发布双池峰值容量系数 | 工程影响判定 |
|---:|---:|---:|---:|---|
| 5.0 | 89.09% | 890,899 | 1.891× | 几乎未排空，强杀即引发近百万重连风暴 |
| 15.0 | 70.71% | 707,107 | 1.707× | 仍有超七成老连接粘在旧二进制上 |
| 30.0 | 50.00% | 500,000 | 1.500× | 耗时半小时仅排出一半 |
| 60.0 | 25.00% | 250,000 | 1.250× | 每小时发一版时 4 代叠加冗余达 1.328× |
| 120.0 | 6.25% | 62,500 | 1.062× | 距清至 1% 以下仍需等到 199.3 min |

| 主动年龄分桶排空窗口 $`W_{\text{drain}}`$（s） | 恒定重连速率（conn/s） | 10 桶每波间隔（s） | 滚动波次峰值冗余系数 | 整池蓝绿冗余系数 |
|---:|---:|---:|---:|---:|
| 60 | 16,666.7 | 6.0 | 1.15× | 2.00× |
| 300 | 3,333.3 | 30.0 | 1.15× | 2.00× |
| 600 | 1,666.7 | 60.0 | 1.15× | 2.00× |
| 1200 | 833.3 | 120.0 | 1.15× | 2.00× |

![发布期被动排空 30 分钟仍留 50% 旧连接，需 199.3 分钟才降至 1% 以下](assets/23-stateful-long-conn-sse-websocket-gateway/fig-07.svg)

图 7 把发布期的两难摊在了明面上：被动等待自然衰减到 1% 以下需要整整 199.3 分钟（3.3 小时），既拖垮敏捷发布节奏，又在每小时发布一次的高频场景下叠加出 1.328× 的多代旧池冗余（若每 15 分钟发布一次更会堆出超 2.5× 闲置机器）；反过来，如果不等排空直接 `SIGTERM`/`SIGKILL` 硬杀旧 Pod，89 万–100 万条连接会在 1 秒内同时断开并反手击穿新池。

工程上唯一兼顾“10 分钟内发完版”与“零重连尖峰”的解法是**协议感知的年龄分桶主动平滑排空** [[10]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/operations/draining)：

1. **先摘入站、再分 10 桶自老向新驱逐**：实例进入 `DRAINING` 态后，健康检查先返回非就绪状态（使 L4/BGP 停止分配新连接，但保留存量流转发；跨 POP 摘除同步叠加 [EDGE-01](./01-anycast-bgp-edge-ingress.md) 的 RFC 8326 `GRACEFUL_SHUTDOWN`）。随后网关按连接存活年龄将本机存量连接分为 10 个等量桶，优先驱逐最老的 10% 连接（通常对应已经完成上一轮对话、处于空闲态的会话），每隔 60 秒推进一个桶，在 600 秒（10 分钟）内把 100 万连接的迁移摊平到区区 1,666.7 conn/s。
2. **协议级优雅劝退 + 业务安全点避让**：
   - **HTTP/2 & HTTP/3（SSE / 流式 RPC）**：按 RFC 9113 两阶段 `GOAWAY` 机制 [[5]](https://datatracker.ietf.org/doc/html/rfc9113)，先发送 `last_stream_id = 2^31 - 1` 的探测性 `GOAWAY` 告知客户端不再开启新流，等待 1 个 RTT 确认在途请求到达后再发精确 `last_stream_id` 的终结 `GOAWAY`。正在吐字的 LLM SSE 流继续正常完成当前回答（不把用户的半句生成掐断），结束后客户端在下一次提问时自动无缝新建连接到新版本实例。
   - **WebSocket（RFC 6455）**：向待驱逐桶内的连接下发带业务载荷的自定义控制帧（告知推荐重连延迟抖动区间，如 `reconnect_jitter_ms: [1000, 15000]`）或标准 `Close 1001 (Going Away)` 状态码 [[3]](https://datatracker.ietf.org/doc/html/rfc6455)。客户端收到 `1001` 后执行“先建新连、后断旧连（Make-Before-Break）”切换，在老连接释放前就在新版本实例上完成鉴权与订阅，用户侧零闪断。
3. **跨 POP 迁移的状态解耦**：若需要将整座 POP 的长连接迁往邻近健康 POP（如机房维护或光缆割接，见 [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md)），必须避免把会话订阅表硬编码在网关本地内存里无法跨机房恢复。常规做法是边缘网关仅保存轻量连接句柄与本地订阅索引，用户级会话元数据、未读游标与对话上下文落在跨区域复制的状态存储或由客户端携带无状态签名 Cursor（`Last-Event-ID` + JWT）。跨 POP 排空前先核验目标邻近 POP 的内存与端口冗余（遵循静态稳定红线，确保承接 60% 热点溢出后内存与 CPU 均低于 85%），再通过 DNS/BGP 切流配合 10 分钟年龄分桶劝退完成无感迁移。

### 3.2 算例 5：单 POP 重启百万重连惊群的 TLS CPU 与 `Last-Event-ID` 补拉回源放大

计划发布可以用 10 分钟分桶平滑排空，但非计划故障——例如四层负载均衡主备切换异常、骨干光缆瞬间闪断或核心机房断电——会在 1 秒之内把 100 万条在线连接同时劈断。此时如果客户端 SDK 写的是朴素的 `onClose(() => connect())`，一场摧毁力远超日常流量百倍的**断线重连惊群（Reconnect Storm）**会立刻袭来。

重连惊群之所以比普通 HTTP 重试风暴更凶险（对照 [EDGE-14](./14-client-retry-backoff-degradation.md)），是因为它会在同一秒钟内叠加三层放大：

1. **TLS 1.3 非对称加密握手 CPU 爆炸**：稳态长连接几乎只消耗极轻量的对称加密（AES-GCM/ChaCha20），CPU 利用率往往不到 15%；可一旦 100 万客户端同时重建连接，哪怕使用比 RSA-2048 快数倍的 ECDSA P-256 + X25519（RFC 8446）[[13]](https://datatracker.ietf.org/doc/html/rfc8446)，单次完整握手仍消耗约 0.45 ms vCPU 时间。1 秒内涌入 100 万次完整握手需要 450.0 个满载 vCPU 核心纯粹算密码学，普通 64 核边缘节点瞬间 100% 满载、握手超时，进而触发客户端新一轮重试死循环。
2. **鉴权与订阅重建放大**：每条新建连接都要验签 JWT/Session Token 或查权限中心、重新绑定用户路由表。
3. **`Last-Event-ID` 历史事件补拉回源海啸**：重连成功的瞬间，SSE 客户端携带 `Last-Event-ID`、WebSocket/IM 客户端携带本地最新 `seq_id` 向源站查询断线期间错过的消息或未完结的 LLM Token 片段。设每条重连平均触发 1.5 次上游状态/消息补拉读请求，100 万客户端 1 秒齐射就是 150 万 QPS 直击后端数据库与 Redis，哪怕网关勉强扛住握手，后端存储也会瞬间击穿。

用 `calc/23.py` 中的 `model5_reconnect_storm_tls_and_catchup_amp` 精确对比五种重连治理策略的峰值 TLS 算力、补拉回源 QPS 与全量恢复耗时：

| 断线重连治理策略（单 POP 瞬断 100 万连接） | 峰值重连速率（conn/s） | TLS 会话复用率 | 单连接均摊 TLS CPU（ms） | 峰值 TLS 算力需求（vCPU） | 峰值补拉回源（QPS） | 100 万恢复总时长（s） |
|---|---:|---:|---:|---:|---:|---:|
| 裸同步重连（1 s 齐射，无抖动/无复用） | 1,000,000.0 | 0.0% | 0.4500 | 450.0 | 1,500,000.0 | 1.0 |
| 固定指数退避无抖动（首波 100% 碰撞） | 1,000,000.0 | 50.0% | 0.2650 | 265.0 | 1,500,000.0 | 15.0 |
| 截断指数退避 + Full Jitter（60 s 初始窗，50% 复用） | 16,666.7 | 50.0% | 0.2650 | 4.4 | 25,000.0 | 60.0 |
| Full Jitter（120 s 窗）+ 85% TLS 复用 | 8,333.3 | 85.0% | 0.1355 | 1.1 | 12,500.0 | 120.0 |
| Full Jitter + 令牌桶准入（10k/s）+ 85% 复用 + 补拉折叠（0.3×） | 10,000.0 | 85.0% | 0.1355 | 1.4 | 3,000.0 | 100.0 |

![百万断线重连惊群削峰算术：全抖动加令牌桶准入把 TLS CPU 从 450 核压至 1.4 核](assets/23-stateful-long-conn-sse-websocket-gateway/fig-08.svg)

图 8 展示了四重防线组合后的惊人削峰威力——峰值 TLS CPU 需求从 450.0 核断崖压降至 1.4 核（压降 321×），补拉回源从 150 万 QPS 压降至 3,000 QPS（压降 500×），同时全量 100 万终端在 100 秒内全部平滑恢复在线：

1. **客户端截断指数退避 + Full Jitter（防同步碰撞）** [[12]](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)：绝不要只写纯指数退避（`2, 4, 8, 16 s`），因为同步断线的客户端会在每个退避点集体再次碰撞。必须在首次异常断线时即施加全均匀随机抖动 `sleep = uniform(0, min(cap, base * 2^attempt))`（对大规模异常断开可设 `base = 2 s`、`cap = 120 s`，且对非优雅断线强制最小首轮打散窗，如 `uniform(1, 60)` 秒，把 1 秒齐射直接削峰 60×）。
2. **服务端令牌桶准入控制（防御老版本无抖动客户端）** [[14]](https://sre.google/sre-book/handling-overload/)：线上总有 18 个月前的旧版 App 没升级 Full Jitter（见 [EDGE-15](./15-client-release-hotfix-longtail.md)）。边缘网关不能寄望于所有客户端都守规矩，必须在握手/Upgrade 入口配置服务端令牌桶（例如按集群承压核定 10,000 conn/s），超额建连立即在鉴权和回源之前以 HTTP `503 Service Unavailable` 配合随机化 `Retry-After` 响应头（RFC 9110 [[11]](https://datatracker.ietf.org/doc/html/rfc9110)，如在 15–90 秒内均匀取整）快速拒绝，把客户端强制推散到后续时间片。
3. **跨 POP 同步的 TLS 1.3 会话票据（STEK）复用**：单次完整 ECDSA 握手耗 0.45 ms，而命中 TLS 1.3 PSK 会话票据复用仅耗约 0.08 ms（省去 82% 密码学开销）。前提是集群内所有节点与同区域邻近备 POP 共享轮换一致的 STEK（Session Ticket Encryption Key，见 [EDGE-04](./04-edge-tls-quic-http3.md)）；若单 POP 重启丢失了本地随机生成的 STEK，复用率会瞬间归零，白白放大 3.3× 握手算力消耗。
4. **`Last-Event-ID` 补拉折叠与快照降级**：客户端携带 `Last-Event-ID` 重连后，对于公共频道/热门群聊/直播间弹幕，边缘网关对同一 `(channel_id, last_event_id_bucket)` 的增量拉取启用请求折叠（见 [EDGE-07](./07-request-coalescing-thundering-herd.md)），把数百条并发查询合并为 1 次回源；对于单用户私聊或 LLM 会话，则限定单次补拉窗口上限（例如仅补拉最近 50 条事件或直接返回当前已生成文本快照与最新游标），超窗时向客户端下发 `full_resync_required` 延迟拉取，防止瞬时把源站数据库读崩。

### 3.3 【示意】双池并发发布失控与单 POP 断线重连叠加补拉击穿源站推演

【示意】假设某实时协作与 AI 助手平台在东京 POP 承载 100 万条 WebSocket/SSE 长连接，中位会话时长 30 分钟，网关采用 12 台 128 GiB 宿主机部署。某日傍晚连发两个紧急修复版本，间隔仅 30 分钟：

- **第一阶段（被动排空堆积）**：由于发布脚本设置了 60 分钟被动等待且未开年龄分桶驱逐，首版发布 30 分钟后仍有 50 万连接粘在旧 Pod 上；第二版触发后，三代 Pod 同时在位，总活跃槽位冗余冲高至 1.75×，触发节点调度资源告警。
- **第二阶段（强杀诱发惊群）**：值班工程师见旧 Pod 迟迟不退，直接执行了批量强制删除。约 50 万条连接在 2 秒内同时断开；由于部分早期 Web 端仅配置了 2 秒固定重连且新集群未同步旧 STEK 票据密钥，2 秒后超过 30 万个客户端同步回打完整 TLS 1.3 握手并携带 `Last-Event-ID` 补拉历史对话，瞬时吃掉超过 135 核 TLS CPU 并向对话存储集群打出 45 万 QPS 读尖峰，把本就高负载的对话数据库直接拖垮 18 分钟。
- **根治闭环**：团队引入第 4 章的 10 桶年龄主动排空器（10 分钟平滑驱逐、恒定速率 1,667 conn/s），上线边缘 10,000 conn/s 令牌桶 + 随机 `Retry-After` 准入保护，强制 KMS 统一分发区域 STEK 把 TLS 复用率拉升至 85%+，并将 `Last-Event-ID` 热门频道补拉接入边缘折叠与私有快照降级。此后同规模全量发版耗时稳定在 12 分钟以内，单节点故障注入演练下源站补拉峰值被压制在 3,000 QPS 红线之下。

---

## 第 4 章 · 生产配置与可执行代码实现

本章给出三段可直接落入生产基线与压测环境验证的配置与纯标准库参考代码，涵盖内核与代理层调优、年龄分桶排空与令牌桶准入调度，以及 LLM SSE 慢消费者 256 KiB 封顶与端到端取消传播。

### 4.1 实现 1：Linux 内核 sysctl 与 NGINX/Envoy 长连接流式网关生产基线

以下 Linux 内核参数面向 128 GiB 内存、单机承载 50 万–100 万有状态长连接的专用边缘网关节点（参考 Linux IP Sysctl 文档 [[1]](https://www.kernel.org/doc/html/latest/networking/ip-sysctl.html) 与 NGINX WebSocket/Proxy 文档 [[22]](https://nginx.org/en/docs/http/websocket.html)）：

```ini
# /etc/sysctl.d/99-long-conn-gateway.conf
# 1. 文件描述符与连接握手队列
fs.file-max = 4194304
fs.nr_open = 2097152
net.core.somaxconn = 65535
net.core.netdev_max_backlog = 131072
net.ipv4.tcp_max_syn_backlog = 65535
net.ipv4.tcp_syncookies = 1

# 2. 百万连接内存与缓冲边界（min=4KiB, default=8KiB/16KiB, max=256KiB 防慢消费无限膨胀）
# tcp_mem 单位为 4 KiB 页：low=32GiB(8388608), pressure=40GiB(10485760), high=48GiB(12582912)
net.ipv4.tcp_mem = 8388608 10485760 12582912
net.ipv4.tcp_rmem = 4096 8192 262144
net.ipv4.tcp_wmem = 4096 16384 262144
net.ipv4.tcp_moderate_rcvbuf = 1

# 3. 缩短重传僵死窗与出口端口段扩张
# tcp_retries2=8 约在 100s 内兜底判死；更精准的 15s 切断由应用层 TCP_USER_TIMEOUT 执行
net.ipv4.tcp_retries2 = 8
net.ipv4.ip_local_port_range = 10240 65535
net.ipv4.tcp_tw_reuse = 1
net.ipv4.tcp_fin_timeout = 15
```

对应 NGINX 边缘网关的 LLM SSE 与 WebSocket 分轨代理基线（核心要点：关闭代理缓存与响应缓冲、透传 `Connection`/`Upgrade`、开启上游断开联动取消、配置多源 IP 出口轮询或 HTTP/2 上游池）：

```nginx
# 仅作边缘流式代理核心片段示意
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      '';
}

# 1. LLM SSE 流式接口（强制零缓冲 + 客户端断开立即中止上游推理）
location /v1/chat/completions {
    proxy_pass http://llm_inference_h2_pool;
    proxy_http_version 1.1;
    proxy_set_header Connection '';
    proxy_buffering off;
    proxy_cache off;
    chunked_transfer_encoding on;

    # 下游慢消费或断开时立即中止上游请求，释放 GPU KV Cache
    proxy_ignore_client_abort off;
    proxy_send_timeout 15s;
    proxy_read_timeout 120s;
    send_timeout 15s;

    # 禁用上游中间层缓冲
    add_header X-Accel-Buffering no always;
    add_header Cache-Control "no-cache, no-transform" always;
}

# 2. WebSocket 双向实时接口（RFC 6455 Upgrade + 写超时护栏）
location /ws/realtime {
    proxy_pass http://ws_backend_pool;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection $connection_upgrade;
    proxy_set_header Host $host;

    # 25s 应用心跳下，读超时设为 75s（容忍 2 次丢包）防止无故误断，写超时 15s 防黑洞
    proxy_read_timeout 75s;
    proxy_send_timeout 15s;
    send_timeout 15s;
}
```

若边缘网关采用 Envoy，除常规监听器配置外，须在 `HttpConnectionManager` 中显式锁定四项核心护栏 [[10]](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/operations/draining)：

- `per_connection_buffer_limit_bytes: 262144`（256 KiB 硬封顶，下游写满后立刻向源站流施加背压）
- `stream_idle_timeout: 75s`（与 25 秒心跳配套，精准清理静默半开流）
- `drain_type: MODIFY_ONLY` 叠加 `--drain-time-s 600` 与 `--drain-strategy gradual`（10 分钟内按线性概率逐步在响应中注入 `GOAWAY` / `Connection: close`，天然分散重连尖峰）
- 上游 Cluster 启用 `http2_protocol_options` 并设 `max_concurrent_streams: 100`，把百万公网长连接汇聚为万级内部多路复用连接。

### 4.2 实现 2：按连接年龄分桶排空与 Full Jitter 令牌桶准入控制器（Python 标准库）

下面这段零第三方依赖的 Python 3 代码可直接运行，完整演示了发布期 10 桶年龄主动排空调度器、服务端令牌桶准入（带随机 `Retry-After`）以及客户端截断指数退避 Full Jitter 算子，便于接入发布控制器或压测仿真脚本：

```python
#!/usr/bin/env python3
"""Age-bucketed graceful drain scheduler & token-bucket reconnect admission gate."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass


@dataclass(frozen=True)
class ConnState:
    conn_id: str
    age_s: float
    in_flight_llm_gen: bool = False


def plan_age_bucket_drain(
    conns: list[ConnState],
    buckets: int = 10,
    window_s: float = 600.0,
) -> list[tuple[float, list[str]]]:
    """Sort connections oldest-first (deferring active LLM generations to tail) into waves."""
    ordered = sorted(
        conns,
        key=lambda c: (1 if c.in_flight_llm_gen else 0, -c.age_s),
    )
    n = len(ordered)
    if n == 0:
        return []
    wave_size = math.ceil(n / buckets)
    step_s = window_s / buckets
    schedule: list[tuple[float, list[str]]] = []
    for idx in range(buckets):
        chunk = ordered[idx * wave_size : (idx + 1) * wave_size]
        if chunk:
            schedule.append((round(idx * step_s, 1), [c.conn_id for c in chunk]))
    return schedule


class ReconnectAdmissionGate:
    """Server-side token bucket returning HTTP 200 (allow) or 503 + jittered Retry-After."""

    def __init__(self, rate_per_s: float = 10_000.0, burst: float = 15_000.0) -> None:
        self.rate = rate_per_s
        self.burst = burst
        self.tokens = burst
        self.last_ts = 0.0

    def admit(self, now_s: float, rng: random.Random) -> tuple[bool, int]:
        elapsed = max(0.0, now_s - self.last_ts)
        self.tokens = min(self.burst, self.tokens + elapsed * self.rate)
        self.last_ts = now_s
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True, 0
        # Over capacity: shed early before auth/origin catch-up with jittered Retry-After
        retry_after_s = rng.randint(15, 90)
        return False, retry_after_s


def client_full_jitter_backoff(
    attempt: int,
    base_s: float = 2.0,
    cap_s: float = 120.0,
    rng: random.Random | None = None,
) -> float:
    """AWS Full Jitter truncated exponential backoff: uniform(0, min(cap, base * 2^attempt))."""
    r = rng or random.Random()
    ceiling = min(cap_s, base_s * (2.0 ** min(attempt, 16)))
    return r.uniform(0.0, ceiling)


if __name__ == "__main__":
    rng = random.Random(42)
    sample = [
        ConnState(f"c-{i}", age_s=rng.uniform(10, 3600), in_flight_llm_gen=(i % 10 == 0))
        for i in range(100)
    ]
    waves = plan_age_bucket_drain(sample, buckets=10, window_s=600.0)
    assert len(waves) == 10 and sum(len(ids) for _, ids in waves) == 100
    gate = ReconnectAdmissionGate(rate_per_s=10_000.0, burst=10.0)
    allowed = sum(1 for _ in range(25) if gate.admit(0.0, rng)[0])
    assert allowed == 10
    print(f"OK: {len(waves)} drain waves scheduled; burst gate admitted {allowed}/25")
```

### 4.3 实现 3：LLM 流式 SSE 网关慢消费者 256 KiB 写封顶与取消传播（Go 参考实现）

在自研 Go 边缘流式网关中，仅仅调用 `io.Copy` 无法控制写超时与缓冲膨胀，也容易遗漏上游 `context` 取消。以下片段结合 Go 1.20+ 标准库 `http.NewResponseController` 的 `SetWriteDeadline`、`Flush` 与派生 `context.WithCancel` [[9]](https://pkg.go.dev/context)，实现 15 秒写超时强制切断、25 秒首字保活注释帧与毫秒级上游取消透传：

```go
package gateway

import (
	"bufio"
	"context"
	"errors"
	"net/http"
	"time"
)

const (
	maxWriteDeadline = 15 * time.Second
	sseKeepaliveTick = 25 * time.Second
	maxUpstreamLine  = 256 * 1024 // 256 KiB per-event cap
)

// ProxyLLMStream bridges an upstream SSE inference stream to a client with bounded
// write latency and immediate upstream cancellation on slow/blackholed consumers.
func ProxyLLMStream(w http.ResponseWriter, r *http.Request, upstreamDo func(context.Context) (*http.Response, error)) {
	upCtx, cancelUpstream := context.WithCancel(r.Context())
	defer cancelUpstream()

	upResp, err := upstreamDo(upCtx)
	if err != nil {
		http.Error(w, "upstream unavailable", http.StatusBadGateway)
		return
	}
	defer upResp.Body.Close()

	w.Header().Set("Content-Type", "text/event-stream; charset=utf-8")
	w.Header().Set("Cache-Control", "no-cache, no-transform")
	w.Header().Set("X-Accel-Buffering", "no")
	w.WriteHeader(http.StatusOK)

	rc := http.NewResponseController(w)
	lines := make(chan []byte, 8) // Bounded queue prevents unbounded user-space bloat
	readErr := make(chan error, 1)

	go func() {
		defer close(lines)
		scanner := bufio.NewScanner(upResp.Body)
		scanner.Buffer(make([]byte, 4096), maxUpstreamLine)
		for scanner.Scan() {
			b := append([]byte(nil), scanner.Bytes()...)
			b = append(b, '\n')
			select {
			case lines <- b:
			case <-upCtx.Done():
				return
			}
		}
		if err := scanner.Err(); err != nil && !errors.Is(err, context.Canceled) {
			readErr <- err
		}
	}()

	heartbeat := time.NewTicker(sseKeepaliveTick)
	defer heartbeat.Stop()

	writeWithDeadline := func(payload []byte) bool {
		_ = rc.SetWriteDeadline(time.Now().Add(maxWriteDeadline))
		if _, err := w.Write(payload); err != nil {
			cancelUpstream() // Propagates HTTP/2 RST_STREAM (CANCEL) to release GPU KV cache
			return false
		}
		if err := rc.Flush(); err != nil {
			cancelUpstream()
			return false
		}
		heartbeat.Reset(sseKeepaliveTick)
		return true
	}

	for {
		select {
		case <-r.Context().Done():
			cancelUpstream()
			return
		case line, ok := <-lines:
			if !ok {
				return
			}
			if !writeWithDeadline(line) {
				return
			}
		case <-heartbeat.C:
			if !writeWithDeadline([]byte(":keepalive\n\n")) {
				return
			}
		case <-readErr:
			return
		}
	}
}
```

注意上述实现里的两个关键细节：第一，通过容量为 8 的有界 channel 隔离上游扫描协程与下游写入循环，即便上游推理引擎突发吐字，单个慢消费者最多只在用户态暂存几帧数据就会施加背压，避免内存无限增长；第二，只要 `w.Write` 或 `rc.Flush` 超过 15 秒未完成（触发 `SetWriteDeadline` 返回 `i/o timeout`），或者 `r.Context().Done()` 感知到客户端主动关闭，`cancelUpstream()` 会立即向下游 HTTP/2 传输层发出 `RST_STREAM (CANCEL)`，上游推理引擎在数十毫秒内停止生成并释放 GPU 显存。

---

## 第 5 章 · 百万级有状态长连接网关上线与排障 Runbook

![有状态长连接网关上线前四道硬验收：内核红线、慢消费熔断、灰度排空与惊群演练](assets/23-stateful-long-conn-sse-websocket-gateway/fig-09.svg)

图 9 归纳了上线与排障的四道硬门禁。以下 12 项 Runbook 须在网关首次承接百万级实时流式流量前逐项验收，并纳入值班排障手册与季度压测回归：

- [ ] **#1 核验实时连接数、内核 `tcp_mem` 水位与 `prune` 抖动计数**：检查当前已建立长连接规模与 TCP 内存页占用，确认 `sockstat` 中的 `mem` 页数距 `tcp_mem` 第二水位（`pressure`）保留至少 35% 余量，且 `PruneCalled` / `TcpExtRcvPruned` 增量持续为零。
  ```bash
  ss -s
  cat /proc/net/sockstat
  sysctl net.ipv4.tcp_mem net.ipv4.tcp_rmem net.ipv4.tcp_wmem
  nstat -az TcpExtPruneCalled TcpExtRcvPruned TcpExtListenOverflows TcpExtListenDrops
  ```
- [ ] **#2 审计进程文件描述符上限、全连接队列与 `nf_conntrack` 旁路状态**：确认网关工作进程的 `Max open files` 达到预计单机峰值连接数的 2.5 倍以上（百万连接宿主机 `>= 2,097,152`），`somaxconn >= 65535`，且边缘数据面端口已通过 `NOTRACK` 绕过 `nf_conntrack`。
  ```bash
  grep 'Max open files' /proc/$(pgrep -n -f 'envoy|nginx|gateway')/limits
  sysctl fs.file-max fs.nr_open net.core.somaxconn net.ipv4.tcp_max_syn_backlog
  ```
- [ ] **#3 核查出口临时端口余量、`IP_BIND_ADDRESS_NO_PORT` 与上游连接复用率**：对 1:1 透传拓扑按 `ip_local_port_range` 与源 IP 数核验安全水位不超过 80%；对已升级 HTTP/2 复用的集群核实单条上游连接并发流数稳定在 50–100 区间，监控 `EADDRNOTAVAIL` 计数恒为零。
  ```bash
  sysctl net.ipv4.ip_local_port_range
  ss -tan state established | awk '{print $4}' | cut -d: -f1 | sort | uniq -c | sort -nr | head -n 10
  ```
- [ ] **#4 验证 TLS `SSL_MODE_RELEASE_BUFFERS` 生效与单连接内存曲线**：在压测环境对比 10 万空闲长连接与 30% 活跃写态下的进程 RSS 增量，核对空闲单连接总内存（内核 + TLS + 用户态）不超过 35 KiB、活跃慢消费写态受控在 256 KiB 封顶以内，杜绝未释放的 32 KiB 常驻 TLS 记录缓冲。
- [ ] **#5 实测 SSE / WebSocket 零缓冲透传与首 Token 延迟（TTFT）**：用 `curl -N` 直连边缘节点验证响应头包含 `Content-Type: text/event-stream`、`X-Accel-Buffering: no` 与 `Cache-Control: no-cache, no-transform`，确认首条 SSE 帧在毫秒级逐行刷出而非攒满 4 KiB/8 KiB 缓冲后整块吐出。
  ```bash
  curl -sS -N -D - -X POST "https://api.example.com/v1/chat/completions" \
    -H "Content-Type: application/json" -d '{"stream":true}' | head -n 20
  ```
- [ ] **#6 混沌演练弱网黑洞慢消费者：验收 256 KiB 写封顶与 15 秒 GPU 显存回收**：使用 `tc netem` 或测试客户端在读取首 Token 后停止读取（`Recv-Q` 打满），观测网关是否严格在 15 秒内切断该连接，并在上游推理引擎日志中确认收到 `RST_STREAM`/`context.Canceled` 且 KV Cache 槽位同步释放，绝不拖延至 `tcp_retries2` 924 秒。
- [ ] **#7 验证 `TCP_USER_TIMEOUT` 与 25 秒随机抖动应用层心跳保活**：核查网关 Socket 选项已显式注入 `TCP_USER_TIMEOUT = 15000 ms`，且心跳发送时间经时间轮打散无每秒整点尖刺；在模拟 30 秒 CGNAT 回收的测试网络中验证连接持续存活超过 30 分钟无静默断链。
- [ ] **#8 验收多协议降级与兼容性基线（H3 → H2 → H1、WebSocket → SSE）**：在阻断 UDP/443 的企业防火墙模拟环境下，核对 HTTP/3 流式接入在 300 ms 内无感回落至 HTTP/2 SSE/WebSocket；校验所有中间代理与 WAF 未拦截 `Upgrade` 头或破坏 SSE 分块编码。
- [ ] **#9 演练发布期 10 桶按年龄主动平滑排空与双池容量水位**：在预发与低峰 POP 触发一次完整灰度发布，验证旧实例摘流后优先驱逐最老空闲连接并避让在途 LLM 生成，下发 `GOAWAY` / Close `1001` 伴随抖动重连提示，确认全量 10 分钟清零且双池并行峰值冗余不超过 1.20×。
- [ ] **#10 审计多端 SDK 断线重连实现：强制截断指数退避 + Full Jitter**：逐端审查 Web、iOS、Android 与开放 API SDK 的断线重连逻辑，清零无抖动固定周期重试；核对客户端优先遵守服务端 503 响应中的 `Retry-After` 头，并在收到优雅 `1001` 关闭码时执行 Make-Before-Break 平滑切连。
- [ ] **#11 压测服务端令牌桶准入熔断与跨节点 STEK TLS 1.3 会话复用**：模拟单 POP 突发 20 万连接同时重连，验证超额请求在鉴权和回源之前即被令牌桶以 `503 + 抖动 Retry-After` 拦截，网关 CPU 稳定低于 75%，且跨节点 TLS 1.3 会话复用率维持在 80%–85% 以上。
- [ ] **#12 验证 `Last-Event-ID` 补拉折叠与超窗快照降级护源开关**：在重连风暴压测中同时注入大规模 `Last-Event-ID` 增量补拉，确认公共频道请求被边缘有效折叠（回源系数 `<= 0.3×`），单用户断线超窗（如错过 50 条以上事件）自动降级为快照同步并限流，确保中心对话存储与数据库 QPS 不突破保护红线。

百万级有状态长连接网关的可靠性并不取决于单机空跑连接的极限数字，而取决于四个非线性边界的协同守门：以 28 KiB 空闲 / 252 KiB 写态双口径做内存定容并破除上游 64k 端口墙；以 25 秒抖动心跳保活 CGNAT，并以 256 KiB 写封顶、15 秒 `TCP_USER_TIMEOUT` 与端到端 `RST_STREAM` 取消传播护住昂贵的 GPU KV Cache 显存；以 10 分钟年龄分桶 `GOAWAY`/Close `1001` 主动排空替代 199 分钟被动长尾等待；最终以客户端 Full Jitter、服务端令牌桶准入、85% TLS 1.3 复用与补拉折叠将单 POP 重启惊群的 450 核握手算力与 150 万补拉 QPS 压回稳态可控区间。全书完整运维清单汇总见 [EDGE-21](./21-edge-runbook-index.md)，配套 `long_conn_mem`、`drain_redundancy` 与 `reconnect_storm` 速查公式见 [EDGE-22](./22-edge-arithmetic.md)。

---

## 参考文献

[1] Linux Kernel Documentation. IP Sysctl (`tcp_mem`, `tcp_rmem`, `tcp_wmem`, `ip_local_port_range`, `somaxconn`) (2026) [https://www.kernel.org/doc/html/latest/networking/ip-sysctl.html](https://www.kernel.org/doc/html/latest/networking/ip-sysctl.html)

[2] Cloudflare Blog. How to stop running out of ephemeral ports and start to love long-lived connections (2022) [https://blog.cloudflare.com/how-to-stop-running-out-of-ephemeral-ports-and-start-to-love-long-lived-connections/](https://blog.cloudflare.com/how-to-stop-running-out-of-ephemeral-ports-and-start-to-love-long-lived-connections/)

[3] I. Fette, A. Melnikov (IETF). RFC 6455: The WebSocket Protocol (2011) [https://datatracker.ietf.org/doc/html/rfc6455](https://datatracker.ietf.org/doc/html/rfc6455)

[4] WHATWG. HTML Living Standard — Server-Sent Events (2026) [https://html.spec.whatwg.org/multipage/server-sent-events.html](https://html.spec.whatwg.org/multipage/server-sent-events.html)

[5] M. Thomson, C. Benfield (IETF). RFC 9113: HTTP/2 (2022) [https://datatracker.ietf.org/doc/html/rfc9113](https://datatracker.ietf.org/doc/html/rfc9113)

[6] M. Bishop (IETF). RFC 9114: HTTP/3 (2022) [https://datatracker.ietf.org/doc/html/rfc9114](https://datatracker.ietf.org/doc/html/rfc9114)

[7] S. Guha, K. Biswas, B. Ford, S. Sivakumar, P. Srisuresh (IETF). RFC 5382: NAT Behavioral Requirements for TCP (2008) [https://datatracker.ietf.org/doc/html/rfc5382](https://datatracker.ietf.org/doc/html/rfc5382)

[8] Linux man-pages. tcp(7) — TCP protocol (`TCP_USER_TIMEOUT`, `tcp_retries2`, keepalive) (2026) [https://man7.org/linux/man-pages/man7/tcp.7.html](https://man7.org/linux/man-pages/man7/tcp.7.html)

[9] Go Standard Library. Package `context` — Request Cancellation and Deadlines (2026) [https://pkg.go.dev/context](https://pkg.go.dev/context)

[10] Envoy Proxy Documentation. Draining — Graceful Connection and Listener Drain (2026) [https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/operations/draining](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/operations/draining)

[11] R. Fielding, M. Nottingham, J. Reschke (IETF). RFC 9110: HTTP Semantics (`Retry-After`, Connection Management) (2022) [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

[12] M. Brooker (AWS Architecture Blog). Exponential Backoff And Jitter (2015) [https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)

[13] E. Rescorla (IETF). RFC 8446: The Transport Layer Security (TLS) Protocol Version 1.3 (2018) [https://datatracker.ietf.org/doc/html/rfc8446](https://datatracker.ietf.org/doc/html/rfc8446)

[14] Google SRE Book. Chapter 21: Handling Overload (2016) [https://sre.google/sre-book/handling-overload/](https://sre.google/sre-book/handling-overload/)

[15] Discord Engineering Blog. How Discord Scaled Elixir to 5,000,000 Concurrent Users (2017) [https://discord.com/blog/how-discord-scaled-elixir-to-5-000-000-concurrent-users](https://discord.com/blog/how-discord-scaled-elixir-to-5-000-000-concurrent-users)

[16] Cloudflare Blog. How we built Pingora, the proxy that connects Cloudflare to the Internet (2022) [https://blog.cloudflare.com/how-we-built-pingora-the-proxy-that-connects-cloudflare-to-the-internet/](https://blog.cloudflare.com/how-we-built-pingora-the-proxy-that-connects-cloudflare-to-the-internet/)

[17] P. McManus (IETF). RFC 8441: Bootstrapping WebSockets with HTTP/2 (2018) [https://datatracker.ietf.org/doc/html/rfc8441](https://datatracker.ietf.org/doc/html/rfc8441)

[18] R. Hamilton (IETF). RFC 9220: Bootstrapping WebSockets with HTTP/3 (2022) [https://datatracker.ietf.org/doc/html/rfc9220](https://datatracker.ietf.org/doc/html/rfc9220)

[19] OASIS. MQTT Version 5.0 Specification (2019) [https://docs.oasis-open.org/mqtt/mqtt/v5.0/mqtt-v5.0.html](https://docs.oasis-open.org/mqtt/mqtt/v5.0/mqtt-v5.0.html)

[20] Cloudflare Blog. When TCP sockets refuse to die (2019) [https://blog.cloudflare.com/when-tcp-sockets-refuse-to-die/](https://blog.cloudflare.com/when-tcp-sockets-refuse-to-die/)

[21] R. Penno, S. Perreault, M. Boucadair, S. Sivakumar, K. Naito (IETF). RFC 7857: Updates to Network Address Translation (NAT) Behavioral Requirements (2016) [https://datatracker.ietf.org/doc/html/rfc7857](https://datatracker.ietf.org/doc/html/rfc7857)

[22] NGINX Documentation. WebSocket proxying (2026) [https://nginx.org/en/docs/http/websocket.html](https://nginx.org/en/docs/http/websocket.html)

---

上一篇：[EDGE-12｜边缘计算与流量治理｜流媒体与大文件边缘分发：HLS/DASH 分片对齐、ABR 码率震荡与低延迟直播护源](./12-streaming-media-edge-delivery.md) · [目录](./README.md) · 索引：[EDGE-21｜运维清单总表与公开事故案例库](./21-edge-runbook-index.md) · [EDGE-22｜边缘可靠性算术速查](./22-edge-arithmetic.md)
