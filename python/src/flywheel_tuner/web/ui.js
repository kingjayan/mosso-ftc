const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const num = (v, d = 3) => v == null ? '-' : Number(v).toLocaleString('en', {maximumSignificantDigits: d + 1, useGrouping: false});
const list = s => s.split(/[ ,]+/).filter(Boolean).map(Number);
const sig = v => +Number(v).toPrecision(6);

const PLANS = {
  characterize: ['Motor data', 'Power steps, then a free coast. Necessary before a tune. No balls.'],
  validate: ['Speed steps', 'Tests the gains that are on the robot. No balls.'],
  holds: ['Speed table', 'Holds each speed to measure the power. No balls.'],
  shoot: ['Shots', 'Holds each speed while you feed balls.']
};
const GAINS = [
  ['custom', 'Feedback', [['gains', 'kP', 'kP', 'power / RPM'], ['gains', 'kI', 'kI', 'power / (RPM s)'], ['gains', 'kD', 'kD', 'power s / RPM'], ['gains', 'iZone', 'I zone', 'RPM']]],
  ['custom', 'Feedforward', [['feedforward', 'kS', 'kS', 'power'], ['feedforward', 'kV', 'kV', 'power / RPM'], ['feedforward', 'kA', 'kA', 'power s / RPM'], ['feedforward', 'maxAccel', 'Max accel', 'RPM / s'], ['voltage', 'exponent', 'Voltage exponent', '0 to 2']]],
  ['custom', 'Filters', [['filter', 'windowS', 'Speed window', 's'], ['filter', 'velocityTauS', 'Speed filter', 's'], ['filter', 'derivativeTauS', 'D filter', 's']]],
  ['hub', 'Hub PIDF', [['hub', 'p', 'P', ''], ['hub', 'i', 'I', ''], ['hub', 'd', 'D', ''], ['hub', 'f', 'F', '']]]
];

let toastTimer;
function toast(text) {
  $('toast').textContent = text;
  $('toast').classList.add('on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $('toast').classList.remove('on'), 6000);
}
const act = f => async e => { try { await f(e); } catch (x) { toast(x.message); } };

// A motor start needs a hold, so one wrong click cannot start it.
function hold(b, run) {
  let timer = null;
  const up = () => { clearTimeout(timer); timer = null; b.classList.remove('held'); };
  const down = () => {
    if (b.disabled || timer) return;
    b.classList.add('held');
    timer = setTimeout(() => { up(); act(run)(); }, 700);
  };
  const short = () => { if (timer) toast('Hold the button to start the motor'); up(); };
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

function segment(el, options, value, change) {
  el.className = 'seg';
  el.setAttribute('role', 'group');
  el.innerHTML = options.map(([k, t]) => `<button type="button" data-k="${k}">${esc(t)}</button>`).join('');
  const set = v => { el.value = v; for (const b of el.children) b.setAttribute('aria-pressed', b.dataset.k == v); };
  for (const b of el.children) b.onclick = () => { set(b.dataset.k); change?.(b.dataset.k); };
  el.set = set;
  set(value);
}

const charts = new Set();
function chart(el, title, x, series, h = 240) {
  el.classList.add('chart');
  el.innerHTML = title ? `<h3>${esc(title)}</h3>` : '';
  const box = document.createElement('div');
  el.append(box);
  const axis = {stroke: () => css('--dim'), font: '13px Figtree', grid: {stroke: () => css('--line'), width: 1}, ticks: {show: false}};
  const u = new uPlot({
    width: Math.max(240, box.clientWidth), height: h, scales: {x: {time: false}}, cursor: {points: {size: 8}},
    axes: [{...axis, label: x, labelFont: '13px Figtree', labelSize: 20, size: 32}, {...axis, size: 60}],
    series: [{label: x, value: (_, v) => num(v)}, ...series.map((s, i) => ({
      label: s[0], stroke: () => css(s[1] || '--s' + (i + 1)), width: 2, dash: s[2] ? [6, 5] : undefined,
      points: {show: !!s[3], size: 8}, paths: s[3] ? () => null : undefined, value: (_, v) => num(v)
    }))]
  }, [[], ...series.map(() => [])], box);
  const c = {el, u, fit() { if (box.clientWidth > 50 && box.clientWidth != u.width) u.setSize({width: box.clientWidth, height: h}); }};
  new ResizeObserver(() => c.fit()).observe(box);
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
    return `<path d="M${at(a, 142)}L${at(a, big ? 130 : 136)}" stroke="${big ? '#a1a1a8' : '#4a4a50'}" stroke-width="2" stroke-linecap="round"/>`;
  }).join('');
  el.classList.add('dial');
  el.innerHTML = `<svg viewBox="0 0 360 360" aria-hidden="true"><defs>
    <linearGradient id="dRim" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4b4b51"/><stop offset=".5" stop-color="#1b1b1e"/><stop offset="1" stop-color="#09090a"/></linearGradient>
    <linearGradient id="dFace" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#29292d"/><stop offset="1" stop-color="#131315"/></linearGradient>
    <filter id="dDrop" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="12" stdDeviation="10" flood-color="#000" flood-opacity=".85"/></filter></defs>
    <path d="${arc}" fill="none" stroke="#050506" stroke-width="16" stroke-linecap="round"/><path d="${arc}" fill="none" stroke="#29292d" stroke-width="11" stroke-linecap="round"/>
    <path class="now" d="${arc}" pathLength="100" fill="none" stroke="#338ced" stroke-width="12" stroke-linecap="round"/>
    ${marks}<g filter="url(#dDrop)"><circle class="rim" cx="180" cy="180" r="120" fill="url(#dRim)"/></g><circle cx="180" cy="180" r="117" fill="url(#dFace)"/>
    <g class="hand"><circle cx="283" cy="180" r="6" fill="#0b0b0c"/><path d="M278 184a6 6 0 0 0 10 0" fill="none" stroke="#5a5a61" stroke-width="1.5"/><path d="M346 180H328" stroke="#fff" stroke-width="4" stroke-linecap="round"/></g></svg>
    <div class="read"><b>0</b><span></span></div>`;
  for (const [k, v] of Object.entries({role: 'slider', tabindex: 0, 'aria-label': 'Target speed, RPM', 'aria-valuemin': 0})) el.setAttribute(k, v);
  const now = el.querySelector('.now'), hand = el.querySelector('.hand'), big = el.querySelector('b'), small = el.querySelector('span');
  const d = {max: 5000, target: 0, set(v) {
    d.target = Math.max(0, Math.min(d.max, Math.round(v / 50) * 50));
    hand.setAttribute('transform', `rotate(${A0 + SWEEP * d.target / d.max} 180 180)`);
    el.setAttribute('aria-valuenow', d.target);
    el.setAttribute('aria-valuemax', d.max);
    d.show(d.rpm, d.live);
  }, show(rpm, live) {
    d.rpm = rpm; d.live = live;
    const p = live ? Math.max(0, Math.min(1, rpm / d.max)) : 0;
    now.setAttribute('stroke-dasharray', `${p * 100} 200`);
    now.style.visibility = p > .004 ? 'visible' : 'hidden';
    big.textContent = Math.round(live ? rpm : d.target);
    small.textContent = live ? `Target ${d.target} RPM` : 'Target RPM';
  }};
  const turn = e => {
    const b = el.getBoundingClientRect(), x = e.clientX - b.x - b.width / 2, y = e.clientY - b.y - b.height / 2;
    if (Math.hypot(x, y) < b.width * .12) return;
    let a = (Math.atan2(y, x) * 180 / Math.PI - A0 + 720) % 360;
    if (a > SWEEP) a = a > SWEEP + 45 ? 0 : SWEEP;
    if (Math.abs(a / SWEEP * d.max - d.target) < d.max * .6 || !e.drag) d.set(a / SWEEP * d.max);
  };
  el.onpointerdown = e => { el.setPointerCapture(e.pointerId); turn(e); };
  el.onpointermove = e => { if (el.hasPointerCapture(e.pointerId)) { e.drag = true; turn(e); } };
  el.onpointerup = () => change?.(d.target);
  el.onkeydown = e => {
    const n = {ArrowUp: 50, ArrowRight: 50, ArrowDown: -50, ArrowLeft: -50, PageUp: 500, PageDown: -500}[e.key];
    if (n) { e.preventDefault(); d.set(d.target + n); change?.(d.target); }
  };
  d.set(2500);
  return d;
}

// Reads the live state and sends beats. The robot stops the motor when the beats stop.
class Feed {
  constructor(read, command, update, pause) {
    Object.assign(this, {read, command, update, pause, since: 0, t0: null, owner: false, s: null});
    this.reset();
  }
  reset() { this.since = 0; this.t0 = null; this.d = [[], [], [], [], []]; }
  async spin(rpm) { await this.command({cmd: 'spin', rpm}); this.owner = rpm > 0; }
  async run(plan, rpm) { await this.command({cmd: 'start', plan, ...(rpm.length ? {rpm} : {})}); this.owner = true; }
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
          else if (s.mode == 'fault') this.owner = false;
        }
      }
    } catch { this.s = null; }
    try { this.update(this, fresh); } catch (e) { console.error(e); }
    setTimeout(() => this.poll(), this.pause());
  }
}

const isTuned = c => c.controller == 'hub' ? c.hub.f || c.hub.p : c.feedforward.kV || c.gains.kP || (c.feedforward.mode != 'regression' && c.lut.power.length);
const moving = s => !!s?.online && (s.mode == 'spin' || s.mode == 'run');
function showBar(f) {
  const s = f.s, on = s?.online, rpm = on ? f.last(2) ?? 0 : 0, target = on ? f.last(1) ?? 0 : 0, max = f.max || 5000;
  $('b-lamp').className = 'lamp ' + (!on ? '' : s.mode == 'fault' ? 'bad' : moving(s) || rpm > 60 ? 'run' : 'on');
  $('b-title').textContent = !s ? 'Robot is not connected' : !on ? 'OpMode is off' : s.mode == 'fault' ? 'Motor stopped' : s.mode == 'run' ? 'Test active' : s.mode == 'spin' ? 'Motor on' : rpm > 60 ? 'Flywheel still turns' : 'Robot ready';
  const text = !s ? 'Connect to the robot Wi-Fi' : s.segment || s.message;
  $('b-text').textContent = text[0].toUpperCase() + text.slice(1);
  $('b-rpm').textContent = on ? Math.round(rpm) : '-';
  $('b-now').style.width = Math.max(0, Math.min(100, rpm / max * 100)) + '%';
  $('b-target').hidden = !target;
  $('b-target').style.left = Math.min(100, target / max * 100) + '%';
  $('b-max').textContent = max + ' RPM';
  $('b-volts').textContent = on && f.last(4) != null ? f.last(4).toFixed(1) + ' V' : '';
}
const BAR = `<div class="who" role="status"><i class="lamp" id="b-lamp"></i><div><b id="b-title">Connecting</b><span id="b-text"></span></div></div>
  <div class="meter"><b id="b-rpm">-</b><div class="track"><i id="b-now"></i><u id="b-target" hidden></u></div><span id="b-max"></span></div>
  <div class="out"><span id="b-volts"></span><button class="key stop" id="stop" title="Esc">Stop</button></div>`;

function gainFields(el, ready) {
  el.innerHTML = '<div class="row"><div id="g-ctl"></div></div>' + GAINS.map(([c, title, f]) =>
    `<div class="stack tight" data-ctl="${c}"><h3>${title}</h3><div class="fields">${f.map(([a, b, t, unit]) =>
      `<label class="f"><span>${t} <small>${unit}</small></span><input type="number" step="any" id="g-${a}-${b}"></label>`).join('')}</div></div>`).join('');
  const all = GAINS.flatMap(g => g[2]), view = c => { for (const x of el.querySelectorAll('[data-ctl]')) x.hidden = x.dataset.ctl != c; };
  segment($('g-ctl'), [['custom', 'Custom controller'], ['hub', 'Hub PIDF']], 'custom', c => { view(c); ready(true); });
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
