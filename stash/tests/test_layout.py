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
    def test_mihomo_rule_graph(self):
        config = load('mihomo/config.yaml')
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

    def test_substore_from_real_base(self):
        # Service and rule URLs resolve locally. Any unexpected download fails.
        config = load('mihomo/config.yaml')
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
          assert(output.http.mitm.includes('weatherkit.apple.com'));
          await ctx.operator(input);
          assert.equal(first === input.$content, true, 'second pass changed the output');
        })().catch(err => {console.error(err.message); process.exitCode = 1;});
        """
        subprocess.run(['node', '-e', script], cwd=ROOT, input=json.dumps(inputs).encode(), check=True)
