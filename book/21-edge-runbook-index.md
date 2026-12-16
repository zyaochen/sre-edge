# EDGE-21｜索引｜边缘与端侧排障 Runbook 总表与公开事故案例库

> 本篇将《SRE-Edge》20 篇正文收束为两座可现场检索的索引库：涵盖五大阶段、240 项正文检查的 Runbook 总表，以及按五类信息源标签归档的案例库（26 篇次公开一手案例与 21 组配套 `calc/NN.py` 示意推演）。叠加 `EDGE-21` 与 `EDGE-22` 各 12 项治理与算术清单，全书共 264 项检查。
>
> 后文同时提供仓库复算脚本、四类现场 30 秒反查表，以及三条端到端边缘故障链与截断闸门。文中公开资料核对于 2026 年 12 月。

## 核心结论

- **全书 22 篇（加总览 23 篇）共收束 264 项 Runbook 与 200 张矢量配图**：20 篇正文（`EDGE-01..20`）合计 180 张配图、240 项正文 Runbook（五阶段各 48 项）与 434 条实测 HTTP 200 参考文献。加上总览 `EDGE-00`（2 图）与两篇索引卷 `EDGE-21`、`EDGE-22`（各 9 图、各 12 项 Runbook），全书共 264 项检查与 200 张 SVG。
- **严格执行五类案例信息源标签，零虚构组织与数据**：全书正文共收录 26 篇次公开一手案例（20 篇次【公开事故】、5 篇次【公开事件·审计报告】、1 篇次【厂商公告】）与 21 组配套 `calc/NN.py` 的无具名【示意】推演。所有公开案例均直接链接运营方一手复盘或权威调查，原文未披露数字不作补写。
- **大范围边缘中断多源于跨层非线性级联放大**：Fastly 2021-06-08 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)、Cloudflare 2020-07-17 / 2022-06-21 [[2]](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/) [[3]](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/) 与 Meta 2021-10-04 [[5]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/) 表明，单商 BGP 或配置失误若叠加高 TTL、QUIC 降级失配 [[13]](https://datatracker.ietf.org/doc/html/rfc9000) 与冷缓存 50 倍回源冲击，会将局部故障放大为全局不可用。同理，缓存键膨胀 [[11]](https://datatracker.ietf.org/doc/html/rfc9111) 叠加无抖动端侧重试与全局均值监控漏报，也会让局部波动演变为跨层事故。
- **检查清单须落地为 CI 机械门禁与季度演练**：遵循 Google SRE 可靠性测试与过载治理原则 [[6]](https://sre.google/sre-book/testing-reliability/) [[7]](https://sre.google/sre-book/addressing-cascading-failures/) [[8]](https://sre.google/sre-book/handling-overload/)、Principles of Chaos Engineering [[9]](https://principlesofchaos.org/)、RFC 5861 陈旧缓存兜底 [[12]](https://datatracker.ietf.org/doc/html/rfc5861) 与 FinOps Framework [[20]](https://www.finops.org/framework/)，借助 `tools/check_book.py`、`tools/arith.py` 与季度 2% 金丝雀 Game Day 让 264 项检查持续执行。

![全书五大阶段各收 48 项正文 Runbook，加两篇索引卷共 264 项检查](assets/21-edge-runbook-index/fig-01.svg)

图 1 汇总了全书各阶段的 Runbook 与配图规模分布，各章定位如下：

| 章节 | 核心产出 | 适用角色 |
|---|---|---|
| 第 1 章 · 统计核对 | 五阶段规模表与仓库实时复算脚本 | 全体读者 |
| 第 2 章 · 场景反查 | P0 止血、上线评审、成本审计、季度演练四类反查表 | 值班 SRE / 架构师 / FinOps |
| 第 3 章 · 240 项总表 | `EDGE-01..20` 全量 240 项检查项与动作映射 | 边缘与端侧工程团队 |
| 第 4 章 · 案例全库 | 26 篇次公开一手案例 + 21 组机制示意推演 | 架构评审 / 复盘负责人 |
| 第 5 章 · 跨篇故障链 | 3 条端到端边缘级联故障链与截断闸门 | 边缘总控 / 灾备负责人 |
| 第 6 章 · 治理 Runbook | 本篇 12 项机械化巡检与演练清单（`- [ ]`） | SRE 负责人 / 平台团队 |
| 第 7 章 · 延伸与参考 | 12 本 SRE 兄弟书导航 + 20 条精选一手文献 | 跨领域检索与查源 |

---

## 第 1 章 · 索引设计原则与全书统计核对

本索引遵循三条原则。第一，所有规模数字均可由仓库内单条本地命令实时复算，不手工维护死数。第二，第 3 章完整映射全部 240 项正文 Runbook，第 6 章以 `- [ ]` 单列本篇 12 项组织级治理清单，避免与正文重复计数。第三，跨篇复用的公开事故按篇次如实记录并标注原篇锚点。

### 1.1 全书五阶段与索引卷规模核对

| 阶段 | 篇目 | 篇数 | 正文字符数 | 配图 | Runbook | 一手引用 |
|---|---|---:|---:|---:|---:|---:|
| 全球接入与路由 | `EDGE-01..04` | 4 | 137,769 | 36 | 48 | 92 |
| 缓存与源站防线 | `EDGE-05..08` | 4 | 121,226 | 36 | 48 | 81 |
| 边缘计算与流量治理 | `EDGE-09..12` | 4 | 151,625 | 36 | 48 | 84 |
| 端侧与移动韧性 | `EDGE-13..16` | 4 | 177,301 | 36 | 48 | 89 |
| 边缘可观测与经济性 | `EDGE-17..20` | 4 | 171,643 | 36 | 48 | 88 |
| 正文小计 | `EDGE-01..20` | 20 | 759,564 | 180 | 240 | 434 |
| 索引与总览 | `EDGE-00,21,22` | 3 | 实时复算 | 20 | 24 | 40 |
| 全书合计 | `EDGE-00..22` | 23 | 实时复算 | 200 | 264 | 474 |

单篇正文字符覆盖 `27,582`（`EDGE-05`）至 `47,613`（`EDGE-12`），以上字符数为初版基线，修订后的实时规模以下节复算脚本输出为准。全部 20 份 `calc/01..20.py` 与 `tools/arith.py` 均通过 `--selftest`。

### 1.2 仓库根目录实时复算验证命令

```bash
python3 - <<'EOF'
import pathlib, re
ch = fg = rb = rf = 0
for p in sorted(pathlib.Path("book").glob("[0-9][0-9]-*.md")):
    nn, t = int(p.name[:2]), p.read_text(encoding="utf-8")
    rb += len(re.findall(r"^- \[ \] ", t, re.M))
    fg += len(re.findall(r"!\[[^\]]*\]\(assets/[^)]+\)", t))
    if nn <= 20:
        ch += len(t)
        rp = re.split(r"^## 参考文献\s*$", t, 1, flags=re.M)
        rf += len(re.findall(r"^\[\d+\]\s+", rp[1], re.M)) if len(rp) > 1 else 0
fg += len(re.findall(r"!\[[^\]]*\]\(assets/[^)]+\)", pathlib.Path("book/README.md").read_text(encoding="utf-8")))
print(f"Body20: {ch:,} chars, {rf} refs | BookAll: {fg} SVGs, {rb} Runbooks")
EOF
```

---

## 第 2 章 · 四类高频现场 30 秒快速反查表

![四类边缘高频现场（P0 止血 / 上线评审 / 成本审计 / 季度演练）反查矩阵](assets/21-edge-runbook-index/fig-02.svg)

| 现场异常信号 / 任务目标 | 首选直达篇目 | 优先核验的 Runbook 焦点 | 同步校验公式（`tools/arith.py`） |
|---|---|---|---|
| 单国/单运营商白屏、全局大盘却全绿 | [EDGE-17](./17-global-rum-synthetic-observability.md)、[EDGE-01](./01-anycast-bgp-edge-ingress.md) | W3C NEL 隔离接收域名、国家×ASN 切片、住宅拨测 | `rum_bias`、`simpson_mask` |
| 主 CDN 全局 `503` 或 BGP 撤回需整网逃逸 | [EDGE-02](./02-dns-global-traffic-routing.md)、[EDGE-03](./03-multi-cdn-orchestration.md)、[EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | 独立权威 DNS `TTL <= 60 s`、备商保温、阶梯切流 | `dns_ttl_drain`、`pop_spill` |
| 源站回源 QPS 突然暴涨 5–50 倍 | [EDGE-05](./05-multi-tier-cache-origin-shield.md)、[EDGE-06](./06-cache-key-vary-poisoning.md)、[EDGE-07](./07-request-coalescing-thundering-herd.md)、[EDGE-08](./08-global-purge-cache-invalidation.md) | Cache Key 白名单、请求折叠、Origin Shield、抖动刷新 | `origin_amp`、`vary_card`、`herd_collapse` |
| 移动端弱网高卡顿、接口重试把边缘压垮 | [EDGE-13](./13-mobile-weak-network-resilience.md)、[EDGE-14](./14-client-retry-backoff-degradation.md)、[EDGE-16](./16-offline-first-sync-conflict.md) | 退避抖动与重试预算、端侧熔断、离线同步限速 | `mobile_loss_tput`、`retry_amp`、`sync_queue_drain` |
| 客户端发版崩溃或老版本长尾协议不兼容 | [EDGE-15](./15-client-release-hotfix-longtail.md)、[EDGE-09](./09-edge-compute-isolate-wasm.md) | 分阶段放量最小样本、30 s 位图熔断、Safe Mode、Protobuf 兼容 | `rollout_sample`、`longtail_compat` |
| 音视频首帧慢、晚高峰卡顿或 DDoS/WAF 误杀 | [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md)、[EDGE-12](./12-streaming-media-edge-delivery.md)、[EDGE-04](./04-edge-tls-quic-http3.md) | XDP 限速、WAF 影子灰度、LL-HLS ABR、QUIC 回退 | `ddos_drop_cap`、`abr_rebuffer`、`handshake_rtt` |
| CDN 95 计费突发暴涨、日志或回源出口费失控 | [EDGE-18](./18-edge-log-pipeline-sampling-cost.md)、[EDGE-19](./19-cdn-95th-billing-egress-finops.md) | 30 h 削顶卸荷、R2/B2 零出口源站、Zstd 分层动态采样 | `billing_95th`、`log_egress_cost` |

---

## 第 3 章 · 全书 240 项正文 Runbook 总表（EDGE-01..20）

以下五个分表忠实映射全书 20 篇正文末章的全部 240 项验收与排障条目（每篇精确 12 项），支持按篇号直达原篇获取完整可执行命令块与阈值推导。


### 3.1 阶段 1：全球接入与路由（EDGE-01..04，共 48 项）

| 篇目 | 编号 | 检查项与核心验收要点 |
|---|---|---|
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | `#1` | 检查项 1 · 核验全球公网路由可见性与吸流区漂移：使用 RIPE Stat API 或… |
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | `#2` | 检查项 2 · 核查 RPKI ROA 状态与 RTR 缓存同步：执行 `birdc sh… |
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | `#3` | 检查项 3 · 校验 BGP 会话、`maximum-prefix` 与策略顺序：执行 `… |
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | `#4` | 检查项 4 · 计划下线前核验 RFC 8326 优雅撤路由与排空水位：下线前先执行 FR… |
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | `#5` | 检查项 5 · 检查健康探针多数决与撤路由震荡频率：查 ExaBGP/BIRD 日志与 `… |
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | `#6` | 检查项 6 · 校验全球与大区活跃 POP 熔断底线：核对全网健康控制面存活节点占比；一旦… |
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | `#7` | 检查项 7 · 排查 POP 内 ECMP 抖动与 TCP RST 突增：在边缘主机跑 `… |
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | `#8` | 检查项 8 · 校验 XDP / Maglev 查表一致性与双槽代转健康度：执行 `bpf… |
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | `#9` | 检查项 9 · 核查 QUIC Connection ID 路由与 UDP 降级比例：观测… |
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | `#10` | 检查项 10 · 核算单 POP 过载水位与非对称溢出安全裕度：采集全区各 POP 实时带… |
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | `#11` | 检查项 11 · 检查 AS-Path Prepending 与黑洞社区防误配：执行 `v… |
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | `#12` | 检查项 12 · 核验带外管理通道独立性与应急回滚可达性：重大 BGP 变更前，实测经独立… |
| [EDGE-02](./02-dns-global-traffic-routing.md) | `#1` | 检查项 1 · 核验多视角解析与真实剩余 TTL：向本地 ISP、`8.8.8.8`、`1… |
| [EDGE-02](./02-dns-global-traffic-routing.md) | `#2` | 检查项 2 · 校验预降 TTL 与双活排空水位：迁移前用 `dig @<auth_ns>… |
| [EDGE-02](./02-dns-global-traffic-routing.md) | `#3` | 检查项 3 · 审计权威 QPS 增幅与速率配额水位：核查托管权威 QPS 与 `REFU… |
| [EDGE-02](./02-dns-global-traffic-routing.md) | `#4` | 检查项 4 · 拨测 EDNS0 ECS 双栈回显与作用域聚合：执行 `dig @<aut… |
| [EDGE-02](./02-dns-global-traffic-routing.md) | `#5` | 检查项 5 · 量化 DoH 与无 ECS 公共递归跨区错配：在 RUM 中核对客户端出… |
| [EDGE-02](./02-dns-global-traffic-routing.md) | `#6` | 检查项 6 · 核查 SOA 负缓存参数与公共递归定点刷新：执行 `dig @<auth_… |
| [EDGE-02](./02-dns-global-traffic-routing.md) | `#7` | 检查项 7 · 核验 RFC 8914 扩展错误码（EDE）快速归因：执行 `dig @8… |
| [EDGE-02](./02-dns-global-traffic-routing.md) | `#8` | 检查项 8 · 逐级校验 DNSSEC 签名链、通配符 NSEC 与回滚门禁：跑 `del… |
| [EDGE-02](./02-dns-global-traffic-routing.md) | `#9` | 检查项 9 · 检查自建递归的 RFC 8767 Serve-Stale 配置：在 Unb… |
| [EDGE-02](./02-dns-global-traffic-routing.md) | `#10` | 检查项 10 · 追踪 CNAME 深度、委托循环与父子胶水一致性：执行 `dig +tr… |
| [EDGE-02](./02-dns-global-traffic-routing.md) | `#11` | 检查项 11 · 核验 RFC 9460 HTTPS/SVCB 与 `A`/`AAAA`… |
| [EDGE-02](./02-dns-global-traffic-routing.md) | `#12` | 检查项 12 · 核查权威商冗余度与带外变更通道独立性：用 `dig +short <zo… |
| [EDGE-03](./03-multi-cdn-orchestration.md) | `#1` | 1. 多源交叉核验单商故障（避免单点探针误报）：同时从至少 3 个独立网络/地区验证故障厂… |
| [EDGE-03](./03-multi-cdn-orchestration.md) | `#2` | 2. 确认权威 DNS 逃逸控制面独立可用：检查当前业务域名的 NS 委托与主备解析器状态… |
| [EDGE-03](./03-multi-cdn-orchestration.md) | `#3` | 3. 切换前校验源站当前回源水位与余量：在源站监控读取当前实时回源 QPS（`origin… |
| [EDGE-03](./03-multi-cdn-orchestration.md) | `#4` | 4. 锁定自动化门控开关防止人机打架：执行人工紧急切流前，先暂停外部自动性能调优调度器，或… |
| [EDGE-03](./03-multi-cdn-orchestration.md) | `#5` | 5. 验证断言安全规则防全摘黑洞：核对多商安全规则配置（例如 `aws route53-r… |
| [EDGE-03](./03-multi-cdn-orchestration.md) | `#6` | 6. 执行带冷缓存保护的阶梯切流或温热直切：检查备商常驻流量占比与命中率：若备商常驻流量… |
| [EDGE-03](./03-multi-cdn-orchestration.md) | `#7` | 7. 跟踪 DNS TTL 排空与 ISP 长尾残留：切流下发后每 30 s 抽查公共递归… |
| [EDGE-03](./03-multi-cdn-orchestration.md) | `#8` | 8. 核查动态多 CDN 控制器防震荡参数：巡检自动调度器的配置与过去 24 小时权重变更… |
| [EDGE-03](./03-multi-cdn-orchestration.md) | `#9` | 9. 每日自动化核验跨商配置与证书语义一致：对所有接入 CDN 分别直连发同一组带不同 Q… |
| [EDGE-03](./03-multi-cdn-orchestration.md) | `#10` | 10. 强制错峰发布跨商边缘规则与 VCL/Worker 变更：检查 CI/CD 发布流水… |
| [EDGE-03](./03-multi-cdn-orchestration.md) | `#11` | 11. 监控多商 95 峰值水位与保底突发预警：每日拉取各 CDN 商当月累计 5 分钟采… |
| [EDGE-03](./03-multi-cdn-orchestration.md) | `#12` | 12. 季度执行带真流量的单商逃逸演练：每季度在业务平峰窗对单个非核心区域执行一次「主商权… |
| [EDGE-04](./04-edge-tls-quic-http3.md) | `#1` | 1. 核查边缘证书算法与服务端首飞字节是否触碰 QUIC 3,600 B 防放大上限：运行… |
| [EDGE-04](./04-edge-tls-quic-http3.md) | `#2` | 2. 核查 TLS 会话复用率与跨节点 STEK 密钥环一致性：从边缘监控拉取 `tls_… |
| [EDGE-04](./04-edge-tls-quic-http3.md) | `#3` | 3. 验证票据密钥零落盘与前向保密轮换周期：检查边缘节点 `ssl_session_tic… |
| [EDGE-04](./04-edge-tls-quic-http3.md) | `#4` | 4. 巡检 0-RTT 防重放白名单与 `425 Too Early` 行为：用支持 TL… |
| [EDGE-04](./04-edge-tls-quic-http3.md) | `#5` | 5. 清查证书吊销策略与 OCSP Must-Staple 残留风险：检查现网证书是否仍带… |
| [EDGE-04](./04-edge-tls-quic-http3.md) | `#6` | 6. 验证 HTTP/3 端到端连通性与 `Alt-Svc` / `HTTPS` DNS… |
| [EDGE-04](./04-edge-tls-quic-http3.md) | `#7` | 7. 监测公网 UDP 443 拦截率与 HTTP/3 降级回退 P95：在 RUM 看板… |
| [EDGE-04](./04-edge-tls-quic-http3.md) | `#8` | 8. 排查边缘节点 UDP/QUIC 内核丢包与 GSO/BPF 卸载状态：在自建边缘节点… |
| [EDGE-04](./04-edge-tls-quic-http3.md) | `#9` | 9. 核查边缘到源站长连接池复用率（防回源二次握手税）：在边缘代理监控统计 `origin… |
| [EDGE-04](./04-edge-tls-quic-http3.md) | `#10` | 10. 验证 Keyless SSL 远端签名通道延迟与冗余度（如启用）：测量边缘 POP… |
| [EDGE-04](./04-edge-tls-quic-http3.md) | `#11` | 11. 演练 24 小时紧急全量证书轮换（防 CA 批量吊销）：每半年在预发或单边缘域名执… |
| [EDGE-04](./04-edge-tls-quic-http3.md) | `#12` | 12. 审计 QUIC `quic_retry` 地址验证开关对握手延迟的副作用：检查边缘… |


### 3.2 阶段 2：缓存与源站防线（EDGE-05..08，共 48 项）

| 篇目 | 编号 | 检查项与核心验收要点 |
|---|---|---|
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | `#1` | 1. 区分 CHR 与 BHR 双指标定界回源放大类型：从边缘监控同时拉取过去 1 小时全… |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | `#2` | 2. 分层剥离 L1 POP 与 L2 Origin Shield 命中归因：对疑似回源飙… |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | `#3` | 3. 核查 Origin Shield 活跃状态与双区兜底路径：确认所有边缘 POP 当前… |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | `#4` | 4. 审计 `CDN-Cache-Control` 与浏览器 `Cache-Control… |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | `#5` | 5. 检查边缘缓存准入策略与一次性对象污染占比：在自建边缘节点检查 NGINX `prox… |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | `#6` | 6. 每日巡检边缘节点 NVMe SMART 擦写度与实际 DWPD：在自建边缘节点采集闪… |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | `#7` | 7. 监测边缘内存热区与磁盘读 IO 分层比例：检查单节点 `iostat -x 1 5`… |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | `#8` | 8. 验证大对象 Range 请求切片对齐与 `Transfer-Encoding` 合规… |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | `#9` | 9. 排查意外破坏可缓存性的源站响应头泄漏：对回源日志中 `MISS`/`BYPASS`… |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | `#10` | 10. 校验 Origin Shield 与源站之间的连接复用与超时梯度：核对三层超时配置… |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | `#11` | 11. 评估长尾冷资产接入持久化 L3 缓存的盈亏平衡：统计 30 天内从源站云对象存储重… |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | `#12` | 12. 定期演练 Origin Shield 降级切换与本地 L1 兜底验证：每季度在非高… |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | `#1` | 1. 量化排查查询参数导致的缓存键基数爆炸：在边缘实时日志抽样过去 10 分钟 `MISS… |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | `#2` | 2. 审计全站响应的 `Vary` 头黑名单（阻断碎片化）：对核心域名 Top 50 路径… |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | `#3` | 3. 验证 `Accept-Encoding` 边缘归一化是否生效：先用真实 `GET`… |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | `#4` | 4. 主动探测未键控代理头投毒面（`X-Forwarded-Host` 等）：仅在预发环境… |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | `#5` | 5. 检查 Fat GET 与未键控参数反射风险：在预发或已确认入键的隔离参数上分别发送带… |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | `#6` | 6. 排查错误状态码缓存投毒（CPDoS）配置：检查 CDN 与自建 NGINX 的 `p… |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | `#7` | 7. 主动验证 Web Cache Deception 路径与扩展名防线：先携带测试会话… |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | `#8` | 8. 核查认证响应与 `Set-Cookie` 严防入池规则：在边缘日志中检索所有同时满足… |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | `#9` | 9. 应急抗 DDoS 缓存规则变更前的三项红线复核：在遭遇流量攻击准备紧急加严边缘缓存规… |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | `#10` | 10. 检查动静域名 Cookie 作用域隔离：对主站登录或会话接口核对响应中的 `Set… |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | `#11` | 11. 开启 RFC 9211 `Cache-Status` 或安全诊断头并做最小暴露控制… |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | `#12` | 12. 发现缓存投毒或私有串号后的 5 分钟标准止血动作：按顺序执行：1）冻结或回滚触发误… |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | `#1` | 1. 确认热点路径是否启用 L1+L2 两级请求合并：在中心源站访问日志按 1 秒窗口聚合… |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | `#2` | 2. 主动压测验证边缘请求合并与 RFC 9211 `collapsed` 状态：先确认测… |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | `#3` | 3. 快速定位「源站很快但边缘 P99 线性放大」的请求串行化故障：挑一条慢接口固定单边缘… |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | `#4` | 4. 审计 Varnish / Fastly 内置防串行规则是否被自定义 VCL 误覆盖… |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | `#5` | 5. 核查 NGINX `proxy_cache_lock` 与后台更新的成对配置：执行… |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | `#6` | 6. 验证 `stale-while-revalidate` 是否真实异步生效（排查 `s… |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | `#7` | 7. 核查批量对象的周期性锯齿回源脉冲（诊断齐步过期）：在监控面板查看源站 QPS 过去… |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | `#8` | 8. 核查 `stale-if-error` 分级清单（防漏配与防误配）：对核心读路径与交… |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | `#9` | 9. 演练验证源站 503 时的边缘陈旧续命是否真有效：在预发环境对已缓存热页构造源站强制… |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | `#10` | 10. 检查热点 404 缺失路径与 5xx 负缓存约束：在源站日志按状态码筛选过去 10… |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | `#11` | 11. 监控源站回源连接池与边缘回源并发上限：检查边缘向源站池配置的并发连接上限与超时参数… |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | `#12` | 12. 线上突发回源惊群的 3 分钟止血顺序：1）先检查边缘监控区分「单热点过期惊群」「批… |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | `#1` | 1. 核查内容更新后「Purge 返回成功但用户仍看旧页」的四大根因：固定单个边缘 IP… |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | `#2` | 2. 排查 `Surrogate-Key` / `Cache-Tag` 长度超限静默截断… |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | `#3` | 3. 检查对外响应是否泄露内部 `Surrogate-Key` / `Cache-Tag`… |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | `#4` | 4. 审计自建 Varnish 的 Ban List 堆积与 Ban Lurker 健康度… |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | `#5` | 5. 核对前端静态资产是否真正启用了内容哈希 + `immutable`：分别检查入口 H… |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | `#6` | 6. 检查对象存储与前端 CI/CD 是否存在误删旧版资产隐患：审查前端构建部署流水线脚本… |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | `#7` | 7. 核查发布期 404 白屏是否被边缘长负缓存锁死：对刚发布的新资产 URL 探测状态码… |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | `#8` | 8. 审计 Purge 控制面调用频率与队列堆积：查询过去 24 小时 CDN Purge… |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | `#9` | 9. 审计 `Purge All` 权限边界与误操作约束：列举所有持有 CDN API T… |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | `#10` | 10. 验证多商 CDN 环境下跨商 Purge 编排同步率：对同时挂在多家 CDN 上的… |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | `#11` | 11. 演练合规紧急下架（Hard Purge）的全球端到端 P99 生效时长：在预发隔离… |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | `#12` | 12. 误发全站 `Purge All` 引发源站回源过载时的 3 分钟应急止血：按顺序执… |


### 3.3 阶段 3：边缘计算与流量治理（EDGE-09..12，共 48 项）

| 篇目 | 编号 | 检查项与核心验收要点 |
|---|---|---|
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | `#1` | 1. 区分「CPU Time 超限」与「Wall-Clock 超时」两类报错：在边缘实时日… |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | `#2` | 2. 本地复现并量化边缘函数内存峰值与流式改造验证：用本地 `workerd` / `wr… |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | `#3` | 3. 静态代码扫描排查「未关闭 `fetch()` 响应体」内存与流泄露：在边缘函数代码库… |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | `#4` | 4. 审计边缘函数串行 `await` 与出站并发分批瓶颈：检查 `src/` 中是否存在… |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | `#5` | 5. 验证递归回环上限（`X-Edge-Hops`）是否真实生效：向预发边缘端点手工注入超… |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | `#6` | 6. 扫描 V8 Isolate 模块顶层作用域排查跨请求串号风险：检查所有边缘脚本顶层… |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | `#7` | 7. 核查边缘函数冷启动占比与跨区 P99 尾延迟毛刺：对冷门地区 POP 连续发 5 次… |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | `#8` | 8. 检查代码包体积与运行时硬配额余量：构建产物后统计未压缩打包体积（如 Cloudfla… |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | `#9` | 9. 排查边缘正则与 JSON 解析的 CPU 热点输入：用包含 `500 KiB` 嵌套… |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | `#10` | 10. 审计边缘出站目标域名白名单（防 SSRF 与意外回源循环）：检查边缘代码中所有动态… |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | `#11` | 11. 核查边缘计算平台多租户安全与计时边界假设：若边缘函数运行加密签名、敏感令牌比对或自… |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | `#12` | 12. 线上突发 1102/OOM 或递归风暴时的 3 分钟应急止血：按顺序执行：1）在边… |
| [EDGE-10](./10-edge-state-kv-consistency.md) | `#1` | 1. 审计边缘 KV 写入频率与 `429` 同键写冲突：在边缘状态监控按 Key 维度统… |
| [EDGE-10](./10-edge-state-kv-consistency.md) | `#2` | 2. 排查「刚写入新键异地却读到 `null`」的负缓存陷阱：跨两个不同洲的边缘节点先后执… |
| [EDGE-10](./10-edge-state-kv-consistency.md) | `#3` | 3. 定位单一 Durable Object / Actor 热点排队过载：按对象实例 I… |
| [EDGE-10](./10-edge-state-kv-consistency.md) | `#4` | 4. 核查 Durable Object 是否存在违背 Input/Output Gate… |
| [EDGE-10](./10-edge-state-kv-consistency.md) | `#5` | 5. 主动验证区域只读副本的 Read-Your-Writes（RYW）会话一致性：向预发… |
| [EDGE-10](./10-edge-state-kv-consistency.md) | `#6` | 6. 核对跨洲强一致写路径的物理 RTT 预算：用跨洲拨测对比关键写接口实测 P50/P9… |
| [EDGE-10](./10-edge-state-kv-consistency.md) | `#7` | 7. 审计边缘 Feature Flag 灰度发布是否存在跨 POP 横跳：在灰度切换后… |
| [EDGE-10](./10-edge-state-kv-consistency.md) | `#8` | 8. 检查边缘 KV 不可达时的降级兜底演练（防 2025-06-12 类共模故障）：在预… |
| [EDGE-10](./10-edge-state-kv-consistency.md) | `#9` | 9. 核查边缘 KV 键大小、值体积与命名空间配额余量：定期审计写入 KV 的最大 Key… |
| [EDGE-10](./10-edge-state-kv-consistency.md) | `#10` | 10. 检查区域只读副本的复制滞后（Replication Lag）告警阈值：监控各区域边… |
| [EDGE-10](./10-edge-state-kv-consistency.md) | `#11` | 11. 区分「无状态配置只读存储」与「可写业务状态」的存储选型评审：对每个新接入边缘计算的… |
| [EDGE-10](./10-edge-state-kv-consistency.md) | `#12` | 12. 线上突发边缘 KV 区域/全局故障时的 3 分钟应急止血：按顺序执行：1）核对云商… |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | `#1` | 核验边缘与源站代理的 HTTP/2 Rapid Reset（CVE-2023-44487）… |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | `#2` | 区分 HTTP/2 Rapid Reset 协议打击与普通 L7 应用洪峰 |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | `#3` | 强制所有自定义 WAF 正则通过 CI 线性复杂度门禁并锁定无回溯引擎 |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | `#4` | 所有托管规则大版本升级、OWASP CRS 偏执度上调与新拦截规则先跑满 7 天影子模式 |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | `#5` | 用 POSIX `awk` 一键聚合过去 1 小时 `403` 拦截的 Top 规则 ID… |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | `#6` | 自动化探测原生 App API 与第三方支付 Webhook 是否被浏览器挑战误伤 |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | `#7` | 核查 Verified Bots 白名单与己方合成拨测放行状态 |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | `#8` | 对高危认证与短信写接口部署“边缘预分片滑动窗口 + 源站硬令牌桶”双层限速 |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | `#9` | 定期从非白名单外部主机渗透测试源站公网 IP 防绕过 |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | `#10` | 监控 Anycast 区域 POP 局部带宽水位并按季度演练 BGP 热点泄洪 |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | `#11` | 校验大文件上传与媒体流路由已设置正文扫描字节上限 |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | `#12` | 演练独立控制面的“1 分钟 WAF 规则紧急降级与回滚” |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | `#1` | 核验多码率 ABR 阶梯的 IDR 关键帧起始与分片时长对齐 |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | `#2` | 核查 HLS 与 DASH 已统一至 CMAF 单份 `.m4s` 媒体路径 |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | `#3` | 开播前自动跑通 LL-HLS 清单合规与 `PART-TARGET` RTT 底线校验 |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | `#4` | 验证直播分片与实时清单的 `Cache-Control` 与负缓存 TTL 严格分轨 |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | `#5` | 核验 LL-HLS `_HLS_msn` / `_HLS_part` 阻塞清单请求已被边缘… |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | `#6` | 验证大文件边缘固定块 Slice 缓存与 `206 Partial Content` /… |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | `#7` | 审计 NGINX 大文件 `slice` 配置，确认未混用 `proxy_cache_ba… |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | `#8` | 杜绝同名原地覆盖大文件并校验 `If-Range` 跨版本防拼错 |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | `#9` | 按边缘 POP 与 Shield 两级统计回源折叠比与打包机带宽水位 |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | `#10` | 定位移动弱网画质锯齿震荡与“缓存命中差诱发假测速” |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | `#11` | 针对可预测的头部大文件与新版本热更执行低谷期区域预热 |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | `#12` | 演练赛事直播“1 分钟 LL-HLS 降级为标准短切片 HLS + 码率削峰”预案 |


### 3.4 阶段 4：端侧与移动韧性（EDGE-13..16，共 48 项）

| 篇目 | 编号 | 检查项与核心验收要点 |
|---|---|---|
| [EDGE-13](./13-mobile-weak-network-resilience.md) | `#1` | 校验边缘域名已同时发布 RFC 9460 `HTTPS`（TYPE65）DNS 记录与双栈… |
| [EDGE-13](./13-mobile-weak-network-resilience.md) | `#2` | 核验边缘接入点完整支持 HTTP/3（QUIC）握手与回落兼容性 |
| [EDGE-13](./13-mobile-weak-network-resilience.md) | `#3` | 在边缘四层负载均衡核实 QUIC Connection ID 一致性路由配置 |
| [EDGE-13](./13-mobile-weak-network-resilience.md) | `#4` | 在双端（iOS/Android）弱网回归中实测 Wi-Fi ↔ 5G 切换恢复耗时 |
| [EDGE-13](./13-mobile-weak-network-resilience.md) | `#5` | 模拟 IPv6 静默黑洞验证客户端 Happy Eyeballs v2/v3 竞速生效 |
| [EDGE-13](./13-mobile-weak-network-resilience.md) | `#6` | 探测移动蜂窝/VPN 隧道路径 MTU 并核验 QUIC `1,200 B` 安全基底 |
| [EDGE-13](./13-mobile-weak-network-resilience.md) | `#7` | 模拟 Captive Portal 认证劫持，验收 App 不误报 TLS 证书崩溃且不触… |
| [EDGE-13](./13-mobile-weak-network-resilience.md) | `#8` | 验证边缘上传网关的 tus 1.0.0 `OPTIONS`/`HEAD`/`PATCH`… |
| [EDGE-13](./13-mobile-weak-network-resilience.md) | `#9` | 用 Linux `tc netem`（或 iOS Network Link Conditi… |
| [EDGE-13](./13-mobile-weak-network-resilience.md) | `#10` | 核查移动端前后台上行队列隔离，防后台上传自造 Bufferbloat |
| [EDGE-13](./13-mobile-weak-network-resilience.md) | `#11` | 核验核心移动端 API 已开启 RFC 7932 Brotli 压缩并检查响应体积预算 |
| [EDGE-13](./13-mobile-weak-network-resilience.md) | `#12` | 在端侧 RUM 埋点按网络切换、IP 族、协议与错误阶段分维度监控长尾 |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | `#1` | 全局链路审计：绘制端到端重试配置表，清除中间层嵌套重试 |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | `#2` | 核验边缘网关与客户端均已启用比例重试预算（`<= 10%–20%`） |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | `#3` | 审计所有写接口（`POST` 下单/支付/领券）的 `Idempotency-Key` 端… |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | `#4` | 验证端侧退避使用真随机源 Full Jitter 且绝不自动重试非瞬态 `4xx` |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | `#5` | 核验边缘 `429`/`503` 响应携带标准 `Retry-After` 头且客户端优先… |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | `#6` | 确认客户端自适应节流（`K = 2`）把业务 `4xx` 视为正常响应且把 `500` 计… |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | `#7` | 校验移动端熔断器与操作系统切网事件联动 |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | `#8` | 审计所有 Hedged Requests 配置，严守 P95 触发延迟与 `<= 5%`… |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | `#9` | 校验边缘只读首屏接口已配置 RFC 5861 `stale-if-error` 且静态预渲… |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | `#10` | 季度混沌演练：“源站强返 `503` 两分钟后突然放开”，验收零自激过载恢复 |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | `#11` | 核验浏览器 Service Worker 离线兜底脚本不缓存错误页/登录页且版本清理干净 |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | `#12` | 在边缘与端侧 RUM 埋点分离统计“原始请求”与“重试请求”及“本地节流拒绝” |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | `#1` | 核验 iOS/Android 商店发布管线默认启用分阶段放量，禁止一键 100% 直发 |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | `#2` | 核查客户端灰度分桶算法具备确定性、跨实验加盐正交与单调递增特性 |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | `#3` | 依据基线崩溃率校验各灰度阶段的最小停留样本量与观测时长 |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | `#4` | 在 CI 中开启 Protobuf/OpenAPI/GraphQL 破坏性变更门禁，锁死长… |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | `#5` | 校验移动端反序列化层安全容忍未知字段与未知枚举值 |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | `#6` | 审计边缘版本号分流与 `Deprecation` / `Sunset` / `426` 退… |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | `#7` | 演练响应头位图 Kill Switch，验证 30 秒内精准关闭高危新功能 |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | `#8` | 混沌演练客户端“通过 Schema 但引发逻辑闪退的坏配置”与启动连续崩溃 Safe Mo… |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | `#9` | 校验跨端 JS OTA（如 Expo EAS Update）严格绑定 `runtimeVe… |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | `#10` | 审计 Web SPA 部署脚本，移除静态资源 `--delete` 并配置 `>= 7… |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | `#11` | #11 核验边缘 `/assets/*` 缺失返回纯净且不被缓存的 `404`（不含 `i… |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | `#12` | 核查 Service Worker 更新流程未盲目强切旧版活标签页缓存 |
| [EDGE-16](./16-offline-first-sync-conflict.md) | `#1` | 核验 Web 端已申请 `StorageManager.persist()` 且写前检查… |
| [EDGE-16](./16-offline-first-sync-conflict.md) | `#2` | 审计移动端 SQLite 启动参数与短读事务纪律，验证无 `-wal` 膨胀泄漏 |
| [EDGE-16](./16-offline-first-sync-conflict.md) | `#3` | 校验本地业务表变更与 Outbox 队列写入处于同一 ACID 事务内 |
| [EDGE-16](./16-offline-first-sync-conflict.md) | `#4` | 压测“10 万级模拟终端同时从离线恢复联网”，验证去重压缩与 Full Jitter 削峰… |
| [EDGE-16](./16-offline-first-sync-conflict.md) | `#5` | 混沌测试 Outbox 队头阻塞（HOL）免疫能力 |
| [EDGE-16](./16-offline-first-sync-conflict.md) | `#6` | 核验批量同步接口逐条幂等与部分成功语义 |
| [EDGE-16](./16-offline-first-sync-conflict.md) | `#7` | 校验端侧同步引擎正确响应边缘 `429`/`503 + Retry-After` 背压 |
| [EDGE-16](./16-offline-first-sync-conflict.md) | `#8` | 真机改时钟演练：将手机系统时间手动拨快/拨慢 10 分钟，验证零静默覆盖 |
| [EDGE-16](./16-offline-first-sync-conflict.md) | `#9` | 核验 `If-Match` 乐观锁客户端正确处理 `412 Precondition Fa… |
| [EDGE-16](./16-offline-first-sync-conflict.md) | `#10` | 核查 CRDT 协作文档的墓碑体积监控与定期快照压缩（Compaction）任务 |
| [EDGE-16](./16-offline-first-sync-conflict.md) | `#11` | 审计移动端后台同步框架配置，避免耗电被 OS 强杀或丢失离线任务 |
| [EDGE-16](./16-offline-first-sync-conflict.md) | `#12` | 在 Safari 7 天未交互与低存储测试场景下，验证用户端“待同步未落云”明确视觉警示 |


### 3.5 阶段 5：边缘可观测与经济性（EDGE-17..20，共 48 项）

| 篇目 | 编号 | 检查项与核心验收要点 |
|---|---|---|
| [EDGE-17](./17-global-rum-synthetic-observability.md) | `#1` | 核验主站、核心二级路由及独立静态域名已正确下发 `Report-To` 与 `NEL`，且… |
| [EDGE-17](./17-global-rum-synthetic-observability.md) | `#2` | 核验所有独立静态 CDN 域名按白名单下发 `Timing-Allow-Origin` 与… |
| [EDGE-17](./17-global-rum-synthetic-observability.md) | `#3` | 审计 `Server-Timing` 与 RFC 9211 `Cache-Status`… |
| [EDGE-17](./17-global-rum-synthetic-observability.md) | `#4` | 验证 RUM 埋点采用 `visibilitychange`（`hidden`）+ `pa… |
| [EDGE-17](./17-global-rum-synthetic-observability.md) | `#5` | 实测演练同 IP“TLS 握手失败与 503 白屏”及异 IP `dns.address_… |
| [EDGE-17](./17-global-rum-synthetic-observability.md) | `#6` | 审计实时告警规则已下沉至“国家 × 重点 ASN × POP”切片，覆测低采样中度故障与全… |
| [EDGE-17](./17-global-rum-synthetic-observability.md) | `#7` | 校验地区分层采样权重在跨区汇总与单切片内部分位数计算中均无偏还原 |
| [EDGE-17](./17-global-rum-synthetic-observability.md) | `#8` | 校验 LCP 四段归因大盘支持按 `Cache-Status`（Edge HIT / Sh… |
| [EDGE-17](./17-global-rum-synthetic-observability.md) | `#9` | 审计全球合成拨测节点清单，强制包含核心市场住宅宽带 Last-Mile 探针与本地递归 D… |
| [EDGE-17](./17-global-rum-synthetic-observability.md) | `#10` | 核查发布门禁与值班手册，严禁拿 28 天滞后的 Chrome CrUX 当实时告警或灰度拦… |
| [EDGE-17](./17-global-rum-synthetic-observability.md) | `#11` | 分别压测 JS RUM 端侧零重试熔断与 NEL 独立采集网关对浏览器内核批量重试的限流隔离 |
| [EDGE-17](./17-global-rum-synthetic-observability.md) | `#12` | 开展季度“监控漏报盲区”盲测对抗演练（GameDay） |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | `#1` | 实测演练中心日志集群断网 15 分钟，验证主业务代理 P99 延迟与可用性零受影响 |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | `#2` | 验证边缘代理磁盘缓冲独立挂载配额与 `when_full = "drop_newest"`… |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | `#3` | 实测三档水位自动降级与恢复期排空限速，防止二次过载 |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | `#4` | 审计 Prometheus / Loki 全量边缘指标标签基数，清零无界动态标签 |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | `#5` | 注入 10 万条随机 404 扫描 URL 压测路径模板化约束 |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | `#6` | 校验多跳 TraceID 确定性哈希采样一致性 |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | `#7` | 校验分层采样下 `5xx` 100% 召回、单 POP 提档隔离与大故障速率封顶 |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | `#8` | 校验边缘 Zstd 压缩比、批次大小与 CPU 开销平衡 |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | `#9` | 审计跨洲日志传输路径，确保普通全量合规日志就地写入区域对象存储 |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | `#10` | 核验热索引 7 天 TTL、对象存储 23+335 天 Lifecycle 规则与 Par… |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | `#11` | 核验采样权重还原与边缘指标口径一致性 |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | `#12` | 月度可观测 FinOps 成本巡检（守住 3%–5% 上限） |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | `#1` | 核验 95 计费实时 5 分钟超峰计数器与当月自然天数动态联动 |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | `#2` | 核对所有 CDN 合同的 95 计费口径细节（聚合 vs 拆区、出向 vs 双向 Max） |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | `#3` | 实测演练 30 小时溢峰自动切备商卸荷并验证性能门禁优先权 |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | `#4` | 在边缘访问日志中联合 RFC 9211 `Cache-Status` 与 `bytes_s… |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | `#5` | 验收所有静态大库与高频媒体均已启用 Origin Shield / Tiered Cach… |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | `#6` | 审计零出口对象存储的 API 请求费（Class A/B Operations）无隐性失控 |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | `#7` | 审计多 CDN 月度保底承诺进度与边际单价，消除沉没保底与超额罚价 |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | `#8` | 校验多 CDN 权重切流未引发冷缓存回源激增 |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | `#9` | 建立按四大洲拆分的每 TB 边缘总成本周报，聚焦高单价区 ROI |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | `#10` | 验证边缘 2-Hit 防冷尾污染准入、显式缓存有效期与缓存盘命中率提升效果 |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | `#11` | 压测大文件防盗链签名校验（200/403/410 三态）与并发流/速率双封顶 |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | `#12` | 上线每日异常费用熔断告警（防盗刷、死循环重试与配置误改超支） |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | `#1` | 每月核验全网核心 POP 晚高峰静态稳定水位红线（`<= 60%`） |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | `#2` | 季度演练单 POP BGP RFC 8326 优雅排空与 MANRS 出口过滤校验 |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | `#3` | 审计权威 DNS 托管物理隔离性与完整 CNAME 链最小 TTL（`<= 60 s`） |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | `#4` | 验证多商逃逸 CLI / API 凭据与无控制面依赖的隔离操作链路 |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | `#5` | 核查备商常年 `5%–10%` 真实保温底流与配置一致性（TLS / WAF / 回源头） |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | `#6` | 实测 Top-10k 热键清单独立落盘与一键冷缓存预热吞吐 |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | `#7` | 演练中心源站 100% 断连下的 `stale-if-error=86400` 兜底存活 |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | `#8` | 验证边缘双源自动故障转移（Origin Failover）与静态降级快照新鲜度 |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | `#9` | 强制验收所有混沌注入实验已绑定 30 秒自动止损条件（Stop Condition） |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | `#10` | 核对单次混沌演练爆炸半径与月度错误预算红线（`<= 5%` 月预算） |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | `#11` | 演练故障修复后回切主商的慢坡重建防二次过载流程 |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | `#12` | 每次 Game Day 结束后 48 小时内输出无责复盘与隐患整改追踪 |


---

## 第 4 章 · 全书公开事故与机制示意案例全库

![全书案例库覆盖五大标签：公开一手事故与审计报告叠加 21 组算例推演](assets/21-edge-runbook-index/fig-03.svg)

### 4.1 公开一手案例库（26 篇次：公开事故 / 审计报告 / 厂商公告）

| 篇目 | 阶段 | 标签 | 事件 / 报告名称 | 核心教训与机制要点 |
|---|---|---|---|---|
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | 全球接入与路由 | 【公开事故】 | 2022-06-21 Cloudflare 19 座核心机房 BGP 策略重排事故 | 策略顺序错位致站点前缀撤回 |
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | 全球接入与路由 | 【公开事故】 | 2021-10-04 Meta / Facebook 骨干断连与全球 DNS BGP 自动撤路由事故 | 自撤路由与带外控制面循环耦合 |
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | 全球接入与路由 | 【公开事故】 | 2020-07-17 Cloudflare 亚特兰大骨干路由误吸全网流量事故 | 骨干策略变更误导流量至单节点拥塞 |
| [EDGE-02](./02-dns-global-traffic-routing.md) | 全球接入与路由 | 【公开事故】 | Slack DNSSEC 灰度与 24 小时负缓存自锁（2021-09-30） | DNSSEC 验证失败叠加长 SOA 负缓存 |
| [EDGE-02](./02-dns-global-traffic-routing.md) | 全球接入与路由 | 【公开事故】 | Akamai `akamaiedge.net` 映射退化引发全球 SERVFAIL（2021-07-22） | Edge DNS 路由表更新触发大范围解析失败 |
| [EDGE-02](./02-dns-global-traffic-routing.md) | 全球接入与路由 | 【公开事故】 | Cloudflare 1.1.1.1 公共递归全球撤流与 DoH 逃逸对照（2025-07-14） | 公共递归撤流与多解析商冗余对照 |
| [EDGE-02](./02-dns-global-traffic-routing.md) | 全球接入与路由 | 【公开事故】 | Dyn Managed DNS 遭 Mirai DDoS 与 CNAME 间接放大（2016-10-21） | 单权威托管叠加 CNAME 链放大中断 |
| [EDGE-03](./03-multi-cdn-orchestration.md) | 全球接入与路由 | 【公开事故】 | Fastly 2021-06-08 合法客户配置触发全网 85% 报错 | 单 CDN 潜伏缺陷缺乏局部隔离边界 |
| [EDGE-03](./03-multi-cdn-orchestration.md) | 全球接入与路由 | 【公开事故】 | Cloudflare 2023-11-02 PDX-04 断电导致控制面失联 | 控制面隐性单机房依赖与数据面静态稳定 |
| [EDGE-03](./03-multi-cdn-orchestration.md) | 全球接入与路由 | 【公开事故】 | Cloudflare 2025-11-18 Bot Management 特征文件翻倍引发全局 5xx | 特征配置超限触发全局边缘代理报错 |
| [EDGE-04](./04-edge-tls-quic-http3.md) | 全球接入与路由 | 【公开事故】 | Let's Encrypt 2020-02-29 CAA 复检缺陷引发约 300 万证书紧急吊销 | 自动化证书全量轮换能力不可或缺 |
| [EDGE-04](./04-edge-tls-quic-http3.md) | 全球接入与路由 | 【厂商公告】 | Let's Encrypt 2025-08-06 正式关闭 OCSP 服务 | 转向 CRL 与短周期证书，清查 Must-Staple |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | 缓存与源站防线 | 【公开事故】 | Cloudflare 2022-10-25 Tiered Cache 软件缺陷引发近 6 小时 HTTP 530 | 分层缓存上层故障须具备本地降级旁路 |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | 缓存与源站防线 | 【公开事故】 | Valve Steam 商店 2015-12-25 应急缓存误配致约 3.4 万用户串页 | 抗攻击加严缓存规则未排除私有会话页 |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | 缓存与源站防线 | 【公开事件·审计报告】 | USENIX Security 2020 / 2022 对 Alexa Top 5K 的 WCD 实测普查 | 路径解析差异导致的 Web Cache Deception |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | 缓存与源站防线 | 【公开事件·审计报告】 | Facebook NSDI 2013 Memcache Thundering Herd 与 Lease 实测削峰 | 热点缓存过期惊群与租约折叠机制 |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | 缓存与源站防线 | 【公开事件·审计报告】 | Facebook 联合 Firefox 49（`immutable`）与 Chrome 刷新优化 | 内容哈希加 `immutable` 削减 60% 静态回源 |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | 缓存与源站防线 | 【公开事件·审计报告】 | Cloudflare 2024 Coreless Purge 全球多维刷新架构 | 全球多维缓存失效延迟压入 150 ms |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | 边缘计算与流量治理 | 【公开事件·审计报告】 | AWS Firecracker（NSDI 2020）与边缘多租户隔离架构 | 微虚机与 Isolate 的冷启动与隔离权衡 |
| [EDGE-10](./10-edge-state-kv-consistency.md) | 边缘计算与流量治理 | 【公开事故】 | Cloudflare 2025-06-12 Workers KV 底层存储故障致 2 小时 28 分钟中断 | 边缘强依赖中心 KV 引发共模不可用 |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | 边缘计算与流量治理 | 【公开事故】 | 2023 年 10 月 CVE-2023-44487（HTTP/2 Rapid Reset）全球联合披露 | 协议流重置攻击突破传统 L7 速率阈值 |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | 边缘计算与流量治理 | 【公开事故】 | 2019-07-02 Cloudflare 全球 WAF ReDoS 27 分钟全网 502 复盘 | 灾难性回溯正则耗尽全网边缘 CPU |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | 边缘可观测与经济性 | 【公开事故】 | Fastly 2021 年 6 月 8 日全球 CDN 中断（约 49 分钟） | 单商软件缺陷需靠独立多 CDN 跨商逃逸 |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | 边缘可观测与经济性 | 【公开事故】 | Cloudflare 2020-07-17 / 2022-06-21 骨干与 19 机房 BGP 事故 | 全局配置同步下发须改分批灰度与前缀校验 |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | 边缘可观测与经济性 | 【公开事故】 | Cloudflare 2023 年 11 月 2 日控制面与分析平台中断 | 紧急逃逸与数据面运行均不得依赖单商控制面 |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | 边缘可观测与经济性 | 【公开事故】 | Meta（Facebook）2021 年 10 月 4 日全球骨干 BGP 撤回事故 | 逃逸与带外运维通道必须物理隔离故障域 |

### 4.2 机制示意推演库（21 组，均配套 `calc/NN.py` 定量复算）

| 篇目 | 阶段 | 示意推演主题 | 关联定量算术与机制验证 |
|---|---|---|---|
| [EDGE-01](./01-anycast-bgp-edge-ingress.md) | 全球接入与路由 | 区域 4-POP 非对称溢出级联过载与单点探针误撤场景 | 配套 `calc/01.py` 定量推演 |
| [EDGE-02](./02-dns-global-traffic-routing.md) | 全球接入与路由 | 大型促销切流遭遇 TTL 钳制与高 SOA 负缓存叠加的复合故障 | 配套 `calc/02.py` 定量推演 |
| [EDGE-03](./03-multi-cdn-orchestration.md) | 全球接入与路由 | 纯冷备 CDN 紧急逃逸引发源站过载与双商震荡 | 配套 `calc/03.py` 定量推演 |
| [EDGE-04](./04-edge-tls-quic-http3.md) | 全球接入与路由 | 跨节点 STEK 票据密钥失步叠加 RSA 长链引发边缘 CPU 饱和与 2-RTT 退化 | 配套 `calc/04.py` 定量推演 |
| [EDGE-04](./04-edge-tls-quic-http3.md) | 全球接入与路由 | 全局无过滤开启 0-RTT 导致弱网重放重复扣款与 UDP 拦截拉高 P95 | 配套 `calc/04.py` 定量推演 |
| [EDGE-05](./05-multi-tier-cache-origin-shield.md) | 缓存与源站防线 | 单 Origin Shield 绕过叠加 1-Hit 扫描导致源站过载与盘阵磨损 | 配套 `calc/05.py` 定量推演 |
| [EDGE-06](./06-cache-key-vary-poisoning.md) | 缓存与源站防线 | 大促投放叠加 `Vary: User-Agent` 引发回源 13 倍过载与未键控头投毒 | 配套 `calc/06.py` 定量推演 |
| [EDGE-07](./07-request-coalescing-thundering-herd.md) | 缓存与源站防线 | 短 TTL 热点惊群叠加私有接口误走合并引发双线过载 | 配套 `calc/07.py` 定量推演 |
| [EDGE-08](./08-global-purge-cache-invalidation.md) | 缓存与源站防线 | 误发全站 `Purge All` 叠加前端早删旧静态包引发回源与白屏复合故障 | 配套 `calc/08.py` 定量推演 |
| [EDGE-09](./09-edge-compute-isolate-wasm.md) | 边缘计算与流量治理 | 边缘聚合函数漏关响应体、整包解析与无跳数校验叠加 OOM | 配套 `calc/09.py` 定量推演 |
| [EDGE-10](./10-edge-state-kv-consistency.md) | 边缘计算与流量治理 | 误用边缘 KV 存高频库存叠加全局单 Actor 限流引发双线过载 | 配套 `calc/10.py` 定量推演 |
| [EDGE-11](./11-edge-waf-bot-ddos-mitigation.md) | 边缘计算与流量治理 | 分布式住宅代理撞库叠加全站误开 JS 挑战的次生事故 | 配套 `calc/11.py` 定量推演 |
| [EDGE-12](./12-streaming-media-edge-delivery.md) | 边缘计算与流量治理 | 体育赛事 LL-HLS 因 `_HLS_msn` 参数透传与缺失 Shield 引发回源放大 | 配套 `calc/12.py` 定量推演 |
| [EDGE-13](./13-mobile-weak-network-resilience.md) | 端侧与移动韧性 | 早高峰通勤切网、后台日志 Bufferbloat 与整包上传的三重延迟叠加 | 配套 `calc/13.py` 定量推演 |
| [EDGE-14](./14-client-retry-backoff-degradation.md) | 端侧与移动韧性 | 零点大促 2 分钟 DB 抖动被 4 层无抖动重试放大成 45 分钟全局过载 | 配套 `calc/14.py` 定量推演 |
| [EDGE-15](./15-client-release-hotfix-longtail.md) | 端侧与移动韧性 | 未校验远程配置导致大规模终端冷启动连续闪退 | 配套 `calc/15.py` 定量推演 |
| [EDGE-16](./16-offline-first-sync-conflict.md) | 端侧与移动韧性 | 晚高峰区域断网 15 分钟恢复后的 200 万 QPS 离线回放峰值 | 配套 `calc/16.py` 定量推演 |
| [EDGE-17](./17-global-rum-synthetic-observability.md) | 边缘可观测与经济性 | 单国运营商中间盒异常在全局均值大盘下隐身 2 小时 | 配套 `calc/17.py` 定量推演 |
| [EDGE-18](./18-edge-log-pipeline-sampling-cost.md) | 边缘可观测与经济性 | 跨洲日志中心维护经同步通道反向阻塞边缘 POP 主业务 | 配套 `calc/18.py` 定量推演 |
| [EDGE-19](./19-cdn-95th-billing-egress-finops.md) | 边缘可观测与经济性 | 37 小时游戏大补丁分发触发 95 超额与回源激增 | 配套 `calc/19.py` 定量推演 |
| [EDGE-20](./20-edge-chaos-pop-evacuation-drill.md) | 边缘可观测与经济性 | 季度单 POP 摘除与主商阶梯逃逸演练暴露三处隐性耦合 | 配套 `calc/20.py` 定量推演 |

---

## 第 5 章 · 三条跨阶段端到端边缘故障链与截断闸门

### 5.1 故障链 1：路由与控制面失误 → 高 TTL 滞留 → 冷缓存 50 倍回源冲击

![故障链 1：BGP/DNS 误配触发高 TTL 滞留与 50 倍冷回源雪崩](assets/21-edge-runbook-index/fig-04.svg)

Fastly 2021-06-08 [[1]](https://www.fastly.com/blog/summary-of-june-8-outage)、Cloudflare 2022-06-21 [[3]](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/) 与 Meta 2021-10-04 [[5]](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/) 指向同一条全局级联链。当主 CDN 或骨干 BGP 异常时，若权威 DNS 耦合在受损控制面上（如 Cloudflare 2023-11-02 [[4]](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)），或记录 TTL 设为 `3,600 s`，切流 10 分钟后仍有 `83.3%` 流量滞留黑洞。流量涌入平时 0% 命中的冷备商后，又会立即触发 `50 倍` 回源冲击。截断闸门由五项组成：物理独立权威 DNS（`TTL <= 60 s` [[16]](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover.html)）、备商常年 `5%–10%` 保温、Top-10k 热键预热、请求折叠配 Origin Shield，以及 `10% → 30% → 60% → 100%` 阶梯切流。

### 5.2 故障链 2：Cache Key 膨胀 → 无抖动端侧重试风暴 → 跨云回源与 95 计费超支

![跨篇故障链 2：缓存键膨胀叠加无限制端侧重试，如何将小抖动放大成源站与账单双杀](assets/21-edge-runbook-index/fig-05.svg)

URL 追加随机追踪参数或边缘误配 `Vary: User-Agent`（[EDGE-06](./06-cache-key-vary-poisoning.md)）会使命中率从 `98%` 跌至 `60%`。源站变慢后，移动端、边缘与内部服务三层各自重试 `3 次`，最坏放大 `64 倍`（[EDGE-14](./14-client-retry-backoff-degradation.md)）。月底结算时，公有云公网回源出口税（`$0.085/GB` [[19]](https://aws.amazon.com/s3/pricing/)）叠加突破 `36 小时` 削顶线的 95 计费跳变（[EDGE-19](./19-cdn-95th-billing-egress-finops.md)），同步造成源站过载与费用失控。截断闸门由五项组成：白名单 Cache Key、边缘 2-Hit 防冷污准入、端侧带抖动退避与 `<= 10%` 重试预算、Origin Shield 配零出口存储（R2 [[18]](https://developers.cloudflare.com/r2/pricing/)），以及 30 小时 95 削顶自动卸荷。

### 5.3 故障链 3：客户端长尾破坏性发版 → JS RUM 幸存者偏差 → 全局均值监控漏报

![跨篇故障链 3：端侧发版缺长尾兼容叠加监控假绿，如何让单国瘫痪隐身数小时](assets/21-edge-runbook-index/fig-06.svg)

新版本未校验 18 个月老客户端长尾兼容，或下发了引发逻辑闪退的远程配置（[EDGE-15](./15-client-release-hotfix-longtail.md)），导致某占全球 `3%` 流量的国家出现 `15%` 用户白屏。由于 `80%` 失败发生在 JS 执行前，页面内 JS RUM 低估真实故障 `4.2×–4.8×`（[EDGE-17](./17-global-rum-synthetic-observability.md)）；再经全球均值稀释，总大盘可用性仍显示 `99.531%` 绿灯。截断闸门包括：Protobuf 破坏性变更 CI 拦截、启动 Safe Mode 与 30 s 响应头位图 Kill Switch、独立域名 W3C NEL [[15]](https://w3c.github.io/network-error-logging/)、住宅拨测、国家×ASN×POP 切片告警，以及分层日志 `100%` 保留 `5xx`（[EDGE-18](./18-edge-log-pipeline-sampling-cost.md)）。

![全书 20 篇正文核心公开事故与审计报告精选速查（按六大根因分类）](assets/21-edge-runbook-index/fig-07.svg)

![全书 20 篇正文规模均衡分布：五阶段合计 75.96 万字符、434 条一手引用](assets/21-edge-runbook-index/fig-08.svg)

---

## 第 6 章 · 264 项 Runbook 机械化治理与季度演练清单

![将 264 项 Runbook 转化为持续机械门禁的六条组织治理准则](assets/21-edge-runbook-index/fig-09.svg)

- [ ] **#1 建立边缘配置与契约 CI 机械门禁**：将 Cache Key 白名单校验、NGINX/VCL 语法校验、Protobuf/OpenAPI 破坏性变更检查（`buf breaking`）与静态规则门禁接入合并前流水线，防止错误配置直推全球。
- [ ] **#2 为全书 26 条核心算术红线配置线上监控基线联动**：把 `tools/arith.py` 对应的 `TTL <= 60 s`、单 POP 高峰 `<= 60%`、95 削顶 `30 h` 预警、Byte Hit Ratio 突降与切片可用性红线编码为告警规则。
- [ ] **#3 实行多 CDN 备商每日配置一致性与证书自动巡检**：每日自动化比对主备商 TLS 证书到期时间、WAF 规则集、Cache-Control 策略、回源鉴权头与 Origin Shield 开关，确认 `5%–10%` 真实保温底流错误率偏差 `< 0.05%`。
- [ ] **#4 周期性审计隔离逃逸通道与独立权威 DNS 控制面隔离性**：每季度在切断主 CDN 控制台与主云管控平面的跳板机上，实测独立 DNS 逃逸令牌、离线 Top-10k 热键清单与只读降级快照可达性，消除隐性循环依赖。
- [ ] **#5 每周复核四维可观测盲区覆盖率（RUM / NEL / 住宅拨测 / 边缘日志）**：抽检 NEL 独立接收域名、跨域 `Timing-Allow-Origin`、`Server-Timing` 与 RFC 9211 `Cache-Status` [[14]](https://datatracker.ietf.org/doc/html/rfc9211) 完整率，确保 `国家 × Top ASN × POP` 切片覆盖总流量 `>= 95%`。
- [ ] **#6 每周审计边缘日志背压、TSDB 基数与分层动态采样权重**：核对单 POP 磁盘缓冲余量、`100%` 留存 `5xx` 异常与 `1%` 正常请求加权还原精度，拦截未经审批的高基数标签进入时序指标。
- [ ] **#7 每周核算高单价大洲（拉美/中东/新兴区）每 TB 总交付成本**：按大洲拆解带宽单价、AVIF/AV1 渗透率与 Byte Hit Ratio，使媒体压缩与边缘缓存投入优先流向 ROI 高出欧美 `5.6×–8.1×` 的高单价区。
- [ ] **#8 每月 20 日跑多 CDN 保底进度与 95 削顶水位盘点**：对照合同保底量、超额单价与 5 分钟超峰点数，以单周期 `<= 10%` 步长提前平滑修正路由权重，避免月底沉没保底与 36 小时超额罚金。
- [ ] **#9 每季度执行一次小半径单 POP 优雅摘除（RFC 8326）生产 Game Day**：在 `<= 2%` 低谷 POP 上先过静态稳定容量校验，再以 `(65535,0)` 社区 [[10]](https://datatracker.ietf.org/doc/html/rfc8326) 与 MANRS 出口过滤 [[17]](https://manrs.org/) 验证连接平滑排空，识别不兼容 RFC 8326 的运营商 Peer。
- [ ] **#10 每季度演练一次多商阶梯切流与源站断连 `stale-if-error` 生存实验**：强制绑定连续 2 窗口（30 秒）自动熔断止损与 `<= 5%` 月错误预算上限，实测备商预热闸门、双源降级快照与恢复期慢坡回切流程。
- [ ] **#11 每次端侧大版本发布落实最小灰度样本量与 30 秒位图 Kill Switch 演练**：按基线崩溃率核定灰度停留人数与 24 小时周期，并在预发验证坏配置启动连续闪退后自动触发 Safe Mode 回落内置默认配置。
- [ ] **#12 演练与真实事故后 48 小时内完成缺陷整改并同步更新对应 Runbook**：将每次演练暴露的隐性耦合录入缺陷库，在下一次季度 Game Day 回归确认后方算关闭。

---

## 第 7 章 · 12 本 SRE 电子书兄弟篇导航

| 兄弟专著 | 与《SRE-Edge》的职责分界与联动入口 | 在线阅读 |
|---|---|---|
| SRE-RunBook | 全局 SLO/错误预算、应急指挥、变更管理与大规模组织演进总纲（SRE-01..30） | [zyaochen.github.io/sre-runbook](https://zyaochen.github.io/sre-runbook/) |
| SRE-Network | 骨干 BGP/ECMP、内核协议栈、BBR 拥塞控制与丢包微突发底层原理 | [zyaochen.github.io/sre-network](https://zyaochen.github.io/sre-network/) |
| SRE-System | Linux 内核调度、内存回收、页缓存与网卡中断/XDP 底层调优 | [zyaochen.github.io/sre-system](https://zyaochen.github.io/sre-system/) |
| SRE-Data | 中心源站数据库、复制共识、分布式缓存一致性与数据密集型系统设计（含 DATA-23/24） | [zyaochen.github.io/sre-data](https://zyaochen.github.io/sre-data/) |
| SRE-Observability | 全栈日志、指标、链路追踪存储引擎架构与后端告警治理引擎 | [zyaochen.github.io/sre-observability](https://zyaochen.github.io/sre-observability/) |
| SRE-Security | 零信任身份、证书体系、供应链签名、WAF/纵深防御安全基线 | [zyaochen.github.io/sre-security](https://zyaochen.github.io/sre-security/) |
| SRE-Runtime | JVM/Go/Python/Node.js/Rust 服务运行时 GC、协程与尾部延迟治理 | [zyaochen.github.io/sre-runtime](https://zyaochen.github.io/sre-runtime/) |
| SRE-Control | 反馈控制理论、自适应限流、过载保护数学、金丝雀序贯检验与稳态判据 | [zyaochen.github.io/sre-control](https://zyaochen.github.io/sre-control/) |
| SRE-Facility | 数据中心物理供电、制冷、跨洋海缆接入机房与物理故障域隔离 | [zyaochen.github.io/sre-facility](https://zyaochen.github.io/sre-facility/) |
| SRE-AI Infra | GPU 集群网络、推理服务尾延迟、KV Cache 调度与大模型基础设施韧性 | [zyaochen.github.io/sre-ai-infra](https://zyaochen.github.io/sre-ai-infra/) |
| SRE-Platform | IaC 状态爆炸半径、CI/CD 控制面自依赖、多集群舰队与区域冷启动 | [zyaochen.github.io/sre-platform](https://zyaochen.github.io/sre-platform/) |

---

## 参考文献

[1] Fastly. Summary of June 8 Outage (2021) [https://www.fastly.com/blog/summary-of-june-8-outage](https://www.fastly.com/blog/summary-of-june-8-outage)

[2] Cloudflare. Cloudflare Outage on July 17, 2020 (2020) [https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/](https://blog.cloudflare.com/cloudflare-outage-on-july-17-2020/)

[3] Cloudflare. Cloudflare Outage on June 21, 2022 (2022) [https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/)

[4] Cloudflare. Post-mortem on Cloudflare Control Plane and Analytics Outage (2023) [https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/](https://blog.cloudflare.com/post-mortem-on-cloudflare-control-plane-and-analytics-outage/)

[5] Meta Engineering. More Details About the October 4 Outage (2021) [https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/)

[6] Google SRE Book. Chapter 17: Testing for Reliability & DiRT (2016) [https://sre.google/sre-book/testing-reliability/](https://sre.google/sre-book/testing-reliability/)

[7] Google SRE Book. Chapter 22: Addressing Cascading Failures (2016) [https://sre.google/sre-book/addressing-cascading-failures/](https://sre.google/sre-book/addressing-cascading-failures/)

[8] Google SRE Book. Chapter 21: Handling Overload (2016) [https://sre.google/sre-book/handling-overload/](https://sre.google/sre-book/handling-overload/)

[9] Principles of Chaos Engineering Community. Principles of Chaos Engineering (2026) [https://principlesofchaos.org/](https://principlesofchaos.org/)

[10] P. Francois, B. Decraene, C. Pelsser, K. Patel, C. Filsfils (IETF). RFC 8326: Graceful BGP Session Shutdown (2018) [https://datatracker.ietf.org/doc/html/rfc8326](https://datatracker.ietf.org/doc/html/rfc8326)

[11] R. Fielding, M. Nottingham, J. Reschke (IETF). RFC 9111: HTTP Caching (2022) [https://datatracker.ietf.org/doc/html/rfc9111](https://datatracker.ietf.org/doc/html/rfc9111)

[12] M. Nottingham (IETF). RFC 5861: HTTP Cache-Control Extensions for Stale Content (2010) [https://datatracker.ietf.org/doc/html/rfc5861](https://datatracker.ietf.org/doc/html/rfc5861)

[13] J. Iyengar, M. Thomson (IETF). RFC 9000: QUIC Transport Protocol (2021) [https://datatracker.ietf.org/doc/html/rfc9000](https://datatracker.ietf.org/doc/html/rfc9000)

[14] M. Nottingham (IETF). RFC 9211: The Cache-Status HTTP Response Header Field (2022) [https://datatracker.ietf.org/doc/html/rfc9211](https://datatracker.ietf.org/doc/html/rfc9211)

[15] W3C. Network Error Logging (NEL) Specification (2026) [https://w3c.github.io/network-error-logging/](https://w3c.github.io/network-error-logging/)

[16] Amazon Web Services. Configuring DNS Failover in Amazon Route 53 (2026) [https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover.html](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover.html)

[17] Internet Society. MANRS — Mutually Agreed Norms for Routing Security (2026) [https://manrs.org/](https://manrs.org/)

[18] Cloudflare. Cloudflare R2 Object Storage Pricing — Zero Egress Fees (2026) [https://developers.cloudflare.com/r2/pricing/](https://developers.cloudflare.com/r2/pricing/)

[19] Amazon Web Services. Amazon S3 Pricing — Data Transfer & Storage Tiers (2026) [https://aws.amazon.com/s3/pricing/](https://aws.amazon.com/s3/pricing/)

[20] FinOps Foundation. FinOps Framework — Inform, Optimize & Operate Lifecycle (2026) [https://www.finops.org/framework/](https://www.finops.org/framework/)

---

上一篇：[EDGE-20｜边缘可观测与经济性｜全球边缘混沌演练与整网逃逸：单 POP 黑洞、源站断连、多商切流与全冷缓存恢复](./20-edge-chaos-pop-evacuation-drill.md) · [目录](./README.md) · 下一篇：[EDGE-22｜索引｜边缘可靠性算术速查：七组公式、适用条件与复算脚本](./22-edge-arithmetic.md)
