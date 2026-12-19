# EDGE-00｜索引｜SRE-Edge：全球边缘、CDN 与端侧韧性

> **全书一句话**：把用户手机到中心源站之间最后 100 毫秒的每一次路由转发、缓存命中、边缘计算、弱网重传与混沌逃逸，拆成 22 篇可定量复算、可直接照单执行的全球边缘 SRE 实战手册。

本专著是 12 本 SRE 工程专著系列的第 12 部，聚焦于中心数据中心机房墙外的全部故障面——从 BGP Anycast 接入、全球权威 DNS 调度、多 CDN 编排、TLS 1.3/QUIC 协议栈，到多级缓存、Origin Shield、Cache Key 防毒化、请求折叠与全球刷新，再到 V8 Isolate/Wasm 边缘计算、边缘 KV 一致性、线速抗 DDoS/WAF、全球流媒体分发、移动端弱网与离线同步、端侧分阶段放量与长尾兼容，最终落脚于全球 RUM/NEL/住宅拨测四维可观测、边缘日志动态采样、95 计费与回源 FinOps、以及全球边缘混沌演练与整网逃逸。

全书共 22 篇（20 篇正文 + 2 篇索引卷，加本总览共 23 篇 Markdown），合计约 80.4 万字（正文 20 篇 719,064 字）、200 张手绘架构与数据配图（SVG 矢量格式）、264 项可勾选 Runbook 检查、474 条实测 HTTP 200 一手参考文献（正文 434 条），并附带零第三方依赖的 Python 复算工具 `tools/arith.py`（26 条核心公式）与 20 份章节独立算例脚本 `calc/01..20.py`（100 个定量模型）。所有案例严格区分【公开事故】【公开事件·审计报告】【厂商公告】与【示意】四类信息源标签，公开事故直链运营方一手复盘，数字可溯源。

![从全球接入到混沌逃逸，边缘故障多死在跨层放大而非单点失误](assets/00-overview/fig-01.svg)

---

## 按现场异常直达篇目

![按边缘与端侧线上异常定位主问题，直达对应正文篇目与 Runbook](assets/00-overview/fig-02.svg)

| 阅读路径 | 推荐读序 | 适合谁 |
|---|---|---|
| 路径 A · 全球接入与多 CDN 容灾 | `EDGE-01 → 02 → 03 → 04 → 20` | 网络与边缘流量 SRE、全球容灾负责人 |
| 路径 B · 源站保护与防雪崩完整链路 | `EDGE-05 → 06 → 07 → 08 → 11` | 网关/缓存架构师、核心业务后端 SRE |
| 路径 C · 端侧弱网、发版与离线韧性 | `EDGE-13 → 14 → 15 → 16 → 17` | 移动端/前端架构师、客户端质量与发布负责人 |
| 路径 D · 音视频分发与边缘 FinOps | `EDGE-09 → 10 → 12 → 18 → 19` | 流媒体工程、边缘平台与云成本治理团队 |
| 路径 E · 30 秒速查与架构评审 | `EDGE-21`（Runbook & 案例库）+ `EDGE-22`（26 公式） | 值班 On-Call、架构评审与 Game Day 指挥官 |

---

## 全书目录（EDGE-01..22）

### 第一阶段 · 全球接入与路由（EDGE-01..04）

| 篇目 | 标题 | 配图 | Runbook | 一手引用 |
|---|---|---:|---:|---:|
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | Anycast 与边缘接入：BGP 健康撤路由、ECMP 会话漂移与 POP 过载防线 | 9 | 12 | 24 |
| [EDGE-02](./02-dns-global-traffic-routing.md) | DNS 全球流量调度：TTL 残留算术、EDNS0 ECS 偏差、递归缓存污染与 DoH/DoT 影响 | 9 | 12 | 24 |
| [EDGE-03](./03-multi-cdn-orchestration.md) | 多 CDN 融合与实时切换：健康探测防震荡、权重收敛完整链路与单商退化逃逸 | 9 | 12 | 22 |
| [EDGE-04](./04-edge-tls-quic-http3.md) | 边缘 TLS 卸载与 QUIC/HTTP/3：会话票据轮换、0-RTT 重放保护机制与弱网传输退化 | 9 | 12 | 22 |

### 第二阶段 · 缓存与源站防线（EDGE-05..08）

| 篇目 | 标题 | 配图 | Runbook | 一手引用 |
|---|---|---:|---:|---:|
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | 多层 CDN 缓存与 Origin Shield：命中率退化放大、淘汰算法与源站保护保护机制 | 9 | 12 | 20 |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | 缓存键设计与缓存投毒防线：查询参数爆炸、Vary 碎片化与 Web Cache Deception | 9 | 12 | 19 |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | 请求合并与回源惊群治理：Collapsed Forwarding、stale-while-revalidate 与热点失效防雪崩 | 9 | 12 | 22 |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | 全局瞬时失效与版本化缓存：Purge 广播一致性、Surrogate-Key 级联与不可变资产策略 | 9 | 12 | 20 |

### 第三阶段 · 边缘计算与流量治理（EDGE-09..12）

| 篇目 | 标题 | 配图 | Runbook | 一手引用 |
|---|---|---:|---:|---:|
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | 边缘计算沙箱运行时：V8 Isolate 与 Wasm 冷启动、CPU 墙钟限额与多租户隔离边界 | 9 | 12 | 22 |
| [EDGE-10](./10-edge-state-kv-consistency.md) | 边缘状态同步与全球一致性：边缘 KV 最终一致延迟、Durable Objects 单点与读写分裂 | 9 | 12 | 19 |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | 边缘 L7 WAF、Bot 防护与 DDoS 清洗：规则误杀、ReDoS 自锁与清洗容量过载 | 9 | 12 | 22 |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | 流媒体与大文件边缘分发：HLS/DASH 分片对齐、ABR 码率震荡与低延迟直播护源 | 9 | 12 | 21 |

### 第四阶段 · 端侧与移动韧性（EDGE-13..16）

| 篇目 | 标题 | 配图 | Runbook | 一手引用 |
|---|---|---:|---:|---:|
| [EDGE-13](./13-mobile-weak-network-resilience.md) | 移动端弱网与网络切换韧性：蜂窝/Wi-Fi 黑洞、QUIC 连接迁移、Happy Eyeballs 与断点续传 | 9 | 12 | 21 |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | 端侧重试、熔断与优雅降级：客户端重试风暴、本地退避抖动与首屏静态备用保障开关 | 9 | 12 | 22 |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | 前端与移动端发布韧性：灰度分桶、旧版本长尾协议兼容、动态下发与端侧 Kill Switch | 9 | 12 | 23 |
| [EDGE-16](./16-offline-first-sync-conflict.md) | 端侧离线优先与冲突同步：本地存储配额、断网写入队列回放风暴与弱网状态合并 | 9 | 12 | 23 |

### 第五阶段 · 边缘可观测与经济性（EDGE-17..20）

| 篇目 | 标题 | 配图 | Runbook | 一手引用 |
|---|---|---:|---:|---:|
| [EDGE-17](./17-global-rum-synthetic-observability.md) | 全球 RUM 与合成拨测体系：真机埋点偏差、地区样本加权、TTFB/LCP 归因与假绿盲区 | 9 | 12 | 22 |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | 边缘海量日志与指标治理：实时日志推送背压、分层动态采样与跨洲回传带宽成本 | 9 | 12 | 22 |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | CDN 95 计费与出口税 FinOps：5 分钟峰值算术、跨云回源税、热冷分层与多商成本调度 | 9 | 12 | 22 |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | 全球边缘混沌演练与整网逃逸：单 POP 黑洞、源站断连、多商切流与全冷缓存恢复 | 9 | 12 | 22 |

### 第六部分 · 实战索引与算术速查（EDGE-21..22）

| 篇目 | 标题 | 配图 | Runbook | 一手引用 |
|---|---|---:|---:|---:|
| [EDGE-21](./21-edge-runbook-index.md) | 边缘与端侧排障 Runbook 总表与公开事故案例库 | 9 | 12 | 20 |
| [EDGE-22](./22-edge-arithmetic.md) | 边缘可靠性算术速查：六组公式、适用条件与复算脚本 | 9 | 12 | 20 |

---

## 复算工具与仓库校验

在仓库根目录执行以下命令，可复现全书所有算例模型与校验检查（仅依赖 Python 3 标准库）：

```bash
# 运行全部 26 条核心公式与 20 份章节脚本（100 个定量模型）自检
python3 tools/arith.py --selftest

# 单条公式现场复算示例
python3 tools/arith.py origin_amp 0.98 0.00
python3 tools/arith.py billing_95th 30 100 300 1500 37
python3 tools/arith.py pop_spill 65 0.60

# 运行全书 22 篇格式、引用、配图与 Runbook 门禁
python3 tools/check_book.py --all
```

---

## 12 本 SRE 专著兄弟篇

| 专著 | 聚焦领域 | 在线阅读 |
|---|---|---|
| SRE-RunBook | 全局 SLO、应急指挥、变更治理与大规模组织演进总纲（30 篇） | [在线阅读](https://zyaochen.github.io/sre-runbook/) |
| SRE-Network | 骨干 BGP/ECMP、内核协议栈、拥塞控制与数据中心网络 | [在线阅读](https://zyaochen.github.io/sre-network/) |
| SRE-System | Linux 内核调度、内存管理、IO 子系统与底层故障定位 | [在线阅读](https://zyaochen.github.io/sre-system/) |
| SRE-Data | 数据库存储、复制共识、分布式缓存与数据密集型系统设计（24 篇） | [在线阅读](https://zyaochen.github.io/sre-data/) |
| SRE-Observability | 指标、日志、链路追踪存储架构与后端可观测治理 | [在线阅读](https://zyaochen.github.io/sre-observability/) |
| SRE-Security | 零信任身份、证书体系、供应链安全与纵深防御 | [在线阅读](https://zyaochen.github.io/sre-security/) |
| SRE-Runtime | JVM/Go/Python/Node.js/Rust 运行时 GC、协程与尾延迟 | [在线阅读](https://zyaochen.github.io/sre-runtime/) |
| SRE-Control | 反馈控制理论、自适应限流、过载保护与序贯统计检验 | [在线阅读](https://zyaochen.github.io/sre-control/) |
| SRE-Facility | 数据中心供电、制冷、跨洋海缆接入机房与物理故障域 | [在线阅读](https://zyaochen.github.io/sre-facility/) |
| SRE-AI Infra | GPU 集群网络、大模型推理尾延迟与 AI 基础设施韧性 | [在线阅读](https://zyaochen.github.io/sre-ai-infra/) |
| SRE-Platform | IaC 状态爆炸半径、CI/CD 控制面自依赖与多集群舰队工程 | [在线阅读](https://zyaochen.github.io/sre-platform/) |
| SRE-Edge（本书） | 全球边缘接入、多 CDN 编排、边缘计算与端侧韧性（22 篇） | [在线阅读](https://zyaochen.github.io/sre-edge/) |

### SRE 编外体系（4 卷）

十二卷正传之外的四本独立手绘插画专著，不写值班 Runbook，从协议机理、跨层事故、架构推演与形式化仿真四个维度与正传双向互链：

- [分布式算法演进录](https://zyaochen.github.io/distributed-algorithms/)：1978–2026 分布式共识、复制、事务与形式化验证算法的理论推演、企业魔改与仿真
- [世界级生产事故解剖录](https://zyaochen.github.io/outage-anatomy/)：22 起跨层公开生产大停机的逐分钟全栈解剖、级联分类学与 12 书反查表
- [SRE 架构评审与故障推演](https://zyaochen.github.io/sre-review-drills/)：覆盖全部 12 层的 50 道生产级开放推演题、快速量级估算与三档评估标尺
- [可靠性形式化验证与故障仿真](https://zyaochen.github.io/reliability-verification/)：9 套 CI 实跑 TLA+ 双配置反例与 10 个纯标准库离散事件仿真相变实验
- [生产故障现场取证与排障实录](https://zyaochen.github.io/sre-debugging-labs/)：18 起六大故障域现场破案实录、干扰假线索证伪与确定性取证引擎 `tools/forensics.py`
