// Header team search: loads /assets/teams.json once, matches Ukrainian and Latin names, city, old names.
(function () {
  var box = document.getElementById('qs'), res = document.getElementById('qsr');
  if (!box) return;
  var data = null, sel = -1;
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
      return '<a href="/team/' + t.id + '/"><b>' + t.uk + '</b><span>' + t.city + (t.cur ? ' · УПЛ' : '') + ' · ' + t.n.toLocaleString('uk') + ' матчів</span></a>';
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
