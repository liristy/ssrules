// Sub-Store 文件处理入口。默认将 Mihomo 配置转换为 Stash，再合并远程功能与内嵌规则。
// 日常选项放在这里。文件末尾的应用规则由 stash/splash 生成。
const STASH_OPTIONS = {
  convertMihomo: true,      // 输入已经是完整 Stash 配置时可设为 false，只合并功能。
  disabledApps: new Set([]), // 按分组名停用，例如 new Set(['京东', '哔哩哔哩'])。
};

// 远程覆写只提供苹果天气增强、Google 跳转和 HTTPDNS。
const STASH_PLUGIN_URL = 'https://raw.githubusercontent.com/liristy/ssrules/main/stash/features.stoverride';
const STASH_REMOTE_HTTP_FIELDS = ['mitm', 'url-rewrite', 'script'];

const STASH_QUIC_RULES = [
  'PROTOCOL,QUIC,REJECT,no-track',
  'AND,((NETWORK,UDP),(DST-PORT,443)),REJECT,no-track',
];
const STASH_PREVIOUS_QUIC_RULES = [
  ...STASH_QUIC_RULES,
  'AND,((PROTOCOL,QUIC),(NOT,((GEOIP,CN)))),REJECT,no-track',
  'AND,((NETWORK,UDP),(DST-PORT,443),(NOT,((GEOIP,CN)))),REJECT,no-track',
];
const stashQuicKey = rule => rule.replace(/\s+/g, '').replace(/,no-track$/, '');
const STASH_PREVIOUS_QUIC_KEYS = new Set(STASH_PREVIOUS_QUIC_RULES.map(stashQuicKey));

async function operator(input) {
  if (!input || typeof input.$content !== 'string') {
    throw new Error('请在 Sub-Store 的文件处理中使用本脚本，不要放到订阅的节点操作中。');
  }
  // 转换和插件合并都成功后才更新原始内容。
  const source = ProxyUtils.yaml.safeLoad(input.$content);
  const base = STASH_OPTIONS.convertMihomo ? await main(source) : source;
  const config = await stashMergePlugins(base);
  input.$content = ProxyUtils.yaml.safeDump(config);
  return input;
}

// 基础配置转换
async function main(config) {
  if (!config || !Array.isArray(config.rules) || !Array.isArray(config['proxy-groups'])) {
    throw new Error('请先合并 mihomo/config.yaml，再执行 Stash 覆写。');
  }

  // 1. Stash 保留 GLOBAL；只修改策略名称和引用，不改域名、URL 或规则集名称。
  const groups = config['proxy-groups'];
  if (groups.some(g => g.name === 'GLOBAL') && groups.some(g => g.name === 'Global')) {
    throw new Error('GLOBAL 与 Global 策略组同时存在，请先解决重名。');
  }
  const rename = value => value === 'GLOBAL' ? 'Global' : value;
  for (const group of groups) {
    group.name = rename(group.name);
    if (Array.isArray(group.proxies)) group.proxies = group.proxies.map(rename);
    // Stash 将空组视作 DIRECT。显式成员不受 filter 影响，测速时跳过不可用的 REJECT。
    if (group.name === 'DMIT' && group.type === 'url-test' && group['empty-fallback'] === 'REJECT') {
      if (!group.proxies?.length) group.proxies = ['REJECT'];
      delete group['empty-fallback'];
    }
    if (group['ssid-policy']) {
      for (const key of Object.keys(group['ssid-policy'])) {
        group['ssid-policy'][key] = rename(group['ssid-policy'][key]);
      }
    }
  }
  const renameRule = rule => {
    const parts = rule.split(',');
    let index = parts.length - 1;
    while (index > 0 && ['no-resolve', 'no-track'].includes(parts[index].trim())) index--;
    if (index > 0 && parts[index].trim() === 'GLOBAL') parts[index] = 'Global';
    return parts.join(',');
  };

  // 2. 沿用手机已验证的 DNS：国内 DoH 直连，继承普通 Fake-IP 排除项。
  const dns = config.dns || {};
  config.dns = {
    ipv6: dns.ipv6 ?? false,
    'follow-rule': false,
    'fake-ip-filter': (dns['fake-ip-filter'] || []).filter(
      entry => !/^(rule-set|geosite):/.test(String(entry))
    ),
    'default-nameserver': ['223.5.5.5', '119.29.29.29'],
    nameserver: ['https://dns.alidns.com/dns-query', 'https://doh.pub/dns-query'],
  };

  const providers = config['rule-providers'] || {};
  // 3. iOS 不使用这组 Windows 进程规则。
  delete providers.Application_CN;

  // 4. 仅在原配置仍使用已知源时拆分 Privacy，保留源更新间隔和其他参数。
  const privacy = providers.Privacy;
  const splitPrivacy = /\/Privacy_Classical\.yaml(?:[?#]|$)/.test(privacy?.url || '');
  if (splitPrivacy) {
    if (providers.Privacy_Domain) {
      throw new Error('Privacy_Domain 已存在，无法安全添加兼容域名集合。');
    }
    providers.Privacy_Domain = {
      ...privacy,
      behavior: 'domain',
      url: privacy.url.replace('Privacy_Classical.yaml', 'Privacy_Domain.yaml'),
      path: './ruleset/stash/Privacy_Domain.yaml',
    };
    privacy.url = privacy.url.replace('Privacy_Classical.yaml', 'Privacy.yaml');
    privacy.path = './ruleset/stash/Privacy_Other.yaml';
  }

  // 5. 已知 ChinaMax_IP 源混入 ASN；采用与手机验证版相同的替代源。
  const china = providers.ChinaIP;
  const replaceChina = /\/ChinaMax\/ChinaMax_IP\.yaml(?:[?#]|$)/.test(china?.url || '');
  if (replaceChina) {
    china.url = china.url.replace('/ChinaMax/ChinaMax_IP.yaml', '/ChinaIPs/ChinaIPs_IP.yaml');
    china.path = './ruleset/stash/ChinaIPs.yaml';
  }

  // 6. 从当前源读取 Hijacking_DNS，动态展开；不在脚本内复制网段列表。
  const hijacking = providers.Hijacking_DNS;
  const hasHijackingRule = config.rules.some(rule =>
    /^RULE-SET\s*,\s*Hijacking_DNS\s*,/.test(rule.trim())
  );
  let cidrRules = [];
  if (hijacking && hasHijackingRule) {
    let payload = hijacking.payload;
    if (!Array.isArray(payload)) {
      if (!hijacking.url) throw new Error('Hijacking_DNS 缺少可读取的 URL 或 payload。');
      const raw = await ProxyUtils.download(hijacking.url);
      payload = hijacking.format === 'text'
        ? raw.split(/\r?\n/).map(s => s.trim()).filter(s => s && !s.startsWith('#'))
        : ProxyUtils.yaml.safeLoad(raw)?.payload;
    }
    if (!Array.isArray(payload) || payload.length === 0) {
      throw new Error('Hijacking_DNS 未返回有效规则；停止生成，避免丢失规则。');
    }
    cidrRules = payload.map(entry => {
      const cidr = String(entry).trim().replace(/^IP-CIDR6?\s*,\s*/, '');
      const match = /^([0-9a-f:.]+)\/(\d+)$/i.exec(cidr);
      const v6 = cidr.includes(':');
      if (!match || Number(match[2]) > (v6 ? 128 : 32)) {
        throw new Error('Hijacking_DNS 存在非 CIDR 条目：' + entry);
      }
      return (v6 ? 'IP-CIDR6,' : 'IP-CIDR,') + cidr;
    });
  }
  if (hasHijackingRule && !hijacking) throw new Error('缺少 Hijacking_DNS 规则源。');
  delete providers.Hijacking_DNS;

  // 原地替换对应规则，继承其目标策略及 no-resolve 等参数，其他规则保持原顺序。
  config.rules = config.rules.flatMap(rule => {
    const renamed = renameRule(rule);
    const parts = renamed.split(',').map(s => s.trim());
    if (parts[0] !== 'RULE-SET') return [renamed];
    const tail = parts.slice(2).join(',');
    if (parts[1] === 'Application_CN') return [];
    if (parts[1] === 'Hijacking_DNS') return cidrRules.map(cidr => `${cidr},${tail}`);
    if (parts[1] === 'Privacy' && splitPrivacy) {
      return [`RULE-SET,Privacy_Domain,${tail}`, renamed];
    }
    if (parts[1] === 'ChinaIP' && replaceChina) {
      return [renamed, `IP-ASN,132203,${tail}`];
    }
    return [renamed];
  });
  // 7. QUIC 由主配置统一管理：现有分流优先，最后在兜底前拦截。
  // 清除本项目旧版前置/带 CN 条件的规则，避免重复或抢先拦截国内直连。
  config.rules = config.rules.filter(rule => !STASH_PREVIOUS_QUIC_KEYS.has(stashQuicKey(rule)));
  const fallback = config.rules.findIndex(rule => /^(MATCH|FINAL)\s*,/.test(rule.trim()));
  config.rules.splice(fallback < 0 ? config.rules.length : fallback, 0, ...STASH_QUIC_RULES);
  return config;
}

// 按应用选择开屏与营销弹窗规则
function stashSplashPopup() {
  const http = {mitm: [], 'url-rewrite': [], 'body-rewrite': [], mock: [], script: []};
  const providers = {};
  for (const [name, app] of Object.entries(STASH_SPLASH_APPS)) {
    if (STASH_OPTIONS.disabledApps.has(name)) continue;
    for (const [field, rows] of Object.entries(app.http)) http[field].push(...rows);
    Object.assign(providers, app['script-providers']);
  }
  http.mitm = [...new Set(http.mitm)].sort();
  return {http, 'script-providers': providers};
}

// 合并与校验。远程数据和本地规则共用去重、冲突处理和 MITM 排序。
function stashPluginObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function stashPluginKey(value) {
  if (Array.isArray(value)) return '[' + value.map(stashPluginKey).join(',') + ']';
  if (stashPluginObject(value)) {
    return '{' + Object.keys(value).sort().map(key => JSON.stringify(key) + ':' + stashPluginKey(value[key])).join(',') + '}';
  }
  return JSON.stringify(typeof value === 'string' ? value.trim() : value);
}

function stashPluginMergeRows(first = [], second = [], key = stashPluginKey) {
  if (!Array.isArray(first) || !Array.isArray(second)) throw new Error('功能增强合并失败：规则字段必须是数组。');
  const seen = new Set();
  return [...first, ...second].filter(row => {
    const id = key(row);
    if (seen.has(id)) return false;
    seen.add(id);
    return true;
  });
}

async function stashMergePlugins(config) {
  if (!stashPluginObject(config) || !Array.isArray(config.rules) || !Array.isArray(config['proxy-groups'])) {
    throw new Error('请先生成完整的 Stash 配置，再执行功能增强文件脚本。');
  }
  if (config.http !== undefined && !stashPluginObject(config.http)) throw new Error('原配置的 http 字段格式不正确。');
  if (config['script-providers'] !== undefined && !stashPluginObject(config['script-providers'])) {
    throw new Error('原配置的 script-providers 字段格式不正确。');
  }

  const patch = await stashLoadRemotePatch();
  const withSplash = stashPluginApplyPatch(config, stashSplashPopup());
  return stashPluginApplyPatch(withSplash, patch);
}

async function stashLoadRemotePatch() {
  let patch;
  try {
    patch = ProxyUtils.yaml.safeLoad(await ProxyUtils.download(STASH_PLUGIN_URL));
  } catch (error) {
    throw new Error('无法读取功能增强覆写，请确认仓库文件已发布且 Sub-Store 可以访问 GitHub。');
  }
  // 同一下载地址下可能还缓存着旧广告合集，禁止重新合并旧版。
  if (stashPluginObject(patch) && patch.name !== 'Stash 功能增强') {
    throw new Error('覆写版本不匹配，请刷新 Sub-Store 中的覆写缓存后重试。');
  }
  if (!stashPluginObject(patch) || !Array.isArray(patch.rules) || patch.rules.length === 0 || !stashPluginObject(patch.http)) {
    throw new Error('下载内容不是有效的功能增强覆写，已停止生成。');
  }
  for (const [field, rows] of Object.entries(patch.http)) {
    if (!STASH_REMOTE_HTTP_FIELDS.includes(field) || !Array.isArray(rows)) {
      throw new Error('功能增强覆写包含不支持的 HTTP 字段：' + field);
    }
    const objectRows = field === 'script';
    if (rows.some(row => objectRows ? !stashPluginObject(row) : typeof row !== 'string')) {
      throw new Error('功能增强覆写的 HTTP 规则格式不正确：' + field);
    }
  }
  if (patch.rules.some(rule => typeof rule !== 'string' || /^(MATCH|FINAL)\s*,/.test(rule.trim()))) {
    throw new Error('功能增强覆写包含无效分流规则或兜底规则，已停止生成。');
  }
  if (patch['script-providers'] !== undefined && !stashPluginObject(patch['script-providers'])) {
    throw new Error('功能增强覆写的脚本提供者格式不正确。');
  }

  // 只有本文件内嵌的脚本允许使用 payload。远程覆写仍须提供 HTTPS 地址。
  for (const [name, provider] of Object.entries(patch['script-providers'] || {})) {
    if (!stashPluginObject(provider) || typeof provider.url !== 'string' || !provider.url.startsWith('https://')
        || Object.hasOwn(provider, 'payload')) {
      throw new Error('功能增强脚本缺少有效的远程地址：' + name);
    }
  }
  return patch;
}

function stashPluginApplyPatch(config, patch) {
  // 同名冲突时添加后缀，保护用户原有脚本。
  const existingProviders = config['script-providers'] || {};
  const incomingProviders = Object.create(null);
  const providerNames = new Map();
  const reservedNames = new Set(Object.keys(patch['script-providers'] || {}));
  for (const [name, provider] of Object.entries(patch['script-providers'] || {})) {
    const label = name;
    let resolved = label, suffix = 1;
    while ((Object.hasOwn(existingProviders, resolved) && stashPluginKey(existingProviders[resolved]) !== stashPluginKey(provider))
      || Object.hasOwn(incomingProviders, resolved) || (resolved !== label && reservedNames.has(resolved))) {
      resolved = label + (suffix === 1 ? '（功能增强）' : '（功能增强 ' + suffix + '）');
      suffix++;
    }
    incomingProviders[resolved] = provider;
    providerNames.set(name, resolved);
  }
  const incomingScripts = (patch.http.script || []).map(entry => {
    if (typeof entry.name !== 'string' || typeof entry.match !== 'string' || !['request', 'response'].includes(entry.type)) {
      throw new Error('功能增强脚本触发规则格式不正确。');
    }
    const name = providerNames.get(entry.name);
    if (!name) throw new Error('功能增强脚本引用缺失：' + entry.name);
    return {...entry, name};
  });

  // 插件规则在前，保留主配置中 QUIC 的顺序。
  const incomingRules = (patch.rules || []).filter(rule => !STASH_PREVIOUS_QUIC_KEYS.has(stashQuicKey(rule)));
  const result = {...config, rules: stashPluginMergeRows(incomingRules, config.rules)};
  const http = {...(config.http || {})};
  for (const [field, rows] of Object.entries(patch.http)) {
    if (!rows.length) continue;
    const incoming = field === 'script' ? incomingScripts : rows;
    const identity = field === 'script'
      ? row => stashPluginKey([row.name, row.type, row.match])
      : stashPluginKey;
    http[field] = stashPluginMergeRows(incoming, http[field] || [], identity);
    if (field === 'mitm') {
      if (http.mitm.some(host => typeof host !== 'string')) throw new Error('MITM 主机名必须是字符串。');
      // 两边的排除项都必须排在正向解密主机之前。
      http.mitm = [...http.mitm.filter(host => host.startsWith('-')), ...http.mitm.filter(host => !host.startsWith('-'))];
    }
  }
  result.http = http;
  result['script-providers'] = {...(config['script-providers'] || {}), ...incomingProviders};
  // name、desc、date 等覆写元数据不写入主配置；证书和其他设置沿用原配置。
  return result;
}

// BEGIN generated splash apps
// 仅供个人使用。按应用分组生成，修改 stash/splash/build.py 后运行同目录 sync_substore.py。
// 参考 https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin 及各组标注的上游。
const STASH_SPLASH_APPS = {
  // 奶思（fmz200） · https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L7774
  "中国电信": {
    http: {
      mitm: ["zt-app.go189.cn"],
      "url-rewrite": [
        // 启动动画
        String.raw`^https?://zt-app\.go189\.cn/zt-app/welcome/[^?#]*Animation(?:\.(?:gif|png|jpg|webp|json|mp4))?/?(?:\?.*)?$ - reject-200`,
      ],
    },
  },
  // 奶思（fmz200） · https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L4325
  "交管12123": {
    http: {
      mitm: ["gab.122.gov.cn"],
      "url-rewrite": [
        // 启动广告
        String.raw`^https?://gab\.122\.gov\.cn/eapp/m/sysquery/adver/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // RuCu6, Maasea · https://hub.kelee.one/plugins/JD_remove_ads.lpx
  "京东": {
    http: {
      mitm: ["api.m.jd.com"],
      "body-rewrite": [
        // 启动图片
        String.raw`^https://api\.m\.jd\.com/client\.action\?(?:[^&]+&)*functionId=start(?:&.*)?$ response-jq if type == "object" then . as $orig | (try (if (.images? | type) == "array" then .images = [] | if has("showTimesDaily") then .showTimesDaily = 0 else . end else . end) catch $orig) // $orig else . end`,
        // 个人页营销弹窗
        String.raw`^https://api\.m\.jd\.com/client\.action\?(?:[^&]+&)*functionId=personinfoBusiness(?:&.*)?$ response-jq if type == "object" then . as $orig | (try (def promo: type == "object" and (.title | type) == "string" and (.title | test("限时促销|立即领券|领红包|限时特惠|新人专享")) and (tostring | test("支付|验证|安全|登录|退款|订单|授权|隐私|协议|风险") | not); def clean: if type == "array" then map(if .mId == "basefloorinfo" and (.data | type) == "object" then .data |= (if (.commonPopup | promo) then del(.commonPopup) else . end | if (.commonPopup_dynamic | promo) then del(.commonPopup_dynamic) else . end | if (.commonWindows | type) == "array" then .commonWindows |= map(select(promo | not)) else . end) else . end) else . end; if has("floors") then .floors |= clean else . end | if (.others | type) == "object" and (.others | has("floors")) then .others.floors |= clean else . end) catch $orig) // $orig else . end`,
      ],
    },
  },
  // 可莉🅥 · https://hub.kelee.one/plugins/HantingHotels_remove_ads.lpx
  "华住会": {
    http: {
      mitm: ["appapi.huazhu.com", "hweb-manager.huazhu.com"],
      "url-rewrite": [
        // 开屏
        String.raw`^https://appapi\.huazhu\.com(?::\d+)?/client/app/getAppStartPage/?(?:\?.*)?$ - reject-dict`,
        // 首页活动弹窗
        String.raw`^https://hweb-manager\.huazhu\.com/notice/getAppPopupNotifyAlert/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // zirawell, 可莉🅥, wish · https://hub.kelee.one/plugins/DingdongMaicai_remove_ads.lpx
  "叮咚买菜": {
    http: {
      mitm: ["cms.api.ddxq.mobi", "maicai.api.ddxq.mobi"],
      "url-rewrite": [
        // 开屏
        String.raw`^https://maicai\.api\.ddxq\.mobi/advert/startUpScreen/?(?:\?.*)?$ - reject-dict`,
        // 首页广告弹窗
        String.raw`^https://maicai\.api\.ddxq\.mobi/homeApi/getHomeAdPop/?(?:\?.*)?$ - reject-dict`,
        // 会员推广弹窗
        String.raw`^https://maicai\.api\.ddxq\.mobi/vip/getVipAd/?(?:\?.*)?$ - reject-dict`,
        // 优惠券弹窗
        String.raw`^https://maicai\.api\.ddxq\.mobi/homeApi/marketingNotice/?(?:\?.*)?$ - reject-dict`,
        // 霸屏预加载弹窗
        String.raw`^https://cms\.api\.ddxq\.mobi/cms-service/client/page/v1/getPageInfo\?cmsTag=preload&is_nav_hide=true&is_show_status_bar=false&(?:themeColor=[^&]*&)?uuid=[A-Za-z0-9_-]{16}&hideCmsHeader=true&+(?:themeColor=[^&]*&)?alpha=0&animated=false$ - reject-200`,
        // 我的页弹窗
        String.raw`^https://maicai\.api\.ddxq\.mobi/homeApi/queryMyPagePopup/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // kokoryh · https://hub.kelee.one/plugins/Bilibili_remove_ads.lpx
  "哔哩哔哩": {
    http: {
      mitm: ["app.bilibili.com"],
      "body-rewrite": [
        // 开屏展示与活动素材
        String.raw`^https?://app\.bilibili\.com(?::443)?/x/v2/splash/(?:brand/list|show|event/list2)/?(?:\?.*)?$ response-jq if type == "object" then . as $orig | (try (if (.data? | type) == "object" then .data |= (del(.preload) | with_entries(if (.key == "show" or .key == "list" or .key == "event_list" or .key == "keep_ids") then .value = [] elif .key == "max_time" then .value = 0 else . end)) else . end) catch $orig) // $orig else . end`,
      ],
      "mock": [
        // 开屏列表 · 本地空响应
        {
          "match": String.raw`^https?://app\.bilibili\.com(?::443)?/x/v2/splash/list/?(?:\?.*)?$`,
          "status-code": 200,
          "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
          "text": String.raw`{"code":0,"message":"OK","ttl":1,"data":{"max_time":0,"min_interval":31536000,"pull_interval":31536000,"keep_ids":[],"show":[],"list":[{}],"splash_request_id":""}}`,
        },
      ],
    },
  },
  // 奶思（fmz200） · https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L4822
  "大众点评": {
    http: {
      mitm: ["mapi.dianping.com"],
      "url-rewrite": [
        // 开屏配置
        String.raw`^https?://mapi\.dianping\.com/mapi/operating/loadsplashconfig/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // 可莉🅥 · https://hub.kelee.one/plugins/Damai_remove_ads.lpx
  "大麦": {
    http: {
      mitm: ["acs.m.taobao.com"],
      "url-rewrite": [
        // 开屏
        String.raw`^https://acs\.m\.taobao\.com/gw/mtop\.damai\.wireless\.home\.welcome(?:/[\d.]+)?/?(?:\?.*)?$ - reject-dict`,
        // 营销弹窗
        String.raw`^https://acs\.m\.taobao\.com/gw/mtop\.damai\.mec\.popup\.get(?:/[\d.]+)?/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // RuCu6, fmz200 · https://hub.kelee.one/plugins/RedPaper_remove_ads.lpx
  "小红书": {
    http: {
      mitm: ["edith.rnote.com", "edith.xiaohongshu.com", "www.rnote.com", "www.xiaohongshu.com"],
      "url-rewrite": [
        // 惊喜盒子弹窗
        String.raw`^https://edith\.xiaohongshu\.com/api/sns/v1/surprisebox/get_style/?(?:\?.*)?$ - reject-dict`,
        // 营销弹窗触发
        String.raw`^https?://www\.xiaohongshu\.com/api/marketing/box/trigger/?(?:\?.*)?$ - reject-dict`,
        // 惊喜盒子弹窗
        String.raw`^https://edith\.rnote\.com/api/sns/v1/surprisebox/get_style/?(?:\?.*)?$ - reject-dict`,
        // 营销弹窗触发
        String.raw`^https?://www\.rnote\.com/api/marketing/box/trigger/?(?:\?.*)?$ - reject-dict`,
      ],
      "body-rewrite": [
        // 开屏配置
        String.raw`^https?://edith\.xiaohongshu\.com/api/sns/v\d+/system_service/config/?(?:\?.*)?$ response-jq if type == "object" then . as $orig | (try (if (.data? | type) == "object" then del(.data.splash) else . end) catch $orig) // $orig else . end`,
        // 开屏广告组
        String.raw`^https?://edith\.xiaohongshu\.com/api/sns/v\d+/system_service/splash_config/?(?:\?.*)?$ response-jq if type == "object" then . as $orig | (try (if (.data.ads_groups? | type) == "array" then .data.ads_groups = [] else . end) catch $orig) // $orig else . end`,
        // 开屏配置
        String.raw`^https?://edith\.rnote\.com/api/sns/v\d+/system_service/config/?(?:\?.*)?$ response-jq if type == "object" then . as $orig | (try (if (.data? | type) == "object" then del(.data.splash) else . end) catch $orig) // $orig else . end`,
        // 开屏广告组
        String.raw`^https?://edith\.rnote\.com/api/sns/v\d+/system_service/splash_config/?(?:\?.*)?$ response-jq if type == "object" then . as $orig | (try (if (.data.ads_groups? | type) == "array" then .data.ads_groups = [] else . end) catch $orig) // $orig else . end`,
      ],
    },
  },
  // 可莉🅥 · https://hub.kelee.one/plugins/XiaoHeiHe_remove_ads.lpx
  "小黑盒": {
    http: {
      mitm: ["api.xiaoheihe.cn"],
      "url-rewrite": [
        // 开屏
        String.raw`^https://api\.xiaoheihe\.cn/account/get_ads_info_v2/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // Mr.Tlyer · https://github.com/MrTlyer/js/blob/main/bsgj.conf
  "巴士管家": {
    http: {
      mitm: ["mobileapi.chebada.com"],
      "body-rewrite": [
        // 开屏素材
        String.raw`^https://mobileapi\.chebada\.com(?::443)?/publicv2/api/v001/infodeliver/getmerchantad/?(?:\?.*)?$ response-replace-regex ^\S{780}\S{780}$ {}`,
      ],
    },
  },
  // 可莉🅥 · https://hub.kelee.one/plugins/WexinMiniPrograms_Remove_ads.lpx
  "微信小程序": {
    http: {
      mitm: ["app.95504.net", "minipro.95504.net", "ne.gdsz.sinopec.com"],
      "url-rewrite": [
        // 中油好客开屏
        String.raw`^https://app\.95504\.net/app/json/page_ad/initPageAd/?(?:\?.*)?$ - reject-dict`,
        // 中油好客广告弹窗
        String.raw`^https://minipro\.95504\.net/app/json/ad/getPopAdData/?(?:\?.*)?$ - reject-dict`,
        // 易捷加油红包弹窗
        String.raw`^https://ne\.gdsz\.sinopec\.com/gateway/api/omp/mt/appAdvertising/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // RuCu6, zmqcherish · https://hub.kelee.one/plugins/Weibo_remove_ads.lpx
  "微博": {
    http: {
      mitm: ["bootpreload.uve.weibo.com", "bootrealtime.uve.weibo.com", "wbapp.uve.weibo.com"],
      "url-rewrite": [
        // 实时开屏
        String.raw`^https?://bootrealtime\.uve\.weibo\.com/v\d/ad/realtime/?(?:\?.*)?$ - reject-dict`,
      ],
      "body-rewrite": [
        // 开屏预加载
        String.raw`^https?://bootpreload\.uve\.weibo\.com/v\d/ad/preload/?(?:\?.*)?$ response-jq if type == "object" then . as $orig | (try (if (.ads? | type) == "array" then .ads = [] else . end) catch $orig) // $orig else . end`,
        // 开屏缓存
        String.raw`^https://wbapp\.uve\.weibo\.com/(?:preload/get_ad|wbapplua/wbpullad\.lua)/?(?:\?.*)?$ response-jq if type == "object" then . as $orig | (try (if (.cached_ad.ads? | type) == "array" then .cached_ad.ads = [] else . end) catch $orig) // $orig else . end`,
      ],
    },
  },
  // 奶思（fmz200） · https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L4960
  "懂球帝": {
    http: {
      mitm: ["ap.dongdianqiu.com"],
      "url-rewrite": [
        // 开屏
        String.raw`^https?://ap\.dongdianqiu\.com/plat/v4/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // 奶思（fmz200） · https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L7698
  "招商银行": {
    http: {
      mitm: ["webappcfg.paas.cmbchina.com"],
      "url-rewrite": [
        // 开屏配置
        String.raw`^https://webappcfg\.paas\.cmbchina\.com/v\d/func/getmarketconfig/?(?:\?.*)?$ - reject-200`,
      ],
    },
  },
  // ZenmoFeiShi, 可莉🅥 · https://hub.kelee.one/plugins/PinDuoDuo_remove_ads.lpx
  "拼多多": {
    http: {
      mitm: ["api.pinduoduo.com", "api.yangkeduo.com"],
      "url-rewrite": [
        // 开屏
        String.raw`^https://api\.pinduoduo\.com/api/cappuccino/splash/?(?:\?.*)?$ - reject-dict`,
        // 开屏
        String.raw`^https://api\.yangkeduo\.com/api/cappuccino/splash/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // 奶思（fmz200） · https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L7341
  "携程旅行": {
    http: {
      mitm: ["m.ctrip.com", "ma-adx.ctrip.com"],
      "url-rewrite": [
        // 开屏广告
        String.raw`^https?://ma-adx\.ctrip\.com(?::(?:80|443))?/_ma\.gif/?(?:\?.*)?$ - reject-200`,
      ],
      "body-rewrite": [
        // 只移除带开屏标记的素材
        String.raw`^https?://m\.ctrip\.com(?::(?:80|443))?/restapi/soa2/(?:13916/(?:(?:sc)?json/)?tripAds|[0-9]+/json/getAdsList)/?(?:\?.*)?$ response-jq if type == "object" then . as $orig | (try (def splash: try (.creativeMaterial.splashExtra | if type == "string" then fromjson else . end | type == "object") catch false; def clean: if type == "object" and (.seats | type) == "array" then .seats |= map(if type == "object" and (.ads | type) == "array" then .ads |= map(select(splash | not)) else . end) else . end; clean | if (.data | type) == "object" then .data |= clean else . end) catch $orig) // $orig else . end`,
      ],
    },
  },
  // RuCu6 · https://hub.kelee.one/plugins/Taobao_remove_ads.lpx
  "淘宝": {
    http: {
      mitm: ["acs.m.taobao.com", "guide-acs.m.taobao.com", "poplayer.template.alibaba.com"],
      "url-rewrite": [
        // 开屏广告位
        String.raw`^https://acs\.m\.taobao\.com/gw/mtop\.etao\.noah\.query/[\d.]+/\?[^#]*?\btao_splash\b[^#]*$ - reject-dict`,
      ],
      "body-rewrite": [
        // 开屏容器
        String.raw`^https://guide-acs\.m\.taobao\.com/gw/mtop\.taobao\.wireless\.home\.splash\.awesome\.get(?:/[\d.]+)?/?(?:\?.*)?$ response-jq if type == "object" then . as $orig | (try (if (.data.containers.splash_home_base.base.sections? | type) == "array" then .data.containers.splash_home_base.base.sections |= map(if type != "object" then . elif (.bizData | type) != "object" then . elif (.bizData["taobao-splash"] | type) != "object" then . elif (.bizData["taobao-splash"].data | type) == "array" then .bizData["taobao-splash"].data = [] else . end) else . end) catch $orig) // $orig else . end`,
        // 带开屏标记的活动模板
        String.raw`^https://poplayer\.template\.alibaba\.com/\w+\.json/?(?:\?.*)?$ response-jq if type == "object" then . as $orig | (try (if .enable == true and ([.res.images, .res.videos, .mainRes.images] | any(.[] | arrays | .[] | strings; test("(^|[/_.-])(tao_splash|splash|openscreen)([/_.-]|$)"; "i"))) then .enable = false else . end) catch $orig) // $orig else . end`,
      ],
    },
  },
  // 可莉🅥 · https://hub.kelee.one/plugins/DiDi_remove_ads.lpx
  "滴滴": {
    http: {
      mitm: ["daijia.kuaidadi.com"],
      "url-rewrite": [
        // 代驾营销弹窗
        String.raw`^https://daijia\.kuaidadi\.com(?::443)?/gateway\?api=lj\.cos\.p\.popup(?:&.*)?$ - reject-dict`,
      ],
    },
  },
  // 奶思（fmz200） · https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L4444
  "爱思全能版": {
    http: {
      mitm: ["list-app-m.i4.cn"],
      "url-rewrite": [
        // 首屏广告
        String.raw`^https?://list-app-m\.i4\.cn/getopfstadinfo\.xhtml/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // 可莉🅥 · https://hub.kelee.one/plugins/MrHema_remove_ads.lpx
  "盒马": {
    http: {
      mitm: ["wdk-unity.alibabausercontent.com"],
      "script": [
        // 开屏视频过滤
        {
          "name": "盒马 · 开屏视频过滤",
          "type": "request",
          "require-body": false,
          "timeout": 3,
          "engine": "jsc",
          "match": String.raw`^https://wdk-unity\.alibabausercontent\.com/frontend/common/[0-9]{8}/[0-9a-fA-F]{32}\.mp4(?:\?.*)?$`,
        },
      ],
    },
    "script-providers": {
      "盒马 · 开屏视频过滤": {payload: String.raw`const headers = $request.headers || {};
function header(name) {
  const key = Object.keys(headers).find(k => k.toLowerCase() === name);
  return key ? String(headers[key]).trim() : "";
}
const block = $request.method === "GET" &&
  /^Hema4iPhone\//i.test(header("user-agent")) &&
  /^bytes=0-$/i.test(header("range"));
$done(block ? {response: {status: 404, body: ""}} : {});
`},
    },
  },
  // 可莉🅥 · https://hub.kelee.one/plugins/Zhihu_remove_ads.lpx
  "知乎": {
    http: {
      mitm: ["api.zhihu.com"],
      "url-rewrite": [
        // 开屏
        String.raw`^https?://api\.zhihu\.com(?::(?:80|443))?/commercial_api/(?:launch_v2|real_time_launch_v2)/?(?:\?.*)?$ - reject-dict`,
        // 会员营销弹窗
        String.raw`^https://api\.zhihu\.com/market/popovers_v2/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // 奶思（fmz200） · https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L6842
  "网上国网": {
    http: {
      mitm: ["csc-service.sgcc.com.cn", "osg-service.sgcc.com.cn"],
      "url-rewrite": [
        // 启动页
        String.raw`^https?://csc-service\.sgcc\.com\.cn(?::\d+)?/emss-pfa-appset-front/bootpageoutter/[^?#]*(?:\?.*)?$ - reject-dict`,
        // 启动页
        String.raw`^https?://osg-service\.sgcc\.com\.cn(?::\d+)?/emss-pfa-appset-front/bootpageoutter/[^?#]*(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // 奶思（fmz200） · https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L5903
  "美团": {
    http: {
      mitm: ["wmapi.meituan.com"],
      "url-rewrite": [
        // 开屏与启动图
        String.raw`^https?://wmapi\.meituan\.com/api/v7/(?:openscreen|startpicture)/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // 奶思（fmz200） · https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin#L5580
  "肯德基": {
    http: {
      mitm: ["res.kfc.com.cn"],
      "url-rewrite": [
        // 旧版开屏配置
        String.raw`^https?://res\.kfc\.com\.cn/CRM/kfcad/apphome5/apphome(?:\.json)?/?(?:\?.*)?$ - reject-200`,
        // 开屏配置
        String.raw`^https?://res\.kfc\.com\.cn/CRM/kfcad/apphome6/\w+\.json/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // 佚名 · https://hub.kelee.one/plugins/Umetrip_remove_ads.lpx
  "航旅纵横": {
    http: {
      mitm: ["discardrp.umetrip.com", "home.umetrip.com", "sns.umetrip.com", "startup.umetrip.com"],
      "script": [
        // 开屏广告过滤
        {
          "name": "航旅纵横 · 开屏广告过滤",
          "type": "response",
          "require-body": true,
          "timeout": 3,
          "engine": "jsc",
          "max-size": 262144,
          "binary-mode": true,
          "match": String.raw`^https?://sns\.umetrip\.com(?::(?:80|443))?/gateway/api/umetrip/native/?(?:\?.*)?$`,
        },
        // 开屏广告过滤
        {
          "name": "航旅纵横 · 开屏广告过滤",
          "type": "response",
          "require-body": true,
          "timeout": 3,
          "engine": "jsc",
          "max-size": 262144,
          "binary-mode": true,
          "match": String.raw`^https?://startup\.umetrip\.com(?::(?:80|443))?/gateway/api/umetrip/native/?(?:\?.*)?$`,
        },
        // 开屏广告过滤
        {
          "name": "航旅纵横 · 开屏广告过滤",
          "type": "response",
          "require-body": true,
          "timeout": 3,
          "engine": "jsc",
          "max-size": 262144,
          "binary-mode": true,
          "match": String.raw`^https?://discardrp\.umetrip\.com(?::(?:80|443))?/gateway/api/umetrip/native/?(?:\?.*)?$`,
        },
        // 开屏广告过滤
        {
          "name": "航旅纵横 · 开屏广告过滤",
          "type": "response",
          "require-body": true,
          "timeout": 3,
          "engine": "jsc",
          "max-size": 262144,
          "binary-mode": true,
          "match": String.raw`^https?://home\.umetrip\.com(?::(?:80|443))?/gateway/api/umetrip/native/?(?:\?.*)?$`,
        },
      ],
    },
    "script-providers": {
      "航旅纵横 · 开屏广告过滤": {payload: String.raw`// 根据本地历史抓包定位开屏业务。保留原始响应头、业务状态和其他字段。
function filterSplash() {
  const h = $request.headers || {};
  const keys = Object.keys(h).filter(k => k.toLowerCase() === "rpid");
  const business = "1000019";
  // 首页网关也有普通全屏卡片，必须具备明确的开屏广告标记。
  const host = /^https?:\/\/(sns|startup|discardrp|home)\.umetrip\.com[:/]/i.exec($request.url || "");
  const gateway = host ? host[1].toLowerCase() : "unknown";
  const home = gateway === "home";
  if ($request.method !== "POST" || Number($response.status) !== 200 ||
      keys.length > 1 || (keys.length && String(h[keys[0]]).trim() !== business)) return {};
  const src = $response.body;
  if (!src || typeof src.subarray !== "function") return {};
  // LocalUmetripSplashV2：原抓包限定 sns 和请求头 rpid，不向其他网关放宽条件。
  const capturedRequest = keys.length === 1 && /^https:\/\/sns\.umetrip\.com(?::443)?\//i.test($request.url || "");
  let envelopeId;
  let removedSlots = 0, removedCards = 0;
  let mixedSlots = 0, unconfirmedSlots = 0;
  const splashName = "\xe5\xbc\x80\xe5\xb1\x8f\xe9\xa1\xb5"; // UTF-8「开屏页」
  function markers(bytes) {
    // 按原始 UTF-8 字节匹配，也兼容 JSON 转义的路径和「开屏页」。
    let text = "";
    for (let i = 0; i < bytes.length; i += 4096)
      text += String.fromCharCode.apply(null, bytes.subarray(i, i + 4096));
    text = text.replace(/\\\//g, "/");
    // 全屏标记可能位于卡片内嵌的字符串里。显式 false、0 或相互矛盾的值仍放行。
    if (capturedRequest) text = text.replace(/\\+"/g, '"');
    const flagPattern = capturedRequest
      ? /\bisFullScreen\b"?\s*[:=]\s*(?:"[^"]*"|\w+)/g
      : /"isFullScreen"\s*:\s*(?:"[^"]*"|\w+)/g;
    const flags = text.match(flagPattern) || [];
    const blocked = flags.some(f => !/[:=]\s*(?:true|1|"true"|"1")$/.test(f));
    const hasFlag = flags.length > 0 || (capturedRequest && /\bisFullScreen\b/.test(text));
    const fullCard = hasFlag && text.includes('"contentCardList"') && text.includes('"lottieAndVideo"');
    const asset = /\/fs\/advert\/polite(?:[^a-zA-Z0-9_-]|$)/.test(text);
    const label = text.includes(splashName) || /\\u5f00\\u5c4f\\u9875/i.test(text);
    const namedSplash = !blocked && label && /ADVERT|advert_/.test(text);
    const launch = namedSplash && asset;
    // 仅供下方明确标为「开屏页」的多素材广告位使用，单卡仍按全屏标志判断。
    const advert = asset && text.includes("advert_");
    return {asset, advert, namedSplash, launch, removeCard: launch || (!home && !blocked && fullCard)};
  }
  function newSlot() {
    return {count: 0, removed: 0, asset: false, hasMetadata: false,
      groups: 0, configs: 0, adverts: 0, title: undefined, type: undefined};
  }
  function inspectSlot(slot, level, id, start, end) {
    // 只取精确字段，不把卡片文本中的「开屏页」或 ADVERT 当成整个广告位的类型。
    if (level === 2 && id === 3) slot.groups++;
    if (level === 3 && id === 5) slot.configs++;
    const key = level === 3 && id === 4 ? "title" : level === 4 && id === 37 ? "type" : null;
    if (key) {
      slot[key] = slot[key] === undefined && end - start <= 32
        ? String.fromCharCode.apply(null, src.subarray(start, end)) : null;
    }
  }
  function removeSlot(slot, original) {
    // sns 的 7.1.3.4 标明开屏，7.1.3.5.37 标明广告。多张素材中只有第一张可能带全屏标志。
    // 确认每张均为广告后，连同 7.1.9 的备用图一起移除，避免遗留第二、第三张素材。
    if (gateway === "sns" && slot.groups === 1 && slot.configs === 1 &&
        slot.title === splashName && slot.type === "ADVERT" &&
        slot.count > 1 && slot.adverts === slot.count) return true;
    // 在原始 7.1 内判断，避免删除卡片时一并丢掉唯一的开屏素材地址。
    if (slot.removed > 0) {
      if (slot.removed !== slot.count) return false;
      // 全部卡片均已确认是开屏。只清除纯空壳或有开屏名称及广告标记的配置。
      return !slot.hasMetadata || markers(original).namedSplash;
    }
    // 仅一张素材卡时，开屏名称、类型和素材地址可能分散在同一广告位内。
    return (slot.count === 0 || (slot.count === 1 && slot.asset)) && markers(original).launch;
  }
  // Protobuf 包装层 → 业务数据 → 广告位 → 展示配置 → 素材卡片。
  const path = [7, 1, 3, 5, 8];
  function rewrite(start, end, level, slot) {
    let pos = start, copied = start;
    const out = [];
    function read() {
      let n = 0, base = 1;
      for (let i = 0; i < 10 && pos < end; i++) {
        const b = src[pos++];
        n += (b & 127) * base;
        if (b < 128) return n;
        base *= 128;
      }
      throw Error("invalid varint");
    }
    function copy(until) {
      while (copied < until) out.push(src[copied++]);
    }
    while (pos < end) {
      const from = pos, tag = read(), tagEnd = pos;
      const wire = tag % 8, id = Math.floor(tag / 8);
      if (!id || tag > 0xffffffff) throw Error("invalid tag");
      // 广告位内只要含有已知卡片路径以外的字段，就不能按空壳清除。
      if (slot && (id !== path[level] || wire !== 2)) slot.hasMetadata = true;
      if (wire === 0) read();
      else if (wire === 1) pos += 8;
      else if (wire === 5) pos += 4;
      else if (wire === 2) {
        const size = read(), limit = pos + size;
        if (limit > end) throw Error("truncated field");
        if (slot) inspectSlot(slot, level, id, pos, limit);
        // 抓包版以 rpid 为准，只有能确认是七位业务号的字段 5 才参与交叉检查。
        if (level === 0 && id === 5) {
          const value = size === business.length ? String.fromCharCode.apply(null, src.subarray(pos, limit)) : "";
          if (/^\d{7}$/.test(value)) {
            if (envelopeId !== undefined) throw Error("duplicate business id");
            envelopeId = value;
          } else if (!capturedRequest) return null;
        }
        if (id === path[level] && size > 0) {
          if (level === path.length - 1) {
            const card = markers(src.subarray(pos, limit));
            slot.count++;
            if (card.advert) slot.adverts++;
            slot.asset = card.asset;
            if (card.removeCard) {
              slot.removed++;
              copy(from);
              copied = limit;
            }
          } else {
            // 每个 7.1 独立判断，避免把同一响应中的不同业务合并判断。
            const current = level === 1 ? newSlot() : slot;
            const child = rewrite(pos, limit, level + 1, current);
            if (level === 1 && removeSlot(current, src.subarray(pos, limit))) {
              removedSlots++;
              copy(from);
              copied = limit;
            } else if (child !== null) {
              if (level === 1) {
                removedCards += current.removed;
                if (current.count > current.removed) mixedSlots++;
                else unconfirmedSlots++;
              }
              copy(tagEnd);
              let len = child.length;
              while (len >= 128) { out.push((len & 127) | 128); len >>>= 7; }
              out.push(len);
              for (const b of child) out.push(b);
              copied = limit;
            }
          }
        }
        pos = limit;
      } else throw Error("unknown wire type");
      if (pos > end) throw Error("truncated value");
    }
    if (copied === start) return null;
    copy(end);
    return out;
  }
  const body = rewrite(0, src.length, 0);
  if ((!keys.length || envelopeId !== undefined) && envelopeId !== business) return {};
  if (typeof console !== "undefined" && typeof console.log === "function") {
    let summary = body === null ? "未匹配开屏" :
      "移除广告位 " + removedSlots + "，单独移除卡片 " + removedCards;
    if (removedCards) summary += "，保留混合位 " + mixedSlots + "，保留未确认配置 " + unconfirmedSlots;
    console.log("航旅纵横 1000019 [" + gateway + "] " + summary);
  }
  return body === null ? {} : {body: new Uint8Array(body)};
}
let result = {};
try { result = filterSplash(); } catch (_) { /* 结构变化时保留原响应 */ }
$done(result);
`},
    },
  },
  // 可莉🅥 · https://hub.kelee.one/plugins/QtingFM_remove_ads.lpx
  "蜻蜓FM": {
    http: {
      mitm: ["adlaunch.qingting.fm", "adlaunch.qtfm.cn"],
      "url-rewrite": [
        // 独立开屏广告主机
        String.raw`^https://adlaunch\.qtfm\.cn/.*$ - reject-dict`,
        // 独立开屏广告主机
        String.raw`^https://adlaunch\.qingting\.fm/.*$ - reject-dict`,
      ],
    },
  },
  // 可莉🅥 · https://hub.kelee.one/plugins/Beike_remove_ads.lpx
  "贝壳": {
    http: {
      mitm: ["apps.api.ke.com"],
      "url-rewrite": [
        // 开屏配置
        String.raw`^https://apps\.api\.ke\.com/config/config/bootpage/?(?:\?.*)?$ - reject-dict`,
      ],
      "body-rewrite": [
        // 开屏字段
        String.raw`^https://apps\.api\.ke\.com/platform/shellapp/homepage/initData/mini/?(?:\?.*)?$ response-jq if type == "object" then . as $orig | (try (if (.data? | type) == "object" then del(.data.bootpage) else . end) catch $orig) // $orig else . end`,
      ],
    },
  },
  // 可莉🅥 · https://hub.kelee.one/plugins/ZhuanZhuan_remove_ads.lpx
  "转转": {
    http: {
      mitm: ["app.zhuanzhuan.com"],
      "url-rewrite": [
        // 开屏
        String.raw`^https://app\.zhuanzhuan\.com/zz/v2/zzlogic/getOpenScreen/?(?:\?.*)?$ - reject-dict`,
        // 首页营销弹窗
        String.raw`^https://app\.zhuanzhuan\.com/zzopen/popwindow/getallpopwin/?(?:\?.*)?$ - reject-dict`,
        // 回收营销弹窗
        String.raw`^https://app\.zhuanzhuan\.com/zzopen/zzbmlogic/queryFrontPageWindowInfo/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // RuCu6, 可莉🅥 · https://hub.kelee.one/plugins/12306_remove_ads.lpx
  "铁路12306": {
    http: {
      mitm: ["ad.12306.cn"],
      "script": [
        // 开屏广告过滤
        {
          "name": "铁路12306 · 开屏广告过滤",
          "type": "request",
          "require-body": true,
          "timeout": 3,
          "engine": "jsc",
          "max-size": 65536,
          "match": String.raw`^https?://ad\.12306\.cn(?::(?:80|443))?/ad/ser/getAdList/?(?:\?.*)?$`,
        },
      ],
    },
    "script-providers": {
      "铁路12306 · 开屏广告过滤": {payload: String.raw`// 参考 kokoryh/Script 的 0007 占位响应。G0054 等其他广告位原样放行。
let output = {};
try {
  if ($request.method === "POST" && JSON.parse($request.body).placementNo === "0007") {
    // 沿用上游的单条占位格式，h 不是可下载的广告 URL。
    const splash = {
      code: "00",
      materialsList: [{billMaterialsId: "255", creativeType: 1, filePath: "h"}],
      advertParam: {skipTime: 1}
    };
    output.response = {
      status: 200,
      headers: {"Content-Type": "application/json", "Cache-Control": "no-store"},
      body: JSON.stringify(splash)
    };
  }
} catch (_) {}
$done(output);
`},
    },
  },
  // 可莉🅥 · https://hub.kelee.one/plugins/FleaMarket_remove_ads.lpx
  "闲鱼": {
    http: {
      mitm: ["acs.m.goofish.com", "acs.m.taobao.com"],
      "url-rewrite": [
        // 开屏
        String.raw`^https://acs\.m\.goofish\.com/gw/mtop\.taobao\.idlecommerce\.splash\.ads(?:/[\d.]+)?/?(?:\?.*)?$ - reject-dict`,
        // 旧版开屏
        String.raw`^https://acs\.m\.taobao\.com/gw/mtop\.taobao\.idle\.home\.welcome(?:/[\d.]+)?/?(?:\?.*)?$ - reject-dict`,
      ],
    },
  },
  // 可莉🅥 · https://hub.kelee.one/plugins/Amap_remove_ads.lpx
  "高德地图": {
    http: {
      mitm: ["amap-aos-info-nogw.amap.com", "m5-zb.amap.com", "m5.amap.com"],
      "url-rewrite": [
        // 开屏
        String.raw`^https://m5\.amap\.com/ws/valueadded/alimama/splash_screen/?(?:\?.*)?$ - reject-dict`,
        // 实时开屏
        String.raw`^https://amap-aos-info-nogw\.amap\.com/ws/aos/alimama/splash_screen_rt/?(?:\?.*)?$ - reject-dict`,
        // 启动广告
        String.raw`^https?://m5\.amap\.com/ws/shield/dsp/app/startup/init/?(?:\?.*)?$ - reject-dict`,
      ],
      "body-rewrite": [
        // 开屏配置
        String.raw`^https://m5\.amap\.com/ws/shield/frogserver/aocs/updatable/1/?(?:\?.*)?$ response-jq if type == "object" then . as $orig | (try (if (.data? | type) == "object" then del(.data.splashscreen, .data.splashview_config) else . end) catch $orig) // $orig else . end`,
        // 打车营销弹窗
        String.raw`^https://m5-zb\.amap\.com/ws/boss/car/order/content_info/?(?:\?.*)?$ response-jq if type == "object" then . as $orig | (try (if (.data.lubanData? | type) == "object" then del(.data.lubanData.popup) else . end) catch $orig) // $orig else . end`,
      ],
    },
  },
};
// END generated splash apps
