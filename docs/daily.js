/*
 * The Daily Challenge in a browser.
 *
 * The questions come from docs/daily/YYYY-MM-DD.json, which
 * Sources/DailyWebExporter writes from the same Swift code the iPhone app runs.
 * Nothing here chooses, shuffles or scores by its own rules.
 */
(function () {
  'use strict';

  // Address of the visit counter. Empty means nothing is counted or sent.
  const COUNTER = '/daily/count';
  // App Store Connect "provider token" (pt). Apple ignores campaign names without it.
  const APPLE_PROVIDER = '127562299';

  const SHARE_LINK = 'https://eztrivia.gamingforward.planitnow.us/daily?from=share';
  const SOURCES = ['share', 'dles', 'dlelist', '0x9', 'mydailydle', 'dlesgames', 'dlegames', 'dledirectory',
    'dailydles', 'playlin', 'packone', 'dles-discord', 'playmygame', 'football'];
  const SAVE_KEY = 'eztrivia.daily';

  const $ = id => document.getElementById(id);
  const pad = n => String(n).padStart(2, '0');

  // MARK: Calendar. The day changes at the player's own midnight, as in the apps.

  const dateKey = now => now.getFullYear() + '-' + pad(now.getMonth() + 1) + '-' + pad(now.getDate());
  /** Days since January 1, 2026, counted on the calendar so clock changes do not matter. */
  const dayNumber = now =>
    Math.round((Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) - Date.UTC(2026, 0, 1)) / 864e5);
  const nextMidnight = now => new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);

  // MARK: Saved progress. Kept in this browser only.

  let memory = null; // Stands in when the browser refuses storage.

  /**
   * days:  { "362": { picks: [2, 0], at: 1, done: false } }
   *        picks = answers given, at = question on screen, done = all ten answered
   * visit: { day, from } the source of today's visit
   * first: the source that first brought this player
   * seen:  number of different days this browser has opened the page, up to 3
   * sent:  { day, keys } what has already been counted today
   */
  function read() {
    let saved = memory;
    try { saved = JSON.parse(localStorage.getItem(SAVE_KEY)) || memory; } catch (e) { /* unreadable or blocked */ }
    if (!saved || typeof saved !== 'object') saved = {};
    if (!saved.days || typeof saved.days !== 'object') saved.days = {};
    return saved;
  }

  /** Every write starts from what is stored, so two open tabs cannot undo each other. */
  function change(edit) {
    const saved = read();
    edit(saved);
    memory = saved;
    try { localStorage.setItem(SAVE_KEY, JSON.stringify(saved)); } catch (e) { /* kept in memory */ }
    return saved;
  }

  const attempt = day => read().days[day] || { picks: [], at: 0, done: false };

  /** Today counts once played; until then yesterday's streak is still alive. Same rule as DailyStreak.current. */
  function streak(days, today) {
    const played = day => Boolean(days[day] && days[day].done);
    let day = played(today) ? today : today - 1;
    let length = 0;
    while (played(day)) { length += 1; day -= 1; }
    return length;
  }

  // MARK: Where the visit came from, and counting it.

  function sourceFrom(search) {
    const raw = new URLSearchParams(search).get('from');
    if (raw === null || raw === '') return null;
    const name = raw.toLowerCase();
    return SOURCES.includes(name) ? name : 'other';
  }

  /** Sends an event name and a source name. No identifier, no cookie. */
  function count(event, from) {
    if (!COUNTER) return;
    const body = JSON.stringify({ event: event, from: from });
    try {
      if (!navigator.sendBeacon || !navigator.sendBeacon(COUNTER, body)) {
        fetch(COUNTER, { method: 'POST', body: body, keepalive: true, credentials: 'omit' }).catch(() => {});
      }
    } catch (e) { /* counting must never get in the way of playing */ }
  }

  /** At most once a day in this browser, so a reload does not count twice. */
  function countOnce(event, from) {
    const key = event + ':' + from;
    let fresh = false;
    change(saved => {
      if (!saved.sent || saved.sent.day !== openedDay) saved.sent = { day: openedDay, keys: [] };
      fresh = !saved.sent.keys.includes(key);
      if (fresh) saved.sent.keys.push(key);
    });
    if (fresh) count(event, from);
  }

  let openedDay = null;
  let source = 'direct';

  function noteVisit(day) {
    openedDay = day;
    const linked = sourceFrom(location.search);
    let returned = null;
    change(saved => {
      if (linked) saved.visit = { day: day, from: linked };
      else if (!saved.visit || saved.visit.day !== day) saved.visit = { day: day, from: 'direct' };
      source = saved.visit.from;
      if (!saved.first) saved.first = source;
      if (saved.lastDay !== day) {
        saved.lastDay = day;
        const before = saved.seen || 0;
        saved.seen = Math.min(before + 1, 3);
        if (before === 2) returned = saved.first;
      }
    });
    // The name has done its job. Without it, a copied address does not carry it on.
    if (linked && history.replaceState) {
      const rest = new URLSearchParams(location.search);
      rest.delete('from');
      const query = rest.toString();
      history.replaceState(null, '', location.pathname + (query ? '?' + query : '') + location.hash);
    }
    countOnce('visit', source);
    if (returned) count('return3', returned);
    setStoreLinks();
  }

  function setStoreLinks() {
    // A player who comes back directly still belongs to the link that first brought them.
    const from = source === 'direct' ? read().first || 'direct' : source;
    const name = 'daily-' + from;
    $('app-store').href = APPLE_PROVIDER
      ? 'https://apps.apple.com/app/apple-store/id6804526553?pt=' + APPLE_PROVIDER + '&ct=' + name + '&mt=8'
      : 'https://apps.apple.com/app/id6804526553';
    $('play-store').href = 'https://play.google.com/store/apps/details?id=com.rsm.eztrivia&utm_source=' + name +
      '&utm_campaign=web-daily&referrer=' + encodeURIComponent('utm_source=' + name + '&utm_campaign=web-daily');
  }

  // MARK: The round.

  let daily = null;
  let loadCount = 0;

  const outcomes = picks => picks.map((pick, i) => pick === daily.questions[i].correct);
  const correctCount = picks => outcomes(picks).filter(Boolean).length;
  const points = picks => daily.questions.reduce((sum, q, i) => sum + (picks[i] === q.correct ? q.points : 0), 0);
  const grid = picks => outcomes(picks).map(ok => (ok ? '🟩' : '⬜️')).join('');

  /** The same words as RoundSummary.daily in the apps. */
  function shareText(picks, days) {
    const lines = [
      'EZ Trivia Daily #' + daily.number + ' — ' + correctCount(picks) + '/' + daily.questions.length,
      grid(picks),
      points(picks).toLocaleString() + ' points',
    ];
    const run = streak(days, daily.day);
    if (run > 1) lines.push(run + ' day streak 🔥');
    lines.push(SHARE_LINK);
    return lines.join('\n');
  }

  function show(name) {
    for (const id of ['loading', 'problem', 'round', 'result']) $(id).hidden = id !== name;
    $('apps').hidden = name !== 'result' && name !== 'problem';
  }

  async function load() {
    const now = new Date();
    const key = dateKey(now);
    const day = dayNumber(now);
    const turn = ++loadCount;
    daily = null;
    show('loading');
    noteVisit(day);
    let data;
    try {
      const response = await fetch('daily/' + key + '.json');
      if (response.status === 404) return turn === loadCount && problem('Today\'s ten are not on the web. You can play them in the free app.', false);
      if (!response.ok) throw new Error('HTTP ' + response.status);
      data = await response.json();
      if (data.date !== key || data.day !== day || data.questions.length !== 10) throw new Error('wrong day');
    } catch (e) {
      if (turn === loadCount) problem('Today\'s questions did not load. Check your connection and try again.', true);
      return;
    }
    if (turn !== loadCount) return;
    daily = data;
    $('title').textContent = 'Daily #' + daily.number;
    draw(false);
  }

  function problem(text, canRetry) {
    $('problem-text').textContent = text;
    $('retry').hidden = !canRetry;
    show('problem');
  }

  /** Draws whatever the saved progress says, so a reload lands in the same place. */
  function draw(moveFocus) {
    const now = attempt(daily.day);
    if (now.at >= daily.questions.length) drawResult(moveFocus);
    else drawQuestion(now, moveFocus);
  }

  function drawQuestion(now, moveFocus) {
    const question = daily.questions[now.at];
    const answered = now.picks.length > now.at;
    $('count').textContent = 'QUESTION ' + (now.at + 1) + ' OF ' + daily.questions.length;
    $('score').textContent = correctCount(now.picks) + ' correct';
    $('bar').style.width = ((now.at + 1) * 100 / daily.questions.length) + '%';
    $('category').textContent = question.category;
    const flag = $('flag');
    flag.hidden = !question.flag;
    if (question.flag) flag.src = 'daily/flags/' + question.flag + '.png';
    else flag.removeAttribute('src');
    $('prompt').textContent = question.prompt;

    $('answers').replaceChildren(...question.answers.map((text, index) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'answer';
      const letter = document.createElement('span');
      letter.className = 'letter';
      letter.setAttribute('aria-hidden', 'true');
      letter.textContent = 'ABCD'[index];
      const words = document.createElement('span');
      words.className = 'words';
      words.textContent = text;
      button.append(letter, words);
      button.addEventListener('click', () => answer(now.at, index));
      return button;
    }));
    $('feedback').replaceChildren();
    $('next-bar').hidden = true;
    show('round');
    if (answered) reveal(question, now, false);
    if (moveFocus) {
      window.scrollTo(0, 0);
      $('prompt').focus({ preventScroll: true });
    }
  }

  function answer(index, pick) {
    let accepted = false;
    const saved = change(state => {
      const now = state.days[daily.day] || { picks: [], at: 0, done: false };
      state.days[daily.day] = now;
      if (now.done || now.at !== index || now.picks.length !== index) return;
      now.picks.push(pick);
      now.done = now.picks.length === daily.questions.length;
      accepted = true;
    });
    const now = saved.days[daily.day];
    // Another tab got here first: show what was really answered.
    if (!accepted) {
      if (now.at !== index || now.picks.length <= index || $('next-bar').hidden) draw(true);
      return;
    }
    if (index === 0) countOnce('start', source);
    if (now.done) countOnce('finish', source);
    reveal(daily.questions[index], now, true);
  }

  function reveal(question, now, moveFocus) {
    const pick = now.picks[now.at];
    const right = pick === question.correct;
    [...$('answers').children].forEach((button, index) => {
      button.setAttribute('aria-disabled', 'true');
      if (index !== question.correct && index !== pick) return;
      const verdict = document.createElement('span');
      verdict.className = 'verdict';
      verdict.textContent = index === question.correct ? '✓ Correct' : '✗ Your answer';
      button.classList.add(index === question.correct ? 'right' : 'wrong');
      button.querySelector('.words').append(verdict);
    });
    const line = (text, name) => {
      const p = document.createElement('p');
      if (name) p.className = name;
      p.textContent = text;
      return p;
    };
    const strong = line('', '');
    strong.append(Object.assign(document.createElement('strong'),
      { textContent: 'Correct answer: ' + question.answers[question.correct] }));
    $('feedback').replaceChildren(
      line(right ? 'Correct!' : 'Good try!', right ? 'head good' : 'head bad'), strong, line(question.explanation));
    $('score').textContent = correctCount(now.picks) + ' correct';
    $('next').textContent = now.at === daily.questions.length - 1 ? 'See your score' : 'Next question';
    $('next-bar').hidden = false;
    if (moveFocus) {
      $('feedback').scrollIntoView({ block: 'nearest' });
      $('next').focus({ preventScroll: true });
    }
  }

  function advance() {
    change(state => {
      const now = state.days[daily.day];
      if (now && now.picks.length > now.at) now.at += 1;
    });
    draw(true);
  }

  // MARK: The result.

  function drawResult(moveFocus) {
    const days = read().days;
    const picks = days[daily.day].picks;
    $('result-title').textContent = 'Daily #' + daily.number + ' complete';
    $('result-score').textContent = correctCount(picks) + ' / ' + daily.questions.length;
    $('result-grid').textContent = grid(picks);
    $('result-grid').setAttribute('aria-label', outcomes(picks)
      .map((ok, i) => 'Question ' + (i + 1) + (ok ? ' correct' : ' wrong')).join(', '));
    $('result-points').textContent = points(picks).toLocaleString();
    $('result-streak').textContent = streak(days, daily.day);
    $('share-note').textContent = '';
    $('share-text').hidden = true;
    show('result');
    tick();
    if (moveFocus) {
      window.scrollTo(0, 0);
      $('result-title').focus({ preventScroll: true });
    }
  }

  const isNewDay = () => daily !== null && dateKey(new Date()) !== daily.date;

  function tick() {
    if (!daily || $('result').hidden) return;
    const now = new Date();
    const ready = isNewDay();
    $('play-new').hidden = !ready;
    if (ready) {
      $('countdown').textContent = 'A new Daily is ready.';
      return;
    }
    const left = Math.max(0, Math.ceil((nextMidnight(now) - now) / 1000));
    $('countdown').textContent = 'Next Daily in ' + Math.floor(left / 3600) + ':' +
      pad(Math.floor(left / 60) % 60) + ':' + pad(left % 60);
  }

  async function share() {
    const days = read().days;
    const text = shareText(days[daily.day].picks, days);
    const note = $('share-note');
    note.textContent = '';
    // Phones have a share sheet worth using. On a computer, copying is what people expect.
    const phone = window.matchMedia('(pointer: coarse)').matches;
    if (phone && navigator.share) {
      try {
        await navigator.share({ text: text });
        count('share', source);
        return;
      } catch (e) {
        if (e && e.name === 'AbortError') return; // The player closed the sheet.
      }
    }
    try {
      await navigator.clipboard.writeText(text);
      note.textContent = 'Copied. Paste it into any chat.';
    } catch (e) {
      const box = $('share-text');
      box.value = text;
      box.hidden = false;
      box.focus();
      box.select();
      note.textContent = 'Copy the text below.';
    }
    count('share', source);
  }

  /**
   * A tab left open overnight. A round in progress may be finished and still
   * counts for its own day; anything else moves on to the new day.
   */
  function cameBack() {
    if (!daily) return;
    const now = attempt(daily.day);
    const playing = now.picks.length > 0 && now.at < daily.questions.length;
    if (isNewDay() && !playing) load();
    else tick();
  }

  // MARK: Wiring.

  // Holding Enter on an answer must not run straight past its explanation.
  $('next').addEventListener('keydown', event => { if (event.repeat) event.preventDefault(); });
  $('next').addEventListener('click', advance);
  $('share').addEventListener('click', share);
  $('retry').addEventListener('click', load);
  $('play-new').addEventListener('click', load);
  $('app-store').addEventListener('click', () => count('appstore', source));
  $('play-store').addEventListener('click', () => count('playstore', source));
  document.addEventListener('visibilitychange', () => { if (!document.hidden) cameBack(); });
  window.addEventListener('pageshow', event => { if (event.persisted) cameBack(); });
  window.addEventListener('storage', event => {
    if (event.key === SAVE_KEY && daily) draw(false);
  });
  window.setInterval(tick, 1000);
  load();
})();
