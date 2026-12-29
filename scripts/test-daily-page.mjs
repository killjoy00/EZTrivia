// Plays docs/daily.html in a real browser at phone size.
// Needs Playwright. In CI: DAILY_BROWSER=chrome uses the runner's own Chrome.
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { readFileSync, existsSync } from 'node:fs';
import { extname } from 'node:path';
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';

const { chromium } = createRequire(import.meta.url)('playwright');
const docs = new URL('../docs/', import.meta.url);
const types = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.png': 'image/png' };
const file = date => JSON.parse(readFileSync(new URL('daily/' + date + '.json', docs), 'utf8'));
const LINK = 'https://eztrivia.gamingforward.planitnow.us/daily?from=share';

let browser, server, base;
before(async () => {
  server = createServer((request, response) => {
    const url = new URL('.' + request.url.split('?')[0].replace('/EZTrivia/', '/'), docs);
    if (!url.pathname.startsWith(docs.pathname) || !existsSync(url)) return response.writeHead(404).end();
    response.writeHead(200, { 'content-type': types[extname(url.pathname)] || 'text/plain' }).end(readFileSync(url));
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  base = 'http://127.0.0.1:' + server.address().port + '/EZTrivia/daily.html';
  browser = await chromium.launch(process.env.DAILY_BROWSER ? { channel: process.env.DAILY_BROWSER } : {});
});
after(async () => { await browser?.close(); server?.close(); });

/** A phone-sized visitor whose clock reads `at`, a UTC time, in `zone`. */
async function visitor(at, { zone = 'America/New_York', touch = true, share = 'sheet', counter = true, ...rest } = {}) {
  const context = await browser.newContext({
    viewport: { width: 320, height: 568 }, isMobile: touch, hasTouch: touch, timezoneId: zone, ...rest });
  context.setDefaultTimeout(10_000);
  const page = await context.newPage();
  const errors = [], counted = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.clock.install({ time: new Date(at) });
  await page.addInitScript(mode => {
    window.shared = [];
    const put = (target, name, value) => Object.defineProperty(target, name, { value, configurable: true });
    put(navigator, 'share', mode === 'sheet' ? async data => { window.shared.push(data.text); } : undefined);
    put(navigator, 'clipboard', mode === 'none' ? undefined : { writeText: async text => { window.shared.push(text); } });
  }, share);
  await page.route('https://counter.test/**', route => {
    counted.push(JSON.parse(route.request().postData()));
    return route.fulfill({ status: 204 });
  });
  if (counter) await page.route('**/daily.js', async route => {
    const source = readFileSync(new URL('daily.js', docs), 'utf8');
    const live = source.replace(/const COUNTER = '[^']*'/, "const COUNTER = 'https://counter.test/e'");
    assert.notEqual(live, source);
    return route.fulfill({ contentType: 'text/javascript', body: live });
  });
  const go = async (query = '') => { await page.goto(base + query); await ready(page); };
  return { context, page, errors, counted, go };
}

const ready = page => page.waitForFunction(() => document.getElementById('loading').hidden);
const text = (page, id) => page.locator('#' + id).textContent();
const answersShown = page => page.locator('.answer .words').evaluateAll(all => all.map(w => w.firstChild.textContent));
async function play(page, daily, from, to, wrong = []) {
  for (let i = from; i < to; i++) {
    const q = daily.questions[i];
    await page.locator('.answer').nth(wrong.includes(i) ? (q.correct + 1) % 4 : q.correct).click();
    await page.locator('#next').click();
  }
}

test('question 1 is there at once, and every question matches its file on 36 dates', async () => {
  const dates = [];
  for (let i = 0; i < 36; i++) dates.push(new Date(Date.UTC(2026, 11, 29 + Math.round(i * 367 / 35))).toISOString().slice(0, 10));
  // Clock changes, a year end, and the days with fingerprints frozen in both apps.
  dates.push('2027-01-01', '2027-03-14', '2027-03-15', '2027-05-28', '2027-11-07', '2027-11-08');
  assert.equal(dates[0], '2026-12-29');
  assert.equal(dates[35], '2027-12-31');
  const check = async (date, index) => {
    // Two minutes after midnight and two before it, on both sides of UTC.
    const zone = ['America/Los_Angeles', 'Asia/Tokyo'][index % 2];
    const context = await browser.newContext({ viewport: { width: 320, height: 568 }, timezoneId: zone });
    const page = await context.newPage();
    const [y, m, d] = date.split('-').map(Number);
    await page.goto(base.replace('daily.html', 'style.css'));
    const at = await page.evaluate(([y, m, d, late]) =>
      late ? new Date(y, m - 1, d, 23, 58).getTime() : new Date(y, m - 1, d, 0, 2).getTime(), [y, m, d, index % 3 === 0]);
    await page.clock.setFixedTime(at);
    await page.goto(base);
    await ready(page);
    const daily = file(date);
    assert.equal(await text(page, 'title'), 'Daily #' + daily.number, date);
    for (const [i, q] of daily.questions.entries()) {
      assert.equal(await text(page, 'prompt'), q.prompt, date);
      assert.equal(await text(page, 'category'), q.category, date);
      assert.deepEqual(await answersShown(page), q.answers, date);
      if (q.flag) {
        await page.waitForFunction(() => document.getElementById('flag').naturalWidth > 0);
        assert.match(await page.getAttribute('#flag', 'src'), new RegExp(q.flag));
      }
      await page.locator('.answer').nth(q.correct).click();
      assert.equal(await page.locator('.answer.right').count(), 1);
      assert.equal(await page.locator('.answer.wrong').count(), 0);
      assert.ok((await text(page, 'feedback')).includes(q.explanation));
      if (i < 9) await page.locator('#next').click();
    }
    await context.close();
  };
  for (let i = 0; i < dates.length; i += 6) await Promise.all(dates.slice(i, i + 6).map((date, j) => check(date, i + j)));
});

test('a reload keeps the place, and an answer cannot be changed or replayed', async () => {
  const daily = file('2026-12-29');
  const { page, errors, go } = await visitor('2026-12-29T15:00:00Z');
  await go();
  await play(page, daily, 0, 3, [1]);
  await page.locator('.answer').nth((daily.questions[3].correct + 1) % 4).click();
  await page.reload();
  await ready(page);
  assert.equal(await text(page, 'count'), 'QUESTION 4 OF 10');
  assert.equal(await text(page, 'score'), '2 correct');
  assert.match(await text(page, 'feedback'), /Good try!/);
  assert.equal(await page.locator('.answer.wrong').count(), 1);
  await page.locator('.answer').nth(daily.questions[3].correct).click({ force: true });
  assert.equal(await text(page, 'score'), '2 correct');
  await page.locator('#next').click();
  await page.reload();
  await ready(page);
  assert.equal(await text(page, 'count'), 'QUESTION 5 OF 10');
  assert.equal(await text(page, 'feedback'), '');
  await play(page, daily, 4, 10);
  assert.equal(await text(page, 'result-score'), '8 / 10');
  await go();
  assert.equal(await text(page, 'result-score'), '8 / 10');
  assert.ok(await page.locator('#round').isHidden());
  assert.deepEqual(errors, []);
});

test('two open tabs share one attempt', async () => {
  const daily = file('2026-12-29');
  const { context, page, go } = await visitor('2026-12-29T15:00:00Z', { counter: false });
  await go();
  const other = await context.newPage();
  await other.clock.install({ time: new Date('2026-12-29T15:00:00Z') });
  await other.goto(base);
  await ready(other);
  await page.locator('.answer').nth(daily.questions[0].correct).click();
  await other.waitForFunction(() => document.querySelector('.answer.right'));
  await other.locator('.answer').nth((daily.questions[0].correct + 1) % 4).click({ force: true });
  assert.equal(await text(other, 'score'), '1 correct');
});

test('the result matches the apps: words, grid, points, streak and link', async () => {
  const { page, go } = await visitor('2026-12-29T15:00:00Z');
  await go();
  await play(page, file('2026-12-29'), 0, 10, [3, 7]);
  assert.equal(await text(page, 'result-streak'), '1');
  assert.equal(await page.getAttribute('#result-grid', 'aria-label'),
    [1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(n => `Question ${n} ${[4, 8].includes(n) ? 'wrong' : 'correct'}`).join(', '));
  await page.locator('#share').click();
  await page.clock.setSystemTime(new Date('2026-12-30T15:00:00Z'));
  await go();
  await play(page, file('2026-12-30'), 0, 10);
  await page.locator('#share').click();
  assert.deepEqual(await page.evaluate(() => window.shared),
    [`EZ Trivia Daily #364 — 10/10\n${'🟩'.repeat(10)}\n1,650 points\n2 day streak 🔥\n${LINK}`]);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
});

test('sharing copies on a computer, and still works with no clipboard', async () => {
  const desk = await visitor('2026-12-29T15:00:00Z', { touch: false, share: 'sheet' });
  await desk.go();
  await play(desk.page, file('2026-12-29'), 0, 10, [3, 7]);
  await desk.page.locator('#share').click();
  assert.deepEqual(await desk.page.evaluate(() => window.shared),
    [`EZ Trivia Daily #363 — 8/10\n🟩🟩🟩⬜️🟩🟩🟩⬜️🟩🟩\n1,250 points\n${LINK}`]);
  await desk.page.waitForFunction(() => /Copied/.test(document.getElementById('share-note').textContent));
  const bare = await visitor('2026-12-29T15:00:00Z', { touch: false, share: 'none' });
  await bare.go();
  await play(bare.page, file('2026-12-29'), 0, 10);
  await bare.page.locator('#share').click();
  assert.match(await bare.page.inputValue('#share-text'), /10\/10[\s\S]*from=share$/);
});

test('a new day brings a new round, and a missed day ends the streak', async () => {
  // 11:59 at night in New York.
  const { page, go } = await visitor('2026-12-30T04:59:00Z');
  await go();
  assert.equal(await text(page, 'title'), 'Daily #363');
  await play(page, file('2026-12-29'), 0, 10);
  assert.match(await text(page, 'countdown'), /Next Daily in 0:0[01]:\d\d/);
  await page.clock.fastForward(90_000);
  assert.equal(await text(page, 'countdown'), 'A new Daily is ready.');
  await page.locator('#play-new').click();
  await page.waitForFunction(() => document.getElementById('title').textContent === 'Daily #364');
  assert.equal(await text(page, 'count'), 'QUESTION 1 OF 10');
  await play(page, file('2026-12-30'), 0, 10);
  assert.equal(await text(page, 'result-streak'), '2');
  await page.clock.setSystemTime(new Date('2027-01-01T15:00:00Z'));
  await go();
  await play(page, file('2027-01-01'), 0, 10);
  assert.equal(await text(page, 'result-streak'), '1');
});

test('a round in progress at midnight can be finished for its own day', async () => {
  const { page, go } = await visitor('2026-12-30T04:59:30Z');
  await go();
  await play(page, file('2026-12-29'), 0, 5);
  await page.clock.fastForward(60_000);
  await play(page, file('2026-12-29'), 5, 10);
  assert.equal(await text(page, 'result-title'), 'Daily #363 complete');
  assert.equal(await text(page, 'countdown'), 'A new Daily is ready.');
  await page.reload();
  await ready(page);
  assert.equal(await text(page, 'title'), 'Daily #364');
  assert.equal(await text(page, 'count'), 'QUESTION 1 OF 10');
});

test('a tab reopened the next day moves on by itself', async () => {
  const { page, go } = await visitor('2026-12-29T15:00:00Z');
  await go();
  await page.clock.setSystemTime(new Date('2026-12-30T15:00:00Z'));
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await page.waitForFunction(() => document.getElementById('title').textContent === 'Daily #364');
});

test('the whole round can be played with the keyboard', async () => {
  const daily = file('2026-12-29');
  const { page, go } = await visitor('2026-12-29T15:00:00Z', { touch: false });
  await go();
  // Brand link, then answer A. Focus then follows the round, with no hunting.
  await page.keyboard.press('Tab');
  for (let i = 0; i < 10; i++) {
    for (let k = 0; k <= daily.questions[i].correct; k++) await page.keyboard.press('Tab');
    await page.keyboard.press('Enter');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'next');
    await page.keyboard.press('Enter');
    assert.equal(await page.evaluate(() => document.activeElement.id), i < 9 ? 'prompt' : 'result-title');
  }
  assert.equal(await text(page, 'result-score'), '10 / 10');
});

test('a screen reader hears the question, the choices and the outcome', async () => {
  const { page, go } = await visitor('2026-12-29T15:00:00Z');
  await go();
  const q = file('2026-12-29').questions[0];
  await page.getByRole('heading', { name: q.prompt }).waitFor();
  const group = page.getByRole('group', { name: q.prompt });
  for (const answer of q.answers) await group.getByRole('button', { name: answer, exact: true }).waitFor();
  await group.getByRole('button', { name: q.answers[(q.correct + 1) % 4] }).click();
  assert.match(await page.getByRole('status').first().textContent(), /Good try!Correct answer: Mexico City/);
  await group.getByRole('button', { name: /Your answer$/ }).waitFor();
  await group.getByRole('button', { name: /Mexico City.*Correct$/ }).waitFor();
  assert.equal(await page.locator('.answer[aria-disabled="true"]').count(), 4);
});

test('a missing day and a failed download each say what to do', async () => {
  const gone = await visitor('2028-01-02T15:00:00Z');
  await gone.go();
  assert.match(await text(gone.page, 'problem-text'), /play them in the free app/);
  assert.ok(await gone.page.locator('#apps').isVisible());
  const offline = await visitor('2026-12-29T15:00:00Z');
  await offline.page.route('**/daily/*.json', route => route.abort());
  await offline.go();
  await offline.page.unroute('**/daily/*.json');
  await offline.page.locator('#retry').click();
  await offline.page.waitForSelector('.answer');
});

test('it still plays when the browser refuses storage', async () => {
  const { page, errors, go } = await visitor('2026-12-29T15:00:00Z');
  await page.addInitScript(() => Object.defineProperty(window, 'localStorage', { get() { throw new Error('blocked'); } }));
  await go();
  await play(page, file('2026-12-29'), 0, 10);
  assert.equal(await text(page, 'result-score'), '10 / 10');
  assert.deepEqual(errors, []);
});

test('each source is counted once a day, with nothing about the player', async () => {
  const { page, counted, go } = await visitor('2026-12-29T15:00:00Z');
  await page.route(/apps\.apple|play\.google/, route => route.fulfill({ status: 204 }));
  await go('?from=dles');
  assert.equal(page.url(), base);
  await page.reload();
  await ready(page);
  await play(page, file('2026-12-29'), 0, 10);
  await page.locator('#share').click();
  await page.locator('#play-store').click();
  await go('?from=Nonsense<b>');
  await page.clock.setSystemTime(new Date('2026-12-30T15:00:00Z'));
  await go();
  await page.clock.setSystemTime(new Date('2027-01-05T15:00:00Z'));
  await go('?from=share');
  await page.clock.setSystemTime(new Date('2027-01-06T15:00:00Z'));
  await go();
  assert.deepEqual(counted, [
    { event: 'visit', from: 'dles' }, { event: 'start', from: 'dles' }, { event: 'finish', from: 'dles' },
    { event: 'share', from: 'dles' }, { event: 'playstore', from: 'dles' },
    { event: 'visit', from: 'other' },
    { event: 'visit', from: 'direct' },
    { event: 'visit', from: 'share' }, { event: 'return3', from: 'dles' },
    { event: 'visit', from: 'direct' },
  ]);
});

test('store links carry the source', async () => {
  const { page, go } = await visitor('2026-12-29T15:00:00Z');
  await go('?from=dles-discord');
  const play = new URL(await page.getAttribute('#play-store', 'href'));
  assert.equal(play.searchParams.get('id'), 'com.rsm.eztrivia');
  assert.equal(play.searchParams.get('utm_source'), 'daily-dles-discord');
  assert.equal(new URLSearchParams(play.searchParams.get('referrer')).get('utm_source'), 'daily-dles-discord');
  const apple = new URL(await page.getAttribute('#app-store', 'href'));
  assert.equal(apple.pathname, '/app/apple-store/id6804526553');
  assert.deepEqual(Object.fromEntries(apple.searchParams), { pt: '127562299', ct: 'daily-dles-discord', mt: '8' });
});

test('a pasted link has a title and a picture', async () => {
  const { page, go } = await visitor('2026-12-29T15:00:00Z');
  await go();
  const meta = name => page.getAttribute(`meta[property="${name}"]`, 'content');
  assert.equal(await page.title(), await meta('og:title'));
  const image = await meta('og:image');
  assert.equal(image, 'https://eztrivia.gamingforward.planitnow.us/daily-preview.png');
  const png = readFileSync(new URL('daily-preview.png', docs));
  assert.deepEqual([png.readUInt32BE(16), png.readUInt32BE(20)], [1200, 630]);
});

test('the GitHub Pages copy forwards to the real address and keeps the source', async () => {
  const { page } = await visitor('2026-12-29T15:00:00Z');
  const home = 'https://eztrivia.gamingforward.planitnow.us/daily';
  await page.route('https://killjoy00.github.io/**', route =>
    route.fulfill({ contentType: 'text/html', body: readFileSync(new URL('daily.html', docs)) }));
  await page.route(home + '*', route => route.fulfill({ contentType: 'text/html', body: 'here' }));
  await page.goto('https://killjoy00.github.io/EZTrivia/daily.html?from=dles');
  await page.waitForURL(home + '?from=dles');
});
