"""Resolve main URLs against the checkout, without contacting upstream services."""
import json
from pathlib import Path
import re
import subprocess
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
RAW = 'https://raw.githubusercontent.com/liristy/ssrules/'
MAIN = RAW + 'main/'


def load(path):
    return yaml.load((ROOT / path).read_bytes(), Loader=getattr(yaml, 'CSafeLoader', yaml.SafeLoader))


def rule_file(name):
    if name == 'AdBlock':
        return 'AdBlock.txt'
    return name + ('.v2.yaml' if name in ('Media_Domain', 'Microsoft', 'Global', 'GamePlatform') else '.yaml')


def built(name):
    return load('mihomo/rules/build/' + rule_file(name))['payload']


class LayoutTests(unittest.TestCase):
    def test_mihomo_config_without_comments(self):
        raw = (ROOT / 'mihomo/config.yaml').read_text(encoding='utf-8-sig')
        self.assertNotRegex(raw, r'(?m)(?:^|[ \t])#')

    def test_mihomo_rule_graph(self):
        config = load('mihomo/config.yaml')
        self.assertNotIn('/refs/heads/', json.dumps(config))
        providers = config['rule-providers']
        references = set(re.findall(r'RULE-SET,([^,)]+)', '\n'.join(config['rules'])))
        self.assertEqual(set(providers), references)
        local, external = set(), set()
        for name, provider in providers.items():
            self.assertEqual(provider['type'], 'http', name)
            self.assertNotIn('payload', provider)
            url = provider.get('url', '')
            if not url.startswith(RAW):
                external.add(name)
                continue
            file = rule_file(name)
            path = 'mihomo/rules/build/' + file
            self.assertEqual(url, MAIN + path)
            self.assertEqual(provider['path'], './ruleset/build/' + file)
            payload = (ROOT / path).read_text(encoding='utf8').splitlines() if name == 'AdBlock' else built(name)
            self.assertIsInstance(payload, list)
            self.assertTrue(payload, path)
            local.add(file)
        self.assertEqual(external, {'ChinaIP'})
        self.assertTrue({'Service_Delta', 'GamePlatform_Extra'}.isdisjoint(providers))
        legacy = {'Microsoft.yaml', 'Media_Domain.yaml', 'Media_Client.yaml', 'TikTok.yaml',
                  'GamePlatform.yaml', 'Global.yaml', 'Service_Delta.yaml'}
        self.assertEqual(local | legacy, {p.name for p in (ROOT / 'mihomo/rules/build').iterdir()})
        self.assertTrue(local.isdisjoint(legacy))
        self.assertEqual(len(local), 30)
        self.assertEqual(len(config['rules']), 33)
        self.assertNotIn('IP-ASN,132203,DIRECT,no-resolve', config['rules'])
        self.assertEqual(built('Lan').count('DOMAIN-KEYWORD,jyq.'), 1)
        port = config['mixed-port']
        self.assertEqual(built('LoopbackGuard'), [
            f'AND,((DST-PORT,{port}),(IP-CIDR,127.0.0.1/32))',
            f'AND,((DST-PORT,{port}),(IP-CIDR6,::1/128))'])
        self.assertEqual(config['rules'][:3], ['RULE-SET,LoopbackGuard,REJECT,no-resolve',
                         'RULE-SET,Lan,DIRECT,no-resolve', 'RULE-SET,Hijacking_DNS,Verizon'])
        self.assertIn('rule-set:Download_Domain,Download', config['dns']['nameserver-policy'])

    def test_openai_domain_scope(self):
        config = load('mihomo/config.yaml')
        providers = config['rule-providers']
        self.assertNotIn('OpenAI', providers)
        self.assertNotIn('OpenAI_Allow', providers)
        self.assertEqual(providers['AI_Domain']['behavior'], 'domain')
        domains = built('AI_Domain')
        self.assertEqual(len(domains), len(set(domains)))
        self.assertTrue(all(',' not in d and '/' not in d for d in domains))
        self.assertTrue({'+.openai.com', '+.chatgpt.com', '+.oaiusercontent.com', '+.oaistatic.com',
                         'openai-api.arkoselabs.com'} <= set(domains))
        self.assertTrue({'+.stripe.com', '+.auth0.com', '+.sentry.io', '+.intercom.io', '+.intercomcdn.com',
                         '+.api.statsig.com', '+.host.livekit.cloud', '+.turn.livekit.cloud',
                         '+.client-api.arkoselabs.com', 'browser-intake-datadoghq.com',
                         'static.cloudflareinsights.com'} <= set(domains))
        for domain in ('arkoselabs.com', 'azureedge.net', 'livekit.cloud', 'blob.core.windows.net',
                       'cloudflare.net', 'statsig.com', 'cloudflareinsights.com'):
            self.assertNotIn('+.' + domain, domains)
            self.assertNotIn(domain, domains)
        self.assertNotIn('+.browser-intake-datadoghq.com', domains)
        self.assertNotIn('+.static.cloudflareinsights.com', domains)
        self.assertNotIn('IP-ASN,20473', '\n'.join(config['rules']))

    def test_ai_before_media_and_vendor_rules(self):
        config = load('mihomo/config.yaml')
        self.assertEqual(config['rule-providers']['AI_Domain']['behavior'], 'domain')
        domains = built('AI_Domain')
        self.assertTrue({'+.anthropic.com', '+.claude.ai', '+.claude.com', '+.claudeusercontent.com',
                         '+.aistudio.google.com', '+.copilot.microsoft.com', '+.copilot.cloud.microsoft',
                         'sydney.bing.com'} <= set(domains))
        self.assertEqual(len(set(domains)), len(domains))
        self.assertTrue(set(domains).isdisjoint({'+.google.com', '+.googleapis.com', '+.bing.com',
                                                '+.microsoft.com', '+.cloud.microsoft'}))
        rules = config['rules']
        first_other = next(i for i, row in enumerate(rules)
                           if row.removesuffix(',no-resolve').endswith((',Media', ',Google', ',Microsoft')))
        for name in ['AI', 'AI_Domain']:
            self.assertLess(rules.index(f'RULE-SET,{name},OpenAI'), first_other)

    def test_ad_priority_and_route_overrides(self):
        rules = load('mihomo/config.yaml')['rules']
        for provider in ('Privacy_Domain', 'Privacy', 'AdBlock', 'Block'):
            ad = rules.index(f'RULE-SET,{provider},AdBlock')
            self.assertLess(ad, rules.index('RULE-SET,Download_Domain,DIRECT'))
            self.assertLess(ad, rules.index('RULE-SET,Media_Extra,Media,no-resolve'))
        self.assertFalse(any('mssdk.tiktokw.us' in row for row in rules))
        direct = built('Download_Domain')
        self.assertEqual(len(direct), len(set(direct)))
        self.assertIn('+.snssdk.com', direct)
        self.assertTrue(set(direct).isdisjoint({
            'i.snssdk.com', 'mcs.snssdk.com', 'data.bilibili.com',
            'mssdk.bytedance.com', '+.volceapplog.com',
        }))
        proxy = built('ProxyRevise')
        self.assertNotIn('DOMAIN-SUFFIX,googleapis.com', proxy)

    def test_mihomo_game_routing(self):
        config = load('mihomo/config.yaml')
        groups = {group['name']: group for group in config['proxy-groups']}
        self.assertEqual(list(groups).index('Steam') + 1, list(groups).index('Game'))
        self.assertEqual(groups['Steam']['proxies'][:2], ['AUTO', 'DIRECT'])
        self.assertEqual(groups['Game']['proxies'][0], 'DIRECT')
        for name, icon in [('Steam', 'Steam.png'), ('Game', 'GAME.png')]:
            self.assertEqual(groups[name]['type'], 'select')
            self.assertTrue(groups[name]['icon'].endswith('/' + icon))

        rules = config['rules']
        games = ['RULE-SET,Game_Domain,Game', 'RULE-SET,GamePlatform,Steam', 'RULE-SET,Game,Game']
        positions = [rules.index(rule) for rule in games]
        self.assertEqual(positions, sorted(positions))
        for direct in ['Download_Domain', 'Download',
                       'Application_CN', 'Direct', 'China_Domain']:
            self.assertLess(rules.index(f'RULE-SET,{direct},DIRECT'), positions[0])
        self.assertLess(positions[-1], rules.index('RULE-SET,Global_Domain,GLOBAL'))

        self.assertLess(rules.index('RULE-SET,Microsoft,Microsoft'), rules.index('RULE-SET,ProxyRevise,GLOBAL'))
        self.assertEqual(config['rule-providers']['Game_Domain']['behavior'], 'domain')
        self.assertEqual(config['rule-providers']['GamePlatform']['behavior'], 'classical')

        self.assertIn('IP-ASN,32590', built('Download'))
        self.assertIn('+.cm.steampowered.com', built('Download_Domain'))
        platform = built('GamePlatform')
        titles = built('Game_Domain')
        self.assertTrue({'DOMAIN-SUFFIX,steampowered.com', 'DOMAIN-SUFFIX,steamcommunity.com',
                         'DOMAIN-SUFFIX,xbox.com', 'DOMAIN,gog.salesmanago.com',
                         'DOMAIN-KEYWORD,epicgames', 'DOMAIN-KEYWORD,steambroadcast',
                         'DOMAIN-KEYWORD,steamstore', 'DOMAIN-KEYWORD,steamuserimages'} <= set(platform))
        self.assertIn('+.minecraft.net', titles)
        self.assertTrue(set(platform).isdisjoint('DOMAIN-SUFFIX,' + x[2:] for x in titles))

    def test_substore_from_real_base(self):
        # Service and rule URLs resolve locally. Any unexpected download fails.
        config = load('mihomo/config.yaml')
        groups = {group['name']: group for group in config['proxy-groups']}
        self.assertEqual(groups['DMIT']['empty-fallback'], 'REJECT')
        self.assertEqual(groups['FINAL']['proxies'][0], 'DIRECT')
        features = load('stash/features.stoverride')
        for provider in features['script-providers'].values():
            path = 'stash/runtime/' + provider['url'].rsplit('/', 1)[-1]
            self.assertEqual(provider['url'], MAIN + path)
            self.assertTrue((ROOT / path).is_file(), path)
        inputs = {'base': config, 'downloads': {
            MAIN + 'stash/features.stoverride': features,
            MAIN + 'mihomo/rules/build/Hijacking_DNS.yaml': {'payload': built('Hijacking_DNS')},
        }}
        script = """
        const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
        const {base, downloads} = JSON.parse(fs.readFileSync(0, 'utf8'));
        const ctx = vm.createContext({ProxyUtils: {
          yaml: {safeLoad: JSON.parse, safeDump: JSON.stringify},
          download: async url => {
            assert.ok(Object.hasOwn(downloads, url), url);
            return JSON.stringify(downloads[url]);
          }
        }});
        vm.runInContext(fs.readFileSync('stash/stash_override.js', 'utf8'), ctx);
        vm.runInContext('STASH_OPTIONS.convertMihomo = true', ctx);
        (async () => {
          const input = {$content: JSON.stringify(base)};
          await ctx.operator(input);
          const first = input.$content, output = JSON.parse(first);
          assert.equal(output.rules.at(-1), base.rules.at(-1));
          assert.equal(output.rules.at(-3), 'PROTOCOL,QUIC,REJECT,no-track');
          assert(!output['rule-providers'].Hijacking_DNS);
          assert(!output['rule-providers'].Application_CN);
          const providers = Object.values(output['rule-providers']);
          assert.equal(providers.length, 29);
          assert(providers.every(p => p.type === 'http' && !('payload' in p)));
          const features = downloads[vm.runInContext('STASH_PLUGIN_URL', ctx)];
          const hijacking = downloads[base['rule-providers'].Hijacking_DNS.url];
          assert.equal(output.rules.length, features.rules.length + 47);
          const lan = output.rules.indexOf('RULE-SET,Lan,DIRECT,no-resolve');
          assert(lan > 0);
          assert.equal(output.rules[lan-1], 'RULE-SET,LoopbackGuard,REJECT,no-resolve');
          const cidrs = hijacking.payload.map(ip => (ip.includes(':') ? 'IP-CIDR6,' : 'IP-CIDR,') + ip + ',Verizon');
          assert.deepEqual(output.rules.slice(lan+1, lan+1+cidrs.length), cidrs);
          assert.equal(output.rules[lan+1+cidrs.length], 'RULE-SET,Privacy_Domain,AdBlock');
          assert.equal(output.rules[output.rules.indexOf('RULE-SET,Direct,DIRECT')-1], 'RULE-SET,ProxyRevise,Global');
          assert.deepEqual(output['rule-providers'].AdBlock, base['rule-providers'].AdBlock);
          const names = output['proxy-groups'].map(group => group.name);
          const auto = output['proxy-groups'].find(group => group.name === 'AUTO');
          assert(names.includes('DMIT') && names.indexOf('DMIT') + 1 === names.indexOf('AUTO'));
          assert.equal(auto.icon, 'https://raw.githubusercontent.com/Orz-3/mini/master/Color/Auto.png');
          assert.equal(auto.hidden, false);
          assert.equal(auto.type, 'fallback');
          assert.deepEqual(auto.proxies, ['Verizon', 'DMIT']);
          const dmit = output['proxy-groups'][names.indexOf('DMIT')];
          assert(!Object.hasOwn(dmit, 'empty-fallback'));
          assert.equal(dmit.type, 'url-test');
          assert.equal(dmit['include-all'], true);
          assert.equal(dmit.filter, base['proxy-groups'].find(g => g.name === 'DMIT').filter);
          assert.deepEqual(dmit.proxies, ['REJECT']);
          const custom = structuredClone(base);
          custom['proxy-groups'].find(g => g.name === 'DMIT').proxies = ['my-backup'];
          const converted = await ctx.main(custom);
          assert.deepEqual(converted['proxy-groups'].find(g => g.name === 'DMIT').proxies, ['my-backup']);
          assert(names.includes('Steam') && names.indexOf('Steam') + 1 === names.indexOf('Game'));
          assert.deepEqual(output['proxy-groups'][names.indexOf('Steam')].proxies.slice(0, 2), ['AUTO', 'DIRECT']);
          const gameRules = rules => rules.filter(rule => /,(Steam|Game)$/.test(rule));
          assert.deepEqual(gameRules(output.rules), gameRules(base.rules));
          const aiRules = rules => rules.filter(rule => rule.endsWith(',OpenAI'));
          assert.deepEqual(aiRules(output.rules), aiRules(base.rules));
          const media = output.rules.indexOf('RULE-SET,Media_Extra,Media,no-resolve');
          assert(media > output.rules.indexOf('RULE-SET,AI_Domain,OpenAI'));
          assert.deepEqual(output.rules.slice(media+1, media+3), ['RULE-SET,Emby,Emby', 'RULE-SET,Media_Domain,Media']);
          assert(output.rules.includes('RULE-SET,Microsoft,Microsoft'));
          for (const key of ['LoopbackGuard', 'Media_Extra', 'Emby', 'Media_Domain', 'Microsoft',
                             'Game_Domain', 'GamePlatform', 'ProxyRevise', 'Global']) {
            assert.deepEqual(output['rule-providers'][key], base['rule-providers'][key]);
          }
          assert(!output['rule-providers'].Service_Delta && !output['rule-providers'].GamePlatform_Extra);
          const global = output.rules.indexOf('RULE-SET,Global,Global');
          assert(global > 0 && output.rules[global-1] === 'RULE-SET,GlobalMedia,Media,no-resolve');
          assert.deepEqual(output.rules.slice(global+1, global+3), ['RULE-SET,ChinaIP,DIRECT', 'GEOIP,CN,DIRECT']);
          assert(!output.rules.some(rule => rule.startsWith('IP-ASN,132203,')));
          const legacy = structuredClone(base);
          legacy['rule-providers'].ChinaIP.url = 'https://example.org/ChinaMax/ChinaMax_IP.yaml';
          const migrated = await ctx.main(legacy);
          assert.equal(migrated['rule-providers'].ChinaIP.url, 'https://example.org/ChinaIPs/ChinaIPs_IP.yaml');
          assert(migrated.rules.includes('RULE-SET,ChinaIP,DIRECT'));
          assert(migrated.rules.includes('IP-ASN,132203,DIRECT'));
          assert(!output['rule-providers'].TikTok && !output['rule-providers'].Media_Client);
          const download = output.rules.indexOf('RULE-SET,Download_Domain,DIRECT');
          assert(download >= 0 && download < output.rules.indexOf('RULE-SET,GamePlatform,Steam'));
          assert(output.http.mitm.includes('weatherkit.apple.com'));
          await ctx.operator(input);
          assert.equal(first === input.$content, true, 'second pass changed the output');
          const old = structuredClone(base);
          old['rule-providers'].Hijacking_DNS = {type: 'inline', behavior: 'ipcidr', payload: hijacking.payload};
          const fromOld = {$content: JSON.stringify(old)};
          await ctx.operator(fromOld);
          assert.deepEqual(JSON.parse(fromOld.$content), output);
          const original = JSON.stringify(base);
          const offline = {$content: original};
          delete downloads[base['rule-providers'].Hijacking_DNS.url];
          await assert.rejects(ctx.operator(offline), /Hijacking_DNS/);
          assert.equal(offline.$content, original);
        })().catch(err => {console.error(err.message); process.exitCode = 1;});
        """
        subprocess.run(['node', '-e', script], cwd=ROOT, input=json.dumps(inputs).encode(), check=True)
