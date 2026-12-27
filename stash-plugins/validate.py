"""Static checks and fixture tests; does not claim to run the Stash app."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import yaml
from build import (Builder, LEGACY_QUIC_RULES, requires_quic, sections, RUNTIME_URL,
                   MAX_BODY_BYTES, NATIVE_HTTP_SECTIONS)
from fetch_dependencies import WEATHERKIT_HASHES, WEATHERKIT_MODULE, WEATHERKIT_RELEASE, selected_plugins

ROOT = Path(__file__).resolve().parent
core_path = ROOT.parent / 'stash_plugins.stoverride'
core = yaml.safe_load(core_path.read_text(encoding='utf-8'))
data = json.loads((ROOT / 'validation-input.json').read_text(encoding='utf-8'))
report = json.loads((ROOT / 'report.json').read_text(encoding='utf-8'))
locations = json.loads((ROOT / 'locations.json').read_text(encoding='utf-8'))
config_text = (ROOT.parent / 'loon_config.conf').read_text(encoding='utf-8-sig')
assert report['counts']['plugins'] == len(selected_plugins(config_text))
assert report['counts']['rules'] == len(core['rules'])
assert report['source_counts']['rules'] == len(data['rules'])
assert report['profile'] == 'weather-google-httpdns'
assert core['name'] == 'Stash 功能增强'
expected = {'Block_HTTPDNS.lpx', 'Google.lpx', 'iRingo.WeatherKit.lpx'}
assert {row['file'] for row in report['sources']} == expected
assert any(row['url'] == WEATHERKIT_MODULE and row['sha256'] == WEATHERKIT_HASHES[WEATHERKIT_MODULE]
           for row in report['sources'])
assert {f.name for f in (ROOT / 'sources').glob('*.lpx')} == expected
assert all(loc.rsplit(':', 1)[0] in expected for rows in locations.values() for loc in rows)
assert set(core['http']) == {'mitm', 'url-rewrite', 'script'}

def selected(section):
    rows = data['rules'] if section == 'rules' else data['http'][section]
    assert len(rows) == len(locations.get(section, [])), section
    return rows

assert core['rules'] == selected('rules')
for key in NATIVE_HTTP_SECTIONS:
    assert core['http'].get(key, []) == selected(key), key
    assert report['counts'].get(key, 0) == len(core['http'].get(key, []))
assert {'DOMAIN-KEYWORD,httpdns,REJECT','DOMAIN-KEYWORD,httpsdns,REJECT'} <= set(core['rules'])
apple_quic = [r for r in core['rules'] if 'IP-ASN,714,' in r and 'PROTOCOL,QUIC' in r]
assert len(apple_quic) == 1 and 'NOT,((DOMAIN,mask-api.icloud.com))' in apple_quic[0]
assert any('httpdns' in row and row.endswith(' - reject') for row in core['http']['url-rewrite'])
redirects = [row for row in core['http']['url-rewrite'] if row.endswith(' 307')]
assert len(redirects) == 2
for source, target in [('https://www.google.cn/', 'https://www.google.com'),
                       ('https://maps.google.cn/', 'https://maps.google.com')]:
    assert any(re.search(row.split()[0], source) and row.split()[1] == target for row in redirects)
assert {'weatherkit.apple.com', 'www.google.cn'} <= set(core['http']['mitm'])
assert core['http']['mitm'] == data['http']['mitm']
assert sum(loc.startswith('Block_HTTPDNS.lpx:') for loc in locations['url-rewrite']) >= 6
assert {loc.split(':')[0] for loc in locations['script']} == {'iRingo.WeatherKit.lpx'}
assert {loc.split(':')[0] for loc in locations['url-rewrite']} == {'Block_HTTPDNS.lpx', 'Google.lpx'}
assert not {'app.bilibili.com', 'api.weibo.cn', 'www.youtube.com'} & set(core['http']['mitm'])
assert not set(LEGACY_QUIC_RULES) & set(core['rules'])

exclusions = []
for _, line in sections(config_text).get('mitm', []):
    if line.lower().startswith('hostname'):
        exclusions.extend(x.strip() for x in line.split('=', 1)[1].split(',') if x.strip().startswith('-'))
exclusions = list(dict.fromkeys(exclusions))
assert data['http']['mitm'][:len(exclusions)] == exclusions
assert core['http']['mitm'][:len(exclusions)] == exclusions
assert 'ca' not in data['http'] and 'ca-passphrase' not in data['http']
assert 'proxy-groups' not in data and 'dns' not in data
assert not any(rule.startswith(('MATCH,', 'FINAL,')) for rule in data['rules'])
assert not set(LEGACY_QUIC_RULES) & set(data['rules'])
# A DIRECT exception must survive before a broader blocking rule. Conversely,
# a later exception already hidden by that blocking rule must not change routing.
fixture = [
    'DOMAIN,keep.example.com,DIRECT',
    'DOMAIN-SUFFIX,example.com,REJECT',
    'DOMAIN,late.example.com,DIRECT',
    'DOMAIN-SUFFIX,ads.example.com,REJECT',
    'DOMAIN-SUFFIX,otherexample.com,DIRECT',
    'DOMAIN-KEYWORD,tracker,REJECT',
    'DOMAIN-SUFFIX,tracker.test,DIRECT',
    'DOMAIN,independent.test,DIRECT',
]
builder = Builder()
assert set(builder.dependencies) == set(WEATHERKIT_HASHES) - {WEATHERKIT_MODULE}
for url, item in builder.dependencies.items():
    script = (ROOT / item['file']).read_text(encoding='utf-8').encode()
    assert len(script) == item['bytes'] and sha256(script).hexdigest() == WEATHERKIT_HASHES[url]
builder.data['rules'] = fixture[:]
builder.locations['rules'] = [f'fixture:{i}' for i in range(len(fixture))]
builder.deduplicate_rules()

def route(rules, domain):
    for rule in rules:
        kind, value, policy = rule.split(',')
        if ((kind == 'DOMAIN' and domain == value)
                or (kind == 'DOMAIN-SUFFIX' and (domain == value or domain.endswith('.' + value)))
                or (kind == 'DOMAIN-KEYWORD' and value in domain)):
            return policy
    return None

for domain in ['keep.example.com', 'late.example.com', 'example.com', 'a.ads.example.com',
               'otherexample.com', 'a.otherexample.com', 'tracker.test', 'independent.test', 'unmatched.test']:
    assert route(fixture, domain) == route(builder.data['rules'], domain), domain
assert 'DOMAIN,keep.example.com,DIRECT' in builder.data['rules']
assert len(builder.data['rules']) == 5
assert requires_quic('AND,((DOMAIN-SUFFIX,example.com),(PROTOCOL,QUIC))')
assert not requires_quic('OR,((DOMAIN-SUFFIX,example.com),(PROTOCOL,QUIC))')
assert not requires_quic('NOT,((PROTOCOL,QUIC))')
builder.data['rules'] = ['IP-CIDR,1.2.3.4/32,REJECT,no-resolve', 'IP-CIDR,1.2.3.4/32,REJECT']
builder.locations['rules'] = ['fixture:1', 'fixture:2']
builder.deduplicate_rules()
assert len(builder.data['rules']) == 2
for section in ['url-rewrite', 'header-rewrite', 'body-rewrite', 'mock', 'script']:
    for row in data['http'][section]:
        pattern = row['match'] if isinstance(row, dict) else row.split()[0]
        re.compile(pattern)
for host in data['http']['mitm']:
    assert re.fullmatch(r'-?[a-zA-Z0-9.*?:_-]+', host), host
for mock in data['http']['mock']:
    if 'base64' in mock:
        base64.b64decode(mock['base64'], validate=True)
    elif mock.get('headers', {}).get('Content-Type') == 'application/json':
        json.loads(mock['text'])
assert all('Weather.Provider=ColorfulClouds' in row['argument'] for row in data['http']['script'])
assert '-weather-data.apple.com' in data['http']['mitm']
providers = core['script-providers']
scripts = core['http']['script']
assert report['counts']['script'] == len(scripts)
assert report['counts']['providers'] == len(providers)
assert 0 < len(scripts) <= 1024
assert set(providers) == {entry['name'] for entry in scripts}
assert len(scripts) == 6 and all(name.startswith('Apple天气增强') for name in providers)
assert len({provider['url'] for provider in providers.values()}) == 2
assert all('weatherkit' in row['match'] for row in scripts)
assert all(not name.startswith(('loon-', 'ssrules-')) for name in providers)
for entry in scripts:
    assert entry['timeout'] <= 10
    if entry.get('require-body'):
        assert 0 < entry['max-size'] <= MAX_BODY_BYTES
for name, provider in providers.items():
    assert 'payload' not in provider
    assert provider['url'].startswith(RUNTIME_URL)
    filename = provider['url'][len(RUNTIME_URL):]
    assert '/' not in filename and '\\' not in filename
    assert not filename.startswith(('loon-', 'ssrules-')), filename
    runtime = ROOT / 'runtime' / filename
    original_name = filename.rsplit('-', 1)[0]
    assert runtime.read_text(encoding='utf-8') == data['script-providers'][original_name]['payload']
def script_identity(entry):
    return json.dumps({key: value for key, value in entry.items() if key not in ('name', 'timeout', 'max-size')}, sort_keys=True)
assert [script_identity(row) for row in scripts] == [script_identity(row) for row in selected('script')]
for published, original in zip(scripts, selected('script')):
    assert providers[published['name']]['url'].rsplit('/', 1)[1].rsplit('-', 1)[0] == original['name']
    source = WEATHERKIT_RELEASE + published['type'] + '.bundle.js'
    assert data['script-providers'][original['name']]['payload'].startswith('// Original source: ' + source + '\n')
assert len(scripts) == len({script_identity(row) for row in scripts})
(ROOT / 'validation-input.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
subprocess.run(['node', str(ROOT / 'validate.mjs')], check=True)
subprocess.run(['node', str(ROOT / 'test_substore.mjs')], input=json.dumps(core, ensure_ascii=False), encoding='utf-8', check=True)
print('HTTPDNS, Google redirects, WeatherKit, MITM exclusions, rule ordering and runtime integrity OK.')
