"""Resolve dev URLs against the checkout, without contacting upstream services."""
import json
from pathlib import Path
import re
import subprocess
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
RAW = 'https://raw.githubusercontent.com/liristy/ssrules/'
DEV = RAW + 'dev/'


def load(path):
    return yaml.safe_load((ROOT / path).read_text(encoding='utf-8-sig'))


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
        local = set()
        for name, provider in providers.items():
            url = provider.get('url', '')
            if not url.startswith(RAW):
                continue
            path = f'mihomo/rules/{name}.yaml'
            self.assertEqual(url, DEV + path)
            payload = load(path)['payload']
            self.assertIsInstance(payload, list)
            self.assertTrue(payload, path)
            local.add(name)
        self.assertEqual(local, {p.stem for p in (ROOT / 'mihomo/rules').glob('*.yaml')})

    def test_openai_domain_scope(self):
        config = load('mihomo/config.yaml')
        providers = config['rule-providers']
        self.assertNotIn('OpenAI', providers)
        self.assertEqual(providers['OpenAI_Domain']['behavior'], 'domain')
        domains = load('mihomo/rules/OpenAI_Domain.yaml')['payload']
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
        domains = load('mihomo/rules/AI_Domain.yaml')['payload']
        self.assertTrue({'+.anthropic.com', '+.claude.ai', '+.claude.com', '+.claudeusercontent.com',
                         '+.aistudio.google.com', '+.copilot.microsoft.com', '+.copilot.cloud.microsoft',
                         'sydney.bing.com'} <= set(domains))
        self.assertEqual(len(set(domains)), len(domains))
        self.assertTrue(set(domains).isdisjoint({'+.google.com', '+.googleapis.com', '+.bing.com',
                                                '+.microsoft.com', '+.cloud.microsoft'}))
        rules = config['rules']
        first_other = next(i for i, row in enumerate(rules)
                           if row.removesuffix(',no-resolve').endswith((',Media', ',Google', ',Microsoft')))
        for name in ['AI_Process', 'OpenAI_Domain', 'Grok', 'Gemini', 'AI_Domain']:
            self.assertLess(rules.index(f'RULE-SET,{name},OpenAI'), first_other)

    def test_ad_priority_and_route_overrides(self):
        rules = load('mihomo/config.yaml')['rules']
        for provider in ('Privacy_Domain', 'Privacy', 'AdBlock'):
            ad = rules.index(f'RULE-SET,{provider},AdBlock')
            self.assertLess(ad, rules.index('RULE-SET,DirectRevise,DIRECT'))
            self.assertLess(ad, rules.index('RULE-SET,TikTok,Media'))
        self.assertFalse(any('mssdk.tiktokw.us' in row for row in rules))
        direct = load('mihomo/rules/DirectRevise.yaml')['payload']
        self.assertEqual(len(direct), len(set(direct)))
        self.assertIn('DOMAIN-SUFFIX,snssdk.com', direct)
        self.assertTrue(set(direct).isdisjoint({
            'DOMAIN,i.snssdk.com', 'DOMAIN,mcs.snssdk.com', 'DOMAIN,data.bilibili.com',
            'DOMAIN,mssdk.bytedance.com', 'DOMAIN-SUFFIX,volceapplog.com',
        }))
        self.assertNotIn('DOMAIN-SUFFIX,googleapis.com', load('mihomo/rules/ProxyRevise.yaml')['payload'])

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
        games = ['RULE-SET,Game_Domain,Game', 'RULE-SET,GamePlatform,Steam',
                 'RULE-SET,GamePlatform_Extra,Steam', 'RULE-SET,Game,Game']
        positions = [rules.index(rule) for rule in games]
        self.assertEqual(positions, sorted(positions))
        for direct in ['DirectRevise', 'Steam_Download', 'Game_Download', 'Download',
                       'Application_CN', 'Direct', 'China_Domain']:
            self.assertLess(rules.index(f'RULE-SET,{direct},DIRECT'), positions[0])
        self.assertLess(positions[-1], rules.index('RULE-SET,Global_Domain,GLOBAL'))

        microsoft = next(rule for rule in rules if rule.endswith(',Microsoft'))
        for provider in ('GamePlatform', 'Game_Domain'):
            self.assertIn(f'(NOT,((RULE-SET,{provider})))', microsoft)
            self.assertEqual(config['rule-providers'][provider]['behavior'], 'domain')

        direct = load('mihomo/rules/DirectRevise.yaml')['payload']
        self.assertIn('IP-ASN,32590', direct)
        self.assertIn('DOMAIN-SUFFIX,cm.steampowered.com', direct)
        platform = load('mihomo/rules/GamePlatform.yaml')['payload']
        titles = load('mihomo/rules/Game_Domain.yaml')['payload']
        self.assertTrue({'+.steampowered.com', '+.steamcommunity.com', '+.xbox.com'} <= set(platform))
        self.assertIn('+.minecraft.net', titles)
        self.assertTrue(set(platform).isdisjoint(titles))

    def test_substore_from_real_base(self):
        # Service and rule URLs resolve locally. Any unexpected download fails.
        config = load('mihomo/config.yaml')
        groups = {group['name']: group for group in config['proxy-groups']}
        self.assertEqual(groups['DMIT']['empty-fallback'], 'REJECT')
        self.assertEqual(groups['FINAL']['proxies'][0], 'DIRECT')
        features = load('stash/features.stoverride')
        inputs = {'base': config, 'downloads': {
            DEV + 'stash/features.stoverride': features,
            DEV + 'mihomo/rules/Hijacking_DNS.yaml': load('mihomo/rules/Hijacking_DNS.yaml'),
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
          assert(output.rules.indexOf('RULE-SET,AI_Domain,OpenAI') < output.rules.indexOf('RULE-SET,TikTok,Media'));
          const download = output.rules.indexOf('RULE-SET,Steam_Download,DIRECT');
          assert(download >= 0 && download < output.rules.indexOf('RULE-SET,GamePlatform,Steam'));
          assert(output.http.mitm.includes('weatherkit.apple.com'));
          await ctx.operator(input);
          assert.equal(first === input.$content, true, 'second pass changed the output');
        })().catch(err => {console.error(err.message); process.exitCode = 1;});
        """
        subprocess.run(['node', '-e', script], cwd=ROOT, input=json.dumps(inputs).encode(), check=True)
