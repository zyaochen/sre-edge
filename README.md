# SRE-Edge：全球边缘、CDN 与端侧韧性

> 在线阅读：[https://zyaochen.github.io/sre-edge/](https://zyaochen.github.io/sre-edge/)

> 交互游乐场：[https://zyaochen.github.io/sre-edge/playground/](https://zyaochen.github.io/sre-edge/playground/)，纯浏览器绘制的手绘风格交互演示，共 9 个交互模块与 9 枚通关徽章：覆盖 Anycast 撤路由三档剧本、DNS TTL 指数残留、Origin Shield 回源合并、缓存键 query/Vary 投毒、热点过期惊群与请求合并、边缘 isolate 冷启动密度、95 分位带宽计费、边缘时间剧场，以及 EDGE-23 长连接与流式网关前沿实验台；附单幅图存图、深浅色手账与分享链接直达。

一本面向全球边缘基础设施与端侧可靠性的个人开源工程电子书，涵盖 **23 篇专题与索引**（约 **83.7 万字**）、**209 张手绘矢量配图**、**276 项可勾选 Runbook**、**496 条公开一手参考文献**，以及可直接运行复算的纯标准库 Python 算术工具集。

## 这本书写什么

当系统越出数据中心机房围墙，故障放大规律彻底变了：权威 DNS TTL 放宽到 1 小时让切流停机放大 50 倍，缓存命中率跌穿 2% 引发 50 倍回源海啸，3 跳无抖动重试最坏打出 64 倍洪峰，95 计费 36 小时悬崖让 2 小时突发多花 30 万美元，而页面内 JS RUM 的幸存者偏差还能把单国 15% 白屏稀释成全球 99.53% 绿灯。

全书沿着请求从用户终端穿透全球边缘抵达源站、再完成观测、计费与逃逸演练的完整链路，分成六部分：

1. **全球接入与路由（EDGE-01..04）**：Anycast BGP 排空、权威 DNS 全球调度、多 CDN 编排与 TLS 1.3 / QUIC / HTTP/3。
2. **缓存与源站防线（EDGE-05..08）**：多级缓存与 Origin Shield、Cache Key 与 Vary 防毒化、请求折叠抗惊群、全球刷新与版本化失效。
3. **边缘计算与流量治理（EDGE-09..12, EDGE-23）**：V8 Isolate/Wasm 边缘计算、边缘 KV 最终一致性边界、线速抗 DDoS/WAF/Bot、全球流媒体分发与百万级有状态长连接（WebSocket/SSE/LLM 流式）网关。
4. **端侧与移动韧性（EDGE-13..16）**：弱网拥塞与断网恢复、退避抖动与重试预算、客户端分阶段放量与 18 个月长尾兼容、离线优先同步与冲突收敛。
5. **边缘可观测与经济性（EDGE-17..20）**：RUM/NEL/住宅拨测四维可观测、边缘日志动态采样与降本、95 计费与回源 FinOps、全球边缘混沌演练与整网逃逸。
6. **实战索引与算术速查（EDGE-21..22）**：276 项 Runbook 总表与公开事故案例库、六组 29 条核心公式与 105 个定量模型速查。

完整目录见 [book/README.md](./book/README.md)。

## 怎么用

- **直接阅读**：访问 [在线电子书](https://zyaochen.github.io/sre-edge/)，或在本地浏览 `book/` 目录下的 Markdown 篇目。
- **现场复算边缘算术**：仓库内置零第三方依赖的 `tools/arith.py`（29 条公式）与 `calc/01..20.py`、`calc/23.py`（21 份独立定量脚本）：

```bash
# 运行全书 29 条核心公式 + 21 份章节脚本自检
python3 tools/arith.py --selftest

# 单条公式快速核算示例
python3 tools/arith.py dns_ttl_drain 60 0.05 300
python3 tools/arith.py origin_amp 0.98 0.90
python3 tools/arith.py billing_95th 30 100 300 1500 37
python3 tools/arith.py pop_spill 65 0.60
python3 tools/arith.py reconnect_storm 1000000 60 0.85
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
- **配图构建**：仓库已提交全部 209 张编译好的 SVG 与对应的 `figures/*.json` 规格源文件；CI 仅校验静态内容与构建站点，不在 CI 侧重新渲染 SVG。

## 许可

文档内容采用 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 许可，仓库内脚本与工具采用 MIT 许可。
