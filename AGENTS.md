# 仓库维护约定

本文件适用于整个仓库。只维护 Mihomo 和 Stash。用户后续明确指示优先于这里的既有约定。

## 开始维护

1. 先读本文件及 [README.md](README.md)。分流相关工作再读 [Mihomo 说明](mihomo/README.md)，Stash 转换或插件工作再读 [Stash 说明](stash/README.md)，开屏与营销弹窗还需读 [开屏规则说明](stash/splash/README.md)。
2. 在仓库根目录执行 `git status --short --branch`，核对目标分支和已有改动。保留用户未提交的修改。审查或制定方案时用隔离副本验证，不改订阅文件。
3. 先查实际配置、构建入口和测试，再决定修改位置。仓库自有订阅链接使用 `main/mihomo/` 和 `main/stash/`。区分基础分流、Stash 功能覆写和内嵌开屏规则，同一功能只在负责它的层维护。

**main 的基础分流统一构建，Stash 插件按需手动更新。** [分流工作流](.github/workflows/update-mihomo-rules.yml) 只管理基础分流成品和来源锁文件。定时任务在默认分支 `main` 运行，本地构建不会自动更新远程订阅。

## 当前修改入口

| 修改内容 | 维护位置 |
| --- | --- |
| Mihomo 基础配置、DNS、策略组和分流顺序 | [mihomo/config.yaml](mihomo/config.yaml) |
| 分流来源、本地增补和排除 | [mihomo/sources.yaml](mihomo/sources.yaml)、[mihomo/policy.yaml](mihomo/policy.yaml)，保留[上游许可](mihomo/licenses/) |
| 分流下载与构建、规则转换、校验 | [build.py](mihomo/build.py)、[routing.py](mihomo/routing.py)、[validate.py](mihomo/validate.py) |
| 分流成品 | [mihomo/rules/build/](mihomo/rules/build/) 和 [sources.lock.json](mihomo/sources.lock.json) 一起生成。旧版 `mihomo/rules/*.yaml` 保留给旧订阅，不再作为构建输入 |
| Stash 主配置转换、DNS、策略、QUIC 顺序、功能合并和按应用停用清单 | [stash/stash_override.js](stash/stash_override.js) 的手写部分 |
| Stash 插件来源和下载 | [stash/fetch_dependencies.py](stash/fetch_dependencies.py) 的 `STASH_PLUGINS` |
| Stash 格式转换、生成与校验 | [stash/build.py](stash/build.py)、[stash/validate.py](stash/validate.py) |
| 开屏与营销弹窗 | [stash/splash/](stash/splash/) 下的 `build.py`、`sources.json`、`verify.py` 和 `sync_substore.py` |
| 生成产物 | `stash/features.stoverride`、`stash/runtime/`、构建报告和 JS 末尾的应用分组。修改来源或生成逻辑后重新生成 |

## 基础分流维护

- `mihomo/config.yaml` 不写整行或行尾注释，说明放在 `mihomo/README.md`。DNS 地址中的 `#DIRECT` 和 `#PROXY` 是配置值，须保留。规则来源、作者和许可不得因精简而丢失。
- 按 `rules` 从上到下核对首个命中。改名、合并或删除前同时查 `rule-providers`、逻辑规则中的嵌套引用、`nameserver-policy`、`fake-ip-filter` 和 Stash 转换。策略组的显示顺序不决定分流优先级。
- 上游有纯域名集合时优先用 `behavior: domain`，搭配只含关键词、进程、IP 等内容的补充集合。纯网段用 `ipcidr`，ASN 和组合条件用 `classical`。先核实文件格式和实际覆盖范围，避免重复加载整套 classical 或只改行为声明。
- 只有出口、优先级、解析行为和其他引用都等效时才去重。精确主机、域名后缀和关键词分别处理。核对父域、子域、相邻域名与 `no-resolve`。仅凭一次上游快照中的重叠，无法确定本地规则可以永久删除。

### 必须保留的分流行为

| 场景 | 核对要点 |
| --- | --- |
| 前置检查 | `LoopbackGuard` 先于局域网放行，构建时从 `mixed-port` 生成 IPv4 和 IPv6 两条端口条件，主规则保留 `REJECT,no-resolve`。只有本机代理端口回环应被拒绝。随后 `Lan` 直连（含 `jyq.`），`Hijacking_DNS` 检查公网污染地址并走 `Verizon`，允许解析 |
| 广告与下载 | 隐私和广告优先于下载、AI、TikTok。保留 `snssdk.com` 直连，不为 `mssdk.tiktokw.us` 加 Media 例外。国内域名和优先直连下载的 DNS 引用随规则集一起维护 |
| AI 与厂商 | 保留 OpenAI 原有第三方依赖，不恢复 AS20473 或旧 IP 段，不放宽共享父域。AI 在媒体、Google 和 Microsoft 之前。保留 `find-process-mode: strict`，不按通用 `node` 或 `node.exe` 分流 |
| 媒体 | `Media_Extra → Emby → Media_Domain`。只有 TikTok 匹配优先于 Emby，其他媒体条件遇到 Emby 关键词时继续向下匹配。保留共享 CDN 中的专用媒体主机。`Media_Extra` 和后置的 `GlobalMedia` 均保留 `no-resolve` |
| 游戏 | 下载优先直连。构建 Microsoft 时只排除平台域名和 `Game_Domain`，平台关键词不参与排除。专用游戏子域先于平台父域，平台走 `Steam`，其余游戏走 `Game`。保留两组独立选择出口的能力 |
| 代理与兜底 | 优先代理修正先于国内直连。`Global` 保留上游解析行为，仅为合入的服务 IP 网段和 ASN 逐条添加 `no-resolve`。随后依次匹配 `ChinaIP`、`GEOIP,CN` 和 `MATCH,FINAL` |
| 策略组 | `AUTO` 优先 Verizon，故障时切换 DMIT。DMIT 筛选为空时用 REJECT，避免意外直连。保留已有手动成员。FINAL 默认 DIRECT |

## 分流统一构建

把业务增补和排除集中到构建输入，优先复用现有集合，避免每个例外新增一个远程文件。结构调整时按以下基线核对，后续调整以覆盖范围和命中结果为准。

| 客户端 | 远程分流文件 | 主规则 |
| --- | --- | --- |
| Mihomo | 30 份 main 成品和 1 份 ChinaIP | 33 条 |
| Stash | 移除 Application_CN 并展开 Hijacking_DNS 后为 28 份 main 成品和 1 份 ChinaIP | 基础分流转换后 47 条，另加实际功能覆写 |

### 输入与输出

- `mihomo/sources.yaml` 记录 blackmatrix7、Cats-Team AdRules 等来源、路径、类型、版本和许可。每次构建按仓库固定同一提交。精选子集保留原始来源和匹配范围，避免把整套上游规则引入专项分流。
- `mihomo/policy.yaml` 维护本地增补、排除和业务归类。`mihomo/build.py` 生成 `mihomo/rules/build/` 成品，`mihomo/validate.py` 验证。AdRules 生成 `AdBlock.txt`，使用 `domain` 和 `text`。仅 `ChinaIP` 继续直接引用 MetaCubeX。
- 基础分流不用 `type: inline`。主配置通过 `RULE-SET` 引用 `LoopbackGuard` 和 `Emby`，两者均为统一构建的 `classical` 规则集。所有 `rule-providers` 使用 HTTP 订阅，主配置不放 `payload`。
- `policy.yaml` 的 `hijacking_dns`、`proxy_revise` 和 `game_domains` 分别生成 `Hijacking_DNS`、`ProxyRevise` 和 `Game_Domain`。前两组都保留解析能力，游戏域名与 Microsoft 的排除项共用一份输入。

| 业务 | 构建和匹配方式 |
| --- | --- |
| 自用域名 | `lan` 中的 `DOMAIN-KEYWORD,jyq.` 与上游 Lan 去重合并成 `Lan.yaml`，保留 `classical` 和末尾的点。顺序为 `LoopbackGuard → Lan → Hijacking_DNS`，Lan 走 `DIRECT,no-resolve`。`jyq.openai.com` 应直连，`jyq-hub.openai.com` 应走 OpenAI |
| 直连与下载 | `download` 和上游 GameDownloadCN、Download 按类型拆成 `Download_Domain` 和 `Download`，DNS 同步引用 `rule-set:Download_Domain,Download` |
| AI | `ai_domains`、`ai_processes` 与上游 Gemini 按类型合成 `AI_Domain` 和 `AI`，都走 OpenAI |
| 媒体 | 先排除上游共享父域，再合入精选主机。`media_exclude_exact` 只从媒体域名中扣除精确主机。`edgedl.me.gvt1.com` 不命中媒体域名，其子域及其他 `gvt1.com` 仍可命中。构建器将剩余父域条件、`tiktok` 和 `media_clients` 合成 `Media_Extra`，从 `emby_keywords` 生成 Emby，复用其条件为非 TikTok 条目添加排除项 |
| 游戏 | 游戏和平台采用同一上游版本。`platforms` 按精确主机和后缀转为 classical，与 `platform_keywords` 合并为 GamePlatform。Microsoft 从 `platforms` 和 `game_domains` 获取排除项。核对 `microsoft.xbox.com`、`onedrive.minecraft.net`、`epicgames.microsoft.com` 和 OneDrive 进程 |
| 通用代理 | 对照 Global 和 Global_Domain 去重后，将 `services` 追加到 Global 末尾。保持 Global_Domain、China、GlobalMedia、Global 的相对顺序，不能给整个 Global 加 `no-resolve` |
| 国内 IP | 当前主配置保留 ChinaIP 和 GEOIP,CN 直连，不单独放行 AS132203。Stash 针对旧版 ChinaMax_IP 的兼容转换保留原有行为 |

### 广告和隐私排除

在 `policy.yaml` 的 `block_exclusions` 中分别维护 `exact` 和 `suffix`。构建时同时检查 AdRules、Privacy 域名及其补充规则和其他拦截来源。保留广告优先级，不新增 `OpenAI_Allow`，不强制直连。排除后继续正常匹配，普通域名请求应命中 `AI_Domain → OpenAI`。其他应用访问相同域名也会受影响。

| 范围 | 域名 |
| --- | --- |
| 只排除精确主机 | `o33249.ingest.sentry.io`、`browser-intake-datadoghq.com` |
| 排除本身及任意层级子域 | `events.statsigapi.net`、`featuregates.org`、`segment.io` |

- 按域名标签边界匹配。将 `block` 与上游 Hijacking 合成 `Block`。上游用更宽的后缀覆盖目标时，在 `Block` 中生成组合条件，继续拦截 `statsigapi.net` 本身和非 events 分支，以及 `browser-intake-datadoghq.com` 的子域。
- `Privacy` 和 `Block` 中的关键词也要排除三个完整的子域范围。验证 `analytics.segment.io` 进入 OpenAI、`analytics.example` 仍被拦截。精确排除不延伸到子域。
- `Privacy_Domain` 和 `Privacy` 仍参与 Mihomo 的 `fake-ip-filter`。剔除隐私域名可能使相应主机恢复使用 Fake IP。分别验证出口策略、解析器选择和 Fake IP 行为，不把整个 AdBlock 加入该过滤器。
- 正例覆盖五项本身、`api.segment.io`、`api.events.statsigapi.net` 和多级子域。反例覆盖 `api.statsigapi.net`、`api.browser-intake-datadoghq.com` 和 `o209266.ingest.us.sentry.io`，这些主机仍应走 AdBlock。

### 验证和发布

使用 `Global.v2.yaml` 和 `GamePlatform.v2.yaml` 的新配置有独立缓存。旧订阅过渡期保留 `rules/build/` 下由 `routing.py` 的 `LEGACY` 标记的文件，包括旧 Global、Service_Delta 和纯域名版 GamePlatform。构建时不得覆写。改动 `mixed-port` 后重建 LoopbackGuard 并同步刷新客户端的主配置和规则缓存。改动 `policy.yaml` 的 `emby_keywords` 或 `game_domains` 后需一起重建关联集合，并检查旧缓存与新规则的兼容性。

1. 自动更新仅覆盖基础分流，不刷新或发布 Stash 插件。工作流在默认分支 `main` 每日调度，显式检出并只更新 `main`。支持手动触发和构建输入变更触发，避免生成文件重复触发自身。
2. 在隔离目录构建，使用同一批上游快照比较迁移前后的命中。检查空文件、无效类型、异常增删、未引用集合、DNS 和 Sub-Store 转换。用正反例确认只有预期流量改变出口。下载失败、冲突无法安全处理或验证失败时保留上一版，不发布部分结果。
3. 结构调整时同步维护[分流测试](mihomo/test_routing.py)和[布局测试](stash/tests/test_layout.py)。先发布新路径成品，再切换主配置和缓存路径，保留旧订阅 URL 直至过渡完成。日常任务仅在成品有变化时提交受管理文件，不改手写配置。

## Stash 插件与应用去广告

### 固定来源

新增或修复应用去广告、开屏拦截时，主动查找以下两个来源，不要反复询问来源。

1. 在[可莉插件中心](https://hub.kelee.one/)按应用名称查找插件，核对实际下载地址、作者、更新说明及引用的脚本。已有插件常用 `https://kelee.one/Tool/Loon/Lpx/` 下的地址，不要根据文件名猜测下载地址。
2. 核对 [fmz200（奶思）的广告拦截与净化合集](https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin)及其[原始文件](https://raw.githubusercontent.com/fmz200/wool_scripts/main/Loon/plugin/blockAds.plugin)。

比较两个来源中的相关条目，追溯引用脚本的实际作者和源文件。本地快照用于定位，上游最新内容需另行核实。来源无法访问时如实说明。

**main 的远程 `stash/features.stoverride` 仅保留苹果天气增强、Google 跳转和 HTTPDNS 拦截。** `stash/stash_override.js` 另行内嵌 `stash/splash` 的开屏与营销弹窗规则，不引入其他页面净化或整套广告插件。基础分流中的 AdBlock 与隐私规则独立维护。

### 转换与合并

在 Sub-Store 文件处理中只使用 `stash/stash_override.js` 即可完成主配置转换和功能覆写合并。不要放到节点操作，已有完整 Stash 配置时可将 `STASH_OPTIONS.convertMihomo` 设为 `false`。

转换模式下，单独处理 Stash DNS，`GLOBAL` 改为 `Global`，移除 Windows 进程组 `Application_CN`，从 `Hijacking_DNS` 的 URL 读取网段并原位展开，兼容旧输入的 payload。该文件更新后须重新执行 Sub-Store 文件处理。保留输入的证书、自定义脚本和用户配置。仅合并模式沿用原有基础配置。

通用 QUIC / UDP 443 规则由 `stash/stash_override.js` 管理，位于业务分流、国内直连之后，首条 `MATCH` / `FINAL` 之前。两条规则只处理兜底前尚未匹配的流量。不要在广告覆写中前置全局拦截，实测会导致小红书打开和刷新缓慢。

合并逻辑和配置选项直接维护在 `stash/stash_override.js`。仅末尾的应用分组由脚本生成。停用单个应用使用 `STASH_OPTIONS.disabledApps`，从未合并旧规则的基础配置重新生成。不要重复导入同一份覆写。

### 插件维护流程

1. 检查当前产物是否已经包含目标功能，避免重复添加。
2. 处理去广告需求时按上述两个来源查找条目，核对请求路径、处理逻辑、依赖和原作者，保留溯源信息。
3. Stash 下载与构建共享同一份选择清单。上游 LPX 文件属于构建输入，保留实际来源、格式与许可。维护三项功能时，核对 WeatherKit 响应脚本、Google 搜索和地图跳转以及 HTTPDNS 规则。
4. 默认复用快照。需要更新来源时手动执行 `python stash/fetch_dependencies.py --refresh`，核对下载结果。回退到已有快照时说明本次未完整刷新。不要为了一条规则刷新或扩展无关功能。
5. 按下方命令重新生成并验证 `stash/features.stoverride` 和关联产物。不要只手改生成文件，后续构建会覆盖。同步功能说明及原作者致谢。

## 按改动范围验证

以下命令默认在仓库根目录运行。Python 依赖见 [stash/requirements.txt](stash/requirements.txt)，Sub-Store 测试需要 Node.js。

| 改动 | 验证方法 |
| --- | --- |
| 仅文档 | 核对链接、路径、命令和当前实现，执行 `git diff --check` |
| Mihomo 配置或规则 | 执行下方分流命令。用隔离配置检查变更规则的命中、相邻反例和 DNS，核对转换后的策略与顺序 |
| 开屏与营销弹窗 | 在 `stash/splash/` 依次执行 `python -B sync_substore.py` 和 `python -B verify.py`。仅检查同步状态时用 `python -B sync_substore.py --check` |
| Stash 功能、转换或插件 | 按下方 Stash 命令构建和验证。开屏规则有改动时先完成同步 |

### 基础分流

默认按锁定版本构建，更新上游时给第一条命令加 `--refresh`。只验收已提交的成品时可从第三条开始。

```powershell
python -B mihomo/build.py
python -B mihomo/build.py --offline --check
python -B mihomo/validate.py
python -B -m unittest discover -s mihomo -p 'test_*.py'
python -B -m unittest discover -s stash/tests -p 'test_layout.py'
```

### Stash 功能

```powershell
python -B stash/build.py
python -B stash/validate.py
python -B -m unittest discover -s stash -p 'test_*.py'
python -B stash/splash/verify.py
```

`stash/validate.py` 会向 `stash/tests/test_substore.mjs` 提供输入，核对转换与仅合并两种模式、缓存兼容、幂等性和用户配置保留。验证后检查 `git status --short` 和 `git diff --check`，避免夹带无关快照或生成内容。

交付时区分静态检查、内核样例、Sub-Store 模拟和手机实测。分别说明本地修改、提交、推送和客户端刷新情况。仅修改本地文件不会更新远程订阅。

## 来源、声明和保留事项

README 面向首次阅读仓库的人，介绍用途、结构、来源、使用方法和声明。AGENTS.md 记录稳定的维护规则。两者均不记录口误纠正、对话原话或沟通过程。

仓库总览保持简洁，具体接口、MITM 和脚本实现放在对应模块文档。

仓库声明为“仅供个人使用，不用于商业用途”。后续维护文档时保持这一用途说明，不将其表述为面向公众提供的商业服务，也不将个人使用声明视为第三方资源的授权。

保留上游作者、来源 URL、许可证及必要的版权声明，不把汇总、转换或裁剪说成原始规则创作。不统一替第三方资源授予许可证，致谢和免责声明不能代替授权。尤其注意可莉站点关于抓取、二次修改及公开分发的声明，具体使用方式以对应上游的有效许可或授权为准。

不要在说明、日志或示例里复制真实证书私钥、口令、控制器密钥或订阅凭据。不要覆盖用户的其他未提交修改。当前功能细节以构建代码、清单和实际产物为准，发生变化时同步更新文档。
