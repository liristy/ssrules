"""Refresh integration tests using an isolated filesystem and fake upstreams."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import fetch_dependencies as fetcher


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'stash-plugins'
        (self.root / 'sources').mkdir(parents=True)
        (self.root.parent / 'loon_config.conf').write_text(
            '[Plugin]\nhttps://test.invalid/demo.lpx, enabled = true\n'
            'https://test.invalid/off.lpx, enabled = false\n[Mitm]\nhostname=-example.com\n', encoding='utf-8')
        (self.root / 'sources/demo.lpx').write_text('[Rule]\nDOMAIN,old.test,REJECT\n', encoding='utf-8')
        self.plugin = (
            '[Script]\nhttp-response ^https://example.com/ script-path=https://test.invalid/app.js, requires-body=true\n'
            '[Rewrite]\n^https://example.com/ response-body-json-jq jq-path="https://test.invalid/filter.jq"\n'
            '^https://example.com/mock mock-response-body data-path="https://test.invalid/body.json"\n'
        ).encode()
        self.resources = {
            'https://test.invalid/demo.lpx': self.plugin,
            'https://test.invalid/app.js': b'$done({});\n',
            'https://test.invalid/filter.jq': b'del(.ads)\n',
            'https://test.invalid/body.json': b'{}\n',
        }

    def run_refresh(self):
        with patch.object(fetcher, 'STASH_PLUGINS', ('https://test.invalid/demo.lpx',)), patch.object(fetcher, 'download', side_effect=self.resources.__getitem__), redirect_stdout(StringIO()):
            fetcher.refresh_resources(root=self.root, refresh=True)

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_refresh_replaces_cached_plugin_and_follows_new_dependencies(self):
        self.run_refresh()
        self.assertEqual((self.root / 'sources/demo.lpx').read_bytes(), self.plugin)
        self.assertTrue((self.root / 'sources/filter.jq').exists())
        self.assertTrue((self.root / 'sources/body.json').exists())
        manifest = json.loads((self.root / 'dependencies.json').read_text())
        script = self.root / manifest['https://test.invalid/app.js']['file']
        self.resources['https://test.invalid/app.js'] = b'$done({body: "new"});\n'
        self.run_refresh()
        self.assertEqual(script.read_bytes(), self.resources['https://test.invalid/app.js'])

    def test_failed_dependency_download_keeps_all_previous_files(self):
        self.run_refresh()
        previous = self.snapshot()
        self.resources['https://test.invalid/demo.lpx'] += b'# updated upstream\n'
        del self.resources['https://test.invalid/app.js']
        with self.assertRaises(KeyError):
            self.run_refresh()
        self.assertEqual(self.snapshot(), previous)

    def test_conditional_script_dependency_is_downloaded(self):
        self.resources['https://test.invalid/demo.lpx'] = (
            '[Script]\nresponse if ${url} ~= /^https:\\/\\/example.com\\//i then '
            'script("https://test.invalid/app.js", {${enabled}}) with requires_body=true\n'
        ).encode()
        self.run_refresh()
        manifest = json.loads((self.root / 'dependencies.json').read_text())
        self.assertEqual((self.root / manifest['https://test.invalid/app.js']['file']).read_bytes(),
                         self.resources['https://test.invalid/app.js'])

    def test_conditional_jq_file_is_fetched_and_refreshed(self):
        from hashlib import sha256
        url = 'https://test.invalid/filter.jq'
        self.resources['https://test.invalid/demo.lpx'] = (
            '[Rewrite]\n'
            r'response if ${url} ~= /^https:\/\/example\.com\//i then response.json.jq_file("https://test.invalid/filter.jq")'
            '\n'
        ).encode()
        self.run_refresh()
        name = sha256(url.encode()).hexdigest()[:12] + '-filter.jq'
        path = self.root / 'sources' / name
        self.assertEqual(path.read_bytes(), self.resources[url])
        self.resources[url] = b'del(.new_ad_field)\n'
        self.run_refresh()
        self.assertEqual(path.read_bytes(), self.resources[url])

    def test_unchanged_refresh_preserves_date_and_files(self):
        self.run_refresh()
        path = self.root / 'refresh.json'
        metadata = json.loads(path.read_text())
        metadata['date'] = '2025-01-01'
        path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + '\n', newline='\n')
        previous = self.snapshot()
        self.run_refresh()
        self.assertEqual(self.snapshot(), previous)

    def test_only_two_enabled_loon_sources_and_pinned_weatherkit_are_allowed(self):
        expected = ['Block_HTTPDNS.lpx', 'iRingo.WeatherKit.lpx', 'Google.lpx']
        config = (fetcher.ROOT.parent / 'loon_config.conf').read_text(encoding='utf-8-sig')
        extra = '[Plugin]\nhttps://test.invalid/Google.lpx, enabled=true\nhttps://test.invalid/ads.lpx, enabled=true\n'
        selected = fetcher.selected_plugins(extra + config.replace('AppleWeatherEnhancer.lpx', 'other.lpx'))
        self.assertEqual([name for _, name in selected], expected)
        self.assertEqual(selected[1][0], fetcher.WEATHERKIT_MODULE)
        self.assertTrue(all(url == 'https://kelee.one/Tool/Loon/Lpx/' + name for url, name in selected[::2]))
        with self.assertRaises(ValueError):
            fetcher.selected_plugins(extra)
        with self.assertRaises(ValueError):
            fetcher.selected_plugins(config.replace('Google.lpx, enabled=true', 'Google.lpx, enabled=false'))

    def test_unexpected_weatherkit_script_keeps_previous_snapshots(self):
        self.run_refresh()
        previous = self.snapshot()
        url = fetcher.WEATHERKIT_RELEASE + 'response.bundle.js'
        self.resources['https://test.invalid/demo.lpx'] = self.plugin.replace(b'https://test.invalid/app.js', url.encode())
        self.resources[url] = b'wrong release'
        with self.assertRaisesRegex(ValueError, 'WeatherKit release checksum mismatch'):
            self.run_refresh()
        self.assertEqual(self.snapshot(), previous)

    def test_obsolete_script_snapshot_is_removed_after_success(self):
        self.run_refresh()
        manifest = json.loads((self.root / 'dependencies.json').read_text())
        old_script = self.root / manifest['https://test.invalid/app.js']['file']
        self.resources['https://test.invalid/demo.lpx'] = b'[Rule]\nDOMAIN,new.test,REJECT\n'
        self.run_refresh()
        self.assertFalse(old_script.exists())
        self.assertEqual(json.loads((self.root / 'dependencies.json').read_text()), {})

    def test_download_uses_loon_ua_and_rejects_html(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return b'<!DOCTYPE html><html>blocked</html>'
        with patch.object(fetcher.urllib.request, 'urlopen', return_value=Response()) as request, patch.object(fetcher.time, 'sleep'):
            with self.assertRaises(RuntimeError):
                fetcher.download('https://test.invalid/app.js')
            self.assertEqual(request.call_count, 3)
            self.assertEqual(request.call_args.args[0].get_header('User-agent'), fetcher.UA)


if __name__ == '__main__':
    unittest.main()
