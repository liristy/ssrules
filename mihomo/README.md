# Mihomo

[config.yaml](config.yaml) 作为客户端和 Sub-Store 的基础配置。使用时补齐自己的节点或订阅，确保提供 `Verizon` 节点。`AUTO` 显示在 `DMIT` 正下方，使用 [Orz-3 的 Auto 图标](https://raw.githubusercontent.com/Orz-3/mini/master/Color/Auto.png)。它优先使用 `Verizon`，故障时切换到 `DMIT`。`FINAL` 默认直连。控制器密钥和代理认证信息请留在本机。

`DMIT` 按节点名匹配 `DMIT`、`V4` 或 `V6`，忽略大小写。请至少提供一个匹配的备用节点。若筛选结果为空，Mihomo 用 `REJECT` 替代默认的直连回退。Stash 转换方式见 [Stash 说明](../stash/README.md)。

仓库自有规则保存在 [rules/](rules/)，统一通过 `dev/mihomo/rules/` 加载。第三方集合保留各自的上游地址。新增本地文件时，在 `rule-providers` 声明来源、格式及行为，并在 `rules` 中引用。

## 服务分流

Google 使用 blackmatrix7 规则集，可独立选择策略，默认使用 `AUTO`。Google 策略组和匹配规则均位于 Apple 之前。

`OpenAI` 策略组承接桌面 AI 进程和各项 AI 服务。Gemini 使用 blackmatrix7 上游规则，[Grok](rules/Grok.yaml) 使用从上游提取的域名子集。[AI 域名补充](rules/AI_Domain.yaml) 覆盖 Claude 网页及 Anthropic API、Google AI Studio、Gemini 补充接口和 Microsoft Copilot。上述规则优先于媒体、Google 与 Microsoft，通用登录和搜索仍按原有规则分流。

[OpenAI 域名](rules/OpenAI_Domain.yaml) 选取 blackmatrix7 和 v2fly 的规则，覆盖 ChatGPT、登录、上传、静态资源及第三方依赖。Stripe、Auth0、Sentry 等按域名后缀匹配，其他应用访问这些域名也可能走 `OpenAI`。广告和隐私规则仍优先。此集合只匹配域名，不含 AS20473 或 IP 网段。来源和许可见文件注释。

[桌面 AI 进程规则](rules/AI_Process.yaml)由主配置以 `AI_Process` classical 集合引用，统一进入 `OpenAI` 策略组，包含 Claude UDP 123 组合规则、Claude Code 和 Codex 的原生进程名。保持 `find-process-mode: strict`，更新主配置即可加载，规则适用于运行客户端的本机，按日志识别到的实际进程名匹配。旧 Node.js 安装需按独立路径补充 `PROCESS-PATH`，不启用通用 `node.exe` 分流。

[DirectRevise](rules/DirectRevise.yaml) 通过一条后缀规则直连 `snssdk.com` 及其子域。广告和隐私拦截优先于直连修正及 TikTok 分流。普通 `googleapis.com` 请求由 Google 处理，Gemini 和 YouTube 专用接口优先匹配各自策略。

Mihomo 与转换后的 Stash 共用 [TikTok.yaml](rules/TikTok.yaml)，命中后走 `Media` 策略组，默认使用 `AUTO`。该集合基于 blackmatrix7，并按 [v2fly 的 TikTok 集合](https://github.com/v2fly/domain-list-community/blob/master/data/tiktok)补充 CDN 与登录静态资源域，保留关键词和进程匹配，使用 `behavior: classical`。具体条目和来源见文件注释，上游许可证保存在 [licenses/](licenses/)。后续维护直接修改该文件。

## 游戏平台和游戏

`Steam` 显示在 `Game` 正上方，两组可独立选择出口。`Steam` 默认选用 `AUTO`，第二项为 `DIRECT`。`Game` 默认直连。

| 策略 | 匹配范围 |
| --- | --- |
| `DIRECT` | 先执行直连修正、[Steam 下载 CDN](rules/Steam_Download.yaml)、国内游戏下载和通用下载规则。指定直连的应用、`Direct` 和 `China_Domain` 也优先于两组。 |
| `Steam` | [平台域名](rules/GamePlatform.yaml)和[关键词](rules/GamePlatform_Extra.yaml)，包括 Steam 商店、社区，以及 Epic、战网、GOG、EA、育碧、Rockstar、Riot、任天堂、PlayStation、Xbox 等平台服务。 |
| `Game` | [游戏专属域名](rules/Game_Domain.yaml)优先于平台父域。其余游戏域名和 IP 由 blackmatrix7 的 [Game](https://github.com/blackmatrix7/ios_rule_script/blob/master/rule/Clash/Game/Game.yaml) 集合匹配，例如 Dota 2、Apex、英雄联盟等。 |

`DirectRevise` 保留原有的 Steam 云存储、`cm.steampowered.com`、`steamserver.net`、Valve 网段和 AS32590 直连。商店或游戏连接命中这些地址时仍会直连。微软通用登录继续走 `Microsoft`，Xbox 平台和 Minecraft 域名分别交给 `Steam` 和 `Game`，均服从前面的直连规则。

本地平台和游戏子集按 blackmatrix7 的 Game 规则整理，更新时手动核对，来源和许可见各文件注释。按域名和 IP 分流，不按启动器进程整体匹配。游戏与商店共用同一主机时，单靠域名无法区分请求用途。

## 匹配顺序

[主配置](config.yaml) 的 `rules` 从上到下匹配，策略组的显示顺序不影响分流。

1. 自用域名、回环保护、局域网和公网污染地址检测。
2. 隐私、广告、直连修正和下载规则。
3. PayPal、AI、TikTok、Emby、媒体和厂商服务。媒体先匹配本地域名及进程，再从上游域名集合中排除共享域名。
4. 代理修正、桌面应用、直连规则和国内域名，随后匹配游戏与平台规则。
5. 国外域名、国内综合补充、媒体与服务补充、国内 IP 和兜底。

`DirectRevise`、`ProxyRevise`、`BlockRevise` 分别用于直连、代理和拦截修正。`DirectRevise` 位于广告和隐私拦截之后，其中五条精确域名规则用于 Steam 云存储与 GlobalSign 证书检查。`ProxyRevise` 位于微软服务之后，节点地址范围保留到 `179.255.0.0/16`，不记录完整主机地址。

[Hijacking_DNS](rules/Hijacking_DNS.yaml)只包含公网污染地址信号，放在 `Lan` 后、宽泛国内直连前，并交给 `Verizon`。如需经 DMIT 中转，在节点订阅里配置 `dialer-proxy`。`Lan` 使用 `no-resolve`，污染地址检测仍允许解析。该集合不能识别所有 HTTP 注入或未来新增的污染地址，不能保证所有网站均可访问。

Mihomo 的直连 DNS 遵循 `nameserver-policy`。既有国内域名和下载集合继续使用国内 DoH 直连，其余默认通过代理访问 Google/Cloudflare DoH，避免直连出口用独立国内解析器再次查询境外域名。`ChinaIP` 使用 MetaCubeX 的纯 CIDR 集合，ASN `132203` 由 [ChinaIP_Extra](rules/ChinaIP_Extra.yaml) 以 classical 规则补充，并保留在 IP 分流阶段。Stash 转换脚本单独处理 DNS。

[LoopbackGuard](rules/LoopbackGuard.yaml) 位于局域网放行之前，只拒绝通过代理再次访问本机代理端口的请求，防止嵌套连接回到核心自身，其他本机服务和普通代理请求不受影响。修改 `mixed-port` 时应同步调整集合中的端口，`no-resolve` 保证此检查不会额外触发 DNS 解析。
