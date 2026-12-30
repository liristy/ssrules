"""Offline validation of routing artifacts, configuration references and domain probes."""
import json
import re
from hashlib import sha256

from routing import (BASE_URL, DIST, LOCK, ROOT, domain_hits, load, parse_rules, require,
                     split_rules, within)


def match_domain(rule, host):
    kind, value = rule.split(',', 1)
    value = value.lower()
    if kind == 'DOMAIN':
        return host == value
    if kind == 'DOMAIN-KEYWORD':
        return value in host
    return within(host, value)


def match_remainder(rule, host):
    # Only evaluate the generated positive domain condition followed by NOTs.
    if not rule.startswith(('AND,((DOMAIN-SUFFIX,', 'AND,((DOMAIN-KEYWORD,')):
        return False
    parent, *excluded = re.findall(r'\((DOMAIN(?:-SUFFIX|-KEYWORD)?,[\w.-]+)\)', rule)
    return match_domain(parent, host) and not any(match_domain(x, host) for x in excluded)


def check_routes(config, rows):
    """Check domain decisions only. IP, process and DNS behavior need separate core tests."""
    providers = config['rule-providers']
    names, special = {}, {}
    for key, values in rows.items():
        if providers[key]['behavior'] == 'domain':
            names[key] = set(s.lower() for s in values)
        elif providers[key]['behavior'] == 'classical':
            domains, rest = split_rules(values)
            names[key] = set(s.lower() for s in domains)
            special[key] = [s for s in rest if s.startswith(('DOMAIN-KEYWORD,', 'AND,((DOMAIN-'))]

    def matches(k, host):
        return domain_hits(names.get(k, ()), host) or any(
            match_remainder(s, host) if s.startswith('AND,') else match_domain(s, host)
            for s in special.get(k, ()))

    def resolve(host):
        for rule in config['rules']:
            parts = rule.removesuffix(',no-resolve').split(',')
            if parts[0] == 'MATCH':
                return parts[-1]
            if parts[0] == 'RULE-SET' and matches(parts[1], host):
                return parts[-1]
            if parts[0] == 'AND':
                primary, *excluded = re.findall(r'RULE-SET,([^,)]+)', rule)
                if not matches(primary, host) or any(matches(k, host) for k in excluded):
                    continue
                if host not in re.findall(r'\(DOMAIN,([^)]+)\)', rule):
                    return parts[-1]

    examples = {
        'DIRECT': ['jyq.openai.com', 'www.jyq.example', 'snssdk.com', 'steamcontent.com',
                   'steamcdn-a.akamaihd.net'],
        'OpenAI': ['jyq-hub.openai.com', 'chatgpt.com', 'api.anthropic.com', 'js.stripe.com',
                   'login.auth0.com', 'copilot.microsoft.com', 'ai.google.dev',
                   'o33249.ingest.sentry.io', 'browser-intake-datadoghq.com',
                   'events.statsigapi.net', 'api.events.statsigapi.net', 'featuregates.org',
                   'api.featuregates.org', 'segment.io', 'api.segment.io', 'a.b.segment.io',
                   'analytics.segment.io', 'app-log.events.statsigapi.net',
                   'abc.analytics.featuregates.org', 'adobe.events.statsigapi.net'],
        'AdBlock': ['statsigapi.net', 'api.statsigapi.net', 'events2.statsigapi.net',
                    'api.browser-intake-datadoghq.com', 'o209266.ingest.us.sentry.io',
                    'mssdk.tiktokw.us', 'analytics.example', 'adobe.example'],
        'Media': ['other.gvt1.com', 'www.tiktok.com', 'hsprepack.akamaized.net'],
        'Steam': ['store.steampowered.com', 'www.xbox.com'],
        'Game': ['www.dota2.com', 'worldofwarcraft.blizzard.com', 'minecraft.net'],
        'GLOBAL': ['edgedl.me.gvt1.com', 'sample.cloudfront.net'],
        'Google': ['www.google.com'], 'Apple': ['www.icloud.com'],
    }
    for policy, domains in examples.items():
        for domain in domains:
            actual = resolve(domain)
            require(actual == policy, f'{domain}: expected {policy}, got {actual}')
    return sum(map(len, examples.values()))


def check_outputs(directory=DIST, lock=None):
    if lock is None:
        lock = json.loads(LOCK.read_text(encoding='utf8'))
    cfg = ROOT / 'config.yaml'
    require(not re.search(r'(?m)(?:^|[ \t])#', cfg.read_text(encoding='utf8')), 'Comments in config')
    config = load(cfg)
    rules, providers = config['rules'], config['rule-providers']
    refs = set(re.findall(r'RULE-SET,([^,)]+)', '\n'.join(rules)))
    require(refs == set(providers), f'Provider reference mismatch: {refs ^ set(providers)}')
    require(rules[:3] == ['RULE-SET,LoopbackGuard,REJECT,no-resolve', 'RULE-SET,Lan,DIRECT,no-resolve',
                          'RULE-SET,Hijacking_DNS,Verizon'], 'Check loopback and LAN precedence')
    require(rules[-4:] == ['IP-ASN,132203,DIRECT,no-resolve', 'RULE-SET,ChinaIP,DIRECT',
                           'GEOIP,CN,DIRECT', 'MATCH,FINAL'], 'Check IP ordering or default')
    require('OpenAI_Allow' not in refs and 'IP-ASN,20473' not in '\n'.join(rules), 'AI scope')
    dns = config['dns']
    require('rule-set:Download_Domain,Download' in dns['nameserver-policy'], 'Download DNS')
    require('rule-set:Privacy_Domain,Privacy,China_Domain,China' in dns['fake-ip-filter'], 'Fake IP')
    for item in [*dns['nameserver-policy'], *dns['fake-ip-filter']]:
        if item.startswith('rule-set:'):
            require(set(item[9:].split(',')) <= refs, f'Stale DNS reference: {item}')
    files, paths, content = set(), set(), {}
    for name, provider in providers.items():
        behavior = provider['behavior']
        if provider['type'] == 'inline':
            payload = json.dumps({'payload': provider['payload']}).encode()
        elif name == 'ChinaIP':
            require(behavior == 'ipcidr' and provider['url'] ==
                    'https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geoip/cn.yaml',
                    'Unexpected ChinaIP source')
            continue
        else:
            fmt, ext = ('text', '.txt') if name == 'AdBlock' else ('yaml', '.yaml')
            filename = name + ext
            require(provider['type'] == 'http' and provider['format'] == fmt and
                    provider['url'] == BASE_URL + filename and
                    provider['path'] == './ruleset/build/' + filename, f'{name}: bad location or format')
            require(provider['path'] not in paths, f'Duplicate cache path: {name}')
            paths.add(provider['path'])
            files.add(filename)
            payload = (directory / filename).read_bytes()
            record = lock['outputs'][filename]
            require(sha256(payload).hexdigest() == record['sha256'], f'{filename}: content mismatch')
        values = parse_rules(payload, name, behavior, name == 'AdBlock')
        require(len(values) == len(set(values)), f'{name}: duplicate rows')
        if provider['type'] == 'http':
            require(record['count'] == len(values), f'{name}: size mismatch')
        content[name] = values
    actual = {p.name for p in directory.iterdir() if not (directory != DIST and p.name == LOCK.name)}
    require(files == actual == set(lock['outputs']), 'Check missing or obsolete artifacts')
    require('DOMAIN-KEYWORD,jyq.' in content['Lan'], 'Missing personal LAN keyword')
    require(all(f"(DST-PORT,{config['mixed-port']})" in x for x in content['LoopbackGuard']),
            'Loopback guard and mixed-port differ')
    require(not any(x.startswith('IP-') for x in content['AI']), 'Unexpected IP rule in AI')
    require(set(content['AI_Domain']).isdisjoint({'+.cloudflare.net', '+.azureedge.net',
            '+.livekit.cloud', '+.arkoselabs.com', '+.browser-intake-datadoghq.com'}),
            'Overbroad third-party AI scope')
    tested = check_routes(config, content)
    print(f'Validated {len(files)} artifacts, {len(rules)} main rules, {tested} domain probes.')


if __name__ == '__main__':
    check_outputs()
