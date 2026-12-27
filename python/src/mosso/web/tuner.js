async function api(path, body, raw) {
  const o = body === undefined ? {} : {method: 'POST', headers: {'X-Flywheel': '1'}, body: raw ? body : JSON.stringify(body)};
  let r;
  try { r = await fetch('/api/' + path, o); } catch { throw Object.assign(Error('The tuner program does not run. Start it again: mosso serve'), {dead: true}); }
  const j = await r.json();
  if (!r.ok) throw Error(j.error || r.status);
  return j;
}
// a small wheel to turn while the robot starts.
function flick(el) {
  el.innerHTML = '<div class="knob"><i class="knurl"></i><i class="face"></i><i class="hole"></i></div>';
  const hub = [...el.querySelectorAll('.knurl,.hole')];
  let a = 0, v = 0, grab = null, last = 0, seen = 0;
  const angle = e => { const b = el.getBoundingClientRect(); return Math.atan2(e.clientY - b.y - b.height / 2, e.clientX - b.x - b.width / 2) * 180 / Math.PI; };
  const turn = d => { a += d; for (const h of hub) h.style.rotate = a.toFixed(2) + 'deg'; if (Math.abs(a - seen) > 30) { seen = a; tick(1600); } };
  const step = now => {
    if (grab != null) return;
    const dt = Math.min(50, now - last);
    last = now;
    turn(v * dt);
    v *= Math.exp(-dt / 1400);
    if (Math.abs(v) > .004) requestAnimationFrame(step);
  };
  el.onpointerdown = e => { el.setPointerCapture(e.pointerId); grab = angle(e); v = 0; last = e.timeStamp; };
  el.onpointermove = e => {
    if (grab == null) return;
    const now = angle(e), d = (now - grab + 540) % 360 - 180, dt = Math.max(1, e.timeStamp - last);
    grab = now; last = e.timeStamp;
    turn(d);
    v = v * .6 + Math.max(-2, Math.min(2, d / dt)) * .4;
  };
  el.onpointerup = el.onpointercancel = e => {
    if (e.timeStamp - last > 80 || look.motion != 'full') v = 0;
    grab = null; last = performance.now();
    requestAnimationFrame(step);
  };
}
const pct = v => v == null ? '-' : num(v * 100, 1) + ' %';
const q = encodeURIComponent;
const cap = s => s[0].toUpperCase() + s.slice(1);
const TAGS = {slow: 'slow to recover', noisy: 'loud or not smooth', overshoot: 'goes above the target', drops: 'loses too much speed', inaccurate: 'holds the wrong speed'};
const WEIGHTS = {rise: 'time to reach speed', settle: 'time to become stable', overshoot: 'speed above target', steady_error: 'speed error', oscillation: 'speed ripple', recovery: 'recovery after a shot', dip: 'speed loss from a shot', effort: 'smooth motor power', power: 'low motor power'};
const HELP = [
  [/encoder does not|no motion/, 'Examine the encoder cable and the motor name in the robot setup.'],
  [/direction/, 'Open the robot setup and change reverse for the motor.'],
  [/battery|voltage/, 'Charge the battery or install a new one.'],
  [/not complete|stopped/, 'The match gains on the robot did not change.'],
  [/connect|OpMode/, 'Connect to the robot Wi-Fi and start the mosso tuner OpMode.']];

const date = d => isNaN(d) ? '' : d.toLocaleString('en', {day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'});
function resultName(id) {
  const m = id.match(/^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)-(.+)$/);
  return m ? [m[7] == 'auto' ? 'auto tune' : m[7], date(new Date(+m[1], m[2] - 1, +m[3], +m[4], +m[5], +m[6]))] : [id, ''];
}
function runName(n) {
  const m = n.match(/^(\d{10})-(\w+)\.csv$/);
  return m ? [m[2] == 'open' ? 'more motor data' : PLANS[m[2]]?.[0] || m[2], date(new Date(m[1] * 1000))] : [n.replace(/\.csv$/, ''), 'added file'];
}
function evidence(e) {
  return e == 'measured' || /^physical|^measured/.test(e) ? ['tested on robot', 'real'] : /robot/.test(e) ? ['simulated robot', ''] : ['not tested', ''];
}
const badge = e => { const [t, c] = evidence(e); return `<span class="badge ${c}">${t}</span>`; };
const stat = (t, v, unit = '') => `<div class="stat"><span>${t}</span><b>${v}${unit && v != '-' ? `<i>${unit}</i>` : ''}</b></div>`;

let S = null, cfg = null, motors = {}, page = '', phase = '', dismissed = false, liveOnce = false, waiting = false, openId = 0;

$('bar').innerHTML = BAR;
$('brand').innerHTML = LOGO;
settings($('look'));
flick($('toy'));
const feed = new Feed(n => api('robot/state?since=' + n), c => api('robot/command', c), onLive, () => page == 'drive' || feed.owner || phase == 'run' ? 120 : 700);
feed.max = 5000;
const vel = chart($('l-vel'), 'speed, RPM', 'time, s', [['target', '--ref', 1], ['measured', '--s1']], room(378, 330));
const runVel = chart($('run-chart'), 'speed, RPM', 'time, s', [['target', '--ref', 1], ['measured', '--s1']], room(440, 320));
const knob = dial($('dial'), act(async v => { if (feed.s?.mode == 'spin' && feed.owner) await feed.spin(v); }));

const stop = act(async () => {
  feed.owner = false;
  const sent = await Promise.allSettled([api('robot/command', {cmd: 'stop'}), api('auto/cancel', {})]);
  if (sent[0].status == 'rejected') throw Error('Stop failed. Press STOP on the Driver Station. ' + sent[0].reason.message);
  toast('stop sent');
});
$('stop').onclick = stop;
addEventListener('keydown', e => { if (e.key == 'Escape' && (risky(feed) || phase == 'run')) stop(); });

for (const b of document.querySelectorAll('[data-close]')) b.onclick = () => b.closest('dialog').close();
const driveStats = (e, p, l) => { $('l-stats').innerHTML = stat('error, RPM', e) + stat('power, %', p) + stat('loop time, ms', l); };
driveStats('-', '-', '-');
function onLive(f, fresh) {
  showBar(f);
  const s = f.s, on = moving(s), auto = S?.auto && !S.auto.done;
  if (fresh) for (const u of [vel, runVel]) if (shown(u)) u.setData([f.d[0], aim(f.d[1]), f.d[2]]);
  if (s && !s.missing && !liveOnce) { liveOnce = true; readConfig().catch(() => { liveOnce = false; }); }
  if (!s) liveOnce = false;
  if (page == 'drive') {
    knob.show(f.last(2) ?? 0, turns(f));
    const ready = s?.online && !auto && s.mode != 'run' && !s.saving, tuned = cfg && isTuned(cfg);
    $('spin').disabled = !ready || !tuned;
    $('spin').firstChild.textContent = !s?.online ? 'robot is not ready' : auto ? 'auto tune is active' : !tuned ? 'run auto tune first' : s.mode == 'spin' ? 'hold to restart' : 'hold to spin';
    allow(ready, tuned);
    $('shot-keys').hidden = !(s?.mode == 'run' && !auto);
    driveStats(on ? Math.round(f.last(2) - f.last(1)) : '-', s?.online && f.last(3) != null ? Math.round(f.last(3) * 100) : '-', s?.online ? num(s.loopMs, 2) : '-');
  }
  tune();
}

const TIPS = {
  max: 'The tuner keeps the flywheel below this speed. It is a safety limit in RPM of the flywheel, not in ticks per second. Battery voltage does not change it.',
  free: 'The speed of the motor shaft at full power without load. Use RPM, not ticks per second. RPM = ticks per second x 60 / encoder ticks for each turn.',
  volts: 'The battery voltage at which you measured the top speed. A data sheet uses 12 V. The tool converts the speed to 12 V.',
  dir: 'All motors must push the flywheel the same way. Two motors that face each other usually need opposite directions.'
};
async function readConfig() {
  cfg = await api('robot/config');
  const h = await api('robot/setup');
  feed.max = knob.max = cfg.limits.maxRpm;
  knob.set(knob.target, 1);
  $('facts').innerHTML = [['motor', motors[h.motor]?.name || h.motor], ['ratio', num(h.ratio)], ['motor top speed', `${Math.round(h.freeRpm)} RPM at ${num(h.freeVolts)} V`], ['speed limit', Math.round(h.maxRpm) + ' RPM'],
    [h.motors.length > 1 ? 'names' : 'name', h.motors.map((m, i) => m + (h.reversed[i] ? ' (reversed)' : '')).join(', ')], ['gains', isTuned(cfg) ? cfg.name : 'none']]
    .map(([a, b]) => `<div><dt>${a}</dt><dd>${esc(b)}</dd></div>`).join('');
  const rows = $('facts').querySelectorAll('dt');
  tip(rows[2], TIPS.free);
  tip(rows[3], TIPS.max);
  readConfig.setup = h;
  if ($('g-send').disabled) gains.fill(cfg);
}

// tune
const ASKS = {shoot: 'ready for balls', rate: 'how did it shoot?', clear: 'remove all balls'};
const STAGES = [['measure', /^collect|^read/], ['model', /^identify/], ['search', /^optimize|^check|^refine/], ['test', /^validate|^keep/], ['shots', /^shoot/]];
const TITLES = ['measuring the motor', 'building the motor model', 'finding the best gains', 'testing on the robot', 'shooting test'];
const TEXTS = ['The flywheel turns at different powers, then coasts. Keep the area clear.', 'The motor is off. It starts again soon.', 'The computer tries many gains in simulation. The motor is off, but it starts again after this step.', 'The flywheel turns. Keep the area clear.', 'Feed single balls, 1 s apart or more.'];
const speeds = [];
function drawSpeeds() {
  for (const b of $('speeds').querySelectorAll('.chip')) b.remove();
  speeds.sort((a, b) => a - b).forEach(v => {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'chip'; b.innerHTML = `${v}<svg width="10" height="10" viewBox="0 0 10 10" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="m1 1 8 8M9 1 1 9"/></svg>`;
    b.setAttribute('aria-label', `remove ${v} RPM`);
    b.onclick = () => { speeds.splice(speeds.indexOf(v), 1); drawSpeeds(); $('speed-in').focus(); };
    $('speeds').insertBefore(b, $('speed-in'));
  });
}
function addSpeeds() {
  for (const v of list($('speed-in').value)) {
    if (!(v >= .05 * feed.max && v <= feed.max)) throw Error(`a speed must be from ${Math.ceil(.05 * feed.max)} to ${Math.floor(feed.max)} RPM of the flywheel`);
    if (!speeds.includes(v)) speeds.push(v);
  }
  $('speed-in').value = '';
  drawSpeeds();
}
$('speed-in').onkeydown = act(e => {
  if (e.key == 'Enter' || e.key == ',' || e.key == ' ') { e.preventDefault(); addSpeeds(); }
  if (e.key == 'Backspace' && !e.target.value && speeds.length) { speeds.pop(); drawSpeeds(); }
});
$('speed-in').onblur = act(addSpeeds);
segment($('a-ctl'), [['custom', 'custom'], ['hub', 'hub PIDF']], 'custom');
segment($('a-effort'), [['quick', 'quick'], ['normal', 'normal'], ['thorough', 'thorough']], 'normal');
hold($('a-go'), async () => {
  addSpeeds();
  await api('auto/start', {controller: $('a-ctl').value, speeds, effort: $('a-effort').value, shooting: $('a-shoot').checked, clear: true});
  dismissed = false;
  await status();
});
$('a-next').onclick = act(() => api('robot/command', {cmd: 'next'}));
$('a-cancel').onclick = stop;
$('url-form').onsubmit = act(async e => { e.preventDefault(); await api('robot/url', {url: $('url').value}); feed.reset(); liveOnce = false; toast('address changed'); });
$('run-steps').innerHTML = STAGES.map(([t]) => `<li>${t}<div class="track"><i></i></div></li>`).join('');

function tune() {
  if (!S) return;
  const a = S.auto, s = feed.s, busy = a && !a.done;
  const next = busy ? 'run' : a && !dismissed ? 'done' : s?.online ? 'ready' : 'connect';
  if (next != phase) {
    const old = phase;
    phase = next;
    for (const k of ['connect', 'ready', 'run', 'done']) $('t-' + k).hidden = k != phase;
    if (phase == 'done') done(a);
    if (old && page == 'tune') scrollTo(0, 0);
  }
  if (phase == 'connect') {
    $('setup-early').disabled = !s || s.missing;
    $('s-error').hidden = !s?.missing && !s?.message?.startsWith('setup error');
    $('s-error').firstElementChild.textContent = cap(s?.message || ' ');
    for (const [id, ok, n] of [['s-wifi', !!s, 1], ['s-op', !!s?.online, 2]]) {
      $(id).className = ok ? 'ok' : '';
      $(id).firstElementChild.innerHTML = ok ? '<svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><title>complete</title><path d="m3 9.5 4 4 8-9"/></svg>' : n;
    }
  }
  $('a-version').hidden = !s?.versionProblem;
  $('a-version').firstChild.textContent = s?.versionProblem || '';
  $('a-go').disabled = !!s?.versionProblem;
  $('a-weak').hidden = !(s?.online && !moving(s) && feed.last(4) < 12);
  if (phase != 'run') return;
  const shoot = a.wait?.kind, i = shoot ? 4 : Math.max(0, STAGES.findIndex(x => x[1].test(a.step))), part = a.detail.match(/(\d+)\/(\d+)/);
  const p = part ? (part[1] - .5) / part[2] : a.progress, detail = a.detail ? cap(a.detail) : '';
  $('run-title').textContent = ASKS[shoot] || TITLES[i];
  $('run-text').textContent = shoot ? '' : TEXTS[i] + (detail ? ` ${detail}.` : '');
  [...$('run-steps').children].forEach((li, k) => {
    li.className = k < i ? 'ok' : k == i ? (p || shoot ? 'on' : 'on wait') : '';
    li.querySelector('i').style.width = k == i && p ? p * 100 + '%' : '';
  });
  const spins = Math.abs(feed.last(2) ?? 0) > 60, go = $('run-ask').querySelector('[data-a=continue]');
  if (go && spins) $('run-title').textContent = 'wait, the flywheel still turns';
  if (go && !go.sent) go.disabled = spins;
  $('a-next').hidden = a.step != 'shoot' || !!shoot;
  const key = a.wait ? a.wait.kind + a.log.length : '';
  if (key != tune.asked) { tune.asked = key; ask(a.wait); }
}

const feedback = () => `<div class="stack tight"><h3>rating <span class="dim small">5 = good</span></h3><div class="rate" role="group" aria-label="rating">${[1, 2, 3, 4, 5].map(n => `<button type="button" class="chip" data-rate="${n}" aria-pressed="false">${n}</button>`).join('')}</div></div>
  <div class="stack tight"><h3>problems that you saw</h3><div class="row">${S.tags.map(t => `<button type="button" class="chip" data-tag="${t}" aria-pressed="false">${TAGS[t] || t}</button>`).join('')}</div></div>
  <label class="f">note<input data-note></label>`;
function bindFeedback(el) {
  for (const b of el.querySelectorAll('[data-rate],[data-tag]')) b.onclick = () => {
    const on = b.getAttribute('aria-pressed') != 'true';
    if (b.dataset.rate) for (const x of el.querySelectorAll('[data-rate]')) x.setAttribute('aria-pressed', false);
    b.setAttribute('aria-pressed', on);
  };
}
const readFeedback = el => ({
  rating: +el.querySelector('[data-rate][aria-pressed=true]')?.dataset.rate || null, reject: false, note: el.querySelector('[data-note]').value,
  tags: [...el.querySelectorAll('[data-tag][aria-pressed=true]')].map(b => b.dataset.tag)
});
function ask(w) {
  const e = $('run-ask');
  e.hidden = !w;
  e.innerHTML = '';
  if (!w) return;
  const rate = w.kind == 'rate', clear = w.kind == 'clear';
  e.innerHTML = (rate ? feedback() : `<p>${esc(w.text)}</p>`) + `<div class="row"><button class="key main big" data-a="${rate ? 'accept' : 'continue'}"><span>${rate ? 'keep these gains' : clear ? 'hold to start the test' : 'hold to start shots'}</span></button><button class="key big" data-a="${rate ? 'refine' : 'skip'}">${rate ? 'tune again with this feedback' : clear ? 'keep the old gains' : 'skip this test'}</button></div>`;
  bindFeedback(e);
  for (const b of e.querySelectorAll('[data-a]')) {
    const send = async () => {
      for (const x of e.querySelectorAll('[data-a]')) x.disabled = x.sent = true;
      try { await api('auto/answer', {action: b.dataset.a, feedback: rate ? readFeedback(e) : {}}); await status(); } finally { for (const x of e.querySelectorAll('[data-a]')) x.disabled = x.sent = false; }
    };
    if (b.dataset.a == 'continue') hold(b, send); else b.onclick = act(send);
  }
  if (page == 'tune') $('run-title').focus({preventScroll: true});
}

async function done(a) {
  const el = $('t-done');
  liveOnce = false;
  recent();
  if (a.error) {
    const hint = HELP.find(h => h[0].test(a.error));
    el.innerHTML = `<h1 tabindex="-1">auto tune stopped</h1><p class="note"><span>${esc(cap(a.error))}</span></p>${hint ? `<p class="lead">${hint[1]}</p>` : ''}${a.result ? '<p class="lead">One result passed its robot test before the stop. It is not on the robot.</p>' : ''}
      <div class="row"><button class="key main big" data-again>try again</button>${a.result ? `<a class="key big" href="#result/${q(a.result)}">open the result</a>` : ''}</div>`;
  } else {
    el.innerHTML = `<h1 tabindex="-1">your flywheel is tuned</h1><p class="lead">The gains are on the robot. To use them in your robot code, call <code>Flywheel.load(hardwareMap)</code>.</p><div data-body></div><div class="row"><a class="key main big" href="#result/${q(a.result)}">open the result</a><button class="key big" data-again>tune again</button></div>`;
    api('result?id=' + q(a.result)).then(r => { el.querySelector('[data-body]').innerHTML = summary(r) + r.warnings.filter(w => /cannot hold|candidate fails|misses the/.test(w)).map(w => `<p class="note" style="margin-top:12px"><span>${esc(cap(w))}</span></p>`).join(''); }).catch(e => toast(e.message));
  }
  el.querySelector('[data-again]').onclick = () => { dismissed = true; tune(); };
}

// setup
for (const [id, t] of [['c-max', TIPS.max], ['c-free', TIPS.free], ['c-volts', TIPS.volts]]) tip(document.querySelector(`label[for=${id}]`).parentNode, t);
tip($('c-dir'), TIPS.dir);
const drawAdd = () => { $('c-add').textContent = $('c-motors').children.length > 1 ? 'add motor' : 'add second motor'; };
function motorRow(name = '', reversed = false) {
  const d = document.createElement('div');
  d.className = 'motor';
  d.innerHTML = '<input aria-label="motor name" placeholder="motor name"><div></div><button type="button" class="key icon" aria-label="remove motor"><svg viewBox="0 0 18 18" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M4 9h10"/></svg></button>';
  d.children[0].value = name;
  segment(d.children[1], [['', 'forward'], ['1', 'reverse']], reversed ? '1' : '');
  d.children[1].setAttribute('aria-label', 'direction');
  d.lastChild.onclick = () => { if ($('c-motors').children.length > 1) d.remove(); setupChanged(); };
  $('c-motors').append(d);
  setupChanged();
}
$('setup-open').onclick = $('setup-early').onclick = act(async () => {
  await readConfig();
  const h = readConfig.setup;
  $('c-motor').innerHTML = (motors[h.motor] ? '' : `<option value="${esc(h.motor)}">${esc(h.motor)}</option>`) + Object.entries(motors).map(([k, m]) => `<option value="${esc(k)}">${esc(m.name)}</option>`).join('');
  $('c-motor').value = h.motor;
  $('c-ratio').value = +h.ratio.toFixed(6);
  $('c-max').value = +h.maxRpm.toFixed(1);
  $('c-free').value = +h.freeRpm.toFixed(1);
  $('c-volts').value = h.freeVolts;
  $('c-motors').innerHTML = '';
  h.motors.forEach((m, i) => motorRow(m, h.reversed[i]));
  setupChanged();
  $('setup').showModal();
});
function setupChanged() {
  const h = readConfig.setup, m = motors[$('c-motor').value], free = +$('c-free').value * 12 / (+$('c-volts').value || 12);
  const drive = $('c-motor').value != h.motor || Math.abs(+$('c-ratio').value - h.ratio) > 1e-6;
  $('c-warn').hidden = !drive && $('c-motors').children.length == h.motors.length;
  const odd = m && free > 0 && (free < .6 * m.free_rpm || free > 1.3 * m.free_rpm);
  $('c-odd').hidden = !odd;
  $('c-odd').firstChild.textContent = odd ? `The data sheet of this motor says ${m.free_rpm} RPM at 12 V. Make sure that your value is not in ticks per second.` : '';
  drawAdd();
  return drive;
}
$('c-motor').onchange = () => {
  const m = motors[$('c-motor').value], h = readConfig.setup, back = $('c-motor').value == h.motor;
  $('c-free').value = back ? +h.freeRpm.toFixed(1) : m.free_rpm;
  $('c-volts').value = 12;
  $('c-max').value = setupChanged() ? '' : +h.maxRpm.toFixed(1);
};
$('c-ratio').oninput = () => { $('c-max').value = setupChanged() ? '' : +readConfig.setup.maxRpm.toFixed(1); };
$('c-free').oninput = $('c-volts').oninput = setupChanged;
$('c-add').onclick = () => { motorRow(); $('c-motors').lastChild.firstChild.focus(); };
$('setup').firstChild.onsubmit = act(async e => {
  e.preventDefault();
  const rows = [...$('c-motors').children].map(d => [d.firstChild.value.trim(), !!d.children[1].value]).filter(r => r[0]);
  if (!rows.length) throw Error('enter a motor name');
  if (!(+$('c-ratio').value > 0)) throw Error('the ratio must be more than 0');
  const r = await api('robot/setup', {motor: $('c-motor').value, ratio: +$('c-ratio').value, maxRpm: +$('c-max').value || null, freeRpm: +$('c-free').value || null, freeVolts: +$('c-volts').value || null, hardware: {motors: rows.map(x => x[0]), reversed: rows.map(x => x[1])}});
  $('setup').close();
  $('g-send').disabled = true;
  await readConfig();
  toast('setup sent' + (r.cleared ? ', gains cleared' : '') + '. If you changed a motor name or direction, start the OpMode again.');
});

// drive
hold($('spin'), () => { if (!knob.target) throw Error('set a speed with the knob'); return feed.spin(knob.target); });
const allow = testList($('tests'), $('l-speeds'), feed);
$('l-mark').onclick = act(() => api('robot/command', {cmd: 'mark'}));
$('l-next').onclick = act(() => api('robot/command', {cmd: 'next'}));
const gains = gainFields($('g-fields'), dirty => { $('g-send').disabled = $('g-load').disabled = !dirty || !cfg; });
$('g-load').onclick = act(async () => { $('g-send').disabled = true; await readConfig(); });
$('g-send').onclick = act(async () => {
  const c = gains.read(structuredClone(cfg));
  c.name = 'manual';
  c.meta = {};
  await api('robot/config', c);
  $('g-send').disabled = true;
  await readConfig();
  toast('gains sent');
});
$('g-undo').onclick = act(async () => {
  await api('robot/undo', {});
  $('g-send').disabled = true;
  await readConfig();
  toast(`the robot uses ${cfg.name}`);
});
addEventListener('beforeunload', e => { if (phase == 'run') e.preventDefault(); });

// library
segment($('lib-kind'), [['results', 'results'], ['data', 'recordings']], 'results', k => { location.hash = k == 'data' ? 'recordings' : 'library'; });
const picked = el => [...el.querySelectorAll('input[type=checkbox]:checked')].map(x => x.value);
async function recent() {
  const r = (await api('results')).results;
  $('recent').innerHTML = '<h2>recent results</h2>' + (r.slice(0, 20).map(x => { const [n, d] = resultName(x.id); return `<a href="#result/${q(x.id)}"><b>${esc(n)}</b><span>${esc(d)}</span></a>`; }).join('') || '<p class="dim small">Your results show here.</p>');
  mark();
  return r;
}
async function results() {
  const el = $('lib-results'), r = await recent();
  if (!r.length) { el.innerHTML = '<div class="empty"><h2>no results</h2><p class="dim">Run auto tune to make the first one.</p><a class="key main" href="#tune">tune</a></div>'; return; }
  el.innerHTML = `<div class="row"><p class="dim">Select two or more to compare them.</p><button class="key push" id="r-compare" disabled>compare</button></div><div class="list">${r.map(x => {
    const [n, d] = resultName(x.id);
    return `<div class="item"><input type="checkbox" value="${esc(x.id)}" aria-label="select ${esc(n)}, ${esc(d)}"><a href="#result/${q(x.id)}"><b>${esc(n)}</b><span>${esc([d, x.controller == 'hub' ? 'hub PIDF' : 'custom', motors[x.motor]?.name || x.motor].filter(Boolean).join(', '))}</span></a>${badge(x.evidence)}</div>`;
  }).join('')}</div>`;
  el.onchange = () => { $('r-compare').disabled = picked(el).length < 2; };
  $('r-compare').onclick = () => { location.hash = 'compare/' + picked(el).map(q).join(','); };
}
async function recordings() {
  const el = $('d-list'), old = picked(el), f = (await api('data')).files.reverse();
  el.innerHTML = f.map(n => { const [t, d] = runName(n); return `<div class="item"><input type="checkbox" value="${esc(n)}" ${old.includes(n) ? 'checked' : ''} aria-label="select ${esc(t)}, ${esc(d)}"><a href="#recording/${q(n)}"><b>${esc(t)}</b><span>${esc(d)}</span></a></div>`; }).join('')
    || '<div class="empty"><h2>no recordings</h2><p class="dim">Copy them from the robot, or add CSV files.</p></div>';
  el.onchange = () => { $('d-tune').disabled = !picked(el).length || !S?.job.done; };
  el.onchange();
  $('folder').textContent = 'files are in ' + (S?.folder || 'runs');
}
$('d-file').onchange = act(async e => { for (const f of e.target.files) await api('data?name=' + q(f.name.replace(/[^\w.-]/g, '_')), await f.text(), true); e.target.value = ''; recordings(); });
$('d-pull').onclick = act(async () => { const n = (await api('robot/pull', {})).names.length; toast(n ? `${n} new recording${n > 1 ? 's' : ''}` : 'no new recordings'); recordings(); });
$('job-stop').onclick = act(() => api('job/cancel', {}));
$('d-tune').onclick = () => $('tune-from').showModal();
$('tune-from').firstChild.onsubmit = act(async e => {
  e.preventDefault();
  const w = {}, s = list($('t-speeds').value), drop = +$('t-drop').value;
  if (drop < 0 || drop > 50) throw Error('the speed loss must be more than 0 and not more than 50 %');
  for (const i of document.querySelectorAll('[data-w]')) if (i.value && i.value != i.defaultValue) w[i.dataset.w] = +i.value;
  await api('tune', {files: picked($('d-list')), controller: $('t-ctl').value, params: $('t-params').value, ff_mode: $('t-ff').value, voltage: $('t-volt').value, speeds: s.length ? s : null,
    drop: drop / 100, effort: $('t-effort').value, name: $('t-name').value || 'tuned', weights: Object.keys(w).length ? w : null, presets: ['balanced', 'fast', 'smooth']});
  waiting = true;
  $('tune-from').close();
});

// views
const back = (h, t) => `<div><a class="key quiet" style="margin-left:-12px" href="#${h}"><svg viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m11 3-6 6 6 6"/></svg>${t}</a></div>`;
const worst = a => { const v = a.filter(x => x != null); return v.length ? Math.max(...v) : null; };
function summary(r, badged) {
  const m = r.measured, s = m?.steps || [], c = r.candidates[r.chosen].robust.median, shots = worst(r.shooting.map(x => x.recovery));
  const from = m && badged ? 'The worst value of the test.' : !m ? 'From the simulation only. The robot did not test these gains.' : m.simulated ? 'From a simulated robot. The worst value of the test.' : 'Measured on your robot. The worst value of the test.';
  return `<div class="stack tight"><div class="stats">${m ? stat('time to speed', num(worst(s.filter(x => x.rpm > x.start).map(x => x.rise_total)), 2), 's') : ''}${stat('above target', ((m ? worst(s.map(x => x.overshoot)) : c.overshoot) * 100).toFixed(1), '%')}${stat('speed error', ((m ? worst(s.map(x => x.steady_error)) : c.steady_error) * 100).toFixed(1), '%')}${m ? stat('recovery after a shot', num(shots, 2), 's') : stat('failed hard cases', (r.candidates[r.chosen].robust.fail_share * 100).toFixed(1), '%')}</div><p class="dim small">${from}</p></div>`;
}
const remove = (kind, name, to) => act(async () => {
  if (!confirm(`Delete this ${kind} from the computer?`)) return;
  await api('delete', {kind, name});
  await recent();
  location.hash = to;
  toast(kind + ' deleted');
});
async function openRecording(name, my) {
  const v = await api('data/view?name=' + q(name)), el = $('p-view'), [t, d] = runName(name);
  if (my != openId) return;
  clear(el);
  el.innerHTML = `${back('recordings', 'recordings')}<div class="stack tight"><h1 tabindex="-1">${esc(t)}</h1><p class="lead">${esc(d)}${v.simulated ? '. Simulated robot' : ''}</p></div>
    ${v.usable ? '' : '<p class="note"><span>The tuner cannot use this recording.</span></p>'}${v.issues.map(i => `<p class="note"><span>${esc(cap(i))}</span></p>`).join('')}
    <div><button class="key" id="v-del">delete recording</button></div>
    <div class="stats">${stat('rows', v.timing.rows)}${stat('loop time', num(v.timing.median_ms, 2), 'ms')}${stat('longest loop', num(v.timing.max_ms, 2), 'ms')}${v.shots.map(s => stat(`${s.shots} shots at ${s.rpm} RPM`, num(s.recovery, 2), 's recovery')).join('')}</div><div class="stack" data-charts></div>`;
  runCharts(v, el.querySelector('[data-charts]'));
  $('v-del').onclick = remove('recording', name, 'recordings');
}
function runCharts(v, el) {
  const c = v.columns, add = (t, s, d, h, marks) => { const x = document.createElement('div'); if (!h) x.className = 'panel'; el.append(x); chart(x, t, 'time, s', s, h, marks).setData([c.t, ...d]); };
  add('speed, RPM', [['target', '--ref', 1], ['measured', '--s1']], [aim(c.target), c.rpm], 340, v.moments);
  if (c.residual) add('model error, RPM', [['model - measured', '--ref']], [c.residual]);
  add('acceleration, RPM/s', [['acceleration', '--ref']], [c.accel]);
  if (c.power.filter(a => a != null).length > c.t.length / 2) add('motor power', [['power', '--ref']], [c.power]);
  add('battery, V', [['voltage', '--ref']], [c.volts]);
  if (c.amps.some(a => a != null)) add('motor current, A', [['current', '--ref']], [c.amps]);
}
async function openCompare(ids, my) {
  const c = await api('compare?ids=' + ids), el = $('p-view'), k = Object.keys(c.rows[0]).filter(x => x != 'id');
  if (my != openId) return;
  clear(el);
  el.innerHTML = `${back('library', 'library')}<h1 tabindex="-1">comparison</h1>${c.same_conditions ? '<p class="lead">The conditions are the same.</p>' : c.warnings.map(w => `<p class="note"><span>Different conditions. ${esc(w)}</span></p>`).join('')}
    <div class="panel scroll"><table><tr><th></th>${c.rows.map(r => `<th>${esc(resultName(r.id).join(', '))}</th>`).join('')}</tr>${k.map(n => `<tr><th>${esc(/^k[A-Z]/.test(n) ? n : n.replace(/_/g, ' '))}</th>${c.rows.map(r => `<td>${typeof r[n] == 'number' ? num(r[n]) : Array.isArray(r[n]) ? r[n].map(v => num(v)).join(', ') : esc(r[n] ?? '-')}</td>`).join('')}</tr>`).join('')}</table></div>`;
}
async function openResult(id, my) {
  const r = await api('result?id=' + q(id)), el = $('p-view'), m = r.measured, [n, d] = resultName(id), hub = r.config.controller == 'hub';
  if (my != openId) return;
  clear(el);
  const g = hub ? ['p', 'i', 'd', 'f'].map(k => [k.toUpperCase(), r.config.hub[k]]) : [...['kP', 'kI', 'kD'].map(k => [k, r.config.gains[k]]), ...['kS', 'kV'].map(k => [k, r.config.feedforward[k]])];
  el.innerHTML = `${back('library', 'library')}
    <div class="stack tight"><div class="row"><h1 tabindex="-1">${esc(n)}</h1>${badge(m ? m.simulated ? 'simulated robot' : 'measured' : 'simulation')}</div><p class="lead">${esc(d)}</p></div>
    ${summary(r, true)}
    <div class="row"><button class="key main big" id="r-send">send to robot</button><button class="key big" id="r-java">copy Java code</button><a class="key quiet" href="/api/file?id=${q(id)}&name=config.json">download config</a><button class="key quiet" id="r-del">delete</button></div>
    ${r.warnings.map(w => `<p class="note"><span>${esc(cap(w))}</span></p>`).join('')}
    <div class="stack" id="r-speed"></div>
    <div class="panel stack"><h2>gains</h2><div class="stats gains">${g.map(a => stat(hub ? 'hub ' + a[0] : a[0], num(a[1], 2))).join('')}</div></div>
    ${r.candidates.length > 1 ? `<div class="panel stack"><h2>other versions</h2><div class="tests">${r.candidates.map((c, i) => `<div class="test"><h3>${esc(c.name)}</h3><p class="dim small">simulation score ${num(c.robust.score, 2)}, above target ${pct(c.robust.median.overshoot)}. A lower score is better.</p>${i == r.chosen ? '<button class="key" disabled>in use</button>' : `<button class="key" data-c="${i}">use this version</button>`}</div>`).join('')}</div></div>` : ''}
    <div class="panel stack"><div class="stack tight"><h2>improve this result</h2><p class="dim">Tell the tuner what you saw on the robot. It searches again with all the data.</p></div><div class="stack" id="r-fb">${feedback()}</div><div><button class="key" id="r-refine">tune again with this feedback</button></div></div>
    <details class="panel" id="r-more"><summary><h2>engineering details</h2></summary><div class="stack">
      ${m ? `<div class="scroll"><table><tr><th>from, RPM</th><th>to, RPM</th><th>time to speed</th><th>settle after limit</th><th>above target</th><th>error</th><th>ripple</th></tr>${m.steps.map(s => `<tr><td>${Math.round(s.start)}</td><td>${Math.round(s.rpm)}</td><td>${num(s.rise_total, 2)} s</td><td>${num(s.settle, 2)} s</td><td>${pct(s.overshoot)}</td><td>${pct(s.steady_error)}</td><td>${pct(s.oscillation)}</td></tr>`).join('')}</table></div>` : ''}
      ${r.shooting.map(s => `<p>${s.rpm} RPM: ${s.shots} shots, speed loss ${pct(s.drop)}, recovery ${num(s.recovery)} s (sd ${num(s.recovery_std)})</p>`).join('')}
      <div class="scroll"><table><tr><th>in simulation</th><th>score</th><th>failed</th><th>recovery after limit</th><th>settle after limit</th><th>above target</th><th>ripple</th></tr>${r.candidates.map(c => { const x = c.robust.median; return `<tr><td>${esc(c.name)}</td><td>${num(c.robust.score)}</td><td>${pct(c.robust.fail_share)}</td><td>${num(x.recovery)} s</td><td>${num(x.settle)} s</td><td>${pct(x.overshoot)}</td><td>${pct(x.oscillation)}</td></tr>`; }).join('')}</table></div>
      <p class="dim small">A lower score is better. "After limit" is the time after the motor at full power could be at the target.</p>
      <div id="r-lut"></div><div id="r-conv"></div><div class="well"><pre id="r-rep"></pre></div><div><a class="key" href="/api/file?id=${q(id)}&name=report.txt">download report</a></div></div></details>`;
  bindFeedback($('r-fb'));
  $('r-del').onclick = remove('result', id, 'library');
  $('r-send').onclick = act(async () => { await api('robot/result', {id}); $('g-send').disabled = true; await readConfig(); toast('the gains are on the robot'); });
  $('r-java').onclick = act(async () => {
    const t = await (await fetch(`/api/file?id=${q(id)}&name=TunedFlywheel.java&show=1`)).text();
    await navigator.clipboard.writeText(t);
    toast('Copied. Put it in TeamCode as TunedFlywheel.java');
  });
  for (const b of el.querySelectorAll('[data-c]')) b.onclick = act(async () => { await api('choose', {id, index: +b.dataset.c}); await openResult(id, my); toast('Version changed. Send it to the robot to use it'); });
  $('r-refine').onclick = act(async () => {
    const f = readFeedback($('r-fb'));
    f.candidate = r.candidates[r.chosen].name;
    await api('refine', {id, feedback: f.rating || f.tags.length || f.note ? [f] : []});
    waiting = true;
    location.hash = 'recordings';
  });
  let drawn = false;
  $('r-more').ontoggle = act(async () => {
    if (drawn) return;
    drawn = true;
    const ps = r.points, l = r.lut, f = r.config.feedforward, x = [...new Set([...(l ? l.rpm : []), ...ps.map(p => p.rpm)])].sort((a, b) => a - b);
    const at = v => { if (!l || v < l.rpm[0] || v > l.rpm.at(-1)) return null; let i = 0; while (i < l.rpm.length - 2 && v > l.rpm[i + 1]) i++; return l.power[i] + (v - l.rpm[i]) / (l.rpm[i + 1] - l.rpm[i]) * (l.power[i + 1] - l.power[i]); };
    chart($('r-lut'), `feedforward power at ${num(r.config.voltage.nominal)} V`, 'speed, RPM', [['measured', '--s2', 0, 1], ['kS + kV', '--ref'], ['table', '--s3', 1]]).setData([x, x.map(v => ps.find(p => p.rpm == v)?.power ?? null), x.map(v => f.kS + f.kV * v), x.map(at)]);
    const k = Math.max(...r.candidates.map(c => c.history.length));
    chart($('r-conv'), 'search cost', 'generation', r.candidates.map((c, i) => [c.name, ['--ref', '--s2', '--s3'][i % 3], i > 2])).setData([[...Array(k).keys()], ...r.candidates.map(c => [...c.history, ...Array(k - c.history.length).fill(null)])]);
    $('r-rep').textContent = await (await fetch(`/api/file?id=${q(id)}&name=report.txt&show=1`)).text();
  });
  const run = m ? m.run : r.data.find(x => x.usable)?.name;
  if (!run) return;
  const v = await api('data/view?name=' + q(run)).catch(() => null);
  if (!v || my != openId) return;
  const box = document.createElement('div');
  $('r-speed').append(box);
  chart(box, m ? 'robot test, RPM' : 'motor data, RPM', 'time, s', [['target', '--ref', 1], ['measured', '--s1']], 340, v.moments).setData([v.columns.t, aim(v.columns.target), v.columns.rpm]);
}

const place = move => glide(document.querySelector('nav'), document.querySelector('nav [aria-current]'), move);
new ResizeObserver(() => place(false)).observe(document.querySelector('nav'));
function mark() {
  const h = location.hash || '#tune', top = /^#(tune|drive)/.test(h) ? h : '#library';
  for (const a of document.querySelectorAll('nav a')) a.toggleAttribute('aria-current', a.getAttribute('href') == top);
  place(true);
  for (const a of $('recent').querySelectorAll('a')) a.toggleAttribute('aria-current', a.getAttribute('href') == h);
}
const route = act(async () => {
  const [k, ...rest] = location.hash.slice(1).split('/'), arg = decodeURIComponent(rest.join('/')), my = ++openId, first = !page;
  page = {'': 'tune', recordings: 'library', result: 'view', recording: 'view', compare: 'view'}[k] ?? k;
  if (!$('p-' + page)) page = 'tune';
  mark();
  for (const s of document.querySelectorAll('main>section')) s.hidden = s.id != 'p-' + page;
  scrollTo(0, 0);
  if (page == 'library') {
    $('lib-kind').set(k == 'recordings' ? 'data' : 'results');
    $('lib-results').hidden = k == 'recordings';
    $('lib-data').hidden = k != 'recordings';
    await (k == 'recordings' ? recordings() : results());
  }
  if (page == 'view') { clear($('p-view')); await (k == 'result' ? openResult(arg, my) : k == 'recording' ? openRecording(arg, my) : openCompare(arg, my)); }
  if (!first && my == openId) [...document.querySelectorAll(`#p-${page} h1`)].find(h => h.offsetParent)?.focus({preventScroll: true});
});
addEventListener('hashchange', route);

async function status() {
  S = await api('state');
  if (!status.ready) {
    status.ready = true;
    motors = S.motors;
    dismissed = !!S.auto?.done;
    $('url').value = S.robot;
    $('t-weights').innerHTML = Object.entries(S.weights).map(([k, v]) => `<label class="f">${WEIGHTS[k] || k}<input type="number" min="0" step="0.5" data-w="${k}" value="${v}"></label>`).join('');
  }
  const j = S.job;
  $('job').hidden = !j.name || j.done && !j.error;
  $('job-text').textContent = j.error ? 'the tune failed: ' + j.error : `${j.step || 'start'}, ${Math.round(j.progress * 100)} %`;
  $('job-stop').hidden = j.done;
  if (page == 'library') $('d-tune').disabled = !picked($('d-list')).length || !j.done;
  if (waiting && j.done) { waiting = false; if (j.error) toast(j.error); else if (!j.result) toast('tune cancelled'); else { recent(); location.hash = 'result/' + q(j.result); } }
  tune();
}
async function loop() {
  try { await status(); } catch { /* the bar shows it. */ }
  setTimeout(loop, 600);
}
status().catch(() => {}).then(() => { route(); recent().catch(() => {}); feed.poll(); loop(); });
