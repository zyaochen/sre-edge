# SRE-Edge：全球边缘、CDN 与端侧韧性

> 在线阅读：[https://zyaochen.github.io/sre-edge/](https://zyaochen.github.io/sre-edge/)

> 交互游乐场：[https://zyaochen.github.io/sre-edge/playground/](https://zyaochen.github.io/sre-edge/playground/)，纯浏览器绘制的手绘风格交互演示，把 Anycast 撤路由三档剧本、DNS TTL 指数残留、Origin Shield 回源合并、缓存键 query/Vary 毒药、热点过期惊群与请求合并、边缘 isolate 冷启动密度、95 分位带宽计费七个边缘问题做成可拖参数、可回放的实验，另有时间剧场当全书结构总览；附通关徽章与单副图存图。

一本面向全球边缘基础设施与端侧可靠性的个人开源工程电子书，涵盖 **22 篇专题与索引**（约 **80.4 万字**）、**200 张手绘矢量配图**、**264 项可勾选 Runbook**、**474 条公开一手参考文献**，以及可直接运行复算的纯标准库 Python 算术工具集。

## 这本书写什么

当系统越出数据中心机房围墙，故障放大规律彻底变了：权威 DNS TTL 放宽到 1 小时让切流停机放大 50 倍，缓存命中率跌穿 2% 引发 50 倍回源海啸，3 跳无抖动重试最坏打出 64 倍洪峰，95 计费 36 小时悬崖让 2 小时突发多花 30 万美元，而页面内 JS RUM 的幸存者偏差还能把单国 15% 白屏稀释成全球 99.53% 绿灯。

全书沿着请求从用户终端穿透全球边缘抵达源站、再完成观测、计费与逃逸演练的完整链路，分成六部分：

1. **全球接入与路由（EDGE-01..04）**：Anycast BGP 排空、权威 DNS 全球调度、多 CDN 编排与 TLS 1.3 / QUIC / HTTP/3。
2. **缓存与源站防线（EDGE-05..08）**：多级缓存与 Origin Shield、Cache Key 与 Vary 防毒化、请求折叠抗惊群、全球刷新与版本化失效。
3. **边缘计算与流量治理（EDGE-09..12）**：V8 Isolate/Wasm 边缘计算、边缘 KV 最终一致性边界、线速抗 DDoS/WAF/Bot 与全球流媒体分发。
4. **端侧与移动韧性（EDGE-13..16）**：弱网拥塞与断网恢复、退避抖动与重试预算、客户端分阶段放量与 18 个月长尾兼容、离线优先同步与冲突收敛。
5. **边缘可观测与经济性（EDGE-17..20）**：RUM/NEL/住宅拨测四维可观测、边缘日志动态采样与降本、95 计费与回源 FinOps、全球边缘混沌演练与整网逃逸。
6. **实战索引与算术速查（EDGE-21..22）**：264 项 Runbook 总表与公开事故案例库、六组 26 条核心公式与 100 个定量模型速查。

完整目录见 [book/README.md](./book/README.md)。

## SRE 系列十二书

本书是十二卷 SRE 工程电子书系列的全球边缘与端侧韧性卷，各卷分工如下：

- [SRE-RunBook](https://zyaochen.github.io/sre-runbook/)（可靠性目标、度量、事故、变更、大规模组织演进与 Agent 完整链路）
- [SRE-Network](https://zyaochen.github.io/sre-network/)（协议栈、Clos 机房、骨干多活、云原生 eBPF 与万卡 RDMA 网络）
- [SRE-System](https://zyaochen.github.io/sre-system/)（Linux 内核、NUMA/KVM 虚拟化、容器运行时、K8s 混部与 AI 节点系统）
- [SRE-Data](https://zyaochen.github.io/sre-data/)（B+Tree/LSM 引擎、Raft/无主复制与一致性谱系、数据库多活、缓存/流存储/派生数据与 AI 数据基础设施）
- [SRE-Security](https://zyaochen.github.io/sre-security/)（PKI/mTLS 证书防雪崩、零信任与 KMS/Vault、内核 eBPF 安全、供应链与 GPU 机密计算）
- [SRE-Observability](https://zyaochen.github.io/sre-observability/)（直方图与 OTel 采集背压、TSDB 高基数治理、列式日志/尾部采样、持续剖析与 FinOps）
- [SRE-Control](https://zyaochen.github.io/sre-control/)（限流、弃载、重试、熔断、自动扩缩、配置推送、渐进发布、功率封顶与全局切流的运行时控制）
- [SRE-Facility](https://zyaochen.github.io/sre-facility/)（供电链、UPS 与柴发、制冷与热余量、物理故障域、硬件故障率与维修完整链路）
- [SRE-AI Infra](https://zyaochen.github.io/sre-ai-infra/)（GPU 算力池化、万卡训练容错与检查点、在线推理显存与投机解码、模型网关与 Agent 运维治理）
- [SRE-Runtime](https://zyaochen.github.io/sre-runtime/)（JVM/Go/Python/Node.js 内存与 GC、进程内并发舱壁、客户端 SDK、消息幂等与在线真实取证）
- [SRE-Platform](https://zyaochen.github.io/sre-platform/)（IaC 状态与漂移、CI/CD 自依赖、GitOps 多集群、压测 FinOps、混沌工程与区域级冷启动）
- **[SRE-Edge](https://zyaochen.github.io/sre-edge/)**（本仓：全球 Anycast/DNS/多 CDN 调度、多级缓存护源、边缘计算与抗 DDoS、移动端弱网/离线韧性与 95 计费 FinOps）

延伸编外体系（4 卷独立手绘插画专著，不写值班 Runbook，与十二卷正传互补互链）：

- [分布式算法演进录](https://zyaochen.github.io/distributed-algorithms/)：1978–2026 分布式共识、复制、事务与形式化验证算法的理论推演、企业魔改与仿真
- [世界级生产事故解剖录](https://zyaochen.github.io/outage-anatomy/)：22 起跨层公开生产大停机的逐分钟全栈解剖、级联分类学与 12 书反查表
- [SRE 架构评审与故障推演](https://zyaochen.github.io/sre-review-drills/)：覆盖全部 12 层的 50 道生产级开放推演题、快速量级估算与三档评估标尺
- [可靠性形式化验证与故障仿真](https://zyaochen.github.io/reliability-verification/)：9 套 CI 实跑 TLA+ 双配置反例与 10 个纯标准库离散事件仿真相变实验
- [生产故障现场取证与排障实录](https://zyaochen.github.io/sre-debugging-labs/)：18 起六大故障域现场破案实录、干扰假线索证伪与确定性取证引擎 `tools/forensics.py`

## 怎么用

- **直接阅读**：访问 [在线电子书](https://zyaochen.github.io/sre-edge/)，或在本地浏览 `book/` 目录下的 Markdown 篇目。
- **现场复算边缘算术**：仓库内置零第三方依赖的 `tools/arith.py`（26 条公式）与 `calc/01..20.py`（20 篇独立定量脚本）：

```bash
# 运行全书 26 条核心公式 + 20 份章节脚本自检
python3 tools/arith.py --selftest

# 单条公式快速核算示例
python3 tools/arith.py dns_ttl_drain 60 0.05 300
python3 tools/arith.py origin_amp 0.98 0.90
python3 tools/arith.py billing_95th 30 100 300 1500 37
python3 tools/arith.py pop_spill 65 0.60
```

- **本地预览站点与运行校验机制**：

```bash
python3 tools/check_book.py --all
python3 -m unittest discover -s tools
python3 -m unittest discover -s docs-site
mkdocs serve
```

## 已知限制与约定

- **公开资料口径**：书中全部真实事故案例均标明【公开事故】【公开事件·审计报告】或【厂商公告】并直链原始披露；未公开细节绝不臆测。其余用于推导临界拐点的定量场景一律标明【示意】，配套 `calc/NN.py` 可复现计算。
- **价格与协议时效**：云厂商出口单价、边缘计算限额与协议默认配置均核对于 2026 年 12 月，落地前请结合当时合同与官方文档复核；`tools/arith.py` 所有参数均可直接替换为你的实际数值。
- **配图构建**：仓库已提交全部 200 张编译好的 SVG 与对应的 `figures/*.json` 规格源文件；CI 仅校验静态内容与构建站点，不在 CI 侧重新渲染 SVG。

## 许可

文档内容采用 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 许可，仓库内脚本与工具采用 MIT 许可。
