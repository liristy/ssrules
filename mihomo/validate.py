"""Offline validation of routing artifacts, configuration references and domain probes."""
import json
import re
from hashlib import sha256
from ipaddress import ip_address, ip_network

from routing import (BASE_URL, DIST, LEGACY, LOCK, ROOT, domain_hits, emby_conditions, filename, load,
                     operands, parse_rules, require, split_rules, within)


def match_condition(rule, host, process='', ip=None):
    """Evaluate the generated media, Microsoft and blocking conditions on a sample."""
    kind, value = rule.split(',', 1)
    if kind in ('AND', 'OR', 'NOT'):
        checks = (match_condition(x, host, process, ip) for x in operands(value))
        if kind == 'NOT':
            return not next(checks)
        return all(checks) if kind == 'AND' else any(checks)
    if kind == 'PROCESS-NAME':
        return process.lower() == value.lower()
    if kind in ('IP-CIDR', 'IP-CIDR6'):
        return bool(ip) and ip_address(ip) in ip_network(value.removesuffix(',no-resolve'))
    value = value.lower()
    if kind == 'DOMAIN':
        return host == value
    if kind == 'DOMAIN-KEYWORD':
        return value in host
    return kind == 'DOMAIN-SUFFIX' and within(host, value)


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
            special[key] = [s for s in rest if s.startswith(('DOMAIN-KEYWORD,', 'AND,', 'OR,'))]

    def matches(k, host):
        return domain_hits(names.get(k, ()), host) or any(
            match_condition(s, host) for s in special.get(k, ()))

    def resolve(host):
        for rule in config['rules']:
            parts = rule.removesuffix(',no-resolve').split(',')
            if parts[0] == 'MATCH':
                return parts[-1]
            if parts[0] == 'DOMAIN-KEYWORD' and parts[1].lower() in host:
                return parts[-1]
            if parts[0] == 'RULE-SET' and matches(parts[1], host):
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
        'Media': ['other.gvt1.com', 'www.tiktok.com', 'hsprepack.akamaized.net', 'gvt1.com',
                  'sub.edgedl.me.gvt1.com', 'emby.tiktok.com', 'jellyfin.capcut.com',
                  'lf16-effectcdn.byteeffecttos-g.com', 'tiktok-test.example'],
        'Emby': ['emby.gvt1.com', 'jellyfin.netflix.com', 'emby.example'],
        'Microsoft': ['www.microsoft.com', 'onedrive.example', 'minecraft.net.microsoft.com',
                      'epicgames.microsoft.com', 'microsoft-steamstore.example'],
        'Steam': ['store.steampowered.com', 'www.xbox.com', 'microsoft.xbox.com',
                  'cdn-epicgames.example', 'cdn-steambroadcast.example',
                  'cdn-steamstore.example', 'cdn-steamuserimages.example'],
        'Game': ['www.dota2.com', 'worldofwarcraft.blizzard.com', 'minecraft.net',
                 'onedrive.minecraft.net'],
        'GLOBAL': ['linux.do', 'sub.linux.do', 'client-rapi-missav.recombee.com', 'zlibrary.example',
                   'edgedl.me.gvt1.com', 'sample.cloudfront.net', 'gitter.im',
                   'jetbrains.io', 'packagecontrol.io', 'vercel.link', 'api.imem.app'],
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
    start = rules.index('RULE-SET,AI_Domain,OpenAI') + 1
    emby = [x + ',Emby' for x in emby_conditions(rules)]
    require(rules[start:start+6+len(emby)] == [
        'RULE-SET,Media_Extra,Media,no-resolve', *emby, 'RULE-SET,Media_Domain,Media',
        'RULE-SET,Google,Google', 'RULE-SET,Apple_Domain,Apple', 'RULE-SET,Apple,Apple',
        'RULE-SET,Microsoft,Microsoft'], 'Media or vendor precedence changed')
    port = config['mixed-port']
    require(rules[:4] == [
        f'AND,((DST-PORT,{port}),(IP-CIDR,127.0.0.1/32,no-resolve)),REJECT',
        f'AND,((DST-PORT,{port}),(IP-CIDR6,::1/128,no-resolve)),REJECT',
        'RULE-SET,Lan,DIRECT,no-resolve', 'RULE-SET,Hijacking_DNS,Verizon'],
        'Check loopback addresses, mixed-port and LAN precedence')
    require(not any(x.startswith(('AND,', 'NOT,', 'OR,')) for x in rules[2:]), 'Review main rule logic')
    start = rules.index('RULE-SET,Microsoft,Microsoft') + 1
    require(rules[start:start+4] == ['RULE-SET,ProxyRevise,GLOBAL', 'RULE-SET,Application_CN,DIRECT',
                                    'RULE-SET,Direct,DIRECT', 'RULE-SET,China_Domain,DIRECT'],
            'Check priority proxy and domestic direct rules')
    require({'Service_Delta', 'GamePlatform_Extra'}.isdisjoint(refs), 'Obsolete provider reference')
    require(all(providers[k]['behavior'] == 'classical' for k in ('GamePlatform', 'Global')),
            'Merged providers require classical rules')
    require(rules[-10:] == [
        'RULE-SET,Game_Domain,Game', 'RULE-SET,GamePlatform,Steam', 'RULE-SET,Game,Game',
        'RULE-SET,Global_Domain,GLOBAL', 'RULE-SET,China,DIRECT',
        'RULE-SET,GlobalMedia,Media,no-resolve', 'RULE-SET,Global,GLOBAL',
        'RULE-SET,ChinaIP,DIRECT', 'GEOIP,CN,DIRECT', 'MATCH,FINAL'], 'Check game, global and IP precedence')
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
        require(provider['type'] == 'http' and 'payload' not in provider, f'{name}: expected remote rules')
        if name == 'ChinaIP':
            require(behavior == 'ipcidr' and provider['url'] ==
                    'https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geoip/cn.yaml',
                    'Unexpected ChinaIP source')
            continue
        fmt = 'text' if name == 'AdBlock' else 'yaml'
        file = filename(name)
        require(provider['format'] == fmt and provider['url'] == BASE_URL + file and
                provider['path'] == './ruleset/build/' + file, f'{name}: bad location or format')
        require(provider['path'] not in paths, f'Duplicate cache path: {name}')
        paths.add(provider['path'])
        files.add(file)
        payload = (directory / file).read_bytes()
        record = lock['outputs'][file]
        require(sha256(payload).hexdigest() == record['sha256'], f'{file}: content mismatch')
        values = parse_rules(payload, name, behavior, name == 'AdBlock')
        require(len(values) == len(set(values)), f'{name}: duplicate rows')
        require(record['count'] == len(values), f'{name}: size mismatch')
        content[name] = values
    actual = {p.name for p in directory.iterdir() if not (directory != DIST and p.name == LOCK.name)}
    if directory == DIST:
        require(LEGACY <= actual, 'Missing previous subscription files')
        actual -= LEGACY
    require(files == actual == set(lock['outputs']), 'Check missing or obsolete artifacts')
    require('DOMAIN-KEYWORD,jyq.' in content['Lan'], 'Missing personal LAN keyword')
    require(not any(x.startswith('IP-') for x in content['AI']), 'Unexpected IP rule in AI')
    require(set(content['AI_Domain']).isdisjoint({'+.cloudflare.net', '+.azureedge.net',
            '+.livekit.cloud', '+.arkoselabs.com', '+.browser-intake-datadoghq.com'}),
            'Overbroad third-party AI scope')
    tested = check_routes(config, content)
    print(f'Validated {len(files)} artifacts, {len(rules)} main rules, {tested} domain probes.')


if __name__ == '__main__':
    check_outputs()
