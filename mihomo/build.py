"""Build all dev routing providers against a single revision of each upstream."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.request import Request, urlopen

from routing import DIST, LEGACY, LOCK, ROOT, compile_rules, filename, load, parse_rules, require
from validate import check_outputs

CACHE = ROOT / '.cache'


def fetch(url, limit=32 * 1024 * 1024):
    request = Request(url, headers={'User-Agent': 'ssrules-route-builder'})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=40) as response:
                data = response.read(limit + 1)
            require(0 < len(data) <= limit, f'Invalid response size: {url}')
            return data
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def download(task):
    name, url, behavior, expected, offline = task
    cached = CACHE / sha256(url.encode()).hexdigest()
    if cached.is_file() and expected and sha256(cached.read_bytes()).hexdigest() == expected:
        data = cached.read_bytes()
    else:
        require(not offline, f'{name}: no verified cached source')
        data = fetch(url)
    digest = sha256(data).hexdigest()
    require(not expected or digest == expected, f'{name}: unexpected content at pinned commit')
    rows = parse_rules(data, name, behavior, url.endswith('.txt'))
    require(not any(x.startswith(('AND,', 'OR,', 'NOT,')) for x in rows),
            f'{name}: review new upstream logical rule')
    if not offline:
        cached.write_bytes(data)
    return name, rows, digest


def inputs(refresh, offline):
    sources = load(ROOT / 'sources.yaml')
    old = json.loads(LOCK.read_text(encoding='utf8')) if LOCK.exists() else {}
    CACHE.mkdir(exist_ok=True)
    tasks, pins = [], {}
    for source in sources.values():
        repo = source['repository']
        prev = old.get('revisions', {}).get(repo)
        if refresh:
            url = f"https://api.github.com/repos/{repo}/commits/{source['branch']}"
            revision = json.loads(fetch(url))['sha']
        else:
            require(prev, f'{repo}: run --refresh to initialize source revisions')
            revision = prev
        require(re.fullmatch('[a-f0-9]{40}', revision), f'Invalid revision: {repo}')
        pins[repo] = revision
        for name, (behavior, path) in source['rules'].items():
            url = f'https://raw.githubusercontent.com/{repo}/{revision}/{path}'
            expected = old.get('inputs', {}).get(name, {}).get('sha256') if prev == revision else None
            require(refresh or expected, f'{name}: missing lock entry')
            tasks.append((name, url, behavior, expected, offline))
    rows, meta = {}, {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for name, items, digest in pool.map(download, tasks):
            require(name not in rows, f'Duplicate source: {name}')
            before = old.get('inputs', {}).get(name, {}).get('count')
            if before:
                require(abs(len(items) - before) <= max(5, before * 0.25),
                        f'{name}: abnormal size {before} -> {len(items)}, review upstream')
            rows[name] = items
            meta[name] = {'sha256': digest, 'count': len(items)}
    return rows, {'revisions': pins, 'inputs': meta}


def encode(name, rows):
    if name == 'AdBlock':
        return filename(name), ('\n'.join(rows) + '\n').encode()
    body = ''.join("  - '" + row.replace("'", "''") + "'\n" for row in rows)
    return filename(name), ('payload:\n' + body).encode()


def publish(stage, check):
    """All files are validated first. Restore the previous set if a replace fails."""
    files = [(src, DIST / src.name) for src in sorted(stage.glob('*')) if src.name != LOCK.name]
    files.append((stage / LOCK.name, LOCK))
    managed = {dst.name for _, dst in files}
    require(managed.isdisjoint(LEGACY), 'Build would overwrite old subscription files')
    stale = {p.name for p in DIST.glob('*')} - managed - LEGACY
    require(not stale, f'Unexpected managed files: {stale}')
    changed = [(s, d) for s, d in files if not d.exists() or s.read_bytes() != d.read_bytes()]
    if check:
        require(not changed, f'Stale files: {[d.name for _, d in changed]}')
        return
    DIST.mkdir(parents=True, exist_ok=True)
    backups = {}
    try:
        for src, dest in changed:
            backups[dest] = dest.read_bytes() if dest.exists() else None
            os.replace(src, dest)
    except OSError:
        for dest, original in backups.items():
            if original is None:
                dest.unlink(missing_ok=True)
            else:
                dest.write_bytes(original)
        raise
    print(f'Updated {len(changed)} managed files including the source lock.')


def build(refresh=False, offline=False, check=False):
    upstream, lock = inputs(refresh, offline)
    config = load(ROOT / 'config.yaml')
    result = compile_rules(upstream, load(ROOT / 'policy.yaml'), config['rule-providers'])
    lock['outputs'] = {}
    with tempfile.TemporaryDirectory(prefix='stage-', dir=CACHE) as tmp:
        stage = Path(tmp)
        for name, rows in result.items():
            file, payload = encode(name, rows)
            (stage / file).write_bytes(payload)
            lock['outputs'][file] = {'sha256': sha256(payload).hexdigest(), 'count': len(rows)}
        (stage / LOCK.name).write_bytes((json.dumps(lock, indent=2, sort_keys=True) + '\n').encode())
        check_outputs(stage, lock)
        publish(stage, check)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--refresh', action='store_true', help='Resolve the current upstream branch heads')
    mode.add_argument('--offline', action='store_true', help='Only use verified local source cache')
    parser.add_argument('--check', action='store_true', help='Rebuild and compare without publishing')
    build(**vars(parser.parse_args()))
