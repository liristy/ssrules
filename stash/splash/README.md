# Stash 开屏与广告弹窗

仅供个人使用，不用于商业用途。同一份应用规则可用于 Sub-Store 脚本或独立覆写。此模块只管理开屏与营销弹窗。

## 通过 Sub-Store 使用

只启用 [stash_override.js](../stash_override.js)。默认输入为 Mihomo 配置，已有完整 Stash 配置时可将顶部的 `STASH_OPTIONS.convertMihomo` 设为 `false`。确认订阅已包含内嵌规则后，停用单独安装的开屏覆写。独立导入方式见下一节。

### 按应用维护

- 暂停单个应用时，在 `stash_override.js` 的 `STASH_OPTIONS.disabledApps` 中填入分组名，如 `new Set(['哔哩哔哩', '懂球帝'])`。保存后，用未合并过这些规则的基础配置重新生成订阅。原配置已有的规则不会被主动删除。
- 修改接口时编辑 [build.py](build.py)，在 [sources.json](sources.json) 保留来源，在 [verify.py](verify.py) 添加正反例。不要手改 JS 末尾的应用分组。
- 内嵌脚本采用「应用名 · 功能」命名，如 `盒马 · 开屏视频过滤.js`。构建时按应用名和 `purpose` 生成同名的 Stash 脚本及引用。同一应用多个接口可共用脚本。URL、jq 和 Mock 规则按应用分组，无需创建额外脚本。
- 在本目录运行 `python -B sync_substore.py`，只更新 `stash_override.js` 中 `BEGIN generated splash apps` 与 `END generated splash apps` 之间的内容。顶部选项与合并函数独立维护。仅检查同步状态可加 `--check`。

## 在 iPhone 上使用

1. 如需独立覆写，在本目录执行 `python -B build.py`，把生成的 `SplashPopup.stoverride` 保存到「文件」，在 Stash 的「覆写」页面从本地导入并启用，重载配置。只需这个文件。三个脚本已内嵌。
2. HTTPS 改写需要 Stash 开启 MITM 并信任自己生成的证书。已有可用证书时无需重新生成。不要导入他人提供的私钥或根证书。
3. 退出目标应用后重新打开，查看 Stash 请求记录。旧的缓存素材可能继续显示。若页面、视频或通知异常，先停用该覆写复查。其他广告覆写及主配置原有的 AdBlock、隐私规则会独立生效。

主文件覆盖 32 个应用或小程序组，有 48 条 URL 改写、15 条 jq 正文改写、1 条正文正则替换、1 条 Mock 静态响应、6 条脚本绑定（共用 3 个内嵌脚本），共 51 个明确的 MITM 主机。没有通配符主机、分流规则、全局 QUIC 或 DNS 修改。参阅 Stash 的 [HTTP 改写](https://stash.wiki/http-engine/rewrite)、[脚本请求与响应](https://stash.wiki/script/rewrite-requests)和[内嵌脚本](https://stash.wiki/script/manage-script)说明。

更新时只启用一个版本。MITM 在主机级生效，具体改写再按路径或字段筛选。新增的招商银行主机仅为 `webappcfg.paas.cmbchina.com`，仅匹配开屏配置路径。若银行或携程等应用连接异常，请停用覆写复查，不要关闭证书校验。

## 主文件覆盖范围

| 应用 | 开屏 | 广告弹窗 |
| --- | --- | --- |
| 懂球帝 | 仅 ap.dongdianqiu.com/plat/v4，保留图片域名 | — |
| 交管12123 | 仅 sysquery/adver | — |
| 爱思全能版 | 爱思助手首屏广告接口，版本适配待验证 | — |
| 大众点评 | loadsplashconfig | — |
| 美团 | openscreen、startpicture | — |
| 网上国网 | 两个主机的 bootpageoutter 路径 | — |
| 肯德基 | apphome5 和 apphome6 的启动配置 | — |
| 携程旅行 | 旧版 _ma.gif，tripAds 和 getAdsList 中带 splashExtra 对象的素材 | — |
| 招商银行 | getmarketconfig | — |
| 中国电信 | 欢迎页启动动画 | — |
| 铁路12306 | 仅为 POST 请求中的 0007 广告位返回占位素材 | — |
| 高德地图 | 开屏请求和两个配置字段 | 打车运营弹窗字段 |
| 巴士管家 | getmerchantad 仅匹配实测开屏正文长度 | — |
| 贝壳 | 启动页及初始化中的 bootpage | — |
| 哔哩哔哩 | 开屏列表本地返回空配置，处理展示、活动和品牌开屏素材 | — |
| 大麦 | 启动欢迎页 | 营销弹窗 |
| 滴滴 | — | 仅代驾弹窗 |
| 叮咚买菜 | 启动广告 | 霸屏预加载、首页广告、我的页、会员推广和优惠券弹窗 |
| 闲鱼 | 启动素材 | — |
| 华住会 | 启动页 | 首页弹窗 |
| 京东 | 仅 start 的图片及展示次数 | 个人页指定字段中标题带促销词的弹窗，保留含支付、验证等关键字的提示 |
| 盒马 | 符合本地抓包特征的开屏视频 | — |
| 拼多多 | 两个域名的开屏资源 | — |
| 蜻蜓FM | 两个独立开屏广告主机的 HTTPS 请求 | — |
| 小红书 | 启动配置、广告组 | 惊喜盒子样式和营销触发，不拦用户提交操作 |
| 淘宝 | 启动广告位、启动容器及素材路径有开屏标记的活动模板 | — |
| 航旅纵横 | 仅业务号 1000019 内的开屏广告位和素材卡片 | — |
| 微博 | 实时开屏及预加载素材 | — |
| 微信小程序 | 中油好客 | 中油好客、易捷加油 |
| 小黑盒 | 启动广告接口 | — |
| 知乎 | 仅 launch_v2 和 real_time_launch_v2，兼容 HTTP、HTTPS 及显式端口 80、443 | 会员页 popovers_v2 |
| 转转 | 启动广告 | 首页及回收页面弹窗 |

## 处理范围与限制

规则按 URL 或特定字段识别，无法保证所有版本均有效。盒马按文件路径、客户端和视频起始字节判断，同样特征的普通视频可能误拦。叮咚按已观察的预加载参数组合识别，华住会与转转按弹窗接口识别，若上游在同一接口投放业务通知，也可能受影响。未加入通用弹窗屏蔽、证书绕过、页面整理或第三方远程脚本。

## 来源与维护

巴士管家的接口参考 [Mr.Tlyer 的版本记录](https://ntnas.top/archives/52/)和[原规则](https://github.com/MrTlyer/js/blob/main/bsgj.conf)。可莉和 fmz200 的清单中未找到对应条目。实机抓包显示 `mobileapi.chebada.com` 的 `getmerchantad` 由多个广告位共用。实测临时覆写只把解压后恰好为 1560 个非空白字符的正文换为 `{}`，五次命中，未改写 `getmerchantadlist` 和 `getcontentad`。该长度是样本特征，素材变化后可能漏拦，其他广告位长度相同时也可能误拦。若出现异常可单独停用「巴士管家」。

- **铁路12306** 参考 [RuCu6、可莉的插件](https://hub.kelee.one/plugins/12306_remove_ads.lpx)和 [fmz200 引用的 kokoryh 脚本](https://github.com/kokoryh/Script/blob/master/js/12306.js)。对 ad.12306.cn 的 getAdList 识别 0007，以单条无有效下载地址的占位素材响应。保留 G0054 和其他广告位，不处理购票网关。
- **航旅纵横** 对照[可莉收录的佚名插件](https://hub.kelee.one/plugins/Umetrip_remove_ads.lpx)、[fmz200](https://github.com/fmz200/wool_scripts/blob/main/Scripts/umetrip/umetrip_ads.js) 和 [AeonWorks 的开屏识别标记](https://github.com/AeonWorks/forStash/blob/main/My_AdBlock.stoverride)。处理 sns、startup、discardrp 和 home 四个主机的 /gateway/api/umetrip/native。用请求头 rpid 或响应外层字段 5 确认业务号 1000019，两者冲突时放行。保留 1000002 等其他业务，不整段拒绝网关或图片域名。
  - 原抓包规则 LocalUmetripSplashV2 仅用于 sns.umetrip.com 的 HTTPS POST 响应，要求请求头 rpid 为 1000019。按 Protobuf 路径 7.1.3.5.8 定位卡片，在同一卡片中检查 contentCardList、isFullScreen 和 lottieAndVideo。兼容内嵌 JSON、等号写法及单独的全屏标记。明确为 false、0 或相互矛盾的标志会放行。若外层字段 5 不是七位数字，则不用于否定已确认的请求头业务号。
  - 两次手机抓包中，sns 的同一开屏位都下发了三张卡片，逐张判断全屏标志会漏掉后两张。多素材规则仅对 sns 生效。要求同一广告位（7.1）只有一组展示配置，字段 7.1.3.4 精确为「开屏页」，7.1.3.5.37 精确为 ADVERT，且每张卡片均含 advert_ 和 /fs/advert/polite 素材路径。此时按广告位移除全部素材和备用图（7.1.9），无需每张卡片各自标为全屏。字段冲突或混有普通卡片时仍逐张判断。home 主机仅凭全屏视频标志不会触发删除。
  - 广告位的判断使用删除卡片前的原始内容。若全部卡片均已识别为开屏，且原广告位有「开屏页」和广告标记，或删卡后只剩空的容器，则移除整个广告位。若还有普通卡片，或其他配置的用途无法确认，则只删开屏卡片。
  - 日志示例为「航旅纵横 1000019 [sns] 移除广告位 1，单独移除卡片 0」。整组删除时不重复计算内层卡片。单独删除卡片时另列「保留混合位」和「保留未确认配置」的数量，分别表示还有其他卡片和仅余用途不明的配置。日志只反映本次响应的修改结果。无需分享网址、请求头或行程内容。
- **携程旅行** 对照 [fmz200 携程条目](https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L7336)、[智行共用域名的 scjson 路径](https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L7764)和 [blackmatrix7 的接口清单](https://github.com/blackmatrix7/ios_rule_script/blob/master/rewrite/Surge/AdvertisingLite/AdvertisingLite.sgmodule#L812)。只在 seats 或 data.seats 的广告列表中移除 creativeMaterial.splashExtra 为对象或可解析为对象的素材。其余素材保留，无法识别的结构放行。未确认当前携程版本使用哪条路径。

知乎对照了[可莉的知乎插件](https://hub.kelee.one/plugins/Zhihu_remove_ads.lpx)和 [fmz200 的开屏条目](https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L7719)。只对 api.zhihu.com 的两个开屏路径返回空对象，保留首页横幅、回答页和通用广告样式接口。若仍有开屏广告，在 Stash 请求记录中检查 /commercial_api/ 下的路径、端口和响应。仅看到域名时先核对当前订阅和 MITM。

哔哩哔哩参考 [kokoryh 的可莉插件](https://hub.kelee.one/plugins/Bilibili_remove_ads.lpx)、[Sparkle](https://github.com/kokoryh/Sparkle/blob/master/dist/bilibili.json.js) 及 [fmz200 开屏条目](https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L4640)。用 [Stash Mock](https://stash.wiki/http-engine/rewrite#mock) 为 app.bilibili.com 的 /x/v2/splash/list 返回无素材的成功响应，展示时长为零，最小展示间隔和拉取间隔均为一年。另外三个开屏路径只处理展示和预加载字段。没有修改推荐、直播、播放页、导航或全局 QUIC。若仍出现全屏广告，请核对覆写版本和 MITM 状态，在 Stash 请求记录中过滤 app.bilibili.com，确认能看到 /x/v2/splash/ 路径。无需分享查询参数或请求头。

新增路径参考奶思的 [blockAds.plugin](https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin)（2026-12-27，[许可](https://github.com/fmz200/wool_scripts/blob/main/LICENSE)）。另对照了 [京东](https://github.com/fmz200/wool_scripts/blob/main/Scripts/jingdong/jingdong.js)、[淘宝](https://github.com/fmz200/wool_scripts/blob/main/Scripts/myBlockAds.js)、[小红书](https://github.com/fmz200/wool_scripts/blob/main/Scripts/xiaohongshu/xiaohongshu.js) 的字段。京东标题和淘宝路径筛选是本地保守判断，可能漏拦。携程按素材筛选，未整条拒绝 tripAds。

每个插件的原作者、地址、日期及脚本出处见 [sources.json](sources.json)。参考[可莉插件中心](https://hub.kelee.one/)与 [fmz200（奶思）合集](https://raw.githubusercontent.com/fmz200/wool_scripts/main/Loon/plugin/blockAds.plugin)的接口和注释，按用途独立编写匹配和字段处理。华住会、拼多多、高德、蜻蜓FM、知乎等同时核对了合集中的开屏路径。微信小程序条目感谢张军。12306 广告位参考 [kokoryh 的脚本](https://github.com/kokoryh/Script/blob/master/js/12306.js)，航旅纵横业务号参考 [fmz200 的脚本](https://github.com/fmz200/wool_scripts/blob/main/Scripts/umetrip/umetrip_ads.js)。盒马、叮咚与航旅纵横参考本地历史抓包记录。各上游的版权、许可和使用声明分别适用，请勿公开分发。

在本目录执行以下命令即可重建和验证。需要 Python 3.11+、PyYAML、jq 的 Python 包和 Node.js 22。无需联网或读取其他覆写。

```powershell
python -B sync_substore.py
python -B verify.py
```

测试检查文件可重建、URL 正反例、域名边界、jq 字段保留和三个内嵌脚本的样例，逐项比较内嵌版和独立版。再按 [Stash 模块说明](../README.md) 验证两种输入模式的合并结果。未在 iPhone 上实测本版。
