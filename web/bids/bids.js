/* Power Bids: reads ../data/bids/bids.json (scripts/export_bids.py, after every collection pass).
   Each auction is compared with its own request. Requests are never added up across auctions: the same
   delivery month is often auctioned again. */
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const icon = n => `<svg class="i" aria-hidden="true"><use href="../icons.svg?v=2#${n}"/></svg>`;
const fmt = (v, d = 0) => v == null || Number.isNaN(v) ? '–' : Number(v).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d });
const DAY = 864e5, tOf = d => Date.parse(`${d}T00:00:00Z`);
const date = (d, o = { day: 'numeric', month: 'short', year: 'numeric' }) => new Date(tOf(d)).toLocaleDateString('en-GB', { ...o, timeZone: 'UTC' });
const mon = d => date(d, { month: 'short', year: 'numeric' });

function setTheme(dark) {
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  try { localStorage.setItem('pw-theme', dark ? 'dark' : 'light'); } catch { /* private mode */ }
  const b = $('#theme');
  b.setAttribute('aria-pressed', dark);
  b.title = b.ariaLabel = dark ? 'Light mode' : 'Dark mode';
  b.innerHTML = icon(dark ? 'sun' : 'moon');
  $('meta[name=theme-color]').setAttribute('content', dark ? '#0b0d14' : '#f4f1ea');
}
setTheme(document.documentElement.dataset.theme === 'dark');
$('#theme').onclick = () => setTheme(document.documentElement.dataset.theme !== 'dark');

const get = () => fetch('../data/bids/bids.json', { cache: 'no-cache' }).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });
const D = await get().catch(() => new Promise(r => setTimeout(r, 4000)).then(get)).catch(e => {
  $('#lede').textContent = 'The auction results could not be loaded just now. Please reload the page in a minute.';
  throw e;
});

const SLOTS = { evening: ['Evening peak', 'evening'], rtc: ['Round the clock', 'round-the-clock'], other: ['Other hours', 'other-hours'], all: ['All', 'short-term'] };
const slotOf = r => r.sf >= '17:00' ? 'evening' : r.sf === '00:00' && r.st === '24:00' ? 'rtc' : 'other';
const R = D.requests.map(([a, ask, from, to, sf, st, got, avg, lo, hi]) => {
  const [ref, b, day] = D.auctions[a];
  const r = { a, ref, buyer: D.buyers[b], day, ask, from, to, sf, st, got, avg, lo, hi, days: (tOf(to) - tOf(from)) / DAY + 1 };
  r.slot = slotOf(r);
  const h = s => +s.slice(0, 2) + s.slice(3) / 60;
  r.hours = ((h(st) - h(sf)) + 24) % 24 || 24;
  return r;
});
const raNo = ref => ref.split('/').slice(-3).join('/');   // 26-27/RA/89

const P = new URLSearchParams(location.hash.slice(1));
let buyer = D.buyers.includes(P.get('buyer')) ? P.get('buyer') : 'Tamil Nadu';
let slot = SLOTS[P.get('hours')] ? P.get('hours') : 'evening';
let shown = 40;

// one auction: MW averaged over its delivery days, price weighted by the energy allotted
function auctions(rows) {
  const m = new Map();
  for (const r of rows) (m.get(r.a) || m.set(r.a, []).get(r.a)).push(r);
  return [...m.values()].map(v => {
    const s = f => v.reduce((q, r) => q + f(r), 0), e = s(r => r.got * r.days * r.hours), d = s(r => r.days);
    const won = v.filter(r => r.got > 0);
    return { ref: v[0].ref, day: v[0].day, n: v.length, ask: s(r => r.ask * r.days) / d, got: s(r => r.got * r.days) / d, energy: e,
      share: e / s(r => r.ask * r.days * r.hours), price: e ? s(r => r.got * r.days * r.hours * (r.avg || 0)) / e : null,
      lo: won.length ? Math.min(...won.map(r => r.lo)) : null, hi: won.length ? Math.max(...won.map(r => r.hi)) : null,
      from: v.map(r => r.from).sort()[0], to: v.map(r => r.to).sort().at(-1) };
  }).sort((a, b) => a.day.localeCompare(b.day) || a.ref.localeCompare(b.ref));
}
const span = (a, b) => mon(a) === mon(b) ? mon(a) : `${mon(a)} to ${mon(b)}`;
const fyOf = d => { const y = +d.slice(0, 4) - (+d.slice(5, 7) < 4); return `${y}-${String(y + 1).slice(2)}`; };
const avgPrice = v => { const e = v.reduce((q, a) => q + a.energy, 0); return e ? v.reduce((q, a) => q + a.energy * (a.price || 0), 0) / e : null; };

/* ---------------------------------------------------------------- charts */
const tip = $('#tip');
function showTip(x, y, html) {
  tip.innerHTML = html; tip.hidden = false;
  const b = tip.getBoundingClientRect();
  tip.style.left = `${Math.max(8, Math.min(innerWidth - b.width - 8, x + 14))}px`;
  tip.style.top = `${y + 16 + b.height > innerHeight ? Math.max(8, y - b.height - 12) : y + 16}px`;
}
function ticks(hi, n = 5) {
  const raw = hi / n, p = 10 ** Math.floor(Math.log10(raw)), s = [1, 2, 2.5, 5, 10].find(k => k * p >= raw) * p, out = [];
  for (let v = 0; v < hi + s * .999; v += s) out.push(v);
  return out;
}
const tipFor = a => `<b>${date(a.day)}</b> · ${esc(raNo(a.ref))}<br>Delivery ${span(a.from, a.to)}<br>Asked ${fmt(a.ask)} MW, allotted ${fmt(a.got)} MW (${fmt(a.share * 100)}%)<br>`
  + (a.price == null ? 'Nothing allotted' : `Average ₹${fmt(a.price, 2)}, from ₹${fmt(a.lo, 2)} to ₹${fmt(a.hi, 2)}`);
function draw(el, A, kind) {
  const W = Math.max(280, el.clientWidth), H = kind === 'price' ? 280 : 240, L = 46, B = 40, T = 20, iw = W - L - 6, ih = H - T - B;
  const tk = ticks(Math.max(1, ...A.map(a => kind === 'price' ? a.hi || 0 : a.ask))), top = tk.at(-1), y = v => T + ih * (1 - v / top);
  const step = iw / A.length, bw = Math.min(34, step * .68), x = i => L + step * (i + .5);
  let s = `<g class="ax">${tk.map(v => `<line x1="${L}" x2="${W - 6}" y1="${y(v)}" y2="${y(v)}"${v ? '' : ' class="base"'}/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${kind === 'price' ? '₹' : ''}${fmt(v, v % 1 ? 1 : 0)}</text>`).join('')}`;
  let lastX = -99, lastY = '';
  A.forEach((a, i) => {   // month under a column where it fits, the year under its first column
    const yr = a.day.slice(0, 4);
    if (x(i) - lastX >= 32) { s += `<text x="${x(i)}" y="${H - B + 16}" text-anchor="middle">${date(a.day, { month: 'short' })}</text>`; lastX = x(i); 
      if (yr !== lastY) { s += `<text x="${x(i)}" y="${H - B + 32}" text-anchor="middle" font-weight="700">${yr}</text>`; lastY = yr; } }
  });
  s += '</g>';
  const peak = A.reduce((m, a, i) => a.price != null && (m < 0 || a.price > A[m].price) ? i : m, -1), lab = new Set([peak, A.length - 1]);
  A.forEach((a, i) => {
    if (kind === 'price') {
      if (a.price != null) s += `<line class="rng" x1="${x(i)}" x2="${x(i)}" y1="${y(a.lo)}" y2="${y(a.hi)}"/><circle class="dot" cx="${x(i)}" cy="${y(a.price)}" r="${Math.min(6, bw / 2)}"/>`;
      else s += `<text class="none" x="${x(i)}" y="${y(0) - 6}" text-anchor="middle">×</text>`;
      if (a.price != null && lab.has(i) && (i === peak || Math.abs(x(i) - x(peak)) > 40)) s += `<text class="lbl" x="${x(i)}" y="${y(a.hi) - 7}" text-anchor="${i > A.length - 2 && A.length > 3 ? 'end' : 'middle'}">₹${fmt(a.price, 1)}</text>`;
    } else s += `<rect class="ask" x="${x(i) - bw / 2}" y="${y(a.ask)}" width="${bw}" height="${y(0) - y(a.ask)}"/><rect class="got" x="${x(i) - bw / 2}" y="${y(a.got)}" width="${bw}" height="${y(0) - y(a.got)}"/>`;
    s += `<rect class="band" data-i="${i}" tabindex="0" role="img" aria-label="${esc(tipFor(a).replace(/<[^>]+>/g, ' '))}" x="${x(i) - step / 2}" y="${T}" width="${step}" height="${ih}"/>`;
  });
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="group" aria-label="${kind === 'price' ? 'Price' : 'MW'} by auction">${s}</svg>`;
  el.querySelectorAll('.band').forEach(b => {
    const a = A[b.dataset.i];
    b.onpointermove = b.onpointerdown = e => showTip(e.clientX, e.clientY, tipFor(a));
    b.onpointerleave = b.onblur = () => { tip.hidden = true; };
    b.onfocus = () => { const q = b.getBoundingClientRect(); showTip(q.left + q.width / 2, q.top, tipFor(a)); };
  });
}

/* ------------------------------------------------------------------ page */
function render() {
  const mine = R.filter(r => r.buyer === buyer), has = k => k === 'all' ? mine.length : mine.some(r => r.slot === k);
  if (!has(slot)) slot = ['evening', 'rtc', 'other', 'all'].find(has);
  const rows = mine.filter(r => slot === 'all' || r.slot === slot), all = auctions(rows), last = all.at(-1);
  const A = all.slice(innerWidth < 600 ? -14 : -30), w = SLOTS[slot][1], TN = buyer === 'Tamil Nadu';
  history.replaceState(null, '', TN && slot === 'evening' ? location.pathname : `#${new URLSearchParams({ buyer, hours: slot })}`);

  $('#buyer').value = buyer;
  $('#slot').innerHTML = Object.entries(SLOTS).map(([k, [n]]) => `<button type="button" data-k="${k}" aria-pressed="${k === slot}"${has(k) ? '' : ' disabled'}>${n}</button>`).join('');
  $('#title').textContent = `What does ${buyer} pay for ${slot === 'all' ? 'short-term' : w} power?`;

  const fy = fyOf(last.day), cur = avgPrice(all.filter(a => fyOf(a.day) === fy)), prevFy = all.filter(a => fyOf(a.day) < fy && a.price != null).map(a => fyOf(a.day)).at(-1);
  const prev = prevFy && avgPrice(all.filter(a => fyOf(a.day) === prevFy)), top = all.filter(a => a.price != null).reduce((m, a) => !m || a.price > m.price ? a : m, null);
  $('#lede').innerHTML = `At its latest ${w} auction, on ${date(last.day)}, ${esc(buyer)} asked for <b>${fmt(last.ask)} MW</b> and was allotted <b>${fmt(last.got)} MW</b>`
    + (last.price != null ? ` at an average of <b>₹${fmt(last.price, 2)} a unit</b>` : '') + `, for delivery in ${span(last.from, last.to)}.`
    + (cur && prev ? ` Its ${w} auctions in ${fy} averaged ₹${fmt(cur, 2)}, against ₹${fmt(prev, 2)} in ${prevFy}.` : '');

  const card = (ic, h, v, u, p) => `<div class="rate"><h4>${icon(ic)}${h}</h4><div class="v">${v}<small> ${u}</small></div><p>${p}</p></div>`;
  $('#kpis').innerHTML = card('bolt', 'Asked for', fmt(last.ask), 'MW', `latest auction, ${date(last.day)}`)
    + card('bolt', 'Allotted', fmt(last.got), 'MW', `${fmt(last.share * 100)}% of the request`)
    + card('coins', 'Average price', last.price == null ? '–' : `₹${fmt(last.price, 2)}`, 'a unit', last.price == null ? 'nothing allotted' : last.lo === last.hi ? 'one price for every accepted offer' : `accepted offers from ₹${fmt(last.lo, 2)} to ₹${fmt(last.hi, 2)}`)
    + card('chart', 'Dearest auction', top ? `₹${fmt(top.price, 2)}` : '–', 'a unit', top ? `${date(top.day)}, for ${span(top.from, top.to)}` : '');

  const cut = A.length < all.length ? `The latest ${A.length} of ${all.length} auctions. ` : '';
  $('#price-note').textContent = `${cut}₹ per unit (kWh), by date of auction. The average is weighted by the energy allotted.${A.some(a => a.price == null) ? ' × marks an auction where nothing was allotted.' : ''}`;
  $('#mw-note').textContent = `${cut}Average MW per request over the delivery days. The same months are often auctioned again, so these bars should not be added together.`;
  draw($('#c-price'), A, 'price');
  draw($('#c-mw'), A, 'mw');

  const T = [...rows].sort((a, b) => b.day.localeCompare(a.day) || b.a - a.a || a.from.localeCompare(b.from) || a.sf.localeCompare(b.sf));
  $('#t-note').textContent = `${fmt(T.length)} requests in ${fmt(all.length)} auctions since ${mon(all[0].day)}, newest first.`;
  $('#reqs tbody').innerHTML = T.slice(0, shown).map(r => `<tr${r.got ? '' : ' class="none"'}><td class="nm"><b>${date(r.day)}</b><small>${esc(raNo(r.ref))}</small></td>
    <td class="nm">${date(r.from, { day: 'numeric', month: 'short' })} to ${date(r.to)}<small>${r.sf} to ${r.st}</small></td><td class="num">${fmt(r.ask)}</td><td class="num">${r.got ? fmt(r.got) : 'none'}</td>
    <td class="num wide">${fmt(r.got / r.ask * 100)}%</td><td class="num"><b>${fmt(r.avg, 2)}</b></td><td class="num wide">${r.got ? r.lo === r.hi ? fmt(r.lo, 2) : `${fmt(r.lo, 2)} to ${fmt(r.hi, 2)}` : '–'}</td></tr>`).join('');
  $('#more').hidden = T.length <= shown;
  $('#more').textContent = `Show all ${fmt(T.length)}`;

  const now = new Date(Date.now() + 5.5 * 36e5).toISOString().slice(0, 19), U = D.upcoming.filter(u => u[3] > now), mineU = U.filter(u => u[1] === buyer);
  const li = u => `<li><b>${esc(u[1])}</b>, ${date(u[2].slice(0, 10))} at ${u[2].slice(11, 16)} IST <small>(${esc(raNo(u[0]))})</small></li>`;
  $('#upcoming').innerHTML = `<p class="note">${mineU.length ? '' : `No ${esc(buyer)} auction is on MSTC's current list. `}${U.length ? `${mineU.length ? '' : 'Next for other buyers:'}` : ''}</p><ul class="up">${(mineU.length ? mineU : U.slice(0, 6)).map(li).join('')}</ul>`;
}
$('#buyer').innerHTML = [...new Set(R.map(r => r.buyer))].sort((a, b) => (b === 'Tamil Nadu') - (a === 'Tamil Nadu') || a.localeCompare(b, 'en', { sensitivity: 'base' })).map(b => `<option value="${esc(b)}">${esc(b)}</option>`).join('');
$('#buyer').onchange = e => { buyer = e.target.value; shown = 40; render(); };
$('#slot').onclick = e => { const b = e.target.closest('button'); if (b && !b.disabled) { slot = b.dataset.k; shown = 40; render(); $(`#slot [data-k=${slot}]`).focus(); } };
$('#more').onclick = () => { shown = Infinity; render(); };
$('#sources').innerHTML = `<h2>About these figures</h2><ul>
  <li>Source: <a href="https://www.mstcecommerce.com/auctionhome/ppa/admin/Views/deep_result.jsp" target="_blank" rel="noopener">DEEP e-bidding results</a>, published by MSTC for the Ministry of Power. Short-term auctions only.${D.checked ? ` Last checked ${new Date(D.checked).toLocaleString('en-GB', { timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short' })} IST; checked every 6 hours.` : ''}</li>
  <li>MSTC prints prices without a unit. They are read here as ₹ per kWh, which fits the levels seen since 2016.</li>
  <li>An allotment is the result of the auction. It does not show that the contract was signed or the power delivered. MSTC does not name the sellers.</li>
  <li>Evening peak means a daily slot that starts at 17:00 or later.</li>
  <li>Tamil Nadu combines the names its utility has used on MSTC: Tamil Nadu Electricity Board and TANGEDCO.</li></ul>`;
render();
let rt, lw = innerWidth;
addEventListener('resize', () => { if (innerWidth === lw) return; lw = innerWidth; clearTimeout(rt); rt = setTimeout(render, 150); });
addEventListener('scroll', () => { tip.hidden = true; }, { passive: true });
