// Sub-Store 文件处理脚本：仅供单独合并功能覆写使用。
// 生成订阅时读取天气、Google 跳转和 HTTPDNS 规则。使用一体化转换时无需重复加载。
const STASH_PLUGIN_URL = 'https://raw.githubusercontent.com/liristy/ssrules/dev/stash_plugins.stoverride';
const STASH_PLUGIN_HTTP_FIELDS = ['mitm', 'url-rewrite', 'script'];
const STASH_PLUGIN_OLD_QUIC = [
  'PROTOCOL,QUIC,REJECT,no-track',
  'AND,((NETWORK,UDP),(DST-PORT,443)),REJECT,no-track',
  'AND,((PROTOCOL,QUIC),(NOT,((GEOIP,CN)))),REJECT,no-track',
  'AND,((NETWORK,UDP),(DST-PORT,443),(NOT,((GEOIP,CN)))),REJECT,no-track',
];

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

async function main(config) {
  if (!stashPluginObject(config) || !Array.isArray(config.rules) || !Array.isArray(config['proxy-groups'])) {
    throw new Error('请先生成完整的 Stash 配置，再执行功能增强文件脚本。');
  }
  if (config.http !== undefined && !stashPluginObject(config.http)) throw new Error('原配置的 http 字段格式不正确。');
  if (config['script-providers'] !== undefined && !stashPluginObject(config['script-providers'])) {
    throw new Error('原配置的 script-providers 字段格式不正确。');
  }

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
    if (!STASH_PLUGIN_HTTP_FIELDS.includes(field) || !Array.isArray(rows)) {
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

  // 同名冲突时添加后缀，保护用户原有脚本。
  const existingProviders = config['script-providers'] || {};
  const incomingProviders = Object.create(null);
  const providerNames = new Map();
  const reservedNames = new Set(Object.keys(patch['script-providers'] || {}));
  for (const [name, provider] of Object.entries(patch['script-providers'] || {})) {
    if (!stashPluginObject(provider) || typeof provider.url !== 'string' || !provider.url.startsWith('https://')) {
      throw new Error('功能增强脚本缺少有效的远程地址：' + name);
    }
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
  const ruleKey = rule => rule.replace(/\s+/g, '').replace(/,no-track$/, '');
  const oldQuic = new Set(STASH_PLUGIN_OLD_QUIC.map(ruleKey));
  const incomingRules = patch.rules.filter(rule => !oldQuic.has(ruleKey(rule)));
  const result = {...config, rules: stashPluginMergeRows(incomingRules, config.rules)};
  const http = {...(config.http || {})};
  for (const field of STASH_PLUGIN_HTTP_FIELDS) {
    if (patch.http[field] === undefined) continue;
    const incoming = field === 'script' ? incomingScripts : patch.http[field];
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

async function operator(input) {
  if (!input || typeof input.$content !== 'string') {
    throw new Error('请在 Sub-Store 的文件处理中使用本脚本，不要放到订阅的节点操作中。');
  }
  const config = await main(ProxyUtils.yaml.safeLoad(input.$content));
  input.$content = ProxyUtils.yaml.safeDump(config);
  return input;
}
