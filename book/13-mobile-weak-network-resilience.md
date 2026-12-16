# EDGE-13｜端侧与移动韧性｜移动端弱网与网络切换韧性：蜂窝/Wi-Fi 黑洞、QUIC 连接迁移、Happy Eyeballs 与断点续传

> 全球边缘 POP 已将服务端到运营商骨干网的延迟压缩至 15 毫秒以内，但手机走出电梯、穿过地铁隧道或接入机场认证 Wi-Fi 时，最后一公里的切换中断与深 FIFO 排队仍会把端到端耗时拖到 15 秒。端侧容错依赖四项协同手段：用 QUIC 连接迁移加操作系统路径回调消除 TCP RTO 盲等，用 RFC 8305 Happy Eyeballs 与 DPLPMTUD 绕开 IPv6、UDP 和 MTU 静默丢包，用 Brotli 压缩加前后台上行隔离缓解 Bufferbloat，并用 tus/HTTP 断点续传把高断线率大文件上传的流量放大压回线性区间。
>
> 本文基于 5 个定量模型拆解移动端弱网与切网问题：Wi-Fi 切 5G 的恢复耗时（`15.15 s` 降至 `240 ms`）；IPv6 静默丢包建连竞速（`7,040–7,400 ms` 降至 `290–650 ms`）；`100 MiB` 上传断点续传（`1,146.71 MiB` 降至 `142.86 MiB`）；`512 KiB` FIFO 上行 Bufferbloat（`4,194.3 ms` 对比 FQ-CoDel `5–12 ms`）；以及 `500 kbps` 窄带下 `200 KB` 首页 JSON 压缩（`3,600.0 ms` 降至 `720.0 ms`）。文中公开资料核对于 2026 年 12 月。

## 核心结论

- **切网断流的 99% 耗时花在等待失效 TCP 超时，QUIC 连接迁移与 OS 路径回调可将恢复耗时压降 13–63 倍**：TCP 连接绑定 `(源 IP, 源端口, 目的 IP, 目的端口)` 四元组。手机从 Wi-Fi 切入 5G 后旧四元组静默失效，按 RFC 9293 指数退避等待 `1+2+4+8 = 15 s` 再加 DNS 与 3-RTT 重连，总耗时达 `15.15 s` [[7]](https://datatracker.ietf.org/doc/html/rfc9293)。按 `calc/13.py` 算例 1 核算，接入 Apple `Network.framework` (`NWPathMonitor`) [[16]](https://developer.apple.com/documentation/network) 与 Android `ConnectivityManager` (`NetworkCallback`) [[18]](https://developer.android.com/develop/connectivity/network-ops/reading-network-state) 感知切网并关闭旧连接池，可将恢复压至 `1.15 s`（`13.17×` 提速）。启用 RFC 9000 §9 QUIC 连接迁移后，客户端改用 Connection ID 标识会话，经 `PATH_CHALLENGE`/`PATH_RESPONSE` 完成路径验证并遵守验证前 `3×` 反放大限制，恢复仅需 `240 ms`（`63.12×` 提速）。服务端前置条件是边缘四层负载均衡支持按 QUIC CID 做一致性路由 [[1]](https://datatracker.ietf.org/doc/html/rfc9000) [[19]](https://developer.android.com/develop/connectivity/cronet) [[20]](https://github.com/facebook/mvfst) [[21]](https://github.com/google/quiche)。
- **IPv6 静默丢包、MTU 隧道超限与 Captive Portal 是移动建连的三类高频静默故障**：RFC 8305（Happy Eyeballs v2）设定 DNS `Resolution Delay = 50 ms` 与 `Connection Attempt Delay = 250 ms` [[3]](https://datatracker.ietf.org/doc/html/rfc8305)。算例 2 表明，面对 IPv6 静默丢包，纯串行等待 `7 s` SYN 超时耗时 `7,040–7,400 ms`，而 Happy Eyeballs v2 将建连压稳在 `290–650 ms`（快 `11.38×–24.28×`）。Happy Eyeballs v3 与 RFC 9460 DNS `HTTPS`/`SVCB` 记录正把这一机制扩展到 HTTP/3 与 HTTP/2 协议竞速 [[4]](https://datatracker.ietf.org/doc/html/draft-ietf-happy-happyeyeballs-v3) [[5]](https://datatracker.ietf.org/doc/html/rfc9460)。在蜂窝与 VPN 隧道场景，传输层应遵循 RFC 8899 DPLPMTUD `1,200 B` 安全基底以避开 PMTUD 丢包 [[1]](https://datatracker.ietf.org/doc/html/rfc9000) [[9]](https://datatracker.ietf.org/doc/html/rfc8899)，并提前识别 RFC 8952 Captive Portal 状态，避免将酒店认证页劫持误判为后端证书故障 [[10]](https://datatracker.ietf.org/doc/html/rfc8952)。
- **高断线率弱网下整包上传成本呈几何级发散，断点续传可节省近九成流量**：算例 3 按 `10 MiB` 分段核算 `100 MiB` 文件在 `5% / 10% / 20% / 30%` 段断线率下的期望流量。无续传整包重传在 `20%` 断线率时消耗 `415.66 MiB`（`4.16×`），在 `30%` 时发散至 `1,146.71 MiB`（`11.47×`，单次成功率仅 `2.82%`）。改用 tus 1.0.x [[14]](https://tus.io/protocols/resumable-upload) 或 IETF HTTP 可恢复上传草案 [[13]](https://datatracker.ietf.org/doc/html/draft-ietf-httpbis-resumable-upload) 的 `HEAD` 查偏移加 `PATCH` 续传后，相同 `30%` 断线率仅耗 `142.86 MiB`（`1.43×`），节省 `87.54%` 流量。
- **窄带弱网的延迟瓶颈常来自 App 后台自造的 Bufferbloat 与冗余载荷**：算例 4 显示，后台大包上传占满 `1–2 Mbps` 上行时，路由器 `512 KiB` 深 FIFO 队列会引入 `4,194.3 ms` 和 `2,097.2 ms` 的排队延迟，远高于 RFC 8290 §5.2.2 FQ-CoDel 计入单 MTU 串行化后的 `5–12 ms` 目标 [[11]](https://datatracker.ietf.org/doc/html/rfc8290) [[12]](https://www.bufferbloat.net/projects/bloat/wiki/Introduction/)。算例 5 显示，在 `500 kbps` 带宽与 `200 ms` RTT 下下载 `200 KB` 首页 JSON，未压缩耗时 `3,600.0 ms`。经 RFC 7932 Brotli [[15]](https://datatracker.ietf.org/doc/html/rfc7932) 与字段裁剪加 Protobuf 压缩至 `20 KB` 后，总耗时降至 `720.0 ms`（快 `5.0×`）。移动端须同步落实前台交易高优、后台上传限速让路与默认 Brotli 压缩。

本篇在全书四个核心维度上的落点如下：路由与收敛侧覆盖 DNS `HTTPS`/`SVCB` 记录、Happy Eyeballs v2/v3 双栈与协议竞速，以及 Anycast QUIC CID 一致性路由；命中与护源侧用 `Upload-Offset` 分块续传与载荷裁剪削减无续传重试和无效重连流量；端网与体验侧治理蜂窝/Wi-Fi 假在线断流、MTU 隧道丢包、Captive Portal 劫持与弱网上行 Bufferbloat 四类故障；经济与韧性侧通过 5 个定量模型与 12 条弱网回归 Runbook，把移动最后一公里的网络波动收口到端侧自愈范围内。

![移动端弱网与切换韧性四层主线：双栈竞速、连接迁移、窄带瘦身与断点续传](assets/13-mobile-weak-network-resilience/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 走出电梯或切 5G 为何卡死 15 秒，QUIC 迁移为何只需 240 ms | TCP 四元组 RTO 退避、QUIC Connection ID / `PATH_CHALLENGE`、OS 路径回调 | RFC 9000、Cronet、`NWPathMonitor` |
| 第 2 章 | 为何双栈用户偶发 7 秒超时、蜂窝 VPN 丢大包、酒店 Wi-Fi 报证书错 | Happy Eyeballs v2/v3、DPLPMTUD `1,200 B`、Captive Portal 识别 | RFC 8305/9460/8899/8952、`dig HTTPS` |
| 第 3 章 | 地铁里传 100 MiB 视频为何反复失败且耗干 1 GB 流量 | 离散马尔可夫重传模型、tus `HEAD`/`PATCH` + `Upload-Offset` | tus 1.0.x、HTTP Resumable Upload |
| 第 4 章 | 后台传日志为何把同机支付拖到 3 秒、500 kbps 弱网如何压首屏 | Bufferbloat 512 KiB FIFO vs FQ-CoDel、Brotli + 字段裁剪 + Protobuf | RFC 8290、RFC 7932、上行限速 |
| 第 5 章 | 双栈竞速与断点续传代码怎么写、弱网切网复合故障如何演化 | `asyncio` Happy Eyeballs v2、tus 客户端状态机、地铁通勤示意推演 | Python `asyncio`、状态机校验 |
| 第 6 章 | 发版前如何复现黑洞/丢包/MTU 损伤、线上如何定位弱网长尾 | 12 项量化弱网演练与探测清单 | `curl --http3`、`tc netem`、`ping` |

---

## 第 1 章 · 蜂窝与 Wi-Fi 切换断流：TCP 四元组绑定与 QUIC 连接迁移

打开大型移动 App 的端侧网络监控大盘，常能看到一条反直觉的曲线：边缘 POP 服务端监测到的 HTTP/2 P99 耗时只有 `60 ms`，但手机端真实上报的请求 P99 却停留在 `6–15 s`。这类长尾请求高度集中在早上 8 点出门进电梯、午休走出写字楼和傍晚进地铁站三个时段。

这种“服务端正常、客户端超时”的偏差，多数来自移动设备高频发生的网络接口切换（Network Handover）与衰减 Wi-Fi 假在线中断。用户携带手机离开办公区或家庭路由器覆盖范围时，Wi-Fi 信号强度（RSSI）跌至 `-85 dBm` 以下。此时操作系统尚未断开 Wi-Fi 关联，状态栏仍显示一格 Wi-Fi 图标，但空口丢包率已经接近 100%。即便几秒后操作系统（如 Apple Connectivity Assist / Wi-Fi Assist [[17]](https://support.apple.com/en-us/127686)）将默认路由切到 5G/LTE 蜂窝网，App 内已建立的 TCP 长连接也已失效。

### 1.1 TCP 四元组绑定与算例 1：15.15 秒切换卡顿的耗时拆解

RFC 9293 定义的 TCP 协议以 `(源 IP, 源端口, 目的 IP, 目的端口)` 唯一标识一条连接 [[7]](https://datatracker.ietf.org/doc/html/rfc9293)。手机从 Wi-Fi（如局域网 NAT 地址 `192.168.1.42`）切换到 5G 蜂窝网（如运营商 CGNAT 地址 `100.64.88.19`）后，源 IP 与源端口同时变化，原 TCP 连接在传输层已失去可达路径。

由于旧 Wi-Fi 路由器在空口静默丢包，既不会向手机返回 TCP `RST`，也不会返回 ICMP 不可达消息。运行在旧 socket 上的 HTTP/2 客户端无从察觉连接已断，只能继续按 TCP 指数退避等待重传。按 RFC 9293 §3.8.1 引用的 RFC 6298 §2.4 标准，初始和最小 RTO 为 `1.0 s`。Linux 内核的 `TCP_RTO_MIN` 实为 `200 ms`，但 4–5 轮指数退避仍会很快跨过 10 秒：第 1 次等 `1 s`，第 2 次等 `2 s`，第 3 次等 `4 s`，第 4 次等 `8 s`。上层应用若不介入，4 轮退避即消耗 `15.0 s`，直到应用超时熔断后，客户端才在新 5G 网卡上重走 DNS、TCP 三次握手、TLS 1.3 握手和 HTTP 请求。

用 `calc/13.py` 的 `model1_network_switch_recovery` 计算 `5G 新路径 RTT = 40 ms`、`DNS = 30 ms` 时，三种端侧传输栈从切网发生到首包恢复的耗时。算例中，TCP+OS 回调按应用层防抖并等待默认路由切稳后废旧池计为 `1,000 ms`，QUIC 按内置路径探测与预签发 CID 主动迁移计为 `200 ms`。两者差值包含 `800 ms` 切换决策保守度，也包含 `110 ms` 的 DNS 与 2-RTT 握手节省。

| 端侧传输栈与切换策略 | 死链等待 / 切网感知耗时 | 重建 / 验证往返开销 | 端到端总恢复耗时 | 相对被动 TCP 提速 |
|---|---:|---:|---:|---:|
| 传统 TCP/H2（被动等 4 轮 RTO `1+2+4+8 s`） | 15,000.0 ms | 150.0 ms（DNS+3 RTT） | 15,150.0 ms（15.15 s） | 1.00× |
| TCP/H2 + OS 路径回调主动废旧池重建 | 1,000.0 ms | 150.0 ms（DNS+3 RTT） | 1,150.0 ms（1.15 s） | 13.17× |
| QUIC/H3 连接迁移（切新 CID 复用密钥 + 1-RTT 验证） | 200.0 ms | 40.0 ms（1-RTT 验证） | 240.0 ms（0.24 s） | 63.12× |

![Wi-Fi 切 5G 黑洞下，QUIC 连接迁移 240 ms 恢复，较被动 TCP 快 63 倍](assets/13-mobile-weak-network-resilience/fig-02.svg)

图 2 给出了一项关键拆解：传统 TCP 切网断流的 15.15 秒里，99.0% 的时间（15,000 ms）耗在“未察觉旧连接已失效”的盲等上，实际重建新连接仅占 150 ms。即便暂时不迁 HTTP/3，客户端只要接入操作系统原生路径回调，切网后在 `1 秒` 内主动关闭旧 TCP 连接池并在新接口重建，就能将恢复速度提升 `13.17×`。叠加 QUIC 连接迁移后，端到端恢复可压低至 `240 ms`（提速 `63.12×`）。

### 1.2 RFC 9000 §9 QUIC 连接迁移机理与边缘 L4 路由前置条件

RFC 9000 第 9 节（Connection Migration）将传输会话与四元组解耦 [[1]](https://datatracker.ietf.org/doc/html/rfc9000)：QUIC 用报文头中显式携带的 Connection ID（CID）标识连接，不再绑定源 IP 与源端口。支持该特性的开源传输栈包括 Google `quiche` / Android `Cronet` [[19]](https://developer.android.com/develop/connectivity/cronet) [[21]](https://github.com/google/quiche) 与 Meta `mvfst` [[20]](https://github.com/facebook/mvfst)。终端从 Wi-Fi 切换至 5G 时，迁移流程分四步执行：

1. **客户端切换预签发未用 CID 从新网卡发包**：为防止网络嗅探者把用户的 Wi-Fi IP 与 5G IP 关联为同一设备，RFC 9000 §9.5 规定客户端从不同本地地址发包时禁止复用同一 Connection ID（MUST NOT reuse）。客户端会切换到服务端经 `NEW_CONNECTION_ID` 帧预先签发的未使用 CID，同时复用原 TLS 1.3 加密上下文与 HTTP/3 流状态继续发包（参见 [EDGE-04](./04-edge-tls-quic-http3.md)）。
2. **边缘 L4 负载均衡按 CID 路由回原后端实例**：这是落地 QUIC 连接迁移时最常遗漏的服务端条件。传统四层负载均衡（如早期 ECMP 或五元组哈希的 LVS/Maglev）看到客户端源 IP 从 Wi-Fi 变为 5G 后，会把报文哈希到集群内另一台不含该会话密钥的边缘代理，导致迁移失败并触发 Stateless Reset，迫使客户端退回完整重建。边缘四层网关应解析 QUIC 固定偏移的 CID 路由位（服务端在签发 CID 时将节点 ID 编码其中），将同一连接的新源 IP 报文送回原终结实例。
3. **服务端发起 `PATH_CHALLENGE` 验证并严守 `3×` 反放大**：收到未知新源地址发来的报文后，服务端不能直接向新 IP 推送大流量下行数据，否则攻击者可伪造源 IP 发动反射放大攻击。RFC 9000 规定，在新路径完成可达性验证前，服务端发往未验证地址的字节数不得超过收到字节数的 `3 倍`（Anti-Amplification Limit）。服务端同步回发带 8 字节随机令牌的 `PATH_CHALLENGE` 帧；按 RFC 9000 §8.2.1，承载 `PATH_CHALLENGE` 或 `PATH_RESPONSE` 的探测数据报还须填充至至少 `1,200 bytes`，以顺带验证新路径 MTU [[1]](https://datatracker.ietf.org/doc/html/rfc9000)。
4. **客户端原路回传 `PATH_RESPONSE` 完成迁移**：客户端在新路径上将随机令牌封装进 `PATH_RESPONSE` 帧回传。服务端确认双向可达后解除 `3×` 限制，并重置拥塞控制器以适配新 5G 链路带宽，上层未完成的 HTTP/3 请求与流媒体下载得以续传。

![RFC 9000 §9 QUIC 连接迁移：脱离四元组绑定，用 PATH_CHALLENGE 守住 3× 反放大](assets/13-mobile-weak-network-resilience/fig-03.svg)

### 1.3 三类切网与多径机制选型对照（QUIC 迁移 vs MPTCP vs OS 路径监听）

现实移动网络中，约有 3%–8% 的企业防火墙、校园网或老旧运营商 NAT 网关会对 `UDP 443` 限速或直接丢弃。单一协议无法覆盖全部网络环境，端侧传输栈应明确三类机制的适用边界并组合兜底：

![三类移动端切网与多径方案的内核依赖、中间盒穿越与工程边界对照](assets/13-mobile-weak-network-resilience/fig-04.svg)

- **首选主路径：QUIC 连接迁移（HTTP/3 [[2]](https://datatracker.ietf.org/doc/html/rfc9114)）**：运行在用户态，无需等待老旧操作系统内核升级。接入 Android `Cronet` [[19]](https://developer.android.com/develop/connectivity/cronet) 或 iOS `URLSession` / `Network.framework` [[16]](https://developer.apple.com/documentation/network) 即可跨平台落地，在 UDP 畅通的移动网络下提供亚秒级无缝切换。
- **特定交互补充：Multipath TCP（RFC 8684 [[6]](https://datatracker.ietf.org/doc/html/rfc8684)）**：允许单条 TCP 连接在内核态同时维护 Wi-Fi 与蜂窝两条子流（Subflows），Apple 在 iOS 的 Siri、Apple Music 等自有基础设施中已有规模化应用。但两端内核与中间防火墙均须放行 MPTCP TCP Option，公网通用边缘部署门槛高，通常不作为普通业务的首选方案。
- **全平台底层兜底：OS 路径回调 + 主动废除旧连接池**：当 UDP 被封锁退回 TCP/HTTP2 时，iOS 应通过 `Network.framework` 的 `NWPathMonitor` [[16]](https://developer.apple.com/documentation/network) 监听 `path.status`、接口类型与 `isExpensive` 变化；Android 应使用 `ConnectivityManager.registerDefaultNetworkCallback` (`NetworkCallback`) [[18]](https://developer.android.com/develop/connectivity/network-ops/reading-network-state)，不再依赖已废弃且易漏报的隐式广播。默认网卡切换或原路径失效时，客户端立即关闭旧 TCP 连接池里的闲置与挂起 socket，并仅对幂等请求（`GET`/`HEAD` 或带幂等键的写请求，见 [EDGE-14](./14-client-retry-backoff-degradation.md)）在新路径快速重建重发，避免 15 秒 RTO 盲等。若希望在 TCP 路径再省 1-RTT 握手，可评估 RFC 7413 TCP Fast Open（TFO）[[8]](https://datatracker.ietf.org/doc/html/rfc7413)，但受中间盒丢弃带数据 SYN 与 NAT 兼容性限制，现网收益通常低于直接迁往 QUIC 0-RTT 与连接迁移。

---

## 第 2 章 · 移动建连三类静默故障：IPv6 丢包、MTU 超限与 Captive Portal

即便终端停在原地未切换网络，移动端首次建连仍会高频撞上三类静默故障：数据包发出后既没有 `RST` 也没有 ICMP 报错，客户端只能耗尽超时计时器。

### 2.1 算例 2：RFC 8305 Happy Eyeballs v2 跨过 IPv6 静默丢包与 v3 演进

全球移动运营商已广泛部署双栈（Dual-Stack）与 IPv6-Only + NAT64，但不少家庭光猫或企业路由器仍会向终端通告不可达的 IPv6 前缀。此时 DNS 同时返回 `AAAA`（IPv6）和 `A`（IPv4）记录。客户端若严格按 RFC 6724 优先级串行尝试 `AAAA`，遇到静默丢弃 IPv6 SYN 的黑洞后，需干等 3 轮 SYN 指数退避（`1 + 2 + 4 = 7.0 s`，在更保守的系统默认配置下可达 `21 s`）才会回退到 IPv4。

RFC 8305（Happy Eyeballs Version 2）用两个克制的竞速定时器解决了这一问题 [[3]](https://datatracker.ietf.org/doc/html/rfc8305)：
1. **DNS `Resolution Delay = 50 ms`**：客户端并发查询 `AAAA` 与 `A` 记录。若 `A` 记录先返回，客户端仅额外等待 `50 ms` 给 `AAAA` 机会，超时即用 `A` 记录建连，同时保持地址族交错排序（如 `[v6_1, v4_1, v6_2, v4_2]`）。
2. **建连 `Connection Attempt Delay = 250 ms`**：客户端先向首选地址（IPv6）发起异步非阻塞建连。若 `250 ms` 内未完成握手，客户端保留 IPv6 尝试，同时并发向备选地址族（IPv4）发起第二条连接。先完成握手的一条胜出，客户端立即关闭另一条连接，避免浪费服务端资源或引发地址族无序冲击。

用 `calc/13.py` 的 `model2_happy_eyeballs_ipv6_blackhole` 对比 IPv6 静默丢包场景（纯串行等待 `7,000 ms` SYN 超时）与 RFC 8305 Happy Eyeballs v2（`250 ms` 延迟并发）完成 TCP + TLS 1.3（2-RTT）的总耗时：

| 正常 IPv4 链路 RTT | 纯串行回退总耗时（ms） | Happy Eyeballs v2 总耗时（ms） | 建连提速倍率 |
|---:|---:|---:|---:|
| 20 ms | 7,040.0 ms | 290.0 ms | 24.28× |
| 50 ms | 7,100.0 ms | 350.0 ms | 20.29× |
| 100 ms | 7,200.0 ms | 450.0 ms | 16.00× |
| 200 ms | 7,400.0 ms | 650.0 ms | 11.38× |

![IPv6 静默黑洞下，RFC 8305 Happy Eyeballs 把建连耗时压在 290–650 ms](assets/13-mobile-weak-network-resilience/fig-05.svg)

图 5 表明，单靠 `250 ms` 的并发错峰定时器，就能把 IPv6 静默丢包造成的 `7+ 秒` 卡顿压缩 `11.38×–24.28×`。在 HTTP/3 普及阶段，IETF 正通过 Happy Eyeballs v3（`draft-ietf-happy-happyeyeballs-v3`）[[4]](https://datatracker.ietf.org/doc/html/draft-ietf-happy-happyeyeballs-v3) 结合 RFC 9460 DNS `HTTPS`/`SVCB` 记录 [[5]](https://datatracker.ietf.org/doc/html/rfc9460)，把竞速机制推广到传输协议层。客户端首次解析域名即可从 `HTTPS` 记录获取 `alpn="h3,h2"` 与 IP 提示，并发错峰尝试 `QUIC/HTTP3` 与 `TCP/HTTP2`：UDP 443 畅通时直接使用 0/1-RTT HTTP/3，UDP 被企业防火墙静默丢弃时在 200–300 ms 内回落 HTTP/2，并短时缓存失败状态以防每次建连重复受阻。

### 2.2 蜂窝与 VPN 隧道的 PMTUD 静默丢包与 RFC 8899 `1,200 B` 安全基底

第二类静默故障源于数据包长度。标准以太网 MTU 为 `1,500 B`，但移动蜂窝网常叠加 GTP-U 隧道封装、IPv6 40 字节基础头、PPPoE 或企业 IPsec/WireGuard VPN，端到端路径 MTU 往往降至 `1,360–1,420 B` 甚至 `1,280 B`。

传统路径 MTU 发现（PMTUD）依赖沿途路由器在丢弃超长包时回发 ICMP `Fragmentation Needed`（IPv4）或 `Packet Too Big`（IPv6）。然而大量安全策略直接禁用了 ICMP，致使客户端发出的 `1,452 B` 大包在中途静默丢弃。线上症状高度典型：小报文（如 `ping` 和 TLS ClientHello）全部畅通，但服务端回传大证书链或客户端发送大 JSON、图片包时就会持续超时。

RFC 8899（DPLPMTUD，数据报传输层路径 MTU 发现）[[9]](https://datatracker.ietf.org/doc/html/rfc8899) 与 RFC 9000 [[1]](https://datatracker.ietf.org/doc/html/rfc9000) 给出了不依赖 ICMP 的解法：
- 将安全基底载荷上限 `BASE_PLPMTU` 锁定在 `1,200 bytes`。这一数值与 RFC 9000 规定的 QUIC Initial 包最小填充长度一致，低于 IPv6 最小 MTU `1,280 B` 扣除 IP/UDP 头后的安全空间。
- 握手与业务数据始终优先以 `1,200 B` 安全包稳定通行，后台异步发送少量探测包逐步试探 `1,350 B`、`1,400 B`。若探测包未收到 ACK，仅放弃提大 MTU，不影响主业务流；若已提大的路径因隧道切换出现大包连丢，立即触发黑洞检测并回退到 `1,200 B` 基底。
- 对仍走 TCP 的业务路径，边缘网关应开启 TCP MSS Clamping（将 IPv4/IPv6 SYN 包中的 MSS 钳制在 `1,360` / `1,220` 等安全值），并在服务端启用内核 `tcp_mtu_probing`。

### 2.3 RFC 8952 Captive Portal 认证状态识别与告警隔离

第三类“信号满格但外网不可达”发生在机场、高铁站、酒店和咖啡馆的强制门户（Captive Portal）Wi-Fi。手机接入这类热点后，DHCP 已分配局域网私有 IP，状态栏显示满格 Wi-Fi，但在完成网页认证前，路由器会劫持外网 HTTP 流量并重定向到登录页，同时直接丢弃或用自签名证书拦截 HTTPS 443 流量。

如果移动 App 仅凭“本地 Wi-Fi 已关联”就开始高频请求业务 API，会触发大量 `SSLHandshakeException` 与证书校验失败告警，污染安全监控与端侧 RUM（见 [EDGE-17](./17-global-rum-synthetic-observability.md)）。更常见的是，客户端把被劫持返回的 HTML 页面当作 JSON 解析，直接引发崩溃。遵循 RFC 8952（Captive Portal Architecture）[[10]](https://datatracker.ietf.org/doc/html/rfc8952) 与现代移动 OS 能力，端侧应落实两项保护：
- 依赖操作系统级网络验证标志：Android 直接检查 `NetworkCapabilities.NET_CAPABILITY_VALIDATED` 且不含 `NET_CAPABILITY_CAPTIVE_PORTAL` [[18]](https://developer.android.com/develop/connectivity/network-ops/reading-network-state)。iOS 的 `NWPath` 不直接暴露 `isCaptivePortal` 布尔属性，通常结合 `NWPath.status == .satisfied`、RFC 8952 DHCP/RA 门户 API 响应，以及业务轻量明文探针或 TLS 握手特征联合判定 [[16]](https://developer.apple.com/documentation/network)。
- 检测到未验证的 Captive Portal 状态时，客户端主动暂停后台同步与重试，向用户展示“当前 Wi-Fi 需要网页认证”的提示条而非“服务器异常”，并引导用户跳转认证或切换蜂窝网络。

---

## 第 3 章 · 弱网大文件断点续传：离散重传模型与 tus / HTTP `Upload-Offset`

大文件下载可依赖 RFC 9110 `Range` 与边缘 Slice 缓存（见 [EDGE-12](./12-streaming-media-edge-delivery.md)），但移动端上传大文件（如 100 MiB 短视频、高清照片组、端侧崩溃日志包、车载传感器回传）面临的环境更严苛。移动蜂窝上行带宽往往只有下行的 1/5 到 1/10，终端发射功率受限，进电梯或穿隧道随时中断连接。

### 3.1 算例 3：离散分段模型下的整包重传流量放大

不少团队在早期直接用普通 `POST /upload` 表单整包上传 `100 MiB` 文件，一旦失败就从头重传。下面用 `calc/13.py` 的 `model3_resumable_upload_expected_traffic` 量化这一策略的流量代价。

将 `100 MiB` 文件划分为 $`N = 10`$ 个 `10 MiB` 连续传输段，假设弱网下每传 `10 MiB` 发生一次连接中断的独立概率为 $`p`$，单段顺利传完的概率为 $`q = 1 - p`$。为获得简明解析上界，模型按断线前耗尽当前 10 MiB 段计；若按段内均匀随机时刻断线，期望重传量会相应减少半段。
- **整包无续传（任一段断线即丢弃已传字节从 0 重传）**：单次尝试连续传完 10 段的概率为 $`q^{10}`$。单次尝试在失败或成功前平均消耗的段数为 $`\sum_{k=1}^{10} q^{k-1} = \frac{1 - q^{10}}{p}`$，成功平均需要 $`1 / q^{10}`$ 次独立尝试，故最终成功上传 `100 MiB` 的期望总消耗段数为：

$$
E_{\mathrm{whole}} = \frac{1 - q^{N}}{p \cdot q^{N}}
$$

- **分段断点续传（每传完 `10 MiB` 持久化服务端 `Upload-Offset`，断线后仅重传失败段）**：每段独立服从几何分布，平均只需 $`1 / q`$ 次即可成功，期望总消耗段数仅为：

$$
E_{\mathrm{resumable}} = \frac{N}{q}
$$

将每 `10 MiB` 断线率 $`p \in \{5\%, 10\%, 20\%, 30\%\}`$ 代入 `calc/13.py`，得到如下对照数据：

| 每 10 MiB 断线率 $`p`$ | 整包单次成功率 $`q^{10}`$ | 整包重传期望流量（MiB） | 整包放大倍率 | 断点续传期望流量（MiB） | 续传放大倍率 | 断点续传节省流量 |
|---:|---:|---:|---:|---:|---:|---:|
| 5% | 59.87% | 134.04 MiB | 1.34× | 105.26 MiB | 1.05× | 21.47% |
| 10% | 34.87% | 186.80 MiB | 1.87× | 111.11 MiB | 1.11× | 40.52% |
| 20% | 10.74% | 415.66 MiB | 4.16× | 125.00 MiB | 1.25× | 69.93% |
| 30% | 2.82% | 1,146.71 MiB | 11.47× | 142.86 MiB | 1.43× | 87.54% |

![断线率 30% 时 100 MiB 整包重试耗 1,146.7 MiB，续传仅 142.9 MiB](assets/13-mobile-weak-network-resilience/fig-06.svg)

图 6 的计算结果非常明确：当网络质量降至每传 10 MiB 有 30% 概率断线（高铁、地铁或地下车库常见），整包上传一次成功的概率跌到 `2.82%`。手机平均要消耗 `1.12 GiB`（`1,146.71 MiB`，`11.47×`）流量才能完成 100 MiB 上传；在实际交互中，用户往往在第 3 次卡在 85% 失败时就放弃关闭了 App。改用断点续传后，总流量控制在 `142.86 MiB`（`1.43×`），节省 `87.54%` 带宽。若进一步把续传块粒度细化到 `2–4 MiB`，单块断线率更低，期望放大倍率可压低到 `1.1×` 以内。

### 3.2 工业标准协议：tus 1.0.x 与 IETF HTTP 可恢复上传草案

与其在各业务线重复设计不兼容的私有分片接口，边缘上传网关应优先对接事实标准 tus 1.0.0 [[14]](https://tus.io/protocols/resumable-upload) 或跟进 IETF `draft-ietf-httpbis-resumable-upload` [[13]](https://datatracker.ietf.org/doc/html/draft-ietf-httpbis-resumable-upload)。两者都遵循“服务端持久化偏移 + `HEAD` 查询 `Upload-Offset` + `PATCH` 续传”的思路，协议细节上有所差异：tus 1.0.0 使用 `Tus-Resumable: 1.0.0` 版本头、`POST` 创建会话、`application/offset+octet-stream` 续传并用 `409 Conflict` 标示偏移冲突；IETF HTTPBIS 草案则取消了 `Tus-Resumable`，改用 `Upload-Complete` 布尔头、`104 Upload Resumption Supported` 信息响应与 `application/partial-upload` 媒体类型。下面以现网生态最成熟的 tus 1.0.0 四步流程为例拆解：

1. **创建可恢复会话（`POST`）**：客户端携带 `Upload-Length: 104857600`、`Tus-Resumable: 1.0.0` 及可选元数据向上传入口发起 `POST`。服务端分配唯一不可猜测的上传资源 URI（如 `Location: /uploads/24e533e02ec3...`）并返回 `201 Created`。
2. **分块流式追加（`PATCH`）**：客户端按弱网自适应块大小（典型 `1–4 MiB`）向该 URI 发送 `PATCH`，请求头携带 `Upload-Offset: <当前偏移>`、`Content-Type: application/offset+octet-stream` 与 `Tus-Resumable: 1.0.0`。单块完整性可由 `Upload-Checksum` 校验；按 tus checksum 扩展规范，`sha1` 为必选算法，`sha256` 需先经 `OPTIONS` 响应头 `Tus-Checksum-Algorithm` 确认服务端支持。服务端落盘后返回 `204 No Content` 与更新后的 `Upload-Offset`。
3. **断线无歧义恢复（`HEAD`）**：地铁进隧道断流或 App 被系统杀后台重启后，客户端不猜测已传进度，而是向持久化在本地 SQLite 的上传 URI 发起轻量 `HEAD` 请求。服务端返回已落盘的 `Upload-Offset: 73400320`，并附带 `Cache-Control: no-store` 防止中间代理缓存旧偏移。客户端直接 `seek(73400320)` 从断点续传。
4. **乐观锁防乱序覆盖（`409 Conflict`）**：若切网重试导致客户端携带过期的 `Upload-Offset`，服务端严格比对偏移并返回 `409 Conflict`。客户端据此重新发起 `HEAD` 同步真实位点，避免字节错位或数据静默覆盖。

---

## 第 4 章 · 弱网上行 Bufferbloat 治理与窄带载荷压缩

解决了切网断流、双栈黑洞与大文件续传之后，移动弱网下还有两类容易被服务端监控遗漏的延迟来源：同一台手机后台自造的上行缓冲膨胀（Bufferbloat），以及在 500 kbps 窄带上明文传输几百 KB 冗余 JSON。

### 4.1 算例 4：512 KiB 深 FIFO 队列对前台交易延迟的影响

Bufferbloat（缓冲膨胀 [[12]](https://www.bufferbloat.net/projects/bloat/wiki/Introduction/)）指家用 Wi-Fi 路由器、光猫或蜂窝基站为了拉高吞吐跑分，在出口队列配置了很深的无管理 FIFO 缓冲区（常见 `512 KiB` 至 `2 MiB`）。平时没有大流量上传时队列为空，延迟表现正常；一旦手机后台线程开始上传高清图片、崩溃 Dump 或全量行为埋点，TCP 拥塞控制（如 Cubic）会把上行链路与路由器 FIFO 队列填满，直到队列溢出丢包才降速。

排在这些大上传包后面的，正是用户此时在前台点击的“下单支付”或“发送消息”小包。用 `calc/13.py` 的 `model4_bufferbloat_vs_fq_codel` 计算 `512 KiB`（`4,194,304 bits`）深 FIFO 队列被后台上传填满时的排队延迟，并与部署了 RFC 8290 FQ-CoDel 的链路对比。遵循 RFC 8290 §5.2.2，FQ-CoDel 默认 `target = 5.0 ms`，在低速链路上不低于单个 `1,500 B` MTU 的串行化耗时，即 `1 Mbps` 取 `12.0 ms`、`2 Mbps` 取 `6.0 ms`、`>= 5 Mbps` 保持 `5.0 ms` [[11]](https://datatracker.ietf.org/doc/html/rfc8290)：

| 弱网上行可用带宽 | 512 KiB 深 FIFO 排队延迟（ms） | RFC 8290 FQ-CoDel 有效目标（ms） | 排队延迟劣化倍数 |
|---:|---:|---:|---:|
| 1.0 Mbps | 4,194.3 ms（4.19 s） | 12.0 ms | 349.5× |
| 2.0 Mbps | 2,097.2 ms（2.10 s） | 6.0 ms | 349.5× |
| 5.0 Mbps | 838.9 ms | 5.0 ms | 167.8× |
| 10.0 Mbps | 419.4 ms | 5.0 ms | 83.9× |
| 20.0 Mbps | 209.7 ms | 5.0 ms | 41.9× |

![弱网上行满载时 512 KiB FIFO 队列积压达 4,194 ms，FQ-CoDel 稳在 5–12 ms](assets/13-mobile-weak-network-resilience/fig-07.svg)

图 7 说明了端侧管控的必要性：业务团队无法推动全球用户升级家用光猫固件去开启 FQ-CoDel，但可以约束 App 自身的后台上行行为。在 `1–2 Mbps` 弱网上行里放任日志或视频全速上传，等同于把自家前台核心交易接口的 RTT 拉高到 `2.1–4.2 秒`。端侧必须落实两条硬约束：
- **前后台请求队列严格优先级分离**：前台用户交互 API 始终享有最高调度优先级。一旦有前台活跃交易请求在飞，客户端网络层主动暂停后台埋点、图片和预取上传，或将其限速到当前估算上行带宽的 `30%` 以下，并优先推迟到 Wi-Fi 空闲时段执行。
- **服务端与端侧协同启用延迟感知拥塞控制**：在边缘与端侧 QUIC 栈优先采用 BBR 等基于带宽和最小 RTT 探测的拥塞控制算法（见 [EDGE-04](./04-edge-tls-quic-http3.md)），从发送端避免把中转 FIFO 队列塞满。

### 4.2 算例 5：500 kbps 弱网下的载荷裁剪与 Brotli 压缩收益

在高速宽带下，延迟矛盾主要集中在握手 RTT。但用户进入 `500 kbps`（`0.5 Mbps`）且 `RTT = 200 ms` 的地铁车厢或偏远乡村基站后，带宽传输本身会取代 RTT 成为首要瓶颈。此时首页聚合接口里如果携带 50 个未用字段、长 URL 埋点参数和冗余嵌套 JSON，会直接拉长首屏白屏时间。

用 `calc/13.py` 的 `model5_weak_network_payload_compression` 核算在 `500 kbps` 带宽、`200 ms` RTT 下下载 `200.0 KB`（`200,000 B`）原始首页 JSON 的四种方案。此处按已缓存 DNS 下的 1-RTT 建连加 1-RTT HTTP 请求响应共 `2-RTT / 400 ms` 计，以区别于算例 1 的冷启动 3-RTT 口径：

| 载荷传输与压缩方案 | 线上传输体积（KB） | 纯网络传输耗时（ms） | 含 2-RTT 握手总耗时（ms） | 相对未压缩提速 |
|---|---:|---:|---:|---:|
| 未压缩原始 JSON（1.0×） | 200.00 KB | 3,200.0 ms | 3,600.0 ms | 1.00× |
| gzip 压缩（3.5×） | 57.14 KB | 914.3 ms | 1,314.3 ms | 2.74× |
| Brotli RFC 7932（4.5×） | 44.44 KB | 711.1 ms | 1,111.1 ms | 3.24× |
| 字段裁剪 + Protobuf + Brotli（10.0×） | 20.00 KB | 320.0 ms | 720.0 ms | 5.00× |

![500 kbps 弱网下载 200 KB JSON，裁剪与压缩把总耗时从 3.6 s 压至 0.72 s](assets/13-mobile-weak-network-resilience/fig-08.svg)

图 8 展示了弱网优化的杠杆排序：在 `500 kbps` 窄带上，省去 1 个 TLS RTT 只快 `200 ms`，而开启边缘动态 Brotli（RFC 7932 [[15]](https://datatracker.ietf.org/doc/html/rfc7932)）并配合字段裁剪和紧凑二进制序列化（Protobuf），能把传输耗时从 `3,200 ms` 压至 `320 ms`，端到端总耗时从 `3.60 s` 降至 `0.72 s`（`5.0×` 提速）。动态接口建议采用 Brotli 压缩等级 4–5 以兼顾边缘 CPU 与压缩率，静态资源在构建期预压至等级 11。针对移动端图片与列表缩略图，检测到蜂窝弱网时还应自动降级分辨率并切换 WebP/AVIF 编码，避免向手机下发桌面端 4K 原图。

---

## 第 5 章 · 端侧竞速与断点续传代码实现及复合弱网推演

### 5.1 实现 1：遵循 RFC 8305 的纯标准库 Python `asyncio` Happy Eyeballs v2 竞速建连器

下面的纯标准库 Python 实现要求 Python `>= 3.11`（使用 `asyncio.timeout`），落地了 RFC 8305 的四项核心逻辑：第一，并发查询 `AAAA` 与 `A` 记录。若 `A` 先返回，多等 `50 ms` 的 `Resolution Delay` 给 `AAAA` 机会；若 `AAAA` 先返回，也留 `50 ms` 等待 `A`（若 `AAAA` 为空则等 `A` 完成），避免丢弃 IPv4 备选并正确 `await` 已取消的 DNS 任务。第二，按 IPv6 与 IPv4 交替排布候选地址。第三，每隔 `250 ms` 错峰发起下一个候选连接；当前一候选立即失败（如 `ECONNREFUSED`）时不等满 `250 ms`，直接拉起下一个。第四，任意一条连接胜出后立即经 `asyncio.wait(..., FIRST_COMPLETED)` 返回，并取消其余挂起任务，避免等待黑洞任务或泄漏文件描述符。若用于 443 端口 TLS 建连，向 `asyncio.open_connection(host=ip, ..., ssl=ssl_ctx, server_hostname=host)` 传 IP 时须显式传入原始域名 `server_hostname=host`，以正确发送 SNI 并校验服务器证书。

```python
#!/usr/bin/env python3
"""Minimal RFC 8305 Happy Eyeballs v2 connector (Python >= 3.11 pure asyncio stdlib)."""
from __future__ import annotations

import asyncio
import socket
import sys


def interleave_addresses(
    v6_addrs: list[tuple[int, str, int]],
    v4_addrs: list[tuple[int, str, int]],
) -> list[tuple[int, str, int]]:
    """RFC 8305 §4: interleave IPv6 and IPv4 candidates, preferring IPv6 first."""
    ordered: list[tuple[int, str, int]] = []
    max_len = max(len(v6_addrs), len(v4_addrs))
    for i in range(max_len):
        if i < len(v6_addrs):
            ordered.append(v6_addrs[i])
        if i < len(v4_addrs):
            ordered.append(v4_addrs[i])
    return ordered


async def resolve_family(host: str, port: int, family: int) -> list[tuple[int, str, int]]:
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, port, family=family, type=socket.SOCK_STREAM)
    except OSError:
        return []
    seen: set[str] = set()
    result: list[tuple[int, str, int]] = []
    for fam, _, _, _, sockaddr in infos:
        ip = sockaddr[0]
        if ip not in seen:
            seen.add(ip)
            result.append((fam, ip, port))
    return result


async def happy_eyeballs_connect(
    host: str,
    port: int,
    resolution_delay_s: float = 0.050,  # RFC 8305 §3: 50 ms
    attempt_delay_s: float = 0.250,     # RFC 8305 §5: 250 ms
    overall_timeout_s: float = 10.0,
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter, str]:
    t_v6 = asyncio.create_task(resolve_family(host, port, socket.AF_INET6))
    t_v4 = asyncio.create_task(resolve_family(host, port, socket.AF_INET))

    try:
        done, _ = await asyncio.wait({t_v6, t_v4}, return_when=asyncio.FIRST_COMPLETED)
        if t_v4 in done and not t_v6.done():
            await asyncio.wait({t_v6}, timeout=resolution_delay_s)
        elif t_v6 in done and not t_v4.done():
            # 若 AAAA 返回空（纯 IPv4 域名），完整等待 A；否则多等 50 ms 保留 IPv4 备选
            v6_so_far = t_v6.result() if not t_v6.cancelled() else []
            await asyncio.wait({t_v4}, timeout=None if not v6_so_far else resolution_delay_s)

        v6 = t_v6.result() if t_v6.done() and not t_v6.cancelled() else []
        v4 = t_v4.result() if t_v4.done() and not t_v4.cancelled() else []
    finally:
        for t in (t_v6, t_v4):
            if not t.done():
                t.cancel()
        await asyncio.gather(t_v6, t_v4, return_exceptions=True)

    candidates = interleave_addresses(v6, v4)
    if not candidates:
        raise OSError(f"DNS resolution returned no addresses for {host}:{port}")

    loop = asyncio.get_running_loop()
    winner_fut: asyncio.Future[tuple[asyncio.StreamReader, asyncio.StreamWriter, str]] = loop.create_future()
    tasks: set[asyncio.Task[None]] = set()
    last_err: list[Exception] = []

    async def try_one(fam: int, ip: str, p: int) -> None:
        try:
            # 若直连 443 开启 TLS，须传入 ssl=ssl_ctx 与 server_hostname=host 确保 SNI 与证书域名校验正确
            reader, writer = await asyncio.open_connection(host=ip, port=p, family=fam)
            if not winner_fut.done():
                winner_fut.set_result((reader, writer, ip))
            else:
                writer.close()
                await writer.wait_closed()
        except Exception as exc:  # noqa: BLE001 — collect per-candidate connect failures
            last_err.append(exc)

    returned_winner = False
    try:
        async with asyncio.timeout(overall_timeout_s):
            for idx, (fam, ip, p) in enumerate(candidates):
                if winner_fut.done():
                    break
                cur = asyncio.create_task(try_one(fam, ip, p))
                tasks.add(cur)
                if idx + 1 < len(candidates):
                    # 若当前候选在 250 ms 内立即失败（如 ECONNREFUSED）或已有胜者，立刻推进不干等
                    await asyncio.wait({winner_fut, cur}, timeout=attempt_delay_s, return_when=asyncio.FIRST_COMPLETED)

            # 等待胜者出现，或全部在途任务结束；一旦胜出立刻脱离，绝不死等黑洞 IPv6 任务
            while not winner_fut.done():
                pending = {t for t in tasks if not t.done()}
                if not pending:
                    break
                await asyncio.wait({winner_fut, *pending}, return_when=asyncio.FIRST_COMPLETED)

            if winner_fut.done():
                returned_winner = True
                return winner_fut.result()
            raise OSError(f"all {len(candidates)} connect attempts failed; last={last_err[-1] if last_err else 'unknown'}")
    finally:
        for t in tasks:
            if not t.done():
                t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        # 若因异常/超时退出但 winner_fut 恰好完成，主动关闭防 socket 泄漏
        if not returned_winner and winner_fut.done() and not winner_fut.cancelled():
            _, w, _ = winner_fut.result()
            w.close()
            await w.wait_closed()


async def _demo() -> None:
    host = sys.argv[1] if len(sys.argv) > 1 else "example.com"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 443
    _, writer, ip = await happy_eyeballs_connect(host, port)
    print(f"CONNECTED: {host}:{port} -> winner IP {ip}")
    writer.close()
    await writer.wait_closed()


if __name__ == "__main__":
    asyncio.run(_demo())
```

### 5.2 实现 2：遵循 tus 1.0.0 协议的纯标准库 Python 断点续传状态机客户端

以下脚本实现了 tus 1.0.0 客户端的容错状态机：先由 `POST` 创建上传会话（生产移动端应落盘至本地 SQLite 以跨进程保活），再以分块 `PATCH` 携带 `Upload-Offset`、`Tus-Resumable: 1.0.0` 与单块校验头追加数据。默认校验算法取 tus checksum 扩展必选的 `sha1`，经 `OPTIONS` 确认服务端支持后可切换为 `sha256`。脚本统一按 `consecutive_failures` 累计失败次数并执行指数退避，防止因计数被重置陷入死循环，同时将 `HEAD` 偏移查询也包在 `try/except` 中保护。错误处理严格区分可恢复状态（网络断线、`409 Conflict`、`460 Checksum Mismatch`、`429`/`5xx`）与不可恢复状态（`404`/`410` 会话过期、`412` 版本不兼容）。

```python
#!/usr/bin/env python3
"""Minimal tus 1.0.0 resumable upload client with bounded backoff & HEAD offset recovery (stdlib)."""
from __future__ import annotations

import base64
import hashlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TUS_VERSION = "1.0.0"


def _request(url: str, method: str, headers: dict[str, str], data: bytes | None = None, timeout: float = 15.0):
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    return urllib.request.urlopen(req, timeout=timeout)


def create_session(endpoint: str, total_size: int) -> str:
    headers = {
        "Tus-Resumable": TUS_VERSION,
        "Upload-Length": str(total_size),
        "Content-Length": "0",
    }
    with _request(endpoint, "POST", headers, data=b"") as resp:
        loc = resp.headers.get("Location")
        if not loc:
            raise RuntimeError("tus server missing Location header on 201 Created")
        return urllib.parse.urljoin(endpoint, loc)


def query_offset(upload_url: str) -> int:
    headers = {"Tus-Resumable": TUS_VERSION, "Cache-Control": "no-cache"}
    with _request(upload_url, "HEAD", headers) as resp:
        off = resp.headers.get("Upload-Offset")
        if off is None or not off.isdigit():
            raise RuntimeError(f"invalid Upload-Offset from HEAD: {off!r}")
        return int(off)


def upload_resumable(
    endpoint: str,
    file_path: Path,
    chunk_bytes: int = 2 * 1024 * 1024,  # 2 MiB 弱网推荐块大小
    max_consecutive_failures: int = 6,
    checksum_alg: str = "sha1",          # tus checksum 扩展必选 sha1；经 OPTIONS 确认后可切 sha256
    existing_upload_url: str | None = None,
) -> str:
    total_size = file_path.stat().st_size
    upload_url = existing_upload_url or create_session(endpoint, total_size)
    offset = query_offset(upload_url) if existing_upload_url else 0
    consecutive_failures = 0

    with file_path.open("rb") as fh:
        while offset < total_size:
            fh.seek(offset)
            chunk = fh.read(chunk_bytes)
            if not chunk:
                break
            digest = hashlib.new(checksum_alg, chunk).digest()
            digest_b64 = base64.b64encode(digest).decode("ascii")
            headers = {
                "Tus-Resumable": TUS_VERSION,
                "Content-Type": "application/offset+octet-stream",
                "Upload-Offset": str(offset),
                "Upload-Checksum": f"{checksum_alg} {digest_b64}",
                "Content-Length": str(len(chunk)),
            }
            try:
                with _request(upload_url, "PATCH", headers, data=chunk) as resp:
                    new_off = resp.headers.get("Upload-Offset")
                    offset = int(new_off) if new_off and new_off.isdigit() else offset + len(chunk)
                consecutive_failures = 0
                continue
            except urllib.error.HTTPError as exc:
                if exc.code in (404, 410, 412):
                    # 404/410 会话过期丢失、412 Tus-Resumable 版本不匹配：不可恢复，立即上抛
                    raise RuntimeError(f"unrecoverable tus HTTP {exc.code} at offset {offset}") from exc
                if exc.code not in (409, 429, 460) and exc.code < 500:
                    raise
            except (urllib.error.URLError, TimeoutError, OSError):
                pass

            consecutive_failures += 1
            if consecutive_failures >= max_consecutive_failures:
                raise RuntimeError(f"upload aborted at offset {offset} after {consecutive_failures} consecutive failures")
            time.sleep(min(16.0, 0.5 * (2 ** (consecutive_failures - 1))))

            # HEAD 校准服务端真实落盘偏移同样置于异常保护中，断网期间不直接崩溃
            try:
                offset = query_offset(upload_url)
            except urllib.error.HTTPError as exc:
                if exc.code in (404, 410, 412):
                    raise RuntimeError(f"tus session lost during HEAD recovery: HTTP {exc.code}") from exc
            except (urllib.error.URLError, TimeoutError, OSError):
                pass
    return upload_url


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: tus_client.py <tus_endpoint_url> <local_file> [existing_upload_url]", file=sys.stderr)
        sys.exit(2)
    res_url = upload_resumable(
        sys.argv[1],
        Path(sys.argv[2]),
        existing_upload_url=sys.argv[3] if len(sys.argv) > 3 else None,
    )
    print("UPLOAD COMPLETE:", res_url)
```

### 5.3 【示意】算例推演：通勤切网、后台上行排队与整包重传叠加导致的下单超时

下面将本章算例 1、3、4、5 串成一个在内容社交与电商 App 中高发的复合弱网排障场景（本节为基于前文模型构造的示意算例，不指向特定真实机构）：

- **08:15（走出写字楼电梯，触发 15 秒 Wi-Fi 假在线断流）**：用户刷完短视频准备下单，走出大门时手机仍挂着一格衰减 Wi-Fi。该版本 App 既未开启 Cronet QUIC 连接迁移，也没有在 `NWPathMonitor`/`NetworkCallback` 切网回调中关闭旧 TCP 连接池。点击“去支付”后，请求落在已静默失联的旧 HTTP/2 socket 上，按算例 1 卡在 `1+2+4+8 = 15 s` 的 TCP RTO 退避等待中。
- **08:16（切入拥挤 4G，后台整包上传塞满上行引发 Bufferbloat）**：15 秒后手机切回 4G，App 的诊断 SDK 检测到网络恢复，立即拉起一条 `100 MiB` 无续传日志与草稿视频整包上传。该上传将地铁口仅 `1.5 Mbps` 的弱网上行与基站深 FIFO 队列填满。按算例 4，深 FIFO 队列把同机前台再次点击的支付 API 排队延迟拉长至 `2.5 s+`。用户经过信号盲区断流时，`100 MiB` 整包上传又从 0 重传（按算例 3 放大数倍），持续占用上行管道。
- **08:17（未压缩首页 JSON 叠加延迟）**：支付超时返回首页后，客户端重刷一份 `200 KB` 未裁剪的首页聚合 JSON，且请求漏带 `Accept-Encoding: br`。在剩余不足 `500 kbps` 的有效带宽下，加载又消耗了 `3.6 s`（算例 5），用户最终退出 App，而服务端监控面板的 2xx 成功率仍显示 `99.98%`。
- **端网协同修复**：团队分四步完成治理。首先，接入 Cronet / `URLSession` HTTP/3 并配合边缘 L4 开启 QUIC CID 一致性路由，同时在 TCP 回落分支绑定 OS 路径回调主动清理旧池，将切网恢复从 `15.15 s` 降至 `0.24–1.15 s`。其次，端侧网络调度器将诊断日志与后台上传设为最低优先级，前台有交易请求在飞时自动限速让路。再次，大于 `5 MiB` 的端侧上传统一迁移至 tus `2 MiB` 断点续传。最后，首页聚合接口裁剪 60% 冗余字段并开启边缘 Brotli 压缩，地铁弱网首屏 P95 下降超过 70%。

![移动端弱网与网络切换韧性上线前六项架构门禁](assets/13-mobile-weak-network-resilience/fig-09.svg)

---

## 第 6 章 · 移动端弱网与网络切换韧性测试与排障 Runbook

移动端网络问题之所以总在发版后才暴露，是因为研发测试环境往往连着办公室千兆满格 Wi-Fi。以下 12 项 Runbook 覆盖发版前弱网损伤回归、边缘 QUIC/Happy Eyeballs/Brotli 核验与线上端网联合排障。

- [ ] **#1 校验边缘域名已同时发布 RFC 9460 `HTTPS`（TYPE65）DNS 记录与双栈 `AAAA`/`A` 解析**：确认边缘接入已向移动端下发 `alpn="h3,h2"` 提示，避免客户端白等 `Alt-Svc` 首次 TCP 往返才能发现 HTTP/3（使用 `TYPE65` 兼容 macOS 自带老版 BIND 9.10 `dig`）。
  ```bash
  dig +short TYPE65 api.example.com && dig +short AAAA api.example.com && dig +short A api.example.com
  ```
- [ ] **#2 核验边缘接入点完整支持 HTTP/3（QUIC）握手与回落兼容性**：用 `--http3-only` 强制校验原生 QUIC 握手（避免 `--http3` 静默回落掩盖 UDP 故障），并辅以常规 `--http3` 核验回落路径。
  ```bash
  curl -sS --http3-only -D - -o /dev/null -w "http_version=%{http_version} connect=%{time_connect}s tls=%{time_appconnect}s total=%{time_total}s\n" https://api.example.com/healthz
  ```
- [ ] **#3 在边缘四层负载均衡核实 QUIC Connection ID 一致性路由配置**：模拟客户端同一 QUIC 会话更换源 IP（如借助开源 QUIC 测试客户端或真实手机开关 Wi-Fi 抓包），确认服务端在收到新源 IP 报文后返回 `PATH_CHALLENGE` 而非 `Stateless Reset` 或 `CONNECTION_CLOSE`，验证边缘 L4 已按 CID 路由回原代理实例。
- [ ] **#4 在双端（iOS/Android）弱网回归中实测 Wi-Fi ↔ 5G 切换恢复耗时**：在测试机开启端侧网络埋点，于持续下载与 API 轮询期间手动拔掉 Wi-Fi 路由器 WAN 口（精准模拟“满格假在线黑洞”，不要只点手机关 Wi-Fi 开关），验收 TCP 回落路径恢复 `< 2 s`、QUIC 迁移路径 `< 0.5 s`，绝不出现 `15 s+` 卡死。
- [ ] **#5 模拟 IPv6 静默黑洞验证客户端 Happy Eyeballs v2/v3 竞速生效**：在测试网网关用防火墙规则静默 `DROP` 发往目标 IPv6 地址的 SYN（不回 `REJECT`/ICMP），运行客户端或第 5.1 节脚本实测建连耗时是否落在 `250 ms + 2×RTT` 预期区间内。
  ```bash
  # 在 Linux 测试宿主机上临时构造针对指定 IPv6 测试段的静默黑洞（测试完立即用 -D 删除）
  # sudo ip6tables -I OUTPUT -d 2001:db8::/32 -j DROP
  python3 happy_eyeballs.py api.example.com 443
  ```
- [ ] **#6 探测移动蜂窝/VPN 隧道路径 MTU 并核验 QUIC `1,200 B` 安全基底**：在模拟 `MTU = 1,280 B` 隧道（丢弃 ICMP `Packet Too Big`）下验证握手与大响应包不发生静默超时；日常用禁分片 `ping` 探测路径 MTU 时注意扣除包头长度（IPv4 扣 `28 B`：测试 `1400 B` 用 `-s 1372`，测试 `1280 B` 用 `-s 1252`；IPv6 扣 `48 B`：测试 `1280 B` 用 `-s 1232`）。
  ```bash
  # IPv4 探测 1280 B 隧道基底（1252 + 28 = 1280 B）；macOS 用 -D，Linux 用 ping -4 -c 3 -M do -s 1252
  ping -c 3 -D -s 1252 api.example.com
  ```
- [ ] **#7 模拟 Captive Portal 认证劫持，验收 App 不误报 TLS 证书崩溃且不触发重连风暴**：将测试机接入重定向至自签名登录页的模拟门户热点，验证 App 准确识别 OS 门户状态、停止后台重试并弹出友好网络认证引导，且不向服务端监控上报伪造的 TLS 安全告警。
- [ ] **#8 验证边缘上传网关的 tus 1.0.0 `OPTIONS`/`HEAD`/`PATCH` 协议头、校验算法与 `Cache-Control: no-store`**：探测上传端点支持的 tus 版本、扩展与 `Tus-Checksum-Algorithm`，并对已有上传会话执行 `HEAD` 确认 `Upload-Offset` 带 `Cache-Control: no-store` 绝不被 CDN 缓存污染。
  ```bash
  curl -sS -X OPTIONS -D - -o /dev/null https://upload.example.com/files/ | grep -iE '^(HTTP/|tus-resumable:|tus-version:|tus-extension:|tus-checksum-algorithm:|tus-max-size:)'
  curl -sS -I -H "Tus-Resumable: 1.0.0" https://upload.example.com/files/<upload_id> | grep -iE '^(HTTP/|upload-offset:|cache-control:)'
  ```
- [ ] **#9 用 Linux `tc netem`（或 iOS Network Link Conditioner）构造“30% 段断线 + 500 kbps”弱网，验收断点续传流量放大 `< 1.5×`**：对 `100 MiB` 测试文件执行上传并在传输中人为切断两次网络，校验客户端重连后能从服务端 `Upload-Offset` 无缝续传、最终文件 SHA-256 100% 匹配（注意单机 `tc qdisc` 仅作用于出向，若需 `200 ms` RTT 需设 `delay 200ms` 或双端各设 `100ms`）。
  ```bash
  # 单机出向注入 200 ms 附加延迟（近似 +200 ms RTT）、5% 丢包与 500 kbps 上行限速（测试后 tc qdisc del dev eth0 root 清理）
  # sudo tc qdisc replace dev eth0 root netem delay 200ms 20ms loss 5% rate 500kbit
  ```
- [ ] **#10 核查移动端前后台上行队列隔离，防后台上传自造 Bufferbloat**：在限速 `1 Mbps` 上行的测试 Wi-Fi 上触发后台大文件上传，同时在前台连续发起 20 次轻量 `/healthz` 或下单模拟请求，校验前台 P95 延迟未因后台上传被拉高至 `> 500 ms`。
- [ ] **#11 核验核心移动端 API 已开启 RFC 7932 Brotli 压缩并检查响应体积预算**：抽检首页、商品详情与信息流聚合接口在携带 `Accept-Encoding: br, gzip` 时的压缩编码与传输字节数，为核心首屏接口设置单响应压缩后 `< 30 KB` 的 CI 体积红线。
  ```bash
  curl -sS -H "Accept-Encoding: br, gzip" -D - -o /dev/null -w "size_download=%{size_download}B total=%{time_total}s\n" https://api.example.com/v1/home | grep -iE '^(HTTP/|content-encoding:|vary:|size_download=)'
  ```
- [ ] **#12 在端侧 RUM 埋点按网络切换、IP 族、协议与错误阶段分维度监控长尾**：确认客户端埋点独立上报 `dns_ms`、`tcp_or_quic_connect_ms`、`tls_ms`、`ttfb_ms`、`protocol(h2/h3)`、`ip_family(v4/v6)` 及 `handover_occurred` 标记，使值班人员可直接区分“边缘慢”与“端侧切网断流或 IPv6 静默丢包”。

移动端弱网与网络切换治理的前提，是承认最后一公里连接随时可能中断，并把容错前移到端侧传输栈与边缘接入层的协同设计中。工程落点可以归结为四条：用 OS 路径回调与 QUIC 连接迁移把切网恢复压至 `0.24–1.15 s`；用 Happy Eyeballs、DPLPMTUD `1,200 B` 基底和 Captive Portal 识别绕开静默建连故障；用 tus / HTTP `Upload-Offset` 续传把弱网大文件流量放大控制在 `1.43×`；用前后台上行隔离与 Brotli 载荷裁剪压平弱网排队与传输延迟。

解决了单台设备的弱网连通性后，下一篇 [EDGE-14](./14-client-retry-backoff-degradation.md) 转向群体失效场景：当百万台在线设备同时遭遇边缘抖动时，如何借助全抖动退避、客户端重试预算与首屏静态兜底开关阻止局部波动演变为压垮源站的重试风暴。

---

## 参考文献

[1] J. Iyengar, M. Thomson (IETF). RFC 9000: QUIC: A UDP-Based Multiplexed and Secure Transport (2021) [https://datatracker.ietf.org/doc/html/rfc9000](https://datatracker.ietf.org/doc/html/rfc9000)

[2] M. Bishop (IETF). RFC 9114: HTTP/3 (2022) [https://datatracker.ietf.org/doc/html/rfc9114](https://datatracker.ietf.org/doc/html/rfc9114)

[3] D. Schinazi, T. Pauly (IETF). RFC 8305: Happy Eyeballs Version 2: Better Connectivity Using Concurrency (2017) [https://datatracker.ietf.org/doc/html/rfc8305](https://datatracker.ietf.org/doc/html/rfc8305)

[4] T. Pauly, D. Schinazi, N. Jaju, K. Ishibashi (IETF Draft). Happy Eyeballs Version 3 (draft-ietf-happy-happyeyeballs-v3) (2026) [https://datatracker.ietf.org/doc/html/draft-ietf-happy-happyeyeballs-v3](https://datatracker.ietf.org/doc/html/draft-ietf-happy-happyeyeballs-v3)

[5] B. Schwartz, M. Bishop, E. Nygren (IETF). RFC 9460: Service Binding and Parameter Specification via the DNS (SVCB and HTTPS Resource Records) (2023) [https://datatracker.ietf.org/doc/html/rfc9460](https://datatracker.ietf.org/doc/html/rfc9460)

[6] A. Ford, C. Raiciu, M. Handley, O. Bonaventure, C. Paasch (IETF). RFC 8684: TCP Extensions for Multipath Operation with Multiple Addresses (2020) [https://datatracker.ietf.org/doc/html/rfc8684](https://datatracker.ietf.org/doc/html/rfc8684)

[7] W. Eddy (IETF). RFC 9293: Transmission Control Protocol (TCP) (2022) [https://datatracker.ietf.org/doc/html/rfc9293](https://datatracker.ietf.org/doc/html/rfc9293)

[8] Y. Cheng, J. Chu, S. Radhakrishnan, A. Jain (IETF). RFC 7413: TCP Fast Open (2014) [https://datatracker.ietf.org/doc/html/rfc7413](https://datatracker.ietf.org/doc/html/rfc7413)

[9] G. Fairhurst, T. Jones, M. Tüxen, I. Rüngeler, T. Völker (IETF). RFC 8899: Packetization Layer Path MTU Discovery for Datagram Transports (2020) [https://datatracker.ietf.org/doc/html/rfc8899](https://datatracker.ietf.org/doc/html/rfc8899)

[10] K. Larose, D. Dolson, H. Liu (IETF). RFC 8952: Captive Portal Architecture (2020) [https://datatracker.ietf.org/doc/html/rfc8952](https://datatracker.ietf.org/doc/html/rfc8952)

[11] T. Hoeiland-Joergensen, P. McKenney, D. Taht, J. Gettys, E. Dumazet (IETF). RFC 8290: The Flow Queue CoDel Packet Scheduler and Active Queue Management Algorithm (2018) [https://datatracker.ietf.org/doc/html/rfc8290](https://datatracker.ietf.org/doc/html/rfc8290)

[12] Bufferbloat.net. Introduction to Bufferbloat (2026) [https://www.bufferbloat.net/projects/bloat/wiki/Introduction/](https://www.bufferbloat.net/projects/bloat/wiki/Introduction/)

[13] M. Kleidl, G. Zhang, L. Pardue, Eds. (IETF HTTPBIS Draft). Resumable Uploads for HTTP (draft-ietf-httpbis-resumable-upload) (2026) [https://datatracker.ietf.org/doc/html/draft-ietf-httpbis-resumable-upload](https://datatracker.ietf.org/doc/html/draft-ietf-httpbis-resumable-upload)

[14] tus.io. Resumable Upload Protocol 1.0.x (2026) [https://tus.io/protocols/resumable-upload](https://tus.io/protocols/resumable-upload)

[15] J. Alakuijala, Z. Szabadka (IETF). RFC 7932: Brotli Compressed Data Format (2016) [https://datatracker.ietf.org/doc/html/rfc7932](https://datatracker.ietf.org/doc/html/rfc7932)

[16] Apple Developer. Network.framework Documentation — NWPathMonitor & NWConnection (2026) [https://developer.apple.com/documentation/network](https://developer.apple.com/documentation/network)

[17] Apple Support. About Connectivity Assist (Wi-Fi Assist) (2026) [https://support.apple.com/en-us/127686](https://support.apple.com/en-us/127686)

[18] Android Developers. Read network state — ConnectivityManager & NetworkCallback (2026) [https://developer.android.com/develop/connectivity/network-ops/reading-network-state](https://developer.android.com/develop/connectivity/network-ops/reading-network-state)

[19] Android Developers. Perform network operations using Cronet (2026) [https://developer.android.com/develop/connectivity/cronet](https://developer.android.com/develop/connectivity/cronet)

[20] Meta. mvfst: An implementation of the QUIC transport protocol (2026) [https://github.com/facebook/mvfst](https://github.com/facebook/mvfst)

[21] Google. QUICHE: Production QUIC and HTTP/3 library (2026) [https://github.com/google/quiche](https://github.com/google/quiche)

---

上一篇：[EDGE-12｜边缘计算与流量治理｜流媒体与大文件边缘分发：HLS/DASH 分片对齐、ABR 码率震荡与低延迟直播护源](./12-streaming-media-edge-delivery.md) · [目录](./README.md) · 下一篇：[EDGE-14｜端侧与移动韧性｜端侧重试、熔断与优雅降级：客户端重试风暴、本地退避抖动与首屏静态兜底开关](./14-client-retry-backoff-degradation.md)
