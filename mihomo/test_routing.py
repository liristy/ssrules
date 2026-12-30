"""Offline regression and publication tests. Never fetch, commit or push from tests."""
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml

import build
from routing import (DIST, LOCK, ROOT, as_rule, compile_blocks, compile_global, compile_media,
                     compile_microsoft, domain_hits, emby_conditions, filename, load, loopback_guard,
                     parse_rules, split_rules, subtract_domains)
from validate import match_condition


class RuleTests(unittest.TestCase):
    def test_yaml_and_text_semantics(self):
        rows = ['DOMAIN,auth.example', 'DOMAIN-SUFFIX,assets.example',
                'PROCESS-NAME,Client', 'IP-ASN,132203', 'DOMAIN,auth.example']
        domains, other = split_rules(rows)
        self.assertEqual([as_rule(x) for x in domains] + other, rows[:4])
        self.assertFalse(domain_hits(domains, 'x.auth.example'))
        self.assertTrue(domain_hits(domains, 'x.assets.example'))
        self.assertFalse(domain_hits(domains, 'notassets.example'))
        encoded = build.encode('Sample', domains)[1]
        self.assertEqual(parse_rules(encoded, 'Sample', 'domain'), domains)
        self.assertEqual(parse_rules(b'# date\n+.domain.test\n', 'AdBlock', 'domain', True),
                         ['+.domain.test'])

    def test_invalid_or_ambiguous_input(self):
        for data, kind in [(b'payload: []', 'domain'), (b'<html>error</html>', 'domain'),
                           (b'payload: [false]', 'domain'), (b'payload: ["IP-ASN,132203"]', 'ipcidr'),
                           (b'payload: ["RULE-SET,Other"]', 'classical'),
                           (b'payload: ["DOMAIN,example.org,DIRECT"]', 'classical'),
                           (b'payload: ["DOMAIN,example.org"]', 'domain')]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                parse_rules(data, 'Sample', kind)

    def test_exclusion_scope(self):
        policy = load(ROOT / 'policy.yaml')
        blocked = policy['block_exclusions']
        self.assertEqual(set(blocked['exact']), {'o33249.ingest.sentry.io', 'browser-intake-datadoghq.com'})
        self.assertEqual(set(blocked['suffix']), {'events.statsigapi.net', 'featuregates.org', 'segment.io'})
        residual = []
        source = ['+.statsigapi.net', '+.segment.io', 'api.segment.io', '+.a.b.featuregates.org',
                  'o33249.ingest.sentry.io', 'x.o33249.ingest.sentry.io', '+.browser-intake-datadoghq.com',
                  '+.notsegment.io', '+.segment.io.example']
        kept = subtract_domains(source, blocked, residual)
        self.assertEqual(kept, ['x.o33249.ingest.sentry.io', '+.notsegment.io', '+.segment.io.example'])
        self.assertEqual(len(residual), 2)
        for host in ('events.statsigapi.net', 'foo.events.statsigapi.net', 'browser-intake-datadoghq.com'):
            self.assertFalse(any(match_condition(r, host) for r in residual))
        for host in ('statsigapi.net', 'prod.statsigapi.net', 'a.b.browser-intake-datadoghq.com'):
            self.assertTrue(any(match_condition(r, host) for r in residual))

    def test_new_overlaps_in_both_sources_and_keyword_conflict(self):
        policy = load(ROOT / 'policy.yaml')
        sample = {'AdBlock': ['+.segment.io'], 'Privacy_Domain': ['+.segment.io', 'test.example'],
                  'Privacy': ['DOMAIN-KEYWORD,tracker'], 'Hijacking': ['DOMAIN,api.segment.io']}
        out = compile_blocks(sample, policy)
        self.assertFalse(out['AdBlock'])
        self.assertEqual(out['Privacy_Domain'], ['test.example'])
        self.assertNotIn('DOMAIN,api.segment.io', out['Block'])
        sample['Privacy'].append('DOMAIN-KEYWORD,segment')
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            compile_blocks(sample, policy)

    def test_keyword_matches_outside_excluded_subtrees(self):
        policy = load(ROOT / 'policy.yaml')
        sample = {'AdBlock': [], 'Privacy_Domain': [], 'Privacy': ['DOMAIN-KEYWORD,analytics.'],
                  'Hijacking': ['DOMAIN-KEYWORD,analytics.']}
        out = compile_blocks(sample, policy)
        for name in ('Privacy', 'Block'):
            rules = [x for x in out[name] if 'DOMAIN-KEYWORD,analytics.' in x]
            self.assertEqual(len(rules), 1)
            for root in policy['block_exclusions']['suffix']:
                self.assertFalse(match_condition(rules[0], 'a.analytics.' + root))
            for host in ('analytics.example', 'analytics.notsegment.io', 'analytics.segment.io.example',
                         'analytics.browser-intake-datadoghq.com', 'analytics.statsigapi.net'):
                self.assertTrue(match_condition(rules[0], host))

    def test_policy_providers(self):
        policy = load(ROOT / 'policy.yaml')
        providers = load(ROOT / 'config.yaml')['rule-providers']
        for name, key, behavior in [('Hijacking_DNS', 'hijacking_dns', 'ipcidr'),
                                    ('ProxyRevise', 'proxy_revise', 'classical'),
                                    ('Game_Domain', 'game_domains', 'domain')]:
            with self.subTest(name=name):
                self.assertEqual(providers[name]['behavior'], behavior)
                self.assertEqual(load(DIST / filename(name))['payload'], policy[key])
        self.assertIn('240e:5a:2003:3131::41/128', policy['hijacking_dns'])
        self.assertIn('IP-CIDR,179.255.0.0/16', policy['proxy_revise'])

    def test_loopback_guard_follows_mixed_port(self):
        self.assertEqual(loopback_guard(18080), [
            'AND,((DST-PORT,18080),(IP-CIDR,127.0.0.1/32))',
            'AND,((DST-PORT,18080),(IP-CIDR6,::1/128))'])
        for port in (True, 0, 65536, '7890', None):
            with self.subTest(port=port), self.assertRaises(ValueError):
                loopback_guard(port)

    def test_emby_provider_and_media_exclusions_share_keywords(self):
        policy = load(ROOT / 'policy.yaml')
        emby = load(DIST / filename('Emby'))['payload']
        self.assertEqual(emby, ['DOMAIN-KEYWORD,emby', 'DOMAIN-KEYWORD,jellyfin'])
        self.assertEqual(emby, emby_conditions(policy['emby_keywords']))
        extra = load(DIST / filename('Media_Extra'))['payload']
        for rule in extra[len(policy['tiktok']):]:
            for condition in emby:
                self.assertIn(f'(NOT,(({condition})))', rule)
        for invalid in ([], [''], ['bad,keyword'], ['bad)'], 'emby'):
            with self.assertRaises(ValueError):
                emby_conditions(invalid)

    def test_media_priority_and_no_resolve(self):
        policy = load(ROOT / 'policy.yaml')
        cfg = load(ROOT / 'config.yaml')
        emby = emby_conditions(policy['emby_keywords'])
        extra = load(DIST / filename('Media_Extra'))['payload']
        domains = set(load(DIST / filename('Media_Domain'))['payload'])
        self.assertIn('RULE-SET,Media_Extra,Media,no-resolve', cfg['rules'])
        self.assertNotIn('TikTok', cfg['rule-providers'])
        self.assertTrue(set(policy['tiktok']) <= set(extra))
        self.assertFalse(domain_hits(domains, 'edgedl.me.gvt1.com'))
        for host, process, ip, expected in [
            ('emby.tiktok.com', '', None, True),
            ('emby.example', 'com.zhiliaoapp.musically', None, True),
            ('emby.netflix.com', 'com.netflix.mediaclient', None, False),
            ('jellyfin.gvt1.com', '', '103.53.48.1', False),
            ('edgedl.me.gvt1.com', '', None, False),
            ('edgedl.me.gvt1.com', 'TV', None, True),
            ('edgedl.me.gvt1.com', '', '103.53.48.1', True),
            ('sub.edgedl.me.gvt1.com', '', None, True),
            ('x.example', '', '2402:2a80::1', True),
            ('x.example', '', '192.0.2.1', False),
        ]:
            with self.subTest(host=host, process=process, ip=ip):
                self.assertEqual(any(match_condition(x, host, process, ip) for x in extra), expected)
        # Apply the exclusion even if an upstream entry or a local override adds it back.
        policy['media_domains'] += ['edgedl.me.gvt1.com', '+.me.gvt1.com']
        domains, extra = compile_media(['+.gvt1.com'], policy, emby)
        self.assertFalse(domain_hits(domains, 'edgedl.me.gvt1.com'))
        self.assertFalse(any(match_condition(x, 'edgedl.me.gvt1.com') for x in extra))

    def test_microsoft_game_exclusions(self):
        platforms, keywords = split_rules(load(DIST / filename('GamePlatform'))['payload'])
        games = platforms + load(DIST / filename('Game_Domain'))['payload']
        domains, rest = split_rules(load(DIST / filename('Microsoft'))['payload'])
        self.assertTrue(rest)
        for entry in games:
            host = entry.removeprefix('+.')
            for probe in ([host, 'microsoft.' + host] if entry.startswith('+.') else [host]):
                self.assertFalse(domain_hits(domains, probe), probe)
                self.assertFalse(any(match_condition(x, probe, 'OneDrive') for x in rest), probe)
        self.assertTrue(any(match_condition(x, 'ordinary.example', 'OneDriveUpdater') for x in rest))
        self.assertTrue(any(match_condition(x, 'skydrive.example') for x in rest))
        for keyword in keywords:
            host = keyword.split(',')[1] + '.example'
            self.assertTrue(any(match_condition(x, host, 'OneDrive') for x in rest), host)

    def test_global_preserves_resolver_scope_and_deduplicates(self):
        upstream = ['IP-CIDR,192.0.2.0/24', 'DOMAIN-KEYWORD,original']
        service = ['IP-CIDR,192.0.2.0/24', 'DOMAIN-SUFFIX,shared.example',
                   'DOMAIN,service.example', 'PROCESS-NAME,Client', 'DOMAIN,service.example',
                   'IP-CIDR,198.51.100.0/24', 'IP-CIDR6,2001:db8::/32', 'IP-ASN,64512']
        result = compile_global(upstream, ['+.shared.example'], service)
        self.assertEqual(result, upstream + [
            'DOMAIN,service.example', 'PROCESS-NAME,Client',
            'IP-CIDR,198.51.100.0/24,no-resolve', 'IP-CIDR6,2001:db8::/32,no-resolve',
            'IP-ASN,64512,no-resolve'])
        self.assertTrue(match_condition(result[-3], '', ip='198.51.100.5'))
        self.assertTrue(match_condition(result[-2], '', ip='2001:db8::1'))
        self.assertFalse(match_condition(result[-3], 'service.example'))
        for rule in ('DOMAIN,x,no-resolve', 'IP-ASN,64512,DIRECT', 'IP-CIDR,::1/128,no-resolve',
                     'IP-CIDR6,2001:db8::/32,no-resolve,no-resolve'):
            with self.subTest(rule=rule), self.assertRaises(ValueError):
                parse_rules(build.encode('Sample', [rule])[1], 'Sample', 'classical')

    def test_global_service_coverage(self):
        rules = load(DIST / filename('Global'))['payload']
        domains = load(DIST / filename('Global_Domain'))['payload']
        upstream_count = json.loads(LOCK.read_bytes())['inputs']['Global']['count']
        upstream = rules[:upstream_count]
        covered = set(upstream) | {as_rule(d) for d in domains}
        services = load(ROOT / 'policy.yaml')['services']
        expected = [s + ',no-resolve' if s.startswith('IP-') else s
                    for s in services if s not in covered]
        self.assertEqual(rules[upstream_count:], list(dict.fromkeys(expected)))

    def test_microsoft_wider_parents_and_exact_game_hosts(self):
        source = ['DOMAIN-SUFFIX,example.org', 'DOMAIN,game.example.org',
                  'DOMAIN-KEYWORD,keyword', 'PROCESS-NAME,Client']
        rows = compile_microsoft(source, ['+.game.example.org', 'platform.example.org'])
        for host in ('game.example.org', 'keyword.game.example.org', 'platform.example.org'):
            self.assertFalse(any(match_condition(x, host, 'Client') for x in rows))
        for host in ('example.org', 'notgame.example.org', 'a.platform.example.org', 'keyword.example'):
            self.assertTrue(any(match_condition(x, host) for x in rows))
        with self.assertRaisesRegex(ValueError, 'Microsoft'):
            compile_microsoft(['IP-CIDR,192.0.2.0/24'], ['+.game.example.org'])

    def test_reject_malformed_nested_rules(self):
        for rule in ('AND,((DOMAIN,x),(RULE-SET,Game))', 'NOT,((DOMAIN,x),(DOMAIN,y))',
                     'AND,((DOMAIN,x),(OR,((DOMAIN,x))))', 'AND,((DOMAIN,x)(DOMAIN,y))',
                     'AND,((DOMAIN,x),(NOT,((DOMAIN,y)))'):
            with self.subTest(rule=rule), self.assertRaises(ValueError):
                parse_rules(build.encode('Sample', [rule])[1], 'Sample', 'classical')

    def test_pinned_sources_and_classification(self):
        sources = load(ROOT / 'sources.yaml')
        lock = json.loads(LOCK.read_bytes())
        self.assertEqual(set(lock['inputs']), {k for s in sources.values() for k in s['rules']})
        for source in sources.values():
            self.assertTrue((ROOT / source['license']).is_file())
            self.assertRegex(lock['revisions'][source['repository']], '^[a-f0-9]{40}$')
        policy = load(ROOT / 'policy.yaml')
        platform = load(DIST / filename('GamePlatform'))['payload']
        domains, keywords = split_rules(platform)
        self.assertEqual(domains, policy['platforms'])
        self.assertEqual(keywords, ['DOMAIN-KEYWORD,' + x for x in policy['platform_keywords']])
        game = set(load(DIST / 'Game.yaml')['payload'])
        self.assertTrue(game.isdisjoint(platform))
        self.assertTrue(game.isdisjoint(as_rule(x) for x in policy['game_domains']))
        self.assertTrue(set(policy['media_domains']) <= set(load(DIST / filename('Media_Domain'))['payload']))
        self.assertTrue(set(policy['ai_domains']) <= set(load(DIST / 'AI_Domain.yaml')['payload']))
        self.assertTrue(set(policy['ai_processes']) <= set(load(DIST / 'AI.yaml')['payload']))


class BuildTests(unittest.TestCase):
    def test_bad_digest_and_offline_cache_miss(self):
        url = 'https://example.invalid/source.txt'
        data = b'+.example.test\n'
        key = sha256(url.encode()).hexdigest()
        with tempfile.TemporaryDirectory() as tmp, patch.object(build, 'CACHE', Path(tmp)):
            args = ('sample', url, 'domain', sha256(data).hexdigest())
            with patch.object(build, 'fetch', return_value=b'wrong'):
                with self.assertRaisesRegex(ValueError, 'unexpected content'):
                    build.download((*args, False))
            with patch.object(build, 'fetch', side_effect=AssertionError('unexpected network access')):
                with self.assertRaisesRegex(ValueError, 'no verified cached'):
                    build.download((*args, True))
                (Path(tmp) / key).write_bytes(data)
                self.assertEqual(build.download((*args, True))[1], ['+.example.test'])

    def test_refresh_failure_never_publishes(self):
        with patch.object(build, 'inputs', side_effect=OSError('offline')), patch.object(build, 'publish') as publish:
            with self.assertRaises(OSError):
                build.build(refresh=True)
            publish.assert_not_called()

    def test_unvalidated_artifacts_never_published(self):
        with patch.object(build, 'inputs', return_value=({}, {})), \
                patch.object(build, 'compile_rules', return_value={'AI': ['DOMAIN,x']}), \
                patch.object(build, 'check_outputs', side_effect=ValueError('bad route')), \
                patch.object(build, 'publish') as publish:
            with self.assertRaisesRegex(ValueError, 'bad route'):
                build.build()
            publish.assert_not_called()

    def test_check_and_write_failure_preserve_previous_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage, dest = root / 'stage', root / 'dest'
            stage.mkdir()
            dest.mkdir()
            lock = root / LOCK.name
            lock.write_bytes(b'old-lock')
            (dest / 'A.yaml').write_bytes(b'old')
            (stage / 'A.yaml').write_bytes(b'new')
            (stage / 'B.yaml').write_bytes(b'added')
            (stage / LOCK.name).write_bytes(b'new-lock')
            replace = os.replace

            def fail_on_lock(src, dst):
                if dst == lock:
                    raise OSError('simulated write failure')
                replace(src, dst)

            with patch.object(build, 'DIST', dest), patch.object(build, 'LOCK', lock):
                with self.assertRaisesRegex(ValueError, 'Stale'):
                    build.publish(stage, True)
                self.assertEqual((dest / 'A.yaml').read_bytes(), b'old')
                with patch.object(build.os, 'replace', side_effect=fail_on_lock):
                    with self.assertRaisesRegex(OSError, 'simulated'):
                        build.publish(stage, False)
                self.assertEqual((dest / 'A.yaml').read_bytes(), b'old')
                self.assertFalse((dest / 'B.yaml').exists())
                self.assertEqual(lock.read_bytes(), b'old-lock')

    def test_workflow_publishes_only_routes_to_main(self):
        wf = ROOT.parent / '.github/workflows/update-mihomo-rules.yml'
        data = yaml.load(wf.read_bytes(), Loader=yaml.BaseLoader)
        self.assertTrue(data['on']['schedule'])
        self.assertIn('workflow_dispatch', data['on'])
        self.assertEqual(data['on']['push']['branches'], ['main'])
        self.assertEqual(data['jobs']['update']['if'], "github.ref == 'refs/heads/main'")
        steps = data['jobs']['update']['steps']
        self.assertEqual(steps[0]['with']['ref'], 'main')
        script = '\n'.join(s.get('run', '') for s in steps)
        self.assertIn('mihomo/build.py --refresh', script)
        self.assertLess(script.index('mihomo/validate.py'), script.index('git add'))
        self.assertEqual([s for s in script.splitlines() if s.startswith('git add ')],
                         ['git add -- mihomo/rules/build', 'git add -- mihomo/sources.lock.json'])
        self.assertIn('git push origin HEAD:refs/heads/main', script)
        self.assertNotIn('stash/fetch_dependencies.py', script)
        self.assertNotIn('stash/build.py', script)


if __name__ == '__main__':
    unittest.main()
