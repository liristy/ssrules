"""Parsing and deterministic transformations shared by the builder and checks."""
from ipaddress import ip_network
from pathlib import Path
import re

import yaml

ROOT = Path(__file__).resolve().parent
DIST = ROOT / 'rules' / 'build'
LOCK = ROOT / 'sources.lock.json'
BASE_URL = 'https://raw.githubusercontent.com/liristy/ssrules/dev/mihomo/rules/build/'
DOMAIN = re.compile(r'[\w-]+(?:\.[\w-]+)*', re.ASCII)
LOADER = getattr(yaml, 'CSafeLoader', yaml.SafeLoader)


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


def check_rule(row):
    kind, sep, value = row.partition(',')
    require(sep and value, f'Incomplete rule: {row}')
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
    elif kind == 'AND':
        # Only local process/loopback conditions and generated domain restrictions.
        require(re.fullmatch(
            r'\(\(PROCESS-NAME,Claude\.exe\),\(NETWORK,UDP\),\(DST-PORT,123\)\)'
            r'|\(\(DST-PORT,\d+\),\(IP-CIDR6?,[0-9a-f.:]+/\d+\)\)'
            r'|\(\(DOMAIN-(?:SUFFIX|KEYWORD),[\w.-]+\)(?:,\(NOT,\(\(DOMAIN(?:-SUFFIX)?,[\w.-]+\)\)\))+\)',
            value), f'Unsupported condition: {row}')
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


def except_domains(rule, holes):
    guards = ''.join(f',(NOT,(({hole})))' for hole in holes)
    return f'AND,(({rule}){guards})' if guards else rule


def subtract_blocks(entries, exclusions, residual):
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
            residual.append(except_domains(f'DOMAIN-SUFFIX,{root}', holes))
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
                other[i] = except_domains(rule, subtrees)
        # Privacy is also a DNS input. Do not silently move new domain rules out of it.
        require(name != 'Privacy' or not domains, 'Review changed Privacy domain format')
        out[name] = [as_rule(x) for x in subtract_blocks(domains, exclusions, residual)] + other
    for name in ('AdBlock', 'Privacy_Domain'):
        out[name] = subtract_blocks(upstream[name], exclusions, residual)
    out['Block'].extend(residual)
    return out


def compile_rules(upstream, policy, providers):
    out = dict(upstream)
    out.update(compile_blocks(upstream, policy))
    out.pop('Hijacking')
    out['Lan'] = policy['lan'] + upstream['Lan']
    out['Download_Domain'], out['Download'] = split_rules(
        policy['download'] + out.pop('Game_Download') + upstream['Download'])
    gemini, extra = split_rules(out.pop('Gemini'))
    out['AI_Domain'] = policy['ai_domains'] + gemini
    out['AI'] = policy['ai_processes'] + extra
    out['Application_CN'] = policy['windows']
    out['TikTok'] = policy['tiktok']

    # Filter shared parents before restoring individual streaming hosts.
    shared = policy['media_exclude']
    media = []
    for row in out.pop('GlobalMedia_Domain'):
        if any((x.startswith('+.') and within(row.removeprefix('+.'), x[2:])) or x == row
               for x in shared):
            continue
        media.append(row)
    for x in shared:
        require(not domain_hits(set(media), x.removeprefix('+.')), f'Wider media parent covers {x}')
    out['Media_Domain'] = media + policy['media_domains']
    out['Media_Client'] = policy['media_clients']

    # The hand-picked platform classification is stable. Unknown new titles stay in Game.
    platforms = policy['platforms']
    selected = {as_rule(x) for x in platforms}
    require(selected <= set(upstream['Game']), 'Game removed a platform rule, review classification')
    out['GamePlatform'] = platforms
    selected.update(as_rule(x) for x in providers['Game_Domain']['payload'])
    selected.update(providers['GamePlatform_Extra']['payload'])
    out['Game'] = [x for x in upstream['Game'] if x not in selected]
    previous = set(upstream['Global']) | {as_rule(x) for x in upstream['Global_Domain']}
    out['Service_Delta'] = [x for x in policy['services'] if x not in previous]
    return {key: unique(rows) for key, rows in out.items()}
