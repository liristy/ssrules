# 仓库维护约定

本文件适用于整个仓库，记录用户确认的偏好和维护方式。开始修改前阅读本文件及 [README.md](README.md)。Stash 插件相关工作再阅读 [stash/README.md](stash/README.md)。用户后续明确指示优先于这里的既有约定。

## 去广告资源：固定从这两个地方查找

以后用户说“给某个应用去广告”“加入某应用开屏去广告”或要求修复广告规则时，主动查找以下两个来源，不要反复询问来源：

1. **可莉插件中心**：<https://hub.kelee.one/>。按应用名称查找对应插件，核对插件实际下载地址、作者、更新说明及引用的脚本。仓库已有插件通常使用 `https://kelee.one/Tool/Loon/Lpx/` 下的地址；不要凭文件命名习惯猜测一个未核实的地址。
2. **fmz200（奶思）的广告拦截与净化合集**：
   - 浏览：<https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin>
   - 原始文件：<https://raw.githubusercontent.com/fmz200/wool_scripts/main/Loon/plugin/blockAds.plugin>

查找并比较两个来源中的相关条目，追溯引用脚本的实际作者和源文件。本地快照用于定位，上游最新内容需另行核实；来源无法访问时如实说明。

**dev 的远程 `stash/features.stoverride` 仅保留苹果天气增强、Google 跳转和 HTTPDNS 拦截。** `stash/stash_override.js` 另行内嵌 `stash/splash` 的开屏与营销弹窗规则，不引入其他页面净化或整套广告插件。基础分流中的 AdBlock 与隐私规则独立维护。

## 文件职责

仓库只维护 Mihomo 和 Stash。自有文件的远程链接以 `dev/mihomo/` 和 `dev/stash/` 为准。上游 LPX 文件属于 Stash 构建输入，保留实际来源、文件格式与许可。

| 内容 | 修改入口 |
| --- | --- |
| Mihomo 基础配置、策略组和基础分流 | `mihomo/config.yaml` |
| Stash 主配置转换、DNS、策略、QUIC 顺序、功能合并和按应用停用清单 | `stash/stash_override.js` |
| 开屏与营销弹窗来源、生成与同步 | `stash/splash/build.py`、`sources.json`、`sync_substore.py` |
| Stash 功能覆写产物 | `stash/features.stoverride`，由构建生成 |
| Stash 插件来源和下载 | `stash/fetch_dependencies.py` 中的 `STASH_PLUGINS` |
| Stash 格式转换、生成与校验 | `stash/build.py`、`validate.py` |
| 本仓库分流修正规则 | `mihomo/rules/` |

`mihomo/config.yaml` 不写整行或行尾注释，说明放在 `mihomo/README.md`。DNS 地址中的 `#DIRECT` 和 `#PROXY` 属于配置值，须保留。

在 Sub-Store 文件处理中只使用 `stash/stash_override.js` 即可完成主配置转换和功能覆写合并。不要放到节点操作，已有完整 Stash 配置时可将 `STASH_OPTIONS.convertMihomo` 设为 `false`。

Mihomo 分流优先使用上游提供的 `behavior: domain` 规则集，减少 `classical` 规模；需要补充关键词、IP、进程等规则时，使用上游配套的补充集合，避免再叠加包含同一批域名的完整 `classical` 集合。先核实实际文件与覆盖范围；上游没有 domain 版本时保留必要的 classical 规则，不直接修改 behavior 导致格式不兼容或遗漏规则。

QUIC / UDP 443 由 **`stash/stash_override.js`** 管理，位置是现有业务分流、国内直连之后，首条 `MATCH` / `FINAL` 之前。不要在广告覆写里重新前置全局 QUIC 拦截。当前这两条规则只处理兜底前尚未匹配的流量；不能描述为“所有代理连接都会屏蔽 QUIC”。用户已实测全局前置拦截会造成小红书打开和刷新缓慢。

合并逻辑和配置选项直接维护在 `stash/stash_override.js`。仅末尾的应用分组由脚本生成。维护开屏规则时，先阅读 [开屏规则说明](stash/splash/README.md)，在该目录依次执行 `python -B sync_substore.py` 与 `python -B verify.py`。用 `stash/tests/test_substore.mjs` 核对转换与仅合并两种模式、缓存兼容、幂等性与用户自带配置的保留情况。

## 插件维护流程

1. 检查当前产物是否已经包含目标功能，避免重复添加。
2. 处理去广告需求时按上述两个来源查找条目，核对请求路径、处理逻辑、依赖和原作者，保留溯源信息。
3. Stash 下载与构建共享同一份选择清单。维护三项功能时，核对 WeatherKit 响应脚本、Google 搜索和地图跳转以及 HTTPDNS 规则。
4. 重新生成 `stash/features.stoverride` 和关联产物。不要只手改生成文件，否则每日构建会覆盖。不要为了一条规则刷新或扩展无关功能。
5. 修改 Stash 功能后执行 `python stash/build.py`、`python stash/validate.py` 和 `python -m unittest discover -s stash -p 'test_*.py'`。执行 `python -B stash/splash/verify.py`，验证应用规则与内嵌内容的一致性及 Sub-Store 合并后的顺序。
6. 同步功能说明及原作者致谢。区分静态检查、样例测试与手机实测；没有手机验证就不能声称应用效果已实测。
7. 说明本地修改、提交、推送和客户端更新各自是否完成。仅修改本地文件不会更新 GitHub 远程订阅。

## 来源、声明和保留事项

README 面向首次阅读仓库的人，介绍用途、结构、来源、使用方法和声明；AGENTS.md 记录稳定的维护规则。两者均不记录口误纠正、对话原话或沟通过程。

仓库总览保持简洁，具体接口、MITM 和脚本实现放在对应模块文档。

仓库声明为“仅供个人使用，不用于商业用途”。后续维护文档时保持这一用途说明，不将其表述为面向公众提供的商业服务，也不将个人使用声明视为第三方资源的授权。

保留上游作者、来源 URL、许可证及必要的版权声明，不把汇总、转换或裁剪说成原始规则创作。不统一替第三方资源授予许可证，致谢和免责声明不能代替授权；尤其注意可莉站点关于抓取、二次修改及公开分发的声明，具体使用方式以对应上游的有效许可或授权为准。

不要在说明、日志或示例里复制真实证书私钥、口令、控制器密钥或订阅凭据。不要覆盖用户的其他未提交修改。当前功能细节以构建代码、清单和实际产物为准，发生变化时同步更新文档。
