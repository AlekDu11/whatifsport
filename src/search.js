// Header team search: loads /assets/teams.json once, matches Ukrainian and Latin names, city, old names.
(function () {
  var box = document.getElementById('qs'), res = document.getElementById('qsr');
  if (!box) return;
  var data = null, sel = -1;
  var pl = function (n) { var a = n % 10, b = n % 100; return a === 1 && b !== 11 ? 'матч' : a >= 2 && a <= 4 && (b < 12 || b > 14) ? 'матчі' : 'матчів'; };
  var norm = function (s) { return (s || '').toLowerCase().replace(/['’ʼ`«»"]/g, '').replace(/ё/g, 'е'); };
  function load(cb) {
    if (data) return cb();
    fetch('/assets/teams.json').then(function (r) { return r.json(); }).then(function (d) {
      data = d.map(function (r) { return { id: r[0], uk: r[1], city: r[2], key: norm(r[1] + ' ' + r[2] + ' ' + r[3]), n: r[4], cur: r[5], pl: r[6] === 'p', nt: r[6] === 'n', gp: r[6] === 'g', kl: r[6] === 'k' }; });
      cb();
    });
  }
  function show() {
    var q = norm(box.value.trim());
    if (q.length < 2) { res.hidden = true; return; }
    var words = q.split(/\s+/);
    var hits = data.filter(function (t) { return words.every(function (w) { return t.key.indexOf(w) >= 0; }); })
      .sort(function (a, b) { return (a.pl || a.nt || a.gp) - (b.pl || b.nt || b.gp) || (norm(b.uk).indexOf(q) === 0) - (norm(a.uk).indexOf(q) === 0) || b.cur - a.cur || b.n - a.n; })
      .slice(0, 8);
    sel = -1;
    res.innerHTML = hits.length ? hits.map(function (t) {
      if (t.kl) return '<a href="/klub/' + t.id + '/"><b>' + t.uk + '</b><span>' + t.city + ' · ' + t.n + ' ' + pl(t.n) + '</span></a>';
      if (t.gp) return '<a href="/gravets/' + t.id + '/"><b>' + t.uk + '</b><span>' + t.city + ' · ' + t.n + ' ' + pl(t.n) + '</span></a>';
      if (t.nt) return '<a href="/zbirni/' + t.id + '/"><b>' + t.uk + '</b><span>національна збірна · ' + t.n + ' ' + pl(t.n) + '</span></a>';
      if (t.pl) return '<a href="/player/' + t.id + '/"><b>' + t.uk + '</b><span>' + t.city + ' · ' + t.n + ' ' + pl(t.n) + ' у сезоні</span></a>';
      return '<a href="/team/' + t.id + '/"><b>' + t.uk + '</b><span>' + t.city + (t.cur ? ' · УПЛ' : '') + ' · ' + t.n.toLocaleString('uk') + ' ' + pl(t.n) + '</span></a>';
    }).join('') : '<div class="none">Нічого не знайдено</div>';
    res.hidden = false;
  }
  box.addEventListener('input', function () { load(show); });
  box.addEventListener('focus', function () { load(show); });
  box.addEventListener('keydown', function (ev) {
    var items = res.querySelectorAll('a');
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
      ev.preventDefault();
      sel = Math.max(0, Math.min(items.length - 1, sel + (ev.key === 'ArrowDown' ? 1 : -1)));
      items.forEach(function (a, i) { a.classList.toggle('on', i === sel); });
    } else if (ev.key === 'Enter' && items.length) {
      location.href = items[Math.max(sel, 0)].getAttribute('href');
    } else if (ev.key === 'Escape') { res.hidden = true; box.blur(); }
  });
  document.addEventListener('click', function (ev) { if (!ev.target.closest('.search')) res.hidden = true; });
})();

// Tap tooltips: on phones there is no hover, so a tap shows the same hint a mouse would (form chips, chart dots).
(function () {
  var tip = null, timer = null;
  function textOf(el) {
    if (el.getAttribute && el.getAttribute('title')) return el.getAttribute('title');
    var t = el.querySelector && el.querySelector(':scope > title');
    return t ? t.textContent : '';
  }
  document.addEventListener('click', function (ev) {
    var el = ev.target.closest('.form span, svg circle, svg .hit, .dots i');
    if (!el) return;
    var txt = textOf(el);
    if (!txt) return;
    ev.preventDefault();   // a chip inside a link shows its hint instead of navigating
    if (!tip) { tip = document.createElement('div'); tip.className = 'tip'; document.body.appendChild(tip); }
    tip.textContent = txt;
    var x = Math.min(ev.clientX + 10, window.innerWidth - 270), y = ev.clientY + 14;
    tip.style.left = Math.max(8, x) + 'px'; tip.style.top = y + 'px'; tip.hidden = false;
    clearTimeout(timer); timer = setTimeout(function () { tip.hidden = true; }, 3500);
  });
})();

// Pagination for long lists: any element with data-page="N" shows N items at a time with ← 1 2 3 → under it.
// Works for tables (rows of tbody) and card grids (children). All items stay in the HTML, so search engines see everything.
(function () {
  document.querySelectorAll('[data-page]').forEach(function (box) {
    var per = +box.dataset.page || 20;
    var host = box.tagName === 'TABLE' ? box.tBodies[0] : box;
    var items = Array.prototype.slice.call(host.children);
    if (items.length <= per) return;
    var pages = Math.ceil(items.length / per), cur = 0;
    var nav = document.createElement('nav');
    nav.className = 'pager';
    nav.setAttribute('aria-label', 'Сторінки');
    var anchor = box.closest('.scroll') || box;
    anchor.parentNode.insertBefore(nav, anchor.nextSibling);
    function btn(label, page, cls, dis) {
      return '<button type="button" data-p="' + page + '" class="' + (cls || '') + '"' + (dis ? ' disabled' : '') + '>' + label + '</button>';
    }
    function nums() {
      var out = [], s = Math.max(0, Math.min(cur - 2, pages - 5)), e = Math.min(pages, s + 5);
      if (s > 0) out.push(btn('1', 0), s > 1 ? '<span>…</span>' : '');
      for (var i = s; i < e; i++) out.push(btn(String(i + 1), i, i === cur ? 'on' : ''));
      if (e < pages) out.push(e < pages - 1 ? '<span>…</span>' : '', btn(String(pages), pages - 1));
      return out.join('');
    }
    function show(p, scroll) {
      cur = Math.max(0, Math.min(pages - 1, p));
      items.forEach(function (el, i) { el.style.display = (i >= cur * per && i < (cur + 1) * per) ? '' : 'none'; });
      nav.innerHTML = btn('←', cur - 1, 'arr', cur === 0) + nums() + btn('→', cur + 1, 'arr', cur === pages - 1) +
        '<small>' + (cur * per + 1) + '–' + Math.min(items.length, (cur + 1) * per) + ' з ' + items.length + '</small>';
      if (scroll) { var top = anchor.getBoundingClientRect().top + window.scrollY - 90; if (window.scrollY > top) window.scrollTo({ top: top, behavior: 'smooth' }); }
    }
    nav.addEventListener('click', function (ev) { var b = ev.target.closest('button[data-p]'); if (b && !b.disabled) show(+b.dataset.p, true); });
    show(0, false);
  });
})();

// Club page tabs (all content is in the HTML for search engines; tabs only show one part at a time).
(function () {
  var links = document.querySelectorAll('[data-tab-link]');
  if (!links.length) return;
  function show(k, push) {
    var pane = document.querySelector('[data-tab="' + k + '"]');
    if (!pane) return;
    document.querySelectorAll('[data-tab]').forEach(function (p) { p.hidden = p !== pane; });
    document.querySelectorAll('.ctabs [data-tab-link]').forEach(function (a) { a.classList.toggle('on', a.dataset.tabLink === k); });
    if (push) history.replaceState(null, '', '#tab-' + k);
  }
  links.forEach(function (a) {
    a.addEventListener('click', function (ev) {
      ev.preventDefault(); show(a.dataset.tabLink, true);
      var nav = document.querySelector('.ctabs'); if (nav && a.closest('.tabpane')) window.scrollTo({ top: nav.getBoundingClientRect().top + scrollY - 70, behavior: 'smooth' });
    });
  });
  var m = location.hash.match(/^#tab-(\w+)/);
  if (m) show(m[1], false);
  else if (location.hash) {      // an anchor inside a hidden tab (#sklad, #rezultaty…): open that tab
    var el = document.getElementById(location.hash.slice(1)), pane = el && el.closest('[data-tab]');
    if (pane) { show(pane.dataset.tab, false); setTimeout(function () { el.scrollIntoView(); }, 0); }
  }
})();

// Home: results / upcoming switch.
(function () {
  document.querySelectorAll('[data-mt]').forEach(function (b) {
    b.addEventListener('click', function () {
      document.querySelectorAll('[data-mt]').forEach(function (x) { x.classList.toggle('on', x === b); });
      document.querySelectorAll('[data-mpane]').forEach(function (p) { p.hidden = p.dataset.mpane !== b.dataset.mt; });
    });
  });
})();


// shared helpers: Kyiv day, plural, dates, one fetch of data/tables.json (the bot refreshes it twice a day)
window.wisPl = function (n, a, b, c) { var x = n % 10, y = n % 100; return x === 1 && y !== 11 ? a : x >= 2 && x <= 4 && (y < 12 || y > 14) ? b : c; };
window.wisToday = function () { return new Date().toLocaleString('sv-SE', { timeZone: 'Europe/Kyiv' }).slice(0, 10); };
window.wisDays = function (d) { return Math.round((Date.parse(d + 'T00:00:00Z') - Date.parse(wisToday() + 'T00:00:00Z')) / 864e5); };
window.wisWhen = function (d, t) {
  var MON = ['січня', 'лютого', 'березня', 'квітня', 'травня', 'червня', 'липня', 'серпня', 'вересня', 'жовтня', 'листопада', 'грудня'];
  var WD = ['нд', 'пн', 'вт', 'ср', 'чт', 'пт', 'сб'];
  var x = new Date(d + 'T12:00:00Z');
  return WD[x.getUTCDay()] + ', ' + x.getUTCDate() + ' ' + MON[x.getUTCMonth()] + (t ? ', ' + t : '');
};
var _tj = null;
window.wisTJ = function () {
  if (!_tj) _tj = fetch('https://raw.githubusercontent.com/AlekDu11/whatifsport/main/data/tables.json?v=' + Math.floor(Date.now() / 6e5)).then(function (r) { return r.json(); }).catch(function () { return null; });
  return _tj;
};
window.wisStand = function (L) {
  var rows = {};
  var row = function (t) { return rows[t] || (rows[t] = { t: t, p: 0, gf: 0, ga: 0, pts: 0 }); };
  L.ms.forEach(function (m) {
    [[m[1], m[3], m[4]], [m[2], m[4], m[3]]].forEach(function (x) { var r = row(x[0]); r.p++; r.gf += x[1]; r.ga += x[2]; r.pts += x[1] > x[2] ? 3 : x[1] === x[2] ? 1 : 0; });
  });
  var order = Object.keys(rows).map(function (k) { return rows[k]; }).sort(function (a, b) { return b.pts - a.pts || (b.gf - b.ga) - (a.gf - a.ga) || b.gf - a.gf; });
  if (L.official && L.official.reduce(function (s, r) { return s + r[1]; }, 0) === order.reduce(function (s, r) { return s + r.p; }, 0))
    order = L.official.map(function (r) { return { t: r[0], p: r[1], gf: r[5], ga: r[6], pts: r[7] }; });
  return order;
};

// «Мій клуб»: one club remembered in this browser; shown in the header, on the home page and as a star on its page.
(function () {
  var KEY = 'wis_club', club = null;
  try { club = localStorage.getItem(KEY); } catch (e) {}
  var data = null;
  function save(k) { try { k ? localStorage.setItem(KEY, k) : localStorage.removeItem(KEY); } catch (e) {} club = k; render(); }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function render() {
    document.querySelectorAll('.mystar').forEach(function (b) {
      var on = b.dataset.club === club;
      b.classList.toggle('on', on); b.textContent = on ? '★ Мій клуб' : '☆ Зробити моїм клубом';
    });
    var chip = document.getElementById('myclub-chip'), box = document.getElementById('myclub-box');
    document.querySelectorAll('tr.mine').forEach(function (r) { r.classList.remove('mine'); });
    if (club) document.querySelectorAll('.tbl a[href="/team/' + club + '/"], .tbl a[href="/klub/' + club + '/"]').forEach(function (a) { var tr = a.closest('tr'); if (tr) tr.classList.add('mine'); });
    if (!club) { if (chip) chip.hidden = true; if (box) { box.querySelector('.mc-empty').hidden = false; box.querySelector('.mc-full').hidden = true; } return; }
    function fill() {
      var c = data && data[club];
      if (!c) return;
      var url = c.url || '/team/' + club + '/';
      if (chip) { chip.hidden = false; chip.href = url; chip.innerHTML = (c.crest ? '<img src="' + c.crest + '" alt="" width="20" height="20">' : '') + '<span>' + esc(c.name) + '</span>'; }
      if (box) {
        box.querySelector('.mc-empty').hidden = true;
        var f = box.querySelector('.mc-full'); f.hidden = false;
        f.style.setProperty('--club', c.color);
        var draw = function (place, pts, gap, nx) {
          var lgw = (c.lgloc || c.lg) ? ' в ' + esc(c.lgloc || c.lg) : '';
          var line = place ? place + '-е місце' + lgw + ' · ' + pts + ' ' + wisPl(pts, 'очко', 'очки', 'очок') + ' · ' + (place > 1 ? '−' + gap + ' від лідера' : 'лідер') : '';
          var nxt = '';
          if (nx && nx.d) {
            var dd = wisDays(nx.d);
            nxt = '<div class="mc-next">Наступний матч: <b>' + esc(nx.h) + ' — ' + esc(nx.a) + '</b><br><em>' + esc(wisWhen(nx.d, nx.t)) + ' · ' + (dd === 0 ? 'сьогодні' : dd === 1 ? 'завтра' : 'через ' + dd + ' ' + wisPl(dd, 'день', 'дні', 'днів')) + '</em>' + (dd > 20 ? ' (зимова пауза)' : '') + '</div>';
          } else if (c.next) nxt = '<div class="mc-next">Наступний матч: ' + esc(c.next) + '</div>';
          f.innerHTML = '<div class="hm-k">Мій клуб <button type="button" class="mc-change">змінити</button></div>' +
            '<a class="mc-club" href="' + url + '">' + (c.crest ? '<img src="' + c.crest + '" alt="" width="44" height="44">' : '') + '<span><b>' + esc(c.name) + '</b><span>' + line + '</span></span></a>' + nxt;
          f.querySelector('.mc-change').onclick = function () { save(null); };
        };
        draw(c.place, c.pts, c.gap, null);
        if (c.code) wisTJ().then(function (j) {
          var L = j && j.lg && j.lg[c.code]; if (!L) return;
          var order = wisStand(L), i = order.findIndex(function (r) { return r.t === club; });
          var today = wisToday(), done = {};
          L.ms.forEach(function (m) { done[m[0] + '|' + m[1] + '|' + m[2]] = 1; });
          var fx = (L.fx || []).filter(function (x) { return x[0] >= today && !done[x[0] + '|' + x[2] + '|' + x[3]] && (x[2] === club || x[3] === club); })[0];
          var nm = L.nm || {};
          draw(i >= 0 ? i + 1 : c.place, i >= 0 ? order[i].pts : c.pts, i >= 0 ? order[0].pts - order[i].pts : c.gap,
               fx ? { d: fx[0], t: fx[1], h: nm[fx[2]] || fx[2], a: nm[fx[3]] || fx[3] } : null);
        });
      }
    }
    if (data) fill();
    else fetch('/assets/now.json').then(function (r) { return r.json(); }).then(function (d) { data = d; fill(); }).catch(function () {});
  }
  document.addEventListener('click', function (ev) {
    var o = ev.target.closest('.mc-open');
    if (o) { var pk = o.parentElement.querySelector('.picks'); if (pk) { pk.hidden = !pk.hidden; o.textContent = pk.hidden ? 'Обрати клуб' : 'Згорнути'; } return; }
    var b = ev.target.closest('.mystar, .pick');
    if (!b) return;
    save(b.classList.contains('mystar') && b.dataset.club === club ? null : b.dataset.club);
  });
  render();
})();


/* Live scores: rows and match heroes with data-live="date|home|away|HH:MM" ask /api/live (upl.ua via our function, cached 45 s)
   only while a match can be on (5 min before kick-off … 3 h after), once a minute. */
window.wisLive = function () {
  const els = Array.from(document.querySelectorAll('[data-live]'));
  if (!els.length) return;
  const kyiv = () => new Date(new Date().toLocaleString('en-US', { timeZone: 'Europe/Kyiv' }));
  const parts = (el) => el.dataset.live.split('|');
  const ko = (el) => { const [d, , , tm] = parts(el); return new Date(d + 'T' + tm + ':00'); };
  const mins = (el) => (kyiv() - ko(el)) / 60000;
  const active = () => els.filter((el) => { const m = mins(el); return m >= -5 && m <= 180; });
  let cfg = null;
  function render(el, sc, done) {
    const [g1, g2] = sc.split(':');
    const badge = done ? 'Кін.' : '<b class="live-b">LIVE</b>';
    if (el.classList.contains('mrow')) {
      el.querySelector('.mr-l').innerHTML = badge;
      let r = el.querySelector('.mr-s');
      if (!r) { r = document.createElement('span'); r.className = 'mr-s'; (el.querySelector('.mr-tag') || el.appendChild(document.createElement('span'))).replaceWith(r); }
      r.innerHTML = '<b>' + g1 + '</b><b>' + g2 + '</b>';
      el.classList.toggle('is-live', !done);
      // a match is on: show the pane it sits in (home «Найближчі»), once
      const pane = el.closest('[data-mpane]');
      if (!done && pane && pane.hidden && !window.__liveShown) {
        window.__liveShown = true;
        const b = document.querySelector('[data-mt="' + pane.dataset.mpane + '"]');
        if (b) b.click();
      }
    } else {
      el.innerHTML = '<div class="mx-score">' + g1 + '<i>:</i>' + g2 + '</div><div class="mx-st">' + (done ? 'Матч завершено · дані оновлюються' : '<b class="live-b">LIVE</b> рахунок з upl.ua') + '</div>';
    }
  }
  async function tick() {
    if (document.hidden) { setTimeout(tick, 60000); return; }      // background tab: no requests, check again later
    const act = active();
    if (!act.length) { if (els.some((el) => mins(el) < -5)) setTimeout(tick, 120000); return; }
    try {
      if (!cfg) cfg = await (await fetch('/assets/live.json')).json();
      const j = await (await fetch('/api/live/?id=' + (cfg.id || ''))).json();
      const map = {};
      (j.matches || []).forEach((m) => { const h = cfg.names[m.home], a = cfg.names[m.away]; if (h && a) map[m.date + '|' + h + '|' + a] = m.res; });
      act.forEach((el) => {
        const [d, h, a] = parts(el);
        const res = (map[d + '|' + h + '|' + a] || '').replace(/\s/g, '');
        if (/^\d+:\d+$/.test(res) && mins(el) >= 0) render(el, res, mins(el) > 115);
      });
    } catch (e) { /* no live data — the page simply stays as it was */ }
    setTimeout(tick, 60000);
  }
  tick();
};
window.wisLive();


/* Home «day of football»: filters (Усі · LIVE · Завершені · Розклад) and the date picker (/assets/days.json, today ± 7 days). */
(function () {
  const box = document.getElementById('fs-day');
  if (!box) return;
  const sel = document.getElementById('fs-d');
  const none = document.querySelector('.fs-none');
  let filt = 'all', days = null;
  function apply() {
    let shown = 0;
    box.querySelectorAll('.fs-grp').forEach((g) => {
      let n = 0;
      g.querySelectorAll('.mrow').forEach((r) => {
        const st = r.classList.contains('is-live') ? 'live' : r.dataset.st;
        const ok = filt === 'all' || st === filt;
        r.hidden = !ok;
        if (ok) n++;
      });
      g.hidden = !n;
      shown += n;
    });
    none.hidden = shown > 0;
  }
  document.querySelectorAll('[data-f]').forEach((b) => b.addEventListener('click', () => {
    filt = b.dataset.f;
    document.querySelectorAll('[data-f]').forEach((x) => x.classList.toggle('on', x === b));
    apply();
  }));
  async function go(d) {
    if (!days) days = await (await fetch('/assets/days.json')).json();
    box.innerHTML = days[d] || '';
    box.dataset.date = d;
    sel.value = d;
    apply();
    if (window.wisLive) window.wisLive();
    if (window.wisFd) window.wisFd();
    if (window.wisRecent) window.wisRecent();
  }
  sel.addEventListener('change', () => go(sel.value));
  document.querySelectorAll('[data-step]').forEach((b) => b.addEventListener('click', () => {
    const i = sel.selectedIndex + Number(b.dataset.step);
    if (i >= 0 && i < sel.options.length) go(sel.options[i].value);
  }));
  // live rows change status while the page is open: re-filter every minute
  setInterval(apply, 60000);
  apply();
  // the page was built earlier (the bot runs at night): if the visitor's Kyiv date is another day, relabel the picker and show that day
  const kyivDay = (off) => new Date(Date.now() + off * 864e5).toLocaleDateString('en-CA', { timeZone: 'Europe/Kyiv' });
  const today = kyivDay(0);
  if (sel.value !== today && Array.from(sel.options).some((o) => o.value === today)) {
    const names = { [kyivDay(-1)]: 'Вчора', [today]: 'Сьогодні', [kyivDay(1)]: 'Завтра' };
    Array.from(sel.options).forEach((o) => {
      if (names[o.value]) o.textContent = names[o.value];
      else if (/Вчора|Сьогодні|Завтра/.test(o.textContent)) {
        const d = new Date(o.value + 'T12:00:00');
        o.textContent = ['Нд', 'Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб'][d.getDay()] + ' ' + o.value.slice(8) + '/' + o.value.slice(5, 7);
      }
    });
    go(today);
  }
})();


/* Big European leagues: near-live and fresh scores from football-data.org via /api/fd (CDN-cached 60 s).
   Rows carry data-fd="date|home|away|HH:MM"; polled once a minute only while a match can be on, once for older rows. */
window.wisFd = function () {
  const els = Array.from(document.querySelectorAll('[data-fd]'));
  if (!els.length) return;
  const kyiv = () => new Date(new Date().toLocaleString('en-US', { timeZone: 'Europe/Kyiv' }));
  const ko = (el) => { const p = el.dataset.fd.split('|'); return new Date(p[0] + 'T' + (p[3] || '12:00') + ':00'); };
  const mins = (el) => (kyiv() - ko(el)) / 60000;
  let cfg = null;
  async function tick(first) {
    if (document.hidden && !first) { setTimeout(() => tick(false), 60000); return; }
    const want = els.filter((el) => { const m = mins(el); return (m >= -5 && m <= 180) || (first && m > 180); });
    if (!want.length) { if (els.some((el) => mins(el) < -5)) setTimeout(() => tick(false), 120000); return; }
    try {
      if (!cfg) cfg = await (await fetch('/assets/live.json')).json();
      const j = await (await fetch('/api/fd/')).json();
      const map = {};
      const norm = (x) => (x || '').toLowerCase().replace(/&/g, ' and ').replace(/\b(a?fc|cf)\b|[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();
      const id = (names) => { for (const n of names || []) { const k = norm(n); if (cfg.fd[k]) return cfg.fd[k]; } return null; };
      (j.matches || []).forEach((m) => { const h = id(m.home), a = id(m.away); if (h && a) map[h + '|' + a] = m; });
      want.forEach((el) => {
        const [, h, a] = el.dataset.fd.split('|');
        const m = map[h + '|' + a];
        if (!m || m.gh === null || m.gh === undefined) return;
        const live = m.status === 'IN_PLAY' || m.status === 'PAUSED';
        const done = m.status === 'FINISHED';
        if (!live && !done) return;
        el.querySelector('.mr-l').innerHTML = live ? '<b class="live-b">LIVE</b>' : 'Кін.';
        const r = el.querySelector('.mr-s');
        if (r) { r.classList.remove('mr-empty'); r.innerHTML = '<b>' + m.gh + '</b><b>' + m.ga + '</b>'; }
        const t = el.querySelectorAll('.mr-team');
        if (done && t.length === 2) { t[0].classList.toggle('w', m.gh > m.ga); t[1].classList.toggle('w', m.ga > m.gh); }
        el.classList.toggle('is-live', live);
        el.dataset.st = live ? 'live' : 'fin';
        const i = el.querySelector('.mr-i');
        if (i) i.textContent = i.textContent.replace(/^рахунок оновлюється( · )?/, '');
      });
    } catch (e) { /* no data — rows stay as they were */ }
    if (els.some((el) => { const m = mins(el); return m >= -5 && m <= 180; })) setTimeout(() => tick(false), 60000);
  }
  tick(true);
};
window.wisFd();


/* Final scores between the weekly deploys: the data bot commits data/recent.json twice a day (all our leagues, last 12 days);
   rows of matches that should be over but still show «–» get their score from it. One small request per page view, no Vercel cost. */
window.wisRecent = function () {
  const els = Array.from(document.querySelectorAll('[data-live],[data-fd]'));
  if (!els.length) return;
  const kyiv = new Date(new Date().toLocaleString('en-US', { timeZone: 'Europe/Kyiv' }));
  const key = (el) => (el.dataset.live || el.dataset.fd).split('|');
  const over = (el) => { const [d, , , tm] = key(el); const ko = new Date(d + 'T' + (/^\d\d:\d\d$/.test(tm || '') ? tm : '23:00') + ':00'); return kyiv - ko > 115 * 60000; };
  const empty = (el) => el.classList.contains('mrow') ? !!el.querySelector('.mr-s.mr-empty, .mr-tag') || !el.querySelector('.mr-s') : !!el.querySelector('.mx-score.vs');
  const want = els.filter((el) => over(el) && empty(el));
  if (!want.length) return;
  const bust = Math.floor(Date.now() / 6e5);   // the file changes a few times a day: the browser keeps it 10 minutes
  fetch('https://raw.githubusercontent.com/AlekDu11/whatifsport/main/data/recent.json?v=' + bust).then((r) => r.json()).then((j) => {
    const map = {};
    (j.m || []).forEach((m) => { map[m[0] + '|' + m[1] + '|' + m[2]] = m; });
    want.forEach((el) => {
      const [d, h, a] = key(el);
      const m = map[d + '|' + h + '|' + a];
      if (!m || m[3] === null || m[3] === undefined) return;
      const gh = m[3], ga = m[4];
      if (el.classList.contains('mrow')) {
        el.querySelector('.mr-l').innerHTML = 'Кін.';
        let r = el.querySelector('.mr-s');
        if (!r) { r = document.createElement('span'); (el.querySelector('.mr-tag') || el.appendChild(document.createElement('span'))).replaceWith(r); }
        r.className = 'mr-s';
        r.innerHTML = '<b>' + gh + '</b><b>' + ga + '</b>';
        const t = el.querySelectorAll('.mr-team');
        if (t.length === 2) { t[0].classList.toggle('w', gh > ga); t[1].classList.toggle('w', ga > gh); }
        el.dataset.st = 'fin';
        const i = el.querySelector('.mr-i');
        if (i) i.textContent = i.textContent.replace(/^рахунок оновлюється( · )?/, '');
      } else {
        el.innerHTML = '<div class="mx-score">' + gh + '<i>:</i>' + ga + '</div><div class="mx-st">Кінець матчу · повна статистика з’явиться з оновленням сайту</div>';
      }
    });
    // UPL «Матчі УПЛ» box: a finished row leaves «Найближчі» and goes to the top of «Результати»
    const nextP = document.querySelector('[data-mpane="next"]'), lastP = document.querySelector('[data-mpane="last"]');
    if (nextP && lastP) {
      Array.from(nextP.querySelectorAll('.mrow[data-st="fin"]')).forEach((r) => {
        let dh = r.previousElementSibling;
        while (dh && !dh.classList.contains('mday')) dh = dh.previousElementSibling;
        const anchor = lastP.querySelector('.lg-h');
        const first = anchor ? anchor.nextElementSibling : lastP.firstElementChild;
        if (dh && !(first && first.classList.contains('mday') && first.textContent === dh.textContent)) {
          lastP.insertBefore(dh.cloneNode(true), first);
        }
        const at = anchor ? anchor.nextElementSibling : lastP.firstElementChild;
        lastP.insertBefore(r, at && at.classList.contains('mday') ? at.nextSibling : at);
      });
      nextP.querySelectorAll('.mday').forEach((d) => { const n = d.nextElementSibling; if (!n || !n.classList.contains('mrow')) d.remove(); });
    }
  }).catch(() => { /* no file — rows stay as they were */ });
};
window.wisRecent();

/* UPL club page «Наступні матчі»: a fixture with a final score in data/recent.json is hidden (the score is in the results above). */
(function () {
  const fx = Array.from(document.querySelectorAll('[data-fx]'));
  if (!fx.length) return;
  fetch('https://raw.githubusercontent.com/AlekDu11/whatifsport/main/data/recent.json?v=' + Math.floor(Date.now() / 6e5)).then((r) => r.json()).then((j) => {
    const done = new Set((j.m || []).filter((m) => m[3] !== null && m[3] !== undefined).map((m) => m[0] + '|' + m[1] + '|' + m[2]));
    fx.forEach((el) => { if (done.has(el.dataset.fx)) el.hidden = true; });
  }).catch(() => {});
})();


/* Tables between the weekly deploys: every current-season table carries data-tbl="league|all|home|away" and data-cols. The bot
   commits data/tables.json (all current-season results) twice a day; when it has more results than this page was built with,
   the browser recounts the table, updates the numbers and form, and re-orders the rows. Google still reads the static table. */
window.wisTables = function () {
  const tbls = Array.from(document.querySelectorAll('table[data-tbl]'));
  const heroes = Array.from(document.querySelectorAll('[data-hero]'));
  if (!tbls.length && !heroes.length) return;
  const bust = Math.floor(Date.now() / 6e5);
  fetch('https://raw.githubusercontent.com/AlekDu11/whatifsport/main/data/tables.json?v=' + bust).then((r) => r.json()).then((j) => {
    const MON = ['січня', 'лютого', 'березня', 'квітня', 'травня', 'червня', 'липня', 'серпня', 'вересня', 'жовтня', 'листопада', 'грудня'];
    const day = (d) => +d.slice(8) + ' ' + MON[+d.slice(5, 7) - 1];
    const nameOf = {};
    tbls.forEach((t) => t.querySelectorAll('tr[data-t]').forEach((tr) => { const a = tr.querySelector('td:nth-child(2) a'); if (a) nameOf[tr.dataset.t] = a.textContent.trim(); }));
    const cache = {};
    function count(code, side) {
      const k = code + '|' + side;
      if (cache[k]) return cache[k];
      const L = j.lg && j.lg[code];
      if (!L) return null;
      const rows = {};
      const row = (t) => rows[t] || (rows[t] = { t: t, p: 0, w: 0, d: 0, l: 0, gf: 0, ga: 0, pts: 0, form: [] });
      L.ms.forEach((m) => {
        [[m[1], m[3], m[4], true], [m[2], m[4], m[3], false]].forEach(([t, f, g, home]) => {
          if ((side === 'home' && !home) || (side === 'away' && home)) return;
          const r = row(t);
          r.p++; r.gf += f; r.ga += g;
          if (f > g) { r.w++; r.pts += 3; } else if (f === g) { r.d++; r.pts++; } else r.l++;
          r.form.push([f > g ? 'W' : f === g ? 'D' : 'L', day(m[0]) + ': ' + (nameOf[m[1]] || '') + ' ' + m[3] + ':' + m[4] + ' ' + (nameOf[m[2]] || ''), f + ':' + g]);
        });
      });
      let order = Object.values(rows).sort((a, b) => b.pts - a.pts || (b.gf - b.ga) - (a.gf - a.ga) || b.gf - a.gf);
      // UPL: upl.ua's official table when it covers the same games (it applies deductions and head-to-head tie-breaks)
      if (side === 'all' && L.official && L.official.reduce((s, r) => s + r[1], 0) === order.reduce((s, r) => s + r.p, 0)) {
        order = L.official.map((r) => Object.assign(rows[r[0]] || { form: [] }, { t: r[0], p: r[1], w: r[2], d: r[3], l: r[4], gf: r[5], ga: r[6], pts: r[7] }));
      }
      return (cache[k] = { order: order, last: L.ms.length ? L.ms[L.ms.length - 1][0] + '#' + L.ms.length : '' });
    }
    tbls.forEach((tb) => {
      const [code, side] = tb.dataset.tbl.split('|');
      const c = count(code, side);
      if (!c || !c.order.length || c.last === tb.dataset.built) return;
      const cols = tb.dataset.cols.split(',');
      const pos = {};
      c.order.forEach((r, i) => { pos[r.t] = [i + 1, r]; });
      const body = tb.tBodies[0];
      const trs = Array.from(body.querySelectorAll('tr[data-t]'));
      const zones = trs.map((tr) => (tr.className.match(/\b(z\S+)\b/g) || []).join(' '));
      trs.forEach((tr) => {
        const x = pos[tr.dataset.t];
        if (!x) return;
        const [i, r] = x;
        const td = tr.children;
        cols.forEach((k, ci) => {
          const cell = td[ci];
          if (!cell) return;
          const gd = r.gf - r.ga;
          const v = { pos: i, p: r.p, w: r.w, d: r.d, l: r.l, gfga: r.gf + ':' + r.ga, gd: gd > 0 ? '+' + gd : String(gd), pts: r.pts }[k];
          if (v !== undefined) cell.textContent = v;
          else if (k === 'form5f') cell.innerHTML = '<span class="form">' + r.form.slice(-5).map((f) => '<span class="' + f[0] + '" title="' + f[1] + '">' + f[2] + '</span>').join('') + '</span>';
          else if (k === 'form5q') cell.innerHTML = '<span class="fsq">' + r.form.slice(-5).map((f) => '<i class="' + f[0] + '" title="' + f[1] + '">' + ({ W: 'В', D: 'Н', L: 'П' })[f[0]] + '</i>').join('') + '</span>';
        });
        tr.dataset.pos = i;
      });
      // a full table: rows follow the new order; zone colours belong to the place, not to the club
      if (trs.length === c.order.length) {
        trs.slice().sort((a, b) => a.dataset.pos - b.dataset.pos).forEach((tr, i) => {
          tr.className = tr.className.replace(/\bz\S+\b/g, '').trim() + (zones[i] ? ' ' + zones[i] : '');
          body.appendChild(tr);
        });
      }
      tb.dataset.fresh = j.updated || '';
    });
    // club hero line «2-е місце в Ла Лізі 2026/27 · 40 очок · на 8 очок позаду лідера»
    const pl = (n, a, b, c) => { const x = n % 10, y = n % 100; return x === 1 && y !== 11 ? a : x >= 2 && x <= 4 && (y < 12 || y > 14) ? b : c; };
    heroes.forEach((el) => {
      const [code, t, where] = el.dataset.hero.split('|');
      const c = count(code, 'all');
      if (!c || c.last === el.dataset.built) return;
      const i = c.order.findIndex((r) => r.t === t);
      if (i < 0) return;
      const P = c.order[i].pts, top = c.order[0].pts, sec = c.order[1] ? c.order[1].pts : P;
      const o = (n) => n + ' ' + pl(n, 'очко', 'очки', 'очок');
      const tail = i ? 'на ' + o(top - P) + ' позаду лідера' : P > sec ? 'відрив ' + o(P - sec) : 'лідер за додатковими показниками';
      el.textContent = (i + 1) + '-е місце в ' + where + ' · ' + o(P) + ' · ' + tail;
    });
  }).catch(() => { /* no file — the static table stays */ });
};
window.wisTables();


/* Fixture and result lists of foreign leagues between the weekly deploys: table[data-lgl="code|fx|res|team|n"] and the club's
   «Наступний матч» card [data-lgnext]. data/tables.json (bot, twice a day) carries each league's current-season results (ms),
   its coming fixtures (fx) and club names (nm). Played matches leave «Найближчі матчі», new scores join «Останні результати».
   Rows the page was built with are kept (they link to match pages); new rows link to the clubs. */
window.wisLists = function () {
  const lists = Array.from(document.querySelectorAll('table[data-lgl]'));
  const cards = Array.from(document.querySelectorAll('[data-lgnext]'));
  if (!lists.length && !cards.length) return;
  const bust = Math.floor(Date.now() / 6e5);
  fetch('https://raw.githubusercontent.com/AlekDu11/whatifsport/main/data/tables.json?v=' + bust).then((r) => r.json()).then((j) => {
    const MON = ['січня', 'лютого', 'березня', 'квітня', 'травня', 'червня', 'липня', 'серпня', 'вересня', 'жовтня', 'листопада', 'грудня'];
    const day = (d) => +d.slice(8) + ' ' + MON[+d.slice(5, 7) - 1] + ' ' + d.slice(0, 4);
    const today = new Date().toLocaleString('sv-SE', { timeZone: 'Europe/Kyiv' }).slice(0, 10);
    const esc = (x) => String(x).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
    const link = (L, t) => L === j.lg.upl ? '<a class="lgl" href="/team/' + t + '/">' + esc((L.nm || {})[t] || t) + '</a>'
      : '<a class="lgl" href="/klub/' + t + '/"><img class="kitb" src="/crests/s/' + t + '.png" width="18" height="18" alt="" loading="lazy">' + esc((L.nm || {})[t] || t) + '</a>';
    const played = (L) => { const p = {}; L.ms.forEach((m) => { p[m[0] + '|' + m[1] + '|' + m[2]] = m; p[m[1] + '|' + m[2]] = (p[m[1] + '|' + m[2]] || 0) + 1; }); return p; };
    // a fixture is gone once that pairing has a result on or after its date (dates of postponed games move)
    const open = (L, P) => (L.fx || []).filter((f) => f[0] >= today && !P[f[0] + '|' + f[2] + '|' + f[3]] && !L.ms.some((m) => m[1] === f[2] && m[2] === f[3] && m[0] >= f[0]));
    lists.forEach((tb) => {
      const [code, kind, team, n] = tb.dataset.lgl.split('|');
      const L = j.lg && j.lg[code];
      if (!L || !L.ms) return;
      const P = played(L);
      const old = {};
      tb.querySelectorAll('tr[data-k]').forEach((tr) => { old[tr.dataset.k] = tr; });
      let rows;
      if (kind === 'res') {
        rows = L.ms.filter((m) => !team || m[1] === team || m[2] === team).slice(-(+n || 10)).reverse().map((m) => {
          const k = m[0] + '|' + m[1] + '|' + m[2];
          if (old[k]) return old[k].outerHTML;
          let cls = '';
          if (team) { const f = m[1] === team ? m[3] : m[4], g = m[1] === team ? m[4] : m[3]; cls = ' class="' + (f > g ? 'rW' : f < g ? 'rL' : 'rD') + '"'; }
          return '<tr' + cls + ' data-k="' + k + '"><td class="note nowrap">' + day(m[0]) + '</td><td class="r">' + link(L, m[1]) + '</td><td class="n score">' + m[3] + ':' + m[4] + '</td><td>' + link(L, m[2]) + '</td></tr>';
        });
      } else {
        let fx = open(L, P).filter((f) => !team || f[2] === team || f[3] === team);
        if (team) fx = fx.slice(1);           // the first one is in the «Наступний матч» card
        rows = fx.slice(0, +n || 10).map((f) => {
          const k = f[0] + '|' + f[2] + '|' + f[3];
          if (old[k]) return old[k].outerHTML;
          return '<tr data-k="' + k + '"><td class="note nowrap">' + day(f[0]) + (f[1] ? ' · ' + esc(f[1]) : '') + '</td><td class="r">' + link(L, f[2]) + '</td><td class="n note">—</td><td>' + link(L, f[3]) + '</td></tr>';
        });
      }
      const html = rows.join('');
      if (html && html !== Array.from(tb.querySelectorAll('tr[data-k]')).map((tr) => tr.outerHTML).join('')) { tb.innerHTML = html; tb.dataset.fresh = j.updated || ''; }
      if (!html && kind === 'fx') { const c = tb.closest('.card'); if (c) c.hidden = true; }
    });
    cards.forEach((el) => {
      const [code, t, d, h, a] = el.dataset.lgnext.split('|');
      const L = j.lg && j.lg[code];
      if (!L || !L.ms) return;
      if (!L.ms.some((m) => m[1] === h && m[2] === a && m[0] >= d)) return;     // still to be played: the built card stays
      const last = L.ms.filter((m) => m[1] === t || m[2] === t).slice(-1)[0];
      const nx = open(L, played(L)).filter((f) => f[2] === t || f[3] === t)[0];
      const b = (x) => '<div>' + (code === 'upl' ? '<img class="crest" src="/logos/' + x + '.png" width="26" height="26" alt="">' : '<img class="kitb" src="/crests/s/' + x + '.png" width="26" height="26" alt="">') + '<b>' + esc((L.nm || {})[x] || x) + '</b></div>';
      el.innerHTML = (nx ? '<div class="k-acc">Наступний матч</div><div class="nm2">' + b(nx[2]) + b(nx[3]) + '</div><div class="note">' + day(nx[0]) + (nx[1] ? ' · ' + esc(nx[1]) : '') + ' · ' + (nx[2] === t ? 'вдома' : 'у гостях') + '</div>' : '<div class="k-acc">Наступний матч</div><p class="note">Дата наступного матчу ще не відома.</p>')
        + (last ? '<p class="note">Останній матч: ' + day(last[0]) + ', ' + link(L, last[1]) + ' <b>' + last[3] + ':' + last[4] + '</b> ' + link(L, last[2]) + '</p>' : '');
      el.dataset.fresh = j.updated || '';
    });
  }).catch(() => { /* no file — the built lists stay */ });
};
window.wisLists();


/* Scoped sub-tabs: inside a [data-sg] box, buttons [data-st] show the pane [data-sp] with the same key (nested boxes allowed). */
document.addEventListener('click', function (ev) {
  const b = ev.target.closest('[data-st]');
  if (!b) return;
  const box = b.closest('[data-sg]');
  if (!box) return;
  const own = (el) => el.closest('[data-sg]') === box;
  box.querySelectorAll('[data-st]').forEach((x) => { if (own(x)) x.classList.toggle('on', x === b); });
  box.querySelectorAll('[data-sp]').forEach((p) => { if (own(p)) p.hidden = p.dataset.sp !== b.dataset.st; });
});


/* «Нові матеріали» on /blog/ pages: stories written after the last deploy (the bot keeps them in live/ on GitHub,
   scripts/live_publish.py; their pages are served by api/post.mjs). One small request, only on the news pages. */
(function () {
  const box = document.getElementById('live-new');
  if (!box) return;
  const SEC = { novyny: 'Новини матчів', analityka: 'Аналітика', fakty: 'Цікаві факти' };
  const esc = (x) => String(x).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  fetch('https://raw.githubusercontent.com/AlekDu11/whatifsport/main/live/index.json?v=' + Math.floor(Date.now() / 6e5)).then((r) => r.json()).then((j) => {
    const have = new Set(Array.from(document.querySelectorAll('a.post-card')).map((a) => a.getAttribute('href')));
    const rows = (j.stories || []).filter((x) => (!box.dataset.sec || x.section === box.dataset.sec) && !have.has('/blog/' + x.slug + '/')).slice(0, 12);
    if (!rows.length) return;
    box.innerHTML = '<section class="blog-sec"><div class="sec-head"><h2 class="h">Нові матеріали</h2></div><div class="posts">' + rows.map((x) =>
      '<a class="card post-card" href="/blog/' + esc(x.slug) + '/"><img src="/covers/' + esc(x.slug) + '.jpg" alt="" loading="lazy" width="1200" height="630">' +
      '<div class="pc-b"><div class="note"><span class="sec sec-' + esc(x.section) + '">' + esc(SEC[x.section] || '') + '</span> · ' + esc(x.date_uk) + '</div><b>' + esc(x.title) + '</b></div></a>').join('') + '</div></section>';
    box.hidden = false;
  }).catch(() => { /* nothing new */ });
})();


/* «Копіювати» buttons: [data-copy="#id"] copies that element's text (the /ai/ page's connector URL). */
document.addEventListener('click', function (ev) {
  const b = ev.target.closest && ev.target.closest('[data-copy]');
  if (!b) return;
  const el = document.querySelector(b.dataset.copy);
  if (!el || !navigator.clipboard) return;
  navigator.clipboard.writeText(el.textContent.trim()).then(function () { const t = b.textContent; b.textContent = 'Скопійовано'; setTimeout(function () { b.textContent = t; }, 1500); });
});


/* A club with no crest file yet (rows drawn by the browser from tables.json): fall back to our kit-colour shield. */
document.addEventListener('error', function (ev) {
  const im = ev.target;
  if (!im || im.tagName !== 'IMG' || !/\/crests\/(s\/)?([a-z0-9-]+)\.png/.test(im.src) || im.dataset.fb) return;
  im.dataset.fb = '1';
  im.src = '/kits/s/' + RegExp.$2 + '.svg';
}, true);


/* Home «Матчі» (Сьогодні · Результати · Завтра): redrawn from data/tables.json so it is fresh between deploys. */
(function () {
  var box = document.getElementById('home-matches');
  if (!box) return;
  box.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-hm]'); if (!b) return;
    box.querySelectorAll('[data-hm]').forEach(function (x) { x.classList.toggle('on', x === b); });
    box.querySelectorAll('[data-hmp]').forEach(function (p) { p.hidden = p.dataset.hmp !== b.dataset.hm; });
  });
  var LGS = [['upl', 'ua', 'Україна · УПЛ'], ['eng', 'gb-eng', 'Англія · Прем’єр-ліга'], ['esp', 'es', 'Іспанія · Ла Ліга'], ['ita', 'it', 'Італія · Серія A'], ['ger', 'de', 'Німеччина · Бундесліга'], ['fra', 'fr', 'Франція · Ліга 1']];
  var esc = function (x) { return String(x).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var MON = ['січня', 'лютого', 'березня', 'квітня', 'травня', 'червня', 'липня', 'серпня', 'вересня', 'жовтня', 'листопада', 'грудня'];
  wisTJ().then(function (j) {
    if (!j || !j.lg) return;
    var today = wisToday(), tom = new Date(Date.parse(today + 'T12:00:00Z') + 864e5).toISOString().slice(0, 10);
    var P = { today: '', res: '', tom: '' }, nextDay = null, stale = false;
    LGS.forEach(function (g) {
      var L = j.lg[g[0]]; if (!L || !L.ms || !L.nm) { stale = true; return; }
      var nm = L.nm || {}, up = g[0] === 'upl';
      var club = function (t) { return '<a href="' + (up ? '/team/' : '/klub/') + t + '/"><img src="' + (up ? '/logos/' + t + '.png' : '/crests/s/' + t + '.png') + '" alt="" width="16" height="16" loading="lazy">' + esc(nm[t] || t) + '</a>'; };
      var row = function (lab, h, a, sc) { return '<div class="hm-row"><span class="hm-l">' + esc(lab) + '</span><span class="hm-m">' + club(h) + club(a) + '</span>' + (sc ? '<span class="hm-s">' + sc[0] + '<br>' + sc[1] + '</span>' : '<span class="hm-s hm-t">—</span>') + '</div>'; };
      var head = '<div class="hm-lg"><i class="fl f12 fl-' + g[1] + '"></i>' + esc(g[2]) + '</div>';
      var done = {}; L.ms.forEach(function (m) { done[m[0] + '|' + m[1] + '|' + m[2]] = 1; });
      var fx = (L.fx || []).filter(function (f) { return f[0] >= today && !done[f[0] + '|' + f[2] + '|' + f[3]]; });
      var t = fx.filter(function (f) { return f[0] === today; }).map(function (f) { return row(f[1] || '—', f[2], f[3]); })
        .concat(L.ms.filter(function (m) { return m[0] === today; }).map(function (m) { return row('Кін.', m[1], m[2], [m[3], m[4]]); }));
      if (t.length) P.today += head + t.join('');
      var r = L.ms.filter(function (m) { return m[0] < today && m[0] >= new Date(Date.parse(today + 'T12:00:00Z') - 4 * 864e5).toISOString().slice(0, 10); }).slice(-3).reverse();
      if (r.length) P.res += head + r.map(function (m) { return row(m[0].slice(8) + '.' + m[0].slice(5, 7), m[1], m[2], [m[3], m[4]]); }).join('');
      var w = fx.filter(function (f) { return f[0] === tom; });
      if (w.length) P.tom += head + w.map(function (f) { return row(f[1] || '—', f[2], f[3]); }).join('');
      var nd = fx.filter(function (f) { return f[0] > tom; })[0];
      if (nd && (!nextDay || nd[0] < nextDay)) nextDay = nd[0];
    });
    if (stale) return;                 // the bot's data is still in the old format: keep the built block
    var EMPTY = { today: 'Сьогодні матчів у наших лігах немає.', res: 'Результатів за останні дні немає.',
      tom: 'Завтра матчів у наших лігах немає.' + (nextDay ? ' Найближчі: ' + wisWhen(nextDay) + '.' : '') };
    var first = P.today ? 'today' : 'res';
    box.querySelectorAll('[data-hm]').forEach(function (x) { x.classList.toggle('on', x.dataset.hm === first); });
    box.querySelectorAll('[data-hmp]').forEach(function (p) { p.hidden = p.dataset.hmp !== first; p.innerHTML = P[p.dataset.hmp] || '<p class="note">' + EMPTY[p.dataset.hmp] + '</p>'; });
    box.dataset.fresh = j.updated || '';
  });
})();

/* «?» next to terms in table headers and sub-tabs: one plain sentence per term (owner 21.12). */
(function () {
  var TIPS = {
    'І': 'Ігри: скільки матчів команда вже зіграла.', 'Ігри': 'Скільки матчів команда вже зіграла.',
    'В': 'Перемоги.', 'Н': 'Нічиї.', 'П': 'Поразки.', 'О': 'Очки: 3 за перемогу, 1 за нічию.',
    'РМ': 'Різниця м’ячів: забиті мінус пропущені.', '±': 'Різниця м’ячів: забиті мінус пропущені.',
    'М’ячі': 'Забиті й пропущені м’ячі, наприклад 28:14.',
    'Б 1,5': 'У скількох матчах команди забили разом 2 голи або більше. Наприклад, 1:1 рахується, 1:0 ні.',
    'Б 2,5': 'У скількох матчах команди забили разом 3 голи або більше. Наприклад, 2:1 або 3:0 рахується, 1:1 ні.',
    'Б 3,5': 'У скількох матчах команди забили разом 4 голи або більше. Наприклад, 3:1 рахується, 2:1 ні.',
    'Обидві забили': 'У скількох матчах забили обидві команди, наприклад 1:1 або 2:1.',
    'Голів за матч': 'Скільки голів у середньому падає в матчах команди, разом з обох боків.',
    'Вели після 1-го тайму': 'У скількох матчах команда вигравала після першого тайму.',
    '…і виграли': 'Скільки з цих матчів команда в підсумку виграла.',
    'Поступались': 'У скількох матчах команда програвала після першого тайму.',
    '…і не програли': 'Скільки з цих матчів команда в підсумку не програла: відігралась або вирвала перемогу.',
    'Очки «за 1-й тайм»': 'Скільки очок мала б команда, якби матчі закінчувались після першого тайму.',
    '±2-й тайм': 'Скільки очок команда виграла (+) або втратила (−) у других таймах порівняно з першими.',
    'Очки за 5': 'Очки за останні 5 матчів, максимум 15.', 'Форма': 'Останні 5 матчів, найсвіжіший праворуч: В перемога, Н нічия, П поразка.',
    'Останні 5 матчів': 'Найсвіжіший праворуч: В перемога, Н нічия, П поразка.',
    'ЖК': 'Жовті картки.', 'ЧК': 'Червоні картки.', 'Ж / Ч': 'Жовті й червоні картки.', 'Хв': 'Хвилини на полі.',
    'HT/FT': 'Перший тайм і фінал: як команда грає, коли веде або програє після перерви.',
    'Більше/Менше': 'Як часто в матчах команди падає багато голів: 2+, 3+, 4+, і чи забивають обидві.',
    'В–Н–П': 'Перемоги, нічиї й поразки.'
  };
  var tip = null;
  function close() { if (tip) { tip.remove(); tip = null; } }
  function add(el, key) {
    if (el.querySelector('.qtip')) return;
    var b = document.createElement('span');      // a span: some terms sit inside sub-tab buttons
    b.className = 'qtip'; b.setAttribute('role', 'button'); b.tabIndex = 0; b.textContent = '?'; b.setAttribute('aria-label', 'Що це: ' + key); b.dataset.k = key;
    el.appendChild(b);
  }
  document.querySelectorAll('th, button[data-st]').forEach(function (el) {
    var k = el.textContent.trim();
    if (TIPS[k] && !/^[ВНПОІ±]$/.test(k)) add(el, k);
  });
  // single-letter columns get the «?» once per table, on the «О» column, with all letters explained
  document.querySelectorAll('table').forEach(function (t) {
    var o = Array.from(t.querySelectorAll('th')).find(function (th) { return th.textContent.trim() === 'О'; });
    if (o) add(o, 'О');
  });
  TIPS['О'] = 'І ігри, В перемоги, Н нічиї, П поразки, О очки (3 за перемогу, 1 за нічию).';
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest('.qtip');
    if (!b) { if (!ev.target.closest('.qtip-box')) close(); return; }
    ev.preventDefault(); ev.stopPropagation();
    if (tip && tip.dataset.k === b.dataset.k) return close();
    close();
    tip = document.createElement('div'); tip.className = 'qtip-box'; tip.dataset.k = b.dataset.k;
    tip.innerHTML = '<b></b> ';
    tip.firstChild.textContent = b.dataset.k + ':';
    tip.appendChild(document.createTextNode(TIPS[b.dataset.k]));
    document.body.appendChild(tip);
    var r = b.getBoundingClientRect();
    tip.style.left = Math.max(8, Math.min(innerWidth - tip.offsetWidth - 8, r.left + scrollX - tip.offsetWidth / 2)) + 'px';
    tip.style.top = (r.bottom + scrollY + 6) + 'px';
  }, true);
  addEventListener('scroll', close, { passive: true });
})();

/* Club pages on phones: the «Огляд» tab shows its three main cards; the rest opens with «Показати більше».
   The tab bar follows the reader once the hero has scrolled away. */
(function () {
  var hero = document.querySelector('.club-hero'), nav = hero && hero.querySelector('.ctabs');
  var pane = document.querySelector('#tab-ohliad');
  if (!hero || !pane) return;
  if (matchMedia('(max-width:900px)').matches) {
    var grid = pane.querySelector('.ov-grid');
    var items = grid ? Array.from(grid.querySelectorAll('.oi')) : [];
    if (items.length > 3) {
      var ord = function (el) { return +(el.style.order || 99); };
      var keep = items.slice().sort(function (a, b) { return ord(a) - ord(b); }).slice(0, 3);
      var hide = items.filter(function (el) { return keep.indexOf(el) < 0; });
      var after = []; for (var n = grid.nextElementSibling; n; n = n.nextElementSibling) after.push(n);
      var names = hide.concat(after).map(function (el) { var k = el.querySelector('.k-acc, h2, h3'); if (!k) return ''; var t = k.textContent.trim(); return t.charAt(0).toLowerCase() + t.slice(1); })   // keep club names capitalised
        .filter(Boolean).slice(0, 3);
      hide.concat(after).forEach(function (el) { el.classList.add('ov-more'); });
      var btn = document.createElement('button'); btn.type = 'button'; btn.className = 'ov-btn';
      btn.textContent = 'Показати більше' + (names.length ? ': ' + names.join(', ') : '') + ' ↓';
      grid.after(btn);
      btn.onclick = function () { pane.querySelectorAll('.ov-more').forEach(function (el) { el.classList.remove('ov-more'); }); btn.remove(); };
    }
  }
  if (!nav || !('IntersectionObserver' in window)) return;
  var bar = document.createElement('div'); bar.className = 'ctabs-fix'; bar.hidden = true;
  var inner = nav.cloneNode(true); bar.appendChild(inner); document.body.appendChild(bar);
  inner.querySelectorAll('[data-tab-link]').forEach(function (a) {
    a.addEventListener('click', function (ev) {
      ev.preventDefault();
      var o = nav.querySelector('[data-tab-link="' + a.dataset.tabLink + '"]'); if (o) o.click();
      inner.querySelectorAll('a').forEach(function (x) { x.classList.toggle('on', x === a); });
      window.scrollTo({ top: hero.getBoundingClientRect().bottom + scrollY - 60, behavior: 'smooth' });
    });
  });
  nav.addEventListener('click', function () { setTimeout(function () { inner.querySelectorAll('a').forEach(function (x) { var o = nav.querySelector('[data-tab-link="' + x.dataset.tabLink + '"]'); x.classList.toggle('on', !!o && o.classList.contains('on')); }); }, 0); });
  new IntersectionObserver(function (es) { bar.hidden = es[0].isIntersecting || es[0].boundingClientRect.top > 0; }).observe(nav);
})();

/* «УПЛ на зимовій паузі» plaque ([data-pause="next round date"]): counts the days and hides itself once the round is near. */
(function () {
  document.querySelectorAll('[data-pause]').forEach(function (el) {
    var d = wisDays(el.dataset.pause);
    if (d <= 0) { el.remove(); return; }
    var c = el.querySelector('.pz-days'); if (c) c.textContent = d === 1 ? 'завтра' : 'через ' + d + ' ' + wisPl(d, 'день', 'дні', 'днів');
  });
})();

/* ☰ drawer (Flashscore-like menu): open/close, Escape, a tap outside the panel */
(function () {
  var b = document.getElementById('burger'), d = document.getElementById('drawer');
  if (!b || !d) return;
  function set(open) {
    d.hidden = !open; b.setAttribute('aria-expanded', open ? 'true' : 'false');
    document.body.classList.toggle('dr-open', open);
  }
  b.addEventListener('click', function () { set(d.hidden); });
  d.addEventListener('click', function (ev) { if (ev.target === d) set(false); });
  document.addEventListener('keydown', function (ev) { if (ev.key === 'Escape' && !d.hidden) set(false); });
})();

/* /matchi/: day switcher and fresh scores. The page ships the build-time window (#md-data); data/tables.json, committed by the
   bot twice a day, replaces results and fixtures so the page stays current between deploys. */
(function () {
  var box = document.getElementById('md-list'), raw = document.getElementById('md-data');
  if (!box || !raw) return;
  var D = JSON.parse(raw.textContent), order = ['upl', 'eng', 'esp', 'ita', 'ger', 'fra'];
  var WD = ['нд', 'пн', 'вт', 'ср', 'чт', 'пт', 'сб'], MON = ['січня', 'лютого', 'березня', 'квітня', 'травня', 'червня', 'липня', 'серпня', 'вересня', 'жовтня', 'листопада', 'грудня'];
  function esc(x) { return String(x).replace(/[&<>"]/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; }); }
  function iso(dt) { return dt.getFullYear() + '-' + ('0' + (dt.getMonth() + 1)).slice(-2) + '-' + ('0' + dt.getDate()).slice(-2); }
  function shift(d, n) { var x = new Date(d + 'T12:00:00'); x.setDate(x.getDate() + n); return iso(x); }
  function human(d) { var x = new Date(d + 'T12:00:00'); return WD[x.getDay()] + ', ' + x.getDate() + ' ' + MON[x.getMonth()]; }
  var pages = {}; D.pg.forEach(function (k) { pages[k] = 1; });
  var today = iso(new Date());
  function side(code, t) {
    var c = D.cr[t] || [t, ''], L = D.lg[code];
    return '<a class="md-t" href="' + L.tu + t + '/">' + (c[1] ? '<img src="' + c[1] + '" width="20" height="20" alt="" loading="lazy">' : '<span class="md-ni"></span>') + '<span>' + esc(c[0]) + '</span></a>';
  }
  function render(d) {
    var out = '';
    order.forEach(function (code) {
      var L = D.lg[code]; if (!L) return;
      var ms = D.ms.filter(function (m) { return m[0] === code && m[1] === d; });
      if (!ms.length) return;
      var rows = ms.map(function (m) {
        var key = m[3] + '-vs-' + m[4] + '-' + m[1], u = pages[key] ? '/match/' + key + '/' : null, fin = m[5] !== null && m[5] !== undefined;
        var sc = fin ? m[5] + ':' + m[6] : '–:–', st = fin ? 'Кінець' : (m[2] || 'час уточнюється');
        return '<div class="md-r' + (fin ? ' fin' : '') + '"><span class="md-s">' + esc(st) + '</span><div class="md-m">' + side(code, m[3]) +
          (u ? '<a href="' + u + '" class="md-sc">' + sc + '</a>' : '<span class="md-sc">' + sc + '</span>') + side(code, m[4]) + '</div>' +
          (u ? '<a class="md-a" href="' + u + '">' + (fin ? 'Звіт і цифри' : 'Анонс') + '</a>' : '') + '</div>';
      }).join('');
      out += '<section class="card md-g"><div class="md-h"><a href="' + L.u + '"><b>' + esc(L.n) + '</b></a><span class="note">' + esc(L.cc) + '</span><span class="md-l"><a href="' + L.t + '">Таблиця</a><a href="' + L.c + '">Календар</a></span></div>' + rows + '</section>';
    });
    if (!out) {
      var nxt = D.ms.filter(function (m) { return m[1] > d; })[0];
      out = '<section class="card"><p>Цього дня матчів у наших лігах немає.' + (nxt ? ' Найближчі матчі: <a href="#" data-md-go="' + nxt[1] + '">' + human(nxt[1]) + '</a>.' : '') + '</p></section>';
    }
    box.innerHTML = out; box.setAttribute('data-day', d);
    var t = document.getElementById('md-title');
    if (t) t.textContent = d === today ? 'Матчі сьогодні' : d === shift(today, -1) ? 'Матчі вчора' : d === shift(today, 1) ? 'Матчі завтра' : 'Матчі: ' + human(d);
    strip(d);
  }
  function strip(sel) {
    var nav = document.getElementById('md-strip'), h = '';
    for (var i = -3; i <= 7; i++) {
      var d = shift(today, i), n = D.ms.filter(function (m) { return m[1] === d; }).length;
      var lab = i === -1 ? 'Вчора' : i === 0 ? 'Сьогодні' : i === 1 ? 'Завтра' : WD[new Date(d + 'T12:00:00').getDay()] + ' ' + d.slice(8, 10) + '.' + d.slice(5, 7);
      h += '<button type="button" class="md-d' + (d === sel ? ' on' : '') + (n ? '' : ' empty') + '" data-md="' + d + '">' + lab + '<small>' + (n || '—') + '</small></button>';
    }
    nav.innerHTML = h;
    var on = nav.querySelector('.on');
    if (on) nav.scrollLeft = on.offsetLeft - nav.clientWidth / 2 + on.clientWidth / 2;
  }
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-md],[data-md-go]');
    if (!b) return;
    ev.preventDefault();
    var d = b.getAttribute('data-md') || b.getAttribute('data-md-go');
    render(d);
    try { history.replaceState(null, '', '#' + d); } catch (e) {}
  });
  var start = /^#\d{4}-\d\d-\d\d$/.test(location.hash) ? location.hash.slice(1) : today;
  render(start);
  // fresh results and fixtures from the bot
  fetch('https://raw.githubusercontent.com/AlekDu11/whatifsport/main/data/tables.json?v=' + Math.floor(Date.now() / 6e5)).then(function (r) { return r.json(); }).then(function (j) {
    var lo = shift(today, -10), hi = shift(today, 21), ms = [];
    order.forEach(function (code) {
      var L = j.lg && j.lg[code]; if (!L || !D.lg[code]) return;
      var done = {};
      (L.ms || []).forEach(function (m) { if (m[0] >= lo && m[0] <= hi && m[3] !== null) { ms.push([code, m[0], '', m[1], m[2], m[3], m[4]]); done[m[0] + m[1] + m[2]] = 1; } });
      (L.fx || []).forEach(function (f) { if (f[0] >= lo && f[0] <= hi && !done[f[0] + f[2] + f[3]]) ms.push([code, f[0], f[1] || '', f[2], f[3], null, null]); });
      Object.keys(L.nm || {}).forEach(function (t) { if (!D.cr[t]) D.cr[t] = [L.nm[t], '']; });
    });
    if (!ms.length) return;
    ms.sort(function (a, b) { return a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : order.indexOf(a[0]) - order.indexOf(b[0]) || (a[2] || '99').localeCompare(b[2] || '99'); });
    D.ms = ms;
    render(box.getAttribute('data-day') || today);
  }).catch(function () {});
})();
