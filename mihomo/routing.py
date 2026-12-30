"""Parsing and deterministic transformations shared by the builder and checks."""
from ipaddress import ip_network
from pathlib import Path
import re

import yaml

ROOT = Path(__file__).resolve().parent
DIST = ROOT / 'rules' / 'build'
LOCK = ROOT / 'sources.lock.json'
BASE_URL = 'https://raw.githubusercontent.com/liristy/ssrules/main/mihomo/rules/build/'
# Keep the previous subscription URLs intact until old configurations are retired.
VERSIONED = {'Media_Domain', 'Microsoft', 'GamePlatform', 'Global'}
LEGACY = {name + '.yaml' for name in VERSIONED} | {'TikTok.yaml', 'Media_Client.yaml', 'Service_Delta.yaml'}
IP_TYPES = ('IP-CIDR', 'IP-CIDR6', 'IP-ASN')
DOMAIN = re.compile(r'[\w-]+(?:\.[\w-]+)*', re.ASCII)
LOADER = getattr(yaml, 'CSafeLoader', yaml.SafeLoader)


def filename(name):
    if name == 'AdBlock':
        return 'AdBlock.txt'
    return name + ('.v2.yaml' if name in VERSIONED else '.yaml')


def load(file):
    return yaml.load(file.read_bytes(), Loader=LOADER)


def require(test, message):
    if not test:
        raise ValueError(message)


def check_domain(value):
    require(DOMAIN.fullmatch(value), f'Invalid domain: {value!r}')


def parse_rules(data, name, behavior, text=False):
    if text:
        rows = [v.strip() for v in data.decode('utf-8-sig').splitlines()
                if v.strip() and not v.lstrip().startswith('#')]
    else:
        doc = yaml.load(data, Loader=LOADER)
        require(isinstance(doc, dict) and set(doc) == {'payload'}, f'{name}: expected payload')
        rows = doc['payload']
    require(isinstance(rows, list) and rows, f'{name}: empty or invalid payload')
    for row in rows:
        require(isinstance(row, str) and row.strip() == row and row.isprintable(), f'{name}: invalid row')
        if behavior == 'domain':
            check_domain(row.removeprefix('+.'))
        elif behavior == 'classical':
            check_rule(row)
        elif behavior == 'ipcidr':
            ip_network(row)
        else:
            raise ValueError(f'{name}: unknown behavior {behavior}')
    return rows


def operands(value):
    """Split ((rule),(rule),...) without splitting nested AND, OR or NOT operands."""
    require(value.startswith('((') and value.endswith('))'), 'Expected grouped operands')
    result, depth, start = [], 0, 1
    for i in range(1, len(value) - 1):
        if value[i] == '(':
            depth += 1
        elif value[i] == ')':
            depth -= 1
            require(depth >= 0, 'Unbalanced condition')
        elif depth == 0:
            require(value[i] == ',' and value[i+1] == '(', 'Missing operand separator')
            start = i + 1
        if depth == 0 and value[i] == ')':
            require(value[i+1] in ',)', 'Unexpected text after operand')
            result.append(value[start+1:i])
    require(depth == 0 and result, 'Unbalanced condition')
    return result


def check_rule(row, depth=0):
    kind, sep, value = row.partition(',')
    require(sep and value, f'Incomplete rule: {row}')
    if kind in IP_TYPES:
        value = value.removesuffix(',no-resolve')
    if kind in ('DOMAIN', 'DOMAIN-SUFFIX'):
        check_domain(value)
    elif kind in ('IP-CIDR', 'IP-CIDR6'):
        require(ip_network(value).version == (4 if kind == 'IP-CIDR' else 6), row)
    elif kind == 'IP-ASN':
        require(value.isdecimal() and 0 < int(value) < 2**32, row)
    elif kind in ('DOMAIN-KEYWORD', 'PROCESS-NAME', 'PROCESS-NAME-REGEX'):
        require(',' not in value, row)
        if kind == 'PROCESS-NAME-REGEX':
            re.compile(value)
    elif kind in ('AND', 'OR', 'NOT'):
        require(depth < 5, 'Unexpected nested condition')
        parts = operands(value)
        require(len(parts) == 1 if kind == 'NOT' else len(parts) >= 2, f'Invalid {kind} operands')
        for child in parts:
            check_rule(child, depth + 1)
    elif depth and kind == 'NETWORK':
        require(value in ('UDP', 'TCP'), row)
    elif depth and kind == 'DST-PORT':
        require(value.isdecimal() and 0 < int(value) <= 65535, row)
    else:
        raise ValueError(f'Unsupported rule type: {kind}')


def unique(rows):
    return list(dict.fromkeys(rows))


def split_rules(rows):
    domains, other = [], []
    for row in rows:
        kind, value = row.split(',', 1)
        if kind == 'DOMAIN':
            domains.append(value)
        elif kind == 'DOMAIN-SUFFIX':
            domains.append('+.' + value)
        else:
            other.append(row)
    return unique(domains), unique(other)


def as_rule(entry):
    return 'DOMAIN-SUFFIX,' + entry[2:] if entry.startswith('+.') else 'DOMAIN,' + entry


def within(host, parent):
    return host == parent or host.endswith('.' + parent)


def domain_hits(entries, host):
    labels = host.lower().rstrip('.').split('.')
    return ('.'.join(labels) in entries or
            any('+.' + '.'.join(labels[i:]) in entries for i in range(len(labels))))


def any_rule(rows):
    require(rows, 'Expected a nonempty rule group')
    return rows[0] if len(rows) == 1 else 'OR,(' + ','.join(f'({x})' for x in rows) + ')'


def except_rules(rule, holes):
    guards = ''.join(f',(NOT,(({hole})))' for hole in holes)
    return f'AND,(({rule}){guards})' if guards else rule


def subtract_domains(entries, exclusions, residual):
    """Subtract whole subtrees directly. Emit only the remaining part of a wider block."""
    kept = []
    for entry in entries:
        root = entry.removeprefix('+.').lower()
        if any(within(root, target) for target in exclusions['suffix']):
            continue
        if not entry.startswith('+.'):
            if root not in exclusions['exact']:
                kept.append(entry)
            continue
        holes = []
        for mode, kind in [('exact', 'DOMAIN'), ('suffix', 'DOMAIN-SUFFIX')]:
            holes.extend(f'{kind},{host}' for host in exclusions[mode] if within(host, root))
        if holes:
            residual.append(except_rules(f'DOMAIN-SUFFIX,{root}', holes))
        else:
            kept.append(entry)
    return kept


def compile_blocks(upstream, policy):
    exclusions = policy['block_exclusions']
    require(set(exclusions) == {'exact', 'suffix'}, 'Invalid block_exclusions')
    for values in exclusions.values():
        require(isinstance(values, list) and values == unique(values), 'Invalid exclusion list')
        for host in values:
            check_domain(host)
            require(host == host.lower(), 'Use lowercase exclusion names')
    residual = []
    out = {}
    subtrees = [f'DOMAIN-SUFFIX,{host}' for host in exclusions['suffix']]
    for name, rows in [('Privacy', upstream['Privacy']),
                       ('Block', policy['block'] + upstream['Hijacking'])]:
        domains, other = split_rules(rows)
        for i, rule in enumerate(other):
            kind, value = rule.split(',', 1)
            require(kind in ('DOMAIN-KEYWORD', 'IP-CIDR', 'IP-CIDR6'), f'{name}: review {rule}')
            if kind == 'DOMAIN-KEYWORD':
                require(not any(value.lower() in h for hosts in exclusions.values() for h in hosts),
                        f'{name}: exclusion conflicts with {rule}')
                # Any subdomain label can contain a blocked keyword, e.g. analytics.segment.io.
                other[i] = except_rules(rule, subtrees)
        # Privacy is also a DNS input. Do not silently move new domain rules out of it.
        require(name != 'Privacy' or not domains, 'Review changed Privacy domain format')
        out[name] = [as_rule(x) for x in subtract_domains(domains, exclusions, residual)] + other
    for name in ('AdBlock', 'Privacy_Domain'):
        out[name] = subtract_domains(upstream[name], exclusions, residual)
    out['Block'].extend(residual)
    return out


def loopback_guard(port):
    require(type(port) is int and 1 <= port <= 65535, 'Invalid mixed-port for LoopbackGuard')
    return [f'AND,((DST-PORT,{port}),(IP-CIDR,127.0.0.1/32))',
            f'AND,((DST-PORT,{port}),(IP-CIDR6,::1/128))']


def emby_conditions(keywords):
    require(isinstance(keywords, list) and keywords and
            all(isinstance(x, str) and x and x.strip() == x and not re.search(r'[,()]', x)
                for x in keywords), 'Invalid emby_keywords')
    return ['DOMAIN-KEYWORD,' + x for x in unique(keywords)]


def compile_media(source, policy, emby):
    # Filter shared parents before restoring individual streaming hosts.
    shared = policy['media_exclude']
    media = []
    for row in source:
        if any((x.startswith('+.') and within(row.removeprefix('+.'), x[2:])) or x == row
               for x in shared):
            continue
        media.append(row)
    for x in shared:
        require(not domain_hits(set(media), x.removeprefix('+.')), f'Wider media parent covers {x}')
    exact = policy['media_exclude_exact']
    for host in exact:
        check_domain(host)
        require(host == host.lower(), 'Use lowercase media exclusions')
    residual = []
    domains = subtract_domains(media + policy['media_domains'],
                               {'exact': exact, 'suffix': []}, residual)
    # TikTok wins over Emby. Other media clients and partial suffixes must yield to Emby.
    require(all(x.startswith(('DOMAIN,', 'DOMAIN-SUFFIX,', 'DOMAIN-KEYWORD,', 'PROCESS-NAME,'))
                for x in policy['tiktok']), 'Review TikTok no-resolve behavior')
    clients = any_rule(policy['media_clients'])
    extra = policy['tiktok'] + [except_rules(x, emby) for x in residual + [clients]]
    return domains, extra


def compile_microsoft(source, games):
    domains, other = split_rules(source)
    # A keyword can appear in any subdomain, and OneDrive can access any hostname.
    require(all(x.startswith(('DOMAIN-KEYWORD,', 'PROCESS-NAME,')) for x in other),
            'Review new Microsoft match type')
    games = unique(games)
    for entry in games:
        check_domain(entry.removeprefix('+.'))
        require(entry == entry.lower(), 'Use lowercase gaming domains')
    exclusions = {'exact': [x for x in games if not x.startswith('+.')],
                  'suffix': [x[2:] for x in games if x.startswith('+.')]}
    residual = []
    kept = subtract_domains(domains, exclusions, residual)
    if other:
        residual.append(except_rules(any_rule(other), [any_rule([as_rule(x) for x in games])]))
    return [as_rule(x) for x in kept] + residual


def compile_global(rules, domains, services):
    # Keep the upstream IP lookup behavior. Only the appended service IP rules were no-resolve.
    covered = set(rules) | {as_rule(x) for x in domains}
    merged = list(rules)
    for row in services:
        if row in covered:
            continue
        if row.partition(',')[0] in IP_TYPES:
            row = row.removesuffix(',no-resolve') + ',no-resolve'
        merged.append(row)
    return unique(merged)


def compile_rules(upstream, policy, mixed_port):
    out = dict(upstream)
    out.update(compile_blocks(upstream, policy))
    out.pop('Hijacking')
    out['LoopbackGuard'] = loopback_guard(mixed_port)
    out['Lan'] = policy['lan'] + upstream['Lan']
    out['Hijacking_DNS'] = policy['hijacking_dns']
    out['ProxyRevise'] = policy['proxy_revise']
    out['Download_Domain'], out['Download'] = split_rules(
        policy['download'] + out.pop('Game_Download') + upstream['Download'])
    gemini, extra = split_rules(out.pop('Gemini'))
    out['AI_Domain'] = policy['ai_domains'] + gemini
    out['AI'] = policy['ai_processes'] + extra
    out['Application_CN'] = policy['windows']
    out['Emby'] = emby_conditions(policy['emby_keywords'])
    out['Media_Domain'], out['Media_Extra'] = compile_media(
        out.pop('GlobalMedia_Domain'), policy, out['Emby'])

    # The hand-picked platform classification is stable. Unknown new titles stay in Game.
    platforms = policy['platforms']
    platform_rules = [as_rule(x) for x in platforms]
    require(set(platform_rules) <= set(upstream['Game']), 'Game removed a platform rule, review classification')
    out['GamePlatform'] = platform_rules + ['DOMAIN-KEYWORD,' + x for x in policy['platform_keywords']]
    # Microsoft's original exceptions are domain-only, even when a platform keyword matches.
    out['Game_Domain'] = policy['game_domains']
    out['Microsoft'] = compile_microsoft(upstream['Microsoft'], platforms + out['Game_Domain'])
    selected = set(out['GamePlatform'])
    selected.update(as_rule(x) for x in out['Game_Domain'])
    out['Game'] = [x for x in upstream['Game'] if x not in selected]
    out['Global'] = compile_global(upstream['Global'], upstream['Global_Domain'], policy['services'])
    return {key: unique(rows) for key, rows in out.items()}
