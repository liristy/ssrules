import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';

const config = JSON.parse(fs.readFileSync(0, 'utf8'));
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

assert.equal(Object.keys(providers).length, 2);
const bindings = [
  ['v1/availability/example', 'response', false],
  ['v1/airQualityScale/example', 'request', false],
  ['v1/weatherAlerts?lang=zh&ids=test-123456789', 'request', false],
  ['v1/weatherAlerts?lang=zh&ids=31.2,-120.5', 'request', false],
  ['v2/weather/example', 'response', true],
  ['v3/weather/example', 'response', true],
];
assert.equal(config.http.script.length, bindings.length);
const matched = new Set();
for (const [path, type, binary] of bindings) {
  const url = 'https://weatherkit.apple.com/api/' + path;
  const matches = config.http.script.filter(s => new RegExp(s.match).test(url));
  assert.equal(matches.length, 1, path);
  const [entry] = matches;
  matched.add(entry.match);
  assert.equal(entry.type, type, path);
  assert.equal(entry['require-body'] ?? false, type === 'response', path);
  assert.equal(entry['binary-mode'] ?? false, binary, path);
  const args = new URLSearchParams(entry.argument);
  assert.equal(args.get('DataSets'), 'airQuality,currentWeather,forecastDaily,forecastHourly,forecastNextHour,weatherAlerts');
  assert.equal(args.get('NextHour.Provider'), 'ColorfulClouds');
  assert.equal(args.get('WeatherAlerts.Provider'), 'QWeatherWeb');
  assert.equal(args.get('AirQuality.Current.Pollutants.Provider'), 'ColorfulClouds');
}
assert.equal(matched.size, bindings.length);
console.log('WeatherKit syntax, arguments and six request/response bindings OK.');
