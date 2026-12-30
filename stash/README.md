# Stash 功能覆写

`main` 的远程覆写下载和构建共用 [STASH_PLUGINS](fetch_dependencies.py)。苹果天气增强直接采用 [NSRingo / WeatherKit v4.0.0-beta5](https://github.com/NSRingo/WeatherKit/releases/tag/v4.0.0-beta5) 的模块和脚本。Google 和 HTTPDNS 使用[可莉插件中心](https://hub.kelee.one/)的上游资源。三项来源由 `STASH_PLUGINS` 统一管理，MITM 排除项由 [build.py](build.py) 的 `MITM_EXCLUSIONS` 管理。

| 插件 | 在 Stash 中的作用 |
| --- | --- |
| [苹果天气增强](snapshots/sources/iRingo.WeatherKit.lpx) | 处理空气质量等级和两种天气预警请求，以及可用性、v2 和 v3 天气响应。天气、下一小时降水及当前污染物默认使用 ColorfulClouds，预警使用 QWeatherWeb，令牌留空 |
| [Google](snapshots/sources/Google.lpx) | 搜索和地图各保留一条 307 跳转 |
| [Block_HTTPDNS](snapshots/sources/Block_HTTPDNS.lpx) | 保留 HTTPDNS 域名、IP、请求特征、例外与 URL 重写 |

## 目录

| 路径 | 用途 |
| --- | --- |
| [stash_override.js](stash_override.js) | Sub-Store 入口与选项 |
| [snapshots/](snapshots/) | 三项功能的源文件、脚本、依赖清单、版本和构建报告 |
| [runtime/](runtime/) | 生成的 WeatherKit 脚本，供 Stash 下载 |
| [splash/](splash/) | 开屏与营销弹窗规则和验证工具 |
| [tests/](tests/) | 单元测试、Sub-Store 模拟和本地路径检查 |

## 使用

| 输入 | `stash_override.js` 顶部的 `STASH_OPTIONS.convertMihomo` | 结果 |
| --- | --- | --- |
| Mihomo 基础配置 | `true`（默认） | 转换策略、DNS 和分流，合并三项远程功能及内嵌开屏与弹窗规则 |
| 已有完整 Stash 配置 | `false` | 直接合并相同功能，沿用已有基础配置 |

`STASH_PLUGIN_URL` 指向 [features.stoverride](features.stoverride)。其中 `rules` 与 `http.url-rewrite` 处理 HTTPDNS，两个 307 改写处理 Google，`http.script` 与 `script-providers` 绑定天气脚本。内嵌部分由 [开屏模块](splash/README.md) 生成，不另行下载。更新订阅后检查 `http.mock` 中的哔哩哔哩开屏路径和 `http.url-rewrite` 中的懂球帝路径，确认已加载再停用旧的独立开屏覆写。

在 Sub-Store 的**文件处理**中使用 [stash_override.js](https://raw.githubusercontent.com/liristy/ssrules/main/stash/stash_override.js)，不要放到节点操作。脚本在两种模式下均保留用户原有的证书和自定义脚本。默认模式下通用 QUIC 和 UDP 443 拦截放在基础分流之后、兜底之前，天气插件的特定 QUIC 规则单独保留。

转换[本仓库基础分流](../mihomo/README.md)时，脚本移除 Windows 专用的 `Application_CN`，下载 [Hijacking_DNS.yaml](../mihomo/rules/build/Hijacking_DNS.yaml)，在原位置展开 14 条网段规则，保留回环保护、Lan 和污染地址检查的顺序。旧配置提供的网段列表也可读取。下载失败时保留原输入。

转换后有 29 份远程分流文件和 47 条基础规则，另加功能覆写。主配置或 `Hijacking_DNS` 更新后需要重新执行 Sub-Store 文件处理。LoopbackGuard、Emby、Game_Domain、ProxyRevise 等规则集由 Stash 定期下载。

脚本将 `DMIT` 的 `empty-fallback: REJECT` 转成 Stash 显式成员 `REJECT`，保留 `include-all` 和节点筛选。这样即使筛选结果为空，策略组也不会变成直连。已有手动成员时保留原列表。请使用 [Stash 5.1 或更新版本](https://stash.wiki/proxy-protocols/proxy-groups)，以便自动引入节点时保留显式成员。仅合并模式沿用输入配置的策略组。

只需要前三项时，可单独导入 [features.stoverride](https://raw.githubusercontent.com/liristy/ssrules/main/stash/features.stoverride)。同一份配置只选一种加载方式。天气脚本通过本仓库的 `runtime/` 地址加载。HTTPS 功能需要在设备上启用 MITM 并信任自己的证书。

升级时从未合并旧插件的基础配置重新生成，停用额外导入的旧版「广告净化」覆写。脚本拒绝合并旧版广告缓存，不会主动删除输入文件里已有的自定义内容。基础配置中的 AdBlock 与隐私分流仍由对应规则集控制。

## 维护与检查

`main` 的 Stash 插件由维护者按需手动更新。使用 Python 3.11+、Node.js 22，在仓库根目录执行以下命令。使用已有快照时按原样执行，需要更新上游时将下载命令替换为 `python stash/fetch_dependencies.py --refresh`。

```powershell
python -m pip install -r stash/requirements.txt
python stash/fetch_dependencies.py
python stash/build.py
python stash/validate.py
python -m unittest discover -s stash -p 'test_*.py'
python -B stash/splash/verify.py
```

WeatherKit 固定在指定版本，下载失败或校验值不匹配时保留已有快照。升级时在 [fetch_dependencies.py](fetch_dependencies.py) 同步更新 `WEATHERKIT_RELEASE` 和 `WEATHERKIT_HASHES`，再用 `--refresh` 刷新，并对照同版官方 Stash 覆写检查规则、脚本与参数。

构建产物为本目录的 `features.stoverride`，来源、数量和逐项位置见 [report.json](snapshots/report.json) 与 [locations.json](snapshots/locations.json)。不要手改生成文件。切换天气版本后，清理 `runtime/` 中已无引用的旧脚本，并在提交前复核构建报告。

校验覆盖来源、原生规则、脚本引用、MITM 排除项、Sub-Store 两种输入模式、重复运行的一致性和下载失败处理。客户端实际效果仍需在设备上验证。

仅供个人使用，不用于商业用途。第三方资源的版权归原作者所有，使用时遵循各自的许可和授权范围。
