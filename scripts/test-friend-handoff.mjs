import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { test } from 'node:test';
import assert from 'node:assert/strict';

const html = readFileSync(new URL('../docs/challenge.html', import.meta.url), 'utf8');
const source = html.match(/<script>([\s\S]*?)<\/script>/)[1];

function open(raw) {
  const nodes = {
    'challenge-code': { textContent: '' },
    'open-app': { href: '#', attributes: {}, style: {},
      removeAttribute(name) { delete this[name]; },
      setAttribute(name, value) { this.attributes[name] = value; } },
  };
  const timers = [];
  const location = { search: '?code=' + encodeURIComponent(raw), href: 'https://killjoy00.github.io/EZTrivia/challenge.html' };
  runInNewContext(source, {
    URLSearchParams, encodeURIComponent,
    document: { getElementById: name => nodes[name] },
    window: { location, setTimeout: fn => timers.push(fn) },
  });
  return { nodes, timers, location };
}

test('all frozen versions keep their exact fallback code and deep link', () => {
  const codes = [
    'EZ3-FXQ5-TK1V-58CG-G81A-6G4',
    'EZ4-FXQ5-TK1V-58CG-G81A-6BK',
    'EZ5-FXQ5-TK1V-58CG-G81A-6K1',
    'EZ6-FXQ5-TK1V-58CG-G81A-6BZ',
    'EZ7-FXQ5-TK1V-58CG-G81A-6EM',
    'EZ8-FXQ5-TK1V-58CG-G81A-6FC',
    'EZ9-FXQ5-TK1V-58CG-G81A-6WA',
  ];
  for (const code of codes) {
    const { nodes, timers, location } = open(code);
    assert.equal(nodes['challenge-code'].textContent, code);
    assert.equal(nodes['open-app'].href, 'eztrivia://challenge/' + code);
    assert.equal(timers.length, 1);
    timers[0]();
    assert.equal(location.href, 'eztrivia://challenge/' + code);
  }
});

test('malformed and unsupported links never trigger automatic navigation', () => {
  for (const [code, message] of [
    ['', /incomplete or malformed/],
    ['EZ9-BAD', /incomplete or malformed/],
    ['EZ2-FXQ5-TK1V-58CG-G81A-6WA', /unsupported older version/],
    ['EZ10-FXQ5-TK1V-58CG-G81A-6WA', /Update EZ Trivia/],
  ]) {
    const { nodes, timers, location } = open(code);
    assert.match(nodes['challenge-code'].textContent, message);
    assert.equal(nodes['open-app'].attributes['aria-disabled'], 'true');
    assert.equal(timers.length, 0);
    assert.match(location.href, /^https:/);
  }
});

test('app-absent visitors have explicit store paths for both platforms', () => {
  assert.match(html, /id="app-store" href="https:\/\/apps\.apple\.com\/app\/id6804526553"/);
  assert.match(html, /id="play-store" href="https:\/\/play\.google\.com\/store\/apps\/details\?id=com\.rsm\.eztrivia"/);
  assert.match(html, /copy the challenge code/);
});
