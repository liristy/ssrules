# Mihomo

[config.yaml](config.yaml) 作为客户端和 Sub-Store 的基础配置。使用时补齐自己的节点或订阅，确保提供 `Verizon` 节点。`AUTO` 优先使用 `Verizon`，故障时切换到 `DMIT`，`FINAL` 默认直连。控制器密钥和代理认证信息请留在本机。

仓库自有规则保存在 [rules/](rules/)，统一通过 `dev/mihomo/rules/` 加载。第三方集合保留各自的上游地址。新增本地文件时，在 `rule-providers` 声明来源、格式及行为，并在 `rules` 中引用。

## 服务分流

Mihomo 的 Google 使用 blackmatrix7 规则集，TikTok 使用本仓库维护的 [TikTok.yaml](rules/TikTok.yaml)，两者均可独立选择策略，默认使用 AUTO，策略组与匹配规则中，Google 位于 Apple 前，TikTok 位于 Emby 前。

`OpenAI` 策略组承接桌面 AI 进程、OpenAI、Grok 和 Gemini。OpenAI 和 Gemini 使用 blackmatrix7 的上游规则，[Grok](rules/Grok.yaml) 使用从上游提取的域名子集。Gemini 优先于通用 Google 分流。

[桌面 AI 进程规则](rules/AI_Process.yaml)由主配置以 `AI_Process` classical 集合引用，统一进入 `OpenAI` 策略组，包含 Claude UDP 123 组合规则、Claude Code 和 Codex 的原生进程名。保持 `find-process-mode: strict`，更新主配置即可加载，规则适用于运行客户端的本机，按日志识别到的实际进程名匹配。旧 Node.js 安装需按独立路径补充 `PROCESS-PATH`，不启用通用 `node.exe` 分流。

[DirectRevise](rules/DirectRevise.yaml) 将 `snssdk.com` 及其子域交给直连策略。TikTok 专属规则在隐私和广告拦截之后匹配。

本地 TikTok 集合基于 blackmatrix7，并按 [v2fly 的 TikTok 集合](https://github.com/v2fly/domain-list-community/blob/master/data/tiktok)补充 CDN 与登录静态资源域，保留关键词和进程匹配，使用 `behavior: classical`。具体条目和来源见文件注释，上游许可证保存在 [licenses/](licenses/)。后续维护直接修改该文件。Mihomo 与转换后的 Stash 共用该集合，广告拦截及直连修正仍优先。

## 匹配顺序

[主配置](config.yaml) 的 `rules` 从上到下匹配，策略组的显示顺序不影响分流。

1. 自用域名、回环保护、局域网和公网污染地址检测。
2. 隐私、广告、直连修正和下载规则。
3. PayPal、AI、TikTok、Emby、媒体和厂商服务。媒体先匹配本地域名及进程，再从上游域名集合中排除共享域名。
4. 代理修正、桌面应用、国内外综合规则、媒体与服务补充、国内 IP 和兜底。

`DirectRevise`、`ProxyRevise`、`BlockRevise` 分别用于直连、代理和拦截修正。`DirectRevise` 位于广告和隐私拦截之后，`ProxyRevise` 位于专属服务之后。

Mihomo 的 Steam 云存储与 GlobalSign 证书检查由 `DirectRevise` 中的五条精确域名规则直连，[Steam 下载 CDN 补充](rules/Steam_Download.yaml)使用 domain 集合，位于综合 `Game` 分流之前。下载集合仅覆盖 CDN，不按 Steam 进程整体分流，也不将商店和社区统一直连。`ProxyRevise` 中的节点地址范围保留到 `179.255.0.0/16`，不记录完整主机地址。

[Hijacking_DNS](rules/Hijacking_DNS.yaml)只包含公网污染地址信号，放在 `Lan` 后、宽泛国内直连前，并交给 `Verizon`。如需经 DMIT 中转，在节点订阅里配置 `dialer-proxy`。`Lan` 使用 `no-resolve`，污染地址检测仍允许解析。该集合不能识别所有 HTTP 注入或未来新增的污染地址，不能保证所有网站均可访问。

Mihomo 的直连 DNS 遵循 `nameserver-policy`。既有国内域名和下载集合继续使用国内 DoH 直连，其余默认通过代理访问 Google/Cloudflare DoH，避免直连出口用独立国内解析器再次查询境外域名。`ChinaIP` 使用 MetaCubeX 的纯 CIDR 集合，ASN `132203` 由 [ChinaIP_Extra](rules/ChinaIP_Extra.yaml) 以 classical 规则补充，并保留在 IP 分流阶段。Stash 转换脚本单独处理 DNS。

[LoopbackGuard](rules/LoopbackGuard.yaml) 位于局域网放行之前，只拒绝通过代理再次访问本机代理端口的请求，防止嵌套连接回到核心自身，其他本机服务和普通代理请求不受影响。修改 `mixed-port` 时应同步调整集合中的端口，`no-resolve` 保证此检查不会额外触发 DNS 解析。
