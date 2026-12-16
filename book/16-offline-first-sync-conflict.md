# EDGE-16｜端侧与移动韧性｜端侧离线优先与冲突同步：本地存储配额、断网写入队列回放风暴与弱网状态合并

> 当用户进入地铁隧道、搭乘国际航班或遭遇区域性边缘断联，强在线应用会立刻失效。离线优先（Offline-First / Local-First）架构把本地数据库（SQLite WAL 或 IndexedDB）设为 UI 渲染的唯一真相源，将网络降格为异步同步通道；同时通过剩余磁盘配额守卫与 WAL 短事务防止本地空间失控，通过实体折叠与 Full Jitter 批量回放阻断重连同步脉冲，通过死信隔离消除 Outbox 队头阻塞，并以 `If-Match` 乐观锁、HLC 混合逻辑时钟和定期压缩的 CRDT 防止端侧壁钟静默覆盖数据。
>
> 本文基于 5 个定量模型界定离线优先的工程边界：`64 GiB`（余 `4 GiB`）手机在跨浏览器与 WebView 下的名义配额差异与 `0.80 GiB` 安全工作集上限；SQLite WAL 长读游标泄漏 `60 分钟` 导致的 `90.0×` 空间膨胀（`3.93 MiB` 至 `353.62 MiB`）；`50 万` 终端同时重连的写回放削峰（`2,000,000 req/s` 降至 `1,666.7 req/s`）；手机壁钟偏差下 LWW 的静默丢写概率（$`\sigma = 60\ \mathrm{s}`$、`30 s` 间隔时达 `36.18%`）；以及 CRDT `200,000` 次编辑后的墓碑膨胀（`313.5×`）与纪元快照压缩收益（削减 `99.59%`）。文中公开资料核对于 2026 年 12 月。

## 核心结论

- **本地存储有明确物理边界：先控安全工作集，再防 Safari 7 天驱逐与 SQLite WAL 游标泄漏**：Ink & Switch 提出的 Local-First 架构把本地数据库置于核心位置 [[13]](https://www.inkandswitch.com/local-first/)，但各端运行时都有严格的配额与清理规则。依据 MDN 存储配额文档 [[1]](https://developer.mozilla.org/en-US/docs/Web/API/Storage_API/Storage_quotas_and_eviction_criteria) 与 WebKit 2023 存储策略 [[6]](https://webkit.org/blog/14403/updates-to-storage-policy/)，算例 1 给出了 `64 GiB` 手机上的跨端差异：Chromium 与 Safari 17 浏览器单 Origin 名义配额为 `38.40 GiB`（`60%`）；嵌入 WebView 的原生 App 降至 `9.60 GiB`（`15%`）；Firefox 默认 Best-Effort 仅 `6.40 GiB`（`min(10%, 10 GiB)`）。磁盘吃紧时浏览器会按 LRU 整源清库，Safari 还会清除连续 `7 个使用日` 未交互的非主屏站点脚本存储。生产 Web 应用应在写入前检查 `navigator.storage.estimate()` [[3]](https://developer.mozilla.org/en-US/docs/Web/API/StorageManager/estimate) 并在初始化期申请 `navigator.storage.persist()` [[2]](https://developer.mozilla.org/en-US/docs/Web/API/StorageManager/persist) [[22]](https://web.dev/articles/storage-for-the-web)。原生端使用 SQLite WAL 模式 [[8]](https://www.sqlite.org/wal.html) [[9]](https://www.sqlite.org/pragma.html) [[10]](https://www.sqlite.org/atomiccommit.html) 时须严防长读事务游标泄漏：算例 4 显示阻塞 checkpoint `60 分钟` 会把 `-wal` 从 `3.93 MiB` 撑大 `90.0×` 至 `353.62 MiB`。
- **断网恢复后的 Outbox 回放须按削峰治理：实体折叠、批量打包、Full Jitter 与死信隔离缺一不可**：离线期积压在 IndexedDB [[4]](https://developer.mozilla.org/en-US/docs/Web/API/IndexedDB_API) 或 SQLite Outbox 中的操作，在区域恢复信号时可能同步涌向源站。算例 2 表明，`500,000` 台各积压 `20` 条离线写的设备若在 5 秒内逐条直发，峰值将达 `2,000,000 req/s`。端侧先按实体折叠 `50%` 冗余中间改写并合并为单批幂等请求，再配合 Full Jitter `[0, 60 s]` 或 `[0, 300 s]` 铺展，可将写入口峰值压低 `240×` 至 `1,200×`（仅 `8,333` 或 `1,667 req/s`）。后台调度应交由平台原生框架托管：Web 用 Background Sync API / Workbox [[5]](https://developer.mozilla.org/en-US/docs/Web/API/Background_Synchronization_API) [[7]](https://developer.chrome.com/docs/workbox/modules/workbox-background-sync/)，Android 用 WorkManager [[11]](https://developer.android.com/topic/libraries/architecture/workmanager)，iOS 用 BackgroundTasks [[12]](https://developer.apple.com/documentation/backgroundtasks)。永久性 `4xx` 业务报错须立即剥离进死信表，消除 Outbox 队头阻塞（Head-of-Line Blocking）。
- **禁止用手机壁钟 `Date.now()` 做冲突裁决，应按业务语义选用 `If-Match`、HLC/MVCC 或 CRDT**：算例 3 显示，当弱同步手机时钟存在 $`\sigma = 60\ \mathrm{s}`$ 偏差时，双端相隔 `30 秒` 顺次编辑同一记录采用壁钟 LWW，仍有 `36.18%` 概率发生后写被旧写静默覆盖；即便在 $`\sigma = 5\ \mathrm{s}`$ 的常规 NTP 环境下，`5 秒` 间隔的静默丢失率也达 `23.98%`。分层选型如下：第一，强一致订单、工单与个人资料采用 RFC 9110 §13 `If-Match` ETag 乐观锁，并发冲突由服务端返回 `412 Precondition Failed` 显式暴露 [[17]](https://datatracker.ietf.org/doc/html/rfc9110) [[18]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/If-Match) [[19]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status/412)。第二，多端笔记与结构化卡片采用混合逻辑时钟（HLC [[21]](https://cse.buffalo.edu/tech-reports/2014-04.pdf)）配合 MVCC 修订树（如 PouchDB [[20]](https://pouchdb.com/guides/conflicts.html)）或带本地缓存回收边界的离线引擎（如 Firestore [[23]](https://firebase.google.com/docs/firestore/manage-data/enable-offline)）。第三，离线富文本与白板协作采用满足强最终一致性的 CRDT（Yjs [[15]](https://docs.yjs.dev/) / Automerge [[16]](https://automerge.org/docs/hello/) [[14]](https://crdt.tech/)），并配套定期快照压缩控制墓碑体积（算例 5：`200,000` 次操作未压缩膨胀 `313.5×` 至 `6,270 KiB`，压缩回 `26 KiB` 节省 `99.59%`）。

本篇在全书四个核心维度上的落点如下：路由与收敛侧依托边缘批量同步网关、按优先级分轨的回放抖动窗及 `429 Retry-After` 背压，抑制重连脉冲；命中与护源侧通过 Outbox 同实体折叠和不可变操作幂等键压低无效回源写放大；端网与体验侧保障断网期正常浏览、填表与编辑草稿，联网后后台同步且不静默丢数据；经济与韧性侧以 5 个定量模型透明化跨端配额、WAL 膨胀、回放峰值、LWW 丢写与 CRDT 压缩收益。

![端侧离线优先四层韧性闭环：本地落盘、队列合并、抖动回放与冲突收敛](assets/16-offline-first-sync-conflict/fig-01.svg)

图 1 展示了端侧离线优先与冲突同步的四层结构，各章对应的线上问题与落地工具见下表：

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 为何离线草稿过一周突然消失、SQLite `-wal` 为何撑爆手机存储 | 跨端配额边界、Safari 7 天驱逐、WAL 自动刷盘与短读事务 | `StorageManager`、IndexedDB、SQLite WAL |
| 第 2 章 | 50 万出地铁手机同时联网为何打死主库、单条 422 为何卡死整条离线队列 | 实体折叠、批量幂等打包、Full Jitter 分轨回放、死信隔离 | Workbox Sync、WorkManager、BGTask |
| 第 3 章 | 用客户端时间戳 LWW 为何静默覆盖新数据、CRDT 墓碑为何拖垮首屏内存 | `If-Match` (412)、HLC + MVCC 修订树、Yjs/Automerge 压缩 | RFC 9110 §13、HLC、PouchDB、Yjs/Automerge |
| 第 4 章 | 事务型 Outbox 同步引擎、HLC 与浏览器配额守卫怎么写、晚高峰回放风暴如何复盘 | Python SQLite WAL Outbox+HLC 引擎、JS 配额守卫、风暴推演 | Python `sqlite3`、Web Storage API |
| 第 5 章 | 离线优先功能上线前如何把断网、改时钟、塞坏数据与低存储风险测透 | 12 项跨端存储、回放限速、冲突与 WAL 健康演练清单 | DevTools、SQLite PRAGMA、混沌注入 |

---

## 第 1 章 · 本地存储配额陷阱、7 天驱逐策略与 SQLite WAL 膨胀边界

把本地存储升格为端侧真相源后，工程师面对的第一道物理约束是：用户手机与浏览器并不具备数据中心式的独占存储空间。Web 浏览器会在无弹窗提醒的情况下按配额策略整源清空缓存，原生端 SQLite 也可能因为游标泄漏在 1 小时内占用数百 MB 闪存。

### 1.1 算例 1：跨浏览器与 WebView 的配额断崖及 Safari 7 天脚本存储驱逐

依据 MDN《Storage quotas and eviction criteria》[[1]](https://developer.mozilla.org/en-US/docs/Web/API/Storage_API/Storage_quotas_and_eviction_criteria) 与 WebKit 2023 存储政策（自 Safari 17.0 / iOS 17 / macOS 14 起生效）[[6]](https://webkit.org/blog/14403/updates-to-storage-policy/)，不同运行时对单 Origin 存储（IndexedDB、Cache API、OPFS 等合计）的上限差异明显。用 `calc/16.py` 的 `model1_browser_storage_quota` 以常见的 `64 GiB`（仅余 `4 GiB` 可用空间）手机为基准核算：

| 端侧运行环境 | 单 Origin 名义配额规则 | 64 GiB 盘名义上限 | 安全离线工作集上限（20% 剩余盘） | 关键驱逐与隐藏陷阱 |
|---|---|---:|---:|---|
| Chromium（Chrome / Edge） | 总磁盘 `60%`（全局 `80%`） | 38.40 GiB | 0.80 GiB | 触及磁盘压力时对非持久源整源 LRU 驱逐 |
| Safari 17+ 独立浏览器 | 总磁盘 `60%`（全局 `80%`） | 38.40 GiB | 0.80 GiB | 未添至主屏且 `7 个使用日` 无交互清全部脚本存储 |
| Firefox 持久化授权（`persist`） | `min(总盘 50%, 8 TiB)` | 32.00 GiB | 0.80 GiB | 须用户授权持久存储，不受 10 GiB 站点组上限限制 |
| iOS 17+ 嵌 WebView 原生 App | 总磁盘 `15%`（全局 `20%`） | 9.60 GiB | 0.80 GiB | 内嵌 H5 页面配额仅为独立浏览器的四分之一 |
| Firefox 默认 Best-Effort | `min(总盘 10%, 10 GiB)` | 6.40 GiB | 0.80 GiB | 同 eTLD+1 站点组共享上限，超限触发整源清理 |

![64 GiB 手机（余 4 GiB）下：浏览器名义配额达 38 GiB，安全工作集仅 0.8 GiB](assets/16-offline-first-sync-conflict/fig-02.svg)

图 2 对应三条线上高频约束：
1. **名义配额远大于可用剩余磁盘，Web 端须用保守静态硬顶加异常捕获双重兜底**：Chrome 的 `navigator.storage.estimate()` 为防设备指纹故意返回总盘比例（`38.4 GiB`）而非真实剩余盘。手机只剩 `4 GiB` 闪存时，往 IndexedDB 写入 1–2 GiB 缓存即可触及低存储红线，引发浏览器按 LRU 整源驱逐，把整个 Origin 的 IndexedDB、Cache API 与 Service Worker 一并清空。原生 App 可读真实剩余磁盘，将工作集锁在 `min(free_space * 20%, app_hard_cap)`（即 `0.80 GiB` 以内）。Web 端读不到真实剩余盘，应设保守静态业务硬顶（如 `100–256 MiB`），并在实际写盘时捕获 `QuotaExceededError` 立即淘汰可重建只读缓存。Firestore 离线缓存软回收阈值也是同一思路：Web 默认 `40 MB`，iOS/Android 默认 `100 MB`，超限时异步 LRU 回收 [[23]](https://firebase.google.com/docs/firestore/manage-data/enable-offline)。
2. **Web 端在初始化或安装期申请 `StorageManager.persist()`，并将只读缓存与待同步写队列隔离** [[2]](https://developer.mozilla.org/en-US/docs/Web/API/StorageManager/persist) [[3]](https://developer.mozilla.org/en-US/docs/Web/API/StorageManager/estimate)：已安装 PWA 或高频工具站应在启动阶段调用一次 `navigator.storage.persist()`，避免在写入热路径重复触发 Firefox 授权弹窗。同时牢记 Safari WebKit ITP 的清理条件：未添加到主屏（Home Screen Web App）的站点，只要连续 `7 个 Safari 使用日` 内无用户点击或交互，Safari 会清除该源全部脚本存储（IndexedDB、Cache API、`localStorage`、Service Worker 与 OPFS）。前端须用提示条提醒用户离网前及时同步，不可对纯网页版承诺长期离网存储不丢。
3. **结构化离线队列使用 IndexedDB，停用 `localStorage`**：`localStorage` 容量通常仅 `5 MiB`，只支持字符串、无事务且同步阻塞浏览器主线程。离线写入队列（Outbox）必须存入支持 ACID 事务的 IndexedDB [[4]](https://developer.mozilla.org/en-US/docs/Web/API/IndexedDB_API) 或原生 SQLite。

### 1.2 算例 4：SQLite WAL 耐久性边界与长读事务阻塞 Checkpoint 90 倍膨胀

在 iOS、Android 及桌面客户端中，SQLite 是离线存储的主力引擎。启用 Write-Ahead Logging（`PRAGMA journal_mode = WAL;` 配合 `PRAGMA busy_timeout = 5000;`）[[8]](https://www.sqlite.org/wal.html) [[9]](https://www.sqlite.org/pragma.html) 后，读写互不阻塞，同时提供崩溃安全与原子提交 [[10]](https://www.sqlite.org/atomiccommit.html)。配置 `synchronous` 时需注意 SQLite 官方对耐久性的界定：`WAL + PRAGMA synchronous = NORMAL;` 在应用进程崩溃或被系统强杀时不会损坏数据库、也不会丢已提交事务，且写入性能高；仅在极端整机断电或操作系统内核崩溃时，可能回滚尚未 checkpoint 的最近已提交事务。若本地 Outbox 承载财务凭证、要求整机掉电也不丢，应显式设置 `PRAGMA synchronous = FULL;`。

SQLite WAL 的另一类高频隐患，是长读事务阻塞 Checkpoint 导致 `-wal` 文件持续增长。常态下，SQLite 默认每写入 `1,000` 页（`4 KiB` 页加 `24 B` 帧头，合计约 `3.93 MiB`）自动触发被动 Checkpoint，将脏页刷回主库并回绕复用 `-wal` 开头。但只要应用内任意数据库连接打开了读事务（如列表分页游标或导出任务遗漏 `cursor.close()` 或 `commit()`）且一直未关闭，SQLite 为维护该读事务的快照隔离视图，便无法将新 WAL 帧覆盖到该读事务之后的位置，`-wal` 只能单调追加且不截断。

用 `calc/16.py` 的 `model4_sqlite_wal_checkpoint_growth` 核算中频写入（`10 页/s ≈ 40 KiB/s`）与高频写入（`25 页/s ≈ 100 KiB/s`，如轨迹记录、离线聊天或实时协同操作）在游标阻塞 `10 / 30 / 60 分钟` 时的 `-wal` 膨胀曲线：

| 读事务阻塞 Checkpoint 时长 | 高频写入累计 WAL 帧数 | 中频写入 `-wal` 体积（10 页/s） | 高频写入 `-wal` 体积（25 页/s） | 相对健康态膨胀倍率 |
|---:|---:|---:|---:|---:|
| 0 分钟（健康短事务，1000 页刷盘） | 1,000 帧 | 3.93 MiB | 3.93 MiB | 1.0× |
| 游标阻塞 10 分钟 | 15,000 帧 | 23.57 MiB | 58.94 MiB | 15.0× |
| 游标阻塞 30 分钟 | 45,000 帧 | 70.72 MiB | 176.81 MiB | 45.0× |
| 游标阻塞 60 分钟 | 90,000 帧 | 141.45 MiB | 353.62 MiB | 90.0× |

![SQLite 长读事务阻塞 Checkpoint 60 分钟：-wal 日志从 3.9 MiB 暴涨 90 倍](assets/16-offline-first-sync-conflict/fig-03.svg)

图 3 对应两项工程约定：第一，所有 SQLite 读操作须在毫秒级取完数据后立即关闭游标与事务，禁止跨网络等待或 UI 生命周期持有打开的只读事务。第二，应用切入后台或冷启动空闲期可主动执行 `PRAGMA wal_checkpoint(TRUNCATE);` 回收 `-wal` 空间，并在端侧监控中对 `-wal` 体积 `> 32 MiB` 上报异常，及时定位泄漏游标的页面。

---

## 第 2 章 · 断网写入队列回放风暴（Replay Storm）与防队头阻塞设计

把离线操作安全写入本地 Outbox 只完成了前半程。更大的服务端风险出现在后半程：整列地铁出隧道、整架航班落地关闭飞行模式，或区域边缘机房从 15 分钟断网中恢复连通时，大量终端会同步重连并倾泻积压写队列。

### 2.1 算例 2：50 万终端重连的 200 万 QPS 写脉冲与 1,200 倍削峰

设想区域性网络中断恢复，共有 `500,000` 台终端在数秒内重新获得公网连接，每台设备的本地 Outbox 积压 `20` 条离线写操作（点赞与取消点赞、草稿连续保存、阅读进度上报、消息回复与待提交表单），全网待同步操作总计 `10,000,000` 条。

用 `calc/16.py` 的 `model2_offline_queue_replay_storm` 对比四种回放策略对边缘与主库写入口的峰值冲击：

| 离线队列回放策略 | 全网总 HTTP 写请求数 | 实际同步有效操作数 | 峰值写入口 QPS | 相对直发削峰倍率 |
|---|---:|---:|---:|---:|
| 逐条无保护直发（5 s 同步排空） | 10,000,000 | 10,000,000 | 2,000,000.0 req/s | 1.0× |
| 去重合并 + 批量打包（5 s 同步排空） | 500,000 | 5,000,000 | 100,000.0 req/s | 20.0× |
| 批量打包 + Full Jitter `[0, 60 s]` | 500,000 | 5,000,000 | 8,333.3 req/s | 240.0× |
| 批量打包 + Full Jitter `[0, 300 s]` | 500,000 | 5,000,000 | 1,666.7 req/s | 1,200.0× |

![50 万终端断网恢复回放风暴：去重批处理加 300 s 抖动把写峰值压降 1,200 倍](assets/16-offline-first-sync-conflict/fig-04.svg)

图 4 解释了为什么网络刚恢复主库反而容易二次过载：若客户端在 `NetworkCallback` 或 `online` 事件触发后直接循环并发发送 20 条离线写，5 秒内 `2,000,000 req/s` 的写入脉冲会压垮常规数据库主节点。仅靠端侧完成实体折叠、批量打包与 Full Jitter 随机铺展三步改造，就能在不丢失有效数据的前提下将接入层 HTTP 写峰值压低 `240×` 至 `1,200×`。按每批含 10 条折叠后操作折算，传至底层数据库的有效写 OPS 也同步从 `2,000,000 ops/s` 降至 `16,667 ops/s`（降载 `120×`）。

### 2.2 Outbox 同步流水线、平台后台托管与消除队头阻塞（HOL）

![防回放风暴 Outbox 同步流水线：实体折叠、分层限速与服务端幂等批量入库](assets/16-offline-first-sync-conflict/fig-05.svg)

参照图 5，生产级离线 Outbox 同步引擎应落实五条规范：
1. **业务状态变更与 Outbox 记录同一事务原子提交**：不要“先更新本地 UI 业务表，再另起语句写 Outbox 表”，两条语句之间若进程被系统终止，本地看似已保存却永不同步。两者必须在同一个 SQLite 或 IndexedDB 事务内原子提交。
2. **发包前做端侧实体折叠（Coalescing / Compaction）**：用户在地铁里对同一草稿连续保存 8 次，对同一动态点赞、取消再点赞，或上报 15 次播放进度点。Outbox 同步前按 `(entity_type, entity_id, op_kind)` 折叠，仅保留最新有效状态，通常可削减 `50%` 以上的冗余网络与主库写流量。
3. **双优先级分轨 + Full Jitter + 批量幂等上送**：高优交互（P0：聊天消息、表单提交、支付确认）走 `[0, 30 s]` 抖动窗；低优后台同步（P1：草稿同步、埋点、阅读进度、点赞）走 `[0, 300 s]` 抖动窗。单批控制在 `<= 50` 条或 `<= 256 KiB`，每条子操作携带本地生成的不可变 `op_id`（UUIDv4），服务端逐条幂等入库并返回逐条状态数组（如 `[{"op_id": "...", "status": 200}, {"op_id": "...", "status": 412}]`）。
4. **隔离永久性 `4xx` 进死信表，消除队头阻塞（Head-of-Line Blocking）**：如果队头第 1 条操作因用户离线期间被移出群组而永久返回 `403 Forbidden`，或因业务规则变更返回 `422 Unprocessable Content`，严格串行的引擎会死锁住后续 100 条正常离线操作。正确策略是：遇网络错或 `429`/`503` 时按 `Retry-After` 延后重排（见 [EDGE-14](./14-client-retry-backoff-degradation.md)）；遇永久不可重试的 `400`/`403`/`404`/`422` 时立即移出活跃 Outbox 转入 `dead_letter_outbox` 表（供 UI 提示用户处理），队列指针随即继续推进无关实体。
5. **将后台同步交由操作系统规范框架调度**：避免客户端在后台自建死循环定时器耗电并被 OS 强杀。Web 端结合 Service Worker 使用 Background Sync API（Chromium 经 `workbox-background-sync` 自动托管，Safari/Firefox 补前台重连兜底）[[5]](https://developer.mozilla.org/en-US/docs/Web/API/Background_Synchronization_API) [[7]](https://developer.chrome.com/docs/workbox/modules/workbox-background-sync/)；Android 使用 WorkManager 声明 `NetworkType.CONNECTED` 与指数退避 [[11]](https://developer.android.com/topic/libraries/architecture/workmanager)；iOS 使用 BackgroundTasks（`BGAppRefreshTask` 处理轻量增量同步，`BGProcessingTask` 处理大批量压缩上传）[[12]](https://developer.apple.com/documentation/backgroundtasks)。

---

## 第 3 章 · 弱网状态合并：壁钟 LWW 失真与乐观锁、HLC、CRDT 选型

离线队列成功送达服务端只解决了“数据能送上去”，紧接着要面对分布式系统的核心冲突问题：当用户在断网的手机与在线的笔记本上同时修改了同一份文档、待办事项或购物车，数据汇合时以哪一方为准。

### 3.1 算例 3：为什么绝不能用手机壁钟 `Date.now()` 做 Last-Write-Wins（LWW）

不少初期实现会写出最直觉的冲突策略：客户端在每条修改上附带本地时间 `updated_at = Date.now()`，服务端比较时间戳较大者覆盖较小者（物理壁钟 LWW）。

在移动环境下，这套做法会静默丢失用户更新。手机系统时钟并非可信时钟：跨国飞行自动时区切换延迟、低端机 NTP 对时漂移，乃至用户手动调快系统时间，都会使双端壁钟产生明显偏差。设设备 A 与设备 B 的本地时钟误差独立服从零均值正态分布 $`\mathcal{N}(0, \sigma^2)`$（两者差值服从 $`\mathcal{N}(0, 2\sigma^2)`$）。即便用户 B 在用户 A 之后 $`\Delta t`$ 秒提交了新修改，只要设备 A 的时钟比设备 B 快走超过 $`\Delta t`$ 秒，壁钟 LWW 就会用 A 的旧数据静默覆盖 B 的新修改且不给任何提示。静默丢更新概率为：

$$
P_{\mathrm{lost\_update}}(\Delta t, \sigma) = \Phi\left(-\frac{\Delta t}{\sqrt{2}\,\sigma}\right)
$$

用 `calc/16.py` 的 `model3_lww_clock_skew_data_loss` 对比常规 NTP 手机（示意 $`\sigma = 5\ \mathrm{s}`$）与弱同步/漂移手机（示意 $`\sigma = 60\ \mathrm{s}`$）在不同编辑间隔下的静默丢写概率：

| 双端真实编辑先后间隔 $`\Delta t`$ | 常规 NTP 手机丢新写概率（$`\sigma = 5\ \mathrm{s}`$） | 弱同步手机丢新写概率（$`\sigma = 60\ \mathrm{s}`$） | 工程结论 |
|---:|---:|---:|---|
| 5 秒 | 23.98% | 47.65% | 几乎等同抛硬币随机吞掉用户新修改 |
| 15 秒 | 1.69% | 42.98% | 弱同步环境下四成以上后写惨遭覆盖 |
| 30 秒 | < 0.01% | 36.18% | 离线重连常见窗口内依然高危丢数据 |
| 60 秒 | < 0.01% | 23.98% | 仍有近四分之一概率静默覆盖新内容 |
| 180 秒（3 分钟） | < 0.01% | 1.69% | 只要有一台时钟偏快 5 分钟，全天持续吞写 |

![物理壁钟 LWW 静默丢更新概率：时钟差 60 s 时，30 s 内后写仍有 36% 被吞](assets/16-offline-first-sync-conflict/fig-06.svg)

图 6 表明，裸客户端壁钟 LWW 不可用于生产状态合并：只要某台手机系统时间偏快 10 分钟，它发出的旧写入在 10 分钟内就会持续覆盖其他正常设备的合法更新。

### 3.2 三类弱网冲突收敛机制与算例 5：CRDT 墓碑膨胀 313 倍与快照压缩

![端网弱网冲突收敛三大范式对照：If-Match 乐观锁、HLC/MVCC 与 CRDT](assets/16-offline-first-sync-conflict/fig-07.svg)

对照图 7，端网状态合并没有单一通用解法，需按业务一致性要求在三类成熟机制中选择：

1. **机制一：HTTP `If-Match` + ETag 乐观并发控制（适合工单、订单、资料、审批等强一致实体）**：
   依据 RFC 9110 §13.1.1 [[17]](https://datatracker.ietf.org/doc/html/rfc9110) [[18]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/If-Match)，端侧拉取实体时同步缓存强版本标签 `ETag: "v42"`，离线编辑后重连提交 `PUT`/`PATCH` 时必须携带 `If-Match: "v42"`。离线期间无人改动时，服务端原子更新并颁发 `"v43"`；若他人已更新至 `"v43"`，服务端拒绝覆盖并返回 `412 Precondition Failed` [[19]](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status/412) 连同最新快照。客户端收到 `412` 后，对无重叠字段自动执行三路合并（Three-Way Merge）重提，对同字段冲突弹窗交由用户抉择，避免静默覆盖。工程落地须注意一项细节：RFC 9110 §13.1.1 规定 `If-Match` 执行强比较（Weak ETag `W/"v42"` 恒不匹配并必返 `412`），而 NGINX 或 CDN 开启按需 gzip/brotli 压缩时会把强 ETag 自动降级为弱 ETag `W/"..."`。因此需要乐观锁的 API 写回路径应在边缘网关保留强 ETag，或对结构化版本改用显式版本号字段校验。
2. **机制二：Hybrid Logical Clock（HLC）+ MVCC 修订树（适合笔记、任务卡片、CRM 等多端结构化记录）**：
   Kulkarni、Demirbas 等人在 2014 年提出的混合逻辑时钟（HLC）[[21]](https://cse.buffalo.edu/tech-reports/2014-04.pdf) 用 `(physical_ms, logical_counter, node_id)` 三元组结合物理时间与 Lamport 逻辑时钟。每次收到远端消息时取 `l' = max(l_local, l_remote, wall_clock)`，在物理时间持平或倒退时递增 `logical_counter`。同时对远端偏快超上限（如 `> 60 s`）的异常时钟做漂移拒绝，并在端侧持久化最大 `(physical_ms, logical_counter)` 以防重启时钟回拨。这套时钟既贴近真实物理时间，又能严格捕捉因果偏序（Happens-Before）。配合 PouchDB / CouchDB 风格的 MVCC 修订树 [[20]](https://pouchdb.com/guides/conflicts.html)，并发冲突分支都会被完整保留，交由业务按字段合并或展示冲突副本，避免丢失数据。
3. **机制三：无冲突复制数据类型 CRDT（适合富文本、白板、共享清单等多人离线协作）**：
   CRDT（Conflict-free Replicated Data Types）[[14]](https://crdt.tech/) 在代数结构上满足交换律、结合律与幂等律（如 G-Counter、OR-Set、LWW-Element-Set、RGA / YATA 序列），无论多端离线增量以何种乱序、重复方式到达，所有副本最终必然收敛到一致状态。工业库 Yjs [[15]](https://docs.yjs.dev/) 与 Automerge [[16]](https://automerge.org/docs/hello/) 已广泛应用于端侧离线协作。
   但 CRDT 存在持续增长的存储开销：为保证删除操作在任意乱序合并下不会重新浮现，CRDT 必须保留被删字符的墓碑（Tombstone）与因果元数据。Yjs 默认的 `doc.gc = true` 会清空被删文本内容，但仍保留 `GC` 区间结构与 `DeleteSet`；Automerge 默认的 `save()` 同样保留完整变更历史。单靠客户端局部回收无法抹除长期累积的元数据，真正把体积截断回 `~1.3×` 有效正文需要服务端协调的纪元硬切快照迁移（Epoch Snapshot Compaction）：在安全版本纪元生成一份不含历史墓碑的新 CRDT 根文档，并引导长期离线的旧端把未同步增量按迁移协议重放至新快照。用 `calc/16.py` 的 `model5_crdt_metadata_vs_snapshot_compaction` 核算一份有效正文 `20 KiB`（约 1 万汉字）的文档，在累计 `1,000` 至 `200,000` 次字符增删改下（示意单操作元数据均值 `32 B`），未压缩体积与纪元快照截断（`~1.3×` 正文即 `26.0 KiB`）的差距：

| 累计字符增删改操作数 | 未压缩 CRDT 历史与墓碑体积 | 定期快照 GC 压缩后体积 | 相对 20 KiB 有效正文膨胀 | 快照压缩节省体积占比 |
|---:|---:|---:|---:|---:|
| 1,000 次编辑 | 51.25 KiB | 26.00 KiB | 2.6× | 49.27% |
| 10,000 次编辑 | 332.50 KiB | 26.00 KiB | 16.6× | 92.18% |
| 50,000 次编辑 | 1,582.50 KiB | 26.00 KiB | 79.1× | 98.36% |
| 200,000 次编辑 | 6,270.00 KiB | 26.00 KiB | 313.5× | 99.59% |

![CRDT 20 万次编辑元数据膨胀 313 倍至 6,270 KiB，快照压缩压回 26 KiB](assets/16-offline-first-sync-conflict/fig-08.svg)

图 8 说明了落地 CRDT 的运维边界：高频编辑文档若只追加增量不做压缩，半年后一份数页的会议纪要就会膨胀到数 MB 乃至数十 MB，拖慢移动端首屏反序列化并触发 OOM。服务端必须按安全纪元（Epoch）定期生成截断快照（如 Yjs GC 加状态向量归档，或 Automerge 紧凑二进制压缩），并把老离线客户端的旧纪元增量按迁移协议合并到新快照之上。

---

## 第 4 章 · 离线 Outbox 同步引擎、HLC、配额守卫实现与晚高峰风暴推演

### 4.1 实现 1：SQLite WAL 事务 Outbox（`in_flight` 状态机 + 实体折叠 + 持久化 HLC + 死信隔离）

以下纯标准库 Python 实现落地第 1–3 章的四项核心机制：第一，建库时一次性开启持久化 `journal_mode=WAL`，每次短连接设 `isolation_level=None`、`synchronous=NORMAL`（要求整机掉电不丢可改 `FULL`）与 `busy_timeout=5000`。所有写事务显式使用 `BEGIN IMMEDIATE` 以防 `DEFERRED` 升级写锁绕过超时，并通过 `try...finally: conn.close()` 防止长读阻塞 Checkpoint。第二，HLC 最大 `(physical_ms, logical)` 持久化到 `hlc_state` 表并在每条记录保留 `hlc_node`，冷重启不回拨且并发平局可确定裁决。第三，Outbox 引入 `pending`/`in_flight` 状态机与 `next_retry_at`/`max_attempts=8`。`save_offline_edit` 仅折叠最新一条 `status='pending'` 记录（按 `ORDER BY seq DESC LIMIT 1`），不篡改在途 `in_flight` 记录，缺省 `base_etag` 时自动继承 `local_entities.etag`。第四，服务端回报精准分流：`2xx` 出队更新 ETag；`412` 保留 `if_match`、本地载荷、服务端快照与 HLC 写入冲突表；`401` 暂停待刷新 Token 不误入死信；永久 `4xx`（`400/403/404/405/409/410/413/415/422`）及超重试上限的异常记录移入 `dead_letter_outbox`，消除队头阻塞。

```python
#!/usr/bin/env python3
"""Offline-first SQLite WAL transactional Outbox with in_flight FSM, persisted HLC, anti-HOL DLQ & Full Jitter."""
from __future__ import annotations

import json
import pathlib
import secrets
import sqlite3
import time
import uuid
from dataclasses import dataclass
from typing import Any

PERMANENT_4XX = frozenset({400, 403, 404, 405, 409, 410, 413, 415, 422})
MAX_RETRY_ATTEMPTS = 8


@dataclass(frozen=True, order=True)
class HLCStamp:
    """Hybrid Logical Clock (Kulkarni et al., 2014): (physical_ms, logical_counter, node_id)."""

    physical_ms: int
    logical: int
    node_id: str


class HybridLogicalClock:
    """带持久化状态与最大时钟漂移保护（默认 60 s）的端侧 HLC 时钟。"""

    def __init__(self, node_id: str, init_phys_ms: int = 0, init_logical: int = 0, max_drift_ms: int = 60_000) -> None:
        self.node_id = node_id
        self.max_drift_ms = max_drift_ms
        now_ms = int(time.time() * 1000)
        if init_phys_ms > now_ms:
            self._last = HLCStamp(init_phys_ms, init_logical, node_id)
        else:
            self._last = HLCStamp(now_ms, 0, node_id)

    def now_ms(self) -> int:
        return int(time.time() * 1000)

    def tick_local(self) -> HLCStamp:
        pt = self.now_ms()
        if pt > self._last.physical_ms:
            self._last = HLCStamp(pt, 0, self.node_id)
        else:
            self._last = HLCStamp(self._last.physical_ms, self._last.logical + 1, self.node_id)
        return self._last

    def receive_remote(self, remote: HLCStamp) -> HLCStamp:
        pt = self.now_ms()
        if remote.physical_ms - pt > self.max_drift_ms:
            raise ValueError(f"remote HLC drift exceeds {self.max_drift_ms} ms: {remote.physical_ms - pt} ms")
        l_next = max(self._last.physical_ms, remote.physical_ms, pt)
        if l_next == self._last.physical_ms == remote.physical_ms:
            c_next = max(self._last.logical, remote.logical) + 1
        elif l_next == self._last.physical_ms:
            c_next = self._last.logical + 1
        elif l_next == remote.physical_ms:
            c_next = remote.logical + 1
        else:
            c_next = 0
        self._last = HLCStamp(l_next, c_next, self.node_id)
        return self._last


class OfflineOutboxStore:
    """SQLite WAL 事务 Outbox：BEGIN IMMEDIATE 写锁、in_flight 状态机、HLC 持久化、三路冲突上下文与防毒丸死信隔离。"""

    def __init__(self, db_path: pathlib.Path, node_id: str, synchronous: str = "NORMAL") -> None:
        self.db_path = db_path
        self.node_id = node_id
        self.synchronous = synchronous  # 核心财务场景可传 "FULL" 确保掉电绝对不丢
        init_phys, init_log = self._init_db()
        self.hlc = HybridLogicalClock(node_id=node_id, init_phys_ms=init_phys, init_logical=init_log)

    def _connect(self) -> sqlite3.Connection:
        # isolation_level=None 配合显式 BEGIN IMMEDIATE，防止 DEFERRED 锁升级绕过 busy_timeout
        conn = sqlite3.connect(self.db_path, timeout=5.0, isolation_level=None)
        conn.execute(f"PRAGMA synchronous={self.synchronous};")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA wal_autocheckpoint=1000;")
        return conn

    def _init_db(self) -> tuple[int, int]:
        conn = self._connect()
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("BEGIN IMMEDIATE;")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS hlc_state (
                    id       INTEGER PRIMARY KEY CHECK (id = 1),
                    hlc_phys INTEGER NOT NULL,
                    hlc_log  INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS local_entities (
                    entity_type TEXT NOT NULL,
                    entity_id   TEXT NOT NULL,
                    etag        TEXT NOT NULL DEFAULT '',
                    payload     TEXT NOT NULL,
                    hlc_phys    INTEGER NOT NULL,
                    hlc_log     INTEGER NOT NULL,
                    hlc_node    TEXT NOT NULL,
                    PRIMARY KEY (entity_type, entity_id)
                );
                CREATE TABLE IF NOT EXISTS outbox (
                    seq           INTEGER PRIMARY KEY AUTOINCREMENT,
                    op_id         TEXT NOT NULL UNIQUE,
                    status        TEXT NOT NULL DEFAULT 'pending', -- pending | in_flight
                    priority      INTEGER NOT NULL DEFAULT 1,      -- 0=高优交易, 1=低优草稿/日志
                    entity_type   TEXT NOT NULL,
                    entity_id     TEXT NOT NULL,
                    if_match      TEXT NOT NULL DEFAULT '',
                    payload       TEXT NOT NULL,
                    hlc_phys      INTEGER NOT NULL,
                    hlc_log       INTEGER NOT NULL,
                    hlc_node      TEXT NOT NULL,
                    attempts      INTEGER NOT NULL DEFAULT 0,
                    next_retry_at REAL NOT NULL DEFAULT 0.0
                );
                CREATE TABLE IF NOT EXISTS conflict_queue (
                    op_id           TEXT PRIMARY KEY,
                    entity_type     TEXT NOT NULL,
                    entity_id       TEXT NOT NULL,
                    if_match        TEXT NOT NULL,
                    local_payload   TEXT NOT NULL,
                    server_snapshot TEXT NOT NULL,
                    hlc_phys        INTEGER NOT NULL,
                    hlc_log         INTEGER NOT NULL,
                    hlc_node        TEXT NOT NULL,
                    detected_at     REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS dead_letter_outbox (
                    op_id       TEXT PRIMARY KEY,
                    entity_type TEXT NOT NULL,
                    entity_id   TEXT NOT NULL,
                    payload     TEXT NOT NULL,
                    http_status INTEGER NOT NULL,
                    error_msg   TEXT NOT NULL,
                    failed_at   REAL NOT NULL
                );
                """
            )
            # 冷启动恢复：将上次进程崩溃遗留的 in_flight 重置为 pending
            conn.execute("UPDATE outbox SET status='pending' WHERE status='in_flight';")
            row = conn.execute("SELECT hlc_phys, hlc_log FROM hlc_state WHERE id=1;").fetchone()
            conn.execute("COMMIT;")
            return (int(row[0]), int(row[1])) if row else (0, 0)
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def _persist_hlc(self, conn: sqlite3.Connection, stamp: HLCStamp) -> None:
        conn.execute(
            """
            INSERT INTO hlc_state(id, hlc_phys, hlc_log) VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                hlc_phys = CASE WHEN excluded.hlc_phys > hlc_phys THEN excluded.hlc_phys ELSE hlc_phys END,
                hlc_log  = CASE
                    WHEN excluded.hlc_phys > hlc_phys THEN excluded.hlc_log
                    WHEN excluded.hlc_phys = hlc_phys AND excluded.hlc_log > hlc_log THEN excluded.hlc_log
                    ELSE hlc_log
                END
            """,
            (stamp.physical_ms, stamp.logical),
        )

    def save_offline_edit(
        self,
        entity_type: str,
        entity_id: str,
        payload: dict[str, Any],
        base_etag: str | None = None,
        priority: int = 1,
        coalesce_pending: bool = True,
    ) -> str:
        """原子写入本地真相表并入 Outbox；仅折叠尾部 pending 记录，绝不篡改在途 in_flight 批次。"""
        stamp = self.hlc.tick_local()
        op_id = str(uuid.uuid4())
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            self._persist_hlc(conn, stamp)
            # 若未显式传 base_etag，自动继承本地真相表当前 etag
            effective_etag = base_etag
            if effective_etag is None:
                cur = conn.execute(
                    "SELECT etag FROM local_entities WHERE entity_type=? AND entity_id=?",
                    (entity_type, entity_id),
                ).fetchone()
                effective_etag = cur[0] if cur else ""

            conn.execute(
                """
                INSERT INTO local_entities(entity_type, entity_id, etag, payload, hlc_phys, hlc_log, hlc_node)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(entity_type, entity_id) DO UPDATE SET
                    payload=excluded.payload,
                    hlc_phys=excluded.hlc_phys,
                    hlc_log=excluded.hlc_log,
                    hlc_node=excluded.hlc_node
                """,
                (entity_type, entity_id, effective_etag, body, stamp.physical_ms, stamp.logical, stamp.node_id),
            )
            if coalesce_pending:
                # 仅折叠最新一条尚未发送的 pending 记录，杜绝覆盖在途 op_id 或发生新旧倒序
                row = conn.execute(
                    """
                    SELECT seq FROM outbox
                    WHERE entity_type=? AND entity_id=? AND status='pending'
                    ORDER BY seq DESC LIMIT 1
                    """,
                    (entity_type, entity_id),
                ).fetchone()
                if row is not None:
                    conn.execute(
                        """
                        UPDATE outbox
                        SET op_id=?, payload=?, hlc_phys=?, hlc_log=?, hlc_node=?, priority=MIN(priority, ?)
                        WHERE seq=?
                        """,
                        (op_id, body, stamp.physical_ms, stamp.logical, stamp.node_id, priority, row[0]),
                    )
                    conn.execute("COMMIT;")
                    return op_id

            conn.execute(
                """
                INSERT INTO outbox(op_id, status, priority, entity_type, entity_id, if_match, payload, hlc_phys, hlc_log, hlc_node)
                VALUES (?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (op_id, priority, entity_type, entity_id, effective_etag, body, stamp.physical_ms, stamp.logical, stamp.node_id),
            )
            conn.execute("COMMIT;")
            return op_id
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def fetch_batch(self, max_items: int = 50, max_bytes: int = 256 * 1024) -> list[dict[str, Any]]:
        """选出到期 pending 记录并原子标记为 in_flight，读完即刻关闭连接防阻塞 WAL checkpoint。"""
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            rows = conn.execute(
                """
                SELECT seq, op_id, priority, entity_type, entity_id, if_match, payload, hlc_phys, hlc_log, hlc_node
                FROM outbox
                WHERE status='pending' AND next_retry_at <= ?
                ORDER BY priority ASC, seq ASC LIMIT ?
                """,
                (now, max_items),
            ).fetchall()

            batch: list[dict[str, Any]] = []
            selected_seqs: list[int] = []
            used = 0
            for seq, op_id, prio, etype, eid, if_match, payload, h_phys, h_log, h_node in rows:
                sz = len(payload.encode("utf-8"))
                if batch and used + sz > max_bytes:
                    break
                selected_seqs.append(seq)
                batch.append(
                    {
                        "op_id": op_id,
                        "priority": prio,
                        "entity_type": etype,
                        "entity_id": eid,
                        "if_match": if_match,
                        "payload": json.loads(payload),
                        "hlc": {"physical_ms": h_phys, "logical": h_log, "node_id": h_node},
                    }
                )
                used += sz

            if selected_seqs:
                marks = ",".join("?" for _ in selected_seqs)
                conn.execute(f"UPDATE outbox SET status='in_flight' WHERE seq IN ({marks});", selected_seqs)
            conn.execute("COMMIT;")
            return batch
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def apply_server_results(self, results: list[dict[str, Any]]) -> dict[str, int]:
        """按逐条结果推进状态机：2xx 更新 ETag，412 保留三路合并上下文，401 暂停待刷新 Token，毒丸/4xx 摘入死信。"""
        stats = {"acked": 0, "conflicts_412": 0, "auth_paused": 0, "dead_lettered": 0, "retry_later": 0}
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            for item in results:
                op_id = item["op_id"]
                status = int(item["status"])
                row = conn.execute(
                    """
                    SELECT entity_type, entity_id, if_match, payload, hlc_phys, hlc_log, hlc_node, attempts
                    FROM outbox WHERE op_id=?
                    """,
                    (op_id,),
                ).fetchone()
                if row is None:
                    continue
                etype, eid, if_match, payload, h_phys, h_log, h_node, attempts = row

                if 200 <= status < 300:
                    new_etag = str(item.get("etag", ""))
                    if new_etag:
                        conn.execute(
                            "UPDATE local_entities SET etag=? WHERE entity_type=? AND entity_id=?",
                            (new_etag, etype, eid),
                        )
                        # 将同实体后续新产生的 pending 操作基线 ETag 同步推进，避免自残 412
                        conn.execute(
                            "UPDATE outbox SET if_match=? WHERE entity_type=? AND entity_id=? AND status='pending'",
                            (new_etag, etype, eid),
                        )
                    conn.execute("DELETE FROM outbox WHERE op_id=?", (op_id,))
                    stats["acked"] += 1
                elif status == 412:
                    server_snap = json.dumps(item.get("server_snapshot", {}), ensure_ascii=False)
                    conn.execute(
                        "INSERT OR REPLACE INTO conflict_queue VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (op_id, etype, eid, if_match, payload, server_snap, h_phys, h_log, h_node, now),
                    )
                    conn.execute("DELETE FROM outbox WHERE op_id=?", (op_id,))
                    stats["conflicts_412"] += 1
                elif status == 401:
                    # 鉴权 Token 过期属可恢复态：回退 pending 暂停，交由上层刷新 Token 后再发，不误进死信
                    conn.execute("UPDATE outbox SET status='pending' WHERE op_id=?", (op_id,))
                    stats["auth_paused"] += 1
                elif status in PERMANENT_4XX or (attempts + 1) >= MAX_RETRY_ATTEMPTS:
                    err_msg = str(item.get("error", "permanent_4xx_or_max_retries"))
                    conn.execute(
                        "INSERT OR REPLACE INTO dead_letter_outbox VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (op_id, etype, eid, payload, status, err_msg, now),
                    )
                    conn.execute("DELETE FROM outbox WHERE op_id=?", (op_id,))
                    stats["dead_lettered"] += 1
                else:
                    # 瞬态错（429/5xx）：释放 in_flight 并写 Full Jitter 指数退避 next_retry_at，绝不堵住其他健康条目
                    backoff_cap = min(300.0, 2.0 * (2 ** attempts))
                    delay_s = backoff_cap * (secrets.randbits(53) / (1 << 53))
                    conn.execute(
                        "UPDATE outbox SET status='pending', attempts=attempts+1, next_retry_at=? WHERE op_id=?",
                        (now + delay_s, op_id),
                    )
                    stats["retry_later"] += 1
            conn.execute("COMMIT;")
            return stats
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    @staticmethod
    def replay_jitter_delay_s(highest_priority: int) -> float:
        """恢复联网瞬间按最高优先级选 Full Jitter 窗：P0=[0,30s]，P1=[0,300s]。"""
        window_s = 30.0 if highest_priority == 0 else 300.0
        return window_s * (secrets.randbits(53) / (1 << 53))
```

### 4.2 实现 2：Web 端 `StorageManager` 启动持久化申请、保守硬顶预算与 `QuotaExceededError` 兜底脚本

浏览器为防设备指纹，故意让 `navigator.storage.estimate().quota` 返回总磁盘比例而非真实剩余磁盘。在 64 GiB 余 4 GiB 的手机上，`quota * 0.25` 仍高达 `9.6 GiB`，超出实际可用盘。因此 Web 端须采用三段式防线：初始化期单次申请 `persist()`、设定保守静态硬顶 `APP_HARD_CAP_BYTES`，并在实际写盘处捕获 `QuotaExceededError` 淘汰只读缓存后重试：

```javascript
/* storage-quota-guard.js — Init-time persist(), conservative static cap, and QuotaExceededError write wrapper */
const APP_HARD_CAP_BYTES = 128 * 1024 * 1024; // 128 MiB 保守静态硬顶，不依赖夸大的名义配额

// 仅在应用启动或用户主动安装 PWA 时调用一次，避免在写入热路径触发 Firefox 反复弹窗
export async function requestPersistenceOnce() {
  if (!navigator.storage || !navigator.storage.persisted || !navigator.storage.persist) {
    return false;
  }
  try {
    return (await navigator.storage.persisted()) || (await navigator.storage.persist());
  } catch (_e) {
    return false;
  }
}

export async function safeWriteWithQuotaGuard(requiredBytes, writeFn, evictReadCacheFn) {
  if (navigator.storage && navigator.storage.estimate) {
    const { usage = 0, quota = 0 } = await navigator.storage.estimate();
    const safeLimit = quota > 0 ? Math.min(Math.floor(quota * 0.25), APP_HARD_CAP_BYTES) : APP_HARD_CAP_BYTES;
    if (usage + requiredBytes > safeLimit && typeof evictReadCacheFn === 'function') {
      await evictReadCacheFn(usage + requiredBytes - safeLimit);
    }
  }
  try {
    return await writeFn();
  } catch (err) {
    // 真实剩余磁盘紧张触发 QuotaExceededError 时，淘汰可重建只读缓存后重试一次，誓死保住 Outbox
    const isQuota = err && (err.name === 'QuotaExceededError' || err.code === 22);
    if (isQuota && typeof evictReadCacheFn === 'function') {
      await evictReadCacheFn(Math.max(requiredBytes * 2, 16 * 1024 * 1024));
      return await writeFn();
    }
    throw err;
  }
}
```

### 4.3 【示意】算例推演：晚高峰区域断网 15 分钟恢复后的 200 万 QPS 离线回放风暴

将本章算例 2、3、4 串联为一起高发的端网联动故障推演（本节为基于前文模型构造的工程算例，不指向特定真实机构）：

- **18:15:00（诱因：城域网光缆割接异常中断 15 分钟）**：某内容社区 App 在该区域拥有约 `500,000` 名通勤活跃用户。前一季度上线了离线优先交互特性：断网期间用户可正常点赞、收藏、保存评论草稿与记录阅读进度，所有写操作写入本地 SQLite Outbox。15 分钟内，平均每台手机积压 `20` 条离线操作，全网累计 `1,000 万` 条。
- **18:30:00（恢复信号后 50 万手机无抖动直发引发 200 万 QPS 脉冲）**：运营商倒切恢复后，`500,000` 台手机同时收到操作系统 `NetworkCallback` 联网通知。由于客户端同步模块直接启线程池逐条直发 Outbox，未做同实体折叠和抖动退避，按算例 2 估算，5 秒内向就近边缘与源站写网关打出近 `2,000,000 req/s` 的写峰值，超出常规晚高峰数十倍。源站主库 CPU 迅速打满，大批请求返回 `503` 与超时，拖累其他省份正常在线写入。同时，部分系统时钟偏移的手机在壁钟 LWW 下用旧草稿静默覆盖了新评论（算例 3），还有一批手机因队头一条已删帖评论返回 `404`，卡死了队列里后续所有正常操作。
- **复盘后的四项改造**：第一，重构移动端 Outbox 同步器，落地同实体折叠去重、每批上限 50 条带不可变 `op_id` 打包与分轨 Full Jitter。具体峰值分别为：P0 消息 `[0, 30 s]` 约 `16,667 req/s`，常规交互 `[0, 60 s]` 为 `8,333 req/s`，P1 点赞/草稿/打点 `[0, 300 s]` 压至 `1,667 req/s`，降载 `120×–1,200×`。第二，永久 `4xx` 立即转入 `dead_letter_outbox` 消除队头阻塞，`429`/`503` 严格遵守边缘 `Retry-After`。第三，表单与草稿停用客户端壁钟 LWW，改为 `If-Match` ETag 乐观锁加持久化 HLC。第四，全量审计 SQLite 读游标关闭并接入 WAL 体积监控，使 `-wal` 稳定在 `~4 MiB` 以内。

![端侧离线优先与冲突同步上线前六项架构门禁](assets/16-offline-first-sync-conflict/fig-09.svg)

图 9 汇总了离线优先系统上线前须逐项验证的六条架构门禁，对应命令见第 5 章 Runbook 清单。

---

## 第 5 章 · 端侧离线优先与冲突同步演练与排障 Runbook

离线故障在办公室满格 Wi-Fi 的开发机上往往不可见，只在电梯、地铁、低存储旧机和断网重连窗口集中暴露。以下 12 项 Runbook 须纳入发版验收与季度混沌演练。

- [ ] **#1 核验 Web 端已申请 `StorageManager.persist()` 且写前检查 `storage.estimate()` 安全水位**：在 Chrome、Firefox 与 Safari 17+（含 iOS 嵌 WebView）中测试离线大对象缓存，验证写入在触及剩余空间 `20%` 或硬顶前优先淘汰可重建只读缓存，绝不覆盖或清空未同步的 Outbox 队列。
- [ ] **#2 审计移动端 SQLite 启动参数与短读事务纪律，验证无 `-wal` 膨胀泄漏**：审查应用连接初始化代码（因 `PRAGMA synchronous` 与 `wal_autocheckpoint` 为连接级会话参数，外部 `sqlite3` CLI 无法测出 App 内真实值，须通过代码或应用内诊断面板确认 `synchronous=NORMAL/FULL` 与 `busy_timeout=5000`）；压测 15 分钟高频读写翻动长列表，直接观测磁盘 `-wal` 文件体积始终周期性回落至 `~4–8 MiB` 以内。
  ```bash
  # 在测试包只读核查持久化 journal_mode 并直接观测 -wal 磁盘体积（不主动执行 checkpoint 破坏现场）
  sqlite3 -readonly app_offline.db "PRAGMA journal_mode;"
  ls -lh app_offline.db app_offline.db-wal app_offline.db-shm
  ```
- [ ] **#3 校验本地业务表变更与 Outbox 队列写入处于同一 ACID 事务内**：通过单测模拟在写完本地业务表后立刻注入异常或强杀进程，重启验收本地真相表与 Outbox 队列保持严格一致，不存在“UI 显示已保存但 Outbox 无记录”的失步数据。
- [ ] **#4 压测“10 万级模拟终端同时从离线恢复联网”，验证去重压缩与 Full Jitter 削峰效果**：给压测客户端预塞 20 条混合重复编辑与草稿记录并同时放开网络，观测边缘写网关入口 QPS 均匀铺展在 `[0, 30 s]`（P0）与 `[0, 300 s]`（P1）窗口内，总请求数较原始操作数压缩 `>= 20×`，无瞬时尖峰。
- [ ] **#5 混沌测试 Outbox 队头阻塞（HOL）免疫能力**：在测试机离线队列第 1 条人为注入一条注定返回 `403` 或 `422` 的坏请求，后面紧跟 10 条正常离线操作；恢复联网后验证第 1 条被迅速摘入 `dead_letter_outbox` 并提示用户，后 10 条正常操作 100% 顺利送达云端。
- [ ] **#6 核验批量同步接口逐条幂等与部分成功语义**：对边缘批量同步接口 `/v1/sync/batch` 连续两次提交同一批含相同 `op_id` 的请求，验证服务端返回逐条结果数组且数据库零重复写入；混合 1 条正常 + 1 条 `412` + 1 条 `422` 时验证互不连坐。
  ```bash
  curl -sS -X POST https://api.example.com/v1/sync/batch \
    -H 'Content-Type: application/json' \
    -d '{"ops":[{"op_id":"11111111-1111-4111-8111-111111111111","entity_type":"draft","entity_id":"d1","if_match":"\"v42\"","payload":{"title":"offline"}}]}'
  ```
- [ ] **#7 校验端侧同步引擎正确响应边缘 `429`/`503 + Retry-After` 背压**：通过测试代理对批量同步接口注入 `429 Too Many Requests` 与 `Retry-After: 45`，验证客户端立刻暂停后续批次拉取并在 `45 s + 随机抖动` 后平滑恢复，且未消耗重试上限误把正常记录丢进死信表。
- [ ] **#8 真机改时钟演练：将手机系统时间手动拨快/拨慢 10 分钟，验证零静默覆盖**：在测试机 A 拨快系统时间 10 分钟后离线编辑某记录，再用正常时间的测试机 B 修改同一记录并先提交；随后恢复 A 联网，验证 `If-Match` 返回 `412` 暴露冲突或 HLC 拒绝超漂移时钟，绝不静默吞掉 B 的更新。
- [ ] **#9 核验 `If-Match` 乐观锁客户端正确处理 `412 Precondition Failed` 三路合并与冲突提示**：构造服务端已更新至 `"v43"` 而客户端离线持 `"v42"` 提交的场景（同时确认边缘代理未把强 ETag 自动降级为弱 ETag `W/"..."`），验证无字段交叉时自动三路合并重提成功，同字段硬冲突时展示清晰对比界面供用户选择。
  ```bash
  curl -sS -D - -o /dev/null -X PUT https://api.example.com/v1/docs/d1 \
    -H 'If-Match: "v42"' -H 'Content-Type: application/json' \
    -d '{"title":"stale-client-edit"}' | grep -iE '^(HTTP/|etag:)'
  ```
- [ ] **#10 核查 CRDT 协作文档的墓碑体积监控与定期快照压缩（Compaction）任务**：对高频编辑的 Yjs / Automerge 测试文档模拟 50,000 次字符增删改，检查未压缩与压缩后的二进制体积及移动端低端机首屏反序列化耗时（验收 `< 100 ms`），确认服务端快照截断定时任务正常运转。
- [ ] **#11 审计移动端后台同步框架配置，避免耗电被 OS 强杀或丢失离线任务**：核查 Android 端是否通过 `WorkManager` 声明 `NetworkType.CONNECTED` 与退避策略、iOS 端是否注册 `BGAppRefreshTask`/`BGProcessingTask` 且在系统限频窗口内及时调用 `setTaskCompleted`、Web 端在不支持 Background Sync 的 Safari/Firefox 上是否有前台重连触发兜底。
- [ ] **#12 在 Safari 7 天未交互与低存储测试场景下，验证用户端“待同步未落云”明确视觉警示**：检查当本地 Outbox 存在超过 24 小时未同步记录时，UI 顶部是否展示清晰非侵入式提示条（如“有 3 条本地修改待联网同步”），防止用户在浏览器清库或卸载重装时丢失未同步数据。

端侧离线优先与冲突同步将客户端从强依赖在线网络的附属终端，转变为本地自洽、同步克制、冲突可收敛的边缘节点：本地持久层严控剩余盘 20%（`0.80 GiB`）工作集上限并防范 Safari 7 天驱逐与 SQLite 长读游标引发的 90 倍 `-wal` 膨胀；回放层靠同事务 Outbox、实体折叠、分轨 Full Jitter 与永久 `4xx` 死信表将 50 万终端重连的 200 万 QPS 写脉冲压降 1,200 倍至 `1,667 req/s`；冲突收敛层用 `If-Match`（412）、HLC + MVCC 修订树和配定期快照压缩（体积削减 99.6%）的 CRDT 取代壁钟 LWW。

至此，全球接入、缓存护源、边缘计算治理与端侧移动韧性四个阶段已全部展开。如何从亿级真实用户的视角量化全球边缘延迟、识别大盘正常但局部受损的监控失真，并算清边缘流量成本？下一篇 [EDGE-17](./17-global-rum-synthetic-observability.md) 将进入“边缘可观测与经济性”阶段。

---

## 参考文献

[1] MDN Web Docs. Storage quotas and eviction criteria (2026) [https://developer.mozilla.org/en-US/docs/Web/API/Storage_API/Storage_quotas_and_eviction_criteria](https://developer.mozilla.org/en-US/docs/Web/API/Storage_API/Storage_quotas_and_eviction_criteria)

[2] MDN Web Docs. StorageManager: persist() method (2026) [https://developer.mozilla.org/en-US/docs/Web/API/StorageManager/persist](https://developer.mozilla.org/en-US/docs/Web/API/StorageManager/persist)

[3] MDN Web Docs. StorageManager: estimate() method (2026) [https://developer.mozilla.org/en-US/docs/Web/API/StorageManager/estimate](https://developer.mozilla.org/en-US/docs/Web/API/StorageManager/estimate)

[4] MDN Web Docs. IndexedDB API (2026) [https://developer.mozilla.org/en-US/docs/Web/API/IndexedDB_API](https://developer.mozilla.org/en-US/docs/Web/API/IndexedDB_API)

[5] MDN Web Docs. Background Synchronization API (2026) [https://developer.mozilla.org/en-US/docs/Web/API/Background_Synchronization_API](https://developer.mozilla.org/en-US/docs/Web/API/Background_Synchronization_API)

[6] WebKit Blog. Updates to Storage Policy (Safari 17 / iOS 17 Quotas & 7-Day Eviction) (2023) [https://webkit.org/blog/14403/updates-to-storage-policy/](https://webkit.org/blog/14403/updates-to-storage-policy/)

[7] Chrome Developers (Workbox). workbox-background-sync Module Documentation (2026) [https://developer.chrome.com/docs/workbox/modules/workbox-background-sync/](https://developer.chrome.com/docs/workbox/modules/workbox-background-sync/)

[8] SQLite Documentation. Write-Ahead Logging (WAL) (2026) [https://www.sqlite.org/wal.html](https://www.sqlite.org/wal.html)

[9] SQLite Documentation. PRAGMA Statements (2026) [https://www.sqlite.org/pragma.html](https://www.sqlite.org/pragma.html)

[10] SQLite Documentation. Atomic Commit In SQLite (2026) [https://www.sqlite.org/atomiccommit.html](https://www.sqlite.org/atomiccommit.html)

[11] Android Developers. Task scheduling — WorkManager Guide (2026) [https://developer.android.com/topic/libraries/architecture/workmanager](https://developer.android.com/topic/libraries/architecture/workmanager)

[12] Apple Developer. BackgroundTasks Framework Documentation (2026) [https://developer.apple.com/documentation/backgroundtasks](https://developer.apple.com/documentation/backgroundtasks)

[13] Martin Kleppmann, Adam Wiggins, Peter van Hardenberg, Mark McGranaghan (Ink & Switch). Local-First Software: You Own Your Data, in spite of the Cloud (2019) [https://www.inkandswitch.com/local-first/](https://www.inkandswitch.com/local-first/)

[14] CRDT.tech (Martin Kleppmann et al.). Conflict-free Replicated Data Types Resources (2026) [https://crdt.tech/](https://crdt.tech/)

[15] Yjs Documentation. Shared Data Types & Document Compaction (2026) [https://docs.yjs.dev/](https://docs.yjs.dev/)

[16] Automerge Documentation. Local-First CRDT JSON Synchronization (2026) [https://automerge.org/docs/hello/](https://automerge.org/docs/hello/)

[17] R. Fielding, M. Nottingham, J. Reschke (IETF). RFC 9110: HTTP Semantics (§13 Conditional Requests, ETag & If-Match) (2022) [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

[18] MDN Web Docs. If-Match HTTP Request Header (2026) [https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/If-Match](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/If-Match)

[19] MDN Web Docs. HTTP 412 Precondition Failed (2026) [https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status/412](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status/412)

[20] PouchDB. Conflicts Guide — MVCC Revision Trees (2026) [https://pouchdb.com/guides/conflicts.html](https://pouchdb.com/guides/conflicts.html)

[21] Sandeep Kulkarni, Murat Demirbas, Deepak Madeppa, Bharadwaj Avva, Marcelo Leone (University at Buffalo CSE Tech Report 2014-04). Logical Physical Clocks and Consistent Snapshots in Globally Distributed Databases (2014) [https://cse.buffalo.edu/tech-reports/2014-04.pdf](https://cse.buffalo.edu/tech-reports/2014-04.pdf)

[22] web.dev. Storage for the web (2026) [https://web.dev/articles/storage-for-the-web](https://web.dev/articles/storage-for-the-web)

[23] Firebase. Access data offline — Cloud Firestore Documentation (2026) [https://firebase.google.com/docs/firestore/manage-data/enable-offline](https://firebase.google.com/docs/firestore/manage-data/enable-offline)

---

上一篇：[EDGE-15｜端侧与移动韧性｜前端与移动端发布韧性：灰度分桶、旧版本长尾协议兼容、动态下发与端侧 Kill Switch](./15-client-release-hotfix-longtail.md) · [目录](./README.md) · 下一篇：[EDGE-17｜边缘可观测与经济性｜全球 RUM 与合成拨测体系：真机埋点偏差、地区样本加权、TTFB/LCP 归因与假绿盲区](./17-global-rum-synthetic-observability.md)
