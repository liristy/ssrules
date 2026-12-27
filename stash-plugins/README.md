# Stash 功能覆写

`dev` 的下载和构建共用 [STASH_PLUGINS](fetch_dependencies.py)。苹果天气增强直接采用 [NSRingo / WeatherKit v4.0.0-beta5](https://github.com/NSRingo/WeatherKit/releases/tag/v4.0.0-beta5) 的模块和脚本，独立于 Loon 的天气插件。Google 和 HTTPDNS 继续使用[可莉插件中心](https://hub.kelee.one/)的插件，并在 [Loon 配置](../loon_config.conf) 中核对这两个地址和启用状态。

| 插件 | 在 Stash 中的作用 |
| --- | --- |
| [苹果天气增强](sources/iRingo.WeatherKit.lpx) | 处理空气质量等级和两种天气预警请求，以及可用性、v2 和 v3 天气响应。天气、下一小时降水及当前污染物默认使用 ColorfulClouds，预警使用 QWeatherWeb，令牌留空 |
| [Google](sources/Google.lpx) | 搜索和地图各保留一条 307 跳转 |
| [Block_HTTPDNS](sources/Block_HTTPDNS.lpx) | 保留 HTTPDNS 域名、IP、请求特征、例外与 URL 重写 |

## 使用

在 Sub-Store 的**文件处理**中使用 [stash_override.js](https://raw.githubusercontent.com/liristy/ssrules/dev/stash_override.js)，不要放到节点操作。脚本转换基础配置后自动合并功能覆写，保留用户原有的证书和自定义脚本。通用 QUIC 和 UDP 443 拦截放在基础分流之后、兜底之前，天气插件的特定 QUIC 规则单独保留。

已有独立 Stash 配置时，可以单独使用 [stash_plugins.stoverride](https://raw.githubusercontent.com/liristy/ssrules/dev/stash_plugins.stoverride) 或 [stash_plugins.js](https://raw.githubusercontent.com/liristy/ssrules/dev/stash_plugins.js)。同一份配置只选一种加载方式。天气脚本通过本仓库的 `runtime/` 地址加载。HTTPS 功能需要在设备上启用 MITM 并信任自己的证书。

升级时从未合并旧插件的基础配置重新生成，停用额外导入的旧版「广告净化」覆写。脚本拒绝合并旧版广告缓存，不会主动删除输入文件里已有的自定义内容。基础配置中的 AdBlock 与隐私分流仍由对应规则集控制。

## 维护与检查

使用 Python 3.11+、Node.js 22。在仓库根目录执行以下命令。

```powershell
python -m pip install -r stash-plugins/requirements.txt
python -m unittest discover -s stash-plugins -p 'test_*.py'
python stash-plugins/fetch_dependencies.py
python stash-plugins/build.py
python stash-plugins/validate.py
```

默认优先复用已有来源和脚本快照。加 `--refresh` 可重新下载。WeatherKit 固定在指定版本，下载失败或校验值不匹配时保留已有快照。升级时在 [fetch_dependencies.py](fetch_dependencies.py) 同步更新 `WEATHERKIT_RELEASE` 和 `WEATHERKIT_HASHES`，再用 `--refresh` 刷新，并对照同版官方 Stash 覆写检查规则、脚本与参数。

构建产物为根目录的 `stash_plugins.stoverride`，来源、数量和逐项位置见 [report.json](report.json) 与 [locations.json](locations.json)。不要手改生成文件。

校验覆盖来源、原生规则、脚本引用、MITM 排除项、Sub-Store 单脚本与分步处理的一致性、重复执行和下载失败处理。客户端实际效果仍需在设备上验证。版权和使用声明见[仓库说明](../README.md)。
