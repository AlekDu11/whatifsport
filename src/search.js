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
      data = d.map(function (r) { return { id: r[0], uk: r[1], city: r[2], key: norm(r[1] + ' ' + r[2] + ' ' + r[3]), n: r[4], cur: r[5] }; });
      cb();
    });
  }
  function show() {
    var q = norm(box.value.trim());
    if (q.length < 2) { res.hidden = true; return; }
    var words = q.split(/\s+/);
    var hits = data.filter(function (t) { return words.every(function (w) { return t.key.indexOf(w) >= 0; }); })
      .sort(function (a, b) { return (norm(b.uk).indexOf(q) === 0) - (norm(a.uk).indexOf(q) === 0) || b.cur - a.cur || b.n - a.n; })
      .slice(0, 8);
    sel = -1;
    res.innerHTML = hits.length ? hits.map(function (t) {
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
    var el = ev.target.closest('.form span, svg circle');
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
