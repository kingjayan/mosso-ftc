const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const num = (v, d = 3) => v == null ? '-' : Number(v).toLocaleString('en', {maximumSignificantDigits: d + 1, useGrouping: false});
const list = s => s.split(/[ ,]+/).filter(Boolean).map(v => { if (!(+v > 0)) throw Error('enter speeds as numbers, for example 2500, 3200'); return +v; });
const sig = v => +Number(v).toPrecision(6);

const PLANS = {
  characterize: ['motor data', 'Power steps, then a free coast. Necessary before a tune. No balls.'],
  validate: ['speed steps', 'Tests the gains that are on the robot. No balls.'],
  holds: ['speed table', 'Holds each speed to measure the power. No balls.'],
  shoot: ['shots', 'Holds each speed while you feed balls.']
};
const GAINS = [
  ['custom', 'feedback', [['gains', 'kP', 'kP', 'power / RPM'], ['gains', 'kI', 'kI', 'power / (RPM s)'], ['gains', 'kD', 'kD', 'power s / RPM'], ['gains', 'iZone', 'I zone', 'RPM']]],
  ['custom', 'feedforward', [['feedforward', 'kS', 'kS', 'power'], ['feedforward', 'kV', 'kV', 'power / RPM'], ['feedforward', 'kA', 'kA', 'power s / RPM'], ['feedforward', 'maxAccel', 'max accel', 'RPM / s'], ['voltage', 'exponent', 'voltage exponent', '0 to 1.5']]],
  ['custom', 'filters', [['filter', 'windowS', 'speed window', 's'], ['filter', 'velocityTauS', 'speed filter', 's'], ['filter', 'derivativeTauS', 'D filter', 's']]],
  ['hub', 'hub PIDF', [['hub', 'p', 'P', ''], ['hub', 'i', 'I', ''], ['hub', 'd', 'D', ''], ['hub', 'f', 'F', '']]]
];

// look and feel. each browser keeps its own choice.
const media = q => matchMedia(q), root = document.documentElement;
const look = {theme: 'system', motion: media('(prefers-reduced-motion:reduce)').matches ? 'less' : 'full', touch: true, sound: false};
try { Object.assign(look, JSON.parse(localStorage.mosso)); } catch {}
function paint() {
  root.dataset.theme = look.theme == 'system' ? media('(prefers-color-scheme:light)').matches ? 'light' : 'dark' : look.theme;
  root.dataset.motion = look.motion;
  document.querySelector('meta[name=theme-color]').content = css('--bg') || '#000';
  for (const c of charts) c.u.redraw(false);
}
function setLook(k, v) { look[k] = v; try { localStorage.mosso = JSON.stringify(look); } catch {} paint(); }
let audio, lastTick = 0;
function tick(pitch = 2400, ms = 3) {
  if (performance.now() - lastTick < 28) return;
  lastTick = performance.now();
  if (look.touch) navigator.vibrate?.(ms);
  if (!look.sound) return;
  audio ??= new AudioContext();
  audio.resume();
  const o = audio.createOscillator(), g = audio.createGain(), t = audio.currentTime;
  o.type = 'triangle';
  o.frequency.setValueAtTime(pitch, t);
  o.frequency.exponentialRampToValueAtTime(pitch / 4, t + .02);
  g.gain.setValueAtTime(.09, t);
  g.gain.exponentialRampToValueAtTime(.0001, t + .03);
  o.connect(g).connect(audio.destination);
  o.start(t);
  o.stop(t + .035);
}

// the o is a whole note and a wheel. its angle follows the flywheel.
const WHEEL = '<path class="wheel" fill-rule="evenodd" d="M-26.2 0a26.2 26.2 0 1 1 52.4 0a26.2 26.2 0 1 1-52.4 0ZM-9.8-13.9A17 9.6 54.8 1 1 9.8 13.9A17 9.6 54.8 1 1-9.8-13.9Z"/>';
const S_PATH = 'M24.1 1.2Q19.3 1.2 15.1-.2Q10.8-1.7 7.7-4.4Q4.5-7.1 2.9-11L14.9-16.3Q16.3-13.8 18.8-12.3Q21.2-10.8 24.1-10.8Q27-10.8 28.6-11.7Q30.2-12.6 30.2-14.3Q30.2-15.9 28.8-16.8Q27.3-17.7 24.7-18.3L20.3-19.5Q13.2-21.3 9.2-25.5Q5.3-29.6 5.3-35.1Q5.3-42.8 10.4-47Q15.5-51.2 24.8-51.2Q29.8-51.2 33.8-49.8Q37.9-48.4 40.7-45.8Q43.5-43.3 44.7-40L33-34.9Q32.3-36.9 29.9-38.1Q27.5-39.2 24.9-39.2Q22.4-39.2 21.1-38.2Q19.8-37.1 19.8-35.4Q19.8-34.1 21.2-33.2Q22.6-32.4 25.3-31.7L31.2-30.3Q36-29.1 39.1-26.6Q42.1-24 43.6-20.7Q45.1-17.5 45.1-14.1Q45.1-9.5 42.4-6Q39.7-2.6 35-.7Q30.3 1.2 24.1 1.2Z';
const LOGO = `<svg class="logo" viewBox="5 -52 291 54" role="img" aria-label="mosso"><path d="M5.4 0V-50H19L19.6-43.6Q21.9-47.3 25.5-49.3Q29-51.2 33.4-51.2Q39.5-51.2 43.6-48.6Q47.7-46.1 49.6-40.7Q51.9-45.8 55.9-48.5Q59.9-51.2 65.1-51.2Q74-51.2 78.5-45.7Q83.1-40.1 83.1-28.6V0H68.7V-25.6Q68.7-30.1 67.7-32.7Q66.7-35.3 65-36.5Q63.2-37.6 60.8-37.7Q56.2-37.8 53.8-34.9Q51.4-32 51.4-26.3V0H37V-25.6Q37-30.1 36-32.7Q35.1-35.3 33.3-36.5Q31.6-37.6 29.1-37.7Q24.6-37.8 22.2-34.9Q19.8-32 19.8-26.3V0Z"/><g transform="translate(116.8 -25)">${WHEEL}</g><path transform="translate(145.9)" d="${S_PATH}"/><path transform="translate(193.1)" d="${S_PATH}"/><g transform="translate(269.4 -25)">${WHEEL}</g></svg>`;
const roll = {rate: 0, angle: 0, on: false, set(rate) {
  roll.rate = Math.abs(rate) > .01 && look.motion == 'full' ? rate : 0;
  if (!roll.rate || roll.on) return;
  roll.on = true;
  let last = performance.now();
  requestAnimationFrame(function step(now) {
    roll.angle = (roll.angle + roll.rate * .4 * Math.min(50, now - last)) % 360;
    last = now;
    for (const w of document.querySelectorAll('.wheel')) w.setAttribute('transform', `rotate(${roll.angle.toFixed(1)})`);
    if (roll.rate) requestAnimationFrame(step); else roll.on = false;
  });
}};

// moves the raised key below the selected item.
function glide(el, to, move) {
  let t = el.querySelector(':scope>.thumb');
  if (!t) { t = document.createElement('i'); t.className = 'thumb'; el.prepend(t); }
  t.hidden = !to;
  if (!to) return;
  t.classList.toggle('move', !!move && !!t.style.width);
  Object.assign(t.style, {left: to.offsetLeft + 'px', top: to.offsetTop + 'px', width: to.offsetWidth + 'px', height: to.offsetHeight + 'px'});
}

function settings(open) {
  const d = document.createElement('dialog');
  d.setAttribute('aria-labelledby', 'look-h');
  const row = (t, p, c) => `<div class="set"><div><h3>${t}</h3>${p ? `<p class="dim small">${p}</p>` : ''}</div>${c}</div>`;
  const sw = (k, t, p) => `<label class="set"><span><b>${t}</b><br><span class="dim small">${p}</span></span><input type="checkbox" class="switch" data-look="${k}"></label>`;
  d.innerHTML = `<div class="stack"><h2 id="look-h">look and feel</h2>${row('theme', '', '<div data-seg="theme"></div>')}${row('motion', 'Less keeps fades and removes movement.', '<div data-seg="motion"></div>')}
    ${navigator.vibrate ? sw('touch', 'vibration', 'The knob and the hold buttons vibrate on a phone.') : ''}${sw('sound', 'click sounds', 'The knob and the keys click.')}<div><button class="key main">done</button></div></div>`;
  document.body.append(d);
  segment(d.querySelector('[data-seg=theme]'), [['system', 'system'], ['light', 'light'], ['dark', 'dark']], look.theme, v => setLook('theme', v));
  segment(d.querySelector('[data-seg=motion]'), [['full', 'full'], ['less', 'less'], ['off', 'off']], look.motion, v => setLook('motion', v));
  for (const i of d.querySelectorAll('[data-look]')) { i.checked = look[i.dataset.look]; i.onchange = () => { setLook(i.dataset.look, i.checked); tick(1200); }; }
  d.querySelector('.key').onclick = () => d.close();
  open.onclick = () => d.showModal();
}
addEventListener('pointerdown', e => { if (look.sound && e.target.closest('.key:enabled,a.key,.chip,.seg button')) tick(1200, 0); });

let toastTimer;
function toast(text) {
  const t = $('toast');
  // in the open window and in the top layer. below it, nobody sees or hears the text.
  (document.querySelector('dialog[open]') || document.body).append(t);
  t.popover = 'manual';
  t.hidePopover?.();
  t.showPopover?.();
  t.textContent = text;
  t.classList.add('on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('on'), 6000);
}
const act = f => async e => { try { await f(e); } catch (x) { toast(x.message); } };

// a motor start needs a hold, so one wrong click cannot start it.
function hold(b, run) {
  let timer = null;
  const up = () => { clearTimeout(timer); timer = null; b.classList.remove('held'); };
  const down = () => {
    if (b.disabled || timer) return;
    b.classList.add('held');
    timer = setTimeout(() => { up(); tick(700, 18); act(run)(); }, 700);
  };
  const short = () => { if (timer) toast('hold the button to start the motor'); up(); };
  const key = e => e.key == ' ' || e.key == 'Enter';
  b.dataset.hold = '';
  b.addEventListener('pointerdown', e => { if (e.button == 0) down(); });
  b.addEventListener('pointerup', short);
  for (const n of ['pointerleave', 'pointercancel', 'blur']) b.addEventListener(n, up);
  b.addEventListener('contextmenu', e => e.preventDefault());
  b.addEventListener('keydown', e => { if (key(e)) { e.preventDefault(); if (!e.repeat) down(); } });
  b.addEventListener('keyup', e => { if (key(e)) { e.preventDefault(); short(); } });
  b.addEventListener('click', e => { if (e.detail == 0 && confirm('Start the motor? The area must be clear.')) act(run)(); });
}

function testList(el, speeds, feed) {
  el.innerHTML = Object.entries(PLANS).map(([k, [t, d]]) => `<div class="test"><h3>${t}</h3><p class="dim small">${d}</p><button class="key" data-plan="${k}"><span>hold to start</span></button></div>`).join('');
  const all = [...el.querySelectorAll('button')];
  for (const b of all) hold(b, () => feed.run(b.dataset.plan, list(speeds.value)));
  const allow = (ready, tuned) => { for (const b of all) b.disabled = !ready || (!tuned && b.dataset.plan != 'characterize'); };
  allow(false);
  return allow;
}

// fixed, so a dialog cannot cut it.
function tip(el, text) {
  const t = document.createElement('span'), id = 'tip' + document.querySelectorAll('.tip').length;
  t.className = 'tip';
  t.innerHTML = `<button type="button" aria-label="more information" aria-describedby="${id}">i</button><span role="tooltip" id="${id}">${esc(text)}</span>`;
  const [b, s] = t.children;
  const show = () => {
    const r = b.getBoundingClientRect(), up = r.top > s.offsetHeight + 20;
    s.style.left = Math.max(16, Math.min(innerWidth - s.offsetWidth - 16, r.left - 24)) + 'px';
    s.style.top = (up ? r.top - s.offsetHeight - 10 : r.bottom + 10) + 'px';
    t.classList.add('on');
  };
  const hide = () => t.classList.remove('on');
  t.onpointerenter = b.onfocus = b.onclick = show;
  t.onpointerleave = b.onblur = hide;
  b.onkeydown = e => { if (e.key == 'Escape' && t.classList.contains('on')) { e.preventDefault(); e.stopPropagation(); hide(); } };
  el.append(t);
}

function segment(el, options, value, change) {
  el.className = 'seg';
  el.setAttribute('role', 'group');
  el.innerHTML = options.map(([k, t]) => `<button type="button" data-k="${k}">${esc(t)}</button>`).join('');
  const keys = [...el.children], place = move => glide(el, keys.find(b => b.dataset.k == el.value), move);
  const set = v => { el.value = v; for (const b of keys) b.setAttribute('aria-pressed', b.dataset.k == v); place(true); };
  for (const b of keys) b.onclick = () => { set(b.dataset.k); change?.(b.dataset.k); };
  el.set = set;
  set(value);
  new ResizeObserver(() => place(false)).observe(el);
}

const charts = new Set();
// a live graph gets shorter in a low window, so that all controls stay above the bar.
const room = (rest, max) => () => innerWidth > 820 ? Math.max(200, Math.min(max, innerHeight - rest)) : max;
addEventListener('resize', () => { for (const c of charts) c.fit(); });
// target 0 = motor off or a power test. no target then.
const aim = a => a.map(v => v || null);
function spread(ends, gap) {
  ends.sort((a, b) => Math.abs(a[0] - b[0]) < gap ? a[1] - b[1] : a[0] - b[0]);
  for (let n = 0; n < 4; n++) for (let k = 1; k < ends.length; k++) {
    const over = gap - (ends[k][0] - ends[k - 1][0]);
    if (over > 0) { ends[k - 1][0] -= over / 2; ends[k][0] += over / 2; }
  }
}
function names(u, series) {
  const c = u.ctx, r = devicePixelRatio, b = u.bbox, [from, to] = u.series[0].idxs, ends = [];
  if (from == null || u.data[0].length < 2) return;
  c.save();
  c.font = `${14 * r}px Figtree`;
  c.textBaseline = 'middle';
  c.textAlign = 'left';
  let edge = 0, named = false;
  for (const [t, name] of u.marks || []) {
    const x = u.valToPos(t, 'x', true), i = u.valToIdx(t), w = c.measureText(name).width;
    if (x < b.left || x > b.left + b.width || u.data[2][i] == null) continue;
    const y = u.valToPos(Math.max(u.data[1][i] || 0, u.data[2][i]), 'y', true), l = Math.min(b.left + b.width - w, x);
    c.fillStyle = css('--dim');
    c.fillRect(x - r / 2, y - 16 * r, r, 10 * r);
    // a recovery has a name only if its shot has one.
    named = l >= edge && (named || name != 'recovered');
    if (!named) continue;
    edge = l + w + 5 * r;
    c.fillText(name, l, y - 25 * r);
  }
  if (series.length > 1) series.forEach((s, k) => {
    const d = u.data[k + 1];
    let i = to;
    while (i > from && d[i] == null) i--;
    if (d[i] == null) return;
    const y = u.valToPos(d[i], 'y', true);
    if (to - i < 3 || s[3]) ends.push([y, k]);
    else { c.textAlign = 'right'; c.fillStyle = css('--dim'); c.fillText(s[0], u.valToPos(u.data[0][i], 'x', true), y - 14 * r); c.textAlign = 'left'; }
  });
  spread(ends, 18 * r);
  const x = b.left + b.width + 8 * r;
  ends.forEach(([y, k]) => {
    c.fillStyle = css(series[k][1]);
    c.fillRect(x, y - r, 10 * r, 2 * r);
    c.fillStyle = css('--ink');
    c.fillText(series[k][0], x + 15 * r, y);
  });
  c.restore();
}
function chart(el, title, x, series, h = 240, marks) {
  el.classList.add('chart');
  el.innerHTML = title ? `<h3>${esc(title)}</h3>` : '';
  const box = document.createElement('div');
  el.append(box);
  const tall = () => typeof h == 'number' ? h : h();
  const axis = {stroke: () => css('--dim'), font: '14px Figtree', grid: {stroke: () => css('--line'), width: 1}, ticks: {show: false}};
  const u = new uPlot({
    width: Math.max(240, box.clientWidth), height: tall(), scales: {x: {time: false}, y: series[0][0] == 'target' ? {range: {min: {pad: 0, soft: 0, mode: 1}, max: {pad: .1}}} : {}},
    padding: [marks ? 34 : 8, series.length > 1 ? 30 + 8 * Math.max(...series.map(s => s[0].length)) : 12, 0, 0],
    legend: {markers: {width: 0, fill: (_, i) => i ? `var(${series[i - 1][1]})` : 'transparent'}}, cursor: {points: {size: 8}},
    hooks: {draw: [u => names(u, series)], setCursor: [u => el.classList.toggle('hover', u.cursor.idx != null && u.cursor.left >= 0)]},
    axes: [{...axis, grid: {show: false}, label: x, labelFont: '14px Figtree', labelSize: 22, size: 32}, {...axis, size: 56}],
    series: [{label: x, value: (_, v) => num(v)}, ...series.map(s => ({
      label: s[0], stroke: () => css(s[1]), width: 2, dash: s[2] ? [6, 5] : undefined,
      points: {show: !!s[3], size: 8, fill: () => css('--bg')}, paths: s[3] ? () => null : undefined, value: (_, v) => num(v)
    }))]
  }, [[], ...series.map(() => [])], box);
  const c = {el, u, fit() { const width = box.clientWidth, height = tall(); if (width > 50 && (width != u.width || height != u.height)) u.setSize({width, height}); }};
  new ResizeObserver(() => c.fit()).observe(box);
  u.marks = marks;
  charts.add(c);
  return u;
}
function clear(el) {
  for (const c of [...charts]) if (el.contains(c.el)) { c.u.destroy(); charts.delete(c); }
  el.innerHTML = '';
}
const shown = u => u.root.offsetParent !== null;

function dial(el, change) {
  const C = 180, R = 158, A0 = 135, SWEEP = 270;
  const at = (a, r) => [C + r * Math.cos(a * Math.PI / 180), C + r * Math.sin(a * Math.PI / 180)].map(v => v.toFixed(1)).join(' ');
  const arc = `M${at(A0, R)}A${R} ${R} 0 1 1 ${at(A0 + SWEEP, R)}`;
  const marks = [...Array(41).keys()].map(i => {
    const a = A0 + SWEEP * i / 40, big = i % 10 == 0;
    return `<path class="m" d="M${at(a, 142)}L${at(a, big ? 129 : 136)}" stroke-width="${big ? 3 : 2}" stroke-linecap="round"/>`;
  }).join('');
  el.classList.add('dial');
  el.innerHTML = `<svg viewBox="0 0 360 360" aria-hidden="true"><g fill="none" stroke-linecap="round"><path d="${arc}" style="stroke:var(--rail)" stroke-width="12"/>
    <path class="now" d="${arc}" pathLength="100" style="stroke:var(--s1)" stroke-width="12"/></g>
    ${marks}<g class="hand"><path d="M346 180H328" style="stroke:var(--ink)" stroke-width="4" stroke-linecap="round"/></g></svg>
    <div class="knob"><i class="knurl"></i><i class="face"></i></div>
    <div class="read"><b>0</b><span></span></div>`;
  for (const [k, v] of Object.entries({role: 'slider', tabindex: 0, 'aria-label': 'target speed, RPM', 'aria-valuemin': 0})) el.setAttribute(k, v);
  const dots = [...el.querySelectorAll('.m')], now = el.querySelector('.now'), hand = el.querySelector('.hand'), knurl = el.querySelector('.knurl'), big = el.querySelector('b'), small = el.querySelector('span');
  const d = {max: 5000, target: 0, set(v, step = 50) {
    d.target = Math.max(0, Math.min(d.max, Math.round(v / step) * step));
    hand.style.transform = knurl.style.transform = `rotate(${A0 + SWEEP * d.target / d.max}deg)`;
    dots.forEach((m, i) => m.classList.toggle('lit', i / 40 <= d.target / d.max + 1e-6));
    el.setAttribute('aria-valuenow', d.target);
    el.setAttribute('aria-valuemax', Math.round(d.max));
    d.show(d.rpm, d.live);
  }, show(rpm, live) {
    d.rpm = rpm; d.live = live;
    const p = live ? Math.max(0, Math.min(1, rpm / d.max)) : 0;
    now.setAttribute('stroke-dasharray', `${p * 100} 200`);
    now.style.visibility = p > .004 ? 'visible' : 'hidden';
    big.textContent = Math.round(live ? rpm : d.target);
    small.textContent = live ? `target ${d.target} RPM` : 'target RPM';
  }};
  const user = (v, step) => { const old = d.target; d.set(v, step); if (d.target != old) tick(); };
  const turn = e => {
    const b = el.getBoundingClientRect(), x = e.clientX - b.x - b.width / 2, y = e.clientY - b.y - b.height / 2;
    if (Math.hypot(x, y) < b.width * .12) return;
    let a = (Math.atan2(y, x) * 180 / Math.PI - A0 + 720) % 360;
    if (a > SWEEP) a = a > SWEEP + 45 ? 0 : SWEEP;
    if (Math.abs(a / SWEEP * d.max - d.target) < d.max * .6 || !e.drag) user(a / SWEEP * d.max);
  };
  el.onpointerdown = e => { el.setPointerCapture(e.pointerId); turn(e); };
  el.onpointermove = e => { if (el.hasPointerCapture(e.pointerId)) { e.drag = true; el.classList.add('drag'); turn(e); } };
  el.onpointerup = () => { el.classList.remove('drag'); change?.(d.target); };
  el.onpointercancel = () => el.classList.remove('drag');
  el.onkeydown = e => {
    const n = {ArrowUp: 50, ArrowRight: 50, ArrowDown: -50, ArrowLeft: -50, PageUp: 500, PageDown: -500}[e.key];
    if (n) { e.preventDefault(); if (e.shiftKey) user(d.target + Math.sign(n) * 5, 5); else user(d.target + n); change?.(d.target); }
  };
  // the bar does not repeat a speed that the dial shows.
  new IntersectionObserver(e => document.body.classList.toggle('dialed', e.at(-1).intersectionRatio > .99), {threshold: [0, 1], rootMargin: '0px 0px -92px'}).observe(big);
  d.set(2500);
  return d;
}

// reads the live state and sends beats. the robot stops the motor when the beats stop.
class Feed {
  constructor(read, command, update, pause) {
    Object.assign(this, {read, command, update, pause, since: 0, t0: null, owner: false, s: null});
    this.reset();
  }
  reset() { this.since = 0; this.t0 = null; this.d = [[], [], [], [], []]; }
  async spin(rpm) { this.sent = performance.now(); await this.command({cmd: 'spin', rpm}); this.owner = rpm > 0; }
  async run(plan, rpm) { this.sent = performance.now(); await this.command({cmd: 'start', plan, ...(rpm.length ? {rpm} : {})}); this.owner = true; }
  async stop() { this.owner = false; await this.command({cmd: 'stop'}); }
  last(i) { return this.d[i].at(-1); }
  async poll() {
    let fresh = false;
    try {
      const s = await this.read(this.since);
      this.s = s;
      if (s.online) {
        if (s.next < this.since) this.reset(); else this.since = s.next;
        for (const r of s.rows) { this.t0 ??= r[0]; this.d[0].push(r[0] - this.t0); for (let i = 1; i < 5; i++) this.d[i].push(r[i]); }
        fresh = s.rows.length > 0;
        const n = this.d[0].length - 750;
        if (n > 0) this.d.forEach(a => a.splice(0, n));
        if (this.owner) {
          if (s.mode == 'spin' || s.mode == 'run') this.command({cmd: 'beat'}).catch(() => {});
          // a later motor start can come from a different device.
          else if (s.mode == 'fault' || performance.now() - this.sent > 2000) this.owner = false;
        }
      }
    } catch (e) { this.s = null; this.dead = e.dead; }
    try { this.update(this, fresh); } catch (e) { console.error(e); }
    setTimeout(() => this.poll(), this.pause());
  }
}

const isTuned = c => c.controller == 'hub' ? c.hub.f || c.hub.p : c.feedforward.kV || c.gains.kP || (c.feedforward.mode != 'regression' && c.lut.power.length);
const turns = f => moving(f.s) || !!f.s?.online && Math.abs(f.last(2) ?? 0) > 60;
const moving = s => !!s?.online && (s.mode == 'spin' || s.mode == 'run');
// with no connection, a motor that this page started can still turn.
const risky = f => moving(f.s) || (!f.s && !!f.sent);
function showBar(f) {
  const s = f.s, on = s?.online, rpm = on ? f.last(2) ?? 0 : 0, target = on ? f.last(1) ?? 0 : 0, max = f.max || 5000;
  // a dialog covers the Stop button, so it closes when the motor turns.
  if (moving(s)) for (const d of document.querySelectorAll('dialog[open]')) d.close();
  roll.set(Math.abs(rpm) > 30 ? rpm / max : 0);
  $('b-lamp').setAttribute('class', 'lamp ' + (!on ? '' : s.mode == 'fault' ? 'bad' : moving(s) || rpm > 60 ? 'run' : 'on'));
  $('b-title').textContent = f.dead && !s ? 'mosso does not run' : !s ? 'robot is not connected' : s.missing ? 'mosso is not on the robot' : !on ? 'OpMode is off' : s.mode == 'fault' ? 'motor stopped' : s.mode == 'run' ? 'test active' : s.mode == 'spin' ? 'motor on' : rpm > 60 ? 'flywheel still turns' : 'robot ready';
  $('b-text').textContent = f.dead && !s ? 'start it again: mosso serve' : !s ? 'connect to the robot Wi-Fi' : s.missing ? 'install the robot project' : s.segment || s.message;
  $('b-rpm').textContent = on ? Math.round(rpm) : '-';
  $('b-now').style.width = Math.max(0, Math.min(100, rpm / max * 100)) + '%';
  $('b-target').hidden = !target;
  $('b-target').style.left = Math.min(100, target / max * 100) + '%';
  $('b-max').textContent = Math.round(max) + ' RPM';
  $('b-volts').textContent = on && f.last(4) != null ? f.last(4).toFixed(1) + ' V' : '';
}
const BAR = `<div class="who" role="status"><svg class="lamp" id="b-lamp" viewBox="-30 -30 60 60" fill="currentColor" aria-hidden="true">${WHEEL}</svg><div><b id="b-title">connecting</b><span id="b-text"></span></div></div>
  <div class="meter"><b id="b-rpm">-</b><div class="track"><i id="b-now"></i><u id="b-target" hidden></u></div><span id="b-max"></span></div>
  <div class="out"><span id="b-volts"></span><button class="key stop" id="stop" title="Esc">stop</button></div>`;

function gainFields(el, ready) {
  el.innerHTML = '<div class="row"><div id="g-ctl"></div></div>' + GAINS.map(([c, title, f]) =>
    `<div class="stack tight" data-ctl="${c}"><h3>${title}</h3><div class="fields">${f.map(([a, b, t, unit]) =>
      `<label class="f"><span>${t} <small>${unit}</small></span><input type="number" step="any" id="g-${a}-${b}"></label>`).join('')}</div></div>`).join('');
  const all = GAINS.flatMap(g => g[2]), view = c => { for (const x of el.querySelectorAll('[data-ctl]')) x.hidden = x.dataset.ctl != c; };
  segment($('g-ctl'), [['custom', 'custom controller'], ['hub', 'hub PIDF']], 'custom', c => { view(c); ready(true); });
  el.oninput = () => ready(true);
  return {
    fill(c) { for (const [a, b] of all) $(`g-${a}-${b}`).value = sig(c[a][b]); $('g-ctl').set(c.controller); view(c.controller); ready(false); },
    read(c) {
      for (const [a, b, t] of all) {
        const v = $(`g-${a}-${b}`).value;
        if (v === '') throw Error(t + ' is empty');
        if (sig(c[a][b]) != +v) c[a][b] = +v;
      }
      c.controller = $('g-ctl').value;
      return c;
    }
  };
}

paint();
media('(prefers-color-scheme:light)').addEventListener('change', paint);
