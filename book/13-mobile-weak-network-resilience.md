# EDGE-13｜端侧与移动韧性｜移动端弱网与网络切换韧性：蜂窝/Wi-Fi 黑洞、QUIC 连接迁移、Happy Eyeballs 与断点续传

> **一句话**：全球边缘 POP 把服务端到运营商骨干的延迟压到了 15 毫秒以内，但手机用户走出电梯、穿过地铁隧道或连上机场认证 Wi-Fi 时，最后一公里的网络切换黑洞与深 FIFO 排队随时可以把端到端耗时拖回 15 秒；守住移动端体验的工程手段，是用 QUIC 连接迁移叠加 OS 路径回调终结 TCP RTO 死等，用 RFC 8305 Happy Eyeballs 与 DPLPMTUD 跨过 IPv6/UDP/MTU 静默黑洞，用 Brotli 瘦身与上行优先级隔离化解弱网 Bufferbloat，并用 tus/HTTP 断点续传把高断线率大文件上传的流量放大压回线性区间。
>
> 🎯 **这篇文档解决什么问题**：定量拆解移动 App 在真实弱网、双栈切换与大文件上传中最易导致“明明信号满格却一直转圈”的五类最后一公里陷阱：1）走出家门或电梯从衰减 Wi-Fi 切到 5G 时，旧 TCP 连接绑定死原四元组，被动等待 4 轮指数退避 RTO（`1+2+4+8 s`）叠加重新握手会让界面卡死 `15.15 s`；接入操作系统路径回调主动废除旧连接池可压至 `1.15 s`，而启用 RFC 9000 §9 QUIC 连接迁移（切换预签发未用 Connection ID 并复用原 TLS 1.3 密钥与流状态）仅需 `240 ms`（提速 `63.12×`）；2）运营商或家庭路由器出现 IPv6 静默黑洞（SYN 无回包亦无 ICMP 报错）时，纯串行双栈回退耗时长达 `7,040–7,400 ms`，而 RFC 8305 Happy Eyeballs v2 在 `250 ms` 延迟后并发拉起 IPv4，把建连压稳在 `290–650 ms`（快 `11.38×–24.28×`）；3）弱网上传 `100 MiB` 视频或诊断包，按每 `10 MiB` 段 `30%` 断线率的离散马尔可夫上界模型核算，无续传整包重试的单次成功率仅 `2.82%`、期望总消耗高达 `1,146.71 MiB`（`11.47×` 放大），改用 tus/HTTP `Upload-Offset` 断点续传仅需 `142.86 MiB`（`1.43×`，立省 `87.54%` 流量）；4）后台并发上传打满 `1–2 Mbps` 弱网上行时，路由器 `512 KiB` 深 FIFO 队列（Bufferbloat）会把同机前台支付 API 的排队延迟拖至 `4,194.3 ms` / `2,097.2 ms`（RFC 8290 §5.2.2 FQ-CoDel 稳守 `5–12 ms`）；5）在 `500 kbps` / `200 ms` RTT 地铁弱网下载 `200 KB` 首页 JSON，未压缩总耗时 `3,600.0 ms`，经字段裁剪 + Protobuf + RFC 7932 Brotli 瘦身至 `20 KB` 后总耗时仅 `720.0 ms`（提速 `5.0×`）。
>
> 使用方式：第 1 章拆解蜂窝/Wi-Fi 假在线黑洞的 TCP 四元组根因，对比被动 RTO 等待、OS 路径监听废旧池（Apple `NWPathMonitor` / Android `NetworkCallback`）与 RFC 9000 QUIC 连接迁移及 MPTCP 的恢复耗时与边界；第 2 章解析 IPv6 黑洞与 UDP 443 封锁下的 RFC 8305 Happy Eyeballs v2、Happy Eyeballs v3 + RFC 9460 HTTPS/SVCB 竞速，以及 RFC 8899 DPLPMTUD（`1,200 B` 基底）与 RFC 8952 Captive Portal 假在线识别；第 3 章用精确离散概率模型推导弱网大文件上传的整包重试灾难，拆解 tus 1.0.0 与 IETF HTTP 可恢复上传草案的 `Upload-Offset` 协议设计；第 4 章量化弱网上行 Bufferbloat（RFC 8290 FQ-CoDel）与窄带载荷压缩（RFC 7932 Brotli + 字段裁剪）的端侧收益；第 5 章给出纯标准库 Python Happy Eyeballs v2 异步竞速实现、tus 1.0.0 断点续传客户端状态机，以及一起地铁通勤切网叠加后台上传 Bufferbloat 拖垮前台下单的示意推演；值班与发版弱网回归直接翻至第 6 章 12 项 Runbook 清单。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **切网黑洞的 99% 耗时花在被动等死 TCP 超时，QUIC 连接迁移与 OS 路径回调可将断流压降 13–63 倍**：TCP 连接刚性绑定 `(源 IP, 源端口, 目的 IP, 目的端口)` 四元组，手机从 Wi-Fi 切入 5G 后旧四元组静默失效，按 RFC 9293 指数退避等待 `1+2+4+8 = 15 s` 叠加 DNS 与 3-RTT 重连高达 `15.15 s` [[7]](https://datatracker.ietf.org/doc/html/rfc9293)。按 `calc/13.py` 算例 1 核算，通过 Apple `Network.framework` (`NWPathMonitor`) [[16]](https://developer.apple.com/documentation/network) 与 Android `ConnectivityManager` (`NetworkCallback`) [[18]](https://developer.android.com/develop/connectivity/network-ops/reading-network-state) 感知切网并立即废弃旧连接池可压至 `1.15 s`（`13.17×` 提速）；进一步启用 RFC 9000 §9 QUIC 连接迁移（脱离四元组改用 Connection ID，经 `PATH_CHALLENGE`/`PATH_RESPONSE` 路径验证且遵守验证前 `3×` 反放大限制）仅需 `240 ms`（`63.12×` 提速），但前提是边缘四层负载均衡支持基于 QUIC CID 的一致性路由 [[1]](https://datatracker.ietf.org/doc/html/rfc9000) [[19]](https://developer.android.com/develop/connectivity/cronet) [[20]](https://github.com/facebook/mvfst) [[21]](https://github.com/google/quiche)。
- **IPv6 黑洞、MTU 碎片丢包与 Captive Portal 是移动建连三大静默杀手，需用竞速与基底探测兜底**：RFC 8305（Happy Eyeballs v2）规定 DNS `Resolution Delay = 50 ms` 与 `Connection Attempt Delay = 250 ms` [[3]](https://datatracker.ietf.org/doc/html/rfc8305)；算例 2 表明面对 IPv6 静默黑洞，纯串行等待 `7 s` SYN 超时导致总建连耗时 `7,040–7,400 ms`，而 Happy Eyeballs v2 将其压稳在 `290–650 ms`（快 `11.38×–24.28×`），并正经由 Happy Eyeballs v3 与 RFC 9460 DNS `HTTPS`/`SVCB` 记录扩展至 HTTP/3 与 HTTP/2 竞速 [[4]](https://datatracker.ietf.org/doc/html/draft-ietf-happy-happyeyeballs-v3) [[5]](https://datatracker.ietf.org/doc/html/rfc9460)。同时，蜂窝/VPN 隧道应遵守 RFC 8899 DPLPMTUD `1,200 B` 安全基底（与 QUIC 最小 UDP 载荷一致）避开 PMTUD 黑洞 [[1]](https://datatracker.ietf.org/doc/html/rfc9000) [[9]](https://datatracker.ietf.org/doc/html/rfc8899)，并在连接前识别 RFC 8952 Captive Portal 避免把酒店认证页劫持误报成后端证书故障 [[10]](https://datatracker.ietf.org/doc/html/rfc8952)。
- **高断线率弱网下整包上传成本呈几何级发散，断点续传可省去近九成流量**：用精确离散分段模型（算例 3）核算 `100 MiB` 文件按 `10 MiB` 分段在每段 `5% / 10% / 20% / 30%` 断线率下的期望总传输量：无续传整包重传在 `20%` 断线率时消耗 `415.66 MiB`（`4.16×`）、`30%` 时发散至 `1,146.71 MiB`（`11.47×`，单次成功率跌至 `2.82%`）；采用 tus 1.0.x [[14]](https://tus.io/protocols/resumable-upload) 或 IETF HTTP 可恢复上传草案 [[13]](https://datatracker.ietf.org/doc/html/draft-ietf-httpbis-resumable-upload) 的 `HEAD` 查询 `Upload-Offset` + `PATCH` 续传后，相同 `30%` 断线率仅耗 `142.86 MiB`（`1.43×`，立省 `87.54%` 流量）。
- **窄带弱网的体验瓶颈不只在网络本身，还在于 App 后台自造的 Bufferbloat 与臃肿载荷**：算例 4 显示当后台大包上传打满 `1–2 Mbps` 上行时，路由器 `512 KiB` 深 FIFO 队列可制造 `4,194.3 ms` / `2,097.2 ms` 的排队延迟（Bufferbloat），远超 RFC 8290 §5.2.2 FQ-CoDel 考虑单 MTU 串行化后的 `5–12 ms` 目标 [[11]](https://datatracker.ietf.org/doc/html/rfc8290) [[12]](https://www.bufferbloat.net/projects/bloat/wiki/Introduction/)；算例 5 显示在 `500 kbps` / `200 ms` RTT 弱网下载 `200 KB` 首页 JSON，未压缩耗时 `3,600.0 ms`，经 RFC 7932 Brotli [[15]](https://datatracker.ietf.org/doc/html/rfc7932) 与字段裁剪 + Protobuf 瘦身至 `20 KB` 后压至 `720.0 ms`（快 `5.0×`）。因此移动端须实施“前台交易高优、后台上传限速让路、载荷默认 Brotli 瘦身”三位一体治理。

本篇在全书四个核心维度上的落点如下：在路由与收敛维度上，打通 DNS `HTTPS`/`SVCB` 记录、Happy Eyeballs v2/v3 双栈与协议竞速以及 Anycast QUIC CID 一致性路由的最后一公里闭环；在命中与护源维度上，剖析大包无续传重试与盲目切网重连给边缘接入层带来的无效流量放大，用 `Upload-Offset` 分块续传与载荷瘦身削平端侧噪声；在端网与体验维度上，系统化解蜂窝/Wi-Fi 假在线黑洞、MTU 隧道黑洞、Captive Portal 劫持与弱网上行 Bufferbloat 四大移动杀手；在经济与韧性维度上，用 5 个精确数学模型与 12 条弱网损伤回归 Runbook 把移动端的网络不可靠性收敛在端侧可自愈的边界内。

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

## 第 1 章 · 蜂窝与 Wi-Fi 切换黑洞：TCP 四元组枷锁与 QUIC 连接迁移

打开任何大型移动 App 的端侧网络监控大盘，都会看到一条反直觉的曲线：边缘 POP 服务端监测到的 HTTP/2 P99 耗时只有 `60 ms`，但手机端真实上报的请求 P99 却高挂在 `6–15 s`，而且高度集中在早上 8 点出门进电梯、午休走出写字楼、傍晚下地铁进站这三个时段。

这种“服务端一切绿灯、客户端大面积超时”的幽灵现象，绝大多数源于移动设备最日常的动作——网络接口切换（Network Handover）与衰减 Wi-Fi 假在线黑洞。当用户拎着手机离开公司或家庭路由器覆盖区时，Wi-Fi 信号强度（RSSI）跌至 `-85 dBm` 以下，此时操作系统尚未彻底断开 Wi-Fi 关联（手机状态栏依然挂着一格 Wi-Fi 图标），但无线空口丢包率已经飙近 100%。即便几秒钟后操作系统（例如 Apple Connectivity Assist / Wi-Fi Assist [[17]](https://support.apple.com/en-us/127686)）决定将流量切换到 5G/LTE 蜂窝网，App 里正在进行中的 TCP 长连接也已经彻底报废。

### 1.1 TCP 四元组绑定与算例 1：15.15 秒黑洞是如何拼出来的

RFC 9293 定义的 TCP 协议以 `(源 IP, 源端口, 目的 IP, 目的端口)` 唯一标识一条连接 [[7]](https://datatracker.ietf.org/doc/html/rfc9293)。手机从 Wi-Fi（例如局域网 NAT 地址 `192.168.1.42`）切换到 5G 蜂窝网（例如运营商 CGNAT 地址 `100.64.88.19`）的瞬间，源 IP 与源端口全部改变——原 TCP 连接在物理上已成孤儿。

更糟糕的是，因为旧 Wi-Fi 路由器在空口静默丢包，既没有给手机回发 TCP `RST`，也没有发回 ICMP 不可达消息。运行在旧 socket 上的 HTTP/2 客户端浑然不觉，只能老老实实执行 TCP 指数退避（按 RFC 9293 §3.8.1 引用的 RFC 6298 §2.4 标准初始/最小 RTO `1.0 s` 计，Linux 内核 `TCP_RTO_MIN` 实为 `200 ms` 但 4–5 轮退避仍迅速跨过十秒）：第 1 次等 `1 s`、第 2 次等 `2 s`、第 3 次等 `4 s`、第 4 次等 `8 s`……如果上层应用没有主动介入，短短 4 轮重试就已经白白耗去 `15.0 s`，直到应用超时熔断后才在新 5G 网卡上重新走一遍 DNS、TCP 三次握手、TLS 1.3 握手和 HTTP 请求。

用 `calc/13.py` 的 `model1_network_switch_recovery` 量化设定 `5G 新路径 RTT = 40 ms`、`DNS = 30 ms` 时，三种端侧传输栈从切网发生到首包恢复的真实耗时（注：算例中 TCP+OS 回调按应用层防抖并等待默认路由切稳后废旧池设 `1,000 ms`，QUIC 按内置路径探测与预签发 CID 主动迁移设 `200 ms`，两者差值既包含 `800 ms` 切换决策保守度，也包含 `110 ms` DNS + 2-RTT 握手节省）：

| 端侧传输栈与切换策略 | 死链等待 / 切网感知耗时 | 重建 / 验证往返开销 | 端到端总恢复耗时 | 相对被动 TCP 提速 |
|---|---:|---:|---:|---:|
| 传统 TCP/H2（被动等 4 轮 RTO `1+2+4+8 s`） | 15,000.0 ms | 150.0 ms（DNS+3 RTT） | 15,150.0 ms（15.15 s） | 1.00× |
| TCP/H2 + OS 路径回调主动废旧池重建 | 1,000.0 ms | 150.0 ms（DNS+3 RTT） | 1,150.0 ms（1.15 s） | 13.17× |
| QUIC/H3 连接迁移（切新 CID 复用密钥 + 1-RTT 验证） | 200.0 ms | 40.0 ms（1-RTT 验证） | 240.0 ms（0.24 s） | 63.12× |

![Wi-Fi 切 5G 黑洞下，QUIC 连接迁移 240 ms 恢复，较被动 TCP 快 63 倍](assets/13-mobile-weak-network-resilience/fig-02.svg)

图 2 揭示了一个关键事实：传统 TCP 切网断流的 15.15 秒里，99.0% 的时间（15,000 ms）根本不是花在建新连接上，而是花在“不知道旧连接已经死了”的盲目等待上。哪怕退一步暂时不迁 HTTP/3，仅仅是在客户端接入操作系统原生路径回调，切网后 `1 秒` 内果断废弃旧 TCP 连接池并在新接口重建，就能立刻拿到 `13.17×` 的恢复提速；而叠加 QUIC 连接迁移后，端到端恢复更是压进人眼几乎无感的 `240 ms`（提速 `63.12×`）。

### 1.2 RFC 9000 §9 QUIC 连接迁移机理与边缘 L4 路由前置条件

RFC 9000 第 9 节（Connection Migration）从协议设计之初就为移动互联网解开了四元组枷锁 [[1]](https://datatracker.ietf.org/doc/html/rfc9000)：QUIC 不再以源 IP 与源端口标识连接，而是用显式封装在报文头中的 Connection ID（CID） 标识会话。当终端从 Wi-Fi 切换至 5G 时，完整的迁移闭环分四步进行（支持该特性的工业级开源传输栈包括 Google `quiche` / Android `Cronet` [[19]](https://developer.android.com/develop/connectivity/cronet) [[21]](https://github.com/google/quiche) 与 Meta `mvfst` [[20]](https://github.com/facebook/mvfst)）：

1. **客户端切换预签发未用 CID 从新网卡发包**：为了防止第三方网络嗅探者把用户家里 Wi-Fi IP 和 5G 蜂窝 IP 关联成同一人，RFC 9000 §9.5 强制规定客户端从不同本地地址发包时禁止复用同一 Connection ID（MUST NOT reuse），而是切换至服务端此前通过 `NEW_CONNECTION_ID` 帧预先签发的一个未使用 CID，同时保留原 TLS 1.3 加密上下文与 HTTP/3 流状态继续发包（参见 [EDGE-04](./04-edge-tls-quic-http3.md)）；
2. **边缘 L4 负载均衡按 CID 路由回原后端实例**：这是落地 QUIC 连接迁移时最容易漏掉的服务端前置条件。传统四层负载均衡（如早期 ECMP 或基于五元组哈希的 LVS/Maglev）在看到客户端源 IP 从 Wi-Fi 变成 5G 后，会把新报文哈希到集群里的另一台完全不知道该会话密钥的边缘代理机器上，导致迁移当场失败、触发 Stateless Reset 退回完整重建。因此边缘四层网关应解析 QUIC 固定位置的 CID 路由比特位（将后端节点 ID 编码进服务端签发的每个 CID 中），把同一连接不同源 IP 与新 CID 的包精准送回原终结实例；
3. **服务端发起 `PATH_CHALLENGE` 验证并严守 `3×` 反放大**：收到来自未知新源地址的报文后，服务端不能贸然把海量下行视频流立刻灌向新 IP（否则攻击者可伪造受害者 IP 借迁移发动流量放大攻击）。RFC 9000 规定，在完成新路径可达性验证前，服务端发往未验证地址的总字节数不得超过从该地址收到字节数的 `3 倍`（Anti-Amplification Limit），同时立即回发携带 8 字节随机令牌的 `PATH_CHALLENGE` 帧（按 RFC 9000 §8.2.1，包含 `PATH_CHALLENGE` 或 `PATH_RESPONSE` 的探测数据报还需填充至至少 `1,200 bytes` 以同步验证新路径 MTU）[[1]](https://datatracker.ietf.org/doc/html/rfc9000)；
4. **客户端原路回传 `PATH_RESPONSE` 完成迁移**：客户端在新路径上将原随机令牌封装进 `PATH_RESPONSE` 帧回传，服务端确认双向可达后解除 `3×` 限制，重置拥塞控制器以适应新 5G 链路带宽，上层所有未完成的 HTTP/3 请求与流媒体下载无缝续跑。

![RFC 9000 §9 QUIC 连接迁移：脱离四元组绑定，用 PATH_CHALLENGE 守住 3× 反放大](assets/13-mobile-weak-network-resilience/fig-03.svg)

### 1.3 三类切网与多径机制选型对照（QUIC 迁移 vs MPTCP vs OS 路径监听）

现实移动网络环境极为复杂：大约仍有 3%–8% 的企业防火墙、校园网或老旧运营商 NAT 网关会对 `UDP 443` 限速甚至彻底封锁。因此没有任何单一协议可以包打天下，端侧网络栈需要清楚三类主流机制的适用边界并形成多层兜底：

![三类移动端切网与多径方案的内核依赖、中间盒穿越与工程边界对照](assets/13-mobile-weak-network-resilience/fig-04.svg)

- **首选主路径：QUIC 连接迁移（HTTP/3 [[2]](https://datatracker.ietf.org/doc/html/rfc9114)）**：完全运行在用户态，无需等待老旧操作系统内核升级，接入 Android `Cronet` [[19]](https://developer.android.com/develop/connectivity/cronet) 或 iOS `URLSession` / `Network.framework` [[16]](https://developer.apple.com/documentation/network) 即可全平台落地；在 UDP 畅通的绝大多数移动网络里提供亚秒级无缝切换。
- **特定高价值交互补充：Multipath TCP（RFC 8684 [[6]](https://datatracker.ietf.org/doc/html/rfc8684)）**：允许单条 TCP 连接在内核态同时维护 Wi-Fi 与蜂窝两条子流（Subflows），Apple 在 iOS 的 Siri、Apple Music 等自有基础设施中大规模应用了 MPTCP。但它的缺点在于两端内核与中间防火墙均需放行 MPTCP TCP Option，通用公网边缘部署门槛高，通常不作为普通业务的首选通用方案。
- **全平台必备底层兜底：OS 路径回调 + 主动废除死连接池**：无论是否启用 HTTP/3，当 UDP 被封锁退回 TCP/HTTP2 时，iOS 应通过 `Network.framework` 的 `NWPathMonitor` [[16]](https://developer.apple.com/documentation/network)（监听 `path.status`、接口类型变化及 `isExpensive`）、Android 应通过 `ConnectivityManager.registerDefaultNetworkCallback` (`NetworkCallback`) [[18]](https://developer.android.com/develop/connectivity/network-ops/reading-network-state)（严禁继续依赖已废弃且易漏报的隐式广播）实时捕捉网络切换事件——一旦默认网卡变更或原路径失效，立刻关闭旧 TCP 连接池中的所有闲置与挂起 socket，并仅对幂等请求（`GET`/`HEAD` 或带幂等键的写请求，见 [EDGE-14](./14-client-retry-backoff-degradation.md)）在新路径快速重建重发，彻底消灭 15 秒 RTO 死等；此外，若希望在 TCP 路径上进一步省去 1-RTT 握手，可评估 RFC 7413 TCP Fast Open（TFO）[[8]](https://datatracker.ietf.org/doc/html/rfc7413)，但受中间盒丢弃带数据 SYN 与 NAT 兼容性限制，现网收益通常弱于直接迁向 QUIC 0-RTT/连接迁移。

---

## 第 2 章 · 建连三大静默杀手：IPv6 黑洞、MTU 碎片丢包与 Captive Portal

就算手机老老实实待在原地没有切换网络，移动端在发起首次建连时依然频繁撞上三类“静默黑洞”：数据包发出去石沉大海、既没有 `RST` 也没有报错，导致客户端白等十几秒。

### 2.1 算例 2：RFC 8305 Happy Eyeballs v2 如何跨过 IPv6 黑洞（以及向 v3 演进）

随着全球移动运营商全面推行双栈（Dual-Stack）与 IPv6-Only + NAT64，许多家庭光猫或企业路由器错误地向终端通告了不可达的 IPv6 前缀。此时 DNS 解析同时返回了 `AAAA`（IPv6）和 `A`（IPv4）记录。如果客户端严格按照 RFC 6724 优先级先串行尝试 `AAAA` 地址，面对一个丢弃所有 IPv6 SYN 包的静默黑洞，客户端要干等 3 轮 SYN 指数退避（`1 + 2 + 4 = 7.0 s`，在部分默认配置更保守的系统上可达 `21 s`）才会灰头土脸地回退到正常的 IPv4 地址。

IETF 在 RFC 8305（Happy Eyeballs Version 2）中用两项极其克制的竞速定时器彻底根治了这个问题 [[3]](https://datatracker.ietf.org/doc/html/rfc8305)：
1. **DNS `Resolution Delay = 50 ms`**：客户端并发查询 `AAAA` 与 `A` 记录；若 `A` 记录先回来，客户端仅额外等待 `50 ms` 给 `AAAA` 一个机会，超时即不再苦等，直接用 `A` 记录建连（同时保留地址族交错排序，如 `[v6_1, v4_1, v6_2, v4_2]`）；
2. **建连 `Connection Attempt Delay = 250 ms`**：客户端首先向首选地址（IPv6）发起异步非阻塞建连；如果 `250 ms` 内仍未完成握手，不必取消 IPv6，直接并发向下一个备选地址族（IPv4）发起第二条连接尝试。哪条连接先握手成功就采用哪条，并立刻关闭取消另一条，避免浪费服务端资源与造成地址族无序冲击。

用 `calc/13.py` 的 `model2_happy_eyeballs_ipv6_blackhole` 对比在 IPv6 静默黑洞下（纯串行等待 `7,000 ms` SYN 超时）与 RFC 8305 Happy Eyeballs v2（`250 ms` 延迟并发）完成 TCP + TLS 1.3（2-RTT）的总耗时：

| 正常 IPv4 链路 RTT | 纯串行回退总耗时（ms） | Happy Eyeballs v2 总耗时（ms） | 建连提速倍率 |
|---:|---:|---:|---:|
| 20 ms | 7,040.0 ms | 290.0 ms | 24.28× |
| 50 ms | 7,100.0 ms | 350.0 ms | 20.29× |
| 100 ms | 7,200.0 ms | 450.0 ms | 16.00× |
| 200 ms | 7,400.0 ms | 650.0 ms | 11.38× |

![IPv6 静默黑洞下，RFC 8305 Happy Eyeballs 把建连耗时压在 290–650 ms](assets/13-mobile-weak-network-resilience/fig-05.svg)

图 5 直观说明，仅凭一个 `250 ms` 的并发错峰定时器，就能把 IPv6 黑洞带来的 `7+ 秒` 灾难性卡顿削减 `11.38×–24.28×`。而在 HTTP/3 普及的今天，IETF 正通过 Happy Eyeballs v3（`draft-ietf-happy-happyeyeballs-v3`） [[4]](https://datatracker.ietf.org/doc/html/draft-ietf-happy-happyeyeballs-v3) 结合 RFC 9460 DNS `HTTPS`/`SVCB` 记录 [[5]](https://datatracker.ietf.org/doc/html/rfc9460) 将同一套竞速思想推广到传输层协议——客户端在首次解析域名时直接从 `HTTPS` 记录拿到 `alpn="h3,h2"` 与 IP 提示，并发错峰竞速 `QUIC/HTTP3` 与 `TCP/HTTP2`：UDP 443 畅通时秒用 0/1-RTT HTTP/3，UDP 被企业防火墙静默丢弃时 200–300 ms 内无感回落 HTTP/2，且短时记忆失败结果避免每次请求都重复撞墙。

### 2.2 蜂窝与 VPN 隧道里的 PMTUD 黑洞与 RFC 8899 `1,200 B` 安全基底

第二种静默黑洞藏在数据包长度里。标准以太网的 MTU 是 `1,500 B`，但移动蜂窝网络普遍叠加了 GTP-U 隧道封装、IPv6 40 字节基础头、PPPoE 或企业 IPsec/WireGuard VPN，导致实际端到端路径 MTU 往往跌至 `1,360–1,420 B` 甚至 `1,280 B`。

传统路径 MTU 发现（PMTUD）依赖沿途路由器在丢弃超长包时回发 ICMP `Fragmentation Needed`（IPv4）或 `Packet Too Big`（IPv6）。可现实中无数安全策略粗暴地全局禁用了 ICMP，导致客户端发出的 `1,452 B` 大包在半路被静默吞噬——表现出来的症状极其诡异：小报文（如 `ping` 和 TLS ClientHello）全部畅通，一旦服务端回传大证书链或客户端发送大 JSON/图片包就彻底卡死超时。

RFC 8899（DPLPMTUD，数据报传输层路径 MTU 发现）[[9]](https://datatracker.ietf.org/doc/html/rfc8899) 与 RFC 9000 [[1]](https://datatracker.ietf.org/doc/html/rfc9000) 给出了不依赖 ICMP 的根治方案：
- 将安全基底载荷上限 `BASE_PLPMTU` 锁定在 `1,200 bytes`（这也是 RFC 9000 规定 QUIC Initial 包强制填充的下限，保证低于 IPv6 最小 MTU `1,280 B` 扣减 IP/UDP 头后的安全空间）；
- 握手与业务数据始终优先以 `1,200 B` 安全包稳定通行，同时在后台异步发送少量探测包逐步向上试探 `1,350 B`、`1,400 B`；若探测包石沉大海（无 ACK），仅放弃提升而不影响业务流；若已提升的路径突发隧道切换引发大包连续丢失，立刻触发黑洞检测回退至 `1,200 B` 基底；
- 对仍走 TCP 的业务路径，边缘网关应同时开启 TCP MSS Clamping（将 IPv4/IPv6 SYN 包里的 MSS 钳制在安全值如 `1,360` / `1,220`）并在服务端启用内核 `tcp_mtu_probing`。

### 2.3 RFC 8952 Captive Portal 假在线识别：别把酒店登录页当成服务端故障

第三类“满格 Wi-Fi 却彻底断网”发生在机场、高铁站、酒店和咖啡馆的强制门户（Captive Portal）Wi-Fi。手机刚刚连上 Wi-Fi 时，DHCP 已成功分配局域网私有 IP，Wi-Fi 图标满格，但未经浏览器网页认证前，路由器会劫持所有外网 HTTP 流量重定向到登录页，并直接丢弃或用自签名证书拦截 HTTPS 443 流量。

如果移动 App 单纯检查“本地网卡是否连上 Wi-Fi”就开始狂刷业务 API，不仅会触发海量 `SSLHandshakeException` / 证书校验失败告警（干扰正常安全监控与端侧 RUM，见 [EDGE-17](./17-global-rum-synthetic-observability.md)），还可能把劫持返回的 HTML 错误页误当 JSON 解析导致端侧崩溃。遵循 RFC 8952（Captive Portal Architecture）[[10]](https://datatracker.ietf.org/doc/html/rfc8952) 与现代移动 OS 能力：
- 依赖操作系统级网络验证标志（Android 直接读取 `NetworkCapabilities.NET_CAPABILITY_VALIDATED` 且无 `NET_CAPABILITY_CAPTIVE_PORTAL` [[18]](https://developer.android.com/develop/connectivity/network-ops/reading-network-state)；iOS `NWPath` 本身不直接暴露 `isCaptivePortal` 布尔属性，通常结合 `NWPath.status == .satisfied`、RFC 8952 DHCP/RA 门户 API 响应及业务轻量明文探针或 TLS 握手特征联合识别 [[16]](https://developer.apple.com/documentation/network)）；
- 当检测到处于未验证 Captive Portal 状态时，前端主动暂停后台同步与重连风暴，向用户清晰展示“当前 Wi-Fi 需要网页认证”的轻量横幅而非生硬的“服务器异常”，并引导用户一键跳转认证或切换蜂窝网络。

---

## 第 3 章 · 弱网大文件断点续传：从几何级重传浪费到 tus / HTTP `Upload-Offset`

下载大文件靠 RFC 9110 `Range` 与边缘 Slice 缓存（见 [EDGE-12](./12-streaming-media-edge-delivery.md)），而移动端上传大文件（用户拍摄的 100 MiB 短视频、高清照片组、端侧崩溃日志包、车载传感器回传）面临比下载恶劣数倍的环境：移动蜂窝上行带宽往往只有下行的 1/5 到 1/10，发射功率受限且进电梯、穿隧道随时断流。

### 3.1 算例 3：精确离散模型揭示整包上传的指数级流量黑洞

许多团队在早期图省事，直接用一个普通 `POST /upload` 表单把 `100 MiB` 文件一股脑往上传，失败就让客户端重头再来。让我们用 `calc/13.py` 的 `model3_resumable_upload_expected_traffic` 从严格概率论算清这笔代价。

将 `100 MiB` 文件划分为 $`N = 10`$ 个 `10 MiB` 连续传输段，假设弱网环境下每传输 `10 MiB` 发生一次连接中断的独立概率为 $`p`$（单段顺利传完的概率为 $`q = 1 - p`$；为简化解析上界，建模按断线前耗尽当前 10 MiB 段计，若按段内均匀随机时刻断线则期望重传量会相应折减半段）：
- **整包无续传（任一段断线即丢弃已传字节从 0 重传）**：单次尝试一次性成功传完 10 段的概率是 $`q^{10}`$；单次尝试在失败或成功前平均消耗的段数为 $`\sum_{k=1}^{10} q^{k-1} = \frac{1 - q^{10}}{p}`$；因成功平均需要 $`1 / q^{10}`$ 次独立尝试，故最终成功上传 `100 MiB` 的精确期望总消耗段数为：

$$
E_{\mathrm{whole}} = \frac{1 - q^{N}}{p \cdot q^{N}}
$$

- **分段断点续传（每传完 `10 MiB` 持久化服务端 `Upload-Offset`，断线后仅重传失败段）**：每段独立服从几何分布，平均只需 $`1 / q`$ 次即可成功，因此精确期望总消耗段数仅为：

$$
E_{\mathrm{resumable}} = \frac{N}{q}
$$

将每 `10 MiB` 断线率 $`p \in \{5\%, 10\%, 20\%, 30\%\}`$ 代入 `calc/13.py`，得到如下触目惊心的对照表：

| 每 10 MiB 断线率 $`p`$ | 整包单次成功率 $`q^{10}`$ | 整包重传期望流量（MiB） | 整包放大倍率 | 断点续传期望流量（MiB） | 续传放大倍率 | 断点续传节省流量 |
|---:|---:|---:|---:|---:|---:|---:|
| 5% | 59.87% | 134.04 MiB | 1.34× | 105.26 MiB | 1.05× | 21.47% |
| 10% | 34.87% | 186.80 MiB | 1.87× | 111.11 MiB | 1.11× | 40.52% |
| 20% | 10.74% | 415.66 MiB | 4.16× | 125.00 MiB | 1.25× | 69.93% |
| 30% | 2.82% | 1,146.71 MiB | 11.47× | 142.86 MiB | 1.43× | 87.54% |

![断线率 30% 时 100 MiB 整包重试耗 1,146.7 MiB，续传仅 142.9 MiB](assets/13-mobile-weak-network-resilience/fig-06.svg)

图 6 的数学结论非常冷酷：当网络质量恶化到每传 10 MiB 有 30% 概率抖动断线（在高铁、地铁或老旧电梯楼道极其常见），整包上传一次性成功的概率暴跌至仅 `2.82%`，用户手机平均要硬烧掉 `1.12 GiB`（`1,146.71 MiB`，`11.47×`） 流量和电量才能把一个 100 MiB 文件传上去——实际体验里，用户早在第 3 次卡在 85% 失败时就已经关掉 App 流失了。改用断点续传后，总流量稳稳压在 `142.86 MiB`（`1.43×`），立省 `87.54%` 带宽，而且如果把续传块粒度进一步细化到 `2–4 MiB`，单块断线率更低，期望放大倍率将进一步收敛至 `1.1×` 以内。

### 3.2 工业标准协议：tus 1.0.x 与 IETF HTTP 可恢复上传草案

与其各业务线自己发明五花八门且漏洞百出的私有分片接口，边缘上传网关应优先对接成熟事实标准 tus 1.0.0 [[14]](https://tus.io/protocols/resumable-upload) 或跟进标准化中的 IETF `draft-ietf-httpbis-resumable-upload` [[13]](https://datatracker.ietf.org/doc/html/draft-ietf-httpbis-resumable-upload)。两者在“服务端持久化偏移 + `HEAD` 查询 `Upload-Offset` + `PATCH` 续传”理念上高度一致，但在协议细节上存在明显区别：tus 1.0.0 以 `Tus-Resumable: 1.0.0` 版本头、`POST` 创建会话、`application/offset+octet-stream` 续传并由 `409 Conflict` 标示偏移冲突；而 IETF HTTPBIS 草案取消了 `Tus-Resumable`，改用 `Upload-Complete` 布尔头、`104 Upload Resumption Supported` 信息响应与 `application/partial-upload` 媒体类型。以下以现网生态最成熟的 tus 1.0.0 四步闭环为例拆解：

1. **创建可恢复会话（`POST`）**：客户端先携带 `Upload-Length: 104857600`、`Tus-Resumable: 1.0.0` 及可选元数据向上传入口发起 `POST`，服务端分配唯一不可猜测的上传资源 URI（如 `Location: /uploads/24e533e02ec3...`）并返回 `201 Created`；
2. **分块流式追加（`PATCH`）**：客户端按弱网自适应块大小（典型 `1–4 MiB`）向该 URI 发送 `PATCH`，请求头携带 `Upload-Offset: <当前偏移>`、`Content-Type: application/offset+octet-stream` 与 `Tus-Resumable: 1.0.0`（可选 `Upload-Checksum` 校验单块完整性；按 tus checksum 扩展规范 `sha1` 为必选算法，`sha256` 需先经 `OPTIONS` 响应头 `Tus-Checksum-Algorithm` 确认服务端支持）。服务端落盘后返回 `204 No Content` 与更新后的 `Upload-Offset`；
3. **断线无歧义恢复（`HEAD`）**：一旦地铁进隧道断流、甚至 App 被系统杀后台重启，客户端绝不盲猜自己传到了哪，而是先向持久化在本地 SQLite 的上传 URI 发出轻量 `HEAD` 请求；服务端返回真实已落盘的 `Upload-Offset: 73400320`（并附 `Cache-Control: no-store` 防止任何中间代理缓存旧偏移）；客户端直接 `seek(73400320)` 从断点无缝续传；
4. **乐观锁防乱序覆盖（`409 Conflict`）**：若因切网重试导致客户端携带了过期的 `Upload-Offset`，服务端严格比对偏移并返回 `409 Conflict`，迫使客户端重新 `HEAD` 同步真实位点，彻底杜绝字节错位或数据静默覆盖。

---

## 第 4 章 · 弱网上行 Bufferbloat 治理与窄带载荷极致瘦身

即便解决了切网黑洞、双栈黑洞和大文件续传，移动弱网下还有两类经常让服务端 SRE 百思不得其解的延迟杀手：同一台手机自己造出的上行缓冲膨胀（Bufferbloat），以及在 500 kbps 窄带上裸传几百 KB 冗余 JSON。

### 4.1 算例 4：512 KiB 深 FIFO 缓冲膨胀如何把前台支付拖垮至 4 秒

Bufferbloat（缓冲膨胀 [[12]](https://www.bufferbloat.net/projects/bloat/wiki/Introduction/)）指家用 Wi-Fi 路由器、光猫或蜂窝基站为了追求跑分吞吐，在出口队列配置了极其深厚的无管理 FIFO 缓冲区（常见 `512 KiB` 至 `2 MiB`）。只要没有大流量上传，这些深缓冲区平时空着、看起来风平浪静；可一旦手机上某个后台线程开始上传高清图片、崩溃 Dump 或全量行为埋点，TCP 拥塞控制（如 Cubic）就会把上行链路与路由器 FIFO 队列彻底塞满，直到队列溢出丢包才降速。

排在这堆大上传包后面的，恰恰是用户此刻在前台点击的“下单支付”或“发送消息”小包。用 `calc/13.py` 的 `model4_bufferbloat_vs_fq_codel` 计算当 `512 KiB`（`4,194,304 bits`）深 FIFO 队列被后台上传塞满时，对比部署了 RFC 8290 FQ-CoDel 的排队延迟落差（严格遵循 RFC 8290 §5.2.2：FQ-CoDel 默认 `target = 5.0 ms`，但在低速链路上应不低于单个 `1,500 B` MTU 的串行化耗时——即 `1 Mbps` 取 `12.0 ms`、`2 Mbps` 取 `6.0 ms`、`>= 5 Mbps` 保持 `5.0 ms`）[[11]](https://datatracker.ietf.org/doc/html/rfc8290)：

| 弱网上行可用带宽 | 512 KiB 深 FIFO 排队延迟（ms） | RFC 8290 FQ-CoDel 有效目标（ms） | 排队延迟劣化倍数 |
|---:|---:|---:|---:|
| 1.0 Mbps | 4,194.3 ms（4.19 s） | 12.0 ms | 349.5× |
| 2.0 Mbps | 2,097.2 ms（2.10 s） | 6.0 ms | 349.5× |
| 5.0 Mbps | 838.9 ms | 5.0 ms | 167.8× |
| 10.0 Mbps | 419.4 ms | 5.0 ms | 83.9× |
| 20.0 Mbps | 209.7 ms | 5.0 ms | 41.9× |

![弱网上行满载时 512 KiB FIFO 队列积压达 4,194 ms，FQ-CoDel 稳在 5–12 ms](assets/13-mobile-weak-network-resilience/fig-07.svg)

图 7 给移动客户端架构师敲响了警钟：你无法强迫全世界几亿用户去升级家里老旧光猫的路由器固件打开 FQ-CoDel，但你完全可以管住自己 App 的后台上行行为。只要你的 App 在 `1–2 Mbps` 弱网上行里放任日志/视频上传全速发包，你就在亲手把自家前台核心交易接口的 RTT 拖进 `2.1–4.2 秒` 的泥潭。端侧必须落地的两条硬规矩是：
- **前后台请求队列严格优先级分离**：前台用户交互 API 永远享有最高调度优先级；一旦有前台活跃交易请求在飞，客户端网络层主动暂停或将后台埋点/图片/预取上传限速（例如压低至当前估算上行带宽的 `30%` 以下或推迟到 Wi-Fi 空闲态）；
- **服务端与端侧协同启用延迟感知拥塞控制**：在边缘与端侧 QUIC 栈优先采用 BBR 等基于带宽和最小 RTT 探测而非“塞满缓冲直到丢包”的拥塞控制算法（见 [EDGE-04](./04-edge-tls-quic-http3.md)），从发送端抑制把中转 FIFO 队列打满的冲动。

### 4.2 算例 5：500 kbps 地铁弱网下，载荷瘦身与 Brotli 压缩带来 5 倍端到端提速

在高速宽带下，延迟的矛盾主要集中在握手 RTT；但当用户跌入 `500 kbps`（`0.5 Mbps`）且 `RTT = 200 ms` 的地铁车厢或偏远乡村基站，带宽传输本身立刻取代 RTT 成为绝对瓶颈。此时前端工程师往首页聚合接口里顺手多塞了 50 个未用字段、长 URL 埋点参数和冗余嵌套 JSON，就会带来毁灭性的白屏体验。

用 `calc/13.py` 的 `model5_weak_network_payload_compression` 核算在 `500 kbps` 带宽、`200 ms` RTT（此处以已缓存 DNS 下的 1-RTT 建连 + 1-RTT HTTP 请求响应 = `2-RTT / 400 ms` 计，与算例 1 完整冷启 TCP+TLS1.3+HTTP 3-RTT 口径区分）下，下载一份 `200.0 KB`（`200,000 B`）原始首页 JSON 的四种演进方案：

| 载荷传输与压缩方案 | 线上传输体积（KB） | 纯网络传输耗时（ms） | 含 2-RTT 握手总耗时（ms） | 相对未压缩提速 |
|---|---:|---:|---:|---:|
| 未压缩原始 JSON（1.0×） | 200.00 KB | 3,200.0 ms | 3,600.0 ms | 1.00× |
| gzip 压缩（3.5×） | 57.14 KB | 914.3 ms | 1,314.3 ms | 2.74× |
| Brotli RFC 7932（4.5×） | 44.44 KB | 711.1 ms | 1,111.1 ms | 3.24× |
| 字段裁剪 + Protobuf + Brotli（10.0×） | 20.00 KB | 320.0 ms | 720.0 ms | 5.00× |

![500 kbps 弱网下载 200 KB JSON，裁剪与压缩把总耗时从 3.6 s 压至 0.72 s](assets/13-mobile-weak-network-resilience/fig-08.svg)

图 8 说明了弱网性能优化的杠杆顺序：在 `500 kbps` 窄带上，辛辛苦苦把 TLS 省掉 1 个 RTT 只快了 `200 ms`，而开启边缘动态 Brotli（RFC 7932 [[15]](https://datatracker.ietf.org/doc/html/rfc7932)，动态接口推荐压缩等级 4–5 兼顾边缘 CPU 与压缩率，静态资源构建期预压等级 11） 并配合端侧按需字段裁剪与紧凑二进制序列化（Protobuf），能把传输耗时从 `3,200 ms` 砍到 `320 ms`，端到端总耗时从 `3.60 s` 直降至 `0.72 s`（`5.0×` 提速）。对于移动端图片与列表缩略图，还应在检测到蜂窝弱网时自动降级分辨率与切换 WebP/AVIF 编码，绝不把桌面端 4K 原图硬塞给地铁里的手机。

---

## 第 5 章 · 端侧竞速与断点续传代码实现及复合弱网推演

### 5.1 实现 1：遵循 RFC 8305 的纯标准库 Python `asyncio` Happy Eyeballs v2 竞速建连器

下面的纯标准库 Python 实现（要求 Python `>= 3.11`，因使用 `asyncio.timeout`）完整落地了 RFC 8305 的核心逻辑：① 并发查询 `AAAA` 与 `A` 记录——若 `A` 先返则多等 `50 ms` `Resolution Delay` 给 `AAAA` 机会，若 `AAAA` 先返也给予 `50 ms` 等待 `A`（若 `AAAA` 为空则等 `A` 完结），绝不误杀 IPv4 备选并正确 `await` 被取消的 DNS 任务；② 按 IPv6 / IPv4 交替排布候选地址；③ 按 `250 ms` 错峰拉起后续连接，且当前一候选立刻失败（如 `ECONNREFUSED`）时无需干等 `250 ms` 立即拉起下一个；④ 一旦任意一条连接胜出立即通过 `asyncio.wait(..., FIRST_COMPLETED)` 立刻返回并取消剩余所有在途黑洞任务，不死等挂起的 IPv6 任务也不泄漏 FD。注：若上层建立 TLS 连接（如 443 端口），向 `asyncio.open_connection(host=ip, ..., ssl=ssl_ctx, server_hostname=host)` 传原始 IP 时必须显式传入原始域名 `server_hostname=host` 以发送正确 SNI 并校验服务器证书。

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

以下脚本完整实现了 tus 1.0.0 客户端的稳态容错闭环：① `POST` 创建上传会话（生产移动端落盘至本地 SQLite 跨进程保活）；② 分块 `PATCH` 携带 `Upload-Offset`、`Tus-Resumable: 1.0.0` 与单块校验头（默认使用 tus checksum 必选的 `sha1`，若经 `OPTIONS` 确认支持 `sha256` 可切换）；③ 统一按 `consecutive_failures` 计数并执行真实指数退避（杜绝重置计数导致的死循环），`HEAD` 查询偏移同样置于 `try/except` 保护之下；④ 清晰区分可恢复状态（网络断线、`409 Conflict`、`460 Checksum Mismatch`、`429`/`5xx`）与不可恢复终止状态（`404`/`410` 会话过期、`412` 版本不兼容）。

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

### 5.3 【示意】算例推演：早高峰通勤切网、后台日志 Bufferbloat 与整包上传的三重连环拖死

把本章算例 1、3、4、5 串成一个在内容社交与电商 App 中真实高发的复合弱网排障推演（本节为基于前文模型构造的示意算例，不指向特定真实机构）：

- **08:15（走出写字楼电梯，15 秒 Wi-Fi 黑洞）**：用户刷完短视频准备下单，走出大门时手机仍挂着一格衰减 Wi-Fi。该版本 App 尚未开启 Cronet QUIC 连接迁移，也没有在 `NWPathMonitor`/`NetworkCallback` 切网回调里主动废除旧 TCP 连接池。点击“去支付”后，请求落在已静默失联的旧 HTTP/2 socket 上，按算例 1 硬生生卡在 `1+2+4+8 = 15 s` 的 TCP RTO 死等里。
- **08:16（切入拥挤 4G，后台日志打爆上行引发 Bufferbloat）**：15 秒后手机切回 4G，恰好 App 的诊断 SDK 检测到“刚恢复联网”，瞬间拉起一条 `100 MiB` 无续传日志与用户草稿视频整包上传，把当前仅 `1.5 Mbps` 的地铁口弱网上行与基站深 FIFO 队列彻底塞满。按算例 4，深 FIFO 队列把同机前台再次点击的支付 API 排队延迟拖到 `2.5 s+`；同时每次经过信号盲区断流，`100 MiB` 整包上传都从 0 重传（按算例 3 放大数倍），进一步持续占据上行管道。
- **08:17（臃肿首页 JSON 雪上加霜）**：支付超时返回首页，客户端重刷一份 `200 KB` 未裁剪的首页聚合 JSON（且误漏 `Accept-Encoding: br`），在剩余不足 `500 kbps` 的有效带宽下又白白转了 `3.6 s` 圈（算例 5），用户彻底退出 App，而服务端监控面板上 2xx 成功率依然显示 `99.98%`。
- **端网协同根治**：团队分四步闭环修复——① 接入 Cronet / `URLSession` HTTP/3 并联合边缘 L4 开启 QUIC CID 一致性路由，同时在 TCP 回落分支绑定 OS 路径回调主动废旧池（切网恢复从 `15.15 s` 降至 `0.24–1.15 s`）；② 端侧网络调度器将诊断日志与后台上传硬锁定为最低优先级，前台有交易请求在飞时自动让路限速；③ 大于 `5 MiB` 的所有端侧上传强制迁移至 tus `2 MiB` 断点续传；④ 首页聚合接口裁剪 60% 冗余字段并全量开启边缘 Brotli 压缩，地铁弱网首屏 P95 骤降 70% 以上。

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
- [ ] **#12 在端侧 RUM 埋点按网络切换、IP 族、协议与错误阶段分维度监控长尾**：确认客户端埋点独立上报 `dns_ms`、`tcp_or_quic_connect_ms`、`tls_ms`、`ttfb_ms`、`protocol(h2/h3)`、`ip_family(v4/v6)` 及 `handover_occurred` 标记，使值班人员一眼区分“边缘慢”还是“端侧切网黑洞/IPv6 黑洞”。

---

## 本章小结

移动端弱网与网络切换治理的核心认知转变，是承认“最后一公里天生不可靠”，并把容错逻辑前移到端侧传输栈与边缘接入层的协同设计里。全章五个精确模型勾勒出完整的最后一公里韧性拼图：面对 Wi-Fi 切 5G 的假在线黑洞，99% 的卡顿来自被动等待 TCP 指数退避 RTO，接入 OS 路径回调主动废旧池能把恢复从 `15.15 s` 压至 `1.15 s`，而配合边缘 CID 路由落地 RFC 9000 QUIC 连接迁移更可压缩至 `240 ms`（`63.12×` 提速）；面对双栈与中间盒静默黑洞，RFC 8305 Happy Eyeballs v2（及整合 `HTTPS`/`SVCB` 记录的 v3）以 `250 ms` 错峰竞速把 IPv6 黑洞建连压降 `11–24×`，RFC 8899 `1,200 B` 基底与 RFC 8952 门户识别堵死了 MTU 丢包与假在线证书误报；面对弱网大文件上传，精确马尔可夫模型证明 `30%` 段断线率下整包重试会烧掉 `11.47×`（`1,146.7 MiB`）流量，而 tus / HTTP `Upload-Offset` 断点续传稳守 `1.43×` 立省 `87.5%`；面对窄带延迟，隔离后台上传杜绝 `512 KiB` FIFO 带来的 `2–4 s` Bufferbloat 并以 Brotli + 字段裁剪把 `500 kbps` 首屏耗时压缩 `5×`。解决了单次请求的弱网连通性之后，下一章 [EDGE-14](./14-client-retry-backoff-degradation.md) 将聚焦更大规模的群体失效风险：当百万台在线手机同时遭遇边缘抖动时，如何靠全抖动退避、客户端重试预算与首屏静态兜底开关阻止客户端把一次小抖动放大成彻底击穿源站的重试风暴。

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
