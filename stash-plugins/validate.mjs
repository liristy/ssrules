import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import zlib from 'node:zlib';

const config = JSON.parse(fs.readFileSync(new URL('validation-input.json', import.meta.url), 'utf8'));
const providers = config['script-providers'];
for (const [name, provider] of Object.entries(providers)) {
  new vm.Script(provider.payload, { filename: name });
}
for (const script of config.http.script) {
  assert.ok(providers[script.name], `Missing provider ${script.name}`);
  // URL matching uses Stash's native regex engine, not JavaScript RegExp;
  // native atomic groups (?>...) are checked by validate.py instead.
  if (script['binary-mode']) assert.equal(script['require-body'], true);
}

// Exercise the actual adapted gzip prelude with compressed binary data.
let gzipAdapters = 0;
for (const [name, provider] of Object.entries(providers)) {
  if (!provider.payload.includes('var $utils = { ungzip:')) continue;
  const end = provider.payload.indexOf('\n', provider.payload.indexOf('var $utils = { ungzip:'));
  const context = vm.createContext({});
  vm.runInContext(provider.payload.slice(0, end), context);
  context.input = [...zlib.gzipSync('Stash gzip compatibility 测试')];
  const result = vm.runInContext('$utils.ungzip(input)', context);
  assert.equal(Buffer.from(result).toString(), 'Stash gzip compatibility 测试', name);
  gzipAdapters++;
}

assert.equal(config.http.script.length, 2);
assert.equal(Object.keys(providers).length, 1);
const requests = [
  'https://weatherkit.apple.com/api/v1/availability/example',
  'https://weatherkit.apple.com/api/v2/weather/example',
];
for (const url of requests) {
  const matches = config.http.script.filter(s => new RegExp(s.match.replace(/^\(\?i\)/, ''), 'i').test(url));
  assert.equal(matches.length, 1);
  assert.equal(matches[0].type, 'response');
  assert.equal(matches[0]['require-body'], true);
}
console.log('WeatherKit syntax and two response bindings OK.');
