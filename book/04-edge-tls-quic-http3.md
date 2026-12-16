# EDGE-04｜全球接入与路由｜边缘 TLS 卸载与 QUIC/HTTP/3：会话票据轮换、0-RTT 重放护栏与弱网传输退化

> **一句话**：把 TLS 1.3 和 HTTP/3 推到离用户最近的边缘 POP 可以省掉整整 1–2 个跨洲 RTT，但真正决定线上是提速还是退化的，是证书链能否守住 QUIC 3,600 B 防放大上限、跨 POP 会话票据密钥能否每小时零落盘同步、0-RTT 能否用 `Early-Data` 与 `425 Too Early` 守住非幂等边界，以及 UDP 被拦截时 150 ms 协议竞速能否接住尾延迟。
>
> 🎯 **这篇文档解决什么问题**：拆解边缘加密卸载与 QUIC 落地时最常见的四类反直觉故障：1）全站升级了 QUIC/HTTP/3，跨洲首包却没有提速反而退化成 2-RTT——排查才发现冗余的 RSA-4096 证书链撑爆了 RFC 9000 的 3,600 B 防放大上限；2）边缘集群灰度重启后，没有新增任何流量，CPU 却从 61% 直接冲过 168% 打满——根因是 Session Ticket 加密密钥（STEK）跨节点轮换失步导致会话复用率归零；3）全局打开 TLS 1.3 / QUIC 0-RTT 后，电商下单与扣款接口在弱网环境下偶发双倍扣费——因为未隔离 0-RTT 重放攻击面；4）开启 HTTP/3 后整体均值微降，但办公网络与特定移动网段的 P95 建连延迟从 125 ms 跳到 2,185 ms——因为防火墙静默丢弃 UDP 443 而客户端缺少并行协议竞速。
>
> 使用方式：第 1 章拆解边缘 TLS 1.3 与 QUIC 1-RTT/0-RTT 的 TTFB 算术与证书链 3× 防放大红线；第 2 章讲跨 POP Session Ticket 密钥轮换失步的 CPU 风暴与 2025 年 OCSP 退场后的吊销新基线；第 3 章剖析 0-RTT 重放攻击面、`Early-Data` 与 `425 Too Early` 协同防线；第 4 章定量对比随机丢包下的 HTTP/2 队头阻塞与 HTTP/3 多流恢复，以及 UDP 拦截下的协议竞速回退；第 5 章复盘 Let's Encrypt 2020 CAA 批量吊销与 2025 年 OCSP 关停等公开事件及两起边缘退化示意场景；值班排障可直接翻到第 6 章 Runbook。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **边缘卸载叠加 QUIC 把跨洲冷启动 TTFB 削掉一半以上**：按客户端发起建连到收到首字节（含 `5 ms` 边缘处理、不含 DNS）核算，在 `200 ms` 跨洲链路下，TLS 1.2 全量握手（4 RTT）需 `805.0 ms`、TLS 1.3 全量（3 RTT）需 `605.0 ms`、QUIC 1-RTT（2 RTT）降至 `405.0 ms`（立省 `200.0 ms`）、QUIC 0-RTT 复用（1 RTT）进一步压至 `205.0 ms`（较 TLS 1.3 省 `400.0 ms`，见算例 1）[[1]](https://datatracker.ietf.org/doc/html/rfc8446) [[4]](https://datatracker.ietf.org/doc/html/rfc9001)。
- **ECDSA P-256 兼顾 12 倍签名吞吐与 QUIC 3,600 B 防放大上限**：RFC 9000 §8.1 规定服务端在验证客户端地址前发送字节数不得超过收到字节数的 3 倍 [[3]](https://datatracker.ietf.org/doc/html/rfc9000)；按客户端最小 `1,200 B` Initial 包计算，首飞硬上限仅 `3,600 B`。ECDSA P-256 紧凑链首飞约 `2,450 B`（单核约 `28,571.4 次/s`，较 RSA-2048 约 `2,381.0 次/s` 快 `12.0×`）；而 RSA-4096 或冗余长链首飞达 `4,650 B`，直接撞破 `3,600 B` 上限被迫多付 `+1 RTT` 地址验证惩罚（见算例 2）[[17]](https://blog.cloudflare.com/ecdsa-the-digital-signature-algorithm-of-a-better-internet/)。
- **跨 POP 票据密钥失步会在零流量增长下打满边缘 CPU**：在 `120,000 CPS` 建连、32 核边缘集群示意配置下，票据密钥同步时（复用率 `70%`）仅消耗 `19.56` 核（CPU 利用率 `61.1%`）；只要半数节点轮换失步令复用率跌至 `35%`，全量握手从 `36,000 CPS` 增至 `78,000 CPS`，需 `36.78` 核（`114.9%` 过载）；若密钥彻底清空（复用率 `0%`），全量握手冲到 `120,000 CPS`，需 `54.00` 核（`168.8%` 严重过载，见算例 3）[[14]](https://blog.cloudflare.com/tls-session-resumption-full-speed-and-secure/) [[20]](https://nginx.org/en/docs/http/ngx_http_ssl_module.html)。
- **OCSP 时代已在 2025 年终结，边缘吊销治理转向 CRL 与短周期证书**：Let's Encrypt 于 2025 年 1 月 30 日起停止对未曾签发过该扩展的账户签发 OCSP Must-Staple，5 月 7 日停含 OCSP URL 并拒绝全部 Must-Staple 申请，8 月 6 日正式关闭 OCSP Responder 全面转向 CRLs [[10]](https://letsencrypt.org/2024/12/05/ending-ocsp) [[11]](https://letsencrypt.org/2025/08/06/ocsp-service-has-reached-end-of-life)，同步推出 6 天短周期证书压缩吊销风险窗 [[12]](https://letsencrypt.org/2025/01/16/6-day-and-ip-certs)。边缘代理若继续硬绑定 Must-Staple 会在续签或吊销验证期触发硬失败。
- **HTTP/3 的收益在高丢包弱网显现，但无竞速的 UDP 拦截会拖垮 P95**：8 条并行流（每流 12 包、RTT `80 ms`）在 `0.5%` 极低丢包下 HTTP/3（`191.6 ms`）与 HTTP/2（`188.8 ms`）近乎打平，但丢包升至 `2.0%` 与 `5.0%` 时，HTTP/3 消除 TCP 队头阻塞把页面耗时压低 `11.6%` 与 `32.3%`（`303.5 ms` vs `448.0 ms`，见算例 4）[[5]](https://datatracker.ietf.org/doc/html/rfc9114) [[22]](https://doi.org/10.1145/3098822.3098842)；同时只要 `5%` 网络静默拦截 UDP 443，无竞速的 2 秒串行超时回退就会把全网 P95 建连拖到 `2,185.0 ms`，引入 `150 ms` 并行协议竞速才能压回 `335.0 ms`（见算例 5）。

本篇在全书四个核心维度上的落点如下：在路由与收敛维度上，衔接 EDGE-01/02/03 解释 HTTPS DNS 记录（RFC 9460）如何把协议发现前移到 DNS 解析期；在命中与护源维度上，剖析边缘到源站长连接池与 mTLS 复用如何避免每次未命中都重付跨洲加密握手；在端网与体验维度上，量化 TLS 1.3、QUIC 1-RTT/0-RTT、队头阻塞消除与 UDP 防火墙竞速回退对弱网首字节与页面加载的真实影响；在经济与韧性维度上，核算 ECDSA 签名算力密度、票据失步 CPU 风暴、0-RTT 重放护栏与 OCSP 退场后的证书运维防线。

![边缘 TLS 与 QUIC 卸载需贯通证书、票据、0-RTT 与回退四层](assets/04-edge-tls-quic-http3/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 边缘卸载与 QUIC 省多少延迟、为何会退化为 2-RTT | TLS 1.3/QUIC 握手往返、ECDSA 算力、RFC 9000 3× 防放大 | `curl --http3-only`、`openssl s_client` |
| 第 2 章 | 为何集群重启后 CPU 飙满、OCSP 关闭后怎么防白屏 | 内存每小时 STEK 同步、Keyless SSL、CRL 与 6 天短证书 | `nginx -T`、TLS 复用率监控 |
| 第 3 章 | 开启 0-RTT 后如何杜绝重复下单与重放攻击 | 幂等无参 GET 白名单、`Early-Data: 1`、`425 Too Early` | RFC 8470、NGINX `ssl_early_data` |
| 第 4 章 | 弱网 HTTP/3 提速多少、企业网拦 UDP 如何兜底 | 多流独立恢复、HTTPS DNS RR、`Alt-Svc`、150 ms 协议竞速 | `dig HTTPS`、`qlog`、RUM 协议分布 |
| 第 5 章 | 真实证书吊销与边缘加密退化故障长什么样 | Let's Encrypt CAA 300 万吊销、OCSP 退场与两起示意场景 | 官方事件公告、抓包时间线 |
| 第 6 章 | 值班排查 TLS 握手慢、HTTP/3 跌零或 425 暴增怎么查 | 12 项量化检查清单、票据同步核验与安全降级动作 | `openssl`、`curl`、`dig`、`ss` |

---

## 第 1 章 · 边缘 TLS 卸载与 QUIC 1-RTT/0-RTT 算术

把 TLS 终止节点从中心源站前移到距用户 10–30 ms 的边缘 POP，本质上是把加密握手所需的多轮网络往返（RTT）从跨洲骨干网（80–200 ms）缩短到本地接入网（10–20 ms），同时让边缘节点与源站之间复用持久长连接池，把源站侧的新建握手频率降低两个数量级。

### 1.1 算例 1：TLS 1.2、TLS 1.3 与 QUIC 1-RTT/0-RTT 的 TTFB 拆解

从客户端发出第一个建连包（TCP SYN 或 QUIC Initial）到收到第一个 HTTP 响应字节，忽略 DNS 查询并设边缘代理内部处理耗时 $`t_{\mathrm{edge}} = 5.0\text{ ms}`$，四种协议栈的冷启动首字节时间（TTFB）受物理往返轮次硬性约束 [[1]](https://datatracker.ietf.org/doc/html/rfc8446) [[4]](https://datatracker.ietf.org/doc/html/rfc9001)：

- **TCP + TLS 1.2 全量握手（4 RTT）**：1 RTT 完成 TCP 三次握手，2 RTT 完成 TLS 1.2 密钥协商与 Finished，1 RTT 完成 HTTP 请求发出与响应首字节回传，合计 $`4.0 \cdot \mathrm{RTT} + t_{\mathrm{edge}}`$。
- **TCP + TLS 1.3 全量握手（3 RTT）**：TLS 1.3 把密钥交换扩展（`key_share`）合并进 `ClientHello`，压缩为 1 RTT 加密握手，合计 $`3.0 \cdot \mathrm{RTT} + t_{\mathrm{edge}}`$ [[1]](https://datatracker.ietf.org/doc/html/rfc8446)。
- **QUIC + HTTP/3 1-RTT（2 RTT）**：RFC 9001 将 TLS 1.3 握手消息直接封装进 QUIC CRYPTO 帧，传输层与加密层在同一个 1 RTT 内并行建连，再加 1 RTT HTTP/3 请求响应，合计 $`2.0 \cdot \mathrm{RTT} + t_{\mathrm{edge}}`$ [[4]](https://datatracker.ietf.org/doc/html/rfc9001)。
- **QUIC + HTTP/3 0-RTT 复用（1 RTT）**：客户端携带先前会话的 PSK 票据，在第一个 UDP 航班中同时发送加密的 Early Data HTTP 请求，合计仅需 $`1.0 \cdot \mathrm{RTT} + t_{\mathrm{edge}}`$ [[1]](https://datatracker.ietf.org/doc/html/rfc8446) [[3]](https://datatracker.ietf.org/doc/html/rfc9000)。

按 `calc/04.py` 算例 1 计算三种典型 RTT 档位下的精确 TTFB：

| 链路场景 (RTT) | TLS 1.2 全量 (4 RTT) | TLS 1.3 全量 (3 RTT) | QUIC 1-RTT (2 RTT) | QUIC 0-RTT (1 RTT) | QUIC 1-RTT 较 TLS 1.3 节省 | QUIC 0-RTT 较 TLS 1.3 节省 |
|---|---:|---:|---:|---:|---:|---:|
| 同城近网 (`20 ms`) | 85.0 ms | 65.0 ms | 45.0 ms | 25.0 ms | 20.0 ms | 40.0 ms |
| 跨区骨干 (`80 ms`) | 325.0 ms | 245.0 ms | 165.0 ms | 85.0 ms | 80.0 ms | 160.0 ms |
| 跨洲弱网 (`200 ms`) | 805.0 ms | 605.0 ms | 405.0 ms | 205.0 ms | 200.0 ms | 400.0 ms |

![200 ms 跨洲链路下 QUIC 把冷启动 TTFB 压至 405 与 205 ms](assets/04-edge-tls-quic-http3/fig-02.svg)

图 2 揭示了一个重要分层：在边缘 POP 覆盖完善的同城近网（`20 ms`），TLS 1.3 与 QUIC 1-RTT 的绝对差距只有 `20.0 ms`；而在南美、非洲、东南亚偏远地区或移动弱网（`80–200 ms`），QUIC 1-RTT 单靠省下 TCP 握手就能削减 `80.0–200.0 ms`，0-RTT 再省 `80.0–200.0 ms`。反过来看，如果边缘 POP 自身不维持到中心源站的长连接池（Origin Keep-Alive），每次回源未命中都重新在跨洲回源链路上做一次 3 RTT 的 TCP + TLS 1.3 握手，前端省下来的 1–2 个 RTT 会被回源侧加倍吐回去。

### 1.2 算例 2：ECDSA 签名算力与 QUIC 3× 防放大限额

全量 TLS 握手最耗费边缘 CPU 的步骤是服务端用证书私钥对握手摘要做非对称签名（CertificateVerify）。Cloudflare 早在生产验证中指出，椭圆曲线算法 ECDSA 在提供同等或更高密码强度的前提下，签名速度与并发扩展性远优于传统 RSA [[17]](https://blog.cloudflare.com/ecdsa-the-digital-signature-algorithm-of-a-better-internet/)。

进入 QUIC 时代后，证书体积的权重骤然上升。由于 UDP 没有 TCP 三次握手确认源地址，攻击者可能伪造受害者源 IP 向边缘发送小包以触发大响应流量反射。为此，RFC 9000 §8.1 强制规定了3 倍防放大上限（Anti-Amplification Limit）：在客户端源地址尚未验证前，服务端发送给该地址的数据总字节数不得超过服务端从该地址收到字节数的 3 倍 [[3]](https://datatracker.ietf.org/doc/html/rfc9000)。客户端首个 QUIC Initial 报文规定最小填充到 `1,200 B`，这意味着服务端首轮握手包（`ServerHello + EncryptedExtensions + Certificate 链 + CertificateVerify + Finished + QUIC 帧头`）的硬性预算天花板恰好是：

$$
B_{\mathrm{server,flight1}} \le 3 \times 1{,}200\text{ B} = 3{,}600\text{ B}
$$

一旦证书链过长（例如使用 RSA-4096、错误把根证书也打包进证书链、包含过多 SAN 域名或附带庞大的 SCT/OCSP 扩展），服务端首飞就会超过 `3,600 B`，QUIC 协议栈被迫停发剩余证书碎片、等待客户端返回一个确认包完成地址验证后再继续发送，1-RTT 握手当场退化为 2-RTT，白白抵消了 QUIC 相对 TLS 1.3 的全部建连优势。按 `calc/04.py` 算例 2 的示意基准对比三类证书配置：

| 证书算法与链形态 | 单核签名耗时（示意） | 单核握手速率 | 服务端首飞字节 | 相对 `3,600 B` 防放大上限 | 额外 RTT 惩罚 |
|---|---:|---:|---:|---|---:|
| ECDSA P-256 紧凑链 | 35.0 us | 28,571.4 /s | 2,450 B | 充裕（余 1,150 B） | 0 RTT |
| RSA-2048 标准链 | 420.0 us | 2,381.0 /s | 3,350 B | 擦边（仅余 250 B） | 0 RTT |
| RSA-4096 或冗余长链 | 2,500.0 us | 400.0 /s | 4,650 B | 越界（超 +1,050 B） | +1 RTT 退化 |

![ECDSA P-256 签名快 12 倍且避免撞破 QUIC 3,600 B 防放大上限](assets/04-edge-tls-quic-http3/fig-03.svg)

工程配置上的最佳实践是采用双证书栈（Dual Cert）：优先下发 ECDSA P-256 证书（单核吞吐是 RSA-2048 的 `12.0×`，且首飞 `2,450 B` 为 SCT 扩展留足 1 KiB 以上安全余量），仅对不支持椭圆曲线的极老旧客户端回退 RSA-2048；同时绝不把自签名根证书塞进服务端下发的 `fullchain.pem`，并开启 TLS Certificate Compression（RFC 8879）进一步压缩证书链体积。

---

## 第 2 章 · 会话票据密钥轮换、Keyless SSL 与 OCSP 退场

边缘集群每天承接数十亿次短连接重建，靠两个支点稳住性能与安全边界：一是靠跨节点同步的会话票据把绝大多数建连压进对称加密复用路径；二是靠可自动化的证书吊销与续期体系避免单点 CA 故障把全站锁死。

### 2.1 算例 3：Session Ticket 密钥（STEK）轮换失步引发的 CPU 风暴

TLS 1.3 使用无状态的会话票据（Session Ticket，RFC 8446 §4.6.1，硬性规定客户端缓存票据不得超过 `604,800 s` 即 7 天）实现连接恢复 [[1]](https://datatracker.ietf.org/doc/html/rfc8446)。边缘代理用共享的会话票据加密密钥（Session Ticket Encryption Key，简称 STEK）把会话状态加密后交给客户端保存；下次客户端无论经 Anycast/ECMP 落到同一 POP 内的哪台服务器，只要该服务器持有同一把 STEK，就能以极低开销对称解密恢复会话。

但 STEK 面临一对尖锐矛盾：
- 如果为了省事长期不换密钥（或把密钥硬编码进镜像/配置文件），一旦某台边缘主机内存泄露，攻击者就能解密使用该密钥加密票据的历史复用会话（在 TLS 1.2 涵盖全部票据复用流量，在 TLS 1.3 涵盖 0-RTT Early Data 与非 DHE 的 `psk_ke` 复用流量），破坏对应连接的前向保密（Perfect Forward Secrecy）。
- 反过来，如果像 NGINX 默认行为那样在每个进程启动时随机在内存生成一把本地密钥（且不配置共享 `ssl_session_ticket_key`），或轮换脚本在推送新密钥时没有保留前 N 个周期的解密旧密钥，跨服务器复用的客户端就会全部解密失败、强制回落为全量非对称握手。

Cloudflare 在公开工程实践中给出了行业标杆方案：在控制面运行纯内存密钥生成器，每小时生成一把带时间戳的新票据密钥且绝不落盘，通过加密通道同步分发到全球所有边缘 NGINX 节点；节点用最新一把加密新签发票据，同时在内存中保留最近若干小时的旧密钥用于解密历史票据，既守住小时级前向保密窗口，又保住跨机房高复用率 [[14]](https://blog.cloudflare.com/tls-session-resumption-full-speed-and-secure/)。NGINX 官方文档明确了 `ssl_session_ticket_key` 密钥文件格式：`80` 字节随机数据对应 AES256（1.11.8 起支持），`48` 字节对应 AES128，多行声明时首行用于加密新票据、其余行用于解密旧票据；`ssl_session_timeout` 默认为 `5m` [[20]](https://nginx.org/en/docs/http/ngx_http_ssl_module.html)。

按 `calc/04.py` 算例 3 量化一次轮换失步的破坏力：设某边缘集群稳态建连 `120,000 CPS`、配置 `32` 个 TLS 处理核，全量握手平均消耗 `0.45 ms` 单核 CPU（示意 RSA 混合流量）、票据复用仅消耗 `0.04 ms` 单核 CPU：

| 票据同步状态 | 复用率 | 全量握手速率 (CPS) | 所需 TLS CPU 核数 | 32 核集群利用率 | 线上状态 |
|---|---:|---:|---:|---:|---|
| 跨节点同步（正常轮换） | 70.0% | 36,000.0 | 19.56 核 | 61.1% | 充裕稳态 |
| 半数节点失步（灰度/网络分区） | 35.0% | 78,000.0 | 36.78 核 | 114.9% | 越线排队、建连超时 |
| 密钥清空或本地随机（全失效） | 0.0% | 120,000.0 | 54.00 核 | 168.8% | CPU 打满雪崩 |

![票据密钥失步把 32 核边缘集群 CPU 负载从 61.1% 推至 168.8%](assets/04-edge-tls-quic-http3/fig-04.svg)

图 4 解释了为什么「边缘集群重启/扩缩容后流量没涨却直接被打挂」在生产中屡见不鲜：只要新扩容的半数节点没有拉到同一组 STEK 密钥环，复用率腰斩至 `35.0%` 就足以把 32 核集群直接推上 `114.9%` 过载；密钥环一旦误清空，CPU 需求立刻翻倍多到 `54.00` 核（`168.8%`）。

对于合规要求私钥绝不能离开自有数据中心的金融/政企客户，边缘 CDN 还提供 Keyless SSL 模式：边缘 POP 仅在全量握手需要私钥签名那一步，通过独立加密长连接把几十字节的握手摘要回传给客户机房的密钥服务器完成签名 [[19]](https://blog.cloudflare.com/keyless-ssl-the-nitty-gritty-technical-details/)。这种架构下，STEK 会话复用率更是生命线——一旦票据失步触发全量握手暴增，不仅打满边缘 CPU，更会把远端客户机房的 Keyless 签名服务器和跨洲 RTT 通道同时打穿。

### 2.2 2025 年 OCSP 正式退场与短周期证书新基线

过去十年，边缘 TLS 运维最头疼的可用性隐患之一是 OCSP（RFC 6960）与 OCSP Must-Staple（RFC 7633） [[8]](https://datatracker.ietf.org/doc/html/rfc6960) [[9]](https://datatracker.ietf.org/doc/html/rfc7633)。传统浏览器直连 CA 的 OCSP Responder 查吊销既泄露用户访问隐私，又在 CA 响应器抖动时阻塞建连；于是业界推广边缘代理提前替客户端抓取并装订 OCSP 响应（OCSP Stapling），甚至在证书扩展中写死 Must-Staple 强制「没装订就硬拒绝」[[18]](https://blog.cloudflare.com/high-reliability-ocsp-stapling/)。然而一旦 CA 的 OCSP 响应器故障或边缘代理装订缓存过期未能及时刷新，开启了 Must-Staple 的站点就会对所有用户直接抛出不可绕过的 TLS 硬错误。

2025 年，全球最大的免费自动化 CA Let's Encrypt 完成了具有里程碑意义的架构转向：
- 2024 年 12 月 5 日宣布全面终结 OCSP 支持并给出三步退场时间表：2025 年 1 月 30 日起禁止未曾签发过该扩展的账户申请 Must-Staple；2025 年 5 月 7 日起从签发证书中移除 OCSP URL 并拒绝所有 Must-Staple 请求；2025 年 8 月 6 日正式关闭 OCSP 服务，全面转向 CRLs（证书吊销列表） 配合浏览器内置聚合吊销清单（如 Chrome CRLSets、Firefox CRLite）[[10]](https://letsencrypt.org/2024/12/05/ending-ocsp) [[11]](https://letsencrypt.org/2025/08/06/ocsp-service-has-reached-end-of-life)。
- 2025 年 1 月 16 日同步宣布推出 6 天短周期证书（Short-lived Certificates）（对照常规 90 天证书），从源头上缩短私钥泄露后的暴露窗口，削弱对实时在线吊销查询的依赖 [[12]](https://letsencrypt.org/2025/01/16/6-day-and-ip-certs)。

对边缘 SRE 而言，这意味着两条即刻生效的基线迁移：一是彻底清查并停止在 ACME 客户端（Certbot/acme.sh/cert-manager）中申请 `OCSP Must-Staple` 扩展，同时在 NGINX/边缘代理核对 `ssl_stapling` 的降级逻辑不会因上游 CA 停服导致重载报错；二是把证书自动化续期提前窗口与多 CA 备选（例如主用 Let's Encrypt、备用 ZeroSSL/Google Trust Services）纳入常规巡检，做好平滑适配短周期证书的准备。

---

## 第 3 章 · 0-RTT 重放攻击面与 RFC 8470 工程护栏

在算例 1 中，QUIC 0-RTT 把 200 ms 跨洲链路的 TTFB 压到了 `205.0 ms`（仅 1 RTT）。但这省下来的 1 个 RTT 不是免费的——RFC 8446 §8 明确指出，0-RTT Early Data 在密码学上不具备防重放保证（No Anti-Replay Guarantee） [[1]](https://datatracker.ietf.org/doc/html/rfc8446)。

### 3.1 为什么 0-RTT 在全球 Anycast 边缘无法靠单一缓存根治重放

0-RTT 数据是客户端用上一次握手留下的 PSK 加密、在服务端尚未发回新随机数（`ServerHello.random`）前就抢先发出的首个报文。网络链路上的被动窃听者或中间路由器只需把这几个 UDP/TCP 数据包原样复制并重发一次，边缘节点就会把同一条 HTTP 请求再次解密并转发给后端源站。

RFC 8446 §8.1 与 §8.2 给出了两类服务端防重放手段：单次票据（Single-Use Tickets） 与 ClientHello 记录（ClientHello Recording / 反重放布隆过滤器） [[1]](https://datatracker.ietf.org/doc/html/rfc8446)。但在全球数百座 Anycast POP 的真实拓扑下，跨洲强同步每一次 `ClientHello` 记录受光速限制根本无法落地：攻击者只需把在法兰克福 POP 截获的 0-RTT 数据包，100 ms 后重放到伦敦或阿姆斯特丹 POP，单 POP 内存里的反重放过滤器就会完全失效。更隐蔽的是，哪怕没有恶意攻击者，移动网络弱网环境下的链路层重传或客户端自身激进重试也会天然制造合法的 0-RTT 重复报文。

### 3.2 三道边界防线：幂等过滤、`Early-Data` 与 `425 Too Early`

![0-RTT 重放风险需靠幂等白名单、Early-Data 头与 425 状态码联防](assets/04-edge-tls-quic-http3/fig-05.svg)

因此，生产级边缘架构从不指望靠传输层单方面根治 0-RTT 重放，而是按 RFC 8470 建立边缘代理与应用源站的协同防线 [[2]](https://datatracker.ietf.org/doc/html/rfc8470)：

- **第一道防线（边缘代理默认白名单）**：NGINX 默认将 `ssl_early_data` 设为 `off`（自 1.15.3 引入）[[20]](https://nginx.org/en/docs/http/ngx_http_ssl_module.html)；Cloudflare 同样不再默认全局开启 0-RTT，且在站点启用后仅对安全幂等的 `GET` 请求且不携带查询字符串（Query String）的场景放行 0-RTT，自动排除 `POST`/`PUT`/`DELETE` 以及带查询参数的动态请求，避免传统业务把状态变更偷偷塞进带参 `GET` URL 时被重放触发副作用 [[15]](https://blog.cloudflare.com/introducing-0-rtt/)。
- **第二道防线（`Early-Data: 1` 透传与 `425 Too Early` 拒收）**：RFC 8470 §5.1 定义了 `Early-Data: 1` 请求头，边缘代理在转发通过 0-RTT 收到的请求时必须向源站附带该标记；源站若判断该路径（例如兑换优惠券、一次性登录票据或带写副作用的查询接口）不能承受重放风险，按 RFC 8470 §5.2 返回 `HTTP 425 Too Early` [[2]](https://datatracker.ietf.org/doc/html/rfc8470)。兼容 RFC 8470 的浏览器与客户端收到 `425` 后，会自动等待完整 1-RTT 握手完毕再静默重发该请求，对用户无感知且零副作用。
- **第三道防线（单 POP 反重放窗口与业务幂等键）**：在单 POP 内存保留 10 秒级窗口过滤同站点重放作为纵深补充，核心写接口无论是否开启 0-RTT 仍坚持在业务层校验幂等键（Idempotency-Key，见 [SRE-Data 第 9 篇](https://zyaochen.github.io/sre-data/09-2pc-saga-outbox/)）。

下面是一段符合 RFC 8470 与 NGINX 最佳实践的边缘配置片段，展示如何在边缘层只允许无参 `GET`/`HEAD` 放行 0-RTT，对其他走 Early Data 的请求直接返回 `425 Too Early` 或显式透传 `Early-Data` 头交由上游裁决：

```nginx
ssl_early_data on;
ssl_session_ticket_key /run/tls/ticket_current.key;   # 80 B (AES256)
ssl_session_ticket_key /run/tls/ticket_prev_1h.key;
ssl_session_ticket_key /run/tls/ticket_prev_2h.key;

# 仅允许无查询参数的 GET/HEAD 直接放行 0-RTT；其余 Early Data 返回 425 迫使 1-RTT 重发
map "$ssl_early_data:$request_method:$args" $reject_early_data {
    default          0;
    "~^1:(GET|HEAD):$" 0;
    "~^1:"           1;
}

server {
    listen 443 ssl;
    listen 443 quic reuseport;
    http2 on;
    http3 on;
    add_header Alt-Svc 'h3=":443"; ma=86400' always;

    if ($reject_early_data) {
        return 425;
    }
    proxy_set_header Early-Data $ssl_early_data;
}
```

---

## 第 4 章 · 弱网丢包下的 HTTP/3 优势与 UDP 拦截回退陷阱

HTTP/3（RFC 9114）把 HTTP 语义从单一有序字节流（TCP）搬到了基于 UDP 的多路复用独立流协议 QUIC（RFC 9000）之上 [[3]](https://datatracker.ietf.org/doc/html/rfc9000) [[5]](https://datatracker.ietf.org/doc/html/rfc9114) [[16]](https://blog.cloudflare.com/http3-the-past-present-and-future/)。但在真实公网里，HTTP/3 并非在所有网络条件下都全面碾压 HTTP/2，理解它的收益拐点与回退坑，是做灰度决策的前提。

### 4.1 算例 4：随机丢包（0%–5%）下 HTTP/2 队头阻塞 vs HTTP/3 多流恢复

HTTP/2 虽然在应用层把多个资源多路复用进一条 TCP 连接，但内核 TCP 协议栈只认一个全局连续序列号空间：只要 8 条并行资源流中任意 1 条丢失了 1 个数据包，内核接收缓冲区就必须扣留后续已经到达的全部其他 7 条流的数据，直到该丢包完成重传，这就是传输层队头阻塞（Head-of-Line Blocking, HOL） [[16]](https://blog.cloudflare.com/http3-the-past-present-and-future/)。QUIC 为每条流维护独立序列空间，单流丢包只暂停该流自身交付，其余 7 条流照常解码渲染 [[5]](https://datatracker.ietf.org/doc/html/rfc9114)。

按 `calc/04.py` 算例 4 的解析模型（设首屏并行拉取 `8` 条关键资源流、每流 `12` 个数据包共 `96` 包，RTT `80 ms`，无丢包基准传输 `160.0 ms`；HTTP/2 全连接受总丢包数串行阻塞，HTTP/3 按二项分布精确求 8 条独立流中最慢那条流的期望重传轮数），对比 `0.0%` 到 `5.0%` 随机丢包下的页面完成耗时：

| 随机丢包率 $`p`$ | HTTP/2 页面耗时（单 TCP HOL） | HTTP/3 页面耗时（多流独立） | HTTP/3 相对 HTTP/2 提速 |
|---:|---:|---:|---:|
| 0.0% | 160.0 ms | 160.0 ms | 0.0% |
| 0.5% | 188.8 ms | 191.6 ms | -1.5%（近乎打平） |
| 1.0% | 217.6 ms | 213.5 ms | +1.9% |
| 2.0% | 275.2 ms | 243.2 ms | +11.6% |
| 5.0% | 448.0 ms | 303.5 ms | +32.3%（省 144.5 ms） |

![丢包升至 5% 时 HTTP/3 消除 TCP 队头阻塞把页面耗时压低 32.3%](assets/04-edge-tls-quic-http3/fig-06.svg)

图 6 的拐点与 Google 在 SIGCOMM 2017 公布的互联网规模 QUIC 实测高度呼应 [[22]](https://doi.org/10.1145/3098822.3098842)：在光纤宽带（丢包率 < 0.5%）下，QUIC 用户态加密与 UDP 发包税甚至可能让 HTTP/3 的微弱优势被抵消；真正拉开代差的是丢包率 2%–5% 的移动蜂窝、跨境弱网和电梯地铁边缘信号区——此处 HTTP/3 仅靠消除 HOL 就把页面完成耗时砍掉三成。同时在边缘服务端部署 NGINX 1.25.0+ `ngx_http_v3_module` [[21]](https://nginx.org/en/docs/http/ngx_http_v3_module.html) 或同类代理时，打开 `quic_gso`（UDP 分段卸载）与 `quic_bpf`（按 Connection ID 定向路由到对应工作进程）是把 UDP 用户态 CPU 税压到接近 TCP 水平的关键。

### 4.2 算例 5：UDP 443 被静默拦截时的发现机制与 150 ms 协议竞速

公网部署 HTTP/3 最大的现实障碍来自企业防火墙、校园网与部分移动运营商 NAT：它们对 TCP 443 放行，却对 UDP 443 静默丢包（Silent Drop） 或施加极低限速。此外，协议发现机制本身也会影响首连命中率：
- 仅依赖 `Alt-Svc` 响应头（RFC 7838） [[6]](https://datatracker.ietf.org/doc/html/rfc7838)（例如 `Alt-Svc: h3=":443"; ma=86400`）时，新访客第一次访问必须先走 TCP/HTTP/2 拿到响应头后，下一次请求才升级 HTTP/3，无法享受首连 QUIC 1-RTT 红利；
- 叠加 DNS `HTTPS` 资源记录（RFC 9460，例如 `alpn="h3,h2"`） [[7]](https://datatracker.ietf.org/doc/html/rfc9460) 后，客户端在解析域名阶段就知道服务端支持 HTTP/3，首连即可直发 QUIC Initial。

但如果客户端在直发 QUIC Initial 后没有实施并行协议竞速（Protocol Racing，类似 Happy Eyeballs），而是傻等 QUIC 建连超时（例如 `2,000 ms`）后再回退 TCP + TLS 1.3，哪怕公网只有 `5%` 的用户位于拦截 UDP 443 的网段，全网 P95 建连延迟也会瞬间失控。按 `calc/04.py` 算例 5（RTT `60 ms`，正常 QUIC 耗时 `125.0 ms`，正常 TCP+TLS 1.3 耗时 `185.0 ms`）对比「2,000 ms 串行超时回退」与「150 ms 延迟启动 TCP 并行竞速」：

| UDP 443 拦截比例 | 串行超时均值 | 150 ms 竞速均值 | 串行超时 P95 | 150 ms 竞速 P95 |
|---:|---:|---:|---:|---:|
| 0.0%（无拦截） | 125.0 ms | 125.0 ms | 125.0 ms | 125.0 ms |
| 5.0%（局部拦截） | 228.0 ms | 135.5 ms | 2,185.0 ms | 335.0 ms |
| 10.0%（政企网段） | 331.0 ms | 146.0 ms | 2,185.0 ms | 335.0 ms |
| 25.0%（严管网络） | 640.0 ms | 177.5 ms | 2,185.0 ms | 335.0 ms |

![UDP 被拦时 150 ms 协议竞速把 P95 回退延迟从 2,185 ms 压至 335 ms](assets/04-edge-tls-quic-http3/fig-07.svg)

图 7 给出了灰度 HTTP/3 时最实用的观测护栏：当 `udp_block_pct = 5%` 时，串行回退的均值只涨了 103 ms（`125.0 → 228.0 ms`），容易被监控漏过，但 P95 已经冲爆到 `2,185.0 ms`；采用 150 ms 协议竞速（主流浏览器及 Chromium/Cronet 网络栈内置类似机制，自有 App 网络库也需显式实现）后，无论拦截比例是 5% 还是 25%，P95 都被牢牢钉死在 `335.0 ms`（`150 + 185 ms`），且回退成功后在本地缓存该 Wi-Fi/网段的「UDP 不可用标记」避免每次请求重复试探。

![边缘 TLS 与 QUIC 上线前后六类高发退化项与量化验收门槛](assets/04-edge-tls-quic-http3/fig-09.svg)

---

## 第 5 章 · 典型故障与公开事故：证书批量吊销、OCSP 退场与边缘退化

![从 CAA 300 万证书吊销到 2025 年 OCSP 退场重塑边缘吊销治理](assets/04-edge-tls-quic-http3/fig-08.svg)

### 5.1 【公开事故】Let's Encrypt 2020-02-29 CAA 复检缺陷引发约 300 万证书紧急吊销

- **时间与影响**：2020 年 2 月 29 日，Let's Encrypt 披露其 Boulder CA 软件在 CAA（Certification Authority Authorization）复检逻辑中存在缺陷，导致需宣布批量吊销约 2.6% 的活跃证书，总数约 300 万张 [[13]](https://community.letsencrypt.org/t/2020-02-29-caa-rechecking-bug/114591)。
- **根因与处置**：Boulder 在多域名 CAA 复检循环中重复校验同一域名 N 次，触发 CA/B 论坛基线 5 天合规吊销期限（2020-02-29 03:08 UTC 确认缺陷，期限为 2020-03-05 03:00 UTC）；通知发出后不到 48 小时内超 170 万张证书完成替换并吊销（另有 445 张高优先级证书被吊销），但仍有超 100 万张未替换，Let's Encrypt 最终为避免大面积断站而暂缓在期限前吊销未替换证书 [[13]](https://community.letsencrypt.org/t/2020-02-29-caa-rechecking-bug/114591)。受影响站点若靠人工导出上传证书而非全自动 ACME 续期，极难在不足 48 小时的通知窗口内完成替换。
- **边缘架构启示**：证书到期只是最基础的巡检项，随时应对 CA 侧合规缺陷触发的「24 小时紧急全量重签」才是边缘 TLS 韧性的试金石——ACME 自动化重签、多商同步推送与备选 CA 切换能力缺一不可。

### 5.2 【厂商公告】Let's Encrypt 2025-08-06 正式关闭 OCSP 服务并转向 CRL 与短周期证书

- **时间节点**：2024 年 12 月 5 日公告退场计划；2025 年 1 月 30 日起阻止未曾签发过该扩展的账户申请 OCSP Must-Staple；2025 年 5 月 7 日起停止在证书中包含 OCSP URL 并拒绝全部 Must-Staple 续签请求；2025 年 8 月 6 日正式关闭全部 OCSP Responder，全面改用 CRLs 发布吊销信息 [[10]](https://letsencrypt.org/2024/12/05/ending-ocsp) [[11]](https://letsencrypt.org/2025/08/06/ocsp-service-has-reached-end-of-life)，并在同年引入 6 天短周期证书选项 [[12]](https://letsencrypt.org/2025/01/16/6-day-and-ip-certs)。
- **边缘架构启示**：历史上大量安全加固基线要求站点强制开启 OCSP Must-Staple 与 `ssl_stapling_verify on`。CA 停服 OCSP 后，旧自动化脚本若仍向 CA 携带 Must-Staple CSR 请求，续签会直接报错失败；若继续保留旧 Must-Staple 证书直到 OCSP 响应过期，客户端会触发无法跳过的 TLS 阻断。边缘运维基线需随协议生态演进持续淘汰过时的硬耦合开关。

### 5.3 【示意】跨节点 STEK 票据密钥失步叠加 RSA 长链引发边缘 CPU 打满与 2-RTT 退化

以下为按机制构造的示意场景，数字为 `calc/04.py` 算例推演结果。

某全球电商站点在促销前对 32 核边缘接入集群做了两项变更：一是切换至一张包含根证书的 RSA-4096 冗余证书链（服务端首飞 `4,650 B`），二是灰度升级边缘代理镜像时漏掉了外部 STEK 密钥同步守护进程，导致半数新节点退回本地随机生成票据密钥。变更后 10 分钟内线上出现双重退化：
- **CPU 过载雪崩**：全局会话复用率从 `70.0%` 跌至 `35.0%`，`120,000 CPS` 建连下的全量握手从 `36,000 CPS` 跃升至 `78,000 CPS`，所需算力冲到 `36.78` 核（32 核利用率 `114.9%`），若全量灰度推完则会冲到 `54.00` 核（`168.8%`），大量新建 HTTPS 连接在握手阶段超时。
- **QUIC 退化为 2-RTT**：由于 `4,650 B` 证书首飞突破 RFC 9000 的 `3,600 B` 防放大上限，跨洲 `200 ms` 用户的 QUIC 1-RTT 建连额外多等了 1 个 RTT，TTFB 从 `405.0 ms` 退化至 `605.0 ms`，与 TCP+TLS 1.3 完全无异。
- **根治动作**：回滚至 ECDSA P-256 紧凑链（首飞 `2,450 B`，单核签名吞吐提升 `12.0×` 至 `28,571.4 /s`），把每小时内存轮换的 80 字节 STEK 密钥环纳入容器就绪探针（Ready Probe 校验 3 代密钥齐全且校验和一致才接流量），CPU 利用率在 3 分钟内回落至 `61.1%` 以下。

### 5.4 【示意】全局无过滤开启 0-RTT 导致弱网重放重复扣款与 UDP 拦截拉爆 P95

以下为按机制构造的示意场景，数字为 `calc/04.py` 算例推演结果。

某移动应用后端在边缘直接开启 `ssl_early_data on` 且未配置请求方法过滤与 `425 Too Early` 拦截，同时在自有 App 客户端接入 HTTP/3 时采用「先试 QUIC 等 2,000 ms 超时再回退 TCP」的串行逻辑：
- **非幂等重放事故**：移动用户进出地铁发生链路层 UDP 重传时，携带一次性积分核销参数的 `GET /api/redeem?coupon=X` 在 0-RTT 航班中被重放两次，穿透到后端造成重复核销；
- **政企网段尾延迟恶化**：约 `10%` 办公网段静默丢弃 UDP 443，导致这部分用户的建连全部撞上 `2,000 ms` 超时再走 `185.0 ms` TCP+TLS 1.3，全网建连均值从 `125.0 ms` 涨到 `331.0 ms`，P95 直接被拉到 `2,185.0 ms`。
- **根治动作**：按 RFC 8470 收紧边缘规则（仅无参 `GET`/`HEAD` 放行 0-RTT，其余带 `Early-Data: 1` 的动态接口直接返 `425 Too Early`），同时客户端启用 `150 ms` 并行协议竞速并在本地记录 UDP 黑洞网段，全网 P95 回落至 `335.0 ms`。

---

## 第 6 章 · Runbook：边缘 TLS 卸载、票据同步与 QUIC/HTTP/3 排障清单

- [ ] **1. 核查边缘证书算法与服务端首飞字节是否触碰 QUIC 3,600 B 防放大上限**：运行 `openssl s_client -servername <domain> -connect <edge_ip>:443 -showcerts </dev/null 2>/dev/null | openssl x509 -noout -text | grep -E "Public Key Algorithm|ASN1 OID|Public-Key"` 与证书链 DER 字节统计 `openssl s_client -servername <domain> -connect <edge_ip>:443 -showcerts </dev/null 2>/dev/null | awk '/BEGIN CERT/,/END CERT/{print}' | openssl crl2pkcs7 -nocrl -certfile /dev/stdin -outform DER 2>/dev/null | wc -c`（近似线上二进制 DER 体积，含少量 PKCS#7 封装头；精确值可抓包看 Server Initial+Handshake 字节）；判定：主证书非 ECDSA P-256 或证书链总字节 > `3,000 B`（接近 `3,600 B` 上限）时，移除冗余根证书并切换 ECDSA 优先双栈。
- [ ] **2. 核查 TLS 会话复用率与跨节点 STEK 密钥环一致性**：从边缘监控拉取 `tls_resumption_ratio = resumed_handshakes / total_handshakes`，并比对同 POP 内所有节点当前 `ssl_session_ticket_key` 文件的 SHA-256 哈希与修改时间戳（密钥文件长度须为 80 B 或 48 B）；判定：复用率低于 `50%` 或任意节点票据密钥哈希不一致超过 5 分钟时，立即暂停灰度发布并触发密钥环强制同步。
- [ ] **3. 验证票据密钥零落盘与前向保密轮换周期**：检查边缘节点 `ssl_session_ticket_key` 所在挂载点是否为内存文件系统（`df -T /run/tls` 应为 `tmpfs`）及轮换任务日志；判定：密钥落入持久化磁盘或轮换周期超过 `24 h`、历史解密密钥保留超 `7 d`（RFC 8446 上限）时，立即迁至 `tmpfs` 并收紧至小时级轮换。
- [ ] **4. 巡检 0-RTT 防重放白名单与 `425 Too Early` 行为**：用支持 TLS 1.3 Early Data 的客户端或测试脚本检查动态写接口与带参 GET 是否被拒收，并核对 NGINX/边缘网关配置中 `proxy_set_header Early-Data $ssl_early_data;` 与 `425` 规则；判定：任何 `POST`/`PUT`/`DELETE` 或带查询参数的业务接口在 0-RTT 下直接返回 200 而非 `425` 或退回 1-RTT 时，立即关闭全局 `ssl_early_data` 直至白名单修复。
- [ ] **5. 清查证书吊销策略与 OCSP Must-Staple 残留风险**：检查现网证书是否仍带 TLS Feature `status_request`（Must-Staple）扩展：`openssl s_client -servername <domain> -connect <edge_ip>:443 </dev/null 2>/dev/null | openssl x509 -noout -text | grep -A2 -i "TLS Feature"`，同时校验 ACME 自动续期剩余天数与备选 CA 配置；判定：使用已停服 OCSP 的 CA 仍申请 Must-Staple 或任一线上证书剩余有效期 < `14 d`（6 天短证书 < `2 d`）时，立即移除 Must-Staple 并触发自动化重签。
- [ ] **6. 验证 HTTP/3 端到端连通性与 `Alt-Svc` / `HTTPS` DNS RR 发现配置**：并行执行 `dig +noall +answer <domain> HTTPS` 与 `curl -sSI --http3-only https://<domain>/healthz` 及 `curl -sSI --http2 https://<domain>/healthz | grep -i alt-svc`；判定：HTTP/3 直连超时失败、缺少 `alpn="h3"` 的 HTTPS 记录或 `Alt-Svc` 端口错误时，先切回仅发布 `h2` 避免新客撞墙，再排查边缘防火墙是否放通 UDP 443。
- [ ] **7. 监测公网 UDP 443 拦截率与 HTTP/3 降级回退 P95**：在 RUM 看板按协议（`h3` / `h2`）与 ASN/地区拆解建连 P95 延迟和协议降级比例；判定：某地区 `h3` 建连 P95 高于 `h2` 超过 `150 ms` 或降级比例突然越过 `20%` 时，确认客户端协议竞速超时是否 ≤ `150 ms`，必要时按地区灰度关闭 `Alt-Svc`/`HTTPS RR` 中的 `h3` 通告。
- [ ] **8. 排查边缘节点 UDP/QUIC 内核丢包与 GSO/BPF 卸载状态**：在自建边缘节点检查 UDP 缓冲区丢包计数与队列：`netstat -su | grep -iE 'receive buffer errors|packet receive errors'` 与 `ss -uapn | grep ':443'`，并核对 NGINX 是否开启 `quic_gso on` 与 `quic_bpf on`；判定：UDP 接收缓冲区错误持续增长或单核 softirq 超过 `80%` 时，增大 `net.core.rmem_max`/`wmem_max` 并启用 GSO 与 BPF 连接 ID 路由。
- [ ] **9. 核查边缘到源站长连接池复用率（防回源二次握手税）**：在边缘代理监控统计 `origin_new_tls_conn / origin_requests` 以及源站端新建 TLS 握手速率；判定：回源新建连接占比超过 `5%`（即平均每条回源长连接复用次数 < `20` 次）时，调大边缘 `keepalive` 连接池上限与 `keepalive_timeout`（确保边缘空闲超时略小于源站空闲超时，防竞态 EOF）。
- [ ] **10. 验证 Keyless SSL 远端签名通道延迟与冗余度（如启用）**：测量边缘 POP 到客户机房 Keyless 签名集群的往返 RTT 与签名队列深度；判定：单次远端签名 P99 > `100 ms` 或远端集群仅单地域部署时，提升 STEK 会话复用率至 `> 75%` 并在至少两个地理区域部署主备 Keyless 签名节点。
- [ ] **11. 演练 24 小时紧急全量证书轮换（防 CA 批量吊销）**：每半年在预发或单边缘域名执行一次模拟 CA 紧急吊销切换——通过 ACME 自动切换至备选 CA、生成 ECDSA 证书并全网分发、校验旧会话平滑过渡；判定：端到端完成签发与全 POP 生效耗时 > `30 min` 或出现任一 POP 证书链不匹配时，排查证书下发流水线瓶颈。
- [ ] **12. 审计 QUIC `quic_retry` 地址验证开关对握手延迟的副作用**：检查边缘代理是否无条件开启 QUIC Retry 令牌校验（例如 NGINX `quic_retry on`）；判定：在无 UDP 源地址伪造泛洪攻击的常态下强开 `quic_retry`，会给未携带有效地址验证令牌（`NEW_TOKEN`）的首次建连用户增加 `+1 RTT` 地址验证开销；需保持常态关闭，仅在检测到未完成握手队列超阈值时通过外部动态切配置或支持按阈值触发 Retry 的代理启用。

---

## 延伸阅读

- [EDGE-01｜全球接入与路由｜Anycast 与边缘接入：BGP 健康撤路由、ECMP 会话漂移与 POP 过载防线](./01-anycast-bgp-edge-ingress.md) — QUIC Connection ID 如何解耦 ECMP 哈希重分布导致的连接重置。
- [EDGE-02｜全球接入与路由｜DNS 全球流量调度：TTL 残留算术、EDNS0 ECS 偏差、递归缓存污染与 DoH/DoT 影响](./02-dns-global-traffic-routing.md) — RFC 9460 `HTTPS` DNS 记录与 DoH/DoT 传输加密细节。
- [EDGE-13｜端侧与移动韧性｜移动端弱网与网络切换韧性：蜂窝/Wi-Fi 黑洞、QUIC 连接迁移、Happy Eyeballs 与断点续传](./13-mobile-weak-network-resilience.md) — QUIC 在 Wi-Fi 切 5G 时的无感连接迁移与端侧 Happy Eyeballs v2。
- [SRE-Network · UDP、QUIC、DNS 与 TLS 传输底座](https://zyaochen.github.io/sre-network/04-udp-quic-dns-tls/) — 内核网络栈、拥塞控制与 UDP GSO/GRO 底层机制。
- [SRE-Security · PKI、证书自动化与密钥管理](https://zyaochen.github.io/sre-security/) — 零信任身份、mTLS 体系与全生命周期证书治理。

---

## 参考文献

[1] E. Rescorla. RFC 8446: The Transport Layer Security (TLS) Protocol Version 1.3, IETF (2018) [https://datatracker.ietf.org/doc/html/rfc8446](https://datatracker.ietf.org/doc/html/rfc8446)

[2] M. Thomson, M. Nottingham, W. Tarreau. RFC 8470: Using Early Data in HTTP, IETF (2018) [https://datatracker.ietf.org/doc/html/rfc8470](https://datatracker.ietf.org/doc/html/rfc8470)

[3] J. Iyengar, M. Thomson. RFC 9000: QUIC: A UDP-Based Multiplexed and Secure Transport, IETF (2021) [https://datatracker.ietf.org/doc/html/rfc9000](https://datatracker.ietf.org/doc/html/rfc9000)

[4] M. Thomson, S. Turner. RFC 9001: Using TLS to Secure QUIC, IETF (2021) [https://datatracker.ietf.org/doc/html/rfc9001](https://datatracker.ietf.org/doc/html/rfc9001)

[5] M. Bishop. RFC 9114: HTTP/3, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9114](https://datatracker.ietf.org/doc/html/rfc9114)

[6] M. Nottingham, P. McManus, J. Reschke. RFC 7838: HTTP Alternative Services, IETF (2016) [https://datatracker.ietf.org/doc/html/rfc7838](https://datatracker.ietf.org/doc/html/rfc7838)

[7] B. Schwartz, M. Bishop, E. Nygren. RFC 9460: Service Binding and Parameter Specification via the DNS (SVCB and HTTPS Resource Records), IETF (2023) [https://datatracker.ietf.org/doc/html/rfc9460](https://datatracker.ietf.org/doc/html/rfc9460)

[8] S. Santesson, M. Myers, R. Ankney, A. Malpani, S. Galperin, C. Adams. RFC 6960: X.509 Internet Public Key Infrastructure Online Certificate Status Protocol - OCSP, IETF (2013) [https://datatracker.ietf.org/doc/html/rfc6960](https://datatracker.ietf.org/doc/html/rfc6960)

[9] P. Hallam-Baker. RFC 7633: X.509v3 Transport Layer Security (TLS) Feature Extension, IETF (2015) [https://datatracker.ietf.org/doc/html/rfc7633](https://datatracker.ietf.org/doc/html/rfc7633)

[10] Josh Aas (Let's Encrypt). Ending OCSP Support in 2025 (2024) [https://letsencrypt.org/2024/12/05/ending-ocsp](https://letsencrypt.org/2024/12/05/ending-ocsp)

[11] Josh Aas (Let's Encrypt). OCSP Service Has Reached End of Life (2025) [https://letsencrypt.org/2025/08/06/ocsp-service-has-reached-end-of-life](https://letsencrypt.org/2025/08/06/ocsp-service-has-reached-end-of-life)

[12] Josh Aas (Let's Encrypt). Announcing Six Day and IP Address Certificate Options in 2025 (2025) [https://letsencrypt.org/2025/01/16/6-day-and-ip-certs](https://letsencrypt.org/2025/01/16/6-day-and-ip-certs)

[13] Let's Encrypt. 2020.02.29 CAA Rechecking Bug — Incident Report (2020) [https://community.letsencrypt.org/t/2020-02-29-caa-rechecking-bug/114591](https://community.letsencrypt.org/t/2020-02-29-caa-rechecking-bug/114591)

[14] Cloudflare. TLS Session Resumption: Full-speed and Secure (2015) [https://blog.cloudflare.com/tls-session-resumption-full-speed-and-secure/](https://blog.cloudflare.com/tls-session-resumption-full-speed-and-secure/)

[15] Cloudflare. Introducing Zero Round Trip Time Resumption (0-RTT) (2017) [https://blog.cloudflare.com/introducing-0-rtt/](https://blog.cloudflare.com/introducing-0-rtt/)

[16] Cloudflare. HTTP/3: the past, the present, and the future (2019) [https://blog.cloudflare.com/http3-the-past-present-and-future/](https://blog.cloudflare.com/http3-the-past-present-and-future/)

[17] Cloudflare. ECDSA: The digital signature algorithm of a better internet (2014) [https://blog.cloudflare.com/ecdsa-the-digital-signature-algorithm-of-a-better-internet/](https://blog.cloudflare.com/ecdsa-the-digital-signature-algorithm-of-a-better-internet/)

[18] Cloudflare. High-reliability OCSP stapling and why it matters (2017) [https://blog.cloudflare.com/high-reliability-ocsp-stapling/](https://blog.cloudflare.com/high-reliability-ocsp-stapling/)

[19] Cloudflare. Keyless SSL: The Nitty Gritty Technical Details (2014) [https://blog.cloudflare.com/keyless-ssl-the-nitty-gritty-technical-details/](https://blog.cloudflare.com/keyless-ssl-the-nitty-gritty-technical-details/)

[20] NGINX. Module ngx_http_ssl_module Documentation (2026) [https://nginx.org/en/docs/http/ngx_http_ssl_module.html](https://nginx.org/en/docs/http/ngx_http_ssl_module.html)

[21] NGINX. Module ngx_http_v3_module Documentation (2026) [https://nginx.org/en/docs/http/ngx_http_v3_module.html](https://nginx.org/en/docs/http/ngx_http_v3_module.html)

[22] Adam Langley, Alistair Riddoch, Alyssa Wilk, Antonio Vicente, Charles Krasic, Dan Zhang, Fan Yang, Fedor Kouranov, Ian Swett, Janardhan Iyengar, Jeff Bailey, Jeremy Dorfman, Jim Roskind, Joanna Kulik, Patrik Westin, Raman Tenneti, Robbie Shade, Ryan Hamilton, Victor Vasiliev, Wan-Teh Chang, Zhongyi Shi. The QUIC Transport Protocol: Design and Internet-Scale Deployment, ACM SIGCOMM (2017) [https://doi.org/10.1145/3098822.3098842](https://doi.org/10.1145/3098822.3098842)

---

上一篇：[EDGE-03｜全球接入与路由｜多 CDN 融合与实时切换：健康探测防震荡、权重收敛闭环与单商退化逃逸](./03-multi-cdn-orchestration.md) · [目录](./README.md) · 下一篇：[EDGE-05｜缓存与源站防线｜多层 CDN 缓存与 Origin Shield：命中率退化放大、淘汰算法与源站保护护栏](./05-multi-tier-cache-origin-shield.md)
