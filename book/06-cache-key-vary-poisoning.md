# EDGE-06｜缓存与源站防线｜缓存键设计与缓存投毒防线：查询参数爆炸、Vary 碎片化与 Web Cache Deception

> **一句话**：CDN 缓存键设宽了会把命中率砸到接近归零并打穿源站，设窄了或漏掉归一化则会打开缓存投毒（Web Cache Poisoning）、缓存欺骗（Web Cache Deception）与跨账号串号三道致命安全缺口；做好缓存键工程，核心是把「查询参数白名单、Vary 归一化、未键控头剥离与认证域硬隔离」固化为不可绕过的发布门禁。
>
> 🎯 **这篇文档解决什么问题**：拆解线上四类最常被当作「普通性能抖动」或「偶发页面错乱」的缓存键与投毒事故：1）营销投放刚上线带唯一 `fbclid`/`utm_*` 参数的落地页链接，50% 流量命中率瞬间跌到 `48%`，源站回源 QPS 放大 `13×`；2）后端研发在响应里顺手加了一句 `Vary: User-Agent`，单 POP 10 万缓存槽位连 `67` 个热 URL 都装不下，热区覆盖率从 `100%` 砸穿到 `0.33%`；3）攻击者只发 1 条携带未键控 `X-Forwarded-Host` 头的恶意请求，在 1 小时 TTL 内就能污染单个热点 POP 多达 `180 万` 次正常用户访问；4）大促抗 DDoS 时应急把边缘规则改成「忽略源站私有头强行缓存」，结果重演 Steam 2015 年圣诞节 90 分钟暴露约 `34,000` 名用户账单与账户信息的严重串号事故。
>
> 使用方式：第 1 章讲查询参数基数爆炸与白名单规范化；第 2 章拆解 `Vary` 碎片化与 `Accept-Encoding` 8× 键空间压缩；第 3 章剖析未键控输入导致的 Web Cache Poisoning 及其不对称放大算术；第 4 章解析路径混淆引发的 Web Cache Deception 与私有响应防串号基线；第 5 章复盘 Steam 2015 圣诞节官方公告、USENIX Security 2020/2022 Alexa Top 5K 实测及一起复合示意故障推演；值班排障可直接翻到第 6 章 Runbook。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **未剥离的唯一营销追踪参数能把源站回源放大 7–20 倍**：在 `100,000 QPS` 总流量、干净基线 CHR `96.0%`（稳态回源 `4,000.0 QPS`）的站点上，只要 `25.0%` 的请求带上了未剥离的唯一追踪参数（如 `fbclid`），有效 CHR 立即跌至 `72.00%`、源站回源升至 `28,000.0 QPS`（放大 `7.00×`）；当占比达到 `50.0%` 与 `80.0%` 时，有效 CHR 分别跌至 `48.00%` 与 `19.20%`，源站承压冲至 `52,000.0`（`13.00×`）与 `80,800.0 QPS`（`20.20×`，见算例 1）[[14]](https://developers.cloudflare.com/cache/how-to/cache-keys/) [[17]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/controlling-the-cache-key.html)。
- **`Vary: User-Agent` 等同于废掉 CDN，而归一化压缩能省掉 87.5% 存储冗余**：按 RFC 9111 §4.1，`Vary` 头指定的每个请求头都会成为二级缓存键的一部分，`Vary: *` 永远不会命中已有缓存 [[1]](https://datatracker.ietf.org/doc/html/rfc9111) [[15]](https://developers.cloudflare.com/cache/concepts/vary/)。在 `100,000` 槽位承载 `20,000` 热 URL 的模型中，无 `Vary` 覆盖率 `100.00%`，归一化为 3 类设备 × 2 种压缩（6 变体/URL）仍保住 `83.33%` 覆盖（`16,666.7` URL）；一旦直接放行 `Vary: User-Agent`（保守计 `1,500` 种活跃 UA），10 万槽位仅够放 `66.7` 个完整 URL（覆盖率 `0.33%`，见算例 2）。同理，把客户端 `24` 种高频原始 `Accept-Encoding` 写法归一为 `{br, gzip, identity}` 3 档，键空间直压 `8.0×`、冗余存储削减 `87.5%`（见算例 3）。
- **Web Cache Poisoning 具备百万级不对称攻击放大效应**：凡是能改变响应内容却未进入缓存键的请求成分（如 `X-Forwarded-Host`、被边缘剔除但被源站回显的 `utm_content` 或 Fat GET 请求体），都能被攻击者用作投毒载体 [[4]](https://portswigger.net/research/practical-web-cache-poisoning) [[5]](https://portswigger.net/research/web-cache-entanglement)。对单 POP `500 RPS` 的热点页面，攻击者只需 1 次投毒请求：在 `300 s` TTL 下可污染 `150,000` 次正常访问，在 `3,600 s`（1 小时）TTL 下污染 `1,800,000` 次，在 `86,400 s`（24 小时）TTL 下更是高达 `43,200,000` 次（见算例 4）。
- **Web Cache Deception 与凭证误缓存直接导致账号隐私泄露，自动化发现比 Purge 速度更决定损害上限**：2015 年 12 月 25 日 Steam 商店在应对 2,000% 流量 DoS 攻击时下发错误缓存规则，在 `11:50–13:20 PST` 的 90 分钟内将认证用户页面写入共享缓存，影响约 `34,000` 名用户 [[12]](https://store.steampowered.com/oldnews/19852)；USENIX Security 2020 对 Alexa Top 5K 中 `340` 个高关注站点开展实测，也在 `25` 个站点检出 Web Cache Deception 漏洞（首轮 `295` 站检出 `16` 个，占 `5.4%`）[[10]](https://www.usenix.org/conference/usenixsecurity20/presentation/mirheidari)。在 `40 RPS`（6 独立账户/s 入池）示意模型下，即便全局 Purge 只需 `15 s`，把发现时长从 `90 min` 压到 `5 min` 仍可将潜在暴露账号从 `32,490` 降到 `1,890`（减少 `94.2%`，见算例 5）。

本篇在全书四个核心维度上的落点如下：在路由与收敛维度上，解释边缘代理与中心源站在 URI 路径分隔符和点段规范化上的差异如何制造安全缝隙；在命中与护源维度上，定量拆解查询参数爆炸、`Vary` 碎片化与 `Accept-Encoding` 归一化对边缘命中率与存储空间的直接支配；在端网与体验维度上，说明缓存投毒与跨账号串号如何把单点请求误差瞬间扩散给全球正常终端用户；在经济与韧性维度上，用 RFC 9211 `Cache-Status` 诊断头、Cache Deception Armor 与白名单发布门禁把回源浪费与数据泄露同时挡在上线之前。

![安全且高命中的缓存键需在路径、参数、Vary 与私有隔离四层设防](assets/06-cache-key-vary-poisoning/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 营销链接上线为何打爆源站、剔除参数为何会引出投毒 | 默认缓存键、Query 白名单、`querystring.filter` 与字典排序 | Fastly VCL、CloudFront Cache Policy |
| 第 2 章 | `Vary: User-Agent` 为何废掉缓存、`Accept-Encoding` 怎么压缩 | RFC 9111 §4.1、设备分桶、`br/gzip/identity` 3 档归一化 | Cloudflare Vary、NGINX `map` |
| 第 3 章 | 1 次恶意请求为何能污染数百万正常访客 | 未键控头（`X-Forwarded-Host`）、Fat GET、参数遮蔽投毒 | RFC 9211 `Cache-Status`、安全扫描 |
| 第 4 章 | 访问 `/profile/x.css` 为何泄露私密页、抗攻击切缓存为何串号 | 路径解析差异、Cache Deception Armor、`Set-Cookie` 硬隔离 | Cloudflare Cache Rules、源站 `no-store` |
| 第 5 章 | 真实大规模串号与全网 WCD 漏洞长什么样 | Steam 2015 官方公告、USENIX Security 2020/2022 与示意推演 | Valve 公告、PortSwigger 论文 |
| 第 6 章 | 值班排查命中骤跌、疑似投毒或私有响应泄露怎么处置 | 12 项量化检查清单、键诊断与一键止血动作 | `curl`、`Cache-Status`、紧急 Purge |

---

## 第 1 章 · 查询参数基数爆炸与白名单规范化

共享 HTTP 缓存（RFC 9111 §2）的主缓存键（Primary Cache Key）至少由请求方法与目标 URI（包含协议 Scheme、主机名 Host、完整路径与查询字符串 Query String）共同构成 [[1]](https://datatracker.ietf.org/doc/html/rfc9111)。这套默认规则对纯静态文件足够安全，但放在现代互联网营销与广告归因生态中，却藏着一颗随流量按比例引爆的定时炸弹。

### 1.1 算例 1：唯一追踪参数如何把命中率砸到 19.2%

社交媒体与广告平台会在外链 URL 后自动拼接每个点击都唯一的追踪参数，例如 Facebook 的 `fbclid`、Google Ads 的 `gclid`、邮件推广的 `mc_cid`/`utm_term` 或站内防缓存时间戳 `_t`。在默认全量 Query 入键的 CDN 上，同一个静态商品页 `/item/8821` 只要被不同用户带上不同 `fbclid`，就会被边缘散列成成千上万个完全不同的缓存键，每一条都变成「只访问一次即冷淘汰」的穿透请求。

设全站总流量为 $`Q_{\mathrm{total}} = 100{,}000\text{ QPS}`$，干净流量稳态请求命中率 $`\mathrm{CHR}_{\mathrm{clean}} = 96.0\%`$（稳态回源 $`4{,}000.0\text{ QPS}`$）。当比例为 $`\alpha`$ 的请求携带唯一随机追踪参数且未被边缘剥离时，有效命中率与源站回源 QPS 为：

$$
\mathrm{CHR}_{\mathrm{eff}} = (1 - \alpha)\cdot \mathrm{CHR}_{\mathrm{clean}}, \qquad Q_{\mathrm{origin}} = Q_{\mathrm{total}}\cdot (1 - \mathrm{CHR}_{\mathrm{eff}})
$$

按 `calc/06.py` 算例 1 核算不同追踪参数占比下的源站冲击：

| 唯一追踪参数请求占比 ($`\alpha`$) | 有效边缘 CHR | 源站回源 QPS | 相对干净基线放大倍数 |
|---:|---:|---:|---:|
| 0.0%（干净基线） | 96.00% | 4,000.0 | 1.00× |
| 10.0% | 86.40% | 13,600.0 | 3.40× |
| 25.0% | 72.00% | 28,000.0 | 7.00× |
| 50.0% | 48.00% | 52,000.0 | 13.00× |
| 80.0% | 19.20% | 80,800.0 | 20.20× |

![半数流量带未剥离追踪参数时 CHR 跌至 48%，源站回源放大 13 倍](assets/06-cache-key-vary-poisoning/fig-02.svg)

图 2 的数字非常刺眼：只需要一场全网大促把 `25.0%` 的自然流量变成带 `fbclid`/`gclid` 的投放点击，源站回源就会放大 `7.00×` 到 `28,000.0 QPS`；如果大促主入口 `50.0%` 以上流量来自带唯一跟踪码的推广页，回源瞬间拉到 `52,000.0 QPS`（`13.00×`），即便边缘带宽和机器丝毫不缺，中心应用集群和数据库也会在几分钟内崩溃。

### 1.2 白名单入键、字典排序与「未键控参数」反噬陷阱

主流 CDN 均提供了成熟的查询参数治理原语：AWS CloudFront Cache Policy 允许精确声明哪些查询参数进入缓存键（支持 `None`、`Whitelist`、`AllExcept` 与 `All`）[[17]](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/controlling-the-cache-key.html)；Cloudflare Cache Rules 支持自定义 Cache Key 与 `Sort query string` 参数字典序重排（把 `?b=2&a=1` 与 `?a=1&b=2` 合并成同一缓存键）[[14]](https://developers.cloudflare.com/cache/how-to/cache-keys/) [[16]](https://developers.cloudflare.com/cache/how-to/cache-rules/settings/)；Fastly VCL 则提供 `querystring.filter` 与 `querystring.filter_except` 函数在生成哈希前做参数过滤 [[18]](https://www.fastly.com/documentation/reference/vcl/functions/query-string/querystring-filter/)。

工程落地有两条常被踩穿的边界：

- **优先白名单（Allowlist），避免黑名单（Denylist）追着广告平台跑**：营销渠道每隔几个月就会新增追踪参数（`ttclid`、`msclkid`、`s_cid` 等），靠黑名单人工增补永远慢半拍；凡是可缓存路径（静态资源、文章页、商品详情页），只显式放行真正决定页面内容的参数（例如 `page`、`lang`、`sku`），其余参数一律移出缓存键。
- **移出缓存键的参数，最好同时从回源请求中剥离**：James Kettle 在 *Web Cache Entanglement*（2020）中专门揭示了「未键控参数投毒（Unkeyed Query Parameter Poisoning）」——如果 CDN 仅把 `utm_content` 从缓存键里剔除，却依然把原始 `utm_content` 透传给后端源站，而源站模板又不小心把完整请求 URL 或 `utm_content` 回显进 `<link rel="canonical">` 或 JS 脚本里，攻击者就能借 `utm_content='"><script>...` 直接给干净 URL 投毒 [[5]](https://portswigger.net/research/web-cache-entanglement)。因此，安全且彻底的做法是在边缘层直接把非白名单参数从回源 URI 中剥离（前端埋点脚本只在浏览器内存读 `window.location.search`，后端根本不需要看见 `utm_*`）。

---

## 第 2 章 · `Vary` 碎片化与请求头归一化算术

除了 URI 和查询参数，同一个 URL 往往需要按客户端能力返回不同表示（Representation），比如向支持 Brotli 的浏览器返回 `br` 压缩体、向移动端返回轻量布局。HTTP 用响应头 `Vary`（RFC 9110 §12.5.5 与 RFC 9111 §4.1 [[1]](https://datatracker.ietf.org/doc/html/rfc9111) [[2]](https://datatracker.ietf.org/doc/html/rfc9110)）通知共享缓存把指定请求头纳入二级缓存键。但 `Vary` 是一把锋利的双刃剑：一旦把高基数请求头放进 `Vary`，边缘缓存容量会在瞬间被碎成粉末。

### 2.1 算例 2：`Vary: User-Agent` 如何把 10 万槽位打到 0.33% 覆盖

按 RFC 9111 §4.1，共享缓存只有在请求中所有 `Vary` 指定头的值与已存响应完全匹配（经协议规范化后）时才可复用；如果源站返回 `Vary: *`，规范强制规定其永远无法匹配任何后续请求，等效于彻底绕过缓存 [[1]](https://datatracker.ietf.org/doc/html/rfc9111) [[15]](https://developers.cloudflare.com/cache/concepts/vary/)。

生产中更隐蔽的杀手是 `Vary: User-Agent`、`Vary: Cookie` 或未归一化的 `Vary: Accept-Language`。不同浏览器内核、小版本号、操作系统补丁号和手机型号组合出的公网活跃 `User-Agent` 字符串轻松突破数千乃至数万种。按 `calc/06.py` 算例 2 量化一个单 POP 拥有 `100,000` 个对象槽位、承载 `20,000` 个热 URL 的边缘节点在五种 `Vary` 策略下的覆盖能力：

| `Vary` 与归一化策略 | 每 URL 变体数 | 装满 2 万热 URL 所需槽位 | 10 万槽最多完整覆盖 URL 数 | 热 URL 覆盖率 |
|---|---:|---:|---:|---:|
| 无 `Vary`（纯静态单变体） | 1 | 20,000 | 20,000.0 | 100.00% |
| 归一化：3 设备 × 2 压缩（推荐） | 6 | 120,000 | 16,666.7 | 83.33% |
| 未归一化 `Accept-Encoding`(12) × 3 设备 | 36 | 720,000 | 2,777.8 | 13.89% |
| `Vary: User-Agent`（保守计 `1,500` 活跃 UA） | 1,500 | 30,000,000 | 66.7 | 0.33% |
| `Vary: *` 或 `Vary: Cookie`（每会话唯一） | 每会话唯一 | ∞ | 0.0 | 0.00% |

![Vary: User-Agent 把 10 万槽位的热 URL 覆盖率从 100% 砸穿至 0.33%](assets/06-cache-key-vary-poisoning/fig-03.svg)

图 3 的对比足够让任何架构评审当场叫停 `Vary: User-Agent`：哪怕最保守只按 `1,500` 种活跃 UA 算，装满 2 万个热 URL 也需要整整 `3,000 万` 个缓存槽位，10 万槽位连 `67` 个完整热 URL 都装不下（覆盖率 `0.33%`），边缘缓存几乎沦为纯透明转发代理。正确做法是在边缘前置层解析 `User-Agent` 并映射为极低基数的自定义头（如 `X-Device-Type: desktop | mobile | bot` 共 3 档），仅把该归一化头放入缓存键与回源请求。

### 2.2 算例 3：`Accept-Encoding` 归一化带来 8 倍键压缩与 87.5% 空间节约

即便是公认最常规的 `Vary: Accept-Encoding`，如果不经边缘归一化也会制造严重碎片。公网客户端发送的 `Accept-Encoding` 写法五花八门：`"gzip, deflate, br"`、`"br, gzip"`、`"gzip, deflate, br, zstd"`、带质量权重 `"gzip;q=1.0, br;q=0.8"`、大小写混合、多余空格或缺失该头，高频原始变体轻松达到 `24` 种以上。

按 `calc/06.py` 算例 3，如果在边缘入口按服务端真实支持的压缩集合（优先 `br`，其次 `gzip`，否则 `identity`）把这 `24` 种原始字符串归一化为 3 个规范值：
- 每个 URL 的压缩变体键数量从 `24` 压至 `3`，键空间直接压缩 `8.0×`；
- 相同热 URL 在缓存内存与 NVMe 中不再重复存放 8 份内容完全相同的压缩副本，冗余存储占比直接削减 `87.5%`。

![Accept-Encoding 归一化为 3 档把压缩变体键压缩 8 倍、省 87.5% 空间](assets/06-cache-key-vary-poisoning/fig-04.svg)

下面是一段自建 NGINX 边缘代理的完整归一化配置示例，在进入 `proxy_cache` 之前把 `Accept-Encoding` 压缩为 3 档、把设备类型压为 3 档，并剥离危险的未键控代理头：

```nginx
# 1. Accept-Encoding 归一化为 {br, gzip, identity} 3 档（排除 ;q=0 显式拒绝）
map $http_accept_encoding $norm_ae {
    default                                 "identity";
    "~*\bbr\b(?!\s*;\s*q=0(?:\.0+)?\b)"     "br";
    "~*\bgzip\b(?!\s*;\s*q=0(?:\.0+)?\b)"   "gzip";
}

# 2. 设备类型归一化为 {mobile, bot, desktop} 3 档，替代 Vary: User-Agent
map $http_user_agent $norm_device {
    default                       "desktop";
    "~*(googlebot|bingbot|bot)"   "bot";
    "~*(iphone|android|mobile)"   "mobile";
}

# 3. 仅保留白名单参数 lang，避免未键控查询参数透传回源
map $arg_lang $clean_args {
    default  "lang=$arg_lang";
    ""       "";
}

server {
    location /articles/ {
        # 缓存键与回源参数同步收敛为白名单，经 rewrite break 生效后转发上游
        set $args          $clean_args;
        rewrite            ^ $uri break;
        proxy_cache        edge_cache;
        proxy_cache_key    "$scheme$host$uri$is_args$args|$norm_device|$norm_ae";
        proxy_set_header   Accept-Encoding $norm_ae;
        proxy_set_header   X-Device-Type $norm_device;
        # 清零高频未键控投毒头，阻断源站错误信任
        proxy_set_header   X-Forwarded-Host "";
        proxy_set_header   X-Original-URL "";
        proxy_set_header   X-Rewrite-URL "";
        proxy_set_header   Forwarded "";
        proxy_pass         https://origin_pool;
    }
}
```

---

## 第 3 章 · Web Cache Poisoning：未键控输入与百万级投毒放大

当一个 HTTP 请求成分没有进入边缘缓存键（称为 Unkeyed Input），却被后端应用用来动态构造可缓存的响应体、重定向目标或静态资源链接时，Web Cache Poisoning 就成立了 [[4]](https://portswigger.net/research/practical-web-cache-poisoning) [[8]](https://portswigger.net/web-security/web-cache-poisoning)。

![缓存投毒与缓存欺骗攻击方向相反，防护手段需精准区分](assets/06-cache-key-vary-poisoning/fig-05.svg)

### 3.1 四类最隐蔽的未键控投毒载体

PortSwigger Research 在 2018–2024 年的三篇标志性研究（James Kettle 2018/2020 与 Martin Doyhenard 2024）中系统梳理了真实生产环境中反复中招的未键控投毒与路径混淆路径 [[4]](https://portswigger.net/research/practical-web-cache-poisoning) [[5]](https://portswigger.net/research/web-cache-entanglement) [[6]](https://portswigger.net/research/gotta-cache-em-all)：

- **未键控反向代理头（`X-Forwarded-Host` / `X-Forwarded-Scheme` / `X-Original-URL`）**：大量 Web 框架默认信任 `X-Forwarded-Host` 来拼接绝对资源 URL（如 `<script src="https://attacker.tld/app.js">`）或 `301` 重定向目标。只要边缘缓存键未包含该头又未剥离它，攻击者发一次探测请求即可把全站首页的脚本源篡改并缓存 [[4]](https://portswigger.net/research/practical-web-cache-poisoning)。
- **带请求体的 Fat GET 请求**：HTTP 缓存键几乎从不包含请求体（Body），但部分后端框架允许 `GET` 请求从 Body 读取参数覆盖 Query String 参数，攻击者发送一条携带恶意 Body 的 `GET /page?id=1` 即可将畸形响应写入 `/page?id=1` 的共享缓存槽 [[5]](https://portswigger.net/research/web-cache-entanglement)。
- **未键控查询参数与参数分隔符差异（Parameter Cloaking）**：边缘若按 `&` 切分参数剥离了 `utm_content`，而后端应用框架（如部分 Ruby/Java 栈）同时把分号 `;` 当作参数分隔符，攻击者构造 `?id=1&utm_content=x;callback=evil` 时，边缘以为 `;callback=evil` 属于被剥离的 `utm_content` 从而未入键，后端却解析出独立的 `callback=evil` 并写入缓存 [[5]](https://portswigger.net/research/web-cache-entanglement)。
- **错误状态码投毒（Cache Poisoned DoS, CPDoS）**：若边缘错误配置了缓存 `400`/`403`/`500` 等错误响应，攻击者只需发送一条携带超大畸形头或非法字符的请求（该头不在缓存键内），诱发源站返回 `400 Bad Request` 并被边缘按正常 URL 键缓存，即可用极低带宽把全球热点页面持续变成 400 黑洞。

### 3.2 算例 4：单次投毒请求的百万级受害放大倍数

Web Cache Poisoning 在攻防经济性上极度不对称：攻击者不需要 DDoS 级别的僵尸网络，只需要在缓存过期那一秒抢先打中 1 次未命中请求，就能借助 CDN 自己的全球分发能力把毒响应广播给所有正常访客。按 `calc/06.py` 算例 4 核算一个单 POP `500 RPS` 的热点页面在不同 TTL 下的单次投毒杀伤半径：

| 边缘缓存 TTL | 单次投毒请求污染访问量 | 单请求放大倍数 | 维持 1 小时持续污染需攻击次数 | 1 小时累计受害请求数 |
|---:|---:|---:|---:|---:|
| 60 s（1 分钟） | 30,000 次 | 30,000× | 60.0 次/小时 | 1,800,000 次 |
| 300 s（5 分钟） | 150,000 次 | 150,000× | 12.0 次/小时 | 1,800,000 次 |
| 3,600 s（1 小时） | 1,800,000 次 | 1,800,000× | 1.0 次/小时 | 1,800,000 次 |
| 86,400 s（24 小时） | 43,200,000 次 | 43,200,000× | 1.0 次/天 | 1,800,000 次（首小时） |

![500 RPS 热点页面遭遇一次 1 小时投毒即可污染 180 万次访问](assets/06-cache-key-vary-poisoning/fig-06.svg)

图 6 给出的防线启示十分明确：不能靠缩短 TTL 防投毒（把 TTL 降到 60 s 既挡不住每分钟发 1 次保活的自动化脚本，又会先把自己源站打挂）；根治投毒靠的是在边缘入口彻底掐断未键控输入通道——在边界代理上清空或用可信边缘值强制覆写所有 `X-Forwarded-*`/`Forwarded`/`X-Original-URL` 头，拒绝带非零 `Content-Length` 的 `GET`/`HEAD` 请求（阻断 Fat GET），禁止缓存 `400`/`403`/`5xx` 异常错误响应，并强制对剥离出缓存键的查询参数同时做回源剥离。

---

## 第 4 章 · Web Cache Deception 与私有响应防串号基线

如果说 Web Cache Poisoning 是「攻击者写毒、受害者读毒」，那么 Web Cache Deception（WCD，缓存欺骗）则是方向完全相反的「诱导受害者把自己的私有页面写进共享缓存、再由攻击者读走」[[7]](https://portswigger.net/web-security/web-cache-deception) [[9]](https://omergil.blogspot.com/2017/02/web-cache-deception-attack.html)。

### 4.1 路径解析差异如何骗过 CDN 缓存私有响应

Omer Gil 在 2017 年 2 月首次系统披露 WCD 攻击链 [[9]](https://omergil.blogspot.com/2017/02/web-cache-deception-attack.html)：假设登录用户访问 `https://example.com/account/profile` 返回含个人邮箱、CSRF Token 与账单的私有 HTML，而后端路由器对不存在的子路径默认回退渲染 `/account/profile`。攻击者只需诱使已登录受害者点击 `https://example.com/account/profile/nonexistent.css`：

1. 受害者浏览器带着真实登录 Cookie 请求该链接，CDN 查缓存未命中，透传给源站；
2. 源站忽略末尾 `/nonexistent.css`，返回受害者本人的 `200 OK` 私有 HTML（且响应缺少 `Cache-Control: private, no-store`）；
3. CDN 仅凭 URL 后缀 `.css` 误以为这是公共静态样式表，将其存入共享缓存；
4. 攻击者随后不带任何 Cookie 直接访问同一 URL，从 CDN 边缘原样读出受害者的私密页面。

Martin Doyhenard 在 2024 年的 *Gotta cache 'em all* 中进一步将路径解析差异推向纵深：即便后端不宽容多余子路径，只要边缘 CDN 与源站在路径分隔符（如分号 `;`、编码斜杠 `%2f`、问号编码 `%3f`）或点段规范化（Dot-Segment Normalization，如 `/static/..%2faccount`）上存在细微不一致，依然能构造出「边缘以为命中静态目录 `/static/`、源站解析为动态私有接口 `/account`」的高危欺骗链 [[6]](https://portswigger.net/research/gotta-cache-em-all)。

### 4.2 算例 5：私有响应误缓存的发现窗口与自动化止血收益

相比定向诱骗单个受害者的 WCD，运维侧更惨烈的事故是「配置错误导致整个认证动态域被边缘误缓存」——只要有正常用户浏览账户或结算页，边缘就会把 A 用户的私密页面直接缓存并下发给 B 用户。按 `calc/06.py` 算例 5 建模：假设认证账户页承接 `40 RPS` 访问，其中每秒约 `6.0` 个独立登录账户的私有页面写入错误共享缓存槽并暴露给他人，对比三种发现窗口叠加 `15 s` 全局 Purge 止血的累计暴露规模：

| 发现与告警模式 | 发现时长 | 全局 Purge 耗时 | 总暴露时长 | 估算累计暴露独立账号数 | 较 90 min 事故削减比例 |
|---|---:|---:|---:|---:|---:|
| 自动化内容类型/Cookie 告警（推荐） | 5 min | 15.0 s | 315.0 s | 1,890 账号 | -94.2% |
| 人工值班接到客诉定位 | 30 min | 15.0 s | 1,815.0 s | 10,890 账号 | -66.5% |
| 90 min 长窗口（对标 Steam 2015 时长） | 90 min | 15.0 s | 5,415.0 s | 32,490 账号 | 基准 |

![私有页误缓存发现从 90 分钟压至 5 分钟可减少 94% 泄露账号](assets/06-cache-key-vary-poisoning/fig-07.svg)

图 7 说明了为什么「快 Purge」远远不够——即便 Purge 只要 15 秒，靠用户去社交平台投诉才发现事故，90 分钟里已经有三万多个账号隐私暴露在外。真正把防线前置到上线前与 5 分钟内的，是四条纵深硬约束：

- **源站响应头纪律**：所有携带认证态或用户私有数据的响应，统一在应用中间件显式返回 `Cache-Control: private, no-store`，绝不依赖 CDN 默认策略来猜哪些页面不能缓存 [[13]](https://blog.cloudflare.com/understanding-our-cache-and-the-web-cache-deception-attack/)。
- **静态后缀与 `Content-Type` 强匹配（Cache Deception Armor）**：在边缘开启类似 Cloudflare Cache Deception Armor 的校验机制——当请求 URL 以 `.css`/`.js`/`.jpg` 等静态后缀结尾，但源站返回的 `Content-Type` 却是 `text/html` 或 `application/json` 时，边缘直接拒绝缓存（需注意源站显式缓存头或 Edge Cache TTL 规则可能覆盖该防护），并配合边缘日志规则对这类后缀与 MIME 错配触发实时安全告警 [[16]](https://developers.cloudflare.com/cache/how-to/cache-rules/settings/)。
- **动静域物理隔离 + `Set-Cookie` 拒入池**：把公共静态资源放到无 Cookie 独立域名（`static.example.net`），并在动态认证域上硬性规定：凡响应携带 `Set-Cookie` 或请求携带认证 Cookie/`Authorization` 且未显式标注 `Cache-Control: public` 时，边缘严防写入共享缓存 [[19]](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)。
- **开启 RFC 9211 `Cache-Status` 标准化观测**：在预发与采样诊断链路输出 `Cache-Status` 头（含 `hit`/`fwd`/`ttl`/`stored`/`key` 参数 [[3]](https://datatracker.ietf.org/doc/html/rfc9211)），让自动化巡检脚本每分钟抽查登录态探测请求，一旦发现任何认证接口出现 `hit` 或 `stored`，5 分钟内自动熔断该规则并触发全前缀 Purge。

![缓存键与防投毒发布前六项硬门禁：把风险挡在上线之前](assets/06-cache-key-vary-poisoning/fig-09.svg)

---

## 第 5 章 · 典型故障与公开事故：认证缓存串号与全网 WCD 普查

![从 Steam 圣诞 3.4 万账号串号到 2024 路径分隔符研究敲响警钟](assets/06-cache-key-vary-poisoning/fig-08.svg)

### 5.1 【公开事故】Valve Steam 商店 2015-12-25 圣诞节应急缓存误配致约 3.4 万账号串页

- **背景与时间**：2015 年 12 月 25 日圣诞节清晨，Steam 商店遭遇大规模拒绝服务（DoS）攻击，商店流量较 Steam 大促平均流量激增 `2,000%`；为保护 Steam 商店源站并维持正常流量路由，Steam 的 Web 缓存合作方先后部署了两轮应急缓存规则 [[12]](https://store.steampowered.com/oldnews/19852)。
- **故障根因与影响**：在应对第二波攻击时部署的第二份缓存配置存在缺陷，错误地缓存了已认证用户的 Web 流量。Valve 于 2015 年 12 月 30 日发布的官方公告确认，在太平洋标准时间 `11:50 PST` 至 `13:20 PST`（90 分钟）期间，约 `34,000` 名用户（about 34k users）的商店页面请求可能被缓存在边缘并返回给了其他用户；症状从看到错误语言的商店首页，到看到他人的账户或结算页面（视页面而定，可能包含账单地址、Steam Guard 手机号末四位、购买记录、信用卡号末两位及电子邮箱；不包含完整信用卡号、密码，亦不足以代为登录或交易）[[12]](https://store.steampowered.com/oldnews/19852)。
- **处置与启示**：定位问题后，Valve 紧急关闭 Steam 商店，审查全部缓存配置并部署修复规则，直到确认所有合作方边缘节点均已更新配置且彻底 Purge 全部边缘缓存后才重新开放商店 [[12]](https://store.steampowered.com/oldnews/19852)。这起经典事故给全球边缘 SRE 刻下一条不可逾越的红线：在面对 DDoS 流量高压时，绝不能为了临时减压而对带登录态的动态业务域仓促上线「强行忽略认证态/私有头」的激进缓存规则。

### 5.2 【公开事件·审计报告】USENIX Security 2020 / 2022 对 Alexa Top 5K 的 WCD 实测普查

- **研究范围与结果**：Seyed Ali Mirheidari 等人在 USENIX Security 2020 发表 *Cached and Confused: Web Cache Deception in the Wild*，首次对互联网大规模站点开展 Web Cache Deception 实测审计，针对 Alexa Top 5,000 中 `340` 个高关注站点量化评估 WCD 普遍性：首轮 `295` 个站点中检出 `16` 个（`5.4%`）存在 WCD 漏洞，14 个月后扩展至 `340` 个站点并叠加路径混淆变体后共检出 `25` 个漏洞站点（其中 `11` 个仅被路径混淆变体攻破），包含直接泄露个人私密数据乃至可用于接管账号的认证/授权令牌的严重案例 [[10]](https://www.usenix.org/conference/usenixsecurity20/presentation/mirheidari)。
- **后续演进**：同一研究团队在 USENIX Security 2022（*Web Cache Deception Escalates!* [[11]](https://www.usenix.org/conference/usenixsecurity22/presentation/mirheidari)）与 PortSwigger 2024 研究（[[6]](https://portswigger.net/research/gotta-cache-em-all)）进一步证实，即便站点封堵了简单的 `/profile/a.css` 追加模式，边缘 CDN 与源站在编码字符、分号分隔符与 `..` 点段规范化上的差异仍持续催生新的 WCD 与投毒通道。

### 5.3 【示意】大促投放叠加 `Vary: User-Agent` 引发回源 13 倍过载与未键控头投毒

以下为按机制构造的示意场景，数字为 `calc/06.py` 算例推演结果。

某跨国零售站点稳态流量 `100,000 QPS`、干净 CHR `96.0%`（回源 `4,000.0 QPS`），活动前一天同时上线了两项未经缓存键门禁校验的改动：一是社交广告投放为 `50.0%` 的落地页点击附带了唯一 `fbclid` 参数且边缘未配 Query 白名单；二是后端微服务为兼容新旧移动端页面在响应头增加了 `Vary: User-Agent`，同时页面模板用请求里的 `X-Forwarded-Host` 拼接社交分享卡片 URL：
- **命中崩塌**：`50.0%` 的唯一追踪参数直接把有效 CHR 拖到 `48.00%`，源站回源冲到 `52,000.0 QPS`（放大 `13.00×`）；与此同时 `Vary: User-Agent` 将单 POP 10 万缓存槽位的热 URL 覆盖率砸穿至 `0.33%`（仅能装下 `66.7` 个热 URL），剩余原本干净的流量也几乎全穿透，源站迅速进入过载熔断。
- **叠加投毒风险**：安全巡检在排查响应头时同时发现，边缘未剥离 `X-Forwarded-Host` 且未入键，在 `3,600 s` TTL 的活动首页（单 POP `500 RPS`）上仅 1 条探测请求即可污染后续 `1,800,000` 次正常访问。
- **根治动作**：上线 Query 白名单（边缘过滤 `fbclid`/`utm_*` 并同时剥离回源）+ `Sort query string`；用边缘映射的 `X-Device-Type`（3 档）与规范化 `Accept-Encoding`（3 档，键空间压缩 `8.0×`；热区主流量落于 `br`/`gzip` 2 档共 6 变体/URL 时 10 万槽覆盖回升至 `83.33%`，3 档全存共 9 变体/URL 时为 `55.56%`）彻底替换 `Vary: User-Agent`；边界统一清空 `X-Forwarded-Host`/`X-Original-URL` 并把上述四项写入 CI 自动化回归门禁。

---

## 第 6 章 · Runbook：缓存键基数爆炸、Vary 碎片化与投毒/串号排障清单

- [ ] **1. 量化排查查询参数导致的缓存键基数爆炸**：在边缘实时日志抽样过去 10 分钟 `MISS` 请求的 Top 20 查询参数名，计算带唯一追踪参数（`utm_*`/`fbclid`/`gclid`/`_t`）请求占总请求的比例；判定：追踪参数请求占比 > `5%` 且仍进入缓存键时，立即在 CDN Cache Policy / VCL 切换为「仅白名单参数入键 + 字典序排序」，并同步对回源 URI 剥离非白名单参数。
- [ ] **2. 审计全站响应的 `Vary` 头黑名单（阻断碎片化）**：对核心域名 Top 50 路径批量拉取响应头：`for p in / /static/app.js /api/feed; do curl -sSI -H "Accept-Encoding: gzip, br" "https://<domain>$p" | grep -iE '^(http/|vary:|cache-control:|cache-status:|x-cache|cf-cache-status)'; done`；判定：任何可缓存路径返回 `Vary: *`、`Vary: User-Agent`、`Vary: Cookie` 或 `Vary: Authorization` 时，立即在源站移除并在边缘改用归一化低基数头（≤ 3 类设备 × 3 档压缩）。
- [ ] **3. 验证 `Accept-Encoding` 边缘归一化是否生效**：先用真实 `GET` 请求预热至命中，再用不同顺序的 `Accept-Encoding` 头连续发 `GET` 请求：`curl -sS -D - -o /dev/null -H "Accept-Encoding: gzip, br" "https://<domain>/static/app.js" | grep -iE '^(http/|x-cache|cf-cache-status|cache-status:|age:|vary:|content-encoding:)'` 与 `curl -sS -D - -o /dev/null -H "Accept-Encoding: br, gzip, deflate" "https://<domain>/static/app.js" | grep -iE '^(http/|x-cache|cf-cache-status|cache-status:|age:|vary:|content-encoding:)'`；判定：在确认首次序列已达 `HIT` 后，换顺序请求仍出现 `MISS` 且 `Age` 归零（且两次 `Content-Encoding` 一致）说明未做压缩头归一化，需在边缘统一改写为 `{br, gzip, identity}`。
- [ ] **4. 主动探测未键控代理头投毒面（`X-Forwarded-Host` 等）**：仅在预发环境或已确认进入缓存键的隔离参数上逐头单独探测（切勿在已忽略未知 Query 参数的生产域名上盲目用 `?cb=...` 打首页 `/` 以免直接投毒）：分别执行 `curl -sS -D - -H "X-Forwarded-Host: canary-poison.invalid" "https://<staging_domain>/?<keyed_param>=cb-$(date +%s)" | grep -i "canary"` 与单独携带 `-H "X-Original-URL: /canary"` 的探测请求，再用不带恶意头的二次纯净请求访问同一 URL 验证是否命中缓存；判定：任一请求出现 `canary` 回显或二次纯净请求命中带 `canary` 的响应时，立即在边缘入口清空所有非可信 `X-Forwarded-*`/`Forwarded`/`X-Original-URL`/`X-Rewrite-URL` 头并修复源站信任配置。
- [ ] **5. 检查 Fat GET 与未键控参数反射风险**：在预发或已确认入键的隔离参数上分别发送带 Body 的 `GET` 请求与分号分隔参数探测：`curl -sS -D - -X GET -d "id=canary" "https://<staging_domain>/page?id=1&<keyed_param>=cb-$(date +%s)" | grep -i "canary"` 与 `curl -sS -D - "https://<staging_domain>/page?id=1&utm_content=x;id=canary&<keyed_param>=cb-$(date +%s)" | grep -i "canary"`；判定：边缘透传了 `GET` Body 或被剔除参数后的 `;` 子参数并被源站渲染进可缓存响应时，在边缘 WAF/规则层直接拒绝携带 `Content-Length > 0` 的 `GET`/`HEAD` 请求，并对非白名单参数连同分号尾段一并从回源 URI 剥离。
- [ ] **6. 排查错误状态码缓存投毒（CPDoS）配置**：检查 CDN 与自建 NGINX 的 `proxy_cache_valid` 配置及边缘错误缓存规则；判定：若配置了对 `400`、`403`、`413`、`431` 或 `5xx` 的长时间公共缓存（> `10 s`），立即将其缓存时长设为 `0`（仅对经评估的固定 `404` 静态缺页允许短负缓存，并确保不因畸形头触发）。
- [ ] **7. 主动验证 Web Cache Deception 路径与扩展名防线**：先携带测试账号登录态 Cookie 分别探测追加静态后缀与点段混淆（加 `--path-as-is` 防止 curl 本地折叠 `..`）：`u="https://<domain>/account/profile/test-$(date +%s).css"; curl -sS -D - -o /dev/null -b "session=<test_cookie>" "$u" | grep -iE '^(http/|content-type:|cache-control:|x-cache|cf-cache-status|cache-status)'` 与 `curl -sS --path-as-is -D - -o /dev/null -b "session=<test_cookie>" "https://<domain>/static/..%2faccount/profile" | grep -iE '^(http/|content-type:|cache-control:|x-cache|cf-cache-status|cache-status)'`，随后用不带 Cookie 的匿名请求复查同一 URL `$u`；判定：返回 `200 OK` 且 `Content-Type: text/html` 却缺少 `private, no-store`，或匿名复查出现 `HIT`/`stored` 标记时，立即在动态路由开启 `private, no-store`、启用 Cache Deception Armor 并对齐边缘与源站路径规范化规则。
- [ ] **8. 核查认证响应与 `Set-Cookie` 严防入池规则**：在边缘日志中检索所有同时满足 `cache_status == HIT` 且 `(resp_has_set_cookie == true OR path_prefix IN ['/account', '/checkout', '/api/me'])` 的异常记录；判定：5 分钟内检出 ≥ `1` 条命中即触发 P0 安全告警，立即回滚最近边缘缓存规则变更并对受影响前缀执行全网紧急 Purge。
- [ ] **9. 应急抗 DDoS 缓存规则变更前的三项红线复核**：在遭遇流量攻击准备紧急加严边缘缓存规则时，变更审批单核查三项：1）是否限定仅作用于无 Cookie 静态域或明确公开的匿名路径；2）是否保留对 `Set-Cookie` 与 `Cache-Control: private/no-store` 的尊重；3）是否先在 1% 灰度验证双测试账号无串页；判定：任一项未满足则禁止下发激进缓存规则，改走 WAF 挑战、边缘限流或静态兜底页。
- [ ] **10. 检查动静域名 Cookie 作用域隔离**：对主站登录或会话接口核对响应中的 `Set-Cookie` `Domain` 属性（如 `curl -sS -D - -o /dev/null "https://<main_domain>/login" | grep -i '^set-cookie:'`），并在浏览器开发者工具 Network 面板检查请求 `https://<static_domain>/app.js` 的 `Request Headers` 是否携带了 `Cookie`；判定：主站把登录 Cookie 设在顶级域（`Domain=.example.com`）导致每次请求静态子域 `static.example.com` 都携带庞大且敏感的认证 Cookie 时，立即将静态资源迁至独立无 Cookie 域名并缩窄主站 Cookie 作用域。
- [ ] **11. 开启 RFC 9211 `Cache-Status` 或安全诊断头并做最小暴露控制**：在自建边缘或 CDN 仅对带内测诊断令牌的请求返回 `Cache-Status`（含 `key` 与 `hit`/`fwd`）以便快速核对实际哈希键；判定：避免向全网匿名用户直接暴露完整内部缓存键细节（防止辅助攻击者逆向探测未键控输入），同时确保 SRE 排障工具可一键拉取。
- [ ] **12. 发现缓存投毒或私有串号后的 5 分钟标准止血动作**：按顺序执行：1）冻结或回滚触发误缓存的边缘规则/源站发布；2）对认证受影响路径先加边缘强制规则注入 `Cache-Control: private, no-store` 并禁用缓存（`Bypass`）；3）按 URL 前缀或 Surrogate-Key 触发全局 Instant Purge（含 Origin Shield 层）；4）用两个独立测试账号交叉验证连续 5 次请求均返 `MISS`/`BYPASS` 且内容归属正确，最后统计暴露时间窗与独立账号清单启动合规通告。

---

## 延伸阅读

- [EDGE-05｜缓存与源站防线｜多层 CDN 缓存与 Origin Shield：命中率退化放大、淘汰算法与源站保护护栏](./05-multi-tier-cache-origin-shield.md) — 多层缓存拓扑、穿透放大倍数与 `CDN-Cache-Control` 解耦。
- [EDGE-07｜缓存与源站防线｜请求合并与回源惊群治理：Collapsed Forwarding、stale-while-revalidate 与热点失效防雪崩](./07-request-coalescing-thundering-herd.md) — 不可缓存响应（`private`/`Set-Cookie`）误走请求合并引发的串行化阻塞。
- [EDGE-08｜缓存与源站防线｜全局瞬时失效与版本化缓存：Purge 广播一致性、Surrogate-Key 级联与不可变资产策略](./08-global-purge-cache-invalidation.md) — 遭遇投毒或串号后百毫秒级全网 Purge 与双层清零机制。
- [EDGE-11｜边缘计算与流量治理｜边缘 L7 WAF、Bot 防护与 DDoS 清洗：规则误杀、ReDoS 自锁与清洗容量过载](./11-edge-waf-bot-ddos-mitigation.md) — 抗 DDoS 时的正确边缘清洗路径，避免用错误缓存规则替代清洗。
- [SRE-Security · Web 边界防护与身份会话安全](https://zyaochen.github.io/sre-security/) — 认证 Cookie 安全属性、零信任边界与漏洞应急响应流程。

---

## 参考文献

[1] R. Fielding, M. Nottingham, J. Reschke. RFC 9111: HTTP Caching, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9111](https://datatracker.ietf.org/doc/html/rfc9111)

[2] R. Fielding, M. Nottingham, J. Reschke. RFC 9110: HTTP Semantics, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9110](https://datatracker.ietf.org/doc/html/rfc9110)

[3] M. Nottingham. RFC 9211: The Cache-Status HTTP Response Header Field, IETF (2022) [https://datatracker.ietf.org/doc/html/rfc9211](https://datatracker.ietf.org/doc/html/rfc9211)

[4] James Kettle (PortSwigger Research). Practical Web Cache Poisoning (2018) [https://portswigger.net/research/practical-web-cache-poisoning](https://portswigger.net/research/practical-web-cache-poisoning)

[5] James Kettle (PortSwigger Research). Web Cache Entanglement: Novel Pathways to Poisoning (2020) [https://portswigger.net/research/web-cache-entanglement](https://portswigger.net/research/web-cache-entanglement)

[6] Martin Doyhenard (PortSwigger Research). Gotta cache 'em all: bending the rules of web cache exploitation (2024) [https://portswigger.net/research/gotta-cache-em-all](https://portswigger.net/research/gotta-cache-em-all)

[7] PortSwigger Web Security Academy. Web cache deception (2026) [https://portswigger.net/web-security/web-cache-deception](https://portswigger.net/web-security/web-cache-deception)

[8] PortSwigger Web Security Academy. Web cache poisoning (2026) [https://portswigger.net/web-security/web-cache-poisoning](https://portswigger.net/web-security/web-cache-poisoning)

[9] Omer Gil. Web Cache Deception Attack (2017) [https://omergil.blogspot.com/2017/02/web-cache-deception-attack.html](https://omergil.blogspot.com/2017/02/web-cache-deception-attack.html)

[10] Seyed Ali Mirheidari, Sajjad Arshad, Kaan Onarlioglu, Bruno Crispo, Engin Kirda, William Robertson. Cached and Confused: Web Cache Deception in the Wild, USENIX Security (2020) [https://www.usenix.org/conference/usenixsecurity20/presentation/mirheidari](https://www.usenix.org/conference/usenixsecurity20/presentation/mirheidari)

[11] Seyed Ali Mirheidari, Matteo Golinelli, Kaan Onarlioglu, Engin Kirda, Bruno Crispo. Web Cache Deception Escalates!, USENIX Security (2022) [https://www.usenix.org/conference/usenixsecurity22/presentation/mirheidari](https://www.usenix.org/conference/usenixsecurity22/presentation/mirheidari)

[12] Valve. Update on Christmas Issues — Steam News (2015) [https://store.steampowered.com/oldnews/19852](https://store.steampowered.com/oldnews/19852)

[13] Cloudflare. Understanding Our Cache and the Web Cache Deception Attack (2017) [https://blog.cloudflare.com/understanding-our-cache-and-the-web-cache-deception-attack/](https://blog.cloudflare.com/understanding-our-cache-and-the-web-cache-deception-attack/)

[14] Cloudflare. Cache Keys — Cloudflare Cache (CDN) Documentation (2026) [https://developers.cloudflare.com/cache/how-to/cache-keys/](https://developers.cloudflare.com/cache/how-to/cache-keys/)

[15] Cloudflare. Vary — Cloudflare Cache (CDN) Documentation (2026) [https://developers.cloudflare.com/cache/concepts/vary/](https://developers.cloudflare.com/cache/concepts/vary/)

[16] Cloudflare. Cache Rules settings — Cloudflare Cache (CDN) Documentation (2026) [https://developers.cloudflare.com/cache/how-to/cache-rules/settings/](https://developers.cloudflare.com/cache/how-to/cache-rules/settings/)

[17] Amazon Web Services. Control the cache key with a policy — Amazon CloudFront Developer Guide (2026) [https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/controlling-the-cache-key.html](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/controlling-the-cache-key.html)

[18] Fastly. querystring.filter — VCL Reference Documentation (2026) [https://www.fastly.com/documentation/reference/vcl/functions/query-string/querystring-filter/](https://www.fastly.com/documentation/reference/vcl/functions/query-string/querystring-filter/)

[19] NGINX. Module ngx_http_proxy_module Documentation (2026) [https://nginx.org/en/docs/http/ngx_http_proxy_module.html](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)

---

上一篇：[EDGE-05｜缓存与源站防线｜多层 CDN 缓存与 Origin Shield：命中率退化放大、淘汰算法与源站保护护栏](./05-multi-tier-cache-origin-shield.md) · [目录](./README.md) · 下一篇：[EDGE-07｜缓存与源站防线｜请求合并与回源惊群治理：Collapsed Forwarding、stale-while-revalidate 与热点失效防雪崩](./07-request-coalescing-thundering-herd.md)
