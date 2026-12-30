# Mihomo 基础分流

[config.yaml](config.yaml) 是 Mihomo 和 Sub-Store 的共同入口。补齐自己的节点或订阅，确保有名为 `Verizon` 的节点和至少一个可用的 DMIT 备用节点。订阅凭据、控制器密钥和私钥留在本机。

`AUTO` 在 `DMIT` 正下方，使用 [Orz-3 的 Auto 图标](https://raw.githubusercontent.com/Orz-3/mini/master/Color/Auto.png)。AUTO 优先使用 Verizon，故障时切换到 DMIT。DMIT 按节点名匹配 DMIT、V4 或 V6，忽略大小写，筛选为空时回退到 REJECT。FINAL 默认直连。

如需让 Verizon 经 DMIT 连接，可在 Sub-Store 订阅的**节点操作**中添加 [verizon_dialer.js](https://raw.githubusercontent.com/liristy/ssrules/main/mihomo/verizon_dialer.js)。如有重命名操作，将脚本放在重命名之后。脚本只对名称完全等于 `Verizon` 的节点设置或覆盖 `dialer-proxy: DMIT`。最终配置中需有可用的 `DMIT` 节点或策略组。

## 文件与更新

| 入口 | 用途 |
| --- | --- |
| [config.yaml](config.yaml) | 主配置、DNS、策略组、回环保护端口和匹配顺序。保持无注释，保留 DNS 值中的 `#DIRECT` 和 `#PROXY` |
| [sources.yaml](sources.yaml) | 上游仓库、分支、许可文件和每个输入的行为类型与相对路径 |
| [policy.yaml](policy.yaml) | 自用关键词、业务增补、精选子集、媒体和广告排除范围 |
| [build.py](build.py) · [routing.py](routing.py) | 下载、解析、合并、去重和分类 |
| [sources.lock.json](sources.lock.json) | 两个上游的提交号、输入和成品的 SHA-256 与条目数 |
| [rules/build/](rules/build/) | 当前生成 30 份订阅成品，包含 AdBlock.txt 和 29 份 YAML，另保留 7 份旧订阅文件 |
| [validate.py](validate.py) · [test_routing.py](test_routing.py) | 离线检查成品、主配置引用、分流样例与失败处理 |

Mihomo 使用 30 份仓库成品和 MetaCubeX 的 [ChinaIP](https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geoip/cn.yaml)。主配置包含 33 条分流规则，所有规则集均通过 HTTP 加载。Sub-Store 转换为 Stash 时移除 Windows 应用组，下载并原位展开污染地址网段，保留 29 份远程分流文件和 47 条基础规则。详细操作见 [Stash 说明](../stash/README.md)。

首次迁移时先发布 `main/mihomo/rules/build/` 对应的成品，再切换主配置。新缓存位于 `./ruleset/build/`。旧的 [rules/](rules/) 顶层 YAML 保留给尚未更新主配置的客户端，并保留历史来源说明。改这些兼容文件不会改变新构建。首次切换或主规则变更后刷新主配置，Stash 重新执行 Sub-Store 文件处理。`Hijacking_DNS` 的网段变更后，Stash 也要重新执行文件处理。其余远程规则集按客户端的更新周期刷新。

## 按业务修改

分流以第一条命中的规则为准。即使出口相同，前置与后置集合的优先级、DNS 引用和 `no-resolve` 也可能不同。

| 顺序 | 生效范围与维护入口 |
| --- | --- |
| 1. 本机和局域网 | [LoopbackGuard](rules/build/LoopbackGuard.yaml) 按 `mixed-port` 生成两条回环保护规则，仅拒绝指向该端口的 `127.0.0.1` 和 `::1`。主规则保留 `no-resolve`，排在 Lan 前。修改端口时重建该规则集，并同步刷新主配置和规则缓存。`lan` 中的 `DOMAIN-KEYWORD,jyq.` 与上游合并，由 Lan 直连。保留关键词结尾的点。`hijacking_dns` 生成 Hijacking_DNS，只检查已知公网污染地址并走 Verizon，仍允许解析 |
| 2. 隐私与广告 | Privacy_Domain、Privacy、AdBlock、Block 按顺序匹配。`block` 维护额外拦截关键词。隐私集合继续参与 Fake IP 过滤 |
| 3. 优先直连和下载 | `download` 与上游 GameDownloadCN、Download 拆分为 Download_Domain 和 Download。保留 snssdk.com、Steam 云存储、下载 CDN、Valve 网段及 AS32590 的直连范围。两个集合和国内域名使用国内直连 DoH |
| 4. 支付和 AI | PayPal 独立。`ai_domains`、`ai_processes` 和 Gemini 生成 AI_Domain、AI，匹配 OpenAI、Claude、Grok、Gemini、Copilot 等。保留原第三方依赖和 Claude UDP 123 组合规则，不包含 AS20473 或旧 IP 段。进程匹配使用 strict，不接管通用 Node.js 进程 |
| 5. 媒体及厂商 | Media_Extra、Emby、Media_Domain 依次匹配，保留广告优先级。Media_Extra 保留 no-resolve，GlobalMedia 维持后置。Google、Apple、Microsoft 依次匹配 |
| 6. 代理和国内直连 | `proxy_revise` 生成的 ProxyRevise 先于 `windows`、Direct 和 China_Domain。后者仍参与 DNS 和 Fake IP 过滤。节点地址只保留必要的范围信息 |
| 7. 游戏 | `game_domains` 生成 Game_Domain，优先处理平台父域下的具体游戏。GamePlatform 合并 `platforms` 和 `platform_keywords`，平台走 Steam，其他游戏走 Game。Steam 默认 AUTO、第二项 DIRECT，Game 默认 DIRECT |
| 8. 通用规则及兜底 | 依次处理 Global_Domain、China、GlobalMedia、Global。Global 末尾包含去重后的 `services`。随后由 ChinaIP 和 GEOIP,CN 匹配国内直连，其余流量交给 MATCH,FINAL |

### 媒体、微软与游戏的构建规则

- **TikTok 与 Emby**。`Media_Extra` 合并 `tiktok`、`media_clients` 和需要精确排除主机的父域条件。只有原 TikTok 条目优先于 Emby。构建器从 `policy.yaml` 的 `emby_keywords` 生成 [Emby](rules/build/Emby.yaml)，再用相同的关键词为其余条目加上排除条件。修改关键词后一起重建 Emby 和 Media_Extra。因此 `emby.tiktok.com` 走 Media，`emby.netflix.com` 仍走 Emby。
- **媒体域名**。先用 `media_exclude` 过滤上游的共享父域，再合入 `media_domains` 中的专用主机。最后应用 `media_exclude_exact`。例如 `edgedl.me.gvt1.com` 跳过媒体域名匹配，其他 `gvt1.com` 和 `sub.edgedl.me.gvt1.com` 仍可匹配媒体。进程或已知 IP 仍可独立命中，与原配置一致。
- **微软与游戏**。从 `platforms` 和 `game_domains` 读取域名，删除 Microsoft 中被完全覆盖的条目。对更宽的父域、关键词和 OneDrive 进程生成排除条件。例如 `microsoft.xbox.com` 仍可进入 Steam，`onedrive.minecraft.net` 仍可进入 Game。修改 `game_domains` 后一并重建 Game_Domain、Microsoft 和 Game。
- **游戏平台**。[GamePlatform.v2.yaml](rules/build/GamePlatform.v2.yaml) 使用 classical，精确主机转换为 DOMAIN，后缀转换为 DOMAIN-SUFFIX，最后追加四项 DOMAIN-KEYWORD。关键词不参与 Microsoft 的域名排除，因此 `epicgames.microsoft.com` 仍走 Microsoft，`cdn-epicgames.example` 走 Steam。

### 通用代理和旧订阅兼容

[Global.v2.yaml](rules/build/Global.v2.yaml) 先保留上游 Global，再追加 `services` 中与 Global、Global_Domain 不重复的规则。服务条目仍在 China 和 GlobalMedia 之后匹配。仅为追加的 IP-CIDR、IP-CIDR6 和 IP-ASN 逐条添加 `no-resolve`，上游 Global 保留原解析行为。

合并后的 Global 和 GamePlatform 使用新地址和独立缓存。切换主配置前先发布并核验这两份成品。`Global.yaml`、`Service_Delta.yaml` 和旧版纯域名 `GamePlatform.yaml` 继续供旧订阅使用。上次媒体与微软迁移保留的 `TikTok.yaml`、`Media_Client.yaml`、`Media_Domain.yaml` 和 `Microsoft.yaml` 也保持原内容。构建器跳过这些兼容文件。

### 五项广告与隐私排除

修改 `policy.yaml` 的 `block_exclusions`。构建时检查所有拦截输入，不为某个应用添加单独放行集合。未命中前置规则的目标域名继续匹配 AI_Domain，其他应用访问这些域名也会走相同策略。

| 类型 | 范围 |
| --- | --- |
| `exact` | 只排除 `o33249.ingest.sentry.io` 和 `browser-intake-datadoghq.com` 本身 |
| `suffix` | 排除 `events.statsigapi.net`、`featuregates.org`、`segment.io` 及任意层级子域 |

如果上游拦截了更宽的父域，构建器删除原宽规则，在 Block 里生成剩余的拦截条件。例如 `api.segment.io` 和 `api.events.statsigapi.net` 进入 OpenAI，`api.statsigapi.net`、`statsigapi.net` 本身和 `api.browser-intake-datadoghq.com` 仍走 AdBlock。不能用文本替换或整段删父域代替。

子域名也可能匹配隐私或广告关键词。构建时给 Privacy 和 Block 的关键词加上三个后缀排除条件。例如 `analytics.segment.io` 走 OpenAI，`analytics.example` 仍被拦截。

Privacy_Domain 与 AdBlock 各自保留其余条目，避免把全部广告域名引入 DNS 过滤器。移除隐私匹配后，若没有其他过滤项，相关主机会恢复使用 Fake IP，包括此前由关键词命中的子域。解析器选择与是否分配 Fake IP 分别验证。

## 构建、验证和回退

在仓库根目录使用 Python 3.11+、PyYAML 6 和 Node.js 22。首次本地构建缺少缓存时会下载锁定提交。仅验证已生成文件无需外网。

```powershell
python -B mihomo/validate.py
python -B -m unittest discover -s mihomo -p 'test_*.py'
python -B -m unittest discover -s stash/tests -p 'test_layout.py'
```

| 任务 | 命令 |
| --- | --- |
| 按锁定版本重新构建 | `python -B mihomo/build.py` |
| 主动刷新两个上游的版本 | `python -B mihomo/build.py --refresh` |
| 用本地已校验的缓存重建并比对，不写成品 | `python -B mihomo/build.py --offline --check` |
| 对照锁定版本检查，缺缓存时可下载 | `python -B mihomo/build.py --check` |

原始输入缓存在忽略的 `mihomo/.cache/`。下载、格式、条目数量、精选平台归类或关键分流检查失败时，检查报错与上游变化，保留上一次有效成品。通过校验后才替换成品与锁文件。若已发布版本出现问题，按同一提交恢复成品及锁文件，涉及清单或主配置变更时一起回退对应输入。

[分流工作流](../.github/workflows/update-mihomo-rules.yml) 支持手动运行、`main` 输入变更和每日 UTC 00:17 调度。按 [GitHub Actions 触发条件](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)，工作流部署在默认分支 `main`。任务只检出和更新 `main`，只有成品变化才提交规则目录与锁文件，不更新 Stash 插件。切换分支或实际部署前检查触发范围和写入权限。

静态域名探针只验证域名匹配路径。涉及优先级、IP、进程和 DNS 的变更，还需使用隔离内核、模拟解析器或实际客户端检查，不能从转换结果推断手机端体验。

## 来源与许可

- [blackmatrix7 / ios_rule_script](https://github.com/blackmatrix7/ios_rule_script) 的 Clash 分流集合及精选规则，保留 [GPL-2.0](licenses/blackmatrix7-ios_rule_script-GPL-2.0.txt)。
- [Cats-Team / AdRules](https://github.com/Cats-Team/AdRules) 的 [域名集合](https://raw.githubusercontent.com/Cats-Team/AdRules/main/adrules_domainset.txt)，保留项目 [0BSD 许可文本](licenses/Cats-Team-AdRules-0BSD.txt)。来源分支为 main，项目的 [LICENSE](https://github.com/Cats-Team/AdRules/blob/script/LICENSE) 在 script 分支。
- [v2fly / domain-list-community](https://github.com/v2fly/domain-list-community) 的部分 AI 和 TikTok 补充，保留 [MIT](licenses/v2fly-domain-list-community-MIT.txt)。原始来源定位见 [OpenAI](rules/OpenAI_Domain.yaml)、[AI](rules/AI_Domain.yaml)、[Grok](rules/Grok.yaml)、[TikTok](rules/TikTok.yaml) 和 [媒体](rules/Media_Domain.yaml) 等迁移前文件。
- `game_domains` 沿用 [Game_Domain 的来源记录](rules/Game_Domain.yaml)，从 blackmatrix7 的 [Game](https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Clash/Game/Game.yaml) 精选，保留了平台父域下的游戏子域。
- [MetaCubeX / meta-rules-dat](https://github.com/MetaCubeX/meta-rules-dat) 提供独立 ChinaIP 及相关地理数据。

仅供个人使用，不用于商业用途。第三方资源按各自的许可和授权使用。
