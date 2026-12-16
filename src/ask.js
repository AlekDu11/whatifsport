// «Спитай»: answers football questions from /assets/m.json — every number is counted from real matches.
// It understands clubs (in any grammatical case), years («після 2014», «з 2010 по 2015», «у 2019»),
// tournaments (чемпіонат, єврокубки, СРСР) and a few question types (head-to-head, biggest wins/defeats,
// best/worst opponents, home/away, streaks). Anything else falls back to the club's record for the filter.
(function () {
  // the engine works on any page that loads this file; the old one-box UI is wired only where #ask exists,
  // and the chat page (/spytai/, src/chat.js) uses window.wisEngine
  var form = document.getElementById('ask');
  var input = form ? form.querySelector('input') : null, out = document.getElementById('ans') || document.createElement('div');
  var VER = (form && form.dataset.v) || ((document.getElementById('chat') || {}).dataset || {}).v || '';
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
    fetch('/assets/m.json?v=' + (VER)).then(function (r) { return r.json(); }).then(function (d) {
      DB = d;
      DB.cnt = new Array(d.t.length).fill(0);
      d.m.forEach(function (m) { DB.cnt[m[1]]++; DB.cnt[m[2]]++; });
      DB.words = d.t.map(function (t) { return norm(t[1]).split(/[\s\-]+/).filter(Boolean); });
      // foreign clubs can also be named by their last word: «Дортмунд», «Сосьєдад», «Бетіс», «Менхенгладбах»
      DB.alt = d.t.map(function (t, i) { var w = DB.words[i]; return t[4] && /^\/klub\//.test(t[4]) && w.length > 1 && !/^\d+$/.test(w[w.length - 1]) ? [w[w.length - 1]] : null; });
      var pr = d.pref || []; DB.prefK = {}; pr.forEach(function (id) { var k = d.t.findIndex(function (t) { return t[0] === id; }); if (k >= 0) DB.prefK[k] = 1; });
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
    'результат результати статистика історія останні останній апл дербі грає грають зіграє зіграють гратиме гратимуть гра гри наступний наступна наступного наступну найближчий найближча найближчий розклад календар зустрінеться зустрінуться команда команди команд команду командою клуб клуби клубу клубів найсильніша найсильніший найсильніші сильніша атака атаку оборона оборону ла а a серія серії серію бундесліга бундеслізі бундесліги laliga').split(' ');
  function findTeams(toks) {
    var found = [], used = {};
    for (var i = 0; i < toks.length; i++) {
      if (used[i] || STOP.indexOf(toks[i]) >= 0 || /^\d+$/.test(toks[i])) continue;
      // «чемпіонат України», «ліга Англії» name a league, not the national team
      if (!ZB && /^(україн|англі|іспан|італ|німеч|франц)/.test(toks[i]) && i > 0 && /^(чемпіонат|ліг|прем|упл|сері|бундес)/.test(toks[i - 1])) continue;
      var best = null;
      for (var t = 0; t < DB.t.length; t++) {
        var ws = DB.words[t], viaAlt = false;
        if (!ws.length || !same(toks[i], ws[0])) {
          if (DB.alt[t] && same(toks[i], DB.alt[t][0])) { ws = DB.alt[t]; viaAlt = true; } else continue;
        }
        var n = 1;
        while (n < ws.length && i + n < toks.length && same(toks[i + n], ws[n])) n++;
        var isNT = DB.t[t][5] === 'nt';
        var score = n * 1000 + (DB.t[t][3] ? 300 : 0) + Math.min(DB.cnt[t], 299) + (DB.prefK[t] ? 250 : 0) - (viaAlt ? 100 : 0) + (isNT ? (ZB ? 600 : -50) : (ZB ? -600 : 0));
        if (!best || score > best.score) best = { t: t, n: n, score: score, alts: [] };
        if (best && best.t !== t) best.alts.push({ t: t, n: n });
      }
      // a city instead of a club: «дербі Києва і Донецька», «Мадрида», «Мілана»
      if (!best) { var cid = cityClub(toks[i]); if (cid != null) best = { t: cid, n: 1, score: 0, alts: [] }; }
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
  var CITY = [['києв', 'dynamo-kyiv'], ['київ', 'dynamo-kyiv'], ['донецьк', 'shakhtar-donetsk'], ['львов', 'karpaty-lviv'], ['львів', 'karpaty-lviv'], ['одес', 'chornomorets-odesa'],
    ['харков', 'metalist-1925'], ['харків', 'metalist-1925'], ['дніпр', 'dnipro-1'], ['луганськ', 'zorya-luhansk'], ['мадрид', 'real-madrid'], ['мілан', 'milan'], ['манчестер', 'manchester-united'], ['ліверпул', 'liverpool']];
  function cityClub(tok) {
    for (var c = 0; c < CITY.length; c++) if (tok.indexOf(CITY[c][0]) === 0) { for (var k = 0; k < DB.t.length; k++) if (DB.t[k][0] === CITY[c][1]) return k; }
    return null;
  }
  function met(x, y) { return DB.m.some(function (m) { return (m[1] === x && m[2] === y) || (m[1] === y && m[2] === x); }); }

  var ZB = false;
  function parse(q) {
    var n = norm(q), toks = n.split(/\s+/).filter(Boolean);
    ZB = /збірн/.test(n);
    var f = { from: 0, to: 99999999, comp: null, home: null, label: [] };
    var yrs = n.match(/(18|19|20)\d\d/g) || [];
    var range = n.match(/((?:19|20)\d\d)\s*(?:-|—|по|до)\s*((?:19|20)\d\d)/);
    var decade = n.match(/((?:19|20)\d)0\s*-?\s*(?:ті|тих|х)/);
    if (decade) { var d0 = +decade[1] * 10; f.from = d0 * 10000; f.to = (d0 + 9) * 10000 + 1231; f.label.push(d0 + '-ті'); }
    else if (range) { f.from = +range[1] * 10000; f.to = +range[2] * 10000 + 1231; f.label.push(range[1] + '–' + range[2]); }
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
    else if (lgOf(n)) { var L0 = lgOf(n); f.comp = [L0[0]]; f.label.push(L0[2]); }
    else if (/чемпіонат|упл|прем.?єр|лізі|ліги україни/.test(n)) { f.comp = [0, 1].concat((DB.lg || []).map(function (x) { return x[0]; })); f.label.push('чемпіонати'); }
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

  // a foreign league named in the question («ла ліга», «серія а», «бундесліга»…) — unless it is about Ukraine
  function lgOf(n) { if (/україн|упл/.test(n)) return null; var L = DB.lg || [[7, 'англ|апл', 'Прем’єр-ліги Англії']]; for (var i = 0; i < L.length; i++) if (new RegExp(L[i][1]).test(n)) return L[i]; return null; }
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
    var home = form && form.dataset.team ? DB.t.findIndex(function (t) { return t[0] === form.dataset.team; }) : -1;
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
      f.label = f.label.filter(function (x) { return !/чемпіонат|англ|іспан|італ|німеч|франц|єврокуб/i.test(x); });
    }
    var scope = f.label.length ? ' (' + f.label.join(', ') + ')' : '';
    var nq = norm(q);
    if (/наступн|найближч|розклад|календар/.test(nq) || (/(^|\s)коли\s/.test(nq) && !/востаннє|останн|вперше|раніше/.test(nq) && /грає|грають|зіграє|зіграють|гратиме|гратимуть|зустрінеться|зустрінуться|буде матч|матч\b|гра\b/.test(nq))) return nextAnswer(a, b);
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

  // upcoming fixtures (m.json fx: [yyyymmdd, home, away, 'HH:MM' Kyiv or '', comp, round]), only from today (Kyiv)
  var WD = ['нд', 'пн', 'вт', 'ср', 'чт', 'пт', 'сб'];
  function nextAnswer(a, b) {
    var k = new Date(new Date().toLocaleString('en-US', { timeZone: 'Europe/Kyiv' }));
    var today = k.getFullYear() * 10000 + (k.getMonth() + 1) * 100 + k.getDate();
    var fx = (DB.fx || []).filter(function (f) { return f[0] >= today && (f[1] === a || f[2] === a) && (b == null || f[1] === b || f[2] === b); });
    var who = b == null ? '«' + esc(nm(a)) + '»' : '«' + esc(nm(a)) + '» і «' + esc(nm(b)) + '»';
    if (!fx.length) return '<p>У нашому розкладі немає найближчих матчів ' + who + '. Ми знаємо календар УПЛ і п’яти топ-ліг Європи; кубки, єврокубки й матчі збірних — поки ні.</p>';
    var when = function (f) { var d = String(f[0]), dt = new Date(+d.slice(0, 4), +d.slice(4, 6) - 1, +d.slice(6)); return fmt(f[0]) + ' (' + WD[dt.getDay()] + ')' + (f[3] ? ', ' + f[3] : ''); };
    var f0 = fx[0];
    var rows = fx.slice(0, 6).map(function (f) {
      return '<tr><td>' + when(f) + '</td><td class="r">' + ln(f[1]) + '</td><td class="c">–</td><td>' + ln(f[2]) + '</td><td class="note">' + esc(DB.c[f[4]] || '') + (f[5] ? ', ' + f[5] + '-й тур' : '') + '</td></tr>';
    }).join('');
    return '<p class="ans-h">' + (b == null ? 'Наступний матч ' : 'Наступна зустріч ') + who + ': ' + when(f0) + ' — ' + ln(f0[1]) + ' — ' + ln(f0[2]) + (f0[3] ? '' : ' (час ще не оголошено)') + '.</p>' +
      '<div class="scroll"><table class="tbl"><tbody>' + rows + '</tbody></table></div><p class="note">Час київський. Розклад може змінитися — дати переносять ліги й телевізійники.</p>';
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
    var lq = lgOf(norm(q));
    var comp = /збірн/.test(norm(q)) ? f.comp : f.comp && f.comp.length === 1 ? f.comp : (lq ? [lq[0]] : [1]);
    var lname = (DB.lg || []).filter(function (x) { return x[0] === comp[0]; })[0];
    var cname = comp[0] >= DB.nt0 ? 'матчі збірних' : lname ? lname[2] : comp[0] === 0 ? 'чемпіонат СРСР' : 'чемпіонат України';
    var ms = DB.m.filter(function (m) { return comp.indexOf(m[5]) >= 0 && m[0] >= f.from && m[0] <= f.to; });
    if (!ms.length) return '<p>У базі немає матчів за цим запитом.</p>';
    var span = String(ms[0][0]).slice(0, 4) + '–' + String(ms[ms.length - 1][0]).slice(0, 4);
    var scope = cname + ', ' + (f.label.filter(function (x) { return !/чемпіонат|єврокуб|англ|іспан|італ|німеч|франц/i.test(x); }).join(', ') || span);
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

  // ---- players, scorers and titles: a second file (/assets/askp.json), loaded only for such questions ----
  var XP = null;
  function loadX(cb) {
    if (XP) return cb();
    fetch('/assets/askp.json?v=' + (VER)).then(function (r) { return r.json(); }).then(function (d) {
      XP = d;
      XP.words = d.p.map(function (p) { return norm(p[0]).split(/[\s\-]+/).filter(Boolean); });
      cb();
    }).catch(function () { cb(); });
  }
  function extraIntent(q) {
    var n = norm(q);
    if (/чемпіон|титул/.test(n) && !/ліг[аиі] чемпіон/.test(n)) return 'titles';
    if (/бомбардир|снайпер|голеадор|хто\s+(найбільше\s+|більше\s+)?забив|хто забива|як\S* гравц|найкращ\S* гравц/.test(n)) return 'scorers';
    if (/скільки\s+(голів|голи|мячів|матчів|ігор|разів забив)|голів у|голи у|забив|за збірну/.test(n)) return 'player';
    return null;
  }
  function findPlayer(n) {
    var toks = n.split(/\s+/).filter(function (t) { return t.length >= 4 && STOP.indexOf(t) < 0; });
    var best = null;
    for (var i = 0; i < XP.p.length; i++) {
      var ws = XP.words[i], hit = 0, sur = false;
      for (var k = 0; k < toks.length; k++) for (var j = 0; j < ws.length; j++) if (ws[j].length >= 3 && same(toks[k], ws[j])) { hit++; if (j === ws.length - 1) sur = true; }
      if (!hit || (hit === 1 && !sur)) continue;
      var p = XP.p[i], sc = hit * 100000 + p[2] * 10 + p[6];
      if (!best || sc > best.sc) best = { i: i, sc: sc };
    }
    return best ? best.i : null;
  }
  function plink(i) { var p = XP.p[i]; return p[1] ? '<a href="' + p[1] + '">' + esc(p[0]) + '</a>' : esc(p[0]); }
  function teamOf(id) { for (var k = 0; k < DB.t.length; k++) if (DB.t[k][0] === id) return k; return null; }
  function tlink(id) { var k = teamOf(id); return k == null ? esc(id) : ln(k); }
  function answerExtra(q, it) {
    var n = norm(q), P = parse(q), T = P.teams.filter(function (t) { return DB.t[t][5] !== 'nt'; }), lq = lgOf(n);
    var id = T.length ? DB.t[T[0]][0] : null;
    if (it === 'titles') {
      if (id && XP.titles) {
        var x = XP.titles[id], since = x ? XP.since[x.c] : null;
        if (!x) return '<p class="ans-h">' + ln(T[0]) + ': жодного чемпіонства за роки в нашій базі.</p><p class="note">УПЛ — з 1992, АПЛ — з 1992/93, Ла Ліга, Серія A, Бундесліга і Ліга 1 — з 1995/96.</p>';
        return '<p class="ans-h">' + ln(T[0]) + ' — чемпіон ' + esc(XP.lgname[x.c]) + ' <b>' + x.s.length + '</b> ' + pl(x.s.length, 'раз', 'рази', 'разів') + (x.c === 'upl' ? '' : ' (з ' + esc(since) + ')') + '.</p><p>' + x.s.map(esc).join(', ') + '.</p>';
      }
      var code = lq ? lq[3] : 'upl';
      var cnt = {};
      Object.keys(XP.titles).forEach(function (t) { if (XP.titles[t].c === code) cnt[t] = XP.titles[t].s; });
      var rows = Object.keys(cnt).sort(function (a, b) { return cnt[b].length - cnt[a].length; });
      if (!rows.length) return null;
      return '<p class="ans-h">Чемпіони ' + esc(XP.lgname[code]) + (code === 'upl' ? ' з 1992 року' : ' з ' + esc(XP.since[code])) + '</p><div class="scroll"><table class="tbl"><thead><tr><th>Клуб</th><th class="n">Титули</th><th>Сезони</th></tr></thead><tbody>' +
        rows.map(function (t) { return '<tr><td>' + tlink(t) + '</td><td class="n b">' + cnt[t].length + '</td><td class="note">' + cnt[t].map(esc).join(', ') + '</td></tr>'; }).join('') + '</tbody></table></div>';
    }
    if (it === 'scorers') {
      if (id && XP.club[id]) {
        return '<p class="ans-h">Найкращі бомбардири ' + ln(T[0]) + ' в УПЛ (' + esc(XP.span) + ')</p><div class="scroll"><table class="tbl"><thead><tr><th class="n">#</th><th>Гравець</th><th class="n">Голи</th></tr></thead><tbody>' +
          XP.club[id].map(function (r, k) { return '<tr><td class="n">' + (k + 1) + '</td><td>' + plink(r[0]) + '</td><td class="n b">' + r[1] + '</td></tr>'; }).join('') +
          '</tbody></table></div><p class="note">За протоколами матчів upl.ua, без автоголів. Раніші сезони протоколів не мають.</p>';
      }
      var code2 = lq ? lq[3] : null;
      var L = code2 && XP.lsc[code2];
      if (L) {
        var rs = L.rows.filter(function (r) { return !id || r[1] === id; });
        if (!rs.length) return null;
        return '<p class="ans-h">Бомбардири ' + (id ? ln(T[0]) + ', ' : '') + esc(XP.lgname[code2]) + ' — поточний сезон' + (L.asof ? ' (станом на ' + esc(L.asof) + ')' : '') + '</p><div class="scroll"><table class="tbl"><thead><tr><th>Гравець</th><th>Клуб</th><th class="n">Голи</th></tr></thead><tbody>' +
          rs.map(function (r) { return '<tr><td>' + esc(r[0]) + '</td><td>' + (r[1] ? tlink(r[1]) : '') + '</td><td class="n b">' + r[2] + '</td></tr>'; }).join('') + '</tbody></table></div><p class="note">Джерело: Вікіпедія (CC BY-SA).</p>';
      }
      if (code2 || id) return null;
      var all = /усі|всі|всю|історі|за весь|за всі|рекорд/.test(n);
      var list = all ? XP.p.map(function (p, i) { return [i, p[2]]; }).filter(function (r) { return r[1] > 0; }).sort(function (a, b) { return b[1] - a[1]; }).slice(0, 15) : XP.upl;
      return '<p class="ans-h">Бомбардири УПЛ — ' + (all ? 'усі сезони з протоколами (' + esc(XP.span) + ')' : 'сезон ' + esc(XP.cur)) + '</p><div class="scroll"><table class="tbl"><thead><tr><th class="n">#</th><th>Гравець</th><th>Клуб</th><th class="n">Голи</th></tr></thead><tbody>' +
        list.map(function (r, k) { var p = XP.p[r[0]]; return '<tr><td class="n">' + (k + 1) + '</td><td>' + plink(r[0]) + '</td><td>' + (p[4] ? tlink(p[4]) : '') + '</td><td class="n b">' + r[1] + '</td></tr>'; }).join('') +
        '</tbody></table></div><p class="note">За протоколами матчів upl.ua, без автоголів. Хочете за всі роки — додайте «за всі сезони».</p>';
    }
    if (it === 'player') {
      var i = findPlayer(n);
      if (i == null) return null;
      var p = XP.p[i], bits = [];
      if (p[2]) bits.push('<b>' + p[2] + '</b> ' + pl(p[2], 'гол', 'голи', 'голів') + ' в УПЛ' + (p[3] ? ' (' + p[3] + ' з пенальті)' : '') + ' за протоколами ' + esc(XP.span) + (p[4] ? ', останній клуб — ' + tlink(p[4]) : ''));
      if (p[6]) bits.push('<b>' + p[6] + '</b> ' + pl(p[6], 'матч', 'матчі', 'матчів') + ' і <b>' + p[7] + '</b> ' + pl(p[7], 'гол', 'голи', 'голів') + ' за збірну');
      if (!bits.length) return null;
      return '<p class="ans-h">' + plink(i) + '</p><ul class="rank">' + bits.map(function (b) { return '<li>' + b + '</li>'; }).join('') + '</ul><p class="note">Голи в УПЛ — з протоколів upl.ua; матчі за збірну — Wikidata (CC0). Голи за кордоном у клубах поки не рахуємо.</p>';
    }
    return null;
  }

  function run(q) {
    if (!q.trim()) return;
    load(function () {
      var xi = extraIntent(q);
      if (xi) return loadX(function () {
        var h = XP && answerExtra(q, xi);
        if (h) { out.hidden = false; out.innerHTML = h + FOOT; } else normal(q);
      });
      normal(q);
    });
  }
  function normal(q) {
    {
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
    }
  }
  function expandAll(q) {
    // re-render the same answer with every match listed
    var old = table;
    table = function (ms) { return old(ms, ms.length); };
    out.innerHTML = answer(q) + FOOT;
    table = old;
  }
  // ---- engine for the chat: one query in our words → the same HTML answer + its plain text (what the AI may quote) ----
  function plain(html) {
    var d = document.createElement('div');
    d.innerHTML = html;
    d.querySelectorAll('br').forEach(function (x) { x.replaceWith('\n'); });
    d.querySelectorAll('td, th').forEach(function (x) { x.appendChild(document.createTextNode(' | ')); });
    d.querySelectorAll('tr').forEach(function (tr, i) { if (i > 16) tr.remove(); });
    d.querySelectorAll('p, li, tr, h2, h3').forEach(function (x) { x.appendChild(document.createTextNode('\n')); });
    return d.textContent.replace(/[ \t]+/g, ' ').replace(/\n\s*/g, '\n').trim().slice(0, 3500);
  }
  window.wisEngine = {
    query: function (q) {
      return new Promise(function (resolve) {
        load(function () {
          var done = function (h) { resolve({ html: h, text: plain(h) }); };
          var xi = extraIntent(q);
          if (xi) return loadX(function () { var h = XP && answerExtra(q, xi); done(h || answer(q)); });
          done(answer(q));
        });
      });
    },
  };
  if (!form) return;
  form.addEventListener('submit', function (ev) { ev.preventDefault(); run(input.value); });
  document.querySelectorAll('.ask-card .ex, .ask-hero .ex').forEach(function (b) {
    b.addEventListener('click', function () { input.value = b.textContent; run(b.textContent); });
  });
})();
