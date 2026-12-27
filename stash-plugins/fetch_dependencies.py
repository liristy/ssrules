"""Refresh the three Stash plugins and their complete dependency graph.

--refresh downloads every resource; failed batches never replace snapshots.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import time
import urllib.request
import urllib.parse

ROOT = Path(__file__).resolve().parent
UA = 'Loon/985 CFNetwork/3860.500.111.2.2 Darwin/25.4.0'
FIXED = {
    'scripts/fflate-0.8.2.js': 'https://cdn.jsdelivr.net/npm/fflate@0.8.2/umd/index.js',
    'scripts/fflate-LICENSE.txt': 'https://raw.githubusercontent.com/101arrowz/fflate/v0.8.2/LICENSE',
}


# Pin the author's module and both scripts together, independently of Loon's
# AppleWeatherEnhancer plugin. A failed refresh must keep the last good set.
WEATHERKIT_RELEASE = 'https://github.com/NSRingo/WeatherKit/releases/download/v4.0.0-beta5/'
WEATHERKIT_MODULE = WEATHERKIT_RELEASE + 'iRingo.WeatherKit.lpx'
WEATHERKIT_HASHES = {
    WEATHERKIT_MODULE: '48be6837ba2c89592e042a37f618c98275b53d8d9c74665a922cd2343ecbf0f9',
    WEATHERKIT_RELEASE + 'request.bundle.js': '7a04dbd3659bb725c5eff6af80d64293b51efe0c062e7d4eeac969681710663b',
    WEATHERKIT_RELEASE + 'response.bundle.js': '324e2d9ed6a3dc77298d9b8d473d33b4bb8ed79207e9988ffea7984de1dff012',
}
STASH_PLUGINS = (
    'https://kelee.one/Tool/Loon/Lpx/Block_HTTPDNS.lpx',
    WEATHERKIT_MODULE,
    'https://kelee.one/Tool/Loon/Lpx/Google.lpx',
)


def selected_plugins(config):
    section = ''
    enabled = set()
    for raw in config.splitlines():
        line = raw.strip()
        if line.startswith('['):
            section = line.lower()
        elif section == '[plugin]' and not re.search(r'\benabled\s*=\s*false\b', line, re.I):
            enabled.add(line.split(',', 1)[0].strip())
    missing = set(STASH_PLUGINS) - {WEATHERKIT_MODULE} - enabled
    if missing:
        raise ValueError('Required Stash plugins missing or disabled: ' + ', '.join(sorted(missing)))
    return [(url, url.rsplit('/', 1)[1]) for url in STASH_PLUGINS]


def download(url):
    error = None
    for attempt in range(3):
        request_url = url
        if attempt:
            separator = '&' if '?' in url else '?'
            request_url += separator + 'stash-refresh=' + str(time.time_ns())
            time.sleep(attempt)
        try:
            req = urllib.request.Request(request_url, headers={'User-Agent': UA, 'Cache-Control': 'no-cache'})
            with urllib.request.urlopen(req, timeout=40) as res:
                data = res.read()
            text = data.decode('utf-8-sig').replace('\r\n', '\n')
            if not text.strip() or text.lstrip().lower().startswith(('<!doctype html', '<html')):
                raise ValueError('Empty or HTML response instead of the requested resource')
            return text.encode('utf-8')
        except Exception as exc:
            error = exc
    raise RuntimeError(f'Download failed: {url}: {error}')


def fetch_batch(jobs, *, root, refresh):
    def fetch(job):
        relative, url = job
        path = root / relative
        data = download(url) if refresh or not path.exists() else path.read_bytes().replace(b'\r\n', b'\n')
        if url in WEATHERKIT_HASHES and sha256(data).hexdigest() != WEATHERKIT_HASHES[url]:
            raise ValueError('WeatherKit release checksum mismatch: ' + url)
        return relative, data
    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(pool.map(fetch, sorted(jobs.items())))


def atomic_write(path, data):
    if path.exists() and path.read_bytes().replace(b'\r\n', b'\n') == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_bytes(data)
    temporary.replace(path)


def refresh_resources(*, root=ROOT, refresh=False):
    config = (root.parent / 'loon_config.conf').read_text(encoding='utf-8-sig')
    plugins = selected_plugins(config)
    plugin_jobs = {'sources/' + name: url for url, name in plugins}
    snapshots = fetch_batch(plugin_jobs, root=root, refresh=refresh)
    jobs, script_paths = {}, {}
    for path, data in snapshots.items():
        text = data.decode('utf-8-sig')
        if not re.search(r'^\[(?:Rule|Rewrite|Script|Mitm)\]\s*$', text, re.M | re.I):
            raise ValueError('Not a recognized Loon plugin: ' + path)
        for line in text.splitlines():
            if not line.strip() or line.lstrip().startswith(('#', ';', '//')):
                continue
            for url in (re.findall(r'script-path\s*=\s*(https?://[^,\s]+)', line)
                        + re.findall(r'\bscript\("(https?://[^"\s]+)"', line)):
                name = sha256(url.encode()).hexdigest()[:12] + '-' + Path(urllib.parse.urlparse(url).path).name
                relative = 'scripts/' + name
                jobs[relative] = url
                script_paths[url] = relative
            for url in re.findall(r'(?:jq-path|data-path)\s*=\s*["\']?(https?://[^"\'\s,]+)', line):
                relative = 'sources/' + Path(urllib.parse.urlparse(url).path).name
                if relative in plugin_jobs or (relative in jobs and jobs[relative] != url):
                    raise ValueError('Dependency snapshot filename collision: ' + relative)
                jobs[relative] = url
            # Modern Loon plugins can reference jq sources via the conditional
            # response.json.jq_file("URL") action, not only legacy jq-path.
            for url in re.findall(r'\b(?:request|response)\.json\.jq_file\("(https?://[^"\s]+)"\)', line):
                name = sha256(url.encode()).hexdigest()[:12] + '-' + Path(urllib.parse.urlparse(url).path).name
                relative = 'sources/' + name
                if relative in plugin_jobs or (relative in jobs and jobs[relative] != url):
                    raise ValueError('External jq dependency path collision: ' + relative)
                jobs[relative] = url
    snapshots.update(fetch_batch(jobs, root=root, refresh=refresh))
    if any(b'$utils.ungzip' in snapshots[p] for p in script_paths.values()):
        snapshots.update(fetch_batch(FIXED, root=root, refresh=refresh))
    dependencies = {
        url: {'file': relative, 'bytes': len(snapshots[relative])}
        for url, relative in sorted(script_paths.items())
    }
    digest = sha256()
    for path, data in sorted(snapshots.items()):
        digest.update(path.encode() + b'\0' + data + b'\0')
    fingerprint = digest.hexdigest()
    metadata_path = root / 'refresh.json'
    metadata = json.loads(metadata_path.read_text(encoding='utf-8')) if metadata_path.exists() else {}
    if metadata.get('sha256') != fingerprint:
        metadata = {
            'date': datetime.now(timezone(timedelta(hours=8))).date().isoformat(),
            'sha256': fingerprint,
            'plugins': len(plugins),
            'scripts': len(script_paths),
        }
    # No snapshots are written until both download batches have succeeded.
    old_manifest = root / 'dependencies.json'
    previous = json.loads(old_manifest.read_text(encoding='utf-8')) if old_manifest.exists() else {}
    obsolete = {item['file'] for item in previous.values() if 'file' in item} - set(snapshots)
    for path, data in sorted(snapshots.items()):
        atomic_write(root / path, data)
    atomic_write(root / 'dependencies.json', (json.dumps(dependencies, indent=2, ensure_ascii=False) + '\n').encode())
    atomic_write(metadata_path, (json.dumps(metadata, indent=2, ensure_ascii=False) + '\n').encode())
    for relative in sorted(obsolete):
        target = (root / relative).resolve()
        allowed = {(root / 'scripts').resolve(), (root / 'sources').resolve()}
        if target.parent not in allowed:
            raise ValueError('Refusing to delete a path outside resource directories: ' + relative)
        target.unlink(missing_ok=True)
    print(json.dumps({'plugins': len(plugins), 'scripts': len(script_paths), 'resources': len(snapshots), 'date': metadata['date'], 'sha256': fingerprint}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh', action='store_true', help='Re-download plugins, scripts, jq and mock resources even when cached.')
    args = parser.parse_args()
    refresh_resources(refresh=args.refresh)
