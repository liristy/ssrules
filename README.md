# SSRules

个人使用的 Mihomo 与 Stash 配置。两端共用基础分流，在 Stash 中通过 Sub-Store 文件处理转换配置并合并功能覆写。

## 使用

1. 从 [Mihomo 基础配置](mihomo/config.yaml) 开始，自行补齐节点或订阅。保留名为 `Verizon` 的节点，并配置可供 DMIT 筛选的备用节点。
2. Mihomo 直接加载完整配置。Stash 在 Sub-Store 的文件处理中使用 [stash_override.js](stash/stash_override.js)。已有完整 Stash 配置时，可关闭 `convertMihomo` 只合并功能。
3. 自有订阅地址读取 GitHub 的 `dev` 分支。本地修改或构建不会更新远程文件。新路径上线前，须先发布对应的分流成品。

## 维护

- [基础分流与构建](mihomo/README.md) 说明来源、业务清单、匹配顺序和离线验证。分流工作流只更新生成的规则及来源锁文件。
- [Stash 功能](stash/README.md) 包括苹果天气增强、Google 跳转和 HTTPDNS 拦截，按需手动更新。[开屏与营销弹窗](stash/splash/README.md) 单独维护并内嵌到转换脚本。
- [仓库维护约定](AGENTS.md) 列出改动入口、验证方法和发布注意事项。

基础分流整理自 blackmatrix7、Cats-Team AdRules、v2fly 和 MetaCubeX 等来源。具体来源、作者和许可见各模块说明及 [licenses](mihomo/licenses/)。

仅供个人使用，不用于商业用途。第三方资源的版权归原作者所有，使用时遵循各自的许可和授权范围。不要提交订阅凭据、口令或证书私钥。
