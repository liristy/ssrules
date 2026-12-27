"""Build one Stash override with native rewrites and external script providers.

Requires PyYAML. Unknown syntax fails the build instead of silently losing rules.
"""
from collections import Counter
import csv
from fnmatch import fnmatchcase
from hashlib import sha256
import json
from pathlib import Path
import re
import urllib.parse
import yaml
from fetch_dependencies import WEATHERKIT_RELEASE, selected_plugins

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
OUTPUT = PROJECT / 'stash_plugins.stoverride'
LEGACY_QUIC_RULES = [
    'PROTOCOL,QUIC,REJECT,no-track',
    'AND,((NETWORK,UDP),(DST-PORT,443)),REJECT,no-track',
]
RUNTIME_URL = 'https://raw.githubusercontent.com/liristy/ssrules/dev/stash-plugins/runtime/'
MAX_BODY_BYTES = 256 * 1024
NATIVE_HTTP_SECTIONS = ('url-rewrite', 'header-rewrite', 'body-rewrite', 'mock')
WEATHERKIT_LABELS = {
    'api.v1.availability.response': '天气可用性响应',
    'api.v1.airQualityScale.request': '空气质量等级请求',
    'api.v1.weatherAlerts.html.request': '天气预警详情请求',
    'api.v1.weatherAlerts.api.request': '天气预警坐标请求',
    'api.v2.weather.response': '天气响应 v2',
    'api.v3.weather.response': '天气响应 v3',
}

STASH_JSON_DEL_MAX_PATHS = 8
STASH_NATIVE_JSON_PATH = re.compile(
    r'[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*|\[\d+\])*'
)


def normalize_json_path(raw):
    """Normalize Loon's optional JSONPath root before emitting a Stash path."""
    if not isinstance(raw, str) or not raw:
        raise ValueError('Invalid upstream JSON path: ' + repr(raw))
    normalized = raw.removeprefix('$.').removeprefix('.')
    if not normalized or any(c.isspace() for c in normalized):
        raise ValueError('Invalid upstream JSON path: ' + repr(raw))
    return normalized


def stash_json_delete_path(raw):
    """Return (native path, jq path), with exactly one non-None.

    Stash native JSON paths cannot safely express dotted keys beginning with a
    digit. jq bracket access keeps the original key rather than silently
    dropping it or passing an invalid expression to the Stash core.
    """
    path = normalize_json_path(raw)
    if STASH_NATIVE_JSON_PATH.fullmatch(path):
        return path, None
    # Only normalize plain dotted object keys here. Array/quoted paths have
    # different semantics and must be reviewed before introducing a converter.
    segments = path.split('.')
    if not all(re.fullmatch(r'[A-Za-z0-9_$]+', part) for part in segments):
        raise ValueError('Unsupported upstream JSON deletion path: ' + repr(raw))
    jq_path = ''.join(
        '.' + part if re.fullmatch(r'[A-Za-z_$][A-Za-z0-9_$]*', part)
        else '[' + json.dumps(part, ensure_ascii=False) + ']'
        for part in segments
    )
    return None, jq_path



def flatten_jq_source(source):
    """Inline a multiline jq file without turning its # comments into code."""
    cleaned = []
    for line in source.splitlines():
        quoted, escaped, kept = False, False, []
        for char in line:
            if escaped:
                kept.append(char)
                escaped = False
            elif char == '\\' and quoted:
                kept.append(char)
                escaped = True
            elif char == '"':
                kept.append(char)
                quoted = not quoted
            elif char == '#' and not quoted:
                break
            else:
                kept.append(char)
        stripped = ''.join(kept).strip()
        if stripped:
            cleaned.append(stripped)
    return ' '.join(cleaned)


def needs_http(rule):
    return bool(re.search(r'(?:^|\()(?:URL-REGEX|USER-AGENT),', rule))


def literal_url_hosts(pattern):
    """Prove a finite host list for simple anchored URL patterns; otherwise abstain."""
    pattern = pattern.removeprefix('(?i)')
    depth, in_class, escaped = 0, False, False
    for char in pattern:
        if escaped:
            escaped = False
        elif char == '\\':
            escaped = True
        elif char == '[':
            in_class = True
        elif char == ']' and in_class:
            in_class = False
        elif not in_class:
            if char == '(':
                depth += 1
            elif char == ')':
                depth -= 1
            elif char == '|' and depth == 0:
                return None
    pattern = pattern.replace(r'\/', '/')
    prefix = re.match(r'^\^https?\??://', pattern)
    if not prefix:
        return None
    authority, slash, _ = pattern[prefix.end():].partition('/')
    if not slash:
        return None
    pending, hosts = [authority], []
    while pending:
        value = pending.pop()
        group = re.search(r'\((?:\?:)?([a-zA-Z0-9|-]+)\)', value)
        if group:
            pending.extend(value[:group.start()] + part + value[group.end():] for part in group[1].split('|'))
            if len(pending) + len(hosts) > 64:
                return None
            continue
        # An unescaped dot, optional port, character class, or other regex means
        # we cannot safely enumerate every host, so retain the source wildcard.
        if not re.fullmatch(r'[a-zA-Z0-9-]+(?:\\\.[a-zA-Z0-9-]+)+', value):
            return None
        hosts.append(value.replace(r'\.', '.').lower())
    return sorted(set(hosts))


def narrow_mitm(entries):
    hosts = entries.get('mitm', [])
    if any(needs_http(rule) for rule in entries.get('rules', [])):
        return hosts
    patterns = [row['match'] if isinstance(row, dict) else row.split()[0]
                for key in (*NATIVE_HTTP_SECTIONS, 'script') for row in entries.get(key, [])]
    if not patterns:
        return hosts
    required = set()
    for pattern in patterns:
        resolved = literal_url_hosts(pattern)
        if resolved is None:
            return hosts
        required.update(resolved)
    result = []
    for host in hosts:
        if not host.startswith('-') and '*' in host:
            matched = sorted(value for value in required if fnmatchcase(value, host.lower()))
            # Keep unmatched host entries rather than guessing they are obsolete.
            result.extend(matched or [host])
        else:
            result.append(host)
    return list(dict.fromkeys(result))


def sections(text):
    result = {}
    section = ''
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith(('#', ';', '//')):
            continue
        if re.fullmatch(r'\[[\w ]+\]', line):
            section = line[1:-1].lower()
            continue
        result.setdefault(section, []).append((number, line))
    return result


def unquote(value):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def scalar(value):
    value = unquote(value.strip())
    if value in ('true', 'false'):
        return value == 'true'
    return value


def rule_parts(rule):
    """Separate the policy/options from the right; regexes may contain commas."""
    condition, tail = rule.rsplit(',', 1)
    options = []
    while tail in ('no-track', 'no-resolve'):
        options.append(tail)
        condition, tail = condition.rsplit(',', 1)
    return condition, tail, options


def requires_quic(condition):
    """Prove that a logical condition requires QUIC; unknown leaves stay opaque."""
    if condition == 'PROTOCOL,QUIC':
        return True
    kind, _, body = condition.partition(',')
    if kind not in ('AND', 'OR') or not body.startswith('((') or not body.endswith('))'):
        return False
    children, depth, start = [], 0, 0
    inner = body[1:-1]
    for index, char in enumerate(inner):
        if char == '(':
            if depth == 0:
                start = index + 1
            depth += 1
        elif char == ')':
            depth -= 1
            if depth == 0:
                children.append(inner[start:index])
        elif depth == 0 and char != ',':
            return False
        if depth < 0:
            return False
    if depth or not children:
        return False
    proofs = [requires_quic(child) for child in children]
    return any(proofs) if kind == 'AND' else all(proofs)


class Literal(str):
    pass


class Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


Dumper.add_representer(Literal, lambda d, s: d.represent_scalar('tag:yaml.org,2002:str', s, style='|'))


class Builder:
    def __init__(self):
        self.dependencies = json.loads((ROOT / 'dependencies.json').read_text(encoding='utf-8'))
        self.data = {
            'name': 'Stash 功能增强',
            'desc': '苹果天气增强、Google 跳转与 HTTPDNS 拦截。',
            'date': '2026-09-16',
            'rules': [],
            'http': {'force-http-engine': ['*:80'], 'mitm': [], 'url-rewrite': [], 'header-rewrite': [], 'body-rewrite': [], 'mock': [], 'script': []},
            'script-providers': {},
        }
        self.seen = {}
        self.duplicates = Counter()
        self.notes = []
        self.sources = []
        self.locations = {}
        self.defaults = {}
        self.source = ''
        self.line = 0
        self.shadowed_rules = []
        self.plugin_names = {}
        self.script_labels = {}

    def note(self, message):
        self.notes.append({'source': self.source, 'line': self.line, 'message': message})

    def deduplicate_rules(self):
        """Keep first-match behavior; only remove provably unreachable entries."""
        retained, locations, conditions = [], [], {}
        domains, suffixes, keywords = {}, {}, {}
        quic = None
        for rule, location in zip(self.data['rules'], self.locations['rules']):
            condition, _, options = rule_parts(rule)
            kind, _, value = condition.partition(',')
            if kind in ('DOMAIN', 'DOMAIN-SUFFIX'):
                value = value.lower()
                condition = kind + ',' + value
            # no-track changes logging, not matching; no-resolve can change matching.
            key = (condition, 'no-resolve' in options)
            covering = conditions.get(key)
            reason = '相同匹配条件，保留先匹配规则'
            if covering is None and quic is not None and requires_quic(condition):
                covering, reason = quic, '已被前面的全局 QUIC 屏蔽覆盖'
            if covering is None and kind in ('DOMAIN', 'DOMAIN-SUFFIX', 'DOMAIN-KEYWORD'):
                # A previous keyword matching part of a later keyword/domain
                # necessarily matches every connection that the later rule does.
                covering = next((r for keyword, r in keywords.items() if keyword in value), None)
                if covering is None and kind in ('DOMAIN', 'DOMAIN-SUFFIX'):
                    covering = next((r for suffix, r in suffixes.items() if value == suffix or value.endswith('.' + suffix)), None)
                if covering is None and kind == 'DOMAIN':
                    covering = domains.get(value)
                reason = '匹配范围已被前面的域名规则完全覆盖'
            if covering is not None:
                self.shadowed_rules.append({'source': location, 'removed': rule, 'retained': covering, 'reason': reason})
                continue
            retained.append(rule)
            locations.append(location)
            conditions[key] = rule
            if condition == 'PROTOCOL,QUIC':
                quic = rule
            if kind == 'DOMAIN':
                domains[value] = rule
            elif kind == 'DOMAIN-SUFFIX':
                suffixes[value] = rule
            elif kind == 'DOMAIN-KEYWORD':
                keywords[value] = rule
        self.data['rules'] = retained
        self.locations['rules'] = locations

    def add(self, section, entry):
        key = json.dumps(entry, sort_keys=True, ensure_ascii=False)
        seen = self.seen.setdefault(section, set())
        if key in seen:
            self.duplicates[section] += 1
            return
        seen.add(key)
        target = self.data['rules'] if section == 'rules' else self.data['http'][section]
        target.append(entry)
        self.locations.setdefault(section, []).append(f'{self.source}:{self.line}')

    def export_combined(self):
        """Merge all enabled features while keeping script code externally hosted."""
        full = self.data
        # Build-time validation only. This file is ignored by Git and never imported.
        (ROOT / 'validation-input.json').write_text(json.dumps(full, ensure_ascii=False), encoding='utf-8')
        core = {
            'name': full['name'],
            'desc': full['desc'],
            'date': full['date'],
            'rules': full['rules'],
            'http': {
                'mitm': full['http']['mitm'],
                **{k: full['http'][k] for k in NATIVE_HTTP_SECTIONS if full['http'][k]},
                'script': [dict(entry) for entry in full['http']['script']],
            },
            'script-providers': {},
        }
        runtime_files = {}
        for entry in core['http']['script']:
            entry['timeout'] = min(entry.get('timeout', 10), 10)
            if entry.get('require-body'):
                entry['max-size'] = min(entry.get('max-size', MAX_BODY_BYTES) or MAX_BODY_BYTES, MAX_BODY_BYTES)
            name = entry['name']
            payload = str(full['script-providers'][name]['payload'])
            digest = sha256(payload.encode()).hexdigest()[:12]
            runtime_name = name + '-' + digest + '.js'
            runtime_files[runtime_name] = payload
            provider = {'url': RUNTIME_URL + runtime_name, 'interval': 86400}
            label = self.script_labels[(name, entry['type'], entry['match'])]
            display_name, suffix = label, 2
            while display_name in core['script-providers'] and core['script-providers'][display_name] != provider:
                display_name = f'{label} ({suffix})'
                suffix += 1
            entry['name'] = display_name
            core['script-providers'][display_name] = provider
        assert len(core['http']['script']) <= 1024, 'Script bindings exceeded Stash full-import safety limit'
        runtime_dir = ROOT / 'runtime'
        runtime_dir.mkdir(exist_ok=True)
        for name, payload in runtime_files.items():
            (runtime_dir / name).write_text(payload, encoding='utf-8', newline='\n')
        self.data = core

    def provider(self, url):
        entry = self.dependencies[url]
        if 'error' in entry:
            raise ValueError(f'Dependency download failed: {url}: {entry}')
        name = Path(urllib.parse.urlparse(url).path).stem + '-' + sha256(url.encode()).hexdigest()[:8]
        providers = self.data['script-providers']
        if name not in providers:
            script = (ROOT / entry['file']).read_text(encoding='utf-8-sig')
            # Surge's abort result is not a Stash response field.
            script = script.replace('$done({abort:!0})', '$done()')
            prefix = '// Original source: ' + url + '\n'
            if '$utils.ungzip' in script:
                license_text = (ROOT / 'scripts/fflate-LICENSE.txt').read_text(encoding='utf-8')
                fflate = (ROOT / 'scripts/fflate-0.8.2.js').read_text(encoding='utf-8')
                prefix += '/* fflate 0.8.2 — gzip adapter for Stash\n' + license_text + '\n*/\n'
                prefix += fflate + '\n'
                prefix += 'var $utils = { ungzip: function (bytes) { return globalThis.fflate.gunzipSync(new Uint8Array(bytes)); } };\n'
            # Some source scripts use top-level return. An async wrapper also
            # permits await while keeping failures from breaking app traffic.
            wrapped = '(async function () {\n' + script.rstrip() + '\n}).call(globalThis).catch(function (error) { console.log(String(error)); $done({}); });\n'
            providers[name] = {'payload': Literal(prefix + wrapped)}
        return name

    def script(self, line):
        broken = 'a朴朴超市, enable={pupuicui_enable}_resource'
        if broken in line:
            line = line.replace(broken, 'app_resource')
            self.note('修复朴朴脚本 URL 正则中混入的标签和开关文本，恢复 app_resource 路径。')
        match = re.fullmatch(r'http-(request|response)\s+(\S+)\s+(.+)', line)
        if not match:
            raise ValueError('Unrecognized script: ' + line)
        kind, pattern, rest = match.groups()
        keys = list(re.finditer(r'(?:^|,\s*)([\w-]+)\s*=\s*', rest))
        options = {m[1]: rest[m.end():keys[i+1].start() if i+1 < len(keys) else len(rest)].strip() for i,m in enumerate(keys)}
        unknown = set(options) - {'script-path', 'requires-body', 'binary-body-mode', 'timeout', 'tag', 'enable', 'argument', 'max-size'}
        if unknown:
            raise ValueError('Unrecognized script options: ' + str(unknown))
        enabled = options.get('enable', 'true')
        if enabled.startswith('{'):
            key = enabled.strip('{}')
            if key not in self.defaults:
                self.note('未声明的脚本开关 ' + key + ' 按启用处理；参数交给脚本内置默认值。')
            enabled = self.defaults.get(key, True)
        if enabled in (False, 'false'):
            self.note('保留源插件默认关闭状态：' + options.get('tag', pattern))
            return
        entry = {'name': self.provider(options['script-path']), 'match': pattern, 'type': kind}
        title = self.plugin_names.get(self.source, Path(self.source).stem)
        tag = unquote(options.get('tag', '')).strip()
        app = re.sub(r'去广告$', '', title)
        function = re.sub(r'^移除', '', tag).removeprefix(app).strip()
        label = title if not tag or tag in title else f'{app} · {function or tag}'
        if options['script-path'].startswith(WEATHERKIT_RELEASE):
            label = 'Apple天气增强 · ' + WEATHERKIT_LABELS[tag.partition('WeatherKit.')[2]]
        self.script_labels.setdefault((entry['name'], kind, pattern), label)
        for old, new in [('requires-body','require-body'), ('binary-body-mode','binary-mode')]:
            if old in options:
                entry[new] = options[old].lower() in ('true', '1')
        for key in ('timeout', 'max-size'):
            if key in options:
                entry[key] = int(options[key])
        if 'argument' in options:
            raw = options['argument']
            names = re.findall(r'\{([^}]+)\}', raw)
            args = {name: self.defaults[name] for name in names if name in self.defaults}
            missing = [name for name in names if name not in self.defaults]
            if missing:
                self.note('源插件未声明参数，使用脚本自身默认值：' + ', '.join(missing))
            # WeatherKit and Tieba parse key=value; other argument consumers parse JSON.
            if 'WeatherKit/' in options['script-path'] or options['script-path'].endswith('/tieba-proto.js'):
                entry['argument'] = '&'.join(f'{k}={str(v).lower() if isinstance(v,bool) else v}' for k,v in args.items())
            else:
                entry['argument'] = json.dumps(args, ensure_ascii=False, separators=(',', ':')) if names else unquote(raw)
        self.add('script', entry)

    def rule(self, line):
        line = re.split(r'\s+//', line, maxsplit=1)[0]
        line = re.sub(r'\s*,\s*', ',', line).replace('"', '')
        # Plugin PROXY is assigned to AUTO by the user's Loon configuration.
        if line.endswith(',PROXY'):
            line = line[:-5] + 'AUTO'
            self.note('PROXY 按原 [Plugin] policy=AUTO 映射；需要基础配置含 AUTO 策略组。')
        if line.endswith(',REJECT-DICT'):
            kind, pattern, _ = line.split(',', 2)
            assert kind == 'URL-REGEX'
            self.add('url-rewrite', pattern + ' - reject-dict')
        else:
            self.add('rules', line)

    def rewrite(self, line):
        if line.startswith(('request if ', 'response if ')):
            conditional = re.fullmatch(
                r'(request|response) if \$\{url\} ~= /((?:\\.|[^/])*)/([a-z]*) then (.+)', line)
            if not conditional:
                raise ValueError(f'Ambiguous conditional rewrite at {self.source}:{self.line}: {line}')
            kind, pattern, flags, action = conditional.groups()
            if flags not in ('', 'i'):
                raise ValueError(f'Unsupported regex flags at {self.source}:{self.line}: {flags}')
            target = ('(?i)' if flags == 'i' else '') + pattern
            reject = re.fullmatch(r'(reject(?:_dict|_array|_img)?)[(](200|404)[)]', action)
            redirect = re.fullmatch(r'redirect[(](302|307),\s*"([^"\s]+)"[)]', action)
            script = re.fullmatch(r'script[(]"(https?://[^"\s]+)"(?:,\s*(\{.*\}))?[)](?: with (.+))?', action)
            jq_action = re.fullmatch(r'(request|response)[.]json[.]jq[(]"(.*)"[)]', action)
            mock = re.fullmatch(r'response[.]body[.]mock[(]"(json|text)",\s*"(.*)"(?:,\s*(200|404))?(?:,\s*(true|false))?[)]', action)
            if reject and kind == 'request':
                name, status = reject.groups()
                if name != 'reject' and status != '200':
                    raise ValueError('Unsupported reject status: ' + line)
                name = name.replace('_', '-')
                if name == 'reject' and status == '200':
                    name = 'reject-200'
                return self.rewrite(target + ' ' + name)
            if redirect and kind == 'request':
                return self.rewrite(target + ' ' + redirect[1] + ' ' + redirect[2])
            if script:
                url, argument, options = script.groups()
                options = (options or '').replace('requires_body=', 'requires-body=').replace('binary_body_mode=', 'binary-body-mode=').replace('max_size=', 'max-size=')
                options = re.sub(r'\$\{([^}]+)\}', r'{\1}', options)
                legacy = f'http-{kind} {target} script-path={url}'
                if options:
                    legacy += ', ' + options
                if argument:
                    names = re.findall(r'\$\{([^}]+)\}', argument)
                    if not names:
                        raise ValueError('Unsupported script argument: ' + line)
                    legacy += ', argument="' + '&'.join('{' + name + '}' for name in names) + '"'
                return self.script(legacy)
            # Loon v2 JSON editing maps directly to Stash's native JSON body actions.
            # Parse arguments as JSON so quoted JSON strings are not confused with
            # objects, and convert vector arguments to Stash's repeated pairs.
            json_action = re.fullmatch(r'(request|response)\.json\.(delete|replace|add)\((.*)\)', action)
            if json_action and json_action[1] == kind:
                method, arguments = json_action[2], json_action[3]
                if method == 'delete':
                    paths = json.loads(arguments)
                    paths = paths if isinstance(paths, list) else [paths]
                    if not paths:
                        raise ValueError('Empty JSON deletion paths: ' + action)
                    # The upstream Amap list includes data.920bestwishes:
                    # it is NOT valid native Stash dotted-path syntax. Keep
                    # every field, but use jq for that one escaped key.
                    # Also cap the length of each native delete expression.
                    batch = []
                    for path in paths:
                        native, jq_path = stash_json_delete_path(path)
                        if native is not None:
                            batch.append(native)
                            if len(batch) >= STASH_JSON_DEL_MAX_PATHS:
                                self.add('body-rewrite', f'{target} {kind}-json-del ' + ' '.join(batch))
                                batch = []
                            continue
                        if batch:
                            self.add('body-rewrite', f'{target} {kind}-json-del ' + ' '.join(batch))
                            batch = []
                        self.add('body-rewrite', f'{target} {kind}-jq del({jq_path})')
                        self.note('将 Stash 不支持的数字开头 JSON 键转为 jq 路径：' + path)
                    if batch:
                        self.add('body-rewrite', f'{target} {kind}-json-del ' + ' '.join(batch))
                else:
                    arguments = json.loads('[' + arguments + ']')
                    if len(arguments) != 2:
                        raise ValueError('Invalid JSON edit arguments: ' + action)
                    paths, values = arguments
                    paths = paths if isinstance(paths, list) else [paths]
                    values = values if isinstance(values, list) else [values]
                    if not paths or len(paths) != len(values):
                        raise ValueError('Mismatched JSON edit arrays: ' + action)
                    pairs = []
                    for path, value in zip(paths, values):
                        normalized = normalize_json_path(path)
                        if not STASH_NATIVE_JSON_PATH.fullmatch(normalized):
                            raise ValueError('Unsupported Stash JSON edit path: ' + repr(path))
                        literal = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
                        pairs.append(normalized + ' ' + literal)
                    self.add('body-rewrite', f'{target} {kind}-json-{method} ' + ' '.join(pairs))
                return
            body_replace = re.fullmatch(
                r'(request|response)\.body\.replace\(/((?:\\.|[^/])*)/([a-z]*),\s*("(?:\\.|[^"])*")\)', action)
            if body_replace and body_replace[1] == kind:
                pattern, flags, quoted = body_replace[2], body_replace[3], body_replace[4]
                if flags not in ('', 'i'):
                    raise ValueError('Unsupported body replace flags: ' + flags)
                raw_match = ('(?i)' if flags == 'i' else '') + pattern.replace(r'\/', '/')
                replacement = json.loads(quoted)
                if not raw_match or not replacement or any(char.isspace() for char in (raw_match + replacement)):
                    raise ValueError('Unsupported whitespace/empty body replacement: ' + action)
                self.add('body-rewrite', f'{target} {kind}-replace-regex {raw_match} {replacement}')
                return
            jq_file_action = re.fullmatch(r'(request|response)\.json\.jq_file\("(https?://[^"\s]+)"\)', action)
            if jq_file_action and jq_file_action[1] == kind:
                url = jq_file_action[2]
                filename = sha256(url.encode()).hexdigest()[:12] + '-' + Path(urllib.parse.urlparse(url).path).name
                jq_source = ROOT / 'sources' / filename
                if not jq_source.is_file():
                    raise ValueError(f'External jq file was not refreshed: {url}')
                expression = flatten_jq_source(jq_source.read_text(encoding='utf-8-sig'))
                if not expression:
                    raise ValueError('Downloaded external jq file was empty: ' + url)
                self.add('body-rewrite', f'{target} {kind}-jq {expression}')
                self.note('已内嵌最新外部 jq 文件：' + url)
                return
            header_action = re.fullmatch(
                r'(request|response)\.header\.(add|replace|delete)\("([^"]+)"(?:,\s*"([^"]*)")?\)', action)
            if header_action and header_action[1] == kind:
                operation, name, value = header_action[2], header_action[3], header_action[4]
                if not re.fullmatch(r'[A-Za-z0-9-]+', name) or (operation != 'delete' and value is None):
                    raise ValueError('Invalid header edit: ' + action)
                suffix = f'{name} {value}' if value is not None else name
                self.add('header-rewrite', f'{target} {kind}-{operation} {suffix}')
                return
            if jq_action and jq_action[1] == kind:
                expression = jq_action[2].replace(r'\"', '"')
                return self.rewrite(target + f' {kind}-body-json-jq ' + expression)
            if mock and kind == 'response':
                body = mock[2].replace(r'\"', '"')
                status = int(mock[3] or 200)
                if mock[4] == 'true':
                    # Loon binary=true supplies a base64-encoded body, commonly
                    # gRPC/protobuf responses which are not valid JSON.
                    import base64
                    base64.b64decode(body, validate=True)
                    self.add('mock', {'match': target, 'status-code': status, 'base64': body,
                                      'headers': {'Content-Type': 'application/grpc', 'grpc-status': '0'}})
                else:
                    if mock[1] == 'json':
                        json.loads(body)
                    self.add('mock', {'match': target, 'status-code': status, 'text': body,
                                      'headers': {'Content-Type': 'application/json' if mock[1] == 'json' else 'text/plain; charset=utf-8'}})
                return
            raise ValueError(f'Unsupported selected conditional rewrite at {self.source}:{self.line}: {line}')
        if r'res\.kfc\.com.\cn' in line:
            line = line.replace(r'res\.kfc\.com.\cn', r'res\.kfc\.com\.cn')
            self.note('修复肯德基域名正则中的无效 \\c 转义。')
        if line.startswith(('http-request ', 'http-response ')):
            self.note('将源文件错放在 Rewrite 段的脚本移回 script。')
            if 'requires-body' not in line and line.startswith('http-response '):
                line += ', requires-body=true'
            return self.script(line)
        pattern, action, *tail = line.split(maxsplit=2)
        rest = tail[0] if tail else ''
        if action == '-':
            action, rest = rest, ''
        if action.startswith('reject'):
            if rest:
                assert rest == action, line
                self.note('移除重复的 ' + action + ' 动作。')
            assert action in ('reject','reject-200','reject-dict','reject-array','reject-img'), line
            self.add('url-rewrite', pattern + ' - ' + action)
        elif action in ('302','307','header'):
            # Loon header redirects the request internally, equivalent to transparent.
            self.add('url-rewrite', f'{pattern} {rest} {"transparent" if action == "header" else action}')
        elif rest in ('302','307','header'):
            self.add('url-rewrite', f'{pattern} {action} {"transparent" if rest == "header" else rest}')
        elif action.startswith(('response-body-', 'request-body-')):
            converted = action.replace('-body-', '-').replace('-json-jq', '-jq')
            if converted.endswith('-jq'):
                rest = unquote(rest)
                external = re.fullmatch(r'jq-path="([^"]+)"', rest)
                if external:
                    resource = Path(urllib.parse.urlparse(external[1]).path).name
                    jq_text = (ROOT / 'sources' / resource).read_text(encoding='utf-8-sig')
                    rest = flatten_jq_source(jq_text)
                    self.note('内嵌远程 jq：' + resource)
            if '"imgUrl" response-body "fmz200"' == rest:
                rest = '"imgUrl" "fmz200"'
                self.note('修复正则替换中多余的 response-body 标记。')
            self.add('body-rewrite', f'{pattern} {converted} {rest}')
        elif action.startswith(('response-header-', 'request-header-')):
            self.add('header-rewrite', f'{pattern} {action.replace("-header-", "-")} {rest}')
        elif action == 'mock-response-body':
            status = re.search(r'status-code=(\d+)', rest)
            entry = {'match': pattern, 'status-code': int(status[1]) if status else 200}
            remote = re.search(r'data-path="([^"]+)"', rest)
            if remote:
                body = (ROOT / 'sources' / Path(urllib.parse.urlparse(remote[1]).path).name).read_text(encoding='utf-8-sig')
            else:
                bodymatch = re.search(r'data="(.*)"(?:\s+\w[\w-]*=.*)?$', rest)
                assert bodymatch, line
                body = bodymatch[1]
            if 'mock-data-is-base64=true' in rest:
                entry['base64'] = body
                entry['headers'] = {'Content-Type': 'application/grpc', 'grpc-status': '0'}
            else:
                entry['text'] = body
                entry['headers'] = {'Content-Type': 'application/json' if 'data-type=json' in rest else 'text/plain; charset=utf-8'}
            self.add('mock', entry)
        else:
            raise ValueError(f'Unrecognized selected rewrite at {self.source}:{self.line}: {line}')

    def build(self):
        config_text = (PROJECT / 'loon_config.conf').read_text(encoding='utf-8-sig')
        config = sections(config_text)
        plugins = selected_plugins(config_text)
        refresh_path = ROOT / 'refresh.json'
        if refresh_path.exists():
            self.data['date'] = json.loads(refresh_path.read_text(encoding='utf-8'))['date']
        for url, filename in plugins:
            self.source = filename
            text = (ROOT / 'sources' / self.source).read_text(encoding='utf-8-sig')
            title = re.search(r'^#!name\s*=\s*(.+)$', text, re.M)
            self.plugin_names[filename] = title[1].strip() if title else Path(filename).stem
            self.sources.append({'file': self.source, 'url': url, 'sha256': sha256(text.encode()).hexdigest()})
            parts = sections(text)
            self.defaults = {}
            for self.line, line in parts.get('argument', []):
                key, choices = line.split('=', 1)
                # A quoted default such as WeatherKit's DataSets can contain commas.
                self.defaults[key.strip()] = scalar(next(csv.reader([choices], skipinitialspace=True))[1])
            for section, rows in parts.items():
                for self.line, line in rows:
                    if section == 'argument':
                        continue
                    elif section == 'rule':
                        self.rule(line)
                    elif section == 'rewrite':
                        self.rewrite(line)
                    elif section == 'script':
                        # One plain reject rewrite is misplaced under [Script] upstream.
                        if not line.startswith('http-'):
                            self.note('将源文件错放在 Script 段的重写移回 url-rewrite。')
                            self.rewrite(line)
                        else:
                            self.script(line)
                    elif section == 'mitm':
                        assert line.lower().startswith('hostname'), line
                        if line.lower().count('hostname') > 1:
                            self.note('修复 MITM 列表中粘连的 hostname =，拆分为两个域名。')
                        hosts = re.sub(r'hostname\s*=', ',', line, flags=re.I)
                        for host in hosts.split(','):
                            if host.strip():
                                self.add('mitm', host.strip())
                    else:
                        raise ValueError('Unrecognized section: ' + section)
        self.deduplicate_rules()
        # The main converter positions global QUIC rules. Keep Apple-specific filters.
        paired = [(rule, source) for rule, source in zip(self.data['rules'], self.locations['rules'])
                  if rule not in LEGACY_QUIC_RULES]
        self.data['rules'] = [rule for rule, _ in paired]
        self.locations['rules'] = [source for _, source in paired]
        # Keep the user's existing Loon MITM exclusions before positive hosts.
        exclusions = []
        for _, line in config.get('mitm', []):
            if line.lower().startswith('hostname'):
                exclusions.extend(x.strip() for x in line.split('=',1)[1].split(',') if x.strip().startswith('-'))
        hosts = self.data['http']['mitm']
        self.data['http']['mitm'] = list(dict.fromkeys(exclusions + [x for x in hosts if x.startswith('-')] + [x for x in hosts if not x.startswith('-')]))
        source_counts = {'plugins': len(self.sources), 'rules': len(self.data['rules']), 'providers': len(self.data['script-providers']), **{k:len(v) for k,v in self.data['http'].items()}}
        self.export_combined()
        counts = {'plugins': len(self.sources), 'rules': len(self.data['rules']), 'providers': len(self.data['script-providers']), **{key: len(value) for key, value in self.data['http'].items()}}
        report = {
            'date': self.data['date'], 'profile': 'weather-google-httpdns',
            'counts': counts, 'source_counts': source_counts,
            'duplicates_removed': dict(self.duplicates), 'shadowed_rules_removed': self.shadowed_rules,
            'sources': self.sources, 'adjustments': self.notes,
        }
        (ROOT / 'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8', newline='\n')
        (ROOT / 'locations.json').write_text(json.dumps(self.locations, ensure_ascii=False), encoding='utf-8')
        header = '# 自动生成：python stash-plugins/build.py\n# 仅含苹果天气增强、Google 跳转和 HTTPDNS 拦截。\n# HTTPS 重写需要启用 MITM 并信任自己的证书；请停用旧版及独立增强覆写后替换。\n'
        output = header + yaml.dump(self.data, Dumper=Dumper, allow_unicode=True, sort_keys=False, width=120)
        assert yaml.safe_load(output) == self.data
        assert len(output.encode()) < 3_000_000, 'Core override exceeded full-import safety limit'
        assert not re.search(r'\{(?:\w+_enable|Weather\.Provider)\}', output)
        OUTPUT.write_text(output, encoding='utf-8', newline='\n')
        print(json.dumps(counts, ensure_ascii=False))
        print('Bytes:', OUTPUT.stat().st_size)


if __name__ == '__main__':
    Builder().build()
