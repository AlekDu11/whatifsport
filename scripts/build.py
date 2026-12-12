"""WhatIfSpot — static site generator (Python stdlib only; Vercel runs it on every deploy).

Reads data/teams.json, data/matches.json, data/names_uk.json and writes the site into dist/.
Run locally:  python3 scripts/build.py
"""
import html
import os
import json
import shutil
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / 'dist'
# Until the own domain is connected the site lives on *.vercel.app and must stay out of Google:
# set Vercel env SITE_URL=https://<domain> and SITE_INDEX=1 only after the domain is live.
SITE = os.environ.get('SITE_URL') or ('https://' + os.environ['VERCEL_PROJECT_PRODUCTION_URL'] if os.environ.get('VERCEL_PROJECT_PRODUCTION_URL') else 'https://whatifsport.vercel.app')
OPEN = os.environ.get('SITE_INDEX') == '1'
INDEX_MIN = 200                      # a team page is indexable from this many matches (grow the index slowly)

TEAMS = json.loads((ROOT / 'data/teams.json').read_text())
DATA = json.loads((ROOT / 'data/matches.json').read_text())
_fresh = ROOT / 'data/fresh.json'
if _fresh.exists():                  # matches after the archive, added daily by scripts/fetch_fresh.py
    FR = json.loads(_fresh.read_text())
    _have = {(m[0], m[1], m[2]) for m in DATA['matches']}
    DATA['matches'] += [m for m in FR['matches'] if (m[0], m[1], m[2]) not in _have]
    DATA['matches'].sort(key=lambda m: m[0])
    DATA['foreign'].update(FR.get('foreign', {}))
    DATA['last_match'] = DATA['matches'][-1][0]
NAMES = json.loads((ROOT / 'data/names_uk.json').read_text())
T = {t['id']: t for t in TEAMS}
_fx = ROOT / 'data/fixtures.json'
TODAY = date.today().isoformat()
# upcoming matches from the official calendar (updated daily); keep only today and later at build time
FIXTURES = [m for m in json.loads(_fx.read_text())['matches'] if m[0] >= TODAY] if _fx.exists() else []
WEEKDAYS = ['пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'нд']
F = DATA['foreign']

COMP_UK = {'ussr': 'Чемпіонат СРСР', 'upl': 'Чемпіонат України', 'ucl': 'Ліга чемпіонів / Кубок чемпіонів',
           'uel': 'Ліга Європи / Кубок УЄФА', 'uecl': 'Ліга конференцій', 'uitc': 'Кубок Інтертото', 'usc': 'Суперкубок УЄФА'}
LEAGUE = ('ussr', 'upl')
MONTHS = ['січня', 'лютого', 'березня', 'квітня', 'травня', 'червня', 'липня', 'серпня', 'вересня', 'жовтня', 'листопада', 'грудня']
e = html.escape


# ---------- helpers ----------
def num(n):
    return f'{n:,}'.replace(',', ' ')


def dec(x, d=1):
    return f'{x:.{d}f}'.replace('.', ',')


def plural(n, one, few, many):
    n = abs(n)
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def pct(a, b):
    return dec(a / b * 100) + '%' if b else '—'


def day(s):
    y, m, d = s.split('-')
    return f'{int(d)} {MONTHS[int(m) - 1]} {y}'


def name(tid):
    if tid in T:
        return T[tid]['uk']
    en, c = F[tid]
    return NAMES['clubs'].get(en, en)


def country(tid):
    if tid in T:
        return 'Україна'
    c = F[tid][1]
    return NAMES['countries'].get(c, c.replace('-', ' ').title()) if c else ''


def link(tid):
    if tid in T:
        return f'<a href="/team/{tid}/">{e(name(tid))}</a>'
    c = country(tid)
    return e(name(tid)) + (f' <span class="note">({e(c)})</span>' if c else '')


def season(dt, comp):
    y, m = int(dt[:4]), int(dt[5:7])
    if comp == 'ussr' or dt < '1992-07-01':
        return str(y), float(y)
    s = y if m >= 7 else y - 1
    return f'{s}/{str(s + 1)[2:]}', s + 0.75


# ---------- per-team statistics ----------
def team_stats(tid):
    ms = []
    for dt, h, a, gh, ga, c in DATA['matches']:
        if tid not in (h, a):
            continue
        home = h == tid
        gf, gag = (gh, ga) if home else (ga, gh)
        r = 'W' if gf > gag else 'D' if gf == gag else 'L'
        ms.append({'d': dt, 'home': home, 'opp': a if home else h, 'gf': gf, 'ga': gag, 'r': r, 'c': c})
    if not ms:
        return None
    S = {'ms': ms, 'n': len(ms)}
    for k in 'WDL':
        S[k] = sum(m['r'] == k for m in ms)
    S['gf'] = sum(m['gf'] for m in ms)
    S['ga'] = sum(m['ga'] for m in ms)
    # tournaments
    comps = defaultdict(lambda: {'n': 0, 'W': 0, 'D': 0, 'L': 0})
    for m in ms:
        comps[m['c']]['n'] += 1
        comps[m['c']][m['r']] += 1
    S['comps'] = sorted(comps.items(), key=lambda x: -x[1]['n'])
    # league seasons, points per game (3 for a win for every year)
    seas = defaultdict(lambda: {'n': 0, 'pts': 0, 'x': 0, 'W': 0, 'D': 0, 'L': 0, 'gf': 0, 'ga': 0})
    for m in ms:
        if m['c'] in LEAGUE:
            lab, x = season(m['d'], m['c'])
            s = seas[lab]
            s['n'] += 1
            s['pts'] += {'W': 3, 'D': 1, 'L': 0}[m['r']]
            s['x'] = x
            s[m['r']] += 1
            s['gf'] += m['gf']
            s['ga'] += m['ga']
    S['seasons'] = sorted(((k, v) for k, v in seas.items() if v['n'] >= 5), key=lambda x: x[1]['x'])
    # opponents
    opp = defaultdict(lambda: {'n': 0, 'W': 0, 'D': 0, 'L': 0})
    for m in ms:
        opp[m['opp']]['n'] += 1
        opp[m['opp']][m['r']] += 1
    S['opp'] = opp
    # home / away
    hm = [m for m in ms if m['home']]
    aw = [m for m in ms if not m['home']]
    S['home_w'] = (sum(m['r'] == 'W' for m in hm), len(hm))
    S['away_w'] = (sum(m['r'] == 'W' for m in aw), len(aw))
    # streaks in the league
    lg = [m for m in ms if m['c'] in LEAGUE]

    def run(cond, seq):
        best, cur, start, bs, be = 0, 0, None, None, None
        for m in seq:
            if cond(m):
                cur += 1
                start = start or m['d']
                if cur > best:
                    best, bs, be = cur, start, m['d']
            else:
                cur, start = 0, None
        return best, bs, be
    S['unbeaten'] = run(lambda m: m['r'] != 'L', lg)
    S['wins'] = run(lambda m: m['r'] == 'W', lg)
    S['winless'] = run(lambda m: m['r'] != 'W', lg)
    S['big'] = max(ms, key=lambda m: (m['gf'] - m['ga'], m['gf'], m['d']))
    return S


# ---------- page pieces ----------
def head(title, desc, path, index=True, extra=''):
    robots = '' if (index and OPEN) else '<meta name="robots" content="noindex,follow">'
    return f'''<!doctype html><html lang="uk"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title><meta name="description" content="{e(desc)}">
<link rel="canonical" href="{SITE}{path}">{robots}
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}"><meta property="og:type" content="website"><meta property="og:url" content="{SITE}{path}">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Unbounded:wght@700;800&family=Inter:wght@400;500;600;700&display=swap&subset=cyrillic" rel="stylesheet">
<link rel="stylesheet" href="/assets/style.css">{extra}</head><body><div class="wrap">
<nav class="top"><a class="logo" href="/">WhatIf<span>Spot</span></a>
<div class="links"><a href="/teams/">Команди</a><a href="/about/">Про дані</a></div></nav>'''


def foot():
    return f'''<footer>Дані: архів результатів <a href="https://github.com/schochastics/football-data">schochastics/football-data</a> (ліцензія ODC-By) і <a href="https://upl.ua/">офіційний календар УПЛ</a> для матчів після вересня 2025; останній матч у базі — {day(DATA["last_match"])}. Єврокубки після вересня 2025 поки не додані. Кубки України та СРСР поки не враховані. Очки в графіках — 3 за перемогу для всіх років.</footer></div></body></html>'''


def season_chart(S):
    ss = S['seasons']
    if len(ss) < 3:
        return ''
    xs = [v['x'] for _, v in ss]
    x0, x1 = min(xs), max(xs)
    W, H, L, R, TOP, BOT = 1000, 272, 44, 40, 40, 240
    X = lambda x: L + (x - x0) / ((x1 - x0) or 1) * (W - L - R)
    Y = lambda v: BOT - v / 3 * (BOT - TOP)
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Очки за гру в чемпіонаті по сезонах">']
    for v in (1, 2, 3):
        out.append(f'<line x1="{L}" y1="{Y(v):.0f}" x2="{W - R}" y2="{Y(v):.0f}" stroke="#262D38"/>'
                   f'<text x="6" y="{Y(v) + 4:.0f}" fill="#8B95A3" font-size="12">{v},0</text>')
    out.append(f'<line x1="{L}" y1="{BOT}" x2="{W - R}" y2="{BOT}" stroke="#3A4350"/>')
    upl = [v['x'] for k, v in ss if '/' in k or k == '1992']
    if upl and min(upl) > x0:
        ux = X(min(upl) - 0.25)
        out.append(f'<rect x="{ux:.0f}" y="24" width="{W - R - ux:.0f}" height="{BOT - 24}" fill="#C6F432" fill-opacity="0.06"/>'
                   f'<text x="{ux + 8:.0f}" y="16" fill="#C6F432" font-size="12">Чемпіонат України</text>'
                   f'<text x="{L + 8}" y="16" fill="#8B95A3" font-size="12">Чемпіонат СРСР</text>')
    seg, prev = [], None
    segs = []
    for k, v in ss:
        if prev is not None and v['x'] - prev > 1.6:
            segs.append(seg)
            seg = []
        seg.append((X(v['x']), Y(v['pts'] / v['n'])))
        prev = v['x']
    segs.append(seg)
    for s in segs:
        pts = ' '.join(f'{a:.0f},{b:.0f}' for a, b in s)
        out.append(f'<polyline points="{pts}" fill="none" stroke="#E8ECF1" stroke-width="2" stroke-linejoin="round"/>')
    best = max(ss, key=lambda kv: kv[1]['pts'] / kv[1]['n'])
    worst = min(ss, key=lambda kv: kv[1]['pts'] / kv[1]['n'])
    for (k, v), col, dy in ((best, '#C6F432', -10), (worst, '#FF8A5C', 18)):
        cx, cy = X(v['x']), Y(v['pts'] / v['n'])
        if dy < 0 and cy - 12 < 30:
            dy = 20
        if dy > 0 and cy > BOT - 24:
            dy = -10
        anchor = 'end' if cx > W - 200 else 'start'
        tx = cx - 8 if anchor == 'end' else cx + 8
        out.append(f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="5" fill="{col}"/>'
                   f'<text x="{tx:.0f}" y="{cy + dy:.0f}" fill="{col}" font-size="12" text-anchor="{anchor}">{e(k)} · {dec(v["pts"] / v["n"], 2)}</text>')
    step = 10 if x1 - x0 > 25 else 5 if x1 - x0 > 8 else 1
    for yr in range(int(x0 // step * step + step), int(x1) + 1, step):
        out.append(f'<text x="{X(yr):.0f}" y="{H - 6}" fill="#8B95A3" font-size="12" text-anchor="middle">{yr}</text>')
    out.append('</svg>')
    return ''.join(out)


def facts(S, tid):
    F_ = []
    n, bs, be = S['unbeaten']
    if n >= 8:
        F_.append(('Рекорд', f'{n} {plural(n, "матч", "матчі", "матчів")} чемпіонату поспіль без поразок — з {day(bs)} по {day(be)}'))
    hw, hn = S['home_w']
    aw, an = S['away_w']
    if hn >= 20 and an >= 20:
        F_.append(('Дім і виїзд', f'Вдома виграє {pct(hw, hn)} матчів, на виїзді — {pct(aw, an)}'))
    cand = [(k, v) for k, v in S['opp'].items() if v['n'] >= 10]
    if cand:
        k, v = min(cand, key=lambda kv: (kv[1]['W'] / kv[1]['n'], -kv[1]['n']))
        F_.append(('Незручний суперник', f'{name(k)}: {v["W"]} {plural(v["W"], "перемога", "перемоги", "перемог")} у {v["n"]} {plural(v["n"], "матчі", "матчах", "матчах")} ({pct(v["W"], v["n"])})', True))
    b = S['big']
    if b['gf'] - b['ga'] >= 3:
        F_.append(('Найбільша перемога', f'{b["gf"]}:{b["ga"]} над «{name(b["opp"])}», {day(b["d"])}'))
    ss = [kv for kv in S['seasons'] if kv[1]['n'] >= 10]
    if ss:
        k, v = max(ss, key=lambda kv: kv[1]['pts'] / kv[1]['n'])
        F_.append(('Найкращий сезон', f'{k}: {dec(v["pts"] / v["n"], 2)} очка за гру, {v["W"]}–{v["D"]}–{v["L"]}'))
    n, bs, be = S['wins']
    if n >= 6:
        F_.append(('Серія перемог', f'{n} {plural(n, "перемога", "перемоги", "перемог")} у чемпіонаті поспіль — з {day(bs)} по {day(be)}'))
    out = []
    for f in F_[:4]:
        bad = ' bad' if len(f) > 2 else ''
        out.append(f'<div class="card fact"><div class="tag{bad}">{e(f[0])}</div><p>{e(f[1])}</p></div>')
    return ''.join(out)


H2H = None


def h2h(a, b):
    """All-time record of team a against team b: (matches, a wins, draws, b wins)."""
    global H2H
    if H2H is None:
        H2H = defaultdict(lambda: [0, 0, 0, 0])
        for _, h, w, gh, ga, _c in DATA['matches']:
            for x, y, gx, gy in ((h, w, gh, ga), (w, h, ga, gh)):
                r = H2H[(x, y)]
                r[0] += 1
                r[1 if gx > gy else 2 if gx == gy else 3] += 1
    return tuple(H2H.get((a, b), (0, 0, 0, 0)))


def when(d, t):
    wd = WEEKDAYS[date.fromisoformat(d).weekday()]
    return f'{wd}, {day(d)[:-5]}' + (f', {t}' if t else '')


def h2h_line(a, b):
    n, w, d_, l = h2h(a, b)
    if not n:
        return 'перша зустріч в історії'
    return f'{n} {plural(n, "матч", "матчі", "матчів")} в історії: {w}–{d_}–{l}'


def fixtures_block(tid):
    rows = [m for m in FIXTURES if tid in (m[2], m[3])][:5]
    if not rows:
        return ''
    li = []
    for d, t, h, w, rnd, _c in rows:
        home = h == tid
        opp = w if home else h
        li.append(f'<tr><td>{e(when(d, t))}</td><td>{link(opp)}</td><td>{"вдома" if home else "у гостях"}</td>'
                  f'<td class="note">{e(h2h_line(tid, opp))}</td><td class="note">{rnd} тур</td></tr>')
    return (f'<section class="card"><h2 class="h">Наступні матчі</h2><div class="scroll"><table><thead><tr><th>Коли</th><th>Суперник</th><th>Де</th>'
            f'<th>Історія очних зустрічей (В–Н–П)</th><th>Тур</th></tr></thead><tbody>{"".join(li)}</tbody></table></div>'
            f'<div class="note" style="margin-top:8px">Розклад — з офіційного календаря УПЛ, час київський. Оновлюється щодня.</div></section>')


def team_page(tid, S, index):
    t = T[tid]
    first, last = S['ms'][0]['d'], S['ms'][-1]['d']
    title = f'{t["uk"]}: статистика за всю історію — {num(S["n"])} матчів, суперники, рекорди | WhatIfSpot'
    desc = (f'{t["uk"]} у цифрах з {first[:4]} року: {num(S["W"])} перемог, {num(S["D"])} нічиїх, {num(S["L"])} поразок, '
            f'голи {num(S["gf"])}:{num(S["ga"])}. Сезони, найчастіші суперники, рекорди й серії.')
    ld = {'@context': 'https://schema.org', '@graph': [
        {'@type': 'SportsTeam', 'name': t['uk'], 'alternateName': t['en'], 'sport': 'Football',
         'location': {'@type': 'Place', 'name': t['city'] + ', Україна'}, 'url': f'{SITE}/team/{tid}/'},
        {'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'WhatIfSpot', 'item': SITE + '/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'Команди', 'item': SITE + '/teams/'},
            {'@type': 'ListItem', 'position': 3, 'name': t['uk'], 'item': f'{SITE}/team/{tid}/'}]}]}
    extra = '<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False) + '</script>'
    p = [head(title, desc, f'/team/{tid}/', index, extra)]
    p.append(f'<div class="crumbs"><a href="/">Головна</a> · <a href="/teams/">Команди</a> · {e(t["uk"])}</div>')
    note = f'<div class="note" style="margin-top:6px">{e(t["note"])}</div>' if t.get('note') else ''
    p.append(f'''<section style="padding-top:12px"><h1 class="h">{e(t["uk"])}</h1>
<div class="sub">{e(t["city"])}, Україна · у базі з {day(first)} · {num(S["n"])} матчів: чемпіонати СРСР і України, єврокубки</div>{note}</section>
<section class="grid tiles">
<div class="card tile"><div class="k">Перемоги</div><div class="v w">{num(S["W"])}</div><div class="s">{pct(S["W"], S["n"])} матчів</div></div>
<div class="card tile"><div class="k">Нічиї</div><div class="v">{num(S["D"])}</div><div class="s">{pct(S["D"], S["n"])} матчів</div></div>
<div class="card tile"><div class="k">Поразки</div><div class="v l">{num(S["L"])}</div><div class="s">{pct(S["L"], S["n"])} матчів</div></div>
<div class="card tile"><div class="k">Голи</div><div class="v">{num(S["gf"])} : {num(S["ga"])}</div><div class="s">забито : пропущено</div></div>
</section>''')
    fx = facts(S, tid)
    if fx:
        p.append(f'<section><h2 class="h">Помітили в даних</h2><div class="grid">{fx}</div></section>')
    p.append(fixtures_block(tid))
    ch = season_chart(S)
    if ch:
        p.append(f'<section class="card chart"><h2 class="h">Сила по роках: очки за гру в чемпіонаті</h2>{ch}'
                 f'<div class="note">Кожна точка — сезон чемпіонату. 3 очки за перемогу для всіх років, щоб епохи можна було порівнювати.</div></section>')
    # last 10 form + recent matches
    last10 = S['ms'][-10:]
    form = ''.join(f'<span class="{m["r"]}" title="{e(day(m["d"]))}: {e(name(m["opp"]))} {m["gf"]}:{m["ga"]}">{ {"W": "В", "D": "Н", "L": "П"}[m["r"]]}</span>' for m in last10)
    rows = ''.join(f'<tr><td>{e(day(m["d"]))}</td><td>{link(m["opp"])}</td><td>{"вдома" if m["home"] else "у гостях"}</td>'
                   f'<td class="n res-{m["r"]}">{m["gf"]}:{m["ga"]}</td><td class="note">{e(COMP_UK[m["c"]])}</td></tr>' for m in reversed(S['ms'][-12:]))
    p.append(f'''<section class="card"><h2 class="h">Останні матчі в базі</h2><div class="form" aria-label="Форма в останніх 10 матчах">{form}</div>
<div class="scroll" style="margin-top:12px"><table><thead><tr><th>Дата</th><th>Суперник</th><th>Де</th><th class="n">Рахунок</th><th>Турнір</th></tr></thead><tbody>{rows}</tbody></table></div></section>''')
    comps = ''.join(f'<tr><td>{e(COMP_UK[c])}</td><td class="n">{num(v["n"])}</td><td class="n">{num(v["W"])}</td><td class="n">{num(v["D"])}</td><td class="n">{num(v["L"])}</td></tr>' for c, v in S['comps'])
    top = sorted(S['opp'].items(), key=lambda kv: -kv[1]['n'])[:10]
    opp = ''.join(f'<tr><td>{link(k)}</td><td class="n">{v["n"]}</td><td class="n">{v["W"]}–{v["D"]}–{v["L"]}</td><td class="n">{pct(v["W"], v["n"])}</td></tr>' for k, v in top)
    p.append(f'''<section class="two">
<div class="card"><h2 class="h">Турніри</h2><div class="scroll"><table><thead><tr><th>Турнір</th><th class="n">Матчі</th><th class="n">В</th><th class="n">Н</th><th class="n">П</th></tr></thead><tbody>{comps}</tbody></table></div></div>
<div class="card"><h2 class="h">Найчастіші суперники</h2><div class="scroll"><table><thead><tr><th>Суперник</th><th class="n">Матчі</th><th class="n">В–Н–П</th><th class="n">% перемог</th></tr></thead><tbody>{opp}</tbody></table></div></div>
</section>''')
    def srow(k, v):
        return (f'<tr><td>{e(k)}</td><td class="n">{v["n"]}</td><td class="n">{v["W"]}–{v["D"]}–{v["L"]}</td>'
                f'<td class="n">{v["gf"]}:{v["ga"]}</td><td class="n">{dec(v["pts"] / v["n"], 2)}</td></tr>')
    thead = '<thead><tr><th>Сезон</th><th class="n">Матчі</th><th class="n">В–Н–П</th><th class="n">Голи</th><th class="n">Очки за гру</th></tr></thead>'
    is_ua = lambda k: '/' in k or k == '1992'
    ua = ''.join(srow(k, v) for k, v in reversed(S['seasons']) if is_ua(k))
    su = ''.join(srow(k, v) for k, v in reversed(S['seasons']) if not is_ua(k))
    block = ''
    if ua:
        block += f'<h3 class="note" style="margin:4px 0">Чемпіонат України</h3><div class="scroll"><table>{thead}<tbody>{ua}</tbody></table></div>'
    if su:
        nsu = sum(1 for k, _ in S['seasons'] if not is_ua(k))
        inner = f'<div class="scroll"><table>{thead}<tbody>{su}</tbody></table></div>'
        block += (f'<details style="margin-top:14px"><summary style="cursor:pointer;color:var(--acc)">Чемпіонат СРСР — {nsu} {plural(nsu, "сезон", "сезони", "сезонів")}</summary>{inner}</details>'
                  if ua else f'<h3 class="note" style="margin:4px 0">Чемпіонат СРСР</h3>{inner}')
    if block:
        p.append(f'<section class="card"><h2 class="h">Усі сезони в чемпіонаті</h2>{block}</section>')
    p.append(f'''<section class="card"><h2 class="h">Спитай про {e(t["uk"])}</h2>
<form class="ask" onsubmit="return false"><label class="sr" for="q">Питання</label><input id="q" placeholder="Наприклад: як грали проти Шахтаря після 2014 року?" disabled><button type="button" disabled>Скоро</button></form>
<div class="note" style="margin-top:10px">ШІ-відповіді на будь-які питання з графіком і списком матчів — у розробці.</div></section>''')
    p.append(foot())
    return '\n'.join(p)


def home_page(stats, idx):
    top = sorted(stats, key=lambda k: -stats[k]['n'])
    cards = ''.join(f'<a class="t" href="/team/{k}/"><b>{e(T[k]["uk"])}</b><small>{num(stats[k]["n"])} {plural(stats[k]["n"], "матч", "матчі", "матчів")} · з {stats[k]["ms"][0]["d"][:4]}</small></a>' for k in top[:12])
    picks = []
    for k in top[:6]:
        S = stats[k]
        n, bs, be = S['unbeaten']
        picks.append(f'<div class="card fact"><div class="tag">{e(T[k]["uk"])}</div><p>{n} {plural(n, "матч", "матчі", "матчів")} чемпіонату поспіль без поразок ({bs[:4] if bs[:4] == be[:4] else bs[:4] + "–" + be[:4]})</p><a href="/team/{k}/" style="font-size:14px;font-weight:600">Сторінка команди →</a></div>')
    nxt = ''
    if FIXTURES:
        rnd = FIXTURES[0][4]
        games = [m for m in FIXTURES if m[4] == rnd][:8]
        rows = ''.join(f'<tr><td>{e(when(d, t))}</td><td>{link(h)} — {link(w)}</td><td class="note">{e(h2h_line(h, w))}</td></tr>' for d, t, h, w, _r, _c in games)
        nxt = (f'<section class="card"><h2 class="h">Найближчий тур УПЛ · {rnd} тур</h2><div class="scroll"><table><thead><tr><th>Коли</th><th>Матч</th>'
               f'<th>Історія очних зустрічей (В–Н–П господарів)</th></tr></thead><tbody>{rows}</tbody></table></div></section>')
    total = len(DATA['matches'])
    desc = f'Історія українського футболу в цифрах: {num(total)} матчів з 1936 року, {len(stats)} клубів, сезони, суперники, рекорди й серії.'
    p = [head('WhatIfSpot — історія українського футболу в цифрах і графіках', desc, '/')]
    p.append(f'''<section class="hero"><h1 class="h">Український футбол у цифрах</h1>
<p>{num(total)} матчів українських клубів з 1936 року: чемпіонати СРСР і України, єврокубки. Кожна команда — з графіками, рекордами й суперниками.</p></section>
<section class="card"><h2 class="h">Спитай про футбол що завгодно</h2>
<form class="ask" onsubmit="return false"><label class="sr" for="q">Питання</label><input id="q" placeholder="Наприклад: хто найнезручніший суперник для Динамо?" disabled><button type="button" disabled>Скоро</button></form>
<div class="chips"><span>Динамо проти Шахтаря на виїзді</span><span>Найдовші серії без поразок</span><span>Що якби за перемогу давали 2 очки?</span></div></section>
{nxt}
<section><h2 class="h">Помітили в даних</h2><div class="grid">{"".join(picks[:3])}</div></section>
<section class="teams"><h2 class="h">Команди</h2><div class="grid">{cards}</div><p><a href="/teams/">Усі {len(stats)} команд →</a></p></section>''')
    p.append(foot())
    return '\n'.join(p)


def teams_page(stats):
    top = sorted(stats, key=lambda k: -stats[k]['n'])
    rows = ''.join(f'<tr><td><a href="/team/{k}/">{e(T[k]["uk"])}</a></td><td>{e(T[k]["city"])}</td><td class="n">{num(stats[k]["n"])}</td>'
                   f'<td class="n">{stats[k]["W"]}–{stats[k]["D"]}–{stats[k]["L"]}</td><td class="n">{stats[k]["ms"][0]["d"][:4]}–{stats[k]["ms"][-1]["d"][:4]}</td></tr>' for k in top)
    p = [head('Українські футбольні клуби: статистика всіх команд | WhatIfSpot',
              f'{len(stats)} українських клубів з матчами в чемпіонатах СРСР, України та єврокубках: кількість матчів, баланс, роки.', '/teams/')]
    p.append(f'''<div class="crumbs"><a href="/">Головна</a> · Команди</div><section style="padding-top:12px"><h1 class="h">Команди</h1>
<div class="sub">{len(stats)} українських клубів, від найбільшої кількості матчів у базі.</div></section>
<section class="card"><div class="scroll"><table><thead><tr><th>Команда</th><th>Місто</th><th class="n">Матчі</th><th class="n">В–Н–П</th><th class="n">Роки</th></tr></thead><tbody>{rows}</tbody></table></div></section>''')
    p.append(foot())
    return '\n'.join(p)


def about_page():
    p = [head('Про дані WhatIfSpot: звідки цифри і як ми їх рахуємо', 'Джерело даних, що враховано, що ні, і як рахуються очки, серії та рекорди на WhatIfSpot.', '/about/')]
    p.append(f'''<div class="crumbs"><a href="/">Головна</a> · Про дані</div><section style="padding-top:12px"><h1 class="h">Про дані</h1></section>
<section class="card"><p>Усі цифри порахувані з відкритого архіву <a href="https://github.com/schochastics/football-data">schochastics/football-data</a> (ліцензія Open Data Commons Attribution). Ми беремо {num(len(DATA["matches"]))} матчів українських клубів: чемпіонат СРСР (1936–1991), чемпіонат України (з 1992) і єврокубки. Матчі чемпіонату України після вересня 2025 ми щодня беремо з <a href="https://upl.ua/">офіційного календаря УПЛ</a>. Останній матч у базі — {day(DATA["last_match"])}.</p>
<p><b>Що поки не враховано:</b> кубки України та СРСР, нижчі ліги, автори голів.</p>
<p><b>Очки.</b> Щоб порівнювати епохи, ми рахуємо 3 очки за перемогу для всіх років, хоча в СРСР давали 2.</p>
<p><b>Серії</b> рахуються лише в матчах чемпіонату, у порядку дат.</p>
<p><b>Назви клубів.</b> Клуби, що змінювали назву, показані під сучасною назвою. Деякі старі й нові клуби з однаковою назвою поки ведуться окремо, доки ми не перевіримо їхню історію.</p>
<p>Знайшли помилку? Напишіть нам — ми виправимо.</p></section>''')
    p.append(foot())
    return '\n'.join(p)


def write(path, text):
    f = DIST / path.strip('/') / 'index.html' if not path.endswith('.html') else DIST / path.strip('/')
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)


def main():
    if DIST.exists():
        shutil.rmtree(DIST)
    (DIST / 'assets').mkdir(parents=True)
    shutil.copy(ROOT / 'src/style.css', DIST / 'assets/style.css')
    stats = {}
    for t in TEAMS:
        S = team_stats(t['id'])
        if S:
            stats[t['id']] = S
    indexed = []
    for tid, S in stats.items():
        idx = S['n'] >= INDEX_MIN
        write(f'/team/{tid}/', team_page(tid, S, idx))
        if idx:
            indexed.append(f'/team/{tid}/')
    write('/', home_page(stats, indexed))
    write('/teams/', teams_page(stats))
    write('/about/', about_page())
    write('/404.html', head('Сторінку не знайдено | WhatIfSpot', '', '/404', False) +
          '<section class="hero"><h1 class="h">Такої сторінки немає</h1><p><a href="/">На головну</a> · <a href="/teams/">Усі команди</a></p></section>' + foot())
    urls = ['/', '/teams/', '/about/'] + sorted(indexed)
    today = date.today().isoformat()
    (DIST / 'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
                                      ''.join(f'<url><loc>{SITE}{u}</loc><lastmod>{today}</lastmod></url>\n' for u in urls) + '</urlset>\n')
    (DIST / 'robots.txt').write_text(f'User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n')
    print(f'{len(stats)} team pages ({len(indexed)} indexable), sitemap {len(urls)} URLs, site {SITE}, index {"ON" if OPEN else "OFF (preview)"}')


if __name__ == '__main__':
    main()
