// Checks the published Daily files against the apps' own frozen fingerprints.
// Needs only Node. The browser is covered by test-daily-page.mjs.
import { readFileSync, readdirSync, existsSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';

const root = new URL('../', import.meta.url);
const read = path => readFileSync(new URL(path, root), 'utf8');
const names = readdirSync(new URL('docs/daily/', root)).filter(name => name.endsWith('.json')).sort();
const days = names.map(name => ({ name, ...JSON.parse(read('docs/daily/' + name)) }));

export function fingerprint(questions) {
  const payload = questions
    .map(q => [q.id, q.correct, q.answers.join('\u001E')].join('\u001F')).join('\u001D');
  let hash = 14695981039346656037n;
  for (const byte of Buffer.from(payload, 'utf8')) hash = BigInt.asUintN(64, (hash ^ BigInt(byte)) * 1099511628211n);
  return hash.toString();
}

test('there is one file for every day through December 31, 2027', () => {
  assert.equal(days.at(-1).date, '2027-12-31');
  assert.equal(days.length, days.at(-1).day - days[0].day + 1);
  days.forEach((daily, i) => {
    const date = new Date(Date.UTC(2026, 0, 1 + daily.day)).toISOString().slice(0, 10);
    assert.equal(daily.name, date + '.json');
    assert.equal(daily.date, date);
    assert.equal(daily.number, daily.day + 1);
    assert.equal(daily.day, days[0].day + i);
  });
});

test('every file holds a complete, playable round', () => {
  for (const daily of days) {
    assert.equal(daily.questions.length, 10, daily.name);
    assert.equal(fingerprint(daily.questions), daily.fingerprint, daily.name);
    assert.equal(daily.questions.reduce((sum, q) => sum + q.points, 0), 1650, daily.name);
    for (const q of daily.questions) {
      assert.equal(new Set(q.answers).size, 4, q.id);
      assert.ok(q.correct >= 0 && q.correct < 4, q.id);
      assert.ok(q.prompt && q.explanation && q.category, q.id);
      if (q.flag) assert.ok(existsSync(new URL('docs/daily/flags/' + q.flag + '.png', root)), q.flag);
    }
  }
});

test('the files match the fingerprints frozen in the Swift and Kotlin tests', () => {
  const swift = read('Tests/EZTriviaCoreTests/DailyCrossPlatformTests.swift');
  const kotlin = read('android/app/src/test/java/com/rsm/eztrivia/model/DailyChallengeCatalogParityTest.kt');
  const golden = (text, pattern) => new Map([...text.matchAll(pattern)]
    .map(m => [Number(m[1]), m[2].replaceAll('_', '')]));
  const fromSwift = golden(swift, /^\s*(\d+): ([\d_]{15,})/gm);
  const fromKotlin = golden(kotlin, /^\s*(\d+) to ([\d_]{15,})UL/gm);
  assert.ok(fromSwift.size >= 4);
  assert.deepEqual([...fromSwift], [...fromKotlin]);
  const shared = days.filter(daily => fromSwift.has(daily.day));
  assert.ok(shared.length >= 2, 'no published day has a frozen fingerprint');
  for (const daily of shared) assert.equal(daily.fingerprint, fromSwift.get(daily.day), daily.name);
});

test('no app claims the address of the Daily, so it always opens in the browser', () => {
  const manifest = read('android/app/src/main/AndroidManifest.xml');
  assert.deepEqual([...manifest.matchAll(/android:path\w*="([^"]+)"/g)].map(m => m[1]), ['/EZTrivia/challenge.html']);
  assert.deepEqual([...manifest.matchAll(/android:host="([^"]+\.[^"]+)"/g)].map(m => m[1]), ['killjoy00.github.io']);
  assert.equal([...manifest.matchAll(/android:scheme="https"/g)].length, 1);
  assert.doesNotMatch(read('EZTriviaApp/EZTrivia.entitlements'), /associated-domains/);
  assert.doesNotMatch(read('docs/daily.js') + read('docs/daily.html'), /eztrivia:\/\//);
});

test('the other pages offer the browser Daily', () => {
  for (const page of ['docs/challenge.html', 'docs/index.html']) {
    assert.match(read(page), /href="https:\/\/eztrivia\.gamingforward\.planitnow\.us\/daily">Play today's ten</, page);
  }
});
