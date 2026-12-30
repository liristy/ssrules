// Sub-Store interface simulation using the actual generated override as input.
import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';

const patch = JSON.parse(fs.readFileSync(0, 'utf8'));
const code = fs.readFileSync(new URL('../stash_override.js', import.meta.url), 'utf8');
let downloaded = JSON.stringify(patch), failDownload = false;
const context = vm.createContext({ProxyUtils: {
  yaml: {safeLoad: JSON.parse, safeDump: JSON.stringify},
  download: async url => {
    assert.equal(url, 'https://raw.githubusercontent.com/liristy/ssrules/main/stash/features.stoverride');
    if (failDownload) throw new Error('offline');
    return downloaded;
  },
}});
vm.runInContext(code, context);
// Exercise both input modes of the same entry point, independent of local preferences.
const options = vm.runInContext('STASH_OPTIONS', context);
options.convertMihomo = false;
assert.equal(vm.runInContext('[...STASH_OPTIONS.disabledApps].every(name => Object.hasOwn(STASH_SPLASH_APPS, name))', context), true);
options.disabledApps.clear();
const splash = JSON.parse(JSON.stringify(context.stashSplashPopup()));
assert.equal(vm.runInContext('Object.keys(STASH_SPLASH_APPS).length', context), 32);
assert.equal(splash.http.mitm.length, 51);
assert.equal(splash.http['url-rewrite'].length, 48);
assert.equal(splash.http['body-rewrite'].length, 16);
assert.equal(splash.http.mock.length, 1);
assert.equal(splash.http.script.length, 6);
assert.equal(Object.keys(splash['script-providers']).length, 3);
const allScripts = [...patch.http.script, ...splash.http.script];
const allProviders = {...patch['script-providers'], ...splash['script-providers']};
const providerName = Object.keys(patch['script-providers'])[0];
const customProvider = {url: 'https://custom.example/script.js', interval: 600};
const customScript = {name: providerName, type: 'request', match: '^https://custom.example/'};
const base = {
  name: 'my-config', 'log-level': 'warning',
  proxies: [{name: 'node', type: 'ss', server: 'example.com', port: 443, cipher: 'aes-128-gcm', password: 'fixture'}],
  'proxy-groups': [{name: 'Proxy', type: 'select', proxies: ['node']}],
  'rule-providers': {custom: {type: 'http', behavior: 'domain', url: 'https://custom.example/rules'}},
  dns: {nameserver: ['223.5.5.5']},
  rules: [patch.rules[0], 'DOMAIN,private.example,DIRECT', 'MATCH,Proxy'],
  http: {ca: 'fixture-certificate', 'ca-passphrase': 'fixture-password',
    mitm: ['custom.example', '-private.example', patch.http.mitm[0]],
    'url-rewrite': [patch.http['url-rewrite'][0], '^https://custom.example/ad - reject'],
    script: [customScript]},
  'script-providers': {[providerName]: customProvider},
};
const input = {$content: JSON.stringify(base), $files: ['unchanged']};
const output = await context.operator(input);
assert.equal(output, input);
assert.deepEqual(output.$files, ['unchanged']);
const merged = JSON.parse(output.$content);
for (const field of ['name', 'log-level', 'proxies', 'proxy-groups', 'rule-providers', 'dns']) {
  assert.deepEqual(merged[field], base[field], field);
}
assert.equal(merged.http.ca, base.http.ca);
assert.equal(merged.http['ca-passphrase'], base.http['ca-passphrase']);
assert.deepEqual(merged.rules.slice(0, patch.rules.length), patch.rules);
assert.equal(merged.rules.at(-1), 'MATCH,Proxy');
assert.equal(merged.rules.length, patch.rules.length + 2);
assert.deepEqual(merged.http['url-rewrite'], [...patch.http['url-rewrite'], ...splash.http['url-rewrite'], base.http['url-rewrite'][1]]);
assert.deepEqual(merged.http['body-rewrite'], splash.http['body-rewrite']);
assert.deepEqual(merged.http.mock, splash.http.mock);
assert.ok(merged.http.mitm.includes('app.bilibili.com') && merged.http.mitm.includes('ap.dongdianqiu.com'));
assert.ok(new RegExp(merged.http.mock[0].match).test('https://app.bilibili.com/x/v2/splash/list?build=1'));
assert.equal(JSON.parse(merged.http.mock[0].text).data.max_time, 0);
assert.ok(merged.http['url-rewrite'].some(row => row.includes('dongdianqiu') && row.includes('/plat/v4')));
assert.ok(merged.http.mitm.includes('-private.example'));
const firstPositive = merged.http.mitm.findIndex(host => !host.startsWith('-'));
assert.ok(merged.http.mitm.slice(firstPositive).every(host => !host.startsWith('-')));
assert.deepEqual(merged['script-providers'][providerName], customProvider);
assert.deepEqual(merged.http.script.at(-1), customScript);
for (const script of merged.http.script.slice(0, -1)) {
  const original = allScripts.find(row => row.type === script.type && row.match === script.match);
  assert.equal(script.name, original.name === providerName ? providerName + '（功能增强）' : original.name);
  assert.ok(merged['script-providers'][script.name]);
}
assert.equal(merged.desc, undefined);
assert.equal(merged.date, undefined);
const once = input.$content;
await context.operator(input);
assert.equal(input.$content, once, 'same override must not duplicate entries');
const clean = {...base, http: {}, 'script-providers': {}};
const cleanMerged = await context.stashMergePlugins(clean);
assert.deepEqual(JSON.parse(JSON.stringify(cleanMerged.http.script)), allScripts, 'readable names must survive merging');
const travelCases = [
  ['巴士管家', 'https://mobileapi.chebada.com/publicv2/api/v001/infodeliver/getmerchantad', 'body-rewrite'],
  ['铁路12306', 'http://ad.12306.cn/ad/ser/getAdList', 'request'],
  ['航旅纵横', 'https://sns.umetrip.com:443/gateway/api/umetrip/native/', 'response'],
  ['航旅纵横', 'http://home.umetrip.com/gateway/api/umetrip/native', 'response'],
  ['携程旅行', 'https://m.ctrip.com/restapi/soa2/13916/scjson/tripAds', 'body-rewrite'],
];
for (const disabled of new Set(travelCases.map(([app]) => app))) {
  options.disabledApps.add(disabled);
  const {http} = await context.stashMergePlugins(clean);
  options.disabledApps.clear();
  for (const [app, url, type] of travelCases) {
    assert.equal(http.mitm.includes(new URL(url).hostname), app !== disabled, app);
    const matches = type === 'body-rewrite'
      ? http['body-rewrite'].filter(row => new RegExp(row.split(' ')[0]).test(url))
      : http.script.filter(row => row.type === type && row.name.startsWith(app) && new RegExp(row.match).test(url));
    assert.equal(matches.length, app === disabled ? 0 : 1, url);
  }
}
const sameProvider = {...clean, 'script-providers': patch['script-providers']};
const sameMerged = await context.stashMergePlugins(sameProvider);
assert.deepEqual(JSON.parse(JSON.stringify(sameMerged['script-providers'])), allProviders, 'identical providers must reuse names');
const customMock = {match: '^https://custom.example/', text:'{}', 'status-code':200};
const customBody = '^https://custom.example/items response-jq .';
const travelScript = '航旅纵横 · 开屏广告过滤';
const localConflict = {...clean, http: {mock:[customMock], 'body-rewrite':[customBody]},
  'script-providers': {[travelScript]:customProvider}};
const withLocal = JSON.parse(JSON.stringify(await context.stashMergePlugins(localConflict)));
assert.deepEqual(withLocal.http.mock.at(-1), customMock);
assert.equal(withLocal.http['body-rewrite'].at(-1), customBody);
assert.deepEqual(withLocal['script-providers'][travelScript], customProvider);
assert.equal(withLocal.http.script.filter(row => row.name===travelScript+'（功能增强）').length, 4);
assert.deepEqual(JSON.parse(JSON.stringify(await context.stashMergePlugins(withLocal))), withLocal);
options.disabledApps.add('哔哩哔哩').add('航旅纵横');
const partial = await context.stashMergePlugins(clean);
assert.ok(!partial.http.mitm.includes('app.bilibili.com') && !partial.http.mock);
assert.ok(partial.http.mitm.includes('ap.dongdianqiu.com') && !partial['script-providers'][travelScript]);
options.disabledApps.clear();
const occupied = {...base, 'script-providers': {
  ...base['script-providers'], [providerName + '（功能增强）']: customProvider,
}};
const occupiedMerged = await context.stashMergePlugins(occupied);
assert.ok(occupiedMerged.http.script.some(row => row.name === providerName + '（功能增强 2）'));
assert.deepEqual(JSON.parse(JSON.stringify(await context.stashMergePlugins(occupiedMerged))), JSON.parse(JSON.stringify(occupiedMerged)), 'collision suffix must remain stable');
// Old cached bundles must never reintroduce ad scripts or rules.
downloaded = JSON.stringify({...patch, name: '广告净化', rules: ['DOMAIN,old.example,REJECT']});
await assert.rejects(context.operator(input), /覆写版本不匹配/);
assert.equal(input.$content, once);
assert.equal(patch.name, 'Stash 功能增强');
assert.equal(patch.http.script.length, 6);
assert.ok(patch.http.script.every(item => item.name.startsWith('Apple天气增强')));
assert.ok(patch.rules.includes('DOMAIN-KEYWORD,httpdns,REJECT'));
assert.equal(patch.http['url-rewrite'].filter(r => r.endsWith(' 307')).length, 2);
// The converter owns global QUIC placement even if a cached patch repeats it.
const legacyQuic = ['PROTOCOL,QUIC,REJECT,no-track', 'AND,((NETWORK,UDP),(DST-PORT,443)),REJECT,no-track'];
const previousScopedQuic = [
  'AND,((PROTOCOL,QUIC),(NOT,((GEOIP,CN)))),REJECT,no-track',
  'AND,((NETWORK,UDP),(DST-PORT,443),(NOT,((GEOIP,CN)))),REJECT,no-track',
];
options.convertMihomo = true;
const routes = ['DOMAIN,private.example,DIRECT', 'DOMAIN,proxy.example,Proxy', 'GEOIP,CN,DIRECT', 'MATCH,Proxy'];
for (const previous of [[], legacyQuic, previousScopedQuic, legacyQuic.map(rule => rule.replace(',no-track', ''))]) {
  const source = {...clean, rules: [...previous, ...routes]};
  const transformed = JSON.parse(JSON.stringify(await context.main(structuredClone(source))));
  assert.deepEqual(transformed.rules, [...routes.slice(0, -1), ...legacyQuic, routes.at(-1)]);
  assert.deepEqual(JSON.parse(JSON.stringify(await context.main(structuredClone(transformed)))), transformed);
}
for (const fallback of ['FINAL,Proxy', null]) {
  const source = {...clean, rules: [...routes.slice(0, -1), ...(fallback ? [fallback] : [])]};
  const transformed = JSON.parse(JSON.stringify(await context.main(structuredClone(source))));
  assert.deepEqual(transformed.rules, [...routes.slice(0, -1), ...legacyQuic, ...(fallback ? [fallback] : [])]);
}
for (const cached of [patch, ...[legacyQuic, previousScopedQuic].map(rules => ({...patch, rules: [...rules, ...patch.rules]}))]) {
  downloaded = JSON.stringify(cached);
  const transformed = await context.main(structuredClone({...clean, rules: [...legacyQuic, ...routes]}));
  const migrated = JSON.parse(JSON.stringify(await context.stashMergePlugins(transformed)));
  assert.deepEqual(migrated.rules.slice(0, patch.rules.length), patch.rules);
  assert.deepEqual(migrated.rules.slice(patch.rules.length), [...routes.slice(0, -1), ...legacyQuic, routes.at(-1)]);
  assert.ok(legacyQuic.every(rule => migrated.rules.filter(row => row === rule).length === 1));
  assert.ok(previousScopedQuic.every(rule => !migrated.rules.includes(rule)));
  assert.deepEqual(JSON.parse(JSON.stringify(await context.stashMergePlugins(migrated))), migrated);
}

// The default pipeline converts the base before applying both feature groups.
downloaded = JSON.stringify(patch);
const unifiedBase = {...clean, rules: [...legacyQuic, ...routes]};
const unifiedInput = {$content: JSON.stringify(unifiedBase), $files: ['untouched']};
const unifiedOutput = await context.operator(unifiedInput);
assert.equal(unifiedOutput, unifiedInput);
assert.deepEqual(unifiedOutput.$files, ['untouched']);
const convertedBase = await context.main(structuredClone(unifiedBase));
const expectedFull = await context.stashMergePlugins(convertedBase);
const unifiedFull = JSON.parse(unifiedOutput.$content);
assert.deepEqual(unifiedFull, JSON.parse(JSON.stringify(expectedFull)),
  'operator must apply conversion and feature merging in order');
assert.ok(unifiedFull.rules.length >= patch.rules.length, 'unified script lost full rule coverage');
assert.equal(unifiedFull.http.script.length, allScripts.length,
  'unified script must include every upstream script binding');
assert.ok(Object.keys(unifiedFull['script-providers']).length >= Object.keys(patch['script-providers']).length);
const singlePass = unifiedInput.$content;
await context.operator(unifiedInput);
assert.equal(unifiedInput.$content, singlePass, 'unified processing must be idempotent');
options.convertMihomo = false;
await context.operator(unifiedInput);
assert.equal(unifiedInput.$content, singlePass, 'merge-only mode must preserve an already converted config');
options.convertMihomo = true;
downloaded = '<html>bad response</html>';
await assert.rejects(context.operator(unifiedInput));
assert.equal(unifiedInput.$content, singlePass, 'failed full import must leave input intact');

downloaded = JSON.stringify(patch);
for (const bad of ['<html>error</html>', '{}', JSON.stringify({...patch, rules: ['MATCH,DIRECT']}),
  JSON.stringify({...patch, http:{...patch.http, mock:[customMock]}}),
  JSON.stringify({...patch, 'script-providers':{bad:{...customProvider,payload:'unexpected'}}})]) {
  downloaded = bad;
  await assert.rejects(context.operator(input));
  assert.equal(input.$content, once, 'failed import must leave input intact');
}
failDownload = true;
await assert.rejects(context.operator(input));
assert.equal(input.$content, once);
await assert.rejects(context.operator([]));
console.log('Sub-Store merge OK: readable names retained, collisions resolved, original settings/certificate preserved, rules ordered, duplicates removed, failed downloads leave input unchanged.');
console.log('Unified stash_override.js verified: three remote plugins, embedded splash groups, exclusions, both input modes, idempotence and fail-safe behavior.');
