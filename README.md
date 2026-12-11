# ssrules

> 本仓库仅供个人使用，不用于商业用途。第三方资源的版权及许可归各自原作者所有。

个人维护的 Loon、Mihomo 和 Stash 网络配置、分流修正规则与广告净化适配仓库。主要工作是整理上游资源、筛选所需功能、适配客户端语法和维护生成流程；第三方规则、脚本、图标和数据的原始成果归各自作者所有。

包含客户端配置、分流规则、应用去广告和天气增强功能。

## 仓库结构

| 文件或目录 | 用途 |
| --- | --- |
| [loon_config.conf](loon_config.conf) | Loon 主配置：DNS、策略组、远程分流与插件引用；也是广告构建读取的插件启用入口 |
| [mihomo_config.yaml](mihomo_config.yaml) | Mihomo 基础配置：DNS、TUN、策略组及规则集合 |
| [stash_override.js](stash_override.js) | Sub-Store 文件脚本：将基础配置转换为 Stash 配置 |
| [stash_plugins.js](stash_plugins.js) | Sub-Store 文件脚本：将广告净化配置合并到主配置 |
| [stash_plugins.stoverride](stash_plugins.stoverride) | 自动生成的 Stash 广告覆写；可以直接导入 Stash，也可作为上述合并脚本的数据源 |
| [Rule/list/](Rule/list/) | Loon 使用的列表规则，包括直连、代理、拦截修正及其他分类 |
| [Rule/yaml/](Rule/yaml/) | YAML 规则集合，供基础配置引用；与 `.list` 有对应分类，也有客户端专用分类 |
| [stash-plugins/](stash-plugins/) | 广告来源快照、依赖、功能筛选、转换构建、运行脚本和校验工具 |
| [.github/workflows/update-stash-plugins.yml](.github/workflows/update-stash-plugins.yml) | 定时刷新上游、构建、校验和提交生成产物 |
| [AGENTS.md](AGENTS.md) | 自动化维护规范：资源来源、文件职责和修改流程 |

`DirectRevise`、`ProxyRevise`、`BlockRevise` 分别用于直连、代理和拦截修正；`Emby`、`OpenAI` 等服务分类交给对应策略处理。`Hijacking_DNS` 是基础分流中的特定地址集合，与广告插件中的 HTTPDNS 拦截不是同一个概念。

## 使用方式

### Loon 与 Mihomo

按所用客户端选择对应主配置，并补齐自己的节点或订阅。公开模板的控制器密钥和代理认证项留空，需要时只在本地设置，不上传真实凭据。策略组中的节点名称、筛选条件及网络参数是个人配置，使用前需按自己的环境调整。Loon 插件不等同于 Stash 广告产物：后者会经过功能筛选和语法转换。

Mihomo 的 Google 使用 blackmatrix7 规则集，TikTok 使用本仓库维护的 [TikTok.yaml](Rule/yaml/TikTok.yaml)，两者均可独立选择策略，默认使用 AUTO；策略组与匹配规则中，Google 位于 Apple 前，TikTok 位于 Emby 前。

Mihomo 的 `OpenAI` 策略组同时承接 OpenAI、Grok、Gemini 和 Claude，规则来源为 blackmatrix7。Gemini、Claude 使用上游独立的 classical 集合，Claude 另通过 [域名补充](Rule/yaml/Claude_Extra.yaml)覆盖 `claude.com` 及其子域；Grok 使用从上游 `Proxy_Domain.yaml` 提取的 [域名子集](Rule/yaml/Grok.yaml)，后续手动核对上游更新。Gemini 优先于通用 Google 分流；通过 `stash_override.js` 转换后也会保留这些分流。更新主配置后，在 `OpenAI` 策略组选择相应节点。

[桌面 AI 进程规则](Rule/yaml/AI_Process.yaml)由主配置以 `AI_Process` classical 集合引用，统一进入 `OpenAI` 策略组，包含 Claude UDP 123 组合规则、Claude Code 和 Codex 的原生进程名。保持 `find-process-mode: strict`，更新主配置即可加载；规则适用于运行客户端的本机，按日志识别到的实际进程名匹配。旧 Node.js 安装需按独立路径补充 `PROCESS-PATH`，不启用通用 `node.exe` 分流。

上游 DouYin 与 TikTok 集合都包含 `snssdk.com`。本仓库 TikTok 集合移除该重叠项，并通过 `DirectRevise` 将该域及其子域（包括 `aweme.snssdk.com`、`is.snssdk.com`）设为直连；`isnssdk.com`、`tiktok.com` 等其他 TikTok 域名仍按原策略处理。

TikTok 网页的 `mssdk.tiktokw.us` 在基础配置中设有精确例外，优先于 AdRules 等广告集合并交给 TikTok 策略，避免该请求被拦截；页面恢复情况需在客户端更新后验证。

本地 TikTok 集合基于 blackmatrix7，并按 [v2fly 的 TikTok 集合](https://github.com/v2fly/domain-list-community/blob/master/data/tiktok)补充 CDN 与登录静态资源域，保留关键词和进程匹配，使用 `behavior: classical`。具体条目和来源见文件注释，上游许可证保存在 [Rule/licenses/](Rule/licenses/)。后续维护直接修改该文件；现有广告定时构建不会自动刷新它。Mihomo 与转换后的 Stash 共用该集合，广告拦截及直连修正仍优先。

主配置 `rules` 从上到下匹配，按以下层次排列：**自用域名与局域网 → 公网污染 IP 识别 → 隐私及广告拦截 → 直连修正 → 下载直连 → 专属服务 → 通用补充 → 国外/国内集合 → IP 分流 → 兜底**。策略组在界面中的排列不影响匹配顺序。Google 优先于 Apple，厂商服务优先于综合 Game 集合；例如 `login.live.com` 交给 Microsoft。`DirectRevise` 位于隐私及广告拦截之后，避免宽泛白名单抢先放行跟踪域名；`ProxyRevise` 则补充专属服务之后的通用代理，不能把两个修正集合视为同一优先级。

Mihomo 的 Steam 云存储与 GlobalSign 证书检查由 `DirectRevise` 中的五条精确域名规则直连；[Steam 下载 CDN 补充](Rule/yaml/Steam_Download.yaml)使用 domain 集合，位于综合 `Game` 分流之前。下载集合仅覆盖 CDN，不按 Steam 进程整体分流，也不将商店和社区统一直连。`ProxyRevise` 中的节点地址范围保留到 `179.255.0.0/16`，不记录完整主机地址。

[Hijacking_DNS](Rule/yaml/Hijacking_DNS.yaml)只包含公网污染地址信号，放在 `Lan` 后、宽泛国内直连前，并交给 `Verizon`（经 DMIT 链式连接）；`Lan` 使用 `no-resolve`，污染地址检测仍允许解析。该集合不能识别所有 HTTP 注入或未来新增的污染地址，不能保证所有网站均可访问。

Mihomo 的直连 DNS 遵循 `nameserver-policy`：既有国内域名和下载集合继续使用国内 DoH 直连，其余默认通过代理访问 Google/Cloudflare DoH，避免直连出口用独立国内解析器再次查询境外域名。`ChinaIP` 使用 MetaCubeX 的纯 CIDR 集合，ASN `132203` 由 [ChinaIP_Extra](Rule/yaml/ChinaIP_Extra.yaml) 以 classical 规则补充，并保留在 IP 分流阶段。本机浏览器与定向 DNS 测试已验证相关路径；Stash 仍由兼容转换脚本使用手机已验证的 DNS，不能将 Windows 测试结论直接当作 iOS 实测。

[LoopbackGuard](Rule/yaml/LoopbackGuard.yaml) 位于局域网放行之前，只拒绝通过代理再次访问本机代理端口的请求，防止嵌套连接回到核心自身；其他本机服务和普通代理请求不受影响。修改 `mixed-port` 时应同步调整集合中的端口，`no-resolve` 保证此检查不会额外触发 DNS 解析。

此开发配置中本次修改的 `DirectRevise`、`ProxyRevise`、`Hijacking_DNS`、`Steam_Download` 和 `ChinaIP_Extra` 引用 `dev` 分支；其他规则来源保持原配置。使用时应更新完整主配置，单独刷新旧规则文件不会带入规则顺序及 DNS 变更。

### Stash 与 Sub-Store

**dev 分支当前范围**：完整导入原来已启用的独立应用插件（Loon `[Plugin]` 清单，排除 fmz200 综合合集），外加完整 Bilibili 插件及原有明确选取的盒马、懂球帝、12306、携程、肯德基、航旅纵横功能。**“完整”指已选插件的内容全部保留，不代表导入所有 App 的去广告规则。** 原本的 fmz200 `blockAds.plugin` 只作为指定功能的来源，不将整个约 730 款 App 合集并入。各独立插件不再按开屏/信息流等功能过滤，构建保留其全部有效规则、重写、MITM、脚本和依赖；精选附加来源仍只限此前已批准的具体功能，避免扩大 App 范围。通用 QUIC 保持由 `stash_override.js` 在兜底前管理。最终规则数以新的 `stash-plugins/report.json` 为准。`main` 不变。

**dev 推荐直接使用** `https://raw.githubusercontent.com/liristy/ssrules/dev/stash_override.js`：此文件现在同时完成 Mihomo → Stash 配置转换和完整插件合并，会在生成时下载 `dev/stash_plugins.stoverride`，无需再叠加 `stash_plugins.js`。直接导入 Stash 的独立覆写仍是 `https://raw.githubusercontent.com/liristy/ssrules/dev/stash_plugins.stoverride`。全部运行脚本引用 `dev/stash-plugins/runtime/`，与 `main` 保持隔离。

dev 完整配置的处理顺序是：

```text
节点或订阅 + mihomo_config.yaml
                ↓
      stash_override.js
    （主配置转换 + 全量插件自动合并）
                ↓
       Stash 更新完整配置
```

在 Sub-Store **文件处理**中只需添加 `dev/stash_override.js` 一项，不能放到节点操作。它保留原 DNS、策略、基础规则和证书，将完整插件分流、MITM、HTTP 重写、脚本与远程提供者并入最终配置。旧的 `stash_plugins.js` 留作兼容独立合并方案；连续运行经过幂等校验，但会重复下载和解析完整覆写，建议移除第二步。

同步 `dev` 的完整 Stash 配置后，在代理列表中打开 `SideStore-Tailnet` 的 [Tailscale 认证](https://stash.wiki/proxy-protocols/proxy-types#tailscale)。该节点独立于 `PROXY` 和 `AUTO`，并使用 Stash 的自动 Tailnet 路由访问同一 Tailnet 的设备。如果 [tailrpproxy](https://github.com/eseiker/tailrpproxy) 以自己的 Tailnet IPv4 作为反射目标，在 SideStore 的 Device IP 填该地址。如果服务器使用默认的 `10.7.0.1/32`，则用现有的置顶规则，并在 Tailscale 管理后台批准该子网路由。

如果不使用一体化 `stash_override.js`，也可以在 Stash 单独导入 [dev 全量广告覆写](https://raw.githubusercontent.com/liristy/ssrules/dev/stash_plugins.stoverride)，但不要同时在完整配置中再导入一份。HTTPS 重写需要正确配置并信任自己的 MITM 证书，不能使用仓库或他人提供的证书私钥和口令。
上述规则层次描述的是主配置。加入全量插件后，规则按 SideStore、插件分流、其余主配置规则的顺序匹配。插件中的前置拦截可能覆盖主配置的其他放行例外。主配置的通用 QUIC 拦截位于现有业务分流、国内直连之后与兜底之前；插件的特定应用 QUIC 规则保留。

更新脚本或构建文件后，需要重新生成配置并在客户端更新。未推送的本地改动不会出现在远程订阅中；Sub-Store 下载缓存也可能影响更新时间。

## 去广告资源

提供应用开屏去广告（含 B 站、航旅纵横、12306、携程、肯德基）、YouTube 去广告、通用广告拦截和苹果天气增强等功能。详细配置见 [广告净化说明](stash-plugins/README.md)。

去广告规则主要来自以下两个来源，具体脚本的作者与依赖以源文件署名为准：

| 来源 | 查找入口 |
| --- | --- |
| 可莉插件中心 | [hub.kelee.one](https://hub.kelee.one/)；具体插件的实际下载地址以其页面为准 |
| fmz200 / 奶思 | [广告拦截与净化合集 blockAds.plugin](https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin) · [原始文件](https://raw.githubusercontent.com/fmz200/wool_scripts/main/Loon/plugin/blockAds.plugin) |

## 生成与维护

| 构建文件 | 职责 |
| --- | --- |
| [focus-policy.json](stash-plugins/focus-policy.json) | 历史精简模式的接口清单；`dev` 全量构建不使用 |
| [extra-plugins.json](stash-plugins/extra-plugins.json) | `dev` 额外加载的完整插件（当前为 Bilibili），不包含精选配置 |
| [fetch_dependencies.py](stash-plugins/fetch_dependencies.py) | 下载插件、依赖脚本及选定合集片段，保存来源信息 |
| [focus.py](stash-plugins/focus.py) | 功能筛选和指定脚本的开屏处理分支提取 |
| [build.py](stash-plugins/build.py) | 语法转换、去重、MITM 范围收敛及产物生成 |
| [validate.py](stash-plugins/validate.py)、[validate.mjs](stash-plugins/validate.mjs) | 配置、引用、表达式和脚本样例校验 |
| `sources/`、`scripts/` | 上游插件与依赖快照，用于构建和溯源，不代表其中所有功能都会启用 |
| `runtime/` | 发布产物实际引用的脚本；保留部分旧哈希文件用于兼容旧客户端 |
| `dependencies.json`、`refresh.json`、`locations.json`、`report.json` | 记录依赖、刷新信息、条目位置和构建统计 |

不要只手动修改 `stash_plugins.stoverride`，应修改插件启用入口、完整插件清单或生成逻辑后重新构建，否则下次更新会覆盖。基础分流变更需要检查相关客户端的规则表示；专属规则无需机械地复制到所有格式。

本地构建依赖 Python 3.11+、Node.js 22 及 Python 依赖：

```powershell
python -m pip install -r stash-plugins/requirements.txt
python -m unittest discover -s stash-plugins -p 'test_*.py'
python stash-plugins/build.py
python stash-plugins/validate.py
```

需要刷新上游快照时，在构建前执行 `python stash-plugins/fetch_dependencies.py --refresh`。使用和分发前应核对相应上游的许可及限制。

当前 GitHub Actions 设置为北京时间每天 08:23 触发，也支持手动运行；实际开始时间可能受平台调度影响。工作流校验成功后才提交变化的生成产物。静态校验与样例测试不等同于手机上所有应用均验证通过，实际效果还取决于应用版本、网络及客户端设置。

## 感谢原作者与贡献者

感谢所有提供规则、脚本、数据、图标、客户端和工具的原作者，以及持续整理、反馈和维护这些资源的社区成员。本仓库的整理与适配建立在这些工作之上，不应被误认为原始资源的独立创作。

以下根据当前配置引用、上游插件署名和脚本来源整理，排名不分先后，也不是完整作者名单：

- **资源整理与合集**：[可莉 / iKelee / luestr](https://github.com/luestr/ProxyResource)、[fmz200 / 奶思](https://github.com/fmz200/wool_scripts)。
- **插件和脚本作者**：[RuCu6](https://github.com/RuCu6)、[zirawell](https://github.com/zirawell/R-Store)、[Maasea](https://github.com/Maasea)、[VirgilClyne](https://github.com/VirgilClyne)、[WordlessEcho](https://github.com/WordlessEcho)、[001ProMax](https://github.com/001ProMax)、[Choler](https://github.com/Choler)、[DivineEngine](https://github.com/DivineEngine)、[app2smile](https://github.com/app2smile)、[kelv1n1n](https://github.com/kelv1n1n)、[zmqcherish](https://github.com/zmqcherish)、[ZenmoFeiShi](https://github.com/ZenmoFeiShi)，以及上游署名的 **wish、小白脸** 等作者。
- **天气增强项目**：[NSRingo / WeatherKit](https://github.com/NSRingo/WeatherKit) 及其作者、贡献者和依赖项目。
- **12306 开屏脚本**：[kokoryh / Script](https://github.com/kokoryh/Script)，经 fmz200 合集引用，本仓库仅提取开屏分支。
- **分流、广告规则与数据**：[blackmatrix7 / ios_rule_script](https://github.com/blackmatrix7/ios_rule_script)、[Cats-Team / AdRules](https://github.com/Cats-Team/AdRules)、[Loyalsoldier / geoip](https://github.com/Loyalsoldier/geoip)、[MetaCubeX / meta-rules-dat](https://github.com/MetaCubeX/meta-rules-dat) 及其引用的数据提供者。
- **工具与图标**：[Sub-Store](https://github.com/sub-store-org/Sub-Store)、[Orz-3 / mini](https://github.com/Orz-3/mini)、[luestr / IconResource](https://github.com/luestr/IconResource)、[101arrowz / fflate](https://github.com/101arrowz/fflate)，以及 Loon、Stash、Mihomo、Python、Node.js、PyYAML、jq 等项目的维护者。

更细的作者和依赖信息请沿 `sources/` 中的 `#!author`、原始脚本注释、`dependencies.json` 和上游仓库继续追溯。若有遗漏或错误，可通过 [本仓库 Issues](https://github.com/liristy/ssrules/issues) 提供原始出处以便补正。

## 使用与来源声明

本仓库仅供个人使用，用于个人配置整理、网络行为研究和客户端兼容适配，不用于商业用途，与所涉及应用、服务及其运营方没有隶属或背书关系。使用者应理解规则的作用，在自己的设备和有权管理的网络中使用，并遵守适用规则及服务约定。

第三方资源的版权、署名及许可归相应权利人；本仓库的致谢、引用或技术转换不意味着已获得额外授权，也不改变原有许可。转用代码时应保留相应版权和许可文本；没有明确许可的资源，不应仅因公开可访问就视为允许任意再分发。

截至本次文档核对，[可莉插件中心](https://hub.kelee.one/) 展示了禁止抓取站点内容、二次修改及公开分发的声明。仓库中已有的下载或转换能力不构成该站点的授权；相关资源的后续处理与公开分发应以权利人的有效许可或明确授权为准。其他来源及合集所引用脚本也应分别核对其声明。

规则可能因应用更新而失效，也可能影响连接速度、页面内容或功能。仓库不承诺永久有效、零误拦截或适配所有环境；修改前保留可恢复的配置，出现异常时可停用对应规则定位原因。请勿将真实订阅凭据、令牌、控制器密钥、证书私钥或密码用于公开分享。

这些说明用于明确用途、来源和边界，不是免责保证，也不能替代应承担的责任。若权利人对相关内容的引用、署名或分发有异议，请通过仓库 Issues 指明条目和依据，维护者将核实并更正或移除。
