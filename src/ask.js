// «Спитай»: answers football questions from /assets/m.json — every number is counted from real matches.
// It understands clubs (in any grammatical case), years («після 2014», «з 2010 по 2015», «у 2019»),
// tournaments (чемпіонат, єврокубки, СРСР) and a few question types (head-to-head, biggest wins/defeats,
// best/worst opponents, home/away, streaks). Anything else falls back to the club's record for the filter.
(function () {
  var form = document.getElementById('ask');
  if (!form) return;
  var input = form.querySelector('input'), out = document.getElementById('ans');
  var DB = null;
  var MON = ['січ', 'лют', 'бер', 'кві', 'тра', 'чер', 'лип', 'сер', 'вер', 'жов', 'лис', 'гру'];

  var norm = function (s) { return (s || '').toLowerCase().replace(/[’ʼ'`«»"]/g, '').replace(/ё/g, 'е').replace(/[^a-zа-яіїєґ0-9\- ]/g, ' '); };
  var pl = function (n, a, b, c) { var x = n % 10, y = n % 100; return x === 1 && y !== 11 ? a : x >= 2 && x <= 4 && (y < 12 || y > 14) ? b : c; };
  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var fmt = function (d) { d = String(d); return +d.slice(6) + ' ' + MON[+d.slice(4, 6) - 1] + ' ' + d.slice(0, 4); };
  var pct = function (a, b) { return b ? (100 * a / b).toFixed(1).replace('.', ',') + '%' : '—'; };

  function load(cb) {
    if (DB) return cb();
    out.hidden = false; out.innerHTML = '<div class="note">Завантажую базу матчів…</div>';
    fetch('/assets/m.json?v=' + (form.dataset.v || '')).then(function (r) { return r.json(); }).then(function (d) {
      DB = d;
      DB.cnt = new Array(d.t.length).fill(0);
      d.m.forEach(function (m) { DB.cnt[m[1]]++; DB.cnt[m[2]]++; });
      DB.words = d.t.map(function (t) { return norm(t[1]).split(/[\s\-]+/).filter(Boolean); });
      cb();
    }).catch(function () { out.innerHTML = '<div class="note">Не вдалося завантажити базу. Спробуйте ще раз.</div>'; });
  }

  // a question word matches a name word if they share the stem (handles «Шахтаря», «Карпат», «Зорі», «Динамо»)
  function same(tok, w) {
    if (tok === w) return true;
    if (w.length < 4 || tok.length < 3) return false;
    var k = Math.max(3, Math.min(w.length - 2, tok.length - 1));
    if (w.length <= 5) k = Math.max(3, w.length - 1);
    return tok.slice(0, k) === w.slice(0, k);
  }

  // question words that must never be read as a club name («серія» ≠ «Серп і Молот»)
  var STOP = ('скільки разів хто який яка які коли де як чи що проти між після до від з із у в на за по та і й або про для серія серії серій поспіль без ' +
    'поразок поразки поразка перемог перемоги перемога нічия нічиї нічиїх матч матчі матчів гра ігри голи голів гол рахунок сезон сезоні сезону ' +
    'вдома виїзді гостях найбільші найбільша найбільший найкращий найгірший найнезручніший найзручніший суперник суперники суперника ' +
    'єврокубки єврокубках чемпіонат чемпіонаті ліга лізі ліги року роки році рік обігрувало обіграв обігрував грав грали зіграли ' +
    'результат результати статистика історія останні останній апл').split(' ');
  function findTeams(toks) {
    var found = [], used = {};
    for (var i = 0; i < toks.length; i++) {
      if (used[i] || STOP.indexOf(toks[i]) >= 0 || /^\d+$/.test(toks[i])) continue;
      // «чемпіонат України», «ліга Англії» name a league, not the national team
      if (!ZB && /^(україн|англі)/.test(toks[i]) && i > 0 && /^(чемпіонат|ліг|прем|упл)/.test(toks[i - 1])) continue;
      var best = null;
      for (var t = 0; t < DB.t.length; t++) {
        var ws = DB.words[t];
        if (!ws.length || !same(toks[i], ws[0])) continue;
        var n = 1;
        while (n < ws.length && i + n < toks.length && same(toks[i + n], ws[n])) n++;
        var isNT = DB.t[t][5] === 'nt';
        var score = n * 1000 + (DB.t[t][3] ? 300 : 0) + Math.min(DB.cnt[t], 299) + (isNT ? (ZB ? 600 : -50) : (ZB ? -600 : 0));
        if (!best || score > best.score) best = { t: t, n: n, score: score, alts: [] };
        if (best && best.t !== t) best.alts.push({ t: t, n: n });
      }
      if (best && found.every(function (f) { return f.t !== best.t; })) {
        found.push(best);
        for (var j = i; j < i + best.n; j++) used[j] = 1;
        i += best.n - 1;
      }
    }
    // two clubs that never met (e.g. «Арсенал» Kyiv vs «Челсі»): try the namesakes that did
    if (found.length === 2 && !met(found[0].t, found[1].t)) {
      outer: for (var a = 0; a < 2; a++) {
        var alts = (found[a].alts || []).filter(function (x) { return x.n === found[a].n; });
        for (var k = 0; k < alts.length; k++) if (met(alts[k].t, found[1 - a].t)) { found[a] = { t: alts[k].t }; break outer; }
      }
    }
    // a club and a country in one question without «збірна»: the country word was about the league («Арсенал Англія»)
    if (!ZB && found.some(function (f) { return DB.t[f.t][5] === 'nt'; }) && found.some(function (f) { return DB.t[f.t][5] !== 'nt'; }))
      found = found.filter(function (f) { return DB.t[f.t][5] !== 'nt'; });
    return found.map(function (f) { return f.t; });
  }
  function met(x, y) { return DB.m.some(function (m) { return (m[1] === x && m[2] === y) || (m[1] === y && m[2] === x); }); }

  var ZB = false;
  function parse(q) {
    var n = norm(q), toks = n.split(/\s+/).filter(Boolean);
    ZB = /збірн/.test(n);
    var f = { from: 0, to: 99999999, comp: null, home: null, label: [] };
    var yrs = n.match(/(18|19|20)\d\d/g) || [];
    var range = n.match(/((?:19|20)\d\d)\s*(?:-|—|по|до)\s*((?:19|20)\d\d)/);
    if (range) { f.from = +range[1] * 10000; f.to = +range[2] * 10000 + 1231; f.label.push(range[1] + '–' + range[2]); }
    else if (yrs.length) {
      var y = +yrs[0];
      if (/(після|пізніше)\s*(19|20)\d\d/.test(n)) { f.from = (y + 1) * 10000; f.label.push('після ' + y); }
      else if (/(з|із|від|починаючи з)\s*(19|20)\d\d/.test(n)) { f.from = y * 10000; f.label.push('з ' + y); }
      else if (/(до|перед)\s*(19|20)\d\d/.test(n)) { f.to = y * 10000; f.label.push('до ' + y); }
      else if (/сезон/.test(n)) { f.from = y * 10000 + 701; f.to = (y + 1) * 10000 + 630; f.label.push('сезон ' + y + '/' + String(y + 1).slice(2)); }
      else { f.from = y * 10000; f.to = y * 10000 + 1231; f.label.push(y + ' рік'); }
    }
    if (/єврокуб|європ|ліг[аиі] чемпіон|ліг[аиі] європ|ліг[аиі] конференц|уєфа/.test(n)) { f.comp = [2, 3, 4, 5, 6]; f.label.push('єврокубки'); }
    else if (/срср|радянськ/.test(n)) { f.comp = [0]; f.label.push('чемпіонат СРСР'); }
    else if (/англ|апл/.test(n)) { f.comp = [7]; f.label.push('Прем’єр-ліга Англії'); }
    else if (/чемпіонат|упл|прем.?єр|лізі|ліги україни/.test(n)) { f.comp = [0, 1, 7]; f.label.push('чемпіонати'); }
    if (/вдома|домашн/.test(n)) { f.home = true; f.label.push('вдома'); }
    else if (/виїзд|в гостях|гостьов/.test(n)) { f.home = false; f.label.push('на виїзді'); }
    var teams = findTeams(toks);
    var intent = 'record';
    if (/найбільш\S* (поразк|розгром)|поразк\S* найбільш|розгромн\S* поразк/.test(n)) intent = 'losses';
    else if (/найбільш\S* перемог|розгром|перемог\S* найбільш/.test(n)) intent = 'wins';
    else if (/незручн|найгірш|важк/.test(n)) intent = 'worst';
    else if (/зручн|улюблен|найкращ\S* суперник|легк/.test(n)) intent = 'best';
    else if (/серія|серії|поспіль|без поразок/.test(n)) intent = 'streak';
    else if (/рахун|результатив|голів|голи/.test(n) && /найбільш|найрезультатив/.test(n)) intent = 'goals';
    return { f: f, teams: teams, intent: intent };
  }

  function compsLike(re) { var out = []; DB.c.forEach(function (c, i) { if (i >= DB.nt0 && re.test(c)) out.push(i); }); return out.length ? out : null; }
  function side(m, t) { var h = m[1] === t; return { gf: h ? m[3] : m[4], ga: h ? m[4] : m[3], opp: h ? m[2] : m[1], home: h }; }
  function pick(t, f, other) {
    return DB.m.filter(function (m) {
      if (m[1] !== t && m[2] !== t) return false;
      if (other != null && m[1] !== other && m[2] !== other) return false;
      if (m[0] < f.from || m[0] > f.to) return false;
      if (f.comp && f.comp.indexOf(m[5]) < 0) return false;
      if (f.home != null && (m[1] === t) !== f.home) return false;
      return true;
    });
  }
  function tally(ms, t) {
    var r = { n: ms.length, w: 0, d: 0, l: 0, gf: 0, ga: 0 };
    ms.forEach(function (m) { var s = side(m, t); r.gf += s.gf; r.ga += s.ga; if (s.gf > s.ga) r.w++; else if (s.gf === s.ga) r.d++; else r.l++; });
    return r;
  }
  var nm = function (t) { return DB.t[t][1]; };
  var ln = function (t) { return DB.t[t][0] ? '<a href="' + (DB.t[t][4] || '/team/' + DB.t[t][0] + '/') + '">' + esc(nm(t)) + '</a>' : esc(nm(t)); };

  function table(ms, limit) {
    limit = limit || 15;
    var rows = ms.slice(0, limit).map(function (m) {
      return '<tr><td class="note">' + fmt(m[0]) + '</td><td class="r">' + ln(m[1]) + '</td><td class="n score">' + m[3] + ':' + m[4] + '</td><td>' + ln(m[2]) + '</td><td class="note hide-s">' + esc(DB.c[m[5]]) + '</td></tr>';
    }).join('');
    var more = ms.length > limit ? '<button type="button" class="more">Показати всі ' + ms.length + '</button>' : '';
    return '<div class="scroll"><table class="tbl res"><tbody>' + rows + '</tbody></table></div>' + more;
  }
  function chips(r) {
    return '<div class="ans-chips"><span><b>' + r.n + '</b> ' + pl(r.n, 'матч', 'матчі', 'матчів') + '</span><span class="w"><b>' + r.w + '</b> ' + pl(r.w, 'перемога', 'перемоги', 'перемог') +
      '</span><span><b>' + r.d + '</b> ' + pl(r.d, 'нічия', 'нічиї', 'нічиїх') + '</span><span class="l"><b>' + r.l + '</b> ' + pl(r.l, 'поразка', 'поразки', 'поразок') + '</span><span>м’ячі <b>' + r.gf + ':' + r.ga + '</b></span></div>';
  }

  function answer(q) {
    var P = parse(q), f = P.f, T = P.teams;
    var home = form.dataset.team ? DB.t.findIndex(function (t) { return t[0] === form.dataset.team; }) : -1;
    if (home >= 0) {   // «Кривбас» on Kryvbas's page means this Kryvbas, not the old club of the same name
      var first = function (t) { return DB.t[t][1].split(' ')[0]; };
      T = T.map(function (t) { return first(t) === first(home) ? home : t; }).filter(function (t, i, arr) { return arr.indexOf(t) === i; });
    }
    if (home >= 0 && T.length < 2 && T.indexOf(home) < 0) {
      // on a club page the club itself is implied: «проти Шахтаря» means this club vs Shakhtar
      var other = T.filter(function (t) { return DB.t[t][1].split(' ')[0] !== DB.t[home][1].split(' ')[0]; });
      T = [home].concat(other.slice(0, 1));
    }
    if (!T.length) {
      var L = leagueAnswer(P, q);
      if (L) return L;
      return '<p>Не впізнав жодної команди в питанні. Спробуйте, наприклад: «Динамо проти Шахтаря після 2014», «найсильніші команди УПЛ з 2015» або «найбільші перемоги в АПЛ».</p>';
    }
    var a = T[0], b = T.length > 1 ? T[1] : null, html = '', ms, r;
    // namesakes: «Арсенал Англія» — the Kyiv club has no EPL matches, the London one does
    if (b == null && !pick(a, f).length) {
      var w0 = DB.words[a][0];
      for (var k = 0; k < DB.t.length; k++) if (k !== a && DB.words[k][0] === w0 && pick(k, f).length) { a = k; break; }
    }
    if (DB.t[a][5] === 'nt') {
      f.comp = /чемпіонат.? світу|кубок світу/.test(norm(q)) ? compsLike(/World Cup|світу/) : /євро|чемпіонат.? європ/.test(norm(q)) ? compsLike(/Euro|Європи/) : /товарис/.test(norm(q)) ? compsLike(/Friendly|Товарис/) : null;
      f.label = f.label.filter(function (x) { return !/чемпіонат|англ|єврокуб/i.test(x); });
    }
    var scope = f.label.length ? ' (' + f.label.join(', ') + ')' : '';
    if (b != null) {
      ms = pick(a, f, b).reverse(); r = tally(ms, a);
      if (!r.n) return '<p>У базі немає матчів ' + esc(nm(a)) + ' — ' + esc(nm(b)) + scope + '.</p>';
      html = '<p class="ans-h">' + ln(a) + ' — ' + ln(b) + scope + ': ' + r.n + ' ' + pl(r.n, 'матч', 'матчі', 'матчів') + '.<br>Перемоги «' + esc(nm(a)) + '» — <b>' + r.w + '</b>, нічиї — <b>' + r.d + '</b>, перемоги «' + esc(nm(b)) + '» — <b>' + r.l + '</b>. М’ячі ' + r.gf + ':' + r.ga + '.</p>';
      if (P.intent === 'wins' || P.intent === 'losses') {
        ms.sort(function (x, y) { var s = side(x, a), t = side(y, a); return P.intent === 'wins' ? (t.gf - t.ga) - (s.gf - s.ga) : (s.gf - s.ga) - (t.gf - t.ga); });
      }
      return html + table(ms);
    }
    ms = pick(a, f); r = tally(ms, a);
    if (!r.n) return '<p>У базі немає матчів ' + esc(nm(a)) + scope + '.</p>';
    var title = ln(a) + scope;
    if (P.intent === 'wins' || P.intent === 'losses' || P.intent === 'goals') {
      var srt = ms.slice().sort(function (x, y) {
        var s = side(x, a), t = side(y, a);
        if (P.intent === 'goals') return (y[3] + y[4]) - (x[3] + x[4]);
        return P.intent === 'wins' ? (t.gf - t.ga) - (s.gf - s.ga) || t.gf - s.gf : (s.gf - s.ga) - (t.gf - t.ga) || t.ga - s.ga;
      }).slice(0, 10);
      var lab = P.intent === 'wins' ? 'Найбільші перемоги' : P.intent === 'losses' ? 'Найбільші поразки' : 'Найрезультативніші матчі';
      return '<p class="ans-h">' + lab + ': ' + title + '</p><p class="note">З ' + r.n + ' ' + pl(r.n, 'матчу', 'матчів', 'матчів') + ' у базі.</p>' + table(srt, 10);
    }
    if (P.intent === 'worst' || P.intent === 'best') {
      var by = {};
      ms.forEach(function (m) { var s = side(m, a); var o = by[s.opp] || (by[s.opp] = { n: 0, w: 0, d: 0, l: 0 }); o.n++; if (s.gf > s.ga) o.w++; else if (s.gf === s.ga) o.d++; else o.l++; });
      var min = r.n > 300 ? 10 : 4;
      var list = Object.keys(by).map(function (k) { return [+k, by[k]]; }).filter(function (x) { return x[1].n >= min; });
      list.sort(function (x, y) { var p = x[1].w / x[1].n, q2 = y[1].w / y[1].n; return P.intent === 'worst' ? p - q2 || y[1].n - x[1].n : q2 - p || y[1].n - x[1].n; });
      list = list.slice(0, 8);
      if (!list.length) return '<p>Замало матчів, щоб назвати суперників' + scope + '.</p>';
      var top = list[0];
      var rows = list.map(function (x) { return '<tr><td>' + ln(x[0]) + '</td><td class="n">' + x[1].n + '</td><td class="n">' + x[1].w + '–' + x[1].d + '–' + x[1].l + '</td><td class="n">' + pct(x[1].w, x[1].n) + '</td></tr>'; }).join('');
      return '<p class="ans-h">' + (P.intent === 'worst' ? 'Найнезручніший' : 'Найзручніший') + ' суперник для ' + title + ' — ' + ln(top[0]) + ': ' + top[1].w + ' ' + pl(top[1].w, 'перемога', 'перемоги', 'перемог') + ' у ' + top[1].n + ' ' + pl(top[1].n, 'матчі', 'матчах', 'матчах') + ' (' + pct(top[1].w, top[1].n) + ').</p>' +
        '<p class="note">Суперники, з якими зіграно щонайменше ' + min + ' ' + pl(min, 'матч', 'матчі', 'матчів') + '.</p><div class="scroll"><table class="tbl"><thead><tr><th>Суперник</th><th class="n">Матчі</th><th class="n">В–Н–П</th><th class="n">% перемог</th></tr></thead><tbody>' + rows + '</tbody></table></div>';
    }
    if (P.intent === 'streak') {
      var lg = ms.filter(function (m) { return m[5] <= 1; });
      var best = { n: 0 }, cur = { n: 0 }, wb = { n: 0 }, wc = { n: 0 };
      lg.forEach(function (m) {
        var s = side(m, a);
        if (s.gf >= s.ga) { cur.n++; cur.s = cur.s || m[0]; cur.e = m[0]; if (cur.n > best.n) best = { n: cur.n, s: cur.s, e: cur.e }; } else cur = { n: 0 };
        if (s.gf > s.ga) { wc.n++; wc.s = wc.s || m[0]; wc.e = m[0]; if (wc.n > wb.n) wb = { n: wc.n, s: wc.s, e: wc.e }; } else wc = { n: 0 };
      });
      return '<p class="ans-h">Серії ' + title + ' у чемпіонатах</p><p>Без поразок: <b>' + best.n + '</b> ' + pl(best.n, 'матч', 'матчі', 'матчів') + (best.n ? ' поспіль (' + fmt(best.s) + ' — ' + fmt(best.e) + ')' : '') + '.<br>Перемоги: <b>' + wb.n + '</b> поспіль' + (wb.n ? ' (' + fmt(wb.s) + ' — ' + fmt(wb.e) + ')' : '') + '.</p>';
    }
    html = '<p class="ans-h">' + title + ': ' + r.n + ' ' + pl(r.n, 'матч', 'матчі', 'матчів') + ', ' + pct(r.w, r.n) + ' перемог.</p>' + chips(r);
    if (f.home == null) {
      var H = tally(ms.filter(function (m) { return m[1] === a; }), a), A = tally(ms.filter(function (m) { return m[2] === a; }), a);
      html += '<p class="note">Удома — ' + pct(H.w, H.n) + ' перемог (' + H.n + ' ' + pl(H.n, 'матч', 'матчі', 'матчів') + '), на виїзді — ' + pct(A.w, A.n) + ' (' + A.n + ').</p>';
    }
    return html + '<p class="note">Останні матчі:</p>' + table(ms.slice().reverse());
  }

  var FOOT = '<p class="note ans-foot">Пораховано з бази матчів WhatIfSpot. Кубки України та нижчі ліги поки не враховані.</p>';
  function show(q, note) {
    out.hidden = false;
    out.innerHTML = (note ? '<p class="note">Зрозумів питання як: «' + esc(note) + '»</p>' : '') + answer(q) + FOOT;
    var more = out.querySelector('.more');
    if (more) more.onclick = function () { expandAll(q); };
  }
  // questions about a whole league, with no club named: «яка найсильніша команда», «найкраща атака АПЛ з 2010», «найбільші перемоги»
  function leagueIntent(q) {
    var n = norm(q);
    if (/найсильніш|найкращ\S* (команд|клуб)|рейтинг|найуспішніш|топ.?\d* (команд|клуб)|хто найчастіше (виграва|перемага)|найбільше перемог|сильнійш/.test(n)) return 'rank';
    if (/атак|найбільше (голів|забива)|забивн/.test(n)) return 'attack';
    if (/оборон|найменше пропуск|захист/.test(n)) return 'defence';
    if (/найбільш\S* (перемог|розгром|рахун)|розгром/.test(n)) return 'big';
    if (/результатив|найбільше голів у матч/.test(n)) return 'goals';
    return null;
  }
  function leagueAnswer(P, q) {
    var it = leagueIntent(q);
    if (!it) return null;
    var f = P.f;
    if (/збірн/.test(norm(q))) {
      var ntc = []; for (var i = DB.nt0; i < DB.c.length; i++) ntc.push(i);
      f.comp = ntc;
    }
    var comp = /збірн/.test(norm(q)) ? f.comp : f.comp && f.comp.length === 1 ? f.comp : (f.comp && f.comp.indexOf(7) >= 0 && !/україн|упл/.test(norm(q)) && /англ|апл/.test(norm(q)) ? [7] : [1]);
    var cname = comp[0] >= DB.nt0 ? 'матчі збірних' : comp[0] === 7 ? 'Прем’єр-ліга Англії' : comp[0] === 0 ? 'чемпіонат СРСР' : 'чемпіонат України';
    var ms = DB.m.filter(function (m) { return comp.indexOf(m[5]) >= 0 && m[0] >= f.from && m[0] <= f.to; });
    if (!ms.length) return '<p>У базі немає матчів за цим запитом.</p>';
    var span = String(ms[0][0]).slice(0, 4) + '–' + String(ms[ms.length - 1][0]).slice(0, 4);
    var scope = cname + ', ' + (f.label.filter(function (x) { return !/чемпіонат|єврокуб|англ/i.test(x); }).join(', ') || span);
    if (it === 'big' || it === 'goals') {
      var srt = ms.slice().sort(function (x, y) { return it === 'big' ? Math.abs(y[3] - y[4]) - Math.abs(x[3] - x[4]) || (y[3] + y[4]) - (x[3] + x[4]) : (y[3] + y[4]) - (x[3] + x[4]) || Math.abs(y[3] - y[4]) - Math.abs(x[3] - x[4]); });
      var top = srt[0];
      return '<p class="ans-h">' + (it === 'big' ? 'Найбільші перемоги' : 'Найрезультативніші матчі') + ' (' + esc(scope) + ')</p><p>' +
        (it === 'big' ? 'Рекорд — ' + ln(top[1]) + ' ' + top[3] + ':' + top[4] + ' ' + ln(top[2]) + ', ' + fmt(top[0]) + '.' : 'Рекорд — ' + (top[3] + top[4]) + ' ' + pl(top[3] + top[4], 'гол', 'голи', 'голів') + ': ' + ln(top[1]) + ' ' + top[3] + ':' + top[4] + ' ' + ln(top[2]) + ', ' + fmt(top[0]) + '.') +
        '</p><p class="note">З ' + ms.length + ' ' + pl(ms.length, 'матчу', 'матчів', 'матчів') + ' у базі:</p>' + table(srt);
    }
    var by = {};
    ms.forEach(function (m) {
      [[m[1], m[3], m[4]], [m[2], m[4], m[3]]].forEach(function (x) {
        var r = by[x[0]] || (by[x[0]] = { n: 0, w: 0, d: 0, l: 0, gf: 0, ga: 0 });
        r.n++; r.gf += x[1]; r.ga += x[2]; if (x[1] > x[2]) r.w++; else if (x[1] === x[2]) r.d++; else r.l++;
      });
    });
    var mx = 0; Object.keys(by).forEach(function (k) { mx = Math.max(mx, by[k].n); });
    var list = Object.keys(by).map(function (k) { return [+k, by[k]]; }).filter(function (x) { return x[1].n >= Math.max(10, mx * 0.25); });
    var key = it === 'attack' ? function (r) { return r.gf / r.n; } : it === 'defence' ? function (r) { return -r.ga / r.n; } : function (r) { return (3 * r.w + r.d) / r.n; };
    list.sort(function (x, y) { return key(y[1]) - key(x[1]) || y[1].n - x[1].n; });
    var d2 = function (v) { return v.toFixed(2).replace('.', ','); };
    var lead = list[0], r0 = lead[1];
    var head = it === 'attack' ? 'Найкраща атака' : it === 'defence' ? 'Найнадійніша оборона' : 'Найсильніші команди';
    var sent = it === 'attack' ? ln(lead[0]) + ' забиває найбільше — ' + d2(r0.gf / r0.n) + ' гола за матч.' :
      it === 'defence' ? ln(lead[0]) + ' пропускає найменше — ' + d2(r0.ga / r0.n) + ' за матч.' :
      ln(lead[0]) + ' — найсильніший за очками за матч: ' + d2((3 * r0.w + r0.d) / r0.n) + ' (' + pct(r0.w, r0.n) + ' перемог у ' + r0.n + ' ' + pl(r0.n, 'матчі', 'матчах', 'матчах') + ').';
    var rows = list.slice(0, 12).map(function (x, i) {
      var r = x[1];
      return '<tr><td class="n pos">' + (i + 1) + '</td><td>' + ln(x[0]) + '</td><td class="n">' + r.n + '</td><td class="n">' + r.w + '–' + r.d + '–' + r.l + '</td><td class="n">' + r.gf + ':' + r.ga + '</td><td class="n b">' +
        (it === 'attack' ? d2(r.gf / r.n) : it === 'defence' ? d2(r.ga / r.n) : d2((3 * r.w + r.d) / r.n)) + '</td></tr>';
    }).join('');
    var col = it === 'attack' ? 'Голів за матч' : it === 'defence' ? 'Пропущено за матч' : 'Очки за матч';
    return '<p class="ans-h">' + head + ' (' + esc(scope) + ')</p><p>' + sent + '</p><div class="scroll"><table class="tbl"><thead><tr><th class="n">#</th><th>Клуб</th><th class="n">Матчі</th><th class="n">В–Н–П</th><th class="n">М’ячі</th><th class="n">' + col + '</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
      '<p class="note">Рахуємо всі матчі за період (3 очки за перемогу), клуби від ' + Math.max(10, Math.round(mx * 0.25)) + ' матчів. Уточніть роки чи лігу: «найсильніші команди АПЛ з 2010».</p>';
  }

  function run(q) {
    if (!q.trim()) return;
    load(function () {
      // our own parser first; for questions it doesn't get (no club found, or long free-form wording) ask Gemini to
      // rephrase it into our query words — the numbers are still computed here, from our data
      var P = parse(q), simple = q.trim().split(/\s+/).length <= 6;
      if ((P.teams.length || leagueIntent(q)) && simple) return show(q);
      out.hidden = false; out.innerHTML = '<div class="note">Розбираю питання…</div>';
      var done = false, t = setTimeout(function () { if (!done) { done = true; show(q); } }, 6000);
      fetch('/api/ask/?q=' + encodeURIComponent(q.trim().toLowerCase())).then(function (r) { return r.json(); }).then(function (j) {
        if (done) return; done = true; clearTimeout(t);
        if (j && j.q && (parse(j.q).teams.length || leagueIntent(j.q))) show(j.q, j.q); else show(q);
      }).catch(function () { if (!done) { done = true; clearTimeout(t); show(q); } });
    });
  }
  function expandAll(q) {
    // re-render the same answer with every match listed
    var old = table;
    table = function (ms) { return old(ms, ms.length); };
    out.innerHTML = answer(q) + FOOT;
    table = old;
  }
  form.addEventListener('submit', function (ev) { ev.preventDefault(); run(input.value); });
  document.querySelectorAll('.ask-card .ex').forEach(function (b) {
    b.addEventListener('click', function () { input.value = b.textContent; run(b.textContent); });
  });
})();
