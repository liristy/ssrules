"""Update only the generated app catalog in the Sub-Store script."""
from collections import defaultdict
import json
import sys
from build import HERE, SOURCES, main

SCRIPT = HERE.parent / 'stash_override.js'
START = '// BEGIN generated splash apps\n'
END = '// END generated splash apps\n'


def quoted(value):
    return json.dumps(value, ensure_ascii=False)


def literal(text):
    # Avoid both doubled regex escapes and a single unreadable line of script code.
    if '`' in text or '${' in text:
        return quoted(text)
    return 'String.raw`' + text + '`'


def render_apps():
    groups = defaultdict(list)
    rows = {key: iter(values) for key, values in main.sections.items()}
    for app, purpose, section, _, url in main.cases:
        host = url.split('/')[2].split(':')[0]
        groups[app].append((host, purpose, section, next(rows[section])))
    out = [
        '// 仅供个人使用。按应用分组生成，修改 stash/splash/build.py 后运行同目录 sync_substore.py。',
        '// 参考 https://github.com/fmz200/wool_scripts/blob/main/Loon/plugin/blockAds.plugin 及各组标注的上游。',
        'const STASH_SPLASH_APPS = {',
    ]
    for app, cases in sorted(groups.items()):
        src = SOURCES[app]
        hosts = sorted({case[0] for case in cases})
        out.extend([f"  // {src['author']} · {src['url']}", '  ' + quoted(app) + ': {',
                    '    http: {', '      mitm: ' + quoted(hosts) + ','])
        providers = {}
        for section in main.sections:
            entries = [(label, row) for _, label, key, row in cases if key == section]
            if not entries:
                continue
            out.append('      ' + quoted(section) + ': [')
            for label, row in entries:
                out.append('        // ' + label)
                if isinstance(row, str):
                    out.append('        ' + literal(row) + ',')
                else:
                    if section == 'script':
                        providers[row['name']] = main.providers[row['name']]
                    out.append('        {')
                    for k, value in row.items():
                        js = literal(value) if k in ('match','text') else quoted(value)
                        out.append('          ' + quoted(k) + ': ' + js + ',')
                    out.append('        },')
            out.append('      ],')
        out.append('    },')
        if providers:
            out.append('    "script-providers": {')
            for name, provider in providers.items():
                out.append('      ' + quoted(name) + ': {payload: ' + literal(provider['payload']) + '},')
            out.append('    },')
        out.append('  },')
    out.append('};')
    return '\n'.join(out)


def replace_catalog(text, body):
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) >= text.index(END):
        raise ValueError('Missing or ambiguous splash catalog markers')
    return text.partition(START)[0] + START + body + '\n' + END + text.partition(END)[2]


def sync(check=False):
    code = SCRIPT.read_text(encoding='utf-8')
    updated = replace_catalog(code, render_apps())
    if code != updated:
        if check:
            raise SystemExit(f'{SCRIPT.name} is stale. Run sync_substore.py.')
        SCRIPT.write_text(updated, encoding='utf-8', newline='\n')
    print(SCRIPT.name, 'OK')


if __name__ == '__main__':
    sync('--check' in sys.argv)
