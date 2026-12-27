# Stash 功能覆写

`dev` 在 [Loon 的插件配置](../loon_config.conf) 中核对指定的三个启用地址，下载和构建共用 [STASH_PLUGINS](fetch_dependencies.py)。其他 Loon 插件不会随之导入。原始插件来自[可莉插件中心](https://hub.kelee.one/)，原作者、来源和版本请见各自的快照。

| 插件 | 在 Stash 中的作用 |
| --- | --- |
| [AppleWeatherEnhancer](sources/AppleWeatherEnhancer.lpx) | 保留 WeatherKit 可用性和天气数据两条响应脚本、配套规则与参数。脚本来自 [NSRingo / WeatherKit](https://github.com/NSRingo/WeatherKit)，默认天气和下一小时降水数据源为 ColorfulClouds，令牌留空 |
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

默认优先复用已有来源和脚本快照。需要更新时，给下载命令加 `--refresh`。下载失败时保留已有快照。构建产物为根目录的 `stash_plugins.stoverride`，来源、数量和逐项位置见 [report.json](report.json) 与 [locations.json](locations.json)。不要手改生成文件。

校验覆盖来源、原生规则、脚本引用、MITM 排除项、Sub-Store 单脚本与分步处理的一致性、重复执行和下载失败处理。客户端实际效果仍需在设备上验证。版权和使用声明见[仓库说明](../README.md)。
