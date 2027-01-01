// ScalpForge dashboard. Plain JavaScript, no libraries. Reads /api/status every 3 seconds while the page is visible.
const $ = (id) => document.getElementById(id);
const all = (q) => [...document.querySelectorAll(q)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const num = (x, d = 2) => (x === null || x === undefined || x === '') ? '–' : Number(x).toFixed(d);
const signed = (x, d = 2) => (x > 0 ? '+' : '') + num(x, d);
const cls = (x) => +x > 0 ? 'text-green' : +x < 0 ? 'text-red' : '';
const clock = (s) => s ? new Date(s).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'}) : '–';
const rVal = (x, d = 2, unit = 'R') => x == null ? '–' : `<span class="${cls(x)}">${signed(x, d)}${unit}</span>`;
const plural = (n, w, many = w + 's') => `${n} ${n === 1 ? w : many}`;
const badge = (kind, text) => `<span class="badge badge-${kind}">${esc(text)}</span>`;
const side = (a) => a === 'BUY' ? badge('green', '▲ BUY') : badge('red', '▼ SELL');
const emptyRow = (n, text) => `<tr><td colspan="${n}" class="empty">${esc(text)}</td></tr>`;
// Write only what changed, so text you are selecting and lists you are scrolling stay put.
const shown = {};
const put = (id, html) => { if (shown[id] !== html) { shown[id] = html; $(id).innerHTML = html; } };
const WARN = '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>';

let status = null, catalog = null;

// ---------- names people read instead of job keys
const TITLES = {band_snap: 'Band snapback', ny_sweep: 'NY open sweep', asia_range: 'Asia range', smc_zone: 'SMC zone', london_orb: 'London open breakout',
  ma_cross: 'MA crossover', donchian_touch: 'Breakout, enter on touch', donchian_break: 'Breakout', ema_pullback: 'Trend pullback', bb_revert: 'Range reversion', rsi2_trend: 'Dip in a trend',
  ai_desk: 'AI Desk (full)', ai_desk_core: 'AI Desk (core)', ai_desk_ema: 'AI Desk EMA (full)', ai_desk_ema_core: 'AI Desk EMA (core)', ai_desk_btc_swing: 'AI Desk swing (full)', ai_desk_btc_swing_core: 'AI Desk swing (core)',
  ai_desk_btc_day: 'AI Desk day (full)', ai_desk_btc_day_core: 'AI Desk day (core)', BluesChaser: 'Blues Chaser'};
const MARKETS = {XAUUSD: 'Gold', USA100: 'NAS100', BTCUSD: 'Bitcoin', XAGUSD: 'Silver'};
const title = (s) => (catalog && catalog.catalog.find(c => c.name === s) || {}).title || TITLES[s] || s;
const market = (s) => MARKETS[s] || s;
const setup = (key) => {
  const [s, sym, tf] = String(key).split(':');
  return sym ? `<span title="${esc(key)}">${esc(title(s))}<small>${esc(market(sym))}${tf ? ' · ' + esc(tf) : ''}</small></span>` : esc(title(s));
};

// ---------- messages and calls
function toast(msg, kind = 'info') {
  const el = document.createElement('div');
  el.className = `toast toast-${kind}`;
  el.innerHTML = `<span class="toast-icon">${{success: '✓', error: '✕', info: 'i', warning: '!'}[kind]}</span><span>${esc(msg)}</span>`;
  $('toasts').appendChild(el);
  setTimeout(() => { el.classList.add('leaving'); setTimeout(() => el.remove(), 260); }, kind === 'error' ? 6000 : 3500);
}
async function get(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(r.statusText || 'Request failed');
  return r.json();
}
async function post(url, body) {
  const headers = {'X-ScalpForge': '1'};
  if (body) headers['Content-Type'] = 'application/json';
  const r = await fetch(url, {method: 'POST', headers, body: body && JSON.stringify(body)});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || r.statusText || 'Request failed');
  return d;
}
// Run a button's job with the button locked; a failure is always shown.
async function press(btn, job) {
  btn.disabled = true;
  try { await job(); } catch (e) { toast(e.message, 'error'); } finally { btn.disabled = false; }
  refresh();
}

// ---------- pages; the page is kept in the address (#results). Old addresses still work.
const OLD = {overview: 'dashboard', activity: 'dashboard', watch: 'results', aidesk: 'ai', backtest: 'strategies'};
function showPage() {
  let p = location.hash.slice(1);
  p = OLD[p] || p;
  if (!all('.page').some(x => x.dataset.page === p)) p = 'dashboard';
  all('.page').forEach(x => x.classList.toggle('on', x.dataset.page === p));
  all('.nav-link').forEach(a => a.dataset.page === p ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  $('menu').hidden = true; $('menuBtn').setAttribute('aria-expanded', 'false');
  scrollTo(0, 0);
}
addEventListener('hashchange', showPage);
$('menuBtn').onclick = () => { const m = $('menu'); m.hidden = !m.hidden; $('menuBtn').setAttribute('aria-expanded', String(!m.hidden)); };
$('year').textContent = new Date().getFullYear();

// ---------- top bar buttons
$('killBtn').onclick = () => {
  if (!confirm('Turn the kill switch ON and close every ScalpForge position now?')) return;
  press($('killBtn'), async () => { await post('/api/kill'); toast('Kill switch ON: positions closed, no new orders', 'error'); });
};
all('.bot-btn').forEach(b => b.onclick = () => press(b, async () => {
  const on = status && status.bot_running;
  await post(on ? '/api/bot/stop' : '/api/bot/start'); toast(on ? 'Bot paused' : 'Bot started');
}));
$('tgBtn').onclick = () => press($('tgBtn'), async () => { await post('/api/telegram/test'); toast('Test message sent to Telegram', 'success'); });
$('aiJournalBtn').onclick = () => press($('aiJournalBtn'), async () => { await post('/api/journal'); toast('Journal written', 'success'); });
$('alerts').addEventListener('click', e => { const b = e.target.closest('#resetBtn'); if (b) press(b, async () => { await post('/api/reset-kill'); toast('Kill switch reset', 'success'); }); });

// ---------- status
function setMode(kind, text) {
  $('mode').className = 'badge badge-' + kind;
  $('modeDot').className = 'status-dot status-dot-' + (kind === 'blue' ? 'green' : kind);
  $('modeText').textContent = text;
}
function stat(id, value, text, sub, color = '') {
  const el = $(id), old = el.dataset.v;
  if (el.textContent !== text) el.textContent = text;
  el.className = 'stat-value ' + color;
  if (old !== undefined && +old !== value) { void el.offsetWidth; el.classList.add(value > +old ? 'up' : 'down'); }
  el.dataset.v = value;
  $(id + 'Sub').textContent = sub;
}

function renderAlerts(s) {
  const L = s.limits, a = s.account, out = [];
  const add = (html, danger, button = '') => out.push(`<div class="alert${danger ? ' danger' : ''}">${WARN}<span>${html}</span>${button}</div>`);
  if (s.kill_switch) add(`<b>Kill switch is ON.</b> No orders will be sent. ${esc(s.kill_reason)}`, true, '<button class="btn btn-success btn-sm" type="button" id="resetBtn">Reset</button>');
  if (a && a.trade_mode !== 'DEMO') add(`<b>This is a ${esc(a.trade_mode)} account.</b> ScalpForge refuses every order on non-demo accounts.`, true);
  if (s.mt5 !== 'connected') add(`<b>MT5 is not connected.</b> ${esc(s.mt5)}`, true);
  if (s.bot_running && s.last_check && Date.now() - new Date(s.last_check) > 120000) add(`<b>Bot loop not responding</b> since ${clock(s.last_check)}. Check MT5 is open, then restart ScalpForge.`, true);
  if (L.max_losing_trades_day && (s.losses_today || 0) >= L.max_losing_trades_day) add(`<b>Losing-trade limit reached:</b> ${s.losses_today} losses today. No new trades until 02:00 your time. Nothing was closed.`);
  if (s.ml_filter === 'experiment') add('<b>ML filter experiment.</b> This model failed its held-out test and is running on demo on purpose.');
  if (s.telegram_error) add('Telegram: ' + esc(s.telegram_error));
  if (s.last_error) add(esc(s.last_error));
  put('alerts', out.join(''));
}

function renderDashboard(s) {
  const L = s.limits, c = s.controls, a = s.account, stats = s.live_stats || {};
  const real = s.jobs.filter(j => !j.watch), watch = s.jobs.filter(j => j.watch);
  $('headline').textContent = s.kill_switch ? 'The kill switch is on. Nothing will trade until you reset it.' : !s.bot_running ? 'ScalpForge is paused.'
    : (real.length && s.trading_enabled ? `Trading ${plural(real.length, 'setup')} on the demo account` : 'No demo trades are being placed')
      + (watch.length ? `. Testing ${plural(watch.length, 'setup')} on paper.` : '.');
  if (a) {
    const base = s.day_start_balance || a.balance, pl = a.equity - base;
    stat('eq', a.equity, num(a.equity), `${a.currency} · ${a.trade_mode.toLowerCase()} account`);
    stat('pl', pl, signed(pl), `${signed(base ? pl / base * 100 : 0)}% · ${plural(s.losses_today || 0, 'loss', 'losses')}`, cls(pl));
  }
  stat('open', s.positions.length, String(s.positions.length), `of ${c.max_open} allowed`);
  const done = s.jobs.reduce((t, j) => { const x = j.watch && stats[j.key]; return x ? {n: t.n + x.closed, r: t.r + x.sum_r} : t; }, {n: 0, r: 0});
  stat('paper', done.n, String(done.n), done.n ? `${signed(done.r)}R in total, after costs` : 'by the setups below');

  put('jobs', [...real, ...watch].map(j => {
    const x = stats[j.key] || {}, st = catalog && catalog.catalog.find(k => k.name === j.strategy);
    const bt = j.test_avg_r ?? (st && st.combos.find(k => k.key === j.key) || {}).avg_r;
    return `<tr><td>${setup(j.key)}</td><td>${j.watch ? badge('blue', 'Paper') : badge(s.trading_enabled ? 'green' : 'yellow', s.trading_enabled ? 'Demo' : 'Signals only')}</td>
      <td class="num opt">${rVal(bt)}</td><td class="num">${x.closed || 0}</td><td class="num opt">${x.closed ? num(x.win_pct, 0) + '%' : '–'}</td><td class="num">${x.closed ? rVal(x.avg_r) : '–'}</td></tr>`;
  }).join('') || emptyRow(6, 'Nothing is running. Tick a strategy on the Strategies page.'));
  $('jobsNote').textContent = `Avg R is profit per trade measured in the amount risked. ${s.jobs.some(j => j.candidate) ? '' : 'None of these has passed its backtest yet. '}`
    + (s.last_check ? `Last check ${clock(s.last_check)}.` : 'Waiting for the first check.');

  put('pos', s.positions.map(p => `<tr><td class="opt">${clock(p.opened)}</td><td title="Ticket ${esc(p.ticket)}">${esc(market(p.symbol))}</td><td>${side(p.action)}</td><td class="num opt">${esc(p.lots)}</td>
      <td class="num opt">${esc(p.entry)}</td><td class="num text-red">${esc(p.sl ?? '–')}</td><td class="num text-green">${esc(p.tp ?? '–')}</td><td class="num ${cls(p.profit)}">${signed(p.profit)}</td></tr>`).join('')
    || emptyRow(8, 'No open positions.'));
  const pend = s.pending || [];
  $('pendBox').hidden = !pend.length;
  put('pend', pend.map(o => `<tr><td class="opt">${clock(o.expires)}</td><td title="Ticket ${esc(o.ticket)}">${esc(market(o.symbol))}</td><td>${side(o.action)} ${esc(o.kind)}</td><td class="num opt">${esc(o.lots)}</td>
      <td class="num">${esc(o.entry)}</td><td class="num text-red">${esc(o.sl ?? '–')}</td><td class="num text-green">${esc(o.tp ?? '–')}</td></tr>`).join(''));
  const total = s.deals.reduce((t, d) => t + d.profit, 0);
  put('closedSum', s.deals.length ? `${plural(s.deals.length, 'trade')} · <span class="${cls(total)}">${signed(total)}</span>` : '');
  put('deals', s.deals.map(d => `<tr><td>${clock(d.time)}</td><td>${esc(market(d.symbol))}</td><td class="num">${esc(d.lots)}</td><td class="num ${cls(d.profit)}">${signed(d.profit)}</td></tr>`).join('')
    || emptyRow(4, 'Nothing closed today.'));

  put('limits', [
    ['Account', badge('blue', 'Demo only')],
    ['Size', c.risk_pct ? `${esc(c.risk_pct)}% risk, up to ${esc(c.lot_cap)} lots` : `${esc(c.lot)} lots`],
    ['Open trades', `${esc(c.max_open)} at most`],
    ['Trades per day', `${esc(c.max_trades_day)} at most`],
    ...(L.max_losing_trades_day ? [['Losing trades', `${s.losses_today ?? '–'} of ${esc(L.max_losing_trades_day)} today`]] : []),
    ['Daily loss stop', `${esc(L.max_daily_loss_pct)}%, closes everything`],
    ['Stop loss', 'On every order'],
    ['Spread check', c.ignore_spread ? badge('yellow', 'Off') : `Up to ${Math.round(L.max_spread_sl_frac * 100)}% of the stop`],
    ['Entry filters', c.filter_mode === 'relaxed' ? 'Relaxed' : 'Strict'],
  ].map(([k, v]) => `<span>${k}</span><span>${v}</span>`).join(''));
}

const KIND = {order: 'green', exit: 'green', error: 'red', kill: 'red', refused: 'red', info: 'blue'};
let seen = null;
function renderEvents(s) {
  put('events', s.events.map(e => `<div class="ev"><time>${clock(e.time)}</time><b class="text-${KIND[e.kind] || 'yellow'}">${esc(String(e.kind).replace(/_/g, ' '))}</b><span>${esc(e.msg)}</span></div>`).join('')
    || '<div class="empty">Nothing yet.</div>');
  const id = e => e.time + e.msg;                       // a toast for each new order, exit, refusal and kill
  if (seen) s.events.filter(e => !seen.has(id(e)) && ['order', 'exit', 'kill', 'refused'].includes(e.kind)).slice(0, 4)
    .forEach(e => toast(e.msg, {order: 'success', exit: 'info', kill: 'error', refused: 'warning'}[e.kind]));
  seen = new Set(s.events.map(id));
}

function renderResults(s) {
  const now = new Set(s.jobs.map(j => j.key)), demo = new Set(s.jobs.filter(j => !j.watch).map(j => j.key));
  Object.values((s.ai_desk || {}).desks || {}).forEach(d => now.add(d.key));
  const isOn = k => now.has(k) || k.startsWith('AI said') || / relaxed/.test(k);
  const rows = Object.entries(s.live_stats || {}).filter(([k, v]) => v.closed && !k.startsWith('gold_evening')).sort((a, b) => b[1].closed - a[1].closed);
  const old = $('oldJobs').checked;
  put('costRows', rows.filter(([k]) => old || isOn(k)).map(([k, v]) => `<tr><td>${setup(k)}${demo.has(k) ? badge('yellow', 'demo') : ''}</td><td class="num">${v.closed}</td><td class="num">${num(v.win_pct, 0)}%</td>
      <td class="num opt">${v.need_win_pct == null ? '–' : num(v.need_win_pct, 0) + '%'}</td><td class="num opt">${num(v.avg_win)} / ${num(v.avg_loss)}</td>
      <td class="num opt">${rVal(v.avg_r_gross)}</td><td class="num">${rVal(v.avg_r)}</td><td class="num opt">${v.cost_pct_stop == null ? '–' : num(v.cost_pct_stop, 0) + '%'}</td>
      <td>${v.verdict ? badge(v.avg_r > 0 ? 'green' : 'red', v.verdict) : '<span class="text-3">too few trades</span>'}</td></tr>`).join('') || emptyRow(9, 'No closed trades yet.'));
  const g = s.gold_evening;
  if (!g) return;
  $('geVerdict').textContent = g.verdict + '.' + (g.nights ? ` ${num(g.win_pct, 0)}% up, average ${signed(g.avg_gross_pct, 3)}% before costs and ${signed(g.avg_net_pct, 3)}% after.` : '')
    + (g.skipped || g.void ? ` Missed ${g.skipped + g.void} because ScalpForge was not running.` : '') + (g.open ? ` Holding since ${g.open.entry}.` : '') + (g.error ? ` Problem: ${g.error}` : '');
  put('geRows', g.recent.map(n => `<tr><td>${esc(n.day)}</td><td class="num">${esc(n.entry)}</td><td class="num">${esc(n.exit)}</td><td class="num opt">${rVal(n.gross_pct, 3, '%')}</td><td class="num">${rVal(n.net_pct, 3, '%')}</td></tr>`).join('')
    || emptyRow(5, 'No nights yet.'));
}
$('oldJobs').onchange = () => status && renderResults(status);

// ---------- AI Desk
const AGENTS = [['scan', 'SCAN', 'Charts', '◎'], ['crawler', 'CRAWLER', 'News', '☰'], ['social', 'SOCIAL', 'Mood', '◐'], ['vet', 'VET', 'Trend', '✓'],
  ['size', 'SIZE', 'Math', '⚖'], ['risk', 'RISK', 'Rules', '⛨'], ['chief', 'CHIEF', 'Lead', '★'], ['fills', 'FILLS', 'Orders', '⇄']];
const BTC = {crawler: ['flow', 'FLOW', 'Volume', '≋'], social: ['crowd', 'CROWD', 'Funding', '◐']};   // strategies/btc_desk.py
const AD = {sel: null, votes: {}, on: false};
const agentsOf = (desk) => String(desk).startsWith('btc') ? AGENTS.map(a => BTC[a[0]] || a) : AGENTS;
const deskName = (x) => `${market(x.symbol)} · ${x.desk.startsWith('ema') ? 'EMA bounce ' : x.desk.startsWith('btc swing') ? 'Swing 4h ' : x.desk.startsWith('btc day') ? 'Day 1h ' : ''}${x.desk.endsWith('core') ? 'Core' : 'Full'}`;
const money = (v, cur) => `${v < 0 ? '−' : ''}${esc(cur || 'R')}${Math.abs(+v || 0).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
const short = (t, n) => { t = String(t || ''); return t.length > n ? t.slice(0, n - 1) + '…' : t; };
const verdictBadge = (v) => badge({APPROVE: 'green', VETO: 'red'}[v] || 'blue', v);

function account(x) {
  const a = x.paper_account;
  if (!a) return '<div class="empty">No paper account yet.</div>';
  const vals = (a.curve || []).map(p => p.balance), W = 600, H = 100;
  if (vals.length < 2) vals.splice(0, vals.length, a.start, a.balance);
  const lo = Math.min(a.start, ...vals), hi = Math.max(a.start, ...vals), y = v => hi === lo ? H / 2 : 8 + (H - 16) * (1 - (v - lo) / (hi - lo));
  const line = vals.map((v, i) => `${(i / (vals.length - 1) * W).toFixed(1)},${y(v).toFixed(1)}`).join(' '), base = y(a.start).toFixed(1);
  const k = x.kill_rule, part = Math.min(100, 100 * (k.trading_days || 0) / (k.days_needed || 60));
  return `<div class="save-bar"><div class="big">${money(a.balance, a.currency)}</div><div class="mono ${cls(a.pnl)}">${a.pnl > 0 ? '+' : ''}${money(a.pnl, a.currency)} (${signed(a.return_pct)}%)</div></div>
    <svg class="eq ${cls(a.pnl) || 'text-blue'}" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Paper balance over time"><polygon class="ar" points="0,${base} ${line} ${W},${base}"/><line class="base" x1="0" x2="${W}" y1="${base}" y2="${base}"/><polyline class="ln" points="${line}"/></svg>
    <div class="kv"><span>Started with</span><span>${money(a.start, a.currency)}</span><span>Risk per trade</span><span>${esc(a.risk_percent)}%</span><span>Closed trades</span><span>${esc(a.trades)}</span><span>Largest drop</span><span>${esc(a.max_dd_pct)}%</span></div>
    <div class="prog"><div><span>Test progress</span><span class="mono">${esc(k.trading_days)} of ${esc(k.days_needed)} ${esc(k.unit || 'trading days')}</span></div>
      <div class="progress"><div class="progress-fill progress-sf ${esc(k.status)}" style="width:${part}%"></div></div><p class="note end">${esc(k.rule || (status.ai_desk || {}).rule)}</p></div>`;
}

function renderDesk(s) {
  const d = s.ai_desk;
  if (!d) return;
  AD.on = d.mode !== 'off';
  put('adMode', badge(!AD.on ? 'blue' : d.mode === 'demo' ? 'yellow' : 'green', d.mode));
  $('adClockBox').hidden = !AD.on;
  const keys = Object.keys(d.desks || {});
  if (!keys.includes(AD.sel)) AD.sel = keys[0] || null;
  put('adSeg', keys.map(k => `<button type="button" data-k="${esc(k)}" aria-pressed="${k === AD.sel}">${esc(deskName(d.desks[k]))}</button>`).join(''));
  const desk = AD.sel && d.desks[AD.sel], last = AD.sel && (d.last || {})[AD.sel];
  const html = desk ? agentsOf(desk.desk).map(([id, name, role, glyph], i) => {
    const v = last && last.votes.find(x => x.agent === id);
    let verdict = v && !/switched off/.test(v.reason) ? v.verdict : '', why = v ? v.reason : last ? 'not needed on this candle' : 'waiting for the first vote', label = verdict || 'IDLE';
    if (id === 'chief' && last) { verdict = label = last.chief; why = last.reason; }
    if (id === 'fills' && last) { verdict = last.filled ? 'APPROVE' : ''; label = !last.filled ? 'IDLE' : d.mode === 'demo' ? 'SENT' : 'PAPER'; why = last.filled ? `opened a ${last.direction || ''} trade` : 'no trade on this candle'; }
    return `<div class="agent ${esc(verdict)}" style="--i:${i}" title="${esc(why)}"><div class="ava" aria-hidden="true">${glyph}</div><b>${name}</b><small>${role}</small><em>${esc(label)}</em><p>${esc(short(why, 70))}</p></div>`;
  }).join('') : '';
  put('adPipe', html);
  const vote = last ? last.candle : '';
  if (desk && AD.votes[AD.sel] !== undefined && AD.votes[AD.sel] !== vote) {   // a new candle was voted on: show the votes come in once
    $('adPipe').classList.remove('sweep'); void $('adPipe').offsetWidth; $('adPipe').classList.add('sweep');
  }
  if (desk) AD.votes[AD.sel] = vote;
  put('adVerdict', !AD.on ? 'The AI Desk is off. Set AI_DESK_MODE=paper in .env and restart ScalpForge.' : !last ? 'Waiting for the next closed candle…'
    : `<b>CHIEF</b> ${verdictBadge(last.chief)} ${last.direction ? side(last.direction) : ''} <span class="text-2">${esc(last.reason)}</span><span class="mono">candle ${esc(last.candle)} UTC</span>`);
  $('adAcctDesk').textContent = desk ? deskName(desk) : '';
  put('adAcct', desk ? account(desk) : '<div class="empty">No desk yet.</div>');
  put('adDesks', keys.map(k => { const x = d.desks[k], r = x.kill_rule, a = x.paper_account;
    return `<tr><td>${esc(deskName(x))}</td><td class="num">${a ? `<span class="${cls(a.pnl)}">${money(a.balance, a.currency)}</span>` : '–'}</td><td class="num">${esc(r.trades)}</td><td class="num">${rVal(r.avg_r)}</td>
      <td class="num opt">${esc(r.trading_days)}/${esc(r.days_needed)} ${esc(r.unit || 'days')}</td><td title="${esc(r.text)}">${badge({pass: 'green', kill: 'red'}[r.status] || 'blue', r.status)}</td></tr>`; }).join('') || emptyRow(6, 'No desks.'));
  $('adHead').textContent = `${d.headlines_logged || 0} headlines saved for later research.`;
  const only = $('adOnlySetups').checked;
  put('adFeed', (d.feed || []).filter(f => !only || f.direction).map(f => `<div><span class="mono text-3">${clock(f.time)}</span><span><b>${esc(market(f.symbol))}</b> <span class="text-3">${esc(f.desk)}</span> ${f.direction ? side(f.direction) : ''}<small>${esc(short(f.reason, 110))}</small></span>${f.filled ? badge('green', f.paper ? 'PAPER' : 'SENT') : verdictBadge(f.chief || 'ABSTAIN')}</div>`).join('')
    || `<div class="empty" style="display:block">${AD.on ? 'No setups yet.' : 'The AI Desk is off.'}</div>`);
}
$('adSeg').addEventListener('click', e => { const b = e.target.closest('button[data-k]'); if (b) { AD.sel = b.dataset.k; renderDesk(status); } });
$('adOnlySetups').onchange = () => status && renderDesk(status);
setInterval(() => {
  const left = 300 - Math.floor(Date.now() / 1000) % 300;
  if (AD.on) $('adClock').textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`;
}, 1000);

function renderHelpers(s) {
  const ai = s.ai;
  if (!ai) return;
  const n = ai.news || {}, out = Object.entries(n.sitting_out || {});
  $('aiJournal').textContent = ai.journal ? ai.journal.text : 'No journal yet. One is written every day at 21:00 your time.';
  put('aiNews', (n.next || []).map(e => `<tr><td>${esc(new Date(e.time).toLocaleString([], {weekday: 'short', hour: '2-digit', minute: '2-digit'}))}</td><td style="white-space:normal">${esc(e.event)}</td></tr>`).join('') || emptyRow(2, 'No big news coming up this week.'));
  $('aiState').textContent = (out.length ? `Sitting out now: ${out.map(([k, v]) => `${market(k)} (${v})`).join(', ')}. ` : '') + (n.error ? `News problem: ${n.error}. ` : '')
    + (ai.enabled && ai.key ? `The AI also gives an opinion on each signal (${ai.checks.take} take, ${ai.checks.skip} skip, ${ai.checks.failed} no answer). It never blocks a trade.` : 'AI opinions are off. News sit-out still works.');
}

function renderConnection(s) {
  const a = s.account, ok = s.mt5 === 'connected', tg = s.telegram ? (s.telegram_error ? 'Error' : 'On') : 'Off';
  put('conn', [['MetaTrader 5', ok ? badge('green', 'Connected') : badge('red', 'Not connected')], ['Account', a ? `${esc(a.login)} (${esc(a.trade_mode.toLowerCase())})` : '–'], ['Server', a ? esc(a.server) : '–'],
    ['Auto-login', s.mt5_login && s.mt5_login.auto_login ? 'On' : 'Off'], ['Orders', s.trading_enabled ? 'Allowed on demo' : 'Off (TRADING_ENABLED=false)'], ['ML filter', esc(s.ml_filter)],
    ['Markets allowed', esc(s.limits.allowed_symbols.map(market).join(', '))]].map(([k, v]) => `<span>${k}</span><span>${v}</span>`).join(''));
  put('tgState', badge(tg === 'On' ? 'green' : tg === 'Off' ? 'blue' : 'red', tg));
  put('footStatus', [[ok ? 'green' : 'red', ok ? 'MT5 connected' : 'MT5 not connected'], [s.bot_running ? 'green' : 'yellow', s.bot_running ? 'Bot running' : 'Bot paused'], [s.telegram && !s.telegram_error ? 'green' : 'yellow', 'Telegram ' + tg.toLowerCase()]]
    .map(([c, t]) => `<li><span class="status-dot status-dot-${c}"></span>${t}</li>`).join(''));
}

let busy = false;
async function refresh() {
  if (busy) return;
  busy = true;
  try {
    let s;
    try { s = await get('/api/status'); } catch {
      setMode('red', 'OFFLINE'); $('headline').textContent = 'ScalpForge is not running. Start it, and this page reconnects by itself.';
      put('alerts', `<div class="alert danger">${WARN}<span><b>ScalpForge is not answering.</b> The numbers below may be old.</span></div>`);
      return;
    }
    status = s;
    const trading = s.trading_enabled && s.jobs.some(j => !j.watch);
    if (s.mt5 !== 'connected') setMode('red', 'NO MT5'); else if (s.kill_switch) setMode('red', 'KILLED'); else if (!s.bot_running) setMode('yellow', 'PAUSED');
    else if (trading) setMode('green', 'DEMO'); else setMode('blue', 'PAPER');
    all('.bot-btn').forEach(b => b.textContent = s.bot_running ? 'Pause' : 'Start');
    for (const draw of [renderAlerts, renderDashboard, renderEvents, renderResults, renderDesk, renderHelpers, renderConnection, renderControls])
      try { draw(s); } catch (e) { console.error(draw.name, e); }              // one broken card must not blank the others
  } finally { busy = false; }
}

// ---------- trade settings
const CTL = {cTp: 'tp_pips', cLot: 'lot', cRisk: 'risk_pct', cCap: 'lot_cap', cOpen: 'max_open', cDay: 'max_trades_day', cEAtr: 'entry_atr', cEExp: 'entry_expiry'};
const PICK = {cEntry: ['entry_type', 'market'], cMode: ['filter_mode', 'strict']};
const ENTRY_HINT = {market: 'Buys and sells at the current price', limit: 'Buy limit below the price, sell limit above it', stop: 'Buy stop above the price, sell stop below it'};
let ctlSaved = null, ctlDirty = false;
function ctlNotes() {
  $('hEntry').textContent = ENTRY_HINT[$('cEntry').value];
  all('.pend-only').forEach(e => e.hidden = $('cEntry').value === 'market');
  $('ctlWarn').hidden = !(+$('cTp').value > 0); $('spreadWarn').hidden = !$('cSpread').checked;
}
function fillControls(c) {
  for (const [id, k] of Object.entries(CTL)) $(id).value = c[k];
  for (const [id, [k, d]] of Object.entries(PICK)) $(id).value = c[k] || d;
  $('cSpread').checked = !!c.ignore_spread; ctlDirty = false; ctlNotes();
}
function renderControls(s) {
  const h = s.hard_limits, pips = Object.entries(s.pip_sizes || {}).filter(([, v]) => v).map(([k, v]) => `1 pip on ${market(k)} = ${v}`).join(', ');
  $('hTp').textContent = "0 keeps the strategy's own exit" + (pips ? `. ${pips}` : '');
  $('hCap').textContent = `Hard limit ${h.max_lot} (MAX_LOT in .env)`; $('hOpen').textContent = `Hard limit ${h.max_open} (MAX_POSITIONS in .env)`;
  $('cCap').max = $('cLot').max = h.max_lot; $('cOpen').max = h.max_open; $('cDay').max = h.max_trades_day;
  if (!ctlDirty && JSON.stringify(ctlSaved) !== JSON.stringify(s.controls)) { ctlSaved = s.controls; fillControls(ctlSaved); }
}
[...Object.keys(CTL), ...Object.keys(PICK), 'cSpread'].forEach(id => $(id).addEventListener('input', () => { ctlDirty = true; $('ctlState').textContent = 'Unsaved changes'; ctlNotes(); }));
$('ctlReset').onclick = () => { if (ctlSaved) fillControls(ctlSaved); $('ctlState').textContent = 'Changes undone'; };
$('ctlSave').onclick = () => press($('ctlSave'), async () => {
  const body = {ignore_spread: $('cSpread').checked};
  for (const [id, k] of Object.entries(CTL)) body[k] = $(id).value === '' ? null : Number($(id).value);
  for (const [id, [k]] of Object.entries(PICK)) body[k] = $(id).value;
  try { ctlSaved = (await post('/api/controls', body)).controls; } catch (e) { $('ctlState').textContent = 'Not saved: ' + e.message; throw e; }
  fillControls(ctlSaved); $('ctlState').textContent = 'Saved. Applies from the next signal'; toast('Trade settings saved', 'success');
});

// ---------- strategies
const VERDICT = {passed: 'green', 'positive, not proven': 'yellow', losing: 'red'};
const ticked = () => all('#stGrid input:checked').map(x => x.value);
function renderStrategies() {
  const on = new Set(catalog.enabled);
  $('stGrid').innerHTML = catalog.catalog.map(st => `<section class="glass st-card"><div class="card-head"><h2>${esc(st.title)}</h2>${st.passed ? badge('green', 'passed') : badge('yellow', 'not proven')}</div><p>${esc(st.about)}</p>
    <div class="table-wrap"><table class="table"><thead><tr><th>Trade</th><th>Market</th><th>TF</th><th class="num opt">Trades</th><th class="num">Win %</th><th class="num">Avg R</th><th class="opt">Verdict</th></tr></thead><tbody>${st.combos.map(c => {
      const may = c.allowed || on.has(c.key), name = `${market(c.symbol)} ${c.tf}`;
      return `<tr class="${on.has(c.key) ? 'on' : ''}"><td><input type="checkbox" value="${esc(c.key)}" ${on.has(c.key) ? 'checked' : ''} ${may ? '' : 'disabled'} aria-label="Trade ${esc(st.title)} on ${esc(name)}" title="${may ? 'Trade ' + esc(name) : esc(c.symbol) + ' is not in ALLOWED_SYMBOLS in .env'}"></td>
        <td>${esc(market(c.symbol))}</td><td>${esc(c.tf)}</td><td class="num opt">${c.trades ?? '–'}</td><td class="num">${num(c.win_pct, 0)}</td><td class="num">${rVal(c.avg_r)}</td><td class="opt">${badge(VERDICT[c.verdict] || 'blue', c.verdict.replace('positive, ', ''))}</td></tr>`; }).join('')}</tbody></table></div></section>`).join('');
  $('stState').textContent = on.size ? `${plural(on.size, 'setup')} trading on demo` : 'No setup is trading on demo';
  $('stNote').textContent = (catalog.source === '.env' ? 'Started from STRATEGIES in .env. Once you save here, this list is used instead. ' : '') + 'Changes apply on the next candle. Open trades keep their stop and target. Greyed-out markets are not in ALLOWED_SYMBOLS in .env.';
}
$('stGrid').addEventListener('change', e => { e.target.closest('tr').classList.toggle('on', e.target.checked); $('stState').textContent = `Unsaved changes: ${ticked().length} ticked`; });
async function loadStrategies() {
  try { catalog = await get('/api/strategies'); renderStrategies(); if (status) { renderDashboard(status); renderResults(status); } }
  catch { $('stGrid').innerHTML = '<div class="empty">Could not load the strategies. Refresh the page to try again.</div>'; $('stState').textContent = 'Not loaded'; }
}
$('stReset').onclick = () => { if (catalog) { renderStrategies(); $('stState').textContent = 'Changes undone'; } };
$('stSave').onclick = () => {
  if (!catalog) return;                                 // never save an empty list just because loading failed
  const keys = ticked(), passed = new Set(catalog.catalog.flatMap(st => st.combos).filter(c => c.candidate).map(c => c.key));
  if (keys.some(k => !passed.has(k)) && !confirm('Some ticked strategies did NOT pass the backtest. On demo they are only an experiment. Save anyway?')) return;
  press($('stSave'), async () => {
    let r;
    try { r = await post('/api/strategies', {strategies: keys}); } catch (e) { $('stState').textContent = 'Not saved: ' + e.message; throw e; }
    toast(`Strategies saved: ${r.strategies.length} running`, 'success'); await loadStrategies();
  });
};

let btRows = [];
function renderBacktest() {
  const f = $('btFilter').value;
  put('bt', btRows.filter(r => !f || r.tf === f).sort((a, b) => b.test_avg_r - a.test_avg_r).map(r => `<tr><td>${esc(title(r.strategy))}</td><td>${esc(market(r.symbol))}</td><td>${esc(r.tf)}</td><td class="num">${esc(r.test_trades)}</td>
    <td class="num">${num(r.test_win_pct, 0)}</td><td class="num">${rVal(+r.test_avg_r, 3)}</td><td class="num">${num(r.test_t)}</td><td class="num">${rVal(+r.stress_avg_r, 3)}</td><td class="num">${rVal(+r.gross_avg_r, 3)}</td>
    <td>${r.candidate === 'True' ? badge('green', 'candidate') : +r.test_trades < 100 ? badge('blue', 'too few trades') : badge('red', 'no edge')}</td></tr>`).join('') || emptyRow(10, 'No report yet. Run: python -m scalpforge.research'));
}
$('btFilter').onchange = renderBacktest;
async function loadBacktest() {
  try { const d = await get('/api/backtest'); btRows = d.rows; if (d.generated) $('btGen').textContent = 'Made on ' + new Date(d.generated * 1000).toLocaleDateString([], {dateStyle: 'medium'}) + '.'; } catch { btRows = []; }
  renderBacktest();
}

// ---------- background: the slow candles behind every Forge. Simulated decoration, so it has no prices.
(() => {
  const el = $('backdrop'), x = el.getContext('2d'), calm = matchMedia('(prefers-reduced-motion: reduce)').matches, STEP = 12;
  let W = 0, H = 0, off = 0, last = 0, lo = 0, hi = 0, on = localStorage.getItem('sf-background') !== 'off';
  const k = [];
  const next = (o) => { const c = o + (Math.random() - .49) * 6; return {o, c, h: Math.max(o, c) + Math.random() * 2.4, l: Math.min(o, c) - Math.random() * 2.4}; };
  const draw = () => {
    while (k.length < W / STEP + 3) k.push(next(k.length ? k[k.length - 1].c : 1000));
    x.clearRect(0, 0, W, H);
    const a = Math.min(...k.map(c => c.l)), b = Math.max(...k.map(c => c.h));
    lo = lo ? lo + (a - lo) * .06 : a; hi = hi ? hi + (b - hi) * .06 : b;
    const y = v => H * (.88 - (v - lo) / (hi - lo || 1) * .74);
    x.globalAlpha = .13;
    k.forEach((c, i) => { const X = i * STEP - off; x.fillStyle = c.c >= c.o ? '#00e676' : '#ff3d57'; x.fillRect(X - .5, y(c.h), 1, y(c.l) - y(c.h)); x.fillRect(X - 3.5, y(Math.max(c.o, c.c)), 7, Math.max(1, Math.abs(y(c.o) - y(c.c)))); });
  };
  const size = () => { const d = Math.min(devicePixelRatio || 1, 2); W = innerWidth; H = innerHeight; el.width = W * d; el.height = H * d; x.setTransform(d, 0, 0, d, 0, 0); draw(); };
  const loop = (t) => {                                 // about 20 pictures a second, which leaves the PC to MT5
    if (!on || calm) return;
    requestAnimationFrame(loop);
    if (t - last < 50) return;
    off += STEP * Math.min(.1, (t - last) / 1000) / 3; last = t;
    if (off >= STEP) { off -= STEP; k.shift(); }
    draw();
  };
  const show = () => { document.body.classList.toggle('still', !on); all('.bg-btn').forEach(b => b.setAttribute('aria-pressed', on)); };
  all('.bg-btn').forEach(b => b.onclick = () => { on = !on; localStorage.setItem('sf-background', on ? 'on' : 'off'); show(); if (on) requestAnimationFrame(loop); });
  addEventListener('resize', size); show(); size(); requestAnimationFrame(loop);
})();

showPage(); refresh(); loadStrategies(); loadBacktest();
setInterval(() => { if (!document.hidden) refresh(); }, 3000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
