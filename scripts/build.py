"""WhatIfSpot — static site generator (Python stdlib only; Vercel runs it on every deploy).

Reads data/*.json and writes the site into dist/:
  /                      home: current UPL table, next round, season leaders, blog, clubs
  /teams/                current UPL clubs first, then the archive
  /team/<id>/            club page: trophies, next matches, places by season, facts, opponents, seasons
  /league/upl/           Ukrainian Premier League: champions, title count, all-time table, seasons
  /league/upl/<yyyy-yy>/ one season: table, leaders, results by round, fixtures
  /league/ussr/          Ukrainian clubs in the Soviet Top League
  /blog/                 round reviews (written from the data) and articles
Run locally:  python3 scripts/build.py
"""
import html
import json
import sys
import os
import re
import shutil
import subprocess
import urllib.parse
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / 'dist'
# Until the own domain is connected the site lives on *.vercel.app and must stay out of Google:
# set Vercel env SITE_URL=https://<domain> and SITE_INDEX=1 only after the domain is live.
SITE = os.environ.get('SITE_URL') or ('https://' + os.environ['VERCEL_PROJECT_PRODUCTION_URL'] if os.environ.get('VERCEL_PROJECT_PRODUCTION_URL') else 'https://whatif-sport.com')       # the bot's and local builds use the domain too (covers print it)
OPEN = os.environ.get('SITE_INDEX') == '1'
# Google «Додати у вибране» (Preferred Sources) — only on our own indexed domain: a noindex vercel.app address is useless as a source.
GA_ID = 'G-NLNX6VX4LW'                 # Google Analytics 4, property «WhatIfSpot (whatif-sport.com)»
GA_JS = (f'<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script><script src="/assets/ga.js"></script>') if OPEN else ''
VA_JS = '<script defer src="/_vercel/insights/script.js"></script>' if OPEN else ''   # Vercel Web Analytics (no cookies; enabled in the project 14.12)
GFAV_JS = '<script async src="https://news.google.com/swg/js/v1/publisher.js"></script>' if OPEN else ''
GFAV = ('<div class="gfav"><span>Хочете бачити WhatIfSpot частіше в Google?</span><div google-favorites-btn data-theme="dark" data-lang="uk"></div></div>'
        if OPEN else '')
INDEX_MIN = 200                      # a team page is indexable from this many matches (grow the index slowly)
from zoneinfo import ZoneInfo
TODAY = datetime.now(ZoneInfo('Europe/Kyiv')).date().isoformat()   # the bot runs in UTC: a build after 21:00 UTC is already «tomorrow» in Kyiv
e = html.escape


def load(name, default=None):
    p = ROOT / 'data' / name
    return json.loads(p.read_text()) if p.exists() else default


TEAMS = load('teams.json')
T = {t['id']: t for t in TEAMS}
NAMES = load('names_uk.json')
DATA = load('matches.json')
# Archive fixes (found by review, Dec 2026):
# - the archive files Metalurh Donetsk's 1997–2003 seasons under its legal successor «Stal Kamianske» (merged in 2015);
# - a handful of stray «ussr» rows after 1991 (Arsenal Kyiv, Nyva Vinnytsia) are not Soviet league games.
for _m in DATA['matches']:
    for _i in (1, 2):
        if _m[_i] == 'stal-kamianske' and _m[0] < '2015-07-01':
            _m[_i] = 'metalurh-donetsk'
DATA['matches'] = [_m for _m in DATA['matches'] if not (_m[5] == 'ussr' and _m[0] >= '1992-01-01')]
FR = load('fresh.json', {})
STANDINGS = load('standings.json', {})
FIXTURES = [m for m in load('fixtures.json', {'matches': []})['matches'] if m[0] >= TODAY]
ROUNDS = FR.get('rounds', {})
POSTPONED = load('fixtures.json', {}).get('postponed', [])   # [[round, planned date or '', home, away]] — no new date yet
CLUBS = load('clubs.json', {})
_RJ = load('reports.json', {})
REP = {(r['d'], r['h'], r['a']): r for r in _RJ.get('matches', {}).values() if r.get('s')}
PEOPLE = _RJ.get('people', {})
COLORS = load('colors.json', {})   # main crest colour per club (scripts/crest_colors.py)


def _readable(hexc):
    """Lighten crest colours that would vanish on the dark background (e.g. navy, maroon)."""
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
    if lum >= 0.33:
        return hexc
    k = min(0.75, (0.33 - lum) / (1 - lum) + 0.12)
    r, g, b = (round(c + (255 - c) * k) for c in (r, g, b))
    return f'#{r:02x}{g:02x}{b:02x}'


COLORS = {k: _readable(v) for k, v in COLORS.items()}
NEWS = load('news.json', [])
import hashlib  # noqa: E402
FLAG_CODES = sorted(f.stem for f in (ROOT / 'src/flags').glob('*.svg')) if (ROOT / 'src/flags').exists() else []
# flags as CSS classes: <i class="fl fl-br"></i> is 25 bytes instead of an 85-byte <img> repeated thousands of times
FLAG_CSS = '\n/* flags (generated) */\n.fl{display:inline-block;width:19px;height:14px;vertical-align:-2px;border-radius:2px;background:center/cover no-repeat;box-shadow:0 0 0 1px rgba(255,255,255,.12)}.fl.f30{width:40px;height:30px;border-radius:4px}.fl.f12{width:16px;height:12px}\n' + ''.join(f'.fl-{c}{{background-image:url(/flags/{c}.svg)}}' for c in FLAG_CODES)
CSS_V = hashlib.md5(b''.join((ROOT / 'src' / f).read_bytes() for f in ('style.css', 'search.js', 'ask.js', 'chat.js')) + FLAG_CSS.encode()).hexdigest()[:8]   # cache-busting: new styles reach every browser at once


def season_of(dt, comp):
    """(label, start year as float) — UPL seasons run July–June, the USSR league by calendar year, spring 1992 apart."""
    y, m = int(dt[:4]), int(dt[5:7])
    if comp == 'ussr':
        return str(y), float(y)
    if dt < '1992-07-01':
        return '1992', 1992.0
    s = y if m >= 7 else y - 1
    return f'{s}/{str(s + 1)[2:]}', s + 0.75


def start_year(label):
    return int(label[:4]) + (0.75 if '/' in label else 0)


# upl.ua is the source of truth for the seasons it covers; the archive keeps everything older
if FR.get('matches'):
    frm = FR.get('from_season', 9999)
    DATA['matches'] = [m for m in DATA['matches'] if not (m[5] == 'upl' and season_of(m[0], 'upl')[1] >= frm)]
    have = {(m[0], m[1], m[2]) for m in DATA['matches']}
    DATA['matches'] += [m for m in FR['matches'] if (m[0], m[1], m[2]) not in have]
    DATA['foreign'].update(FR.get('foreign', {}))
DATA['matches'].sort(key=lambda m: m[0])
DATA['last_match'] = DATA['matches'][-1][0]
F = DATA['foreign']

# --- European cups 2025/26 → (owner 21.12): Wikipedia season articles via scripts/fetch_eurocups.py (data/eurocups.json),
# Ukrainian names from Wikidata (data/euro_names.json). Matches of Ukrainian clubs join DATA here, so club pages, h2h and
# «Спитай» get them like the archive's older cup games (the archive stops in August 2025).
sys.path.insert(0, str(ROOT / 'scripts'))
from fetch_eurocups import club_id  # noqa: E402
EU = load('eurocups.json', {'seasons': {}, 'clubs': {}})
# archive fixes found by comparing with engsoccerdata and Wikipedia (22.12)
for _m in DATA['matches']:
    if _m[0] == '2004-11-24' and _m[2] == 'shakhtar-donetsk' and (_m[3], _m[4]) == (3, 0):
        _m[3] = 4                                     # Milan 4:0 Shakhtar (Kaká, Crespo ×2, Shevchenko)
# History before 2025/26 (scripts/fetch_euro_history.py: engsoccerdata 1955–2011, openfootball 2011–2025): tournament
# pages only. Ukrainian clubs' own cup matches already come from the archive, so this is not merged into DATA.
EUH = load('eurocups_hist.json', {'seasons': {}, 'clubs': {}})
EUW = load('eurocups_wiki.json', {'seasons': {}, 'clubs': {}})      # scripts/fetch_euro_wiki_hist.py: every past season, with scorers
EU_ALL = {k: dict(v) for k, v in EUH['seasons'].items()}
EU_SRC = {}                                   # (season, code) → 'wiki' | 'hist'
for _k, _v in EUH['seasons'].items():
    for _c in _v:
        EU_SRC[(_k, _c)] = 'hist'
for _k, _v in EUW['seasons'].items():
    for _c, _ms in _v.items():
        _h = EUH['seasons'].get(_k, {}).get(_c, [])
        _hf = any(m[2] == 'f' for m in _h)
        # Wikipedia (scorers, times) wins when it has the final; rounds it lacks (often qualifying) come from the backup
        if not _h or (len(_ms) >= .9 * len(_h) and (any(m[2] == 'f' for m in _ms) or not _hf)):
            EU_ALL.setdefault(_k, {})[_c] = _ms
            EU_SRC[(_k, _c)] = 'wiki'
        elif any(m[2] == 'f' for m in _ms) and len(_ms) >= 20:
            _st = {m[2] for m in _ms}
            EU_ALL.setdefault(_k, {})[_c] = sorted(_ms + [m for m in _h if m[2] not in _st], key=lambda m: (m[0], m[1] or ''))
            EU_SRC[(_k, _c)] = 'wiki'
for _t, _v in EUW['clubs'].items():
    EU['clubs'].setdefault(_t, _v)
UCUP = load('ua_cup.json', {'seasons': {}, 'clubs': {}})          # Ukrainian Cup since 1992 (fetch_ua_cup.py)
for _k, _ms in UCUP['seasons'].items():
    EU_ALL.setdefault(_k, {})['ucup'] = _ms
    EU_SRC[(_k, 'ucup')] = 'wiki'
for _t, _v in UCUP['clubs'].items():
    EU['clubs'].setdefault(_t, _v)
for _k, _v in EU['seasons'].items():
    EU_ALL.setdefault(_k, {}).update(_v)
    for _c in _v:
        EU_SRC[(_k, _c)] = 'live'
EU['seasons_titles'] = {t for src in (EU['seasons'], EUW['seasons'], {k: {'ucup': v} for k, v in UCUP['seasons'].items()}) for c in src.values() for ms in c.values() for m in ms for t in (m[3], m[4])}
for _t, _v in EUH['clubs'].items():
    EU['clubs'].setdefault(_t, _v)
EUN = load('euro_names.json', {'clubs': {}, 'players': {}})
EU_OPEN = False                       # cup pages are noindex until the owner opens them (Search Console first)
UA_BY_EN = {t['en'].lower(): t['id'] for t in TEAMS if t.get('en')}
_uk_n = defaultdict(int)
for _t in EU['clubs']:
    _u = (EUN['clubs'].get(_t) or ['', ''])[0]
    if _u:
        _uk_n[_u] += 1


EU_UK_FIX = {'AEK Athens F.C.': 'АЕК Афіни', 'AEK Larnaca FC': 'АЕК Ларнака', 'Aris Thessaloniki F.C.': 'Аріс Салоніки', 'Aris Limassol FC': 'Аріс Лімасол'}


def eu_uk(title):
    """Ukrainian club name from Wikidata, unless two cup clubs share it (АЕК Афіни / АЕК Ларнака are both «АЕК» there)."""
    if title in EU_UK_FIX:
        return EU_UK_FIX[title]
    u = (EUN['clubs'].get(title) or ['', ''])[0]
    return u if u and _uk_n[u] == 1 else ''


def eu_ua(title):
    """Our UPL club id for a Wikipedia club article, or None."""
    lab, cc = EU['clubs'].get(title, [title, ''])
    if cc and cc != 'UKR':
        return None
    return UA_BY_EN.get(lab.lower()) or UA_BY_EN.get(re.sub(r'^(FC|SC|FK|NK) ', '', title).lower())


def _eu_merge():
    fn = {v[0].lower(): k for k, v in F.items()}
    have = {(m[0], x) for m in DATA['matches'] for x in (m[1], m[2]) if x in T}
    add = 0
    for _sk, comps in sorted(EU['seasons'].items()):
        for code, ms in comps.items():
            for m in ms:
                if m[5] is None:
                    continue
                h, a = eu_ua(m[3]), eu_ua(m[4])
                ua = h or a
                if not ua or (m[0], ua) in have:
                    continue

                def opp(title):
                    lab, _cc = EU['clubs'].get(title, [title, ''])
                    k = fn.get(lab.lower())
                    if not k:
                        k = 'w' + club_id(title, lab)[3:]
                        F[k] = [lab, '']
                        fn[lab.lower()] = k
                    uk = eu_uk(title)
                    if uk and lab not in NAMES['clubs']:
                        NAMES['clubs'][lab] = uk
                    return k
                DATA['matches'].append([m[0], h or opp(m[3]), a or opp(m[4]), m[5], m[6], code])
                have.add((m[0], ua))
                add += 1
    if add:
        DATA['matches'].sort(key=lambda m: m[0])
    return add


EU_ADDED = _eu_merge()
CUR = max((s for s in STANDINGS), default=None) or season_of(TODAY, 'upl')[0]

COMP_UK = {'ussr': 'Чемпіонат СРСР', 'upl': 'Чемпіонат України', 'ucl': 'Ліга чемпіонів / Кубок чемпіонів',
           'uel': 'Ліга Європи / Кубок УЄФА', 'uecl': 'Ліга конференцій', 'uitc': 'Кубок Інтертото', 'usc': 'Суперкубок УЄФА'}
COMP_URL = {'upl': '/league/upl/', 'ussr': '/league/ussr/'}
LEAGUE = ('ussr', 'upl')
MONTHS = ['січня', 'лютого', 'березня', 'квітня', 'травня', 'червня', 'липня', 'серпня', 'вересня', 'жовтня', 'листопада', 'грудня']
WEEKDAYS = ['пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'нд']
# official UPL champions for the seasons whose table we compute ourselves (before upl.ua's archive starts)
CHAMPIONS = {'1992': 'tavriya-simferopol', **{f'{y}/{str(y + 1)[2:]}': 'dynamo-kyiv' for y in range(1992, 2001)},
             '2001/02': 'shakhtar-donetsk', '2002/03': 'dynamo-kyiv', '2003/04': 'dynamo-kyiv', '2004/05': 'shakhtar-donetsk',
             '2005/06': 'shakhtar-donetsk', '2006/07': 'dynamo-kyiv', '2007/08': 'shakhtar-donetsk', '2008/09': 'dynamo-kyiv',
             **{f'{y}/{str(y + 1)[2:]}': 'shakhtar-donetsk' for y in range(2009, 2014)}, '2014/15': 'dynamo-kyiv'}
UNFINISHED = {'2021/22': 'Сезон зупинено через повномасштабне вторгнення Росії; чемпіона не визначали.'}


# ---------- formatting ----------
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


def day(s, year=True):
    y, m, d = s.split('-')
    return f'{int(d)} {MONTHS[int(m) - 1]}' + (f' {y}' if year else '')


def when(d, t=''):
    return f'{WEEKDAYS[date.fromisoformat(d).weekday()]}, {day(d, False)}' + (f', {t}' if t else '')


def slug_season(label):
    return label.replace('/', '-')


def name(tid):
    if tid in T:
        return T[tid]['uk']
    en, _c = F[tid]
    return NAMES['clubs'].get(en, en)


def country(tid):
    if tid in T:
        return 'Україна'
    c = F[tid][1]
    return NAMES['countries'].get(c, c.replace('-', ' ').title()) if c else ''


LOGOS = {p.stem for p in (ROOT / 'src/logos').glob('*.png')} if (ROOT / 'src/logos').exists() else set()


def crest(tid, size=28):
    if tid in LOGOS:
        return f'<img class="crest" src="/logos/{tid}.png" width="{size}" height="{size}" alt="" loading="lazy">'
    ini = ''.join(w[0] for w in name(tid).replace('(', ' ').split()[:2]).upper()
    return f'<span class="crest ini" style="width:{size}px;height:{size}px;font-size:{max(9, size // 3)}px">{e(ini)}</span>'


def link(tid, logo=False, size=22):
    c = crest(tid, size) if logo else ''
    if tid in T:
        return f'<a class="club" href="/team/{tid}/">{c}{e(name(tid))}</a>'
    cn = country(tid)
    return f'<span class="club">{c}{e(name(tid))}' + (f' <span class="note">({e(cn)})</span>' if cn else '') + '</span>'


def comp_link(c):
    return f'<a href="{COMP_URL[c]}">{e(COMP_UK[c])}</a>' if c in COMP_URL else e(COMP_UK[c])


# ---------- league tables ----------
def compute_table(label):
    """Table of a UPL season from the results: 2 points a win before 1995/96, 3 after; ties by head-to-head, GD, GF."""
    win = 2 if start_year(label) < 1995 else 3
    ms = [m for m in DATA['matches'] if m[5] == 'upl' and season_of(m[0], 'upl')[0] == label]
    t = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
    for _d, h, a, gh, ga, _c in ms:
        for x, gf, gg in ((h, gh, ga), (a, ga, gh)):
            r = t[x]
            r[0] += 1
            r[4] += gf
            r[5] += gg
            r[1 if gf > gg else 2 if gf == gg else 3] += 1
    rows = [[k, *v[:6], v[1] * win + v[2]] for k, v in t.items()]

    def h2h_pts(team, group):
        p = 0
        for _d, h, a, gh, ga, _c in ms:
            if team in (h, a) and h in group and a in group:
                gf, gg = (gh, ga) if h == team else (ga, gh)
                p += win if gf > gg else 1 if gf == gg else 0
        return p
    by_pts = defaultdict(list)
    for r in rows:
        by_pts[r[7]].append(r[0])
    rows.sort(key=lambda r: (-r[7], -h2h_pts(r[0], set(by_pts[r[7]])) if len(by_pts[r[7]]) > 1 else 0, -(r[5] - r[6]), -r[5]))
    return rows


TABLES = {}
for _m in DATA['matches']:
    if _m[5] == 'upl':
        TABLES.setdefault(season_of(_m[0], 'upl')[0], None)
for _lab in sorted(TABLES, key=start_year):
    TABLES[_lab] = ([list(r) for r in STANDINGS[_lab]], True) if _lab in STANDINGS else (compute_table(_lab), False)
SEASONS = sorted(TABLES, key=start_year)


def champion(label):
    if label in UNFINISHED or label == CUR:
        return None
    if label in CHAMPIONS:
        return CHAMPIONS[label]
    rows, _ = TABLES[label]
    return rows[0][0] if rows else None


PODIUM_1992 = ['tavriya-simferopol', 'dynamo-kyiv', 'dnipro']   # official: final Tavria 1:0 Dynamo; Dnipro bronze


def place(tid, label):
    if label == '1992':
        return (PODIUM_1992.index(tid) + 1, 20) if tid in PODIUM_1992 else None
    rows, _ = TABLES[label]
    for i, r in enumerate(rows, 1):
        if r[0] == tid:
            return i, len(rows)
    return None


def medals(tid):
    g = s = b = 0
    for lab in SEASONS:
        if lab in UNFINISHED or lab == CUR:
            continue
        if champion(lab) == tid:
            g += 1
            continue
        p = place(tid, lab)
        if p:
            if p[0] == 2 and champion(lab) != tid:
                s += 1
            elif p[0] == 3:
                b += 1
    return g, s, b


CURRENT = [r[0] for r in TABLES[CUR][0]] if CUR in TABLES else []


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
    comps = defaultdict(lambda: {'n': 0, 'W': 0, 'D': 0, 'L': 0})
    for m in ms:
        comps[m['c']]['n'] += 1
        comps[m['c']][m['r']] += 1
    S['comps'] = sorted(comps.items(), key=lambda x: -x[1]['n'])
    seas = defaultdict(lambda: {'n': 0, 'W': 0, 'D': 0, 'L': 0, 'gf': 0, 'ga': 0, 'c': ''})
    for m in ms:
        if m['c'] in LEAGUE:
            lab, _x = season_of(m['d'], m['c'])
            s = seas[lab]
            s['n'] += 1
            s[m['r']] += 1
            s['gf'] += m['gf']
            s['ga'] += m['ga']
            s['c'] = m['c']
    S['seasons'] = sorted(((k, v) for k, v in seas.items() if v['n'] >= 5), key=lambda x: start_year(x[0]))
    opp = defaultdict(lambda: {'n': 0, 'W': 0, 'D': 0, 'L': 0})
    for m in ms:
        opp[m['opp']]['n'] += 1
        opp[m['opp']][m['r']] += 1
    S['opp'] = opp
    hm = [m for m in ms if m['home']]
    aw = [m for m in ms if not m['home']]
    S['home_w'] = (sum(m['r'] == 'W' for m in hm), len(hm))
    S['away_w'] = (sum(m['r'] == 'W' for m in aw), len(aw))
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
    S['big'] = max(ms, key=lambda m: (m['gf'] - m['ga'], m['gf'], m['d']))
    S['medals'] = medals(tid)
    return S


H2H = None


def h2h(a, b):
    """All-time record of a against b: (matches, a wins, draws, b wins)."""
    global H2H
    if H2H is None:
        H2H = defaultdict(lambda: [0, 0, 0, 0])
        for _, h, w, gh, ga, _c in DATA['matches']:
            for x, y, gx, gy in ((h, w, gh, ga), (w, h, ga, gh)):
                r = H2H[(x, y)]
                r[0] += 1
                r[1 if gx > gy else 2 if gx == gy else 3] += 1
    return tuple(H2H.get((a, b), (0, 0, 0, 0)))


def h2h_line(a, b):
    n, w, d_, l = h2h(a, b)
    if not n:
        return 'перша зустріч в історії'
    return f'{n} {plural(n, "матч", "матчі", "матчів")}: {w}–{d_}–{l}'


# ---------- page shell ----------
def cover_url(slug):
    # every story gets its cover (covers.py draws the missing ones right after the build; between deploys /covers/ is served
    # from GitHub, vercel.json) — so the page built by the bot already points at its own cover
    return f'/covers/{slug}.jpg' if (ROOT / f'src/covers/{slug}.jpg').exists() or any(a['slug'] == slug for a in ARTICLES) else '/covers/whatifspot.jpg'


def menu():
    """Four plain items + «Спитай» + «Мій клуб» (filled by the browser). New sections (national teams, other leagues) become new items here."""
    cs = slug_season(CUR)
    items = [('Матчі', '/matchi/'), ('УПЛ', f'/league/upl/{cs}/'), ('Кубок України', '/kubok-ukrainy/'), ('Єврокубки', '/yevrokubky/'), ('Ліги', '/liha/'),
             ('Клуби', '/teams/'), ('Гравці', '/players/'), ('Збірні', '/zbirni/'), ('Новини', '/blog/')]
    return ('<div class="menu">' + ''.join(f'<a class="dd-top" href="{u}">{e(t)}</a>' for t, u in items)
            + '<a class="dd-top solo" href="/spytai/">Спитай</a><a class="myclub-chip" id="myclub-chip" href="/teams/" hidden></a></div>')


def head(title, desc, path, index=True, extra='', image=None):
    MENU = menu()
    if len(title) > 68 and title.endswith(' | WhatIfSpot'):      # Google cuts ~60–70 chars: keep the words, drop the brand
        title = title[:-len(' | WhatIfSpot')]
    robots = '' if (index and OPEN) else '<meta name="robots" content="noindex,follow">'
    return f'''<!doctype html><html lang="uk"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title><meta name="description" content="{e(desc)}">
<link rel="canonical" href="{SITE}{path}">{robots}
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}"><meta property="og:type" content="website"><meta property="og:url" content="{SITE}{path}">
<meta property="og:image" content="{SITE}{image or cover_url('whatifspot')}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Unbounded:wght@600;700;800&family=Inter:wght@400;500;600;700&display=swap&subset=cyrillic" rel="stylesheet">
<link rel="icon" href="/favicon.svg" type="image/svg+xml"><meta name="theme-color" content="#0B0E13">
<link rel="stylesheet" href="/assets/style.css?v={CSS_V}">{GFAV_JS}{VA_JS}{GA_JS}{extra}</head><body>
<header class="bar"><div class="wrap"><nav class="top"><a class="logo" href="/">WhatIf<span>Spot</span></a>
<div class="search"><input id="qs" type="search" placeholder="Команда або гравець" aria-label="Знайти команду або гравця" autocomplete="off"><div id="qsr" class="qsr" hidden></div></div>
{MENU}<button class="burger" id="burger" type="button" aria-label="Усі турніри й розділи" aria-expanded="false" aria-controls="drawer"><span></span><span></span><span></span></button></nav></div></header>{drawer()}
<main class="wrap">'''


def ask_index():
    """Data for the «Спитай» box: every match as compact rows, teams with their Ukrainian names.
    The browser answers questions from this file only — numbers are counted, never invented."""
    ids, pos = [], {}

    def ix(t):
        if t not in pos:
            pos[t] = len(ids)
            ids.append(t)
        return pos[t]
    comps = ['ussr', 'upl', 'ucl', 'uel', 'uecl', 'uitc', 'usc']
    rows = [[int(d.replace('-', '')), ix(h), ix(a), gh, ga, comps.index(c)] for d, h, a, gh, ga, c in DATA['matches'] if c in comps]
    for code in LG:                     # foreign leagues: comp index len(comps) + k
        ci = len(comps) + list(LG).index(code)
        rows += [[int(d.replace('-', '')), ix(h), ix(a), gh, ga, ci] for d, h, a, gh, ga in LG[code]['matches']]
    # national teams: every match since 1992, tournaments as their own competitions (the team id is the English name)
    ntc0 = len(comps) + len(LG)
    tours = {}
    for m in INTL:
        if m[0] < '1992-01-01' or m[3] is None:
            continue
        if m[5] not in tours:
            tours[m[5]] = ntc0 + len(tours)
        rows.append([int(m[0].replace('-', '')), ix('NT:' + m[1]), ix('NT:' + m[2]), int(m[3]), int(m[4]), tours[m[5]]])
    # upcoming fixtures for «коли наступний матч …»: UPL (Kyiv time already) and foreign leagues (local time → Kyiv)
    fx = [[int(f[0].replace('-', '')), ix(f[2]), ix(f[3]), f[1] or '', comps.index('upl'), f[4]] for f in FIXTURES if f[5] == 'upl']
    for code in LG:
        ci, sh = len(comps) + list(LG).index(code), (2 if code == 'eng' else 1)
        fx += [[int(d.replace('-', '')), ix(h), ix(a), f'{(int(tm[:2]) + sh) % 24:02d}{tm[2:]}' if re.match(r'^\d\d:\d\d$', tm or '') else '', ci, r]
               for d, tm, h, a, r in LG[code]['fixtures'] if d >= TODAY]
    fx.sort()
    teams = []
    for t in ids:
        if t.startswith('NT:'):
            x = t[3:]
            teams.append([cslug(x), cname(x), x, 1 if x in NT_TEAMS else 0, nt_url(x) or '', 'nt'])
            continue
        ukr = t in T
        if t in LG_TEAM:
            teams.append([t, lg_name(t), ' '.join(LG[LG_TEAM[t]]['cfg']['teams'][t]['aliases'][:1]), 1, lg_url(t)])
            continue
        teams.append([t if ukr else '', name(t), T[t].get('en', '') if ukr else '', 1 if ukr else 0])
    cn = [COMP_UK[c] for c in comps] + [f'{lgn(c)} ({LG_COUNTRY[c][0]})' for c in LG] + [tname(k) for k in tours]
    # how a question names each foreign league (regex on the normalised question) → its comp index and label
    LG_RE = {'eng': 'англ|апл', 'esp': 'іспан|ла ?ліг|ла ?лізі|laliga', 'ita': 'італ|сері[яїю] ?[aа](?![а-я])', 'ger': 'німеч|бундеслі', 'fra': 'франц|ліг[аиі] ?1(?!\\d)|лізі ?1(?!\\d)'}
    lgq = [[len(comps) + list(LG).index(c), LG_RE.get(c, c), f'{lgn(c)} ({LG_COUNTRY[c][0]})', c] for c in LG]
    # one word naming several clubs («Реал», «Боруссія», «Айнтрахт»): the one people usually mean
    pref = ['real-madrid', 'dortmund', 'frankfurt']
    return json.dumps({'c': cn, 'nt0': ntc0, 'lg': lgq, 'pref': pref, 't': teams, 'm': rows, 'fx': fx}, ensure_ascii=False, separators=(',', ':'))



def ask_extra():
    """Second file for «Спитай» (/assets/askp.json, loaded only for questions about players, scorers and titles):
    UPL goals from match reports, national-team caps and goals (Wikidata), current top scorers abroad, champions."""
    players, idx = [], {}
    by_club = defaultdict(lambda: defaultdict(int))
    tot = defaultdict(lambda: [0, 0, None])
    for (d, h, a) in sorted(REP):                    # by date: the last club a player scored for wins
        for mn, t, pid, kind in rep_goals(d, h, a) or []:
            if kind == 'og' or not isinstance(pid, int):
                continue
            by_club[t][pid] += 1
            x = tot[pid]
            x[0] += 1
            x[1] += kind == 'pen'
            x[2] = t
    for pid, (g, pen, t) in tot.items():
        k = str(pid)
        idx[('u', pid)] = len(players)
        players.append([ask_pname(person(pid), True), p_url(k) if k in PLAYERS else '', g, pen, t, '', 0, 0])
    # national-team players: merged with the UPL scorer of the same name when they play for Ukraine
    by_name = {name_key(p_[0]): i for i, p_ in enumerate(players)}
    for q, p_ in NTP.items():
        i = by_name.get(name_key(p_['uk'])) if p_['team'] == NT else None
        if i is not None:
            players[i][5:8] = [p_['team'], p_['caps'], p_['goals']]
            if not players[i][1]:
                players[i][1] = ntp_url(q) or ''
            continue
        players.append([ask_pname(p_['uk']), ntp_url(q) or '', 0, 0, '', p_['team'], p_['caps'], p_['goals']])
    clubs = {t: [[idx[('u', pid)], g] for pid, g in sorted(v.items(), key=lambda kv: -kv[1])[:10]] for t, v in by_club.items()}
    seas = sorted({season_of(d, 'upl')[0] for (d, h, a) in REP}, key=start_year, reverse=True)
    titles = {}
    for lab in SEASONS:
        c = champion(lab)
        if c:
            titles.setdefault(c, {'c': 'upl', 's': []})['s'].append(lab)
    for code in LG:
        for lab, t, _pts in lg_champions(code):
            titles.setdefault(t, {'c': code, 's': []})['s'].append(lab)
    lsc = {}
    for code in LG:
        sc = load(f'leagues/{code}_scorers.json', {})
        if sc.get('scorers'):
            lsc[code] = {'asof': sc.get('asof', ''), 'src': sc.get('source', ''), 'rows': [[x.get('uk') or x['name'], x.get('club') or '', x['goals']] for x in sc['scorers'][:15]]}
    upl_cur = sorted(((pid, v[0]) for pid, v in report_scorers(CUR).items()), key=lambda kv: -kv[1])[:15]
    return json.dumps({'p': players, 'club': clubs, 'span': f'{seas[-1]}–{seas[0]}' if seas else '', 'titles': titles,
                       'lsc': lsc, 'upl': [[idx[('u', pid)], g] for pid, g in upl_cur if ('u', pid) in idx], 'cur': CUR,
                       'since': {**{c: lgs(c, True) for c in LG}, 'upl': '1992'}, 'lgname': {**{c: lgn(c, 'gen') for c in LG}, 'upl': 'України'}}, ensure_ascii=False, separators=(',', ':'))


def name_key(x):
    w = re.sub(r'[^а-яіїєґa-z ]', '', (x or '').lower().replace('’', '').replace("'", '')).split()
    return ' '.join(sorted(w[:2]))


def ask_pname(x, surname_first=False):
    """«Мудрик Михайло (Петрович)» → «Михайло Мудрик»; names already «Ім’я Прізвище» stay as they are."""
    w = (x or '').split()
    if len(w) == 3 and re.search(r'(ович|евич|йович|івна|ївна|овна)$', w[2]):
        return f'{w[1]} {w[0]}'
    if surname_first and len(w) == 2:
        return f'{w[1]} {w[0]}'
    return x


def chat_page():
    """/spytai/: «Спитай» as a chat. Gemini talks (api/chat.mjs), every number is counted in the browser from our data
    (src/ask.js → wisEngine) and checked before it is shown (src/chat.js)."""
    n = len(DATA['matches']) + sum(len(L['matches']) for L in LG.values()) + len(INTL)
    ex = ['Хто частіше вигравав у дербі Києва і Донецька в 2010-ті?', 'Скільки разів Шахтар був чемпіоном?', 'Порівняй атаку Баварії і Дортмунда з 2015',
          'Скільки голів у Мудрика?', 'Найбільші перемоги збірної України', 'Хто найнезручніший суперник для Зорі?']
    chips = ''.join(f'<button type="button">{e(x)}</button>' for x in ex)
    faq = [('Звідки беруться цифри?', f'З бази WhatIfSpot: {num(n)} матчів УПЛ, топ-ліг Європи і збірних. Штучний інтелект лише розуміє питання і пише відповідь словами; кожну цифру рахує наш код, і перед показом програма перевіряє, що всі числа в тексті є в даних.'),
           ('Що можна спитати?', 'Очні матчі клубів і збірних за будь-які роки, вдома чи на виїзді, найбільші перемоги й поразки, серії, зручних і незручних суперників, найсильніші команди й найкращі атаки ліг, чемпіонів, бомбардирів УПЛ і голи гравців за збірну.'),
           ('Чого в базі немає?', 'Трансферів, зарплат, травм, складів на матч, кубків України та нижчих ліг. Прогнозів і порад щодо ставок ми не даємо.')]
    faq_html = ''.join(f'<details class="faq"><summary>{e(q)}</summary><p>{e(a)}</p></details>' for q, a in faq)
    return '\n'.join([
        head('Спитай WhatIfSpot — чат про футбольну статистику українською', f'Питайте про футбол як у чаті: очні матчі, рекорди, серії, чемпіони, бомбардири. Відповіді пораховані з {num(n)} матчів нашої бази — без вигаданих цифр.', '/spytai/', True,
             ld({'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in faq]})),
        crumbs(('Спитай', None)),
        f'<section class="chat" id="chat" data-v="{e(DATA["last_match"])}"><div class="chat-head"><div class="ask-k">Спитай WhatIfSpot</div>'
        f'<h1 class="h">Питайте про футбол — відповідаю з {num(n)} матчів</h1>'
        f'<p class="note">Пишіть як другові й уточнюйте: «а вдома?», «а з 2015-го?». Цифри рахує наш код, ШІ лише пояснює їх словами.</p></div>'
        f'<div class="chat-log" aria-live="polite"></div><div class="chat-ex">{chips}</div>'
        f'<form class="chat-in"><label class="sr" for="chat-q">Питання</label><textarea id="chat-q" rows="1" maxlength="300" placeholder="Ваше питання"></textarea><button type="submit">Спитати →</button></form>'
        f'<p class="note chat-foot">Відповіді — підсумок зіграних матчів, не прогноз. <a href="/about/#yak-rakhuiemo">Як ми рахуємо</a>.</p></section>'
        f'<section class="card post">{faq_html}</section>',
        foot().replace('</body>', f'<script src="/assets/chat.js?v={CSS_V}" defer></script></body>'),
    ])


def ask_box(team=None):
    ex = (['Скільки разів Динамо обігрувало Шахтар після 2014?', 'Найбільші перемоги Карпат', 'Хто найнезручніший суперник для Зорі?', 'Динамо в єврокубках з 2010']
          if not team else [f'{name(team)} проти Шахтаря', f'Найбільші перемоги {name(team)}', f'{name(team)} вдома в сезоні {CUR[:4]}', f'Хто найнезручніший суперник для {name(team)}?'])
    if team == 'shakhtar-donetsk':
        ex[0] = f'{name(team)} проти Динамо'
    chips = ''.join(f'<button type="button" class="ex">{e(x)}</button>' for x in ex)
    return (f'<section class="card ask-card" id="ask-box"><div class="ask-k">Спитай</div><h2 class="h">{"Спитайте про " + e(name(team)) if team else "Спитайте про український футбол"}</h2>'
            f'<form class="ask" id="ask" data-v="{e(DATA["last_match"])}" data-team="{e(team or "")}"><label class="sr" for="q">Питання</label>'
            f'<input id="q" name="q" autocomplete="off" placeholder="Ваше питання про футбол"><button type="submit">Порахувати</button></form>'
            f'<div class="exs">{chips}</div><div id="ans" class="ans" hidden></div>'
            f'<div class="note mt8">Відповідь рахується з {num(len(DATA["matches"]))} матчів нашої бази, без вигадок і зі списком матчів, з яких узято цифри.</div></section>')


def search_index(stats):
    """Small JSON for the header search: [id, Ukrainian name, city, other names, matches]. Grows with the database."""
    out = []
    for k, t in T.items():
        if k not in stats:
            continue
        alt = ' '.join([t.get('en', '')] + list(t.get('idents', [])))
        out.append([k, t['uk'], t['city'], alt, stats[k]['n'], 1 if k in CURRENT else 0])
    for k, v in PLAYERS.items():
        if v.get('apps') or v.get('list') == 'А':
            out.append([p_slug(k, v), p_name(v), f'{v.get("pos", "")}, {name(v["club"])}', v['name'] + ' ' + translit(p_name(v)), v.get('apps') or 0, 0, 'p'])
    for q_, p_ in NTP.items():           # well-known national team players
        if p_['caps'] >= 30 and p_['team'] in NT_TEAMS:
            out.append([ntp_url(q_).strip('/').split('/', 1)[1], ntp_name(p_), f'збірна {cgen(p_["team"])}', (p_['en'] or '') + ' ' + translit(ntp_name(p_)), p_['caps'], 0, 'g'])
    for t_ in LG_TEAM:                  # foreign league clubs: «Арсенал» → /klub/arsenal/
        if lg_team_ms(t_):
            out.append([t_, lg_name(t_), LG_COUNTRY[LG_TEAM[t_]][0], ' '.join(LG[LG_TEAM[t_]]['cfg']['teams'][t_]['aliases'][:2]), len(lg_team_ms(t_)), 0, 'k'])
    for k in NT_TEAMS:                  # national teams: «Бразилія» → /zbirni/brazyliia/
        out.append([cslug(k), f'Збірна {cgen(k)}', 'збірна', f'{cname(k)} {k}', len(NT_BY[k]), 1 if k == NT else 0, 'n'])
    out.sort(key=lambda r: (len(r) > 6, -r[5], -r[4]))
    return json.dumps(out, ensure_ascii=False, separators=(',', ':'))


def foot():
    return f'''</main><footer><div class="wrap">{GFAV}<div class="flinks"><a href="/league/upl/">Прем'єр-ліга</a><a href="/league/ussr/">Чемпіонат СРСР</a><a href="/teams/">Команди</a><a href="/blog/">Новини</a><a href="/h2h/">Протистояння</a><a href="/zbirni/">Збірні</a><a href="/players/molodi/">Молоді гравці</a><a href="/liha/">Ліги Європи</a><a href="/about/">Про нас</a><a href="/ai/">WhatIfSpot у Claude і ChatGPT</a><a href="/about/#yak-rakhuiemo">Як ми рахуємо</a><a href="/about/#redaktsiia">Редакційна політика</a><a href="/about/#kontakty">Контакти</a></div>
<p>Дані: архів <a href="https://github.com/schochastics/football-data">schochastics/football-data</a> (ODC-By), <a href="https://upl.ua/">офіційний сайт УПЛ</a> (сезони з 2015/16, розклад, таблиці, протоколи), топ-ліги Європи — <a href="https://github.com/openfootball">openfootball</a> і <a href="https://www.football-data.co.uk/">football-data.co.uk</a>, збірні — <a href="https://github.com/martj42/international_results">martj42/international_results</a> (CC0), гравці й стадіони — <a href="https://www.wikidata.org/">Wikidata</a> (CC0). Football data provided by the <a href="https://www.football-data.org/">Football-Data.org</a> API. Останній матч у базі — {day(DATA["last_match"])}.</p></div></footer><script src="/assets/search.js?v={CSS_V}" defer></script><script src="/assets/ask.js?v={CSS_V}" defer></script></body></html>'''


def crumbs(*items):
    """Visible breadcrumbs + BreadcrumbList for Google (the path shows in search results instead of the bare URL)."""
    out = ['<a href="/">Головна</a>'] + [f'<a href="{u}">{e(t)}</a>' if u else e(t) for t, u in items]
    els = [{'@type': 'ListItem', 'position': 1, 'name': 'Головна', 'item': SITE + '/'}]
    for i, (t, u) in enumerate(items, 2):
        it = {'@type': 'ListItem', 'position': i, 'name': t}
        if u:
            it['item'] = SITE + u if u.startswith('/') else u
        els.append(it)
    return '<div class="crumbs">' + ' · '.join(out) + '</div>' + ld({'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': els})


LASTMOD = {}                            # sitemap <lastmod>: only dates we really know (a story's date), never «today» for every page
ORG_LD = {'@type': 'Organization', 'name': 'WhatIfSpot', 'url': 'https://whatif-sport.com/', 'logo': {'@type': 'ImageObject', 'url': 'https://whatif-sport.com/favicon.svg'}}


def ld(obj):
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False) + '</script>'


# ---------- reusable blocks ----------
def form_of(tid, label=None, n=5, before=None):
    ms = [m for m in DATA['matches'] if m[5] == 'upl' and tid in m[1:3] and (label is None or season_of(m[0], 'upl')[0] == label)
          and (before is None or m[0] <= before)]
    out = []
    for d, h, a, gh, ga, _c in ms[-n:]:
        gf, gg = (gh, ga) if h == tid else (ga, gh)
        r = 'W' if gf > gg else 'D' if gf == gg else 'L'
        out.append((r, f'{day(d)}: {"вдома" if h == tid else "у гостях"} з {name(a if h == tid else h)}, {gf}:{gg}', f'{gf}:{gg}'))
    return out


def form_html(items):
    return '<span class="form">' + ''.join(f'<span class="{r}" title="{e(t)}">{sc}</span>' for r, t, sc in items) + '</span>'


FORM_NOTE = ('<div class="legend form-legend"><span><i class="fW"></i>перемога</span><span><i class="fD"></i>нічия</span>'
             '<span><i class="fL"></i>поразка</span><span class="note">Останні 5 матчів, найсвіжіший праворуч. Наведіть або натисніть на рахунок, щоб побачити суперника.</span></div>')


def table_html(label, rows, official, compact=False, highlight=None, start=1, total=None):
    n = total or len(rows)
    body = []
    for i, r in enumerate(rows, start):
        tid, P, W, D, L, GF, GA, Pts = r[:8]
        zone = 'z1' if i == 1 else 'z2' if i <= 3 else 'zr' if i > n - 2 and n >= 12 else ''
        hl = ' hl' if tid == highlight or (isinstance(highlight, tuple) and tid in highlight) else ''
        frm = '' if compact else f'<td class="hide-s">{form_html(form_of(tid, label))}</td>'
        body.append(f'<tr class="{zone}{hl}" data-t="{tid}"><td class="n pos">{i}</td><td>{link(tid, True)}</td><td class="n">{P}</td>'
                    f'<td class="n">{W}</td><td class="n">{D}</td><td class="n">{L}</td>'
                    f'<td class="n hide-s">{GF}:{GA}</td><td class="n">{(f"{GF - GA:+d}" if GF != GA else '0')}</td><td class="n b">{Pts}</td>{frm}</tr>')
    fh = '' if compact else '<th class="hide-s">Останні 5 матчів</th>'
    src = 'Офіційна таблиця upl.ua.' if official else 'Таблиця складена з результатів усіх матчів сезону; при рівності очок дивимось очні матчі, різницю і забиті м’ячі.'
    tag = live_tag('upl', 'all', 'pos,team,p,w,d,l,gfga,gd,pts' + ('' if compact else ',form5f')) if label == CUR else ''
    return (f'<div class="scroll"><table class="tbl"{tag}><thead><tr><th class="n">#</th><th>Команда</th><th class="n">І</th><th class="n">В</th>'
            f'<th class="n">Н</th><th class="n">П</th><th class="n hide-s">М’ячі</th><th class="n">±</th><th class="n">О</th>{fh}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>{"" if compact else FORM_NOTE}<div class="note mt8">{src}</div>')


def leaders(label):
    """Cards: leader, best attack, best defence, best form, outsider — for one season."""
    rows, _ = TABLES[label]
    if not rows:
        return ''
    lead, last = rows[0], rows[-1]
    att = max(rows, key=lambda r: (r[5] / max(r[1], 1), r[5]))
    dfn = min(rows, key=lambda r: (r[6] / max(r[1], 1), r[6]))

    def fpts(tid):
        return sum({'W': 3, 'D': 1, 'L': 0}[f[0]] for f in form_of(tid, label))
    hot = max(rows, key=lambda r: (fpts(r[0]), r[7]))
    cards = [
        ('Лідер' if label == CUR else 'Переможець', lead[0], f'{lead[7]} {plural(lead[7], "очко", "очки", "очок")} після {lead[1]} {plural(lead[1], "туру", "турів", "турів")}'),
        ('Найкраща атака', att[0], f'{att[5]} {plural(att[5], "гол", "голи", "голів")}, {dec(att[5] / max(att[1], 1), 2)} за гру'),
        ('Найкраща оборона', dfn[0], f'{dfn[6]} {plural(dfn[6], "пропущений", "пропущені", "пропущених")}, {dec(dfn[6] / max(dfn[1], 1), 2)} за гру'),
        ('Найкраща форма', hot[0], f'{fpts(hot[0])} з 15 очок в останніх 5 матчах'),
        ('Аутсайдер', last[0], f'{last[7]} {plural(last[7], "очко", "очки", "очок")}, {last[2]} {plural(last[2], "перемога", "перемоги", "перемог")}'),
    ]
    if label == CUR and FIXTURES:
        # favourite of the next round: the biggest table gap between opponents
        pos = {r[0]: i for i, r in enumerate(rows, 1)}
        nxt = [m for m in FIXTURES if m[4] == FIXTURES[0][4] and m[2] in pos and m[3] in pos]
        if nxt:
            d, t, h, a, rnd, _c = max(nxt, key=lambda m: abs(pos[m[2]] - pos[m[3]]))
            fav, und = (h, a) if pos[h] < pos[a] else (a, h)
            cards.append(('Фаворит туру', fav, f'{pos[fav]}-е місце проти {pos[und]}-го: {name(und)}, {when(d, t)}'))
    out = []
    for tag, tid, txt in cards:
        bad = ' bad' if tag == 'Аутсайдер' else ''
        out.append(f'<div class="card lead"><div class="tag{bad}">{e(tag)}</div><div class="who">{crest(tid, 40)}<a href="/team/{tid}/">{e(name(tid))}</a></div><p>{e(txt)}</p></div>')
    scorers = sorted(((k, v) for k, v in PLAYERS.items() if v.get('g')), key=lambda kv: (-kv[1]['g'], kv[1].get('min') or 0)) if label == CUR else []
    if scorers:
        k, v = scorers[0]
        out.append(f'<div class="card lead"><div class="tag">Бомбардир</div><div class="who">{crest(v["club"], 40)}<a href="{p_url(k)}">{e(p_name(v))}</a></div>'
                   f'<p>{v["g"]} {plural(v["g"], "гол", "голи", "голів")} за {v["apps"]} {plural(v["apps"], "матч", "матчі", "матчів")} · {e(name(v["club"]))}</p></div>')
    return '<div class="grid">' + ''.join(out) + '</div>'


def next_round_html():
    if not FIXTURES:
        return ''
    rnd = FIXTURES[0][4]
    games = [m for m in FIXTURES if m[4] == rnd][:8]
    rows = ''.join(f'<div class="fx"><div class="when">{e(when(d, t))}</div><div class="teams">{link(h, True)}<span class="vs">—</span>{link(w, True)}</div>'
                   f'<div class="note">історія: {e(h2h_line(h, w))}</div></div>' for d, t, h, w, _r, _c in games)
    pp = [m for m in POSTPONED if m[0] == rnd]
    if pp:
        rows += ''.join(f'<div class="fx moved"><div class="when">перенесено · нова дата ще не відома</div><div class="teams">{link(h, True)}<span class="vs">—</span>{link(w, True)}</div></div>' for _r, _d, h, w in pp)
    return f'<section class="card"><h2 class="h">{rnd}-й тур УПЛ {e(CUR)}</h2><div class="fxs">{rows}</div><div class="note mt8">Розклад — з офіційного календаря УПЛ, київський час.</div></section>'


# ---------- season path: place after every round ----------
_PATH = {}


def season_path(label):
    """[(round, {team: place})] for a season with upl.ua round numbers; cached."""
    if label in _PATH:
        return _PATH[label]
    by = defaultdict(list)
    for key, rnd in ROUNDS.items():
        d = key.split('|')[0]
        if season_of(d, 'upl')[0] == label:
            by[rnd].append(d)
    out = []
    for rnd in sorted(by):
        ds = sorted(by[rnd])
        cut = ds[len(ds) // 2]
        rows = table_through(label, cut)
        if rows:
            out.append((rnd, {r[0]: i + 1 for i, r in enumerate(rows)}))
    _PATH[label] = out
    return out


def path_chart(label, focus=None):
    """Bump chart: every club's place after each round. focus = one club highlighted (team page)."""
    path = season_path(label)
    if len(path) < 3:
        return ''
    teams = list(path[-1][1])
    n = max(len(x[1]) for x in path)
    W, H, L, R, TOP, BOT = 1000, 40 + n * 30, 40, 270 if not focus else 60, 20, 20 + (n - 1) * 30
    X = lambda i: L + i / (len(path) - 1) * (W - L - R)
    Y = lambda p: TOP + (p - 1) / max(n - 1, 1) * (BOT - TOP)
    out = [f'<svg viewBox="0 0 {W} {H + 30}" role="img" aria-label="Місце в таблиці після кожного туру, {e(label)}" class="bump">']
    for p in range(1, n + 1):
        out.append(f'<text x="{L - 12}" y="{Y(p) + 5:.0f}" fill="#8B95A3" font-size="14" text-anchor="end">{p}</text>')
    for i, (rnd, _m) in enumerate(path):
        if i % max(1, len(path) // 10) == 0 or i == len(path) - 1:
            out.append(f'<text x="{X(i):.0f}" y="{H + 18}" fill="#8B95A3" font-size="14" text-anchor="middle">{rnd}</text>')
    order = sorted(teams, key=lambda t: (t == focus, -path[-1][1][t]))
    for t in order:
        pts = [(i, m[t]) for i, (_r, m) in enumerate(path) if t in m]
        col = COLORS.get(t, '#C6F432')
        if focus:
            on = t == focus
            stroke, w, op = (col if on else '#3A4350'), (4 if on else 1.5), (1 if on else .7)
        else:
            stroke, w, op = col, 2.5, .9
        line = ' '.join(f'{X(i):.0f},{Y(p):.0f}' for i, p in pts)
        last_i, last_p = pts[-1]
        lx, ly = W - R + 14, Y(last_p)
        big = 24 if (focus and t == focus) else 20
        if (ROOT / f'src/logos/{t}.png').exists():
            logo = f'<image href="/logos/{t}.png" x="{lx:.0f}" y="{ly - big / 2:.0f}" width="{big}" height="{big}"><title>{e(name(t))}</title></image>'
        else:
            logo = f'<circle cx="{lx + big / 2:.0f}" cy="{ly:.0f}" r="{big / 2 - 1}" fill="#1A202A" stroke="#2F3744"/>'
        lab = logo + (f'<text x="{lx + big + 8:.0f}" y="{ly + 5:.0f}" font-size="14" fill="#E8ECF1">{e(name(t))}</text>' if not focus else '')
        if focus:   # connector from the last point to the crest column
            lab = f'<line x1="{X(last_i):.0f}" y1="{ly:.0f}" x2="{lx - 3:.0f}" y2="{ly:.0f}" stroke="{stroke}" stroke-width="1" stroke-dasharray="2 3"/>' + lab
        dots = '' if (focus and t != focus) else ''.join(f'<circle cx="{X(i):.0f}" cy="{Y(p):.0f}" r="4" fill="{stroke}"><title>{e(name(t))}: {p}-е місце після {path[i][0]}-го туру</title></circle>' for i, p in pts)
        out.append(f'<g class="ln" opacity="{op}"><polyline points="{line}" fill="none" stroke="{stroke}" stroke-width="{w}" stroke-linejoin="round"/>{dots}{lab}</g>')
    out.append('</svg>')
    return ''.join(out)


# ---------- match of the day ----------
def poisson(k, lam):
    from math import exp, factorial
    return exp(-lam) * lam ** k / factorial(k)


def match_odds(h, a, label, upto='9999'):
    """Simple goal model from this season's home/away scoring (Poisson). Returns (P home, P draw, P away, xg h, xg a) or None."""
    ms = [m for m in DATA['matches'] if m[5] == 'upl' and season_of(m[0], 'upl')[0] == label and m[0] <= upto]
    if len(ms) < 40:
        return None
    hg = sum(m[3] for m in ms) / len(ms)
    ag = sum(m[4] for m in ms) / len(ms)

    def rate(t, side):
        home = [m for m in ms if m[1] == t]
        away = [m for m in ms if m[2] == t]
        if side == 'h':
            sc = sum(m[3] for m in home) / max(len(home), 1) / hg
            return sc, sum(m[4] for m in home) / max(len(home), 1) / ag
        sc = sum(m[4] for m in away) / max(len(away), 1) / ag
        return sc, sum(m[3] for m in away) / max(len(away), 1) / hg
    ha, hd = rate(h, 'h')
    aa, ad = rate(a, 'a')
    # shrink toward the league average: half a season of data is noisy
    k = .6
    lh = hg * (k * ha + 1 - k) * (k * ad + 1 - k)
    la = ag * (k * aa + 1 - k) * (k * hd + 1 - k)
    pw = pd = pa = 0
    for i in range(10):
        for j in range(10):
            pr = poisson(i, lh) * poisson(j, la)
            if i > j:
                pw += pr
            elif i == j:
                pd += pr
            else:
                pa += pr
    tot = pw + pd + pa
    return pw / tot, pd / tot, pa / tot, lh, la


def match_of_day():
    if not FIXTURES or CUR not in TABLES:
        return ''
    rnd = FIXTURES[0][4]
    games = [m for m in FIXTURES if m[4] == rnd]
    rows, _ = TABLES[CUR]
    pos = {r[0]: i + 1 for i, r in enumerate(rows)}

    def interest(m):
        h, a = m[2], m[3]
        ph, pa_ = pos.get(h, 20), pos.get(a, 20)
        return min(ph, pa_) * 1.5 + max(ph, pa_) * .5 - min(h2h(h, a)[0], 100) / 40   # top clubs first, then the closer pairing
    d, tm, h, a, rnd, _c = min(games, key=interest)
    nn, w, dr, l = h2h(h, a)
    ms = [m for m in DATA['matches'] if {m[1], m[2]} == {h, a}]
    od = match_odds(h, a, CUR)

    def side(t):
        r = next(x for x in rows if x[0] == t)
        return (f'<a class="motd-team" href="/team/{t}/" style="--club:{COLORS.get(t, "#C6F432")}">{crest(t, 64)}<b>{e(name(t))}</b>'
                f'<span class="note">{pos[t]}-е місце · {r[7]} {plural(r[7], "очко", "очки", "очок")}</span>{form_html(form_of(t, CUR))}</a>')
    bar = ''
    if od:
        pw, pd, pa, lh, la = od
        bar = (f'<div class="odds"><div class="obar"><span style="width:{pw * 100:.0f}%;background:{COLORS.get(h, "#C6F432")}"></span>'
               f'<span style="width:{pd * 100:.0f}%" class="od"></span><span style="width:{pa * 100:.0f}%;background:{COLORS.get(a, "#FF8A5C")}"></span></div>'
               f'<div class="olab"><span>Перемога господарів {pw * 100:.0f}%</span><span>Нічия {pd * 100:.0f}%</span><span>Перемога гостей {pa * 100:.0f}%</span></div>'
               f'<div class="note">Очікувані голи: {dec(lh, 1)} — {dec(la, 1)}. Проста модель за голами обох команд у цьому сезоні (вдома і на виїзді). Це статистика, а не порада для ставок.</div></div>')
    h2 = (f'За всю історію — {nn} {plural(nn, "матч", "матчі", "матчів")}: {w} {plural(w, "перемога", "перемоги", "перемог")} «{name(h)}», '
          f'{dr} {plural(dr, "нічия", "нічиї", "нічиїх")}, {l} {plural(l, "перемога", "перемоги", "перемог")} «{name(a)}».' if nn else 'Команди ще не грали між собою.')
    last = ''
    if ms:
        m = ms[-1]
        last = f' Останній раз: {day(m[0])}, {name(m[1])} {m[3]}:{m[4]} {name(m[2])}.'
    return (f'<section class="card motd"><div class="motd-k">Матч туру · {rnd}-й тур · {e(when(d, tm))}</div>'
            f'<div class="motd-row">{side(h)}<div class="motd-vs">—</div>{side(a)}</div>{bar}<p class="motd-h2h">{e(h2 + last)}</p></section>')


# ---------- team page ----------
def places_chart(tid):
    """Place in the UPL by season: higher dot = better place; gold, silver, bronze dots are medals."""
    labs = [l for l in SEASONS if l != '1992']
    played = [i for i, lab in enumerate(labs) if place(tid, lab)]
    if played:   # start where the club's top-flight story starts (at least 8 seasons wide)
        lo = max(0, min(played[0], len(labs) - 8) - 1)
        labs = labs[lo:]
    pts = []
    for i, lab in enumerate(labs):
        p = place(tid, lab)
        if p:
            pts.append((i, lab, p[0], p[1]))
    if len(pts) < 2:
        return ''
    W, H, L, R, TOP, BOT = 1000, 300, 46, 20, 34, 250
    maxp = max(18, max(p[3] for p in pts))
    X = lambda i: L + i / (len(labs) - 1) * (W - L - R)
    Y = lambda p: TOP + (p - 1) / (maxp - 1) * (BOT - TOP)
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Місце в Прем’єр-лізі по сезонах">']
    for p in (1, 4, 8, 12, 16):
        out.append(f'<line x1="{L}" y1="{Y(p):.0f}" x2="{W - R}" y2="{Y(p):.0f}" stroke="#232A35"/><text x="{L - 10}" y="{Y(p) + 5:.0f}" fill="#8B95A3" font-size="15" text-anchor="end">{p}</text>')
    seg, prev = [], None
    for i, lab, p, _n in pts:
        if prev is not None and i - prev > 1:
            out.append(f'<polyline points="{" ".join(seg)}" fill="none" stroke="#5B6472" stroke-width="2.5"/>')
            seg = []
        seg.append(f'{X(i):.0f},{Y(p):.0f}')
        prev = i
    out.append(f'<polyline points="{" ".join(seg)}" fill="none" stroke="#5B6472" stroke-width="2.5"/>')
    col = {1: '#F5C542', 2: '#C9D1DB', 3: '#D08A4E'}
    for i, lab, p, n in pts:
        champ = champion(lab) == tid
        c = col[1] if champ else col.get(p, '#E8ECF1') if lab not in UNFINISHED and lab != CUR else '#E8ECF1'
        r = 8 if (champ or p <= 3) else 5
        out.append(f'<circle cx="{X(i):.0f}" cy="{Y(p):.0f}" r="{r}" fill="{c}"><title>{e(lab)}: {p}-е місце з {n}</title></circle>')
    step = max(1, round(len(labs) / 8))
    for i in range(0, len(labs), step):
        out.append(f'<text x="{X(i):.0f}" y="{H - 14}" fill="#8B95A3" font-size="15" text-anchor="middle">{labs[i][:4]}</text>')
    out.append('</svg>')
    return ''.join(out)


def facts(S, tid):
    F_ = []
    n, bs, be = S['unbeaten']
    if n >= 8:
        F_.append(('Рекорд', f'{n} {plural(n, "матч", "матчі", "матчів")} чемпіонату поспіль без поразок, з {day(bs)} по {day(be)}'))
    hw, hn = S['home_w']
    aw, an = S['away_w']
    if hn >= 20 and an >= 20:
        F_.append(('Дім і виїзд', f'Вдома виграє {pct(hw, hn)} матчів, на виїзді {pct(aw, an)}'))
    cand = [(k, v) for k, v in S['opp'].items() if v['n'] >= 10]
    if cand:
        k, v = min(cand, key=lambda kv: (kv[1]['W'] / kv[1]['n'], -kv[1]['n']))
        F_.append(('Незручний суперник', f'{name(k)}: {v["W"]} {plural(v["W"], "перемога", "перемоги", "перемог")} у {v["n"]} {plural(v["n"], "матчі", "матчах", "матчах")} ({pct(v["W"], v["n"])})', True))
    b = S['big']
    if b['gf'] - b['ga'] >= 3:
        F_.append(('Найбільша перемога', f'{b["gf"]}:{b["ga"]} над «{name(b["opp"])}», {day(b["d"])}'))
    n, bs, be = S['wins']
    if n >= 6:
        F_.append(('Серія перемог', f'{n} {plural(n, "перемога", "перемоги", "перемог")} у чемпіонаті поспіль — з {day(bs)} по {day(be)}'))
    out = []
    for f in F_[:4]:
        bad = ' bad' if len(f) > 2 else ''
        out.append(f'<div class="card fact"><div class="tag{bad}">{e(f[0])}</div><p>{e(f[1])}</p></div>')
    return ''.join(out)


def fixtures_block(tid):
    rows = [m for m in FIXTURES if tid in (m[2], m[3])][:5]
    pp = [m for m in POSTPONED if tid in (m[2], m[3])]
    if not rows and not pp:
        return ''
    li = []
    for rnd, _d, h, w in pp:
        opp = w if h == tid else h
        li.append(f'<div class="fx moved"><div class="when">{rnd}-й тур · перенесено, нова дата ще не відома · {"вдома" if h == tid else "у гостях"}</div>'
                  f'<div class="teams">{link(opp, True)}</div><div class="note">історія: {e(h2h_line(tid, opp))}</div></div>')
    for d, t, h, w, rnd, _c in rows:
        home = h == tid
        opp = w if home else h
        li.append(f'<div class="fx" data-fx="{d}|{h}|{w}"><div class="when">{e(when(d, t))} · {rnd}-й тур · {"вдома" if home else "у гостях"}</div>'
                  f'<div class="teams">{link(opp, True)}</div><div class="note">історія: {e(h2h_line(tid, opp))}</div></div>')
    return f'<section class="card"><h2 class="h">Наступні матчі</h2><div class="fxs">{"".join(li)}</div></section>'


def upl_history(tid):
    """[(season, place, teams)] in the UPL, every season played incl. 1992 and the current one."""
    out = []
    for lab in SEASONS:
        if False:
            continue
        pl = place(tid, lab)
        if pl:
            out.append((lab, pl[0], pl[1]))
    return out


def ordinal(n):
    return f'{n}-е'


def team_story(tid, S):
    """Plain-language description of the club, written from the data (unique text for every club page)."""
    t, c = T[tid], {k: quoted(v) if isinstance(v, str) else v for k, v in CLUBS.get(tid, {}).items()}
    nm = t['uk']
    ps = []
    s1 = f'«{nm}» ({t["city"]}) є українським футбольним клубом'
    if founded(c):
        s1 += f', заснованим {founded(c)} року'
    s1 += '.'
    if c.get('stadium'):
        s1 += f' Домашня арена: {"" if "стадіон" in c["stadium"].lower() else "стадіон "}{c["stadium"]}.'
    if c.get('coach'):
        s1 += f' Головний тренер: {c["coach"]}.'
    ps.append(s1)
    hist = upl_history(tid)
    g, sv, b = S['medals']
    s2 = (f'У нашій базі {num(S["n"])} {plural(S["n"], "офіційний матч", "офіційні матчі", "офіційних матчів")} клубу з {S["ms"][0]["d"][:4]} року: '
          f'{num(S["W"])} {plural(S["W"], "перемога", "перемоги", "перемог")} ({pct(S["W"], S["n"])}), {num(S["D"])} {plural(S["D"], "нічия", "нічиї", "нічиїх")} '
          f'і {num(S["L"])} {plural(S["L"], "поразка", "поразки", "поразок")}.')
    if hist:
        done = [h for h in hist if h[0] != CUR and h[0] not in UNFINISHED]
        best = min(h[1] for h in done) if done else min(h[1] for h in hist)
        best_s = [h[0] for h in (done or hist) if h[1] == best]
        s2 += (f' У вищій лізі України команда грає {len(hist)}-й сезон' if tid in CURRENT else f' У вищій лізі України команда провела {len(hist)} {plural(len(hist), "сезон", "сезони", "сезонів")}')
        s2 += ('; '
               f'найкраще місце: {ordinal(best)}' + (f' ({", ".join(best_s[:3])}{"…" if len(best_s) > 3 else ""})' if best > 1 else '') + '.')
    med = [x for x in ((g, "чемпіонство", "чемпіонства", "чемпіонств"), (sv, "срібло", "срібла", "срібел"), (b, "бронза", "бронзи", "бронз")) if x[0]]
    if med:
        parts = [f'{x[0]} {plural(*x)}' for x in med]
        s2 += ' Медалі чемпіонату України: ' + (', '.join(parts[:-1]) + ' і ' + parts[-1] if len(parts) > 1 else parts[0]) + '.'
    su = [k for k, v in S['seasons'] if v['c'] == 'ussr']
    if su:
        s2 += f' У вищій лізі чемпіонату СРСР «{nm}» зіграв {len(su)} {plural(len(su), "сезон", "сезони", "сезонів")}.'
    ps.append(s2)
    if tid in CURRENT:
        rows, _ = TABLES[CUR]
        r = next(x for x in rows if x[0] == tid)
        pl = place(tid, CUR)[0]
        fm = form_of(tid, CUR)
        fw = sum(f[0] == 'W' for f in fm)
        s3 = (f'У сезоні {CUR} після {r[1]} {plural(r[1], "матчу", "матчів", "матчів")} «{nm}» посідає {ordinal(pl)} місце з {r[7]} '
              f'{plural(r[7], "очком", "очками", "очками")} ({r[2]}–{r[3]}–{r[4]}, м’ячі {r[5]}:{r[6]}). '
              f'В останніх {len(fm)} матчах {fw} {plural(fw, "перемога", "перемоги", "перемог")}.')
        nx = [m for m in FIXTURES if tid in (m[2], m[3])]
        if nx:
            d, tm, h, a, rnd, _c = nx[0]
            opp = a if h == tid else h
            s3 += f' Наступний матч: {when(d, tm)}, {"вдома" if h == tid else "у гостях"} проти «{name(opp)}» ({rnd}-й тур).'
        ps.append(s3)
    top = max(S['opp'].items(), key=lambda kv: kv[1]['n'])
    k, v = top
    s4 = (f'Найчастіший суперник: «{name(k)}», {v["n"]} {plural(v["n"], "матч", "матчі", "матчів")}, {v["W"]} {plural(v["W"], "перемога", "перемоги", "перемог")}, '
          f'{v["D"]} {plural(v["D"], "нічия", "нічиї", "нічиїх")} і {v["L"]} {plural(v["L"], "поразка", "поразки", "поразок")}.')
    bg = S['big']
    if bg['gf'] - bg['ga'] >= 3:
        s4 += f' Найбільша перемога: {bg["gf"]}:{bg["ga"]} над «{name(bg["opp"])}» ({day(bg["d"])}).'
    ps.append(s4)
    return ps


def quoted(v):
    """upl.ua writes names in straight quotes, sometimes nested: "Стадіон "Полісся"" → Стадіон «Полісся»."""
    raw = re.sub(r'[«»“”„]', '"', v).strip()
    parts = raw.split('"')
    if len(parts) >= 4 and parts[0] == '':          # nested: "A "B"" or "A "B"
        return (parts[1].strip() + ' «' + parts[2].strip() + '»' + ''.join(parts[3:])).strip()
    if len(parts) == 3 and parts[0] == parts[2] == '' and 'стадіон' in raw.lower():
        return parts[1].strip()                       # "Тернопільський міський стадіон …" needs no quotes
    return re.sub(r'"([^"]+)"', r'«\1»', raw)


def founded(c):
    f = c.get('founded', '')
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', f):
        return day(f)
    m = re.search(r'\b(1[89]\d\d|20\d\d)\b', f)
    return m.group(1) if m else ''


def info_card(tid, S):
    t, c = T[tid], {k: quoted(v) if isinstance(v, str) else v for k, v in CLUBS.get(tid, {}).items()}
    hist = upl_history(tid)
    rows = [('Місто', t['city'])]
    if founded(c):
        rows.append(('Засновано', founded(c)))
    for k, lab in (('stadium', 'Стадіон'), ('coach', 'Головний тренер'), ('president', 'Президент')):
        if c.get(k):
            rows.append((lab, c[k]))
    if hist:
        rows.append(('Сезонів у вищій лізі України', str(len(hist)) + (' (з поточним)' if tid in CURRENT else '')))
        done = [h[1] for h in hist if h[0] != CUR and h[0] not in UNFINISHED] or [h[1] for h in hist]
        rows.append(('Найкраще місце', ordinal(min(done))))
    g, sv, b = S['medals']
    if g:
        rows.append(('Чемпіонства України', str(g)))
    out = ''.join(f'<div class="kv"><span>{e(k)}</span><b>{e(v)}</b></div>' for k, v in rows)
    if c.get('site'):
        site = c['site'] if c['site'].startswith('http') else 'https://' + c['site']
        out += f'<div class="kv"><span>Офіційний сайт</span><b><a href="{e(site)}" rel="nofollow noopener" target="_blank">{e(c["site"])}</a></b></div>'
    return f'<div class="card"><h2 class="h">Коротко про клуб</h2>{out}</div>'


def news_block(tid):
    items = [n for n in NEWS if tid in n.get('clubs', [])][:6]
    if not items:
        return ''
    li = ''.join(f'<li><span class="note">{e(day(n["date"]))}</span><a href="{e(n["url"])}" rel="noopener" target="_blank">{e(n["title"])}</a></li>' for n in items)
    return f'<section class="card"><h2 class="h">Новини</h2><ul class="news">{li}</ul><div class="note mt8">Заголовки з офіційного сайту УПЛ upl.ua.</div></section>'


def faq(tid, S):
    t, c = T[tid], {k: quoted(v) if isinstance(v, str) else v for k, v in CLUBS.get(tid, {}).items()}
    nm = t['uk']
    qa = []
    g, sv, b = S['medals']
    champs = [lab for lab in SEASONS if champion(lab) == tid]
    if g:
        qa.append((f'Скільки разів «{nm}» ставав чемпіоном України?',
                   f'{g} {plural(g, "раз", "рази", "разів")}: {", ".join(champs)}.'))
    if tid in CURRENT:
        r = next(x for x in TABLES[CUR][0] if x[0] == tid)
        qa.append((f'Яке місце «{nm}» займає в УПЛ {CUR}?', f'{ordinal(place(tid, CUR)[0])} місце, {r[7]} {plural(r[7], "очко", "очки", "очок")} після {r[1]} {plural(r[1], "матчу", "матчів", "матчів")}.'))
    nx = [m for m in FIXTURES if tid in (m[2], m[3])]
    if nx:
        d, tm, h, a, rnd, _c = nx[0]
        qa.append((f'Коли наступний матч «{nm}»?', f'{when(d, tm)}: «{name(h)}» — «{name(a)}», {rnd}-й тур УПЛ.'))
    if c.get('coach'):
        qa.append((f'Хто головний тренер «{nm}»?', f'{c["coach"]} (за даними upl.ua).'))
    if c.get('stadium'):
        qa.append((f'Де грає «{nm}»?', f'Домашній стадіон — {c["stadium"]}, {t["city"]}.'))
    bg = S['big']
    qa.append((f'Яка найбільша перемога «{nm}»?', f'{bg["gf"]}:{bg["ga"]} над «{name(bg["opp"])}», {day(bg["d"])}.'))
    html_ = ''.join(f'<details class="qa"><summary>{e(q)}</summary><p>{e(a)}</p></details>' for q, a in qa)
    schema = {'@context': 'https://schema.org', '@type': 'FAQPage',
              'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in qa]}
    return f'<section class="card"><h2 class="h">Питання й відповіді</h2>{html_}</section>{ld(schema)}'


# ---------- insights: short facts in plain words, computed from the matches ----------
def season_ms(tid, label=None):
    label = label or CUR
    return [m for m in DATA['matches'] if m[5] == 'upl' and tid in m[1:3] and season_of(m[0], 'upl')[0] == label]


def gfga(m, t):
    return (m[3], m[4]) if m[1] == t else (m[4], m[3])


def league_run(t, upto='9999'):
    """Current run in the league: ('W'|'U'|'L', n) — wins in a row, unbeaten, or defeats in a row."""
    ms = [m for m in DATA['matches'] if m[5] in LEAGUE and t in m[1:3] and m[0] <= upto]
    if not ms:
        return None, 0
    res = []
    for m in ms:
        x, y = gfga(m, t)
        res.append('W' if x > y else 'D' if x == y else 'L')
    if res[-1] == 'L':
        n = 0
        for r in reversed(res):
            if r != 'L':
                break
            n += 1
        return 'L', n
    w = 0
    for r in reversed(res):
        if r != 'W':
            break
        w += 1
    if w >= 3:
        return 'W', w
    n = 0
    for r in reversed(res):
        if r == 'L':
            break
        n += 1
    return 'U', n


def run_text(t, upto='9999'):
    k, n = league_run(t, upto)
    if k == 'W' and n >= 3:
        return f'«{name(t)}» виграв {n} {plural(n, "матч", "матчі", "матчів")} поспіль'
    if k == 'U' and n >= 4:
        return f'«{name(t)}» без поразок {n} {plural(n, "матч", "матчі", "матчів")} поспіль'
    if k == 'L' and n >= 3:
        return f'«{name(t)}» програв {n} {plural(n, "матч", "матчі", "матчів")} поспіль'
    return ''


def fixture_insight(h, a, upto='9999'):
    """One line for an upcoming match: the most telling fact about this pairing right now."""
    meet = [m for m in DATA['matches'] if {m[1], m[2]} == {h, a} and m[0] <= upto]
    cands = []
    for t in (h, a):
        r = run_text(t, upto)
        if r:
            cands.append((3, r + '.'))
    if len(meet) >= 6:
        w, d_, l = rec(meet, h)
        if w / len(meet) >= .6:
            cands.append((4, f'«{name(h)}» виграв {w} з {len(meet)} очних матчів.'))
        elif l / len(meet) >= .6:
            cands.append((4, f'«{name(a)}» виграв {l} з {len(meet)} очних матчів.'))
    elif not meet:
        cands.append((2, 'Перша офіційна зустріч команд.'))
    if CUR in TABLES:
        pos = {r[0]: i for i, r in enumerate(TABLES[CUR][0], 1)}
        if h in pos and a in pos:
            if abs(pos[h] - pos[a]) == 1:
                cands.append((2, f'Сусіди по таблиці: {min(pos[h], pos[a])}-е проти {max(pos[h], pos[a])}-го місця.'))
            elif 1 in (pos[h], pos[a]):
                lead = h if pos[h] == 1 else a
                cands.append((1, f'Грає лідер чемпіонату — «{name(lead)}».'))
    if not cands and meet:
        w, d_, l = rec(meet, h)
        cands.append((0, f'Очні матчі: {w}–{d_}–{l} на користь «{name(h) if w >= l else name(a)}».' if w != l else f'Очні матчі: по {w} {plural(w, "перемозі", "перемоги", "перемог")} в кожного, {d_} {plural(d_, "нічия", "нічиї", "нічиїх")}.'))
    return max(cands)[1] if cands else ''


def result_insight(d, h, a):
    """One line under a played match: the hook of our news story about it, and where it links."""
    for x in ARTICLES:
        if x['slug'] == f'novyna-{h}-{a}-{d}':
            t = x['title']
            hook = t.split(': ', 1)[1] if ': ' in t else ''
            return (hook[:1].upper() + hook[1:]), f'/blog/{x["slug"]}/'
    return '', h2h_url(h, a)


def club_insights(tid, S):
    """Up to six facts for the club's overview: a big number + one sentence."""
    out = []
    nm = name(tid)
    cur = season_ms(tid) if tid in CURRENT else []
    if cur:
        home = [m for m in cur if m[1] == tid]
        if home:
            hw = sum(1 for m in home if m[3] > m[4])
            hl = sum(1 for m in home if m[3] < m[4])
            tail = ' Удома без поразок.' if hl == 0 else (f' Удома лише {hl} {plural(hl, "поразка", "поразки", "поразок")}.' if hl <= 2 else '')
            out.append((f'{hw} з {len(home)}', f'домашніх матчів сезону «{nm}» виграв.{tail}', 'good' if hw * 2 >= len(home) else 'bad'))
        cs = sum(1 for m in cur if gfga(m, tid)[1] == 0)
        out.append((str(cs), f'«сухих» матчів із {len(cur)}' + (' — більше половини ігор сезону без пропущених.' if cs * 2 > len(cur) else ' — ігор сезону без пропущених голів.'), 'good' if cs * 3 >= len(cur) else 'neutral'))
        w = sum(1 for m in cur if gfga(m, tid)[0] > gfga(m, tid)[1])
        dr = sum(1 for m in cur if m[3] == m[4])
        gf = sum(gfga(m, tid)[0] for m in cur)
        ga = sum(gfga(m, tid)[1] for m in cur)
        l_ = len(cur) - w - dr
        out.append((f'{gf}:{ga}', f'м’ячі після {len(cur)} {plural(len(cur), "матчу", "матчів", "матчів")}: {w} {plural(w, "перемога", "перемоги", "перемог")}, {dr} {plural(dr, "нічия", "нічиї", "нічиїх")}, {l_} {plural(l_, "поразка", "поразки", "поразок")}.', 'neutral'))
        sc = sorted(((k, v) for k, v in PLAYERS.items() if v.get('club') == tid and v.get('g')), key=lambda kv: (-kv[1]['g'], kv[1].get('min') or 0))
        if sc:
            k, v = sc[0]
            out.append((str(v['g']), f'{plural(v["g"], "гол забив", "голи забив", "голів забив")} {p_name(v)} — найкращий бомбардир команди в сезоні ({v["apps"]} {plural(v["apps"], "матч", "матчі", "матчів")}).', 'good'))
    rivals = sorted(((k, v) for k, v in S['opp'].items() if k in T and k != tid), key=lambda kv: -kv[1]['n'])
    if rivals:
        k, v = rivals[0]
        meet = [m for m in DATA['matches'] if {m[1], m[2]} == {tid, k}]
        wins = [m for m in meet if gfga(m, tid)[0] > gfga(m, tid)[1]]
        since = len([m for m in meet if m[0] > wins[-1][0]]) if wins else len(meet)
        if wins and since >= 4:
            out.append((str(since), f'{plural(since, "матч", "матчі", "матчів")} поспіль без перемоги над «{name(k)}». Востаннє «{nm}» виграв {day(wins[-1][0])}.', 'bad'))
        else:
            out.append((f'{v["W"]}–{v["D"]}–{v["L"]}', f'проти «{name(k)}» за всю історію, {v["n"]} {plural(v["n"], "матч", "матчі", "матчів")} (перемоги, нічиї, поразки).', 'neutral'))
    g, sv, b = S['medals']
    if g:
        others = max((sum(1 for lab in SEASONS if champion(lab) == x) for x in T if x != tid), default=0)
        out.append((str(g), f'{plural(g, "чемпіонство", "чемпіонства", "чемпіонств")} України' + (' — більше, ніж у будь-якого іншого клубу.' if g > others else '.')
                    + (f' Ще {sv} {plural(sv, "раз", "рази", "разів")} «{nm}» був другим.' if sv else ''), 'gold'))
    else:
        hist = upl_history(tid)
        if hist:
            best = min(h[1] for h in hist)
            out.append((str(len(hist)), f'{plural(len(hist), "сезон", "сезони", "сезонів")} у вищій лізі України. Найкраще місце: {best}-е.', 'neutral'))
    out.append((num(S['n']), f'офіційних {plural(S["n"], "матч", "матчі", "матчів")} «{nm}» у нашій базі з {S["ms"][0]["d"][:4]} року, {pct(S["W"], S["n"])} з них виграно.', 'neutral'))
    return out[:6]


def insight_cards(items):
    return '<div class="ins-grid">' + ''.join(f'<div class="ins {it[2]}"><div class="ins-n">{e(it[0])}</div>{it[3] if len(it) > 3 else ""}<p>{e(it[1])}</p></div>' for it in items) + '</div>'


# ---------- «Що повторюється найчастіше»: how often simple match scenarios came true ----------
# Each scenario is a predicate on (goals for, goals against) from the club's side.
# Groups keep the picks varied: one result line, one goals line, one scoring line.
SCEN = [
    ('res', 'win', lambda f, a: f > a, 'перемога {c}'),
    ('res', 'nolose', lambda f, a: f >= a, '{c} без поразки'),
    ('res', 'nowin', lambda f, a: f <= a, '{c} без перемоги'),
    ('res', 'lose', lambda f, a: f < a, 'поразка {c}'),
    ('tot', 'o25', lambda f, a: f + a >= 3, '3 голи або більше на двох'),
    ('tot', 'u25', lambda f, a: f + a <= 2, 'не більше 2 голів на двох'),
    ('tot', 'o15', lambda f, a: f + a >= 2, 'щонайменше 2 голи на двох'),
    ('btts', 'yes', lambda f, a: f > 0 and a > 0, 'забивали обидві команди'),
    ('btts', 'no', lambda f, a: f == 0 or a == 0, 'хоча б одна з команд не забила'),
    ('sc', 'scores', lambda f, a: f > 0, '{c} забиває хоча б раз'),
    ('sc', 'blank', lambda f, a: f == 0, '{c} без забитих голів'),
    ('sc', 'cs', lambda f, a: a == 0, '{c} без пропущених голів'),
    ('sc', 'conc', lambda f, a: a > 0, '{c} пропускає хоча б раз'),
]


def _upl_before(t, upto, where=None):
    ms = [m for m in DATA['matches'] if m[5] == 'upl' and t in m[1:3] and m[0] <= upto]
    if where == 'home':
        ms = [m for m in ms if m[1] == t]
    elif where == 'away':
        ms = [m for m in ms if m[2] == t]
    return ms


_BASE = {}


def scen_base(key, upto):
    """League-wide rate of a scenario in the last two seasons — what is 'normal'."""
    lab = season_of(min(upto, TODAY), 'upl')[0]
    ck = (key, lab)
    if ck not in _BASE:
        y = int(lab[:4])
        labs = {lab, f'{y - 1}/{str(y)[2:]}'}
        ms = [m for m in DATA['matches'] if m[5] == 'upl' and season_of(m[0], 'upl')[0] in labs and m[0] <= upto]
        g, k, fn, _ = next(s for s in SCEN if (s[0], s[1]) == key)
        # both sides of every match count, so the base is symmetric for team-side scenarios
        hits = sum(fn(m[3], m[4]) for m in ms) + sum(fn(m[4], m[3]) for m in ms)
        _BASE[ck] = hits / (2 * len(ms)) if ms else .5
    return _BASE[ck]


def patterns(t, upto='9999', n=10, where=None, top=3):
    """The scenarios that came true most often in the club's last n UPL matches (optionally home/away only).
    Returns [(hits, n, text, key)], strongest first: a high hit rate that is also well above the league norm."""
    ms = _upl_before(t, upto, where)[-n:]
    if len(ms) < 6:
        return []
    out = []
    for g, k, fn, txt in SCEN:
        hits = sum(1 for m in ms if fn(*gfga(m, t)))
        r = hits / len(ms)
        if r < .7:
            continue
        lift = r - scen_base((g, k), upto)
        if lift < .12:
            continue
        out.append((r + lift, g, hits, len(ms), txt.replace('{c}', f'«{name(t).split(" / ")[0]}»'), (g, k), fn))
    out.sort(key=lambda x: -x[0])
    picked, used = [], set()
    for sc, g, hits, nn, txt, key, fn in out:
        if g in used:
            continue
        used.add(g)
        picked.append((hits, nn, txt, key, dots_html(ms, t, fn)))
        if len(picked) == top:
            break
    return picked


def _where_txt(where, n, lg='Прем’єр-лізі'):
    w = {'home': 'домашніх ', 'away': 'виїзних '}.get(where, '')
    return f'останніх {w}матчів у {lg}'


def pattern_cards(t):
    """Club overview: up to 4 cards — the last 10 matches overall, then home and away."""
    items, keys = [], set()
    for where, n in ((None, 10), ('home', 8), ('away', 8)):
        for hits, nn, txt, key, dots in patterns(t, n=n, where=where, top=2):
            if key[0] in keys and not (where and hits == nn and key not in keys):
                continue
            keys |= {key[0], key}
            items.append((f'{hits} з {nn}', f'{_where_txt(where, nn)}: {txt}.', 'good' if hits == nn else 'neutral', dots))
    return items[:4]


def fixture_pattern(h, a, upto='9999'):
    """The scenario that most often came true for both sides: the hosts at home and the guests away.
    Only match-level scenarios (goals in the match, both teams scoring) — they read the same from either side."""
    best = None
    hm, am = _upl_before(h, upto, 'home')[-8:], _upl_before(a, upto, 'away')[-8:]
    if len(hm) < 5 or len(am) < 5:
        return None
    for g, k, fn, txt in SCEN:
        if g not in ('tot', 'btts'):
            continue
        x = sum(1 for m in hm if fn(m[3], m[4]))
        y = sum(1 for m in am if fn(m[3], m[4]))
        r = (x + y) / (len(hm) + len(am))
        if r < .7 or min(x / len(hm), y / len(am)) < .6:
            continue
        sc = r - scen_base((g, k), upto)
        if sc < .1:
            continue
        if not best or sc > best[0]:
            best = (sc, x, len(hm), y, len(am), txt)
    if not best:
        return None
    _, x, n1, y, n2, txt = best
    sh = lambda t: name(t).split(' / ')[0]
    return (f'Найчастіший сценарій: {txt}. Так було в {x} з {n1} останніх домашніх матчів «{sh(h)}» '
            f'і в {y} з {n2} останніх виїзних матчів «{sh(a)}».')


def form_card(tid):
    fm = form_of(tid, CUR)
    if not fm:
        return ''
    w = sum(1 for f in fm if f[0] == 'W')
    d_ = sum(1 for f in fm if f[0] == 'D')
    l_ = len(fm) - w - d_
    return (f'<div class="card now"><div class="k-acc">Форма: останні {len(fm)} матчів</div><div class="big-form">{form_html(fm)}</div>'
            f'<p>{w} {plural(w, "перемога", "перемоги", "перемог")}, {d_} {plural(d_, "нічия", "нічиї", "нічиїх")}, {l_} {plural(l_, "поразка", "поразки", "поразок")}. '
            'Найсвіжіший матч праворуч. Натисніть на рахунок, щоб побачити суперника.</p></div>')


def next_card(tid):
    nx = [m for m in FIXTURES if tid in (m[2], m[3])]
    pp = [m for m in POSTPONED if tid in (m[2], m[3])]
    if not nx:
        return ''
    d, tm, h, a, rnd, _c = nx[0]
    ins = fixture_insight(h, a)
    pv = next((x for x in ARTICLES if x['slug'] == f'prevyu-{h}-{a}-{d}'), None)
    u = h2h_url(h, a)
    more = f'<a href="/blog/{pv["slug"]}/">Прев’ю матчу →</a>' if pv else (f'<a href="{u}">Історія зустрічей →</a>' if u else '')
    return (f'<div class="card now" data-lgnext="upl|{tid}|{d}|{h}|{a}"><div class="k-acc">Наступний матч</div><div class="nm2"><div>{crest(h, 26)}<b>{e(name(h))}</b></div><div>{crest(a, 26)}<b>{e(name(a))}</b></div></div>'
            f'<div class="note">{e(when(d, tm))} · {"вдома" if h == tid else "у гостях"} · {rnd}-й тур</div>'
            + (f'<p>{e(ins)}</p>' if ins else '')
            + (('<h3 class="h3 mt8">На що звернути увагу</h3><ul class="sw">' + ''.join(f'<li>{e(x)}</li>' for x in mu) + '</ul>') if (mu := matchup_lines(tid, a if h == tid else h, h == tid)) else '')
            + (f'<p class="note">{e(fp)}</p>' if (fp := fixture_pattern(h, a)) else '')
            + (f'<p class="note">Ще {len(pp)} {plural(len(pp), "перенесений матч", "перенесені матчі", "перенесених матчів")} без нової дати.</p>' if pp else '')
            + (f'<p>{more}</p>' if more else '') + '</div>')


def rival_card(tid, S):
    rivals = sorted(((k, v) for k, v in S['opp'].items() if k in T and k != tid), key=lambda kv: -kv[1]['n'])
    if not rivals:
        return ''
    k, v = rivals[0]
    u = h2h_url(tid, k)
    return (f'<div class="card"><h2 class="h">Головне протистояння</h2><div class="nm">{crest(tid, 28)} {e(name(tid))} — {e(name(k))} {crest(k, 28)}</div>'
            f'<div class="tri"><div><b class="w">{v["W"]}</b><span>перемог «{e(name(tid))}»</span></div><div><b>{v["D"]}</b><span>нічиїх</span></div>'
            f'<div><b class="l">{v["L"]}</b><span>перемог «{e(name(k))}»</span></div></div>'
            + (f'<a href="{u}">Усі {v["n"]} {plural(v["n"], "матч", "матчі", "матчів")} →</a>' if u else '') + '</div>')


def history_card(tid, S):
    c = {k: quoted(v) if isinstance(v, str) else v for k, v in CLUBS.get(tid, {}).items()}
    g, sv, b = S['medals']
    bits = []
    if founded(c):
        bits.append(f'Засновано {founded(c)} року.')
    if c.get('stadium'):
        bits.append(f'Стадіон — {c["stadium"]}.')
    if c.get('coach'):
        bits.append(f'Головний тренер — {c["coach"]}.')
    if not bits:
        bits.append(f'{T[tid]["city"]}. У нашій базі з {S["ms"][0]["d"][:4]} року.')
    med = ', '.join(x for x in (f'{g} золотих' if g else '', f'{sv} срібних' if sv else '', f'{b} бронзових' if b else '') if x)
    return (f'<div class="card"><h2 class="h">Коротко про клуб</h2><p>{e(" ".join(bits))}</p>'
            + (f'<p>Медалі чемпіонату України: <b class="gold">{e(med)}</b>.</p>' if med else '')
            + '<a href="#tab-istoriia" data-tab-link="istoriia">Усі сезони й рекорди →</a></div>')


def team_page(tid, S, index):
    t = T[tid]
    first = S['ms'][0]['d']
    g, s_, b = S['medals']
    c = CLUBS.get(tid, {})
    current = tid in CURRENT
    title = f'{t["uk"]}: таблиця, розклад, статистика і історія клубу | WhatIfSpot'
    desc = (f'«{t["uk"]}»: ' + (f'{place(tid, CUR)[0]}-е місце в УПЛ {CUR}, ' if current else '')
            + (f'{g} {plural(g, "чемпіонство", "чемпіонства", "чемпіонств")} України, ' if g else '')
            + f'{num(S["n"])} {plural(S["n"], "матч", "матчі", "матчів")} з {first[:4]} року. Розклад, форма, склад, рекорди, суперники, новини'
            + (f', стадіон {c["stadium"]}' if c.get('stadium') else '') + '.')
    extra = ld({'@context': 'https://schema.org', '@graph': [
        {'@type': 'SportsTeam', 'name': t['uk'], 'alternateName': t['en'], 'sport': 'Football',
         'location': {'@type': 'Place', 'name': t['city'] + ', Україна'}, 'url': f'{SITE}/team/{tid}/'},
        {'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'WhatIfSpot', 'item': SITE + '/'},
            {'@type': 'ListItem', 'position': 2, 'name': 'Клуби', 'item': SITE + '/teams/'},
            {'@type': 'ListItem', 'position': 3, 'name': t['uk'], 'item': f'{SITE}/team/{tid}/'}]}]})
    p = [head(title, desc, f'/team/{tid}/', index, extra), crumbs(('Клуби', '/teams/'), (t['uk'], None))]
    if current:
        rows = TABLES[CUR][0]
        pl = place(tid, CUR)[0]
        r = rows[pl - 1]
        gap = rows[0][7] - r[7]
        sub = (f'{pl}-е місце в УПЛ {CUR} · {r[7]} {plural(r[7], "очко", "очки", "очок")}'
               + (f' · на {gap} {plural(gap, "очко", "очки", "очок")} позаду лідера' if pl > 1 else ' · лідер чемпіонату'))
    else:
        sub = f'{t["city"]} · у базі з {first[:4]} року · {num(S["n"])} {plural(S["n"], "матч", "матчі", "матчів")}'
    note = f'<div class="note mt8">{e(t["note"])}</div>' if t.get('note') else ''
    col = COLORS.get(tid)
    tabs = [('ohliad', 'Огляд')] + ([('matchi', 'Результати'), ('kalendar', 'Календар'), ('tablytsia', 'Таблиця'), ('sklad', 'Склад')] if current else []) + [('istoriia', 'Історія'), ('novyny', 'Новини')]
    eu_html = eu_club_block(tid) if EU['seasons'] else ''
    if eu_html:
        tabs.insert(-2, ('yevrokubky', 'Єврокубки'))
    cup_html = eu_club_block(tid, ('ucup',), UCUP['seasons']) if UCUP['seasons'] else ''
    if cup_html:
        tabs.insert(-2, ('kubok', 'Кубок України'))
    tabnav = ('<nav class="ctabs" aria-label="Розділи клубу">'
              + ''.join(f'<a href="#tab-{k}" data-tab-link="{k}"' + (' class="on"' if i == 0 else '') + f'>{e(v)}</a>' for i, (k, v) in enumerate(tabs)) + '</nav>')
    star = f'<button type="button" class="mystar" data-club="{tid}">☆ Мій клуб</button>' if current else ''
    style = f' style="--club:{col}"' if col else ''
    p.append(f'<section class="club-hero{" tinted" if col else ""}"{style}><div class="ch-top">{crest(tid, 84)}<div class="ch-t"><h1 class="h">{e(t["uk"])}</h1>'
             f'<div class="sub">{e(sub)}</div>{note}</div>{star}</div>{tabnav}</section>')
    # --- Огляд (the winter-pause note belongs here, not above every tab)
    ov = [pause_box()] if current else []
    S_ = play_style(tid) if current else None
    if current:
        o = lambda n, h: f'<div class="oi" style="order:{n}">{h}</div>' if h else ''   # order = phone order (one column)
        left = o(1, next_card(tid)) + o(5, style_card(tid, S_) if S_ else '')
        right = o(2, form_card(tid)) + o(3, state_card(tid)) + o(4, strengths_card(tid)) + o(6, patterns_card(tid))
        ov.append(f'<section class="two ov-grid"><div class="col">{left}</div><div class="col">{right}</div></section>')
    else:
        ov.append(f'<section><h2 class="h">Головне в цифрах</h2>{insight_cards(club_insights(tid, S))}</section>')
    ov.append(ask_box(tid))
    ov.append(f'<section class="two">{history_card(tid, S)}{rival_card(tid, S)}</section>')
    mine = [x for x in ARTICLES if tid in x.get('clubs', [])]
    if mine:
        ov.append('<section class="card"><div class="sec-head"><h2 class="h">Новини клубу</h2><a href="#tab-novyny" data-tab-link="novyny">Усі →</a></div>'
                  + ''.join(f'<a class="row-link" href="/blog/{x["slug"]}/"><span class="sec sec-{section_of(x)[0]}">{e(section_of(x)[1])} · {e(day(x["date"]))}</span>'
                            f'<b>{e(x["title"])}</b></a>' for x in mine[:3]) + '</section>')
    panes = {'ohliad': '\n'.join(ov)}
    # --- Матчі і Склад
    if current:
        pc = path_chart(CUR, tid)
        # results of the season in every competition, grouped like Flashscore: a header whenever the competition changes
        y0 = int(CUR[:4])
        allc = sorted((m for m in DATA['matches'] if tid in m[1:3] and f'{y0}-07-01' <= m[0] <= f'{y0 + 1}-06-30'), reverse=True)
        grp, last = [], None
        for m in allc:
            if m[5] != last:
                grp.append((m[5], []))
                last = m[5]
            grp[-1][1].append(m)
        res = ''.join(f'<div class="rnd"><h3 class="h3">{e(COMP_UK.get(c, c))}</h3><div class="scroll"><table class="tbl res"><tbody>'
                      + ''.join(res_row(m, tid) for m in g) + '</tbody></table></div></div>' for c, g in grp)
        panes['matchi'] = (f'<section class="card"><h2 class="h">Результати сезону {e(CUR)}</h2><div data-page="8">{res}</div>'
                           '<p class="note">Поки лише чемпіонат: єврокубки після вересня 2025 і Кубок України додамо, щойно знайдемо безкоштовне джерело.</p></section>'
                           + (f'<section class="card"><h2 class="h">Місце після кожного туру</h2><div class="chart scroll">{pc}</div></section>' if pc else ''))
        allfx = [m for m in FIXTURES if tid in (m[2], m[3])]
        panes['kalendar'] = (fixtures_block(tid) + (('<section class="card"><h2 class="h">Усі матчі, що залишились</h2><div class="scroll"><table class="tbl res"><tbody>'
                             + ''.join(f'<tr><td class="note nowrap">{e(when(d, t_))}</td><td class="note">{rnd}-й тур</td><td class="r">{link(h, True)}</td><td class="n note">—</td><td>{link(w, True)}</td></tr>'
                                       for d, t_, h, w, rnd, _c in allfx) + '</tbody></table></div><p class="note">Розклад чемпіонату з upl.ua; час київський.</p></section>') if len(allfx) > 5 else ''))
        panes['tablytsia'] = upl_table_centre((tid,))
        panes['sklad'] = squad_block(tid)
    # --- Історія
    hist = []
    story = ''.join(f'<p>{e(x)}</p>' for x in team_story(tid, S))
    hist.append(f'<section class="two"><div class="card story"><h2 class="h">Про клуб</h2>{story}</div>{info_card(tid, S)}</section>')
    ua = [(k, v) for k, v in S['seasons'] if v['c'] == 'upl']
    su = [(k, v) for k, v in S['seasons'] if v['c'] == 'ussr']
    if ua:
        tr = []
        for k, v in reversed(ua):
            pl_ = place(tid, k) if k in TABLES else None
            plc = (('🏆 ' if champion(k) == tid else '') + str(pl_[0])) if pl_ else '—'
            if k in UNFINISHED and pl_:
                plc = f'{pl_[0]} <span class="note">не завершено</span>'
            elif k == CUR and pl_:
                plc = f'{pl_[0]} <span class="note">зараз</span>'
            tr.append(f'<tr><td><a href="/league/upl/{slug_season(k)}/">{e(k)}</a></td><td class="n b">{plc}</td><td class="n">{v["n"]}</td>'
                      f'<td class="n">{v["W"]}–{v["D"]}–{v["L"]}</td><td class="n hide-s">{v["gf"]}:{v["ga"]}</td></tr>')
        hist.append('<section class="card"><h2 class="h">Сезони в Прем’єр-лізі</h2><div class="scroll"><table class="tbl" data-page="15"><thead><tr><th>Сезон</th><th class="n">Місце</th>'
                    '<th class="n">Матчі</th><th class="n">В–Н–П</th><th class="n hide-s">М’ячі</th></tr></thead><tbody>' + ''.join(tr) + '</tbody></table></div></section>')
    fx = facts(S, tid)
    if fx:
        hist.append(f'<section><h2 class="h">Рекорди</h2><div class="grid">{fx}</div></section>')
    comps = ''.join(f'<tr><td>{comp_link(c_)}</td><td class="n">{num(v["n"])}</td><td class="n">{num(v["W"])}–{num(v["D"])}–{num(v["L"])}</td></tr>' for c_, v in S['comps'])
    top = sorted(S['opp'].items(), key=lambda kv: -kv[1]['n'])[:10]
    opp = ''
    for k, v in top:
        u = h2h_url(tid, k)
        opp += (f'<tr><td>{link(k, True)}</td><td class="n">{v["n"]}</td><td class="n">{v["W"]}–{v["D"]}–{v["L"]}</td><td class="n hide-s">{pct(v["W"], v["n"])}</td>'
                + (f'<td class="n"><a href="{u}">історія →</a></td>' if u else '<td></td>') + '</tr>')
    hist.append('<section class="two"><div class="card"><h2 class="h">Найчастіші суперники</h2><div class="scroll"><table class="tbl"><thead><tr><th>Суперник</th><th class="n">Матчі</th>'
                '<th class="n">В–Н–П</th><th class="n hide-s">% перемог</th><th></th></tr></thead><tbody>' + opp + '</tbody></table></div></div>'
                '<div class="card"><h2 class="h">Турніри</h2><div class="scroll"><table class="tbl"><thead><tr><th>Турнір</th><th class="n">Матчі</th><th class="n">В–Н–П</th></tr></thead><tbody>'
                + comps + '</tbody></table></div></div></section>')
    if su:
        tr = ''.join(f'<tr><td>{e(k)}</td><td class="n">{v["n"]}</td><td class="n">{v["W"]}–{v["D"]}–{v["L"]}</td><td class="n">{v["gf"]}:{v["ga"]}</td></tr>' for k, v in reversed(su))
        hist.append(f'<section class="card"><details><summary class="h2s">Чемпіонат СРСР: {len(su)} {plural(len(su), "сезон", "сезони", "сезонів")}</summary>'
                    '<div class="scroll"><table class="tbl" data-page="15"><thead><tr><th>Сезон</th><th class="n">Матчі</th><th class="n">В–Н–П</th><th class="n">М’ячі</th></tr></thead><tbody>'
                    + tr + '</tbody></table></div></details></section>')
    hist.append(faq(tid, S))
    panes['istoriia'] = '\n'.join(hist)
    if eu_html:
        panes['yevrokubky'] = eu_html
    if cup_html:
        panes['kubok'] = cup_html
    # --- Новини
    nw = ''
    if mine:
        nw += '<section class="posts" data-page="12">' + ''.join(post_card(x) for x in mine) + '</section>'
    nw += news_block(tid)
    panes['novyny'] = nw or '<section class="card"><p>Матеріалів про клуб поки немає.</p></section>'
    for i, (k, _v) in enumerate(tabs):
        p.append(f'<div class="tabpane" id="tab-{k}" data-tab="{k}"' + ('' if i == 0 else ' hidden') + f'>{panes.get(k, "")}</div>')
    p.append(foot())
    return '\n'.join(p)


# ---------- league pages ----------
MONTHS_NOM = ['', 'Січень', 'Лютий', 'Березень', 'Квітень', 'Травень', 'Червень', 'Липень', 'Серпень', 'Вересень', 'Жовтень', 'Листопад', 'Грудень']


def season_results(label):
    """Every result of the season: by round where upl.ua gives round numbers, otherwise by month."""
    ms = [m for m in DATA['matches'] if m[5] == 'upl' and season_of(m[0], 'upl')[0] == label]
    by = defaultdict(list)
    has_rounds = any(ROUNDS.get('|'.join(m[:3])) for m in ms)
    for m in ms:
        by[ROUNDS.get('|'.join(m[:3])) if has_rounds else m[0][:7]].append(m)
    keys = sorted((k for k in by if k), reverse=True)
    out = []
    for k in keys:
        rows = ''.join(f'<tr><td class="note">{e(day(d, False))}</td><td class="r">{link(h, True)}</td><td class="n score">{gh}:{ga}</td><td>{link(a, True)}</td></tr>'
                       for d, h, a, gh, ga, _c in sorted(by[k]))
        title = f'{k}-й тур' if has_rounds else f'{MONTHS_NOM[int(k[5:])]} {k[:4]}'
        out.append(f'<details{" open" if k == keys[0] else ""}><summary>{title} · {len(by[k])} {plural(len(by[k]), "матч", "матчі", "матчів")}</summary><div class="scroll"><table class="tbl res"><tbody>{rows}</tbody></table></div></details>')
    return ''.join(out)


def season_intro(label):
    rows, _ = TABLES[label]
    if not rows or label == '1992':
        return ''
    ms = [m for m in DATA['matches'] if m[5] == 'upl' and season_of(m[0], 'upl')[0] == label]
    goals = sum(m[3] + m[4] for m in ms)
    n_ = SEASONS.index(label) + 1
    att = max(rows, key=lambda r: r[5])
    dfn = min(rows, key=lambda r: r[6] / max(r[1], 1))
    big = max(ms, key=lambda m: (abs(m[3] - m[4]), m[3] + m[4])) if ms else None
    ps = []
    if label == CUR:
        a, b2 = rows[0], rows[1]
        ps.append(f'Прем’єр-ліга {label}: {n_}-й сезон чемпіонату України, {len(rows)} команд. Після {a[1]} {plural(a[1], "матчу", "матчів", "матчів")} '
                  + f'лідирує «{name(a[0])}» з {a[7]} {plural(a[7], "очком", "очками", "очками")}; «{name(b2[0])}» відстає на {a[7] - b2[7]} '
                  + f'{plural(a[7] - b2[7], "очко", "очки", "очок")}. На дні таблиці — «{name(rows[-1][0])}».')
    else:
        ch = champion(label)
        if label in UNFINISHED:
            ps.append(f'Прем’єр-ліга {label}: {n_}-й сезон чемпіонату України. {UNFINISHED[label]} На момент зупинки першим ішов «{name(rows[0][0])}».')
        else:
            pl = [r[0] for r in rows if r[0] != ch][:2]
            ps.append(f'Прем’єр-ліга {label}: {n_}-й сезон чемпіонату України, {len(rows)} команд. Чемпіон: «{name(ch)}», '
                      f'друге місце посів «{name(pl[0])}», третє «{name(pl[1])}». Останнє місце посів «{name(rows[-1][0])}».')
    ps.append(f'У сезоні зіграно {len(ms)} {plural(len(ms), "матч", "матчі", "матчів")} і забито {goals} {plural(goals, "гол", "голи", "голів")} '
              f'({dec(goals / max(len(ms), 1), 2)} за гру). Найкраща атака в «{name(att[0])}» ({att[5]}), найнадійніша оборона в «{name(dfn[0])}» '
              f'({dfn[6]} {plural(dfn[6], "пропущений", "пропущені", "пропущених")}).'
              + (f' Найбільша перемога: {name(big[1])} {big[3]}:{big[4]} {name(big[2])} ({day(big[0])}).' if big else ''))
    return '<section class="card story">' + ''.join(f'<p>{e(x)}</p>' for x in ps) + '</section>'



def season_story(label):
    """«Як минув сезон»: the title race, the champion's run, the fight at the bottom, the season's streaks — counted from the
    season's matches (2 points a win until 1994/95, like the tables). Finished seasons only."""
    if label == CUR or label in UNFINISHED or label == '1992' or label not in TABLES:
        return ''
    rows, official = TABLES[label]
    ch = champion(label)
    ms = sorted(m for m in DATA['matches'] if m[5] == 'upl' and season_of(m[0], 'upl')[0] == label)
    if not rows or not ch or len(ms) < 60:
        return ''
    win = 2 if start_year(label) < 1995 else 3
    q = lambda t: f'«{name(t)}»'
    ps = []
    # 1 — the title race: when the champion went top for good, the final margin
    pts, played, leader_at = defaultdict(int), defaultdict(int), []
    for d in sorted({m[0] for m in ms}):
        for m in (x for x in ms if x[0] == d):
            for t, f, g in ((m[1], m[3], m[4]), (m[2], m[4], m[3])):
                pts[t] += win if f > g else 1 if f == g else 0
                played[t] += 1
        top = max(pts.items(), key=lambda kv: kv[1])
        leader_at.append((d, top[0]))
    since = None
    for d, t in reversed(leader_at):
        if t != ch:
            break
        since = d
    r1 = next(r for r in rows if r[0] == ch)
    r2 = next(r for r in rows if r[0] != ch)
    gap = r1[7] - r2[7]
    p1 = (f'{q(ch)} став чемпіоном з {r1[7]} {plural(r1[7], "очком", "очками", "очками")}: {r1[2]} {plural(r1[2], "перемога", "перемоги", "перемог")}, '
          f'{r1[3]} {plural(r1[3], "нічия", "нічиї", "нічиїх")} і ' + (f'{r1[4]} {plural(r1[4], "поразка", "поразки", "поразок")}. ' if r1[4] else 'жодної поразки. '))
    p1 += (f'Відрив від {q(r2[0])} становить {gap} {plural(gap, "очко", "очки", "очок")}.' if gap > 0 else f'«{name(r2[0])}» набрав стільки ж очок — усе вирішили додаткові показники.')
    if since and since != ms[0][0]:
        n_after = sum(1 for m in ms if m[0] >= since and ch in m[1:3])
        p1 += f' Першим у таблиці {q(ch)} став {day(since)} і до кінця сезону ({n_after} {plural(n_after, "матч", "матчі", "матчів")}) лідерства не віддав.'
    elif since:
        p1 += f' {q(ch)} очолював таблицю від першого туру до останнього.'
    ps.append(p1)
    # 2 — the champion: home and away, its longest run
    hm = [m for m in ms if m[1] == ch]
    am = [m for m in ms if m[2] == ch]
    ph = sum(win if m[3] > m[4] else 1 if m[3] == m[4] else 0 for m in hm)
    pa_ = sum(win if m[4] > m[3] else 1 if m[3] == m[4] else 0 for m in am)
    def run(t, ok):
        best = cur = 0
        for m in ms:
            if t not in m[1:3]:
                continue
            f, g = (m[3], m[4]) if m[1] == t else (m[4], m[3])
            cur = cur + 1 if ok(f, g) else 0
            best = max(best, cur)
        return best
    teams = [r[0] for r in rows]
    unb = run(ch, lambda f, g: f >= g)
    ps.append(f'Удома чемпіон набрав {ph} {plural(ph, "очко", "очки", "очок")} з {len(hm) * win} можливих, на виїзді {pa_} з {len(am) * win}. '
              + (f'Найдовша серія без поразок: {unb} {plural(unb, "матч", "матчі", "матчів")}' + (', тобто увесь сезон.' if r1[4] == 0 else '.') if unb >= 5 else ''))
    # 3 — the season's runs
    bw = max(teams, key=lambda t: run(t, lambda f, g: f > g))
    nw = run(bw, lambda f, g: f > g)
    bl = max(teams, key=lambda t: run(t, lambda f, g: f <= g))
    nl = run(bl, lambda f, g: f <= g)
    hw = sum(1 for m in ms if m[3] > m[4])
    dr = sum(1 for m in ms if m[3] == m[4])
    p3 = f'Найдовша переможна серія сезону була у {q(bw)}: {nw} {plural(nw, "перемога", "перемоги", "перемог")} поспіль. '
    if nl >= 5:
        p3 += f'Найдовше без перемог грав {q(bl)}: {nl} {plural(nl, "матч", "матчі", "матчів")} поспіль. '
    p3 += f'Господарі виграли {pct(hw, len(ms))} матчів, внічию завершилися {pct(dr, len(ms))}.'
    ps.append(p3)
    # 4 — the bottom
    last, pen = rows[-1], rows[-2] if len(rows) > 2 else None
    if pen:
        ps.append(f'Унизу таблиці {q(last[0])} ({last[7]} {plural(last[7], "очко", "очки", "очок")}, {last[2]} {plural(last[2], "перемога", "перемоги", "перемог")}) '
                  f'і {q(pen[0])} ({pen[7]} {plural(pen[7], "очко", "очки", "очок")}).')
    return ('<section class="card story"><h2 class="h">Як минув сезон</h2>' + ''.join(f'<p>{e(x)}</p>' for x in ps)
            + f'<p class="note">Перебіг сезону пораховано з результатів матчів ({win} очки за перемогу)' + ('; підсумкова таблиця офіційна, з upl.ua.' if official else '; офіційні підсумки могли відрізнятися через зняті очки.') + '</p></section>')

def league_intro(titles):
    rank = sorted(titles.items(), key=lambda kv: -kv[1])
    lst = ', '.join(f'«{name(k)}» ({v})' for k, v in rank)
    cnt = defaultdict(int)
    for m in DATA['matches']:
        if m[5] == 'upl':
            cnt[m[1]] += 1
            cnt[m[2]] += 1
    most = max(cnt.items(), key=lambda kv: kv[1])
    clubs = len(cnt)
    ps = [f'Чемпіонат України з футболу (з 2008 року це Прем’єр-ліга) проводиться з 1992 року. За {len(SEASONS)} '
          f'{plural(len(SEASONS), "сезон", "сезони", "сезонів")} у вищому дивізіоні зіграли {clubs} {plural(clubs, "клуб", "клуби", "клубів")}, '
          f'а чемпіонами ставали {len(rank)} {plural(len(rank), "команда", "команди", "команд")}: {lst}.',
          f'Найбільше матчів у лізі провів «{name(most[0])}»: {num(most[1])}. Нижче чемпіони й призери кожного сезону, рейтинг титулів і вічна таблиця за всі роки.']
    return '<section class="card story">' + ''.join(f'<p>{e(x)}</p>' for x in ps) + '</section>'


def pause_box():
    """«УПЛ на зимовій паузі» (owner 21.12): when the next UPL round is more than 14 days away. src/search.js counts the days
    and removes it on the day of the round."""
    if not FIXTURES or (date.fromisoformat(FIXTURES[0][0]) - date.fromisoformat(TODAY)).days <= 14:
        return ''
    d, _tm, _h, _a, rnd, _c = FIXTURES[0]
    tours = int(rnd) - 1 if rnd else None
    winter = date.fromisoformat(d).month in (1, 2, 3)
    title = 'УПЛ на зимовій паузі' if winter else 'В УПЛ перерва'
    left = (date.fromisoformat(d) - date.fromisoformat(TODAY)).days
    return (f'<div class="pz" data-pause="{d}"><span class="pz-i">{"❄️" if winter else "⏸️"}</span><div><b>{title}</b>'
            f'<p>Наступний тур, {rnd}-й, стартує {e(when(d))}, <span class="pz-days">через {left} {plural(left, "день", "дні", "днів")}</span>.'
            + (f' Таблиця показує стан після {tours} {plural(tours, "туру", "турів", "турів")}.' if tours else '') + '</p>'
            f'<div class="pz-l"><a href="/liha/anhliia/">АПЛ зараз</a><a href="/liha/ispaniia/">Ла Ліга</a><a href="/blog/fakty/">Цей день в історії</a><a href="/spytai/">Спитай</a></div></div></div>')


def tabbed(hero_inner, tabs, tint=None, after_hero=''):
    """Hero with tab navigation + one pane per tab (all content stays in the HTML)."""
    tabs = [t for t in tabs if t[2]]
    nav = ('<nav class="ctabs" aria-label="Розділи">' + ''.join(f'<a href="#tab-{k}" data-tab-link="{k}"' + (' class="on"' if i == 0 else '') + f'>{e(lab)}</a>'
                                                            for i, (k, lab, _h) in enumerate(tabs)) + '</nav>') if len(tabs) > 1 else ''
    style = f' style="--club:{tint}"' if tint else ''
    out = f'<section class="club-hero{" tinted" if tint else ""}"{style}>{hero_inner}{nav}</section>{after_hero}'
    for i, (k, _lab, html_) in enumerate(tabs):
        out += f'<div class="tabpane" id="tab-{k}" data-tab="{k}"' + ('' if i == 0 else ' hidden') + f'>{html_}</div>'
    return out


def season_insights(label):
    rows, _ = TABLES[label]
    if not rows:
        return []
    ms = [m for m in DATA['matches'] if m[5] == 'upl' and season_of(m[0], 'upl')[0] == label]
    out = []
    a, b2 = rows[0], rows[1]
    if label == CUR:
        out.append((str(a[7]), f'очок у лідера «{name(a[0])}» після {a[1]} {plural(a[1], "матчу", "матчів", "матчів")}; «{name(b2[0])}» відстає на {a[7] - b2[7]}.', 'good'))
    elif champion(label):
        ch = champion(label)
        r = next(x for x in rows if x[0] == ch)
        out.append((str(r[7]), f'очок набрав чемпіон «{name(ch)}»: {r[2]} {plural(r[2], "перемога", "перемоги", "перемог")}, {r[3]} {plural(r[3], "нічия", "нічиї", "нічиїх")}, {r[4]} {plural(r[4], "поразка", "поразки", "поразок")}.', 'gold'))
    att = max(rows, key=lambda r: r[5])
    out.append((str(att[5]), f'голів забив «{name(att[0])}», це найкраща атака сезону.', 'good'))
    dfn = min(rows, key=lambda r: r[6] / max(r[1], 1))
    out.append((str(dfn[6]), f'{plural(dfn[6], "пропущений", "пропущені", "пропущених")} у «{name(dfn[0])}», це найнадійніша оборона.', 'good'))
    if ms:
        goals = sum(m[3] + m[4] for m in ms)
        draws = sum(1 for m in ms if m[3] == m[4])
        out.append((dec(goals / len(ms), 2), f'гола в середньому за матч: {goals} {plural(goals, "гол", "голи", "голів")} у {len(ms)} {plural(len(ms), "матчі", "матчах", "матчах")}, {pct(draws, len(ms))} нічиїх.', 'neutral'))
        big = max(ms, key=lambda m: (abs(m[3] - m[4]), m[3] + m[4]))
        out.append((f'{big[3]}:{big[4]}', f'найбільша перемога сезону: «{name(big[1])}» — «{name(big[2])}», {day(big[0])}.', 'neutral'))
    if label == CUR:
        sc = sorted(((k, v) for k, v in PLAYERS.items() if v.get('g')), key=lambda kv: (-kv[1]['g'], kv[1].get('min') or 0))
        if sc:
            k, v = sc[0]
            out.append((str(v['g']), f'{plural(v["g"], "гол забив", "голи забив", "голів забив")} {p_name(v)} («{name(v["club"])}») — найкращий бомбардир сезону.', 'good'))
    else:
        last = rows[-1]
        out.append((f'{len(rows)}-е', f'місце й {last[7]} {plural(last[7], "очко", "очки", "очок")} у «{name(last[0])}», найслабшого клубу сезону.', 'bad'))
    return out[:6]


def season_page(label):
    rows, official = TABLES[label]
    cur = label == CUR
    ch = champion(label)
    title = f'УПЛ {label}: таблиця, результати, лідери' + (' і розклад' if cur else ' і чемпіон') + ' | WhatIfSpot'
    desc = (f'Прем’єр-ліга {label}: турнірна таблиця, ' + (f'лідер — {name(rows[0][0])}, форма команд, розклад найближчого туру, бомбардири, огляди турів.' if cur and rows else
            f'чемпіон — {name(ch)}, найкраща атака й оборона, результати.' if ch else 'результати і статистика сезону.'))
    p = [head(title, desc, f'/league/upl/{slug_season(label)}/', official), crumbs(('Прем’єр-ліга', '/league/upl/'), (label, None))]
    i = SEASONS.index(label)
    nav = ''.join(f'<a class="pill" href="/league/upl/{slug_season(SEASONS[j])}/">{"← " if j < i else ""}{e(SEASONS[j])}{" →" if j > i else ""}</a>'
                  for j in (i - 1, i + 1) if 0 <= j < len(SEASONS))
    status = ('Сезон триває' if cur else UNFINISHED.get(label) or (f'Чемпіон — {name(ch)}' if ch else ''))
    hero = f'<div class="ch-top"><div class="ch-t"><h1 class="h">Прем’єр-ліга {e(label)}</h1><div class="sub">{e(status)}</div></div><div class="navs">{nav}</div></div>'
    main = ''
    if label == '1992':
        main = ('<section class="card"><p>Перший чемпіонат незалежної України (весна 1992) пройшов у двох групах із фінальним матчем: «Таврія» перемогла «Динамо» 1:0. '
                'Тому загальна таблиця для нього не будується.</p></section>')
    else:
        o = lambda n, h: f'<div class="oi" style="order:{n}">{h}</div>' if h else ''
        left = (o(1, f'<div class="card sm"><div class="k-acc">Турнірна таблиця</div>{table_html(label, rows, official, compact=True)}</div>')
                + o(6, season_home_away(label)))
        right = o(2, season_facts_card(label)) + o(3, chart_league_minutes(label)) + o(4, season_results_split(label)) + o(5, season_comebacks(label))
        main = f'<section class="two ov-grid tbl-left"><div class="col">{left}</div><div class="col">{right}</div></section>' + season_intro(label) + season_story(label)
    res = season_results(label)
    matches = (next_round_html() if cur else '') + (f'<section class="card" id="rezultaty"><h2 class="h">Результати</h2>{res}</section>' if res else '')
    pc = path_chart(label) if label != '1992' else ''
    path_html = (f'<section class="card"><h2 class="h">Шлях сезону</h2><div class="sub">Місце кожного клубу після кожного туру. Наведіть або натисніть на лінію, щоб виділити команду.</div>'
                 f'<div class="chart scroll">{pc}</div></section>') if pc else ''
    posts = [a for a in ARTICLES if a.get('season') == label]
    reviews = ('<section class="posts" data-page="12">' + ''.join(post_card(a) for a in posts) + '</section>') if posts else ''
    tabs = [('tablytsia', 'Таблиця', main), ('matchi', 'Матчі', matches), ('hravtsi', 'Гравці', season_players_block() if cur else season_scorers_block(label)),
            ('shliakh', 'Шлях сезону', path_html), ('ohliady', 'Огляди турів', reviews)]
    p.append(tabbed(hero, tabs, after_hero=pause_box() if cur else ''))
    p.append(foot())
    return '\n'.join(p)


def league_page():
    titles = defaultdict(int)
    rows = []
    for lab in reversed(SEASONS):
        ch = champion(lab)
        if ch:
            titles[ch] += 1
        tbl, _ = TABLES[lab]
        second = tbl[1][0] if len(tbl) > 1 and lab != '1992' else None
        third = tbl[2][0] if len(tbl) > 2 and lab != '1992' else None
        if second == ch:
            second, third = tbl[0][0], third
        status = 'триває' if lab == CUR else UNFINISHED.get(lab, '') and 'не завершено'
        rows.append(f'<tr><td><a href="/league/upl/{slug_season(lab)}/">{e(lab)}</a></td>'
                    f'<td>{link(ch, True) if ch else f"<span class=st-cell>{e(status)}</span>"}</td><td class="hide-s">{link(second, True) if second and ch else ""}</td>'
                    f'<td class="hide-s">{link(third, True) if third and ch else ""}</td></tr>')
    rank = sorted(titles.items(), key=lambda kv: -kv[1])
    cards = ''.join(f'<div class="card lead"><div class="who">{crest(k, 48)}<a href="/team/{k}/">{e(name(k))}</a></div><p class="big">🏆 {v}</p></div>' for k, v in rank)
    # all-time table: every UPL match ever, 3 points a win
    at = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
    for _d, h, a, gh, ga, c in DATA['matches']:
        if c != 'upl':
            continue
        for x, gf, gg in ((h, gh, ga), (a, ga, gh)):
            r = at[x]
            r[0] += 1
            r[4] += gf
            r[5] += gg
            r[1 if gf > gg else 2 if gf == gg else 3] += 1
    atr = sorted(at.items(), key=lambda kv: -(kv[1][1] * 3 + kv[1][2]))[:20]
    atb = ''.join(f'<tr><td class="n">{i}</td><td>{link(k, True)}</td><td class="n">{num(v[0])}</td><td class="n hide-s">{v[1]}–{v[2]}–{v[3]}</td>'
                  f'<td class="n hide-s">{num(v[4])}:{num(v[5])}</td><td class="n b">{num(v[1] * 3 + v[2])}</td></tr>' for i, (k, v) in enumerate(atr, 1))
    p = [head('Прем’єр-ліга України: всі чемпіони, таблиці сезонів і вічна таблиця | WhatIfSpot',
              f'Усі сезони чемпіонату України з 1992 року: чемпіони й призери, кількість титулів, вічна таблиця. Поточний сезон {CUR}.', '/league/upl/'),
         crumbs(('Прем’єр-ліга', None))]
    p.append(f'''<section class="hero-league"><h1 class="h">Прем’єр-ліга України</h1><div class="sub">{len(SEASONS)} {plural(len(SEASONS), "сезон", "сезони", "сезонів")} з 1992 року ·
<a href="/league/upl/{slug_season(CUR)}/">поточний сезон {e(CUR)} →</a></div></section>
{pause_box()}{league_intro(titles)}
<section><h2 class="h">Чемпіонські титули</h2><div class="grid titles-g">{cards}</div></section>
<section class="card"><h2 class="h">Чемпіони і призери по сезонах</h2><div class="scroll"><table class="tbl"><thead><tr><th>Сезон</th><th>🥇 Чемпіон</th><th class="hide-s">🥈 Срібло</th><th class="hide-s">🥉 Бронза</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
<div class="note mt8">З 2015/16 таблиці офіційні, з upl.ua. Раніше чемпіони за офіційними підсумками, призери розраховані з результатів.</div></section>
<section class="card"><h2 class="h">Вічна таблиця (топ-20)</h2><div class="scroll"><table class="tbl"><thead><tr><th class="n">#</th><th>Команда</th><th class="n">Матчі</th><th class="n hide-s">В–Н–П</th><th class="n hide-s">М’ячі</th><th class="n">Очки</th></tr></thead><tbody>{atb}</tbody></table></div>
<div class="note mt8">Усі матчі Прем’єр-ліги, 3 очки за перемогу для всіх років.</div></section>''')
    p.append(foot())
    return '\n'.join(p)


def ussr_page():
    rec = defaultdict(lambda: [0, 0, 0, 0, 0, 0, set()])
    for d, h, a, gh, ga, c in DATA['matches']:
        if c != 'ussr':
            continue
        for x, gf, gg in ((h, gh, ga), (a, ga, gh)):
            if x not in T:
                continue
            r = rec[x]
            r[0] += 1
            r[4] += gf
            r[5] += gg
            r[1 if gf > gg else 2 if gf == gg else 3] += 1
            r[6].add(d[:4])
    rows = ''.join(f'<tr><td>{link(k, True)}</td><td class="n">{len(v[6])}</td><td class="n">{num(v[0])}</td><td class="n hide-s">{v[1]}–{v[2]}–{v[3]}</td><td class="n hide-s">{num(v[4])}:{num(v[5])}</td></tr>'
                   for k, v in sorted(rec.items(), key=lambda kv: -kv[1][0]))
    p = [head('Українські клуби в чемпіонаті СРСР (1936–1991) | WhatIfSpot',
              'Скільки сезонів, матчів і перемог мали українські клуби у вищій лізі чемпіонату СРСР.', '/league/ussr/'),
         crumbs(('Чемпіонат СРСР', None))]
    p.append(f'''<section class="hero-league"><h1 class="h">Чемпіонат СРСР</h1><div class="sub">Українські клуби у вищій лізі, 1936–1991</div></section>
<section class="card"><div class="scroll"><table class="tbl"><thead><tr><th>Клуб</th><th class="n">Сезони</th><th class="n">Матчі</th><th class="n hide-s">В–Н–П</th><th class="n hide-s">М’ячі</th></tr></thead><tbody>{rows}</tbody></table></div>
<div class="note mt8">У базі лише матчі за участю українських клубів, тому повних таблиць радянських сезонів тут немає.</div></section>''')
    p.append(foot())
    return '\n'.join(p)


# ---------- blog ----------
def table_through(label, upto):
    """Table of a season counting only matches up to a date (for round reviews)."""
    win = 3
    t = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
    for d, h, a, gh, ga, c in DATA['matches']:
        if c != 'upl' or d > upto or season_of(d, 'upl')[0] != label:
            continue
        for x, gf, gg in ((h, gh, ga), (a, ga, gh)):
            r = t[x]
            r[0] += 1
            r[4] += gf
            r[5] += gg
            r[1 if gf > gg else 2 if gf == gg else 3] += 1
    return sorted(([k, *v, v[1] * win + v[2]] for k, v in t.items()), key=lambda r: (-r[7], -(r[5] - r[6]), -r[5]))


def round_articles():
    out = []
    by = defaultdict(list)
    for key, rnd in ROUNDS.items():
        d, h, a = key.split('|')
        lab = season_of(d, 'upl')[0]
        if start_year(lab) >= start_year(CUR) - 1:
            by[(lab, rnd)].append(key)
    idx = {(m[0], m[1], m[2]): m for m in DATA['matches'] if m[5] == 'upl'}
    for (lab, rnd), keys in by.items():
        games = sorted(idx[tuple(k.split('|'))] for k in keys if tuple(k.split('|')) in idx)
        if len(games) < 4:
            continue
        mid = date.fromisoformat(sorted(g[0] for g in games)[len(games) // 2])
        late = [g for g in games if abs((date.fromisoformat(g[0]) - mid).days) > 5]   # postponed games, played weeks later
        games = [g for g in games if g not in late]
        last = max(g[0] for g in games)
        when_played = last          # the review is dated by the round's last game, never by a postponed one
        first = min(g[0] for g in games)
        prev = date.fromordinal(date.fromisoformat(first).toordinal() - 1).isoformat()
        pos_before = {r[0]: i for i, r in enumerate(table_through(lab, prev), 1)}
        after = table_through(lab, last)
        goals = sum(g[3] + g[4] for g in games)
        big = max(games, key=lambda g: (abs(g[3] - g[4]), g[3] + g[4]))
        upsets = []
        for d, h, a, gh, ga, _c in games:
            w, l = (h, a) if gh > ga else (a, h) if ga > gh else (None, None)
            if w and w in pos_before and l in pos_before and pos_before[w] - pos_before[l] >= 6:
                upsets.append((d, w, l, gh, ga, h))
        leader = after[0][0] if after else None
        slug = f'upl-{slug_season(lab)}-tur-{rnd}'
        title = f'УПЛ {lab}, {rnd}-й тур: результати, таблиця і головне'
        lead = (f'{len(games)} {plural(len(games), "матч", "матчі", "матчів")}, {goals} {plural(goals, "гол", "голи", "голів")} '
                f'({dec(goals / len(games), 2)} за гру). Найрезультативніше — {name(big[1])} {big[3]}:{big[4]} {name(big[2])}.'
                + (f' Лідер після туру — {name(leader)}.' if leader else ''))
        res = ''.join(f'<tr><td class="note">{e(day(d, False))}</td><td class="r">{link(h, True)}</td><td class="n score">{gh}:{ga}</td><td>{link(a, True)}</td>'
                      f'<td class="note hide-s">історія: {e(h2h_line(h, a))}</td></tr>' for d, h, a, gh, ga, _c in games)
        ups = ''.join(f'<li><b>Сенсація:</b> {e(name(w))} ({pos_before[w]}-е місце до туру) обіграв {e(name(l))} ({pos_before[l]}-е), {gh}:{ga}.</li>'
                      for d, w, l, gh, ga, _h in upsets)
        top = table_html(lab, after[:6], False, compact=True)
        if late:
            res += ''.join(f'<tr class="moved"><td class="note">перенесено, {e(day(d, False))}</td><td class="r">{link(h, True)}</td><td class="n score">{gh}:{ga}</td><td>{link(a, True)}</td><td class="note hide-s"></td></tr>' for d, h, a, gh, ga, _c in late)
        body = (f'<p class="lead-p">{e(lead)}</p><h2 class="h">Результати</h2><div class="scroll"><table class="tbl res"><tbody>{res}</tbody></table></div>'
                + (f'<ul class="list">{ups}</ul>' if ups else '')
                + f'<h2 class="h">Верхівка таблиці після туру</h2>{top}'
                + f'<p><a href="/league/upl/{slug_season(lab)}/">Повна таблиця і всі результати сезону {e(lab)} →</a></p>')
        out.append({'slug': slug, 'title': title, 'date': when_played, 'season': lab, 'round': rnd, 'lead': lead, 'body': body, 'kind': 'Огляд туру'})
    return out


def derby_article():
    a, b = 'dynamo-kyiv', 'shakhtar-donetsk'
    ms = [m for m in DATA['matches'] if {m[1], m[2]} == {a, b}]
    if len(ms) < 10:
        return []
    n, w, d_, l = h2h(a, b)
    gfa = sum((m[3] if m[1] == a else m[4]) for m in ms)
    gfb = sum((m[4] if m[1] == a else m[3]) for m in ms)
    dec_rows = defaultdict(lambda: [0, 0, 0])
    for m in ms:
        ga_, gb_ = (m[3], m[4]) if m[1] == a else (m[4], m[3])
        dec_rows[m[0][:3] + '0'][0 if ga_ > gb_ else 1 if ga_ == gb_ else 2] += 1
    drows = ''.join(f'<tr><td>{k}-ті</td><td class="n">{sum(v)}</td><td class="n">{v[0]}</td><td class="n">{v[1]}</td><td class="n">{v[2]}</td></tr>' for k, v in sorted(dec_rows.items()))
    bigs = sorted(ms, key=lambda m: -abs(m[3] - m[4]))[:5]
    brows = ''.join(f'<tr><td class="note">{e(day(m[0]))}</td><td class="r">{link(m[1], True)}</td><td class="n score">{m[3]}:{m[4]}</td><td>{link(m[2], True)}</td><td class="note hide-s">{comp_link(m[5])}</td></tr>' for m in bigs)
    lrows = ''.join(f'<tr><td class="note">{e(day(m[0]))}</td><td class="r">{link(m[1], True)}</td><td class="n score">{m[3]}:{m[4]}</td><td>{link(m[2], True)}</td><td class="note hide-s">{comp_link(m[5])}</td></tr>' for m in reversed(ms[-10:]))
    nxt = [f for f in FIXTURES if {f[2], f[3]} == {a, b}]
    nx = f'<p><b>Наступна зустріч:</b> {e(when(nxt[0][0], nxt[0][1]))}, {link(nxt[0][2])} — {link(nxt[0][3])}.</p>' if nxt else ''
    lead = (f'Динамо і Шахтар зіграли між собою {n} {plural(n, "матч", "матчі", "матчів")}: {w} перемог Динамо, {d_} нічиїх і {l} перемог Шахтаря. '
            f'Рахунок за м’ячами — {gfa}:{gfb}.')
    body = (f'<p class="lead-p">{e(lead)}</p>{nx}<h2 class="h">По десятиліттях</h2><div class="scroll"><table class="tbl"><thead><tr><th>Десятиліття</th><th class="n">Матчі</th>'
            f'<th class="n">Динамо</th><th class="n">Нічиї</th><th class="n">Шахтар</th></tr></thead><tbody>{drows}</tbody></table></div>'
            f'<h2 class="h">Найбільші перемоги</h2><div class="scroll"><table class="tbl res"><tbody>{brows}</tbody></table></div>'
            f'<h2 class="h">Останні 10 зустрічей</h2><div class="scroll"><table class="tbl res"><tbody>{lrows}</tbody></table></div>'
            f'<p><a href="/team/dynamo-kyiv/">Динамо Київ</a> · <a href="/team/shakhtar-donetsk/">Шахтар Донецьк</a></p>')
    return [{'slug': 'dynamo-shakhtar-klasychne-derbi-v-tsyfrakh', 'title': 'Динамо — Шахтар: класичне дербі в цифрах', 'date': ms[-1][0],
             'lead': lead, 'body': body, 'kind': 'Стаття', 'clubs': [a, b]}]


# ---------- our own stories: match previews and daily club facts ----------
STORIES_FROM = '2026-12-12'          # first day of WhatIfSpot's own stories; older dates are never generated
EURO = ('ucl', 'uel', 'uecl', 'uitc', 'usc')


def shift(d, n):
    return date.fromordinal(date.fromisoformat(d).toordinal() + n).isoformat()


def res_row(m, persp=None):
    mu = match_url(m[0], m[1], m[2])
    sc = f'<a href="{mu}">{m[3]}:{m[4]}</a>' if mu else f'{m[3]}:{m[4]}'
    return (f'<tr><td class="note">{e(day(m[0]))}</td><td class="r">{link(m[1], True)}</td><td class="n score">{sc}</td>'
            f'<td>{link(m[2], True)}</td><td class="note hide-s">{comp_link(m[5])}</td></tr>')


def rec(ms, t):
    w = sum(1 for m in ms if (m[1] == t and m[3] > m[4]) or (m[2] == t and m[4] > m[3]))
    l = sum(1 for m in ms if (m[1] == t and m[3] < m[4]) or (m[2] == t and m[4] < m[3]))
    return w, len(ms) - w - l, l


def wdl(w, d_, l, acc=False):
    """«4 перемоги, 1 нічия і 1 поразка»; acc=True after «має/набрав»: «1 нічию і 1 поразку»."""
    return (f'{w} {plural(w, "перемогу" if acc else "перемога", "перемоги", "перемог")}, {d_} {plural(d_, "нічию" if acc else "нічия", "нічиї", "нічиїх")} '
            f'і {l} {plural(l, "поразку" if acc else "поразка", "поразки", "поразок")}')


def preview_articles():
    """A preview for every UPL match from STORIES_FROM on, published two days before kick-off.
    Numbers use only matches played up to the publication day, so the text never changes afterwards;
    once the match is played its result is added at the end."""
    out = []
    played = {(m[0], m[1], m[2]): m for m in DATA['matches'] if m[5] == 'upl' and m[0] >= STORIES_FROM}
    games = [(d, '', h, a, ROUNDS.get(f'{d}|{h}|{a}')) for (d, h, a) in played]
    games += [(d, t, h, a, r) for d, t, h, a, r, _c in FIXTURES if max(shift(d, -2), STORIES_FROM) <= TODAY]
    for d, tm, h, a, rnd in games:
        pub = max(shift(d, -2), STORIES_FROM)
        if d < STORIES_FROM or not rnd:
            continue
        lab = season_of(d, 'upl')[0]
        cut = min(pub, shift(d, -1))          # numbers only from before kick-off
        tbl = table_through(lab, cut)
        pos = {r[0]: i for i, r in enumerate(tbl, 1)}
        row = {r[0]: r for r in tbl}
        if h not in row or a not in row:
            continue
        before = [m for m in DATA['matches'] if m[0] <= cut]
        meet = [m for m in before if {m[1], m[2]} == {h, a}]
        w, dr, l = rec(meet, h)
        hs = [m for m in before if m[5] == 'upl' and season_of(m[0], 'upl')[0] == lab]
        hh = [m for m in hs if m[1] == h]
        aa = [m for m in hs if m[2] == a]
        hw, hd, hl = rec(hh, h)
        aw, ad, al = rec(aa, a)
        od = match_odds(h, a, lab, cut)
        fh, fa = form_of(h, lab, before=cut), form_of(a, lab, before=cut)
        pts = lambda f: sum({'W': 3, 'D': 1, 'L': 0}[x[0]] for x in f)
        rh, ra = row[h], row[a]
        p1 = (f'У {rnd}-му турі Прем’єр-ліги «{name(h)}» приймає «{name(a)}». Перед туром господарі {pos[h]}-і з {rh[7]} '
              f'{plural(rh[7], "очком", "очками", "очками")} ({rh[2]}–{rh[3]}–{rh[4]}), гості {pos[a]}-і з {ra[7]} {plural(ra[7], "очком", "очками", "очками")} '
              f'({ra[2]}–{ra[3]}–{ra[4]}).')
        if pos[h] < pos[a] and pos[a] - pos[h] >= 6:
            p1 += f' Між командами {pos[a] - pos[h]} {plural(pos[a] - pos[h], "позиція", "позиції", "позицій")} у таблиці.'
        elif abs(pos[h] - pos[a]) <= 2:
            p1 += ' Команди йдуть поруч у таблиці, тож це матч прямих конкурентів.'
        p2 = (f'Удома в цьому сезоні «{name(h)}» має {wdl(hw, hd, hl, True)} у {len(hh)} {plural(len(hh), "матчі", "матчах", "матчах")}; '
              f'«{name(a)}» на виїзді має {wdl(aw, ad, al, True)}. За останні 5 матчів господарі набрали {pts(fh)} {plural(pts(fh), "очко", "очки", "очок")} з 15, гості {pts(fa)}.')
        if meet:
            lm = meet[-1]
            p3 = (f'Між собою команди зіграли {len(meet)} {plural(len(meet), "матч", "матчі", "матчів")}: {w} {plural(w, "перемога", "перемоги", "перемог")} «{name(h)}», '
                  f'{dr} {plural(dr, "нічия", "нічиї", "нічиїх")}, {l} {plural(l, "перемога", "перемоги", "перемог")} «{name(a)}». '
                  f'Остання зустріч: {day(lm[0])}, {name(lm[1])} {lm[3]}:{lm[4]} {name(lm[2])}.')
        else:
            p3 = 'Це перша офіційна зустріч команд в історії.'
        p4 = ''
        if od:
            pw, pd, pa, lh, la = od
            fav = name(h) if pw > pa + .1 else name(a) if pa > pw + .1 else None
            p4 = (f'Наша модель за голами сезону дає {pw * 100:.0f}% на перемогу господарів, {pd * 100:.0f}% на нічию і {pa * 100:.0f}% на перемогу гостей; '
                  f'очікувані голи {dec(lh, 1)}:{dec(la, 1)}.' + (f' Цифри на боці «{fav}».' if fav else ' Цифри не бачать явного фаворита.')
                  + ' Це статистика, а не порада для ставок.')
        fp = fixture_pattern(h, a, cut)
        if fp:
            dis = ' Це статистика, а не порада для ставок.'
            p4 = p4.replace(dis, f' {fp}{dis}') if p4 else fp + ' Це статистика минулих матчів, а не прогноз.'
        lead = p1
        rows_ = ''.join(res_row(m) for m in reversed(meet[-6:]))
        fm = (f'<div class="pv-form"><div>{link(h, True)} {form_html(fh)}</div><div>{link(a, True)} {form_html(fa)}</div></div>')
        body = (f'<p class="lead-p">{e(p1)}</p>' + (f'<p class="note">Початок: {e(when(d, tm))}.</p>' if tm else '')
                + f'<h2 class="h">Форма</h2>{fm}<p>{e(p2)}</p>'
                + f'<h2 class="h">Історія зустрічей</h2><p>{e(p3)}</p>' + (f'<p><a href="{h2h_url(h, a)}">Усі {len(meet)} матчів і статистика протистояння →</a></p>' if h2h_url(h, a) else '') + (f'<div class="scroll"><table class="tbl res"><tbody>{rows_}</tbody></table></div>' if rows_ else '')
                + (f'<h2 class="h">Що кажуть цифри</h2><p>{e(p4)}</p>' if p4 else ''))
        m = played.get((d, h, a))
        if m:
            body += (f'<h2 class="h">Результат</h2><p class="pv-res">{link(h, True)} <b>{m[3]}:{m[4]}</b> {link(a, True)} · {e(day(d))}</p>'
                     f'<p><a href="/league/upl/{slug_season(lab)}/">Таблиця і всі результати сезону {e(lab)} →</a></p>')
        if match_url(d, h, a):
            body += f'<p><a href="{match_url(d, h, a)}">Сторінка матчу: склади, хід гри, статистика →</a></p>'
        body += f'<p>Сторінки клубів: <a href="/team/{h}/">{e(name(h))}</a> · <a href="/team/{a}/">{e(name(a))}</a></p>'
        out.append({'slug': f'prevyu-{h}-{a}-{d}', 'title': f'{name(h)} — {name(a)}: прев’ю {rnd}-го туру УПЛ у цифрах',
                    'date': pub, 'lead': lead, 'body': body, 'kind': 'Прев’ю', 'clubs': [h, a]})
    return out


def _cut(tid, upto):
    return [m for m in DATA['matches'] if tid in (m[1], m[2]) and m[0] <= upto]


def _p(t, m):
    """Match from the club's side: (date, opponent, goals for, goals against, home?, comp)."""
    home = m[1] == t
    return m[0], (m[2] if home else m[1]), (m[3] if home else m[4]), (m[4] if home else m[3]), home, m[5]


def fact_records(t, ms):
    lg = [_p(t, m) for m in ms if m[5] in LEAGUE]
    if len(lg) < 60:
        return None

    def run(cond):
        best = cur = 0
        bs = be = st = None
        for x in lg:
            if cond(x):
                cur += 1
                st = st or x[0]
                if cur > best:
                    best, bs, be = cur, st, x[0]
            else:
                cur, st = 0, None
        return best, bs, be
    ub, ubs, ube = run(lambda x: x[2] >= x[3])
    ws, wss, wse = run(lambda x: x[2] > x[3])
    ls, lss, lse = run(lambda x: x[2] < x[3])
    allp = [_p(t, m) for m in ms]
    bw = max(allp, key=lambda x: (x[2] - x[3], x[2]))
    bl = min(allp, key=lambda x: (x[2] - x[3], -x[3]))
    hi = max(allp, key=lambda x: (x[2] + x[3], x[2]))
    nm = name(t)
    paras = [f'За всю історію в нашій базі «{nm}» зіграв {num(len(allp))} офіційних {plural(len(allp), "матч", "матчі", "матчів")}. Ось його рекорди в чемпіонатах і кубкових турнірах.',
             f'Найдовша безпрограшна серія в чемпіонаті: {ub} {plural(ub, "матч", "матчі", "матчів")} поспіль (з {day(ubs)} по {day(ube)}). '
             f'Найдовша переможна: {ws} {plural(ws, "матч", "матчі", "матчів")} (з {day(wss)} по {day(wse)}).',
             f'Найбільша перемога {bw[2]}:{bw[3]} над «{name(bw[1])}» ({day(bw[0])}, {COMP_UK[bw[5]]}). Найбільша поразка {bl[2]}:{bl[3]} від «{name(bl[1])}» ({day(bl[0])}).',
             f'Найрезультативніший матч: {hi[2]}:{hi[3]} з «{name(hi[1])}» ({day(hi[0])}): {hi[2] + hi[3]} {plural(hi[2] + hi[3], "гол", "голи", "голів")}.']
    if ls >= 4:
        paras.append(f'Найгірший відрізок: {ls} {plural(ls, "поразка", "поразки", "поразок")} поспіль у чемпіонаті (з {day(lss)} по {day(lse)}).')
    return f'{nm}: рекордні серії, найбільші перемоги й поразки', paras, ''


def fact_home_away(t, ms):
    allp = [_p(t, m) for m in ms if m[5] in LEAGUE]
    if len(allp) < 100:
        return None
    dec_ = defaultdict(lambda: [[0, 0, 0], [0, 0, 0]])
    for d, _o, gf, ga, home, _c in allp:
        dec_[d[:3] + '0'][0 if home else 1][0 if gf > ga else 1 if gf == ga else 2] += 1
    rows_ = ''
    best = None
    for k, (hm, aw) in sorted(dec_.items()):
        hn, an = sum(hm), sum(aw)
        if hn + an < 10:
            continue
        rows_ += f'<tr><td>{k}-ті</td><td class="n">{pct(hm[0], hn)}</td><td class="n">{pct(aw[0], an)}</td></tr>'
        gap = hm[0] / max(hn, 1) - aw[0] / max(an, 1)
        if best is None or gap > best[1]:
            best = (k, gap)
    H = [x for x in allp if x[4]]
    A = [x for x in allp if not x[4]]
    hw = sum(x[2] > x[3] for x in H)
    aw_ = sum(x[2] > x[3] for x in A)
    nm = name(t)
    paras = [f'У чемпіонатах «{nm}» виграв {pct(hw, len(H))} домашніх матчів і {pct(aw_, len(A))} виїзних. '
             f'Удома команда забиває в середньому {dec(sum(x[2] for x in H) / len(H), 2)} за гру, на виїзді {dec(sum(x[2] for x in A) / len(A), 2)}.',
             f'Найбільший розрив між домом і виїздом був у {best[0]}-ті: удома перемог на {best[1] * 100:.0f} відсоткових пунктів більше.']
    table = f'<div class="scroll"><table class="tbl"><thead><tr><th>Десятиліття</th><th class="n">Перемоги вдома</th><th class="n">Перемоги на виїзді</th></tr></thead><tbody>{rows_}</tbody></table></div>'
    return f'{nm} вдома і на виїзді: як змінювалась перевага рідного поля', paras, table


def fact_rivals(t, ms):
    opp = defaultdict(list)
    for m in ms:
        opp[_p(t, m)[1]].append(m)
    top = sorted(opp.items(), key=lambda kv: -len(kv[1]))[:8]
    if not top or len(top[0][1]) < 15:
        return None
    nm = name(t)
    cand = [(k, v) for k, v in opp.items() if len(v) >= 10]
    best = max(cand, key=lambda kv: rec(kv[1], t)[0] / len(kv[1]))
    worst = min(cand, key=lambda kv: rec(kv[1], t)[0] / len(kv[1]))
    bw, bd, bl = rec(best[1], t)
    ww, wd, wl = rec(worst[1], t)
    paras = [f'Найчастіше «{nm}» грав проти «{name(top[0][0])}»: {len(top[0][1])} {plural(len(top[0][1]), "матч", "матчі", "матчів")}.',
             f'Найзручніший суперник (від 10 матчів) — «{name(best[0])}»: {wdl(bw, bd, bl)} у {len(best[1])} {plural(len(best[1]), "грі", "іграх", "іграх")}.',
             f'Найнезручніший — «{name(worst[0])}»: ' + (f'жодної перемоги в {len(worst[1])} {plural(len(worst[1]), "матчі", "матчах", "матчах")}' if ww == 0 else f'лише {ww} {plural(ww, "перемога", "перемоги", "перемог")} у {len(worst[1])} {plural(len(worst[1]), "матчі", "матчах", "матчах")}')
             + f', {wd} {plural(wd, "нічия", "нічиї", "нічиїх")} і {wl} {plural(wl, "поразка", "поразки", "поразок")}.']
    rows_ = ''
    for k, v in top:
        w, d_, l = rec(v, t)
        rows_ += f'<tr><td>{link(k, True)}</td><td class="n">{len(v)}</td><td class="n">{w}–{d_}–{l}</td><td class="n">{pct(w, len(v))}</td></tr>'
    table = f'<div class="scroll"><table class="tbl"><thead><tr><th>Суперник</th><th class="n">Матчі</th><th class="n">В–Н–П</th><th class="n">% перемог</th></tr></thead><tbody>{rows_}</tbody></table></div>'
    return f'{nm}: найзручніші й найнезручніші суперники в історії', paras, table


def fact_decades(t, ms):
    dec_ = defaultdict(list)
    for m in ms:
        if m[5] in LEAGUE:
            dec_[m[0][:3] + '0'].append(m)
    dec_ = {k: v for k, v in dec_.items() if len(v) >= 20}
    if len(dec_) < 3:
        return None
    nm = name(t)
    rows_ = ''
    stat = []
    for k, v in sorted(dec_.items()):
        w, d_, l = rec(v, t)
        gf = sum(_p(t, m)[2] for m in v)
        stat.append((k, w / len(v), gf / len(v)))
        rows_ += f'<tr><td>{k}-ті</td><td class="n">{len(v)}</td><td class="n">{w}–{d_}–{l}</td><td class="n">{pct(w, len(v))}</td><td class="n">{dec(gf / len(v), 2)}</td></tr>'
    b = max(stat, key=lambda x: x[1])
    wv = min(stat, key=lambda x: x[1])
    g = max(stat, key=lambda x: x[2])
    paras = [f'Розкладаємо історію «{nm}» у чемпіонатах по десятиліттях.',
             f'Найуспішніше десятиліття: {b[0]}-ті, {b[1] * 100:.0f}% перемог. Найважче: {wv[0]}-ті, {wv[1] * 100:.0f}%.',
             f'Найбільше команда забивала в {g[0]}-ті: {dec(g[2], 2)} {plural(2, "гол", "голи", "голів")} за матч у середньому.']
    table = f'<div class="scroll"><table class="tbl"><thead><tr><th>Десятиліття</th><th class="n">Матчі</th><th class="n">В–Н–П</th><th class="n">% перемог</th><th class="n">Голи за гру</th></tr></thead><tbody>{rows_}</tbody></table></div>'
    return f'{nm} по десятиліттях: коли команда була найсильнішою', paras, table


def fact_europe(t, ms):
    eu = [m for m in ms if m[5] in EURO]
    if len(eu) < 12:
        return None
    nm = name(t)
    w, d_, l = rec(eu, t)
    by = defaultdict(list)
    for m in eu:
        by[m[5]].append(m)
    rows_ = ''.join(f'<tr><td>{comp_link(c)}</td><td class="n">{len(v)}</td><td class="n">{"–".join(map(str, rec(v, t)))}</td></tr>' for c, v in sorted(by.items(), key=lambda kv: -len(kv[1])))
    allp = [_p(t, m) for m in eu]
    bw = max(allp, key=lambda x: (x[2] - x[3], x[2]))
    cnt = defaultdict(int)
    for x in allp:
        cnt[x[1]] += 1
    often = max(cnt.items(), key=lambda kv: kv[1])
    paras = [f'У єврокубках «{nm}» провів {len(eu)} {plural(len(eu), "матч", "матчі", "матчів")}: {wdl(w, d_, l)} ({pct(w, len(eu))} перемог).',
             f'Найбільша перемога в Європі: {bw[2]}:{bw[3]} над «{name(bw[1])}» ({day(bw[0])}). Найчастіший єврокубковий суперник — «{name(often[0])}» ({often[1]} {plural(often[1], "матч", "матчі", "матчів")}).']
    table = f'<div class="scroll"><table class="tbl"><thead><tr><th>Турнір</th><th class="n">Матчі</th><th class="n">В–Н–П</th></tr></thead><tbody>{rows_}</tbody></table></div>'
    return f'{nm} у єврокубках: усі турніри і найгучніші перемоги', paras, table


FACT_THEMES = [('rekordy', fact_records), ('supernyky', fact_rivals), ('vdoma-i-na-vyizdi', fact_home_away),
               ('desiatylittia', fact_decades), ('yevrokubky', fact_europe)]


FACTS_V2 = '2026-12-16'       # from this day: few fact stories, only with a hook, themes spaced (owner 19.12 — no «scaled content»)
FACTS_PER_DAY = 2            # all leagues together: one UPL club + one club abroad


def upl_fact_story(t, slug, fn, dd):
    got = fn(t, _cut(t, dd))
    if not got:
        return None
    title, paras, table = got
    cm = _cut(t, dd)
    cw, cdr, cl = rec(cm, t)
    pl_ = place(t, CUR) if t in CURRENT else None
    ctx = (f'«{name(t)}» ({T[t]["city"]}) — у нашій базі {num(len(cm))} {plural(len(cm), "офіційний матч", "офіційні матчі", "офіційних матчів")} з {cm[0][0][:4]} року: '
           f'{wdl(cw, cdr, cl)}.' + (f' Зараз команда {pl_[0]}-а в УПЛ {CUR}.' if pl_ else ''))
    tiles = (f'<div class="grid tiles"><div class="card tile"><div class="k">Матчі</div><div class="v">{num(len(cm))}</div><div class="s">з {cm[0][0][:4]} року</div></div>'
             f'<div class="card tile"><div class="k">Перемоги</div><div class="v w">{num(cw)}</div><div class="s">{pct(cw, len(cm))}</div></div>'
             f'<div class="card tile"><div class="k">Нічиї</div><div class="v">{num(cdr)}</div><div class="s">{pct(cdr, len(cm))}</div></div>'
             f'<div class="card tile"><div class="k">Поразки</div><div class="v l">{num(cl)}</div><div class="s">{pct(cl, len(cm))}</div></div></div>')
    rivals = sorted((k_ for k_ in H2H_PAIRS if t in k_), key=lambda k_: -len(H2H_PAIRS[k_]))[:4]
    more = ''.join(f'<li><a href="/h2h/{k_[0]}-vs-{k_[1]}/">{e(name(k_[0]))} — {e(name(k_[1]))}: {len(H2H_PAIRS[k_])} {plural(len(H2H_PAIRS[k_]), "матч", "матчі", "матчів")}</a></li>' for k_ in rivals)
    body = (f'<p class="lead-p">{e(paras[0])}</p><p>{e(ctx)}</p>{tiles}<h2 class="h">Головне в цифрах</h2>'
            + ''.join(f'<p>{e(x)}</p>' for x in paras[1:]) + (f'<h2 class="h">Докладно</h2>{table}' if table else ''))
    body += (f'<h2 class="h">Що ще почитати</h2><ul class="list"><li><a href="/team/{t}/">Усе про клуб «{e(name(t))}»: розклад, форма, сезони, рекорди</a></li>{more}</ul>')
    return {'slug': f'tsyfry-{t}-{slug}', 'title': title, 'date': dd, 'lead': ' '.join(paras[:2]), 'body': body, 'kind': 'Цифри клубу', 'clubs': [t]}


def fact_articles():
    """«Цифри клубу» stories, first flow (until FACTS_V2): 8 on launch day, then 2 a day, rotating clubs and themes.
    Each story is fixed by its date (numbers only up to that day), so a published story never changes. From FACTS_V2 the
    stories come from facts_v2()."""
    out = []
    clubs = sorted(CURRENT)
    pairs = [(clubs[i % len(clubs)], FACT_THEMES[(i // len(clubs) + i) % len(FACT_THEMES)]) for i in range(len(clubs) * len(FACT_THEMES))]
    seen, c = set(), 0
    k = 0
    while shift(STORIES_FROM, k) <= TODAY and shift(STORIES_FROM, k) < FACTS_V2:
        dd = shift(STORIES_FROM, k)
        for _i in range(8 if k == 0 else 2):
            while c < len(pairs):
                t, (slug, fn) = pairs[c]
                c += 1
                if (t, slug) in seen:
                    continue
                seen.add((t, slug))
                a = upl_fact_story(t, slug, fn, dd)
                if a:
                    out.append(a)
                    break
        k += 1
    return out


# ---------- news: our own report for every UPL match ----------
NEWS_FROM = '2026-11-20'     # first matches with our own reports (a few rounds back-filled at launch)
ORD_F = {1: 'перша', 2: 'друга', 3: 'третя', 4: 'четверта', 5: 'п’ята', 6: 'шоста', 7: 'сьома', 8: 'восьма', 9: 'дев’ята', 10: 'десята'}


def gen(t):
    """Genitive-ish club mention that works in any sentence: «Динамо Київ» in quotes."""
    return f'«{name(t)}»'


def news_articles():
    out = []
    ms = [m for m in DATA['matches'] if m[5] == 'upl' and m[0] >= NEWS_FROM]
    for d, h, a, gh, ga, _c in ms:
        lab = season_of(d, 'upl')[0]
        rnd = ROUNDS.get(f'{d}|{h}|{a}')
        before = [m for m in DATA['matches'] if m[0] < d]
        meet = [m for m in before if {m[1], m[2]} == {h, a}]
        w, l = (h, a) if gh > ga else (a, h) if ga > gh else (None, None)
        hooks = []          # (weight, headline, sentence)
        if w:
            prev_w = [m for m in meet if (m[1] == w and m[3] > m[4]) or (m[2] == w and m[4] > m[3])]
            if meet and not prev_w:
                hooks.append((9, f'перша в історії перемога «{name(w)}»', f'Це перша перемога {gen(w)} над {gen(l)} в історії: до цього команди зіграли {len(meet)} {plural(len(meet), "матч", "матчі", "матчів")}.'))
            elif prev_w and prev_w[-1][0] < shift(d, -3 * 365):
                y = prev_w[-1][0][:4]
                hooks.append((8, f'перша перемога «{name(w)}» у цьому протистоянні з {y} року', f'Попередня перемога {gen(w)} над {gen(l)} була {day(prev_w[-1][0])}.'))
            # winning run in the league
            run_ = 0
            for m in reversed([m for m in DATA['matches'] if m[5] == 'upl' and w in m[1:3] and m[0] <= d]):
                gf, gg = (m[3], m[4]) if m[1] == w else (m[4], m[3])
                if gf > gg:
                    run_ += 1
                else:
                    break
            if run_ >= 3:
                hooks.append((5 + min(run_, 8) / 4, f'«{name(w)}» виграє {run_}-й матч поспіль', f'Для {gen(w)} це {ORD_F.get(run_, str(run_) + "-а")} перемога поспіль у чемпіонаті.'))
            if abs(gh - ga) >= 3:
                hooks.append((6, f'розгромна перемога «{name(w)}»', f'Перемога з різницею в {abs(gh - ga)} {plural(abs(gh - ga), "м’яч", "м’ячі", "м’ячів")}.'))
            lrun = 0
            for m in reversed([m for m in DATA['matches'] if m[5] == 'upl' and l in m[1:3] and m[0] <= d]):
                gf, gg = (m[3], m[4]) if m[1] == l else (m[4], m[3])
                if gf < gg:
                    lrun += 1
                else:
                    break
            if lrun >= 3:
                hooks.append((5, f'«{name(l)}» програє {lrun}-й матч поспіль', f'У {gen(l)} {lrun} {plural(lrun, "поразка", "поразки", "поразок")} поспіль у чемпіонаті.'))
        else:
            if gh + ga >= 4:
                hooks.append((6, 'результативна нічия', f'У матчі забито {gh + ga} {plural(gh + ga, "гол", "голи", "голів")}.'))
        tb = table_through(lab, shift(d, -1))
        ta = table_through(lab, d)
        pb = {r[0]: i for i, r in enumerate(tb, 1)}
        pa = {r[0]: i for i, r in enumerate(ta, 1)}
        if ta and tb and ta[0][0] != tb[0][0] and ta[0][0] in (h, a):
            hooks.append((7, f'«{name(ta[0][0])}» очолює таблицю УПЛ', f'Після цього матчу {gen(ta[0][0])} очолює таблицю.'))
        if w and w in pa and w in pb and pb[w] - pa[w] >= 2:
            hooks.append((4, f'«{name(w)}» піднімається на {pa[w]}-е місце', f'{gen(w)} піднімається з {pb[w]}-го на {pa[w]}-е місце.'))
        hooks.sort(key=lambda x: -x[0])
        base = f'«{name(h)}» — «{name(a)}» {gh}:{ga}'
        if hooks:
            title = f'{base}: {hooks[0][1]}'
        else:
            title = base + (': нічия' if not w else f': перемога «{name(w)}»' + (' на виїзді' if w == a else ''))
        rd = sorted(k.split('|')[0] for k, r in ROUNDS.items() if r == rnd and season_of(k.split('|')[0], 'upl')[0] == lab) if rnd else []
        moved = rd and abs((date.fromisoformat(d) - date.fromisoformat(rd[len(rd) // 2])).days) > 5
        rlab = (f'перенесений матч {rnd}-го туру ' if moved else f'{rnd}-й тур ') if rnd else ''
        p1 = (f'{day(d)}, {rlab}Прем’єр-ліги: {gen(h)} — {gen(a)} {gh}:{ga}. '
              + (f'Перемога {"господарів" if w == h else "гостей"}.' if w else 'Команди розійшлися миром.'))
        p2 = ' '.join(x[2] for x in hooks[:3])
        n2 = len(meet) + 1
        w2, d2, l2 = rec(meet + [[d, h, a, gh, ga, 'upl']], h)
        p3 = (f'Усі {n2} {plural(n2, "матч", "матчі", "матчів")} між командами виграв {gen(h if w2 else a)}.' if (w2 == n2 or l2 == n2) and n2 > 1 else None) or f'Загалом команди зіграли між собою {n2} {plural(n2, "матч", "матчі", "матчів")}: {w2} {plural(w2, "перемога", "перемоги", "перемог")} {gen(h)}, {d2} {plural(d2, "нічия", "нічиї", "нічиїх")} і {l2} {plural(l2, "перемога", "перемоги", "перемог")} {gen(a)}.'
        p4 = ''
        if h in pa and a in pa:
            p4 = f'Після гри {gen(h)} іде {pa[h]}-м у таблиці з {ta[pa[h] - 1][7]} {plural(ta[pa[h] - 1][7], "очком", "очками", "очками")}, {gen(a)} {pa[a]}-м з {ta[pa[a] - 1][7]}.'
        nx = []
        for t in (h, a):
            f_ = [x for x in DATA['matches'] if x[5] == 'upl' and t in x[1:3] and x[0] > d][:1] or [[x[0], x[2], x[3]] for x in FIXTURES if t in (x[2], x[3])][:1]
            if f_:
                x = f_[0]
                opp = x[2] if x[1] == t else x[1]
                nx.append(f'{gen(t)} наступний матч грає {day(x[0])} проти {gen(opp)}')
        p5 = ('; '.join(nx) + '.') if nx else ''
        # richer body: what happened, the series, the table, form, what next
        last5 = ''.join(res_row(m) for m in list(reversed(meet))[:5])
        rows_t = ''
        if h in pa and a in pa:
            idx_ = sorted({i for t in (h, a) for i in range(max(0, pa[t] - 2), min(len(ta), pa[t] + 1))})   # each club ±1 place
            groups, g = [], [idx_[0]]
            for i in idx_[1:]:
                if i == g[-1] + 1:
                    g.append(i)
                else:
                    groups.append(g)
                    g = [i]
            groups.append(g)
            rows_t = ''.join(table_html(lab, ta[g[0]:g[-1] + 1], False, compact=True, start=g[0] + 1, total=len(ta)).replace('<div class="note mt8">Таблиця складена з результатів усіх матчів сезону; при рівності очок дивимось очні матчі, різницю і забиті м’ячі.</div>', '') for g in groups)
        fh_, fa_ = form_of(h, lab, before=d), form_of(a, lab, before=d)
        body = (f'<p class="lead-p">{e(p1)}</p>' + (f'<p>{e(p2)}</p>' if p2 else '')
                + f'<p class="pv-res">{link(h, True)} <b>{gh}:{ga}</b> {link(a, True)}</p>'
                + (f'<h2 class="h">Голи</h2><p>{gl_}</p>' if (gl_ := goals_html(d, h, a)) else '')
                + (f'<p><a href="{mu_}">Хід матчу, склади і статистика →</a></p>' if (mu_ := match_url(d, h, a)) else '')
                + f'<h2 class="h">Історія протистояння</h2><p>{e(p3)}</p>'
                + (f'<div class="scroll"><table class="tbl res"><tbody>{last5}</tbody></table></div>' if last5 else '')
                + (f'<p><a href="{h2h_url(h, a)}">Уся історія зустрічей {e(name(h))} — {e(name(a))} →</a></p>' if h2h_url(h, a) else '')
                + (f'<h2 class="h">Таблиця після гри</h2><p>{e(p4)}</p>{rows_t}' if p4 else '')
                + f'<h2 class="h">Форма команд</h2><div class="pv-form"><div>{link(h, True)} {form_html(fh_)}</div><div>{link(a, True)} {form_html(fa_)}</div></div>'
                + '<p class="note">Останні 5 матчів чемпіонату, включно з цим; найсвіжіший праворуч.</p>'
                + (f'<h2 class="h">Що далі</h2><p>{e(p5[0].upper() + p5[1:])}</p>' if p5 else '')
                + f'<p><a href="/league/upl/{slug_season(lab)}/">Повна таблиця УПЛ {e(lab)} →</a></p>')
        out.append({'slug': f'novyna-{h}-{a}-{d}', 'title': title, 'date': d, 'lead': p1 + (' ' + p2 if p2 else ''), 'body': body,
                    'kind': 'Новина', 'clubs': [h, a], 'score': f'{gh}:{ga}'})
    return out


# ---------- analytics after every round ----------
def form_table_articles():
    out = []
    by = defaultdict(list)
    for key, rnd in ROUNDS.items():
        d = key.split('|')[0]
        if d >= NEWS_FROM:
            by[(season_of(d, 'upl')[0], rnd)].append(d)
    for (lab, rnd), ds in sorted(by.items()):
        if len(ds) < 6:
            continue
        upto = max(ds)
        pub = shift(upto, 1)
        if pub > TODAY:
            continue
        clubs = [r[0] for r in table_through(lab, upto)]
        rows = []
        for t in clubs:
            f = form_of(t, lab, before=upto)
            pts = sum({'W': 3, 'D': 1, 'L': 0}[x[0]] for x in f)
            ms = [m for m in DATA['matches'] if m[5] == 'upl' and t in m[1:3] and season_of(m[0], 'upl')[0] == lab and m[0] <= upto][-5:]
            gf = sum((m[3] if m[1] == t else m[4]) for m in ms)
            ga = sum((m[4] if m[1] == t else m[3]) for m in ms)
            rows.append((t, pts, gf, ga, f))
        rows.sort(key=lambda r: (-r[1], -(r[2] - r[3]), -r[2]))
        pos = {t: i for i, t in enumerate(clubs, 1)}
        top, bot = rows[0], rows[-1]
        riser = max(rows, key=lambda r: pos[r[0]] - (rows.index(r) + 1))
        faller = min(rows, key=lambda r: pos[r[0]] - (rows.index(r) + 1))
        p1 = (f'Звичайна таблиця показує весь сезон, а таблиця форми — лише останні 5 матчів кожної команди. Після {rnd}-го туру найкраща форма в '
              f'{gen(top[0])}: {top[1]} {plural(top[1], "очко", "очки", "очок")} з 15 можливих, м’ячі {top[2]}:{top[3]}.')
        p2 = f'Найгірша форма у {gen(bot[0])}: {bot[1]} {plural(bot[1], "очко", "очки", "очок")} за п’ять матчів.'
        d1 = pos[riser[0]] - (rows.index(riser) + 1)
        d2 = (rows.index(faller) + 1) - pos[faller[0]]
        p3 = ''
        if d1 >= 3:
            p3 += f'{gen(riser[0])} у загальній таблиці {pos[riser[0]]}-й, а за формою {rows.index(riser) + 1}-й: команда грає краще, ніж показує її місце. '
        if d2 >= 3:
            p3 += f'Навпаки, {gen(faller[0])} — {pos[faller[0]]}-й у таблиці, але лише {rows.index(faller) + 1}-й за формою.'
        trs = ''.join(f'<tr><td class="n pos">{i}</td><td>{link(t, True)}</td><td class="n">{pos[t]}</td><td class="n b">{pts}</td><td class="n">{gf}:{ga}</td><td>{form_html(f)}</td></tr>'
                      for i, (t, pts, gf, ga, f) in enumerate(rows, 1))
        body = (f'<p class="lead-p">{e(p1)}</p><p>{e(p2)}</p>' + (f'<p>{e(p3.strip())}</p>' if p3 else '')
                + f'<div class="scroll"><table class="tbl"><thead><tr><th class="n">#</th><th>Команда</th><th class="n">Місце в таблиці</th><th class="n">Очки за 5</th><th class="n">М’ячі</th><th>Матчі</th></tr></thead><tbody>{trs}</tbody></table></div>'
                + FORM_NOTE + f'<p><a href="/league/upl/{slug_season(lab)}/">Повна таблиця УПЛ {e(lab)} →</a></p>')
        out.append({'slug': f'analityka-forma-upl-{slug_season(lab)}-tur-{rnd}', 'title': f'Таблиця форми УПЛ після {rnd}-го туру: хто в ударі, а хто просів',
                    'date': pub, 'lead': p1, 'body': body, 'kind': 'Аналітика', 'clubs': [top[0]]})
    return out


# ---------- facts: this day in history ----------
def this_day_articles():
    out = []
    k = 0
    while shift(STORIES_FROM, k) <= TODAY:
        dd = shift(STORIES_FROM, k)
        k += 1
        md = dd[5:]
        ms = [m for m in DATA['matches'] if m[0][5:] == md and m[0] < dd]
        if len(ms) < 3:
            continue

        def weight(m):
            eu = m[5] in EURO
            ukr = m[1] in T and m[2] in T
            big = abs(m[3] - m[4])
            derby = {m[1], m[2]} == {'dynamo-kyiv', 'shakhtar-donetsk'}
            uawin = (m[1] in T and m[3] > m[4]) or (m[2] in T and m[4] > m[3])
            return (10 if derby else 0) + (6 if eu and uawin else 2 if eu else 0) + big + (1 if ukr else 0)
        top = sorted(ms, key=weight, reverse=True)[:8]
        star = top[0]
        yrs = int(dd[:4]) - int(star[0][:4])
        sent = (f'{day(star[0])} — рівно {yrs} {plural(yrs, "рік", "роки", "років")} тому — {gen(star[1])} і {gen(star[2])} зіграли {star[3]}:{star[4]} '
                f'({COMP_UK[star[5]]}).')
        p1 = (f'Що відбувалося в українському футболі {int(md[3:])} {MONTHS[int(md[:2]) - 1]} у різні роки. У нашій базі на цей день припадає '
              f'{len(ms)} {plural(len(ms), "матч", "матчі", "матчів")} українських клубів.')
        rows_ = ''.join(res_row(m) for m in sorted(top, key=lambda m: m[0], reverse=True))
        body = f'<p class="lead-p">{e(p1)}</p><p>{e(sent)}</p><h2 class="h">Найпомітніші матчі цього дня</h2><div class="scroll"><table class="tbl res"><tbody>{rows_}</tbody></table></div>'
        cl = [t for t in (star[1], star[2]) if t in T]
        out.append({'slug': f'tsei-den-v-istorii-{dd}', 'title': f'Цей день в історії: {int(md[3:])} {MONTHS[int(md[:2]) - 1]} в українському футболі',
                    'date': dd, 'lead': p1 + ' ' + sent, 'body': body, 'kind': 'Цей день', 'clubs': cl})
    return out


SECTIONS = [('novyny', 'Новини матчів', 'Наші новини про кожен матч УПЛ і топ-ліг Європи: результат, серії, віхи в історії зустрічей і що змінилося в таблиці.', ('Новина',), 'кожен матч УПЛ з цифрами'),
            ('analityka', 'Аналітика', 'Прев’ю матчів, огляди турів і таблиця форми — розбір сезону в цифрах.', ('Прев’ю', 'Огляд туру', 'Аналітика'), 'прев’ю, огляди турів, форма'),
            ('fakty', 'Цікаві факти', 'Рекорди клубів, найзручніші суперники, «цей день в історії» та інші факти з історії українського футболу.', ('Цифри клубу', 'Цей день', 'Стаття'), 'рекорди, суперники, історія')]


def section_of(a):
    return next(s for s in SECTIONS if a['kind'] in s[3])


# ---------- head-to-head pages (long-tail SEO: «Динамо Шахтар історія зустрічей», «скільки разів … обіграв …») ----------
H2H_MIN = 8          # a page exists for every pair of Ukrainian clubs with at least this many meetings
H2H_INDEX = 42       # …but only pairs with this many are open to Google for now (grow the index slowly; 50 until wave 2, 21.12)
# wave 2 (owner 21.12, after Search Console took wave 1 well): the best-known clubs of the other top-5 leagues, 8 per league
WAVE2_CLUBS = {'barcelona', 'real-madrid', 'atletico-madrid', 'sevilla', 'valencia', 'villarreal', 'athletic-bilbao', 'real-sociedad',
               'juventus', 'inter', 'milan', 'napoli', 'roma', 'lazio', 'atalanta', 'fiorentina',
               'bayern', 'dortmund', 'leverkusen', 'rb-leipzig', 'frankfurt', 'stuttgart', 'gladbach', 'schalke',
               'psg', 'marseille', 'lyon', 'monaco', 'lille', 'nice', 'lens', 'rennes'}


def h2h_pairs():
    c = defaultdict(list)
    for m in DATA['matches']:
        if m[1] in T and m[2] in T:
            c[tuple(sorted((m[1], m[2])))].append(m)
    return {k: v for k, v in c.items() if len(v) >= H2H_MIN}


H2H_PAIRS = {}


def h2h_url(a, b):
    k = tuple(sorted((a, b)))
    return f'/h2h/{k[0]}-vs-{k[1]}/' if k in H2H_PAIRS else None



def series_story(ms, a, b, nm, title=True):
    """«Історія протистояння» from results only: who ruled which decade, the longest runs, goals, home ground. ms = rows
    [date, home, away, gh, ga, …] in date order; nm(t) gives a club's name. Every pairing gets its own text."""
    if len(ms) < 8:
        return ''
    na, nb = nm(a), nm(b)
    r = lambda m: ('W' if (m[3] > m[4]) == (m[1] == a) else 'L') if m[3] != m[4] else 'D'      # from a's side
    q = lambda x: f'«{x}»'
    ps = []
    # 1 — eras: the decade leader
    decs = defaultdict(list)
    for m in ms:
        decs[int(m[0][:4]) // 10 * 10].append(m)
    eras = []
    for d0, v in sorted(decs.items()):
        if len(v) < 3:
            continue
        w = sum(1 for m in v if r(m) == 'W')
        l = sum(1 for m in v if r(m) == 'L')
        dd = len(v) - w - l
        who = na if w > l else nb if l > w else None
        eras.append((d0, who, w, dd, l))
    if len(eras) >= 2:
        bits = [f'у {d0}-ті ' + (f'попереду {q(who)} ({w}–{dd}–{l})' if who else f'рівно ({w}–{dd}–{l})') for d0, who, w, dd, l in eras]
        lead = [x[1] for x in eras if x[1]]
        turn = next((eras[i] for i in range(1, len(eras)) if eras[i][1] and eras[i - 1][1] and eras[i][1] != eras[i - 1][1]), None)
        ps.append('По десятиліттях: ' + '; '.join(bits) + ' (рахунок: перемоги, нічиї, поразки ' + q(na) + ').'
                  + (f' Перелом — {turn[0]}-ті: відтоді попереду {q(turn[1])}.' if turn else
                     (f' {q(lead[0])} тримає перевагу в кожному десятилітті, де пара грала хоча б тричі.' if lead and len(set(lead)) == 1 and len(lead) == len(eras) else '')))
    # 2 — runs
    def runs(ok):
        best, cur, st = (0, None, None), 0, None
        for m in ms:
            if ok(r(m)):
                cur += 1
                st = st or m[0]
                if cur > best[0]:
                    best = (cur, st, m[0])
            else:
                cur, st = 0, None
        return best
    wa, wb = runs(lambda x: x == 'W'), runs(lambda x: x == 'L')
    ua, ub = runs(lambda x: x != 'L'), runs(lambda x: x != 'W')
    rb = []
    for who, w_, u_ in ((na, wa, ua), (nb, wb, ub)):
        if w_[0] >= 2:
            rb.append(f'найдовша переможна серія {q(who)}: {w_[0]} {plural(w_[0], "матч", "матчі", "матчів")} поспіль ({day(w_[1])} — {day(w_[2])})'
                      + (f', без поразок {u_[0]} {plural(u_[0], "матч", "матчі", "матчів")}' if u_[0] > w_[0] else ''))
        elif u_[0] >= 3:
            rb.append(f'{q(who)} жодного разу не вигравав двічі поспіль, але мав серію з {u_[0]} матчів без поразок')
    if rb:
        ps.append('Серії: ' + '; '.join(rb) + '.')
    # 3 — goals
    g = [m[3] + m[4] for m in ms]
    mx = max(ms, key=lambda m: (m[3] + m[4], m[0]))
    nil = sum(1 for m in ms if m[3] == m[4] == 0)
    bt = sum(1 for m in ms if m[3] and m[4])
    over = sum(1 for x in g if x >= 3)
    ps.append(f'У середньому за зустріч забивають {dec(sum(g) / len(ms), 2)} голу. Обидві команди забивали в {pct(bt, len(ms))} матчів, '
              f'три й більше голів у {pct(over, len(ms))}' + (f', а {nil} {plural(nil, "раз", "рази", "разів")} усе закінчилося 0:0' if nil else ', і жодного разу 0:0')
              + f'. Найрезультативніша гра: {nm(mx[1])} {mx[3]}:{mx[4]} {nm(mx[2])} ({day(mx[0])}).')
    # 4 — home ground
    ha = [m for m in ms if m[1] == a]
    hb = [m for m in ms if m[1] == b]
    if len(ha) >= 4 and len(hb) >= 4:
        wha = sum(1 for m in ha if m[3] > m[4])
        whb = sum(1 for m in hb if m[3] > m[4])
        aw = sum(1 for m in ha if m[4] > m[3]) + sum(1 for m in hb if m[4] > m[3])
        ps.append(f'Удома {q(na)} виграє {pct(wha, len(ha))} цих матчів, {q(nb)} {pct(whb, len(hb))}. Гості перемагали {aw} {plural(aw, "раз", "рази", "разів")} з {len(ms)}'
                  + (' — у цій парі своє поле важить мало.' if aw * 3 >= len(ms) else '.'))
    h = ''.join(f'<p>{e(x)}</p>' for x in ps)
    return (f'<section class="card story"><h2 class="h">Історія протистояння</h2>{h}</section>' if title else h) if ps else ''

def h2h_page(pair, ms):
    # the club with more matches in the series' history leads the title (Dynamo before Shakhtar, etc.)
    a, b = sorted(pair, key=lambda t: -sum(1 for m in DATA['matches'] if t in m[1:3]))
    na, nb = name(a), name(b)
    n = len(ms)
    w, d_, l = rec(ms, a)
    gfa = sum(m[3] if m[1] == a else m[4] for m in ms)
    gfb = sum(m[4] if m[1] == a else m[3] for m in ms)
    first, last = ms[0], ms[-1]
    pa = lambda m: (m[3], m[4]) if m[1] == a else (m[4], m[3])
    big_a = max((m for m in ms if pa(m)[0] > pa(m)[1]), key=lambda m: (pa(m)[0] - pa(m)[1], pa(m)[0]), default=None)
    big_b = max((m for m in ms if pa(m)[1] > pa(m)[0]), key=lambda m: (pa(m)[1] - pa(m)[0], pa(m)[1]), default=None)
    sc = lambda m: f'{name(m[1])} {m[3]}:{m[4]} {name(m[2])}'
    # current run in the series
    run_t, run_n = None, 0
    for m in reversed(ms):
        x, y = pa(m)
        r = a if x > y else b if y > x else 'D'
        if run_t is None:
            run_t = r
        if r != run_t:
            break
        run_n += 1
    leader = na if w > l else nb if l > w else None
    p1 = (f'«{na}» і «{nb}» зіграли між собою {n} {plural(n, "офіційний матч", "офіційні матчі", "офіційних матчів")}: '
          f'{w} {plural(w, "перемога", "перемоги", "перемог")} «{na}», {d_} {plural(d_, "нічия", "нічиї", "нічиїх")} і {l} {plural(l, "перемога", "перемоги", "перемог")} «{nb}». '
          f'Різниця м’ячів {gfa}:{gfb}' + (f', тож за всю історію перевага на боці «{leader}».' if leader else ', історія протистояння рівна.'))
    p2 = (f'Перша офіційна зустріч у нашій базі: {day(first[0])}, {sc(first)} ({COMP_UK[first[5]]}). Остання: {day(last[0])}, {sc(last)}.')
    if run_t == 'D' and run_n >= 2:
        p2 += f' Останні {run_n} {plural(run_n, "матч", "матчі", "матчів")} завершилися внічию.'
    elif run_t in (a, b) and run_n >= 2:
        p2 += f' «{name(run_t)}» виграв {run_n} останніх {plural(run_n, "матч", "матчі", "матчів")} поспіль.'
    p3 = ''
    if big_a:
        p3 += f'Найбільша перемога «{na}»: {pa(big_a)[0]}:{pa(big_a)[1]} ({day(big_a[0])}). '
    if big_b:
        p3 += f'Найбільша перемога «{nb}»: {pa(big_b)[1]}:{pa(big_b)[0]} ({day(big_b[0])}).'
    nxt = [f for f in FIXTURES if {f[2], f[3]} == {a, b}]
    # tables
    comps = defaultdict(list)
    for m in ms:
        comps[m[5]].append(m)
    crow = ''.join(f'<tr><td>{comp_link(c)}</td><td class="n">{len(v)}</td><td class="n">{"–".join(map(str, rec(v, a)))}</td></tr>' for c, v in sorted(comps.items(), key=lambda kv: -len(kv[1])))
    decs = defaultdict(list)
    for m in ms:
        decs[m[0][:3] + '0'].append(m)
    drow = ''.join(f'<tr><td>{k}-ті</td><td class="n">{len(v)}</td><td class="n">{rec(v, a)[0]}</td><td class="n">{rec(v, a)[1]}</td><td class="n">{rec(v, a)[2]}</td></tr>' for k, v in sorted(decs.items()))
    at_a = [m for m in ms if m[1] == a]
    at_b = [m for m in ms if m[1] == b]
    wa, da, la = rec(at_a, a)
    wb, db, lb = rec(at_b, a)
    venue = (f'<div class="two"><div class="card tile"><div class="k">Удома в «{e(na)}» · В–Н–П «{e(na)}»</div><div class="v">{wa}–{da}–{la}</div><div class="s">{len(at_a)} {plural(len(at_a), "матч", "матчі", "матчів")} · перемоги «{e(na)}»: {pct(wa, len(at_a))}</div></div>'
             f'<div class="card tile"><div class="k">Удома в «{e(nb)}» · В–Н–П «{e(na)}»</div><div class="v">{wb}–{db}–{lb}</div><div class="s">{len(at_b)} {plural(len(at_b), "матч", "матчі", "матчів")} · перемоги «{e(na)}»: {pct(wb, len(at_b))}</div></div></div>')
    alls = ''.join(res_row(m) for m in reversed(ms))
    qa = [(f'Скільки матчів зіграли {na} і {nb}?', f'{n} {plural(n, "офіційний матч", "офіційні матчі", "офіційних матчів")} (чемпіонати і єврокубки; кубки поки не враховані).'),
          (f'Скільки разів {na} обіграв {nb}?', f'{w} {plural(w, "раз", "рази", "разів")} з {n}.'),
          (f'Скільки разів {nb} обіграв {na}?', f'{l} {plural(l, "раз", "рази", "разів")} з {n}.'),
          (f'Скільки нічиїх було між {na} і {nb}?', f'{d_} {plural(d_, "нічия", "нічиї", "нічиїх")}.')]
    if big_a:
        qa.append((f'Яка найбільша перемога {na} над {nb}?', f'{pa(big_a)[0]}:{pa(big_a)[1]}, {day(big_a[0])} ({sc(big_a)}).'))
    if big_b:
        qa.append((f'Яка найбільша перемога {nb} над {na}?', f'{pa(big_b)[1]}:{pa(big_b)[0]}, {day(big_b[0])} ({sc(big_b)}).'))
    qa.append((f'Коли була остання гра {na} — {nb}?', f'{day(last[0])}: {sc(last)}.'))
    if nxt:
        qa.append((f'Коли наступний матч {na} — {nb}?', f'{when(nxt[0][0], nxt[0][1])}, {nxt[0][4]}-й тур УПЛ: {name(nxt[0][2])} — {name(nxt[0][3])}.'))
    faq_html = ''.join(f'<details class="qa"><summary>{e(q)}</summary><p>{e(x)}</p></details>' for q, x in qa)
    schema = {'@context': 'https://schema.org', '@type': 'FAQPage',
              'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': x}} for q, x in qa]}
    k = tuple(sorted(pair))
    url = f'/h2h/{k[0]}-vs-{k[1]}/'
    title = f'{na} — {nb}: історія зустрічей і статистика всіх {n} {plural(n, "матчу", "матчів", "матчів")} | WhatIfSpot'
    desc = f'{na} проти {nb}: {n} матчів, {w} перемог {na}, {d_} нічиїх, {l} перемог {nb}. Найбільші перемоги, по десятиліттях, удома і в гостях, усі результати.'
    idx = n >= H2H_INDEX
    pg = [head(title, desc, url, idx, ld(schema)), crumbs(('Протистояння', '/h2h/'), (f'{na} — {nb}', None))]
    pg.append(f'<section class="club-hero"><div class="ch-top h2h-top"><a href="/team/{a}/">{crest(a, 72)}</a><div class="ch-t"><h1 class="h">{e(na)} — {e(nb)}</h1>'
              f'<div class="sub">Історія протистояння: {n} {plural(n, "офіційний матч", "офіційні матчі", "офіційних матчів")} з {first[0][:4]} року</div></div><a href="/team/{b}/">{crest(b, 72)}</a></div><div class="hero-pad"></div></section>')
    ins = [(f'{w}–{d_}–{l}', f'перемоги «{na}», нічиї, перемоги «{nb}». М’ячі {gfa}:{gfb}.', 'gold' if w != l else 'neutral'),
           (f'{lm[3]}:{lm[4]}' if (lm := last) else '', f'остання зустріч, {day(last[0])}: {sc(last)}.', 'neutral')]
    if run_t in (a, b) and run_n >= 2:
        ins.append((str(run_n), f'{plural(run_n, "матч", "матчі", "матчів")} поспіль виграє «{name(run_t)}».', 'good'))
    elif run_t == 'D' and run_n >= 2:
        ins.append((str(run_n), f'останні {plural(run_n, "матч", "матчі", "матчів")} — нічиї.', 'neutral'))
    if big_a:
        ins.append((f'{pa(big_a)[0]}:{pa(big_a)[1]}', f'найбільша перемога «{na}», {day(big_a[0])}.', 'good'))
    if big_b:
        ins.append((f'{pa(big_b)[1]}:{pa(big_b)[0]}', f'найбільша перемога «{nb}», {day(big_b[0])}.', 'bad'))
    if nxt:
        ins.append((day(nxt[0][0], False), f'наступна зустріч: {name(nxt[0][2])} — {name(nxt[0][3])}, {nxt[0][4]}-й тур УПЛ.', 'neutral'))
    pg.append(f'<section><h2 class="h">Головне в цифрах</h2>{insight_cards(ins[:6])}</section>')
    pg.append(f'<section class="card story"><h2 class="h">Коротко про протистояння</h2><p>{e(p1)}</p><p>{e(p2)}</p>' + (f'<p>{e(p3.strip())}</p>' if p3 else '')
              + (f'<p><b>Наступна зустріч:</b> {e(when(nxt[0][0], nxt[0][1]))}, {nxt[0][4]}-й тур УПЛ — {link(nxt[0][2])} проти {link(nxt[0][3])}.</p>' if nxt else '') + '</section>')
    pg.append(series_story(ms, a, b, name))
    pg.append(f'<section><h2 class="h">Удома і в гостях</h2>{venue}</section>')
    pg.append(f'<section class="two"><div class="card"><h2 class="h">По турнірах</h2><div class="scroll"><table class="tbl"><thead><tr><th>Турнір</th><th class="n">Матчі</th><th class="n">В–Н–П «{e(na)}»</th></tr></thead><tbody>{crow}</tbody></table></div></div>'
              f'<div class="card"><h2 class="h">По десятиліттях</h2><div class="scroll"><table class="tbl"><thead><tr><th>Роки</th><th class="n">Матчі</th><th class="n">{e(na)}</th><th class="n">Нічиї</th><th class="n">{e(nb)}</th></tr></thead><tbody>{drow}</tbody></table></div></div></section>')
    pg.append(f'<section class="card"><h2 class="h">Усі матчі {e(na)} — {e(nb)}</h2><div class="scroll"><table class="tbl res" data-page="20"><tbody>{alls}</tbody></table></div></section>')
    pg.append(f'<section class="card"><h2 class="h">Питання й відповіді</h2>{faq_html}</section>')
    others = sorted((kk for kk in H2H_PAIRS if (a in kk or b in kk) and kk != k), key=lambda kk: -len(H2H_PAIRS[kk]))[:8]
    if others:
        pg.append('<section class="card"><h2 class="h">Інші протистояння</h2><div class="pairs">' + ''.join(
            f'<a href="/h2h/{x[0]}-vs-{x[1]}/">{crest(x[0], 22)}{e(name(x[0]))} — {e(name(x[1]))}{crest(x[1], 22)}<small>{len(H2H_PAIRS[x])}</small></a>' for x in others) + '</div></section>')
    pg.append(foot())
    return url, idx, '\n'.join(pg)


SC_NAME_FIX = {'Raphinha': 'Рафінья', 'Vinícius Júnior': 'Вінісіус Жуніор', 'Rodrygo': 'Родріго', 'Evanilson': 'Еванілсон',
               'João Pedro': 'Жуан Педру', 'Igor Thiago': 'Ігор Тьягу', 'Pedri': 'Педрі', 'Gavi': 'Гаві', 'Isco': 'Іско'}


def sc_name(x):
    """Short Ukrainian name of a league scorer. Wikidata labels are often full names («Ерлінг Браут Голанн»),
    so keep as many words as the English name has (first and last), else the English name."""
    en = x.get('name') or ''
    if en in SC_NAME_FIX:
        return SC_NAME_FIX[en]
    uk = (x.get('uk') or '').split()
    n = len(en.split())
    if not uk:
        return en
    if len(uk) == n:
        return ' '.join(uk)
    if n == 2 and len(uk) > 2:
        return f'{uk[0]} {uk[-1]}'
    return ' '.join(uk)


def world_scorers_block():
    """/players/: the world first. Scorers of the current season in the top-5 leagues and the Champions League."""
    rows, cards = [], ''
    for code in ('eng', 'esp', 'ita', 'ger', 'fra'):
        if code not in LG:
            continue
        sc = load(f'leagues/{code}_scorers.json', {})
        lst = [x for x in sc.get('scorers', []) if re.search(r'[^\W\d_]', x.get('name') or '')]
        if not lst:
            continue
        for x in lst:
            rows.append((x['goals'], code, x))
        li = ''.join(f'<li>{flag_cc(x.get("cc"), x.get("nat"))} <span>{e(sc_name(x))}</span><small>{e(lg_name(x["club"]) if x.get("club") in LG_TEAM else x.get("club_en", ""))}</small><b>{x["goals"]}</b></li>' for x in lst[:5])
        cards += f'<div class="wsc"><h3><a href="{lg_league_url(code)}">{e(lgn(code))}</a></h3><ol>{li}</ol></div>'
    if not rows:
        return ''
    rows.sort(key=lambda r: (-r[0], sc_name(r[2])))
    trs = ''.join(f'<tr><td class="n pos">{i}</td><td>{flag_cc(x.get("cc"), x.get("nat"))} {e(sc_name(x))}</td>'
                  f'<td>{lg_badge(x["club"], 16) if x.get("club") in LG_TEAM else ""} {e(lg_name(x["club"]) if x.get("club") in LG_TEAM else x.get("club_en", ""))}</td>'
                  f'<td class="hide-s">{e(lgn(code))}</td><td class="n b">{g}</td></tr>' for i, (g, code, x) in enumerate(rows[:15], 1))
    ucl = ''
    cur = sorted(EU['seasons'])[-1] if EU['seasons'] else None
    if cur and 'ucl' in EU['seasons'][cur]:
        ucl = eu_scorers([m for m in eu_matches('ucl', cur) if m[2] not in EU_QUAL], 10).replace('<h2 class="h">Бомбардири</h2>', f'<h2 class="h">Бомбардири Ліги чемпіонів {e(cur.replace("-", "/"))}</h2>', 1)
    return (f'<section class="card"><h2 class="h">Найкращі бомбардири топ-ліг Європи</h2>'
            f'<div class="scroll"><table class="tbl lgt"><thead><tr><th class="n">#</th><th>Гравець</th><th>Клуб</th><th class="hide-s">Ліга</th><th class="n">Голи</th></tr></thead><tbody>{trs}</tbody></table></div>'
            f'<p class="note">Голи лише в чемпіонаті поточного сезону. Дані з англійської Вікіпедії (CC BY-SA), оновлюються щодня.</p></section>'
            f'<section class="card"><h2 class="h">Лідери кожної ліги</h2><div class="wsc-g">{cards}</div></section>{ucl}')


MD_LEAGUES = ['upl', 'eng', 'esp', 'ita', 'ger', 'fra']


def matchday_page():
    """/matchi/: matches by day (yesterday / today / tomorrow and a date strip), grouped by league, like a match centre.
    The page ships the build-time window; src/search.js (wisMatchday) reloads results and fixtures from data/tables.json,
    which the bot commits twice a day, so the page stays current between deploys. No live minutes (no paid API yet)."""
    lo, hi = shift(TODAY, -10), shift(TODAY, 21)
    meta, ms, pages, crests = {}, [], [], {}
    for code in MD_LEAGUES:
        if code == 'upl':
            if CUR not in TABLES and not FIXTURES:
                continue
            nm_, url_ = 'УПЛ', f'/league/upl/{slug_season(CUR)}/'
            tab, cal = url_ + '#tab-tablytsia', url_ + '#tab-matchi'
            res = [m[:5] for m in DATA['matches'] if m[5] == 'upl' and lo <= m[0] <= hi and m[3] is not None]
            fx = [[f[0], f[1], f[2], f[3]] for f in FIXTURES if lo <= f[0] <= hi]
            turl = '/team/'
        else:
            if code not in LG:
                continue
            nm_, url_ = lgn(code), lg_league_url(code)
            tab, cal = url_ + '#tab-tablytsia', url_ + '#tab-kalendar'
            res = [m[:5] for m in LG[code]['matches'] if lo <= m[0] <= hi and m[3] is not None]
            fx = [f[:4] for f in LG[code]['fixtures'] if lo <= f[0] <= hi]
            turl = '/klub/'
        meta[code] = {'n': nm_, 'u': url_, 't': tab, 'c': cal, 'tu': turl, 'cc': LG_COUNTRY[code][0] if code in LG_COUNTRY else 'Україна'}
        for m in res:
            ms.append([code, m[0], '', m[1], m[2], m[3], m[4]])
        done = {(m[0], m[1], m[2]) for m in res}
        for f in fx:
            if (f[0], f[2], f[3]) not in done:
                ms.append([code, f[0], f[1] or '', f[2], f[3], None, None])
        for m in ms:
            if m[0] != code:
                continue
            for t in (m[3], m[4]):
                if t not in crests:
                    if code == 'upl':
                        crests[t] = [name(t), f'/logos/{t}.png' if t in LOGOS else '']
                    else:
                        src_ = f'/crests/s/{t}.png' if (ROOT / f'src/crests/s/{t}.png').exists() else (f'/crests/{t}.png' if (ROOT / f'src/crests/{t}.png').exists() else '')
                        crests[t] = [lg_name(t) if t in LG_TEAM else t, src_]
            if (match_url(m[1], m[3], m[4]) if code == 'upl' else lg_match_url(m[1], m[3], m[4])):
                pages.append(f'{m[3]}-vs-{m[4]}-{m[1]}')
    data = {'today': TODAY, 'lg': meta, 'ms': sorted(ms, key=lambda m: (m[1], MD_LEAGUES.index(m[0]), m[2] or '99', m[3])), 'cr': crests, 'pg': sorted(set(pages))}

    def render(d):
        out = ''
        for code in MD_LEAGUES:
            day_ms = [m for m in data['ms'] if m[0] == code and m[1] == d]
            if not day_ms:
                continue
            L = meta[code]
            rows = ''
            for m in day_ms:
                key = f'{m[3]}-vs-{m[4]}-{m[1]}'
                murl = f'/match/{key}/' if key in pages else None
                sc = f'{m[5]}:{m[6]}' if m[5] is not None else '–:–'
                st = 'Кінець' if m[5] is not None else (m[2] or 'час уточнюється')
                side = lambda t: (f'<a class="md-t" href="{L["tu"]}{t}/">' + (f'<img src="{crests[t][1]}" width="20" height="20" alt="" loading="lazy">' if crests[t][1] else '<span class="md-ni"></span>')
                                  + f'<span>{e(crests[t][0])}</span></a>')
                act = (f'<a class="md-a" href="{murl}">{"Звіт і цифри" if m[5] is not None else "Анонс"}</a>' if murl else '')
                rows += (f'<div class="md-r{" fin" if m[5] is not None else ""}"><span class="md-s">{e(st)}</span><div class="md-m">{side(m[3])}'
                         f'<{"a href=" + chr(34) + murl + chr(34) if murl else "span"} class="md-sc">{sc}</{"a" if murl else "span"}>{side(m[4])}</div>{act}</div>')
            out += (f'<section class="card md-g"><div class="md-h"><a href="{L["u"]}"><b>{e(L["n"])}</b></a><span class="note">{e(L["cc"])}</span>'
                    f'<span class="md-l"><a href="{L["t"]}">Таблиця</a><a href="{L["c"]}">Календар</a></span></div>{rows}</section>')
        if not out:
            nxt = next((m[1] for m in data['ms'] if m[1] > d), None)
            out = (f'<section class="card"><p>Цього дня матчів у наших лігах немає.' + (f' Найближчі матчі: <a href="#" data-md-go="{nxt}">{e(when(nxt))}</a>.' if nxt else '') + '</p></section>')
        return out

    strip = ''
    for i in range(-3, 8):
        d = shift(TODAY, i)
        lab = {-1: 'Вчора', 0: 'Сьогодні', 1: 'Завтра'}.get(i, f'{WEEKDAYS[date.fromisoformat(d).weekday()]} {d[8:10]}.{d[5:7]}')
        cnt = sum(1 for m in data['ms'] if m[1] == d)
        strip += f'<button type="button" class="md-d{" on" if i == 0 else ""}{"" if cnt else " empty"}" data-md="{d}">{lab}<small>{cnt or "—"}</small></button>'
    intro = ('Результати вчорашніх матчів і розклад на сьогодні та завтра: УПЛ, Англія, Іспанія, Італія, Німеччина і Франція. '
             'Рахунки оновлюються двічі на день після завершення матчів. Тисніть «Анонс», щоб побачити форму команд і очні зустрічі перед грою.')
    faq = [('Як часто оновлюються результати?', 'Двічі на день: бот бере фінальні рахунки з відкритих джерел і оновлює сторінку. Живих хвилин поки немає.'),
           ('Які ліги є на сторінці?', 'Прем’єр-ліга України, Англія, Іспанія, Італія, Німеччина і Франція. Інші ліги й єврокубки додамо згодом.'),
           ('За яким часом вказано початок матчів?', 'За київським часом.')]
    faq_html = ''.join(f'<details class="qa"><summary>{e(q)}</summary><p>{e(a)}</p></details>' for q, a in faq)
    schema = {'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in faq]}
    p = [head('Матчі сьогодні: футбол, результати і розклад УПЛ та топ-ліг Європи | WhatIfSpot',
              'Футбольні матчі сьогодні, вчора й завтра: результати і розклад УПЛ, АПЛ, Ла Ліги, Серії А, Бундесліги та Ліги 1. Таблиці, анонси й звіти.',
              '/matchi/', True, ld(schema)),
         crumbs(('Матчі', None)),
         f'<section class="hero-league"><h1 class="h" id="md-title">Матчі сьогодні</h1><div class="sub">{e(intro)}</div></section>',
         f'<nav class="md-strip" id="md-strip">{strip}</nav>',
         f'<div id="md-list" data-day="{TODAY}">{render(TODAY)}</div>',
         f'<section class="card"><h2 class="h">Питання й відповіді</h2>{faq_html}</section>',
         f'<script type="application/json" id="md-data">{json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")}</script>',
         foot()]
    return '\n'.join(p)


def players_index():
    by = defaultdict(list)
    for k, v in PLAYERS.items():
        if v.get('apps') or v.get('list') == 'А':
            by[v['club']].append((k, v))
    blocks = ''
    for t in sorted(by, key=lambda t: place(t, CUR)[0] if place(t, CUR) else 99):
        items = sorted(by[t], key=lambda kv: (POS_ORDER.index(kv[1]['pos']) if kv[1].get('pos') in POS_ORDER else 9, -(kv[1].get('min') or 0)))
        blocks += (f'<section class="card"><h2 class="h">{crest(t, 26)} <a href="/team/{t}/#sklad">{e(name(t))}</a></h2><div class="pairs" data-page="12">'
                   + ''.join(f'<a href="{p_url(k)}">{e(p_name(v))}<small>{e(v.get("pos", ""))} · {v.get("apps") or 0} {plural(v.get("apps") or 0, "матч", "матчі", "матчів")}'
                             + (f' · {v["g"]} ⚽' if v.get('g') else '') + '</small></a>' for k, v in items) + '</div></section>')
    n = sum(len(v) for v in by.values())
    p = [head(f'Гравці і бомбардири: топ-ліги Європи, Ліга чемпіонів, УПЛ {P_SEASON} | WhatIfSpot',
              f'Найкращі бомбардири Англії, Іспанії, Італії, Німеччини, Франції і Ліги чемпіонів. Усі {n} {plural(n, "гравець", "гравці", "гравців")} УПЛ {P_SEASON}: склади, матчі, хвилини, голи.', '/players/'),
         crumbs(('Гравці', None)),
         f'<section class="hero-league"><h1 class="h">Гравці і бомбардири</h1><div class="sub">Хто забиває найбільше в Англії, Іспанії, Італії, Німеччині, Франції та Лізі чемпіонів. Нижче всі {n} {plural(n, "гравець", "гравці", "гравців")} УПЛ {e(P_SEASON)} з офіційних даних ліги.</div><a class="pill" href="/players/molodi/">⭐ Молоді таланти УПЛ до 21 року →</a></section>',
         world_scorers_block(), f'<h2 class="h sec-h">Українська Прем’єр-ліга {e(P_SEASON)}</h2>', season_players_block(), alltime_scorers_block(), blocks, foot()]
    return '\n'.join(p)


def h2h_index():
    cur = sorted((k for k in H2H_PAIRS if k[0] in CURRENT and k[1] in CURRENT), key=lambda k: -len(H2H_PAIRS[k]))
    rest = sorted((k for k in H2H_PAIRS if k not in cur), key=lambda k: -len(H2H_PAIRS[k]))
    item = lambda k: (f'<a href="/h2h/{k[0]}-vs-{k[1]}/">{crest(k[0], 22)}{e(name(k[0]))} — {e(name(k[1]))}{crest(k[1], 22)}'
                      f'<small>{len(H2H_PAIRS[k])} {plural(len(H2H_PAIRS[k]), "матч", "матчі", "матчів")}</small></a>')
    p = [head('Протистояння українських клубів: історія зустрічей і статистика | WhatIfSpot',
              f'Історія зустрічей {len(H2H_PAIRS)} пар українських клубів: скільки матчів, хто кого частіше обігрував, найбільші перемоги і всі результати.', '/h2h/'),
         crumbs(('Протистояння', None)),
         f'<section class="hero-league"><h1 class="h">Протистояння</h1><div class="sub">Історія зустрічей {len(H2H_PAIRS)} пар українських клубів — від Динамо і Шахтаря до забутих дербі 90-х.</div></section>',
         f'<section class="card"><h2 class="h">Клуби УПЛ {e(CUR)} між собою</h2><div class="pairs">{"".join(item(k) for k in cur)}</div></section>',
         f'<section class="card"><h2 class="h">Історичні протистояння</h2><div class="pairs" data-page="30">{"".join(item(k) for k in rest)}</div></section>', foot()]
    return '\n'.join(p)


# ---------- players (data/players.json from upl.ua) ----------
_PJ = load('players.json', {})
PLAYERS = {k: v for k, v in _PJ.get('players', {}).items() if v.get('club')}
P_SEASON = _PJ.get('season', '')
POS_ORDER = ['Воротар', 'Захисник', 'Півзахисник', 'Нападник']
POS_PL = {'Воротар': 'Воротарі', 'Захисник': 'Захисники', 'Півзахисник': 'Півзахисники', 'Нападник': 'Нападники'}
POS_ACC = {'Воротар': 'воротар', 'Захисник': 'захисник', 'Півзахисник': 'півзахисник', 'Нападник': 'нападник'}
_TR = dict(zip('абвгґдеєжзиіїйклмнопрстуфхцчшщьюя', ['a', 'b', 'v', 'h', 'g', 'd', 'e', 'ie', 'zh', 'z', 'y', 'i', 'i', 'i', 'k', 'l', 'm', 'n', 'o', 'p', 'r', 's', 't', 'u', 'f', 'kh', 'ts', 'ch', 'sh', 'shch', '', 'iu', 'ia']))


def translit(t):
    return re.sub(r'-+', '-', re.sub(r'[^a-z0-9]+', '-', ''.join(_TR.get(c, c) for c in t.lower()))).strip('-')


def p_name(p):
    """Display name «Ім’я Прізвище»; upl.ua gives «Прізвище Ім’я По батькові» (foreigners: «Прізвище Ім’я»)."""
    parts = p['name'].split()
    if len(parts) < 2:
        return p['name']
    first = parts[1] if (p.get('nat') == 'Україна' and len(parts) >= 3) else ' '.join(parts[1:])
    return f'{first} {parts[0]}'


def p_slug(k, p):
    return f'{translit(p_name(p))}-{k}'


def p_url(k):
    return f'/player/{p_slug(k, PLAYERS[k])}/'


def p_age(p, on=None):
    try:
        d, m, y = map(int, p['born'].split('.'))
    except Exception:
        return None
    t = date.fromisoformat(on or TODAY)
    return t.year - y - ((t.month, t.day) < (m, d))


def short(t):
    """Short club name for tight tables: «Металіст 1925 / Харків» → «Металіст 1925», «Полісся Житомир» → «Полісся»."""
    n = name(t).split(' / ')[0]
    w = n.split()
    if w[0] in ('Лівий', 'Серп', 'Нива', 'Дніпро-1'):     # the first word alone is not the club's name
        return ' '.join(w[:2])
    return n if w[0] in ('ЛНЗ',) or len(w) == 1 or w[-1].isdigit() else w[0]


def p_link(k):
    return f'<a href="{p_url(k)}">{e(p_name(PLAYERS[k]))}</a>'


def clean_sheets(k):
    p = PLAYERS[k]
    n = 0
    for d, h, a, gh, ga, mins, *_ in p.get('games', []):
        if mins >= 60 and p['club'] in (h, a) and (ga if h == p['club'] else gh) == 0:
            n += 1
    return n


def squad_block(tid):
    mine = {k: v for k, v in PLAYERS.items() if v.get('club') == tid}
    if not mine:
        return ''
    main = {k: v for k, v in mine.items() if v.get('list') == 'А' or v.get('apps')}
    rest = {k: v for k, v in mine.items() if k not in main}
    rows = ''
    for pos in POS_ORDER + ['']:
        grp = sorted(((k, v) for k, v in main.items() if (v.get('pos') or '') == pos or (pos == '' and v.get('pos') not in POS_ORDER)),
                     key=lambda kv: (-(kv[1].get('min') or 0), p_name(kv[1])))
        if not grp:
            continue
        rows += f'<tr class="grp"><td colspan="9">{e(POS_PL.get(pos, "Інші"))}</td></tr>'
        for k, v in grp:
            rows += (f'<tr><td class="n note">{e(v.get("num") or "")}</td><td>{p_link(k)}</td><td class="n">{p_age(v) or ""}</td><td class="hide-s note">{e(v.get("nat", ""))}</td>'
                     f'<td class="n">{v.get("apps") or 0}</td><td class="n hide-s">{v.get("min") or 0}</td><td class="n b">{v.get("g") or 0}</td>'
                     f'<td class="n hide-s">{v.get("y") or 0}</td><td class="n hide-s">{v.get("r") or 0}</td></tr>')
    ages = [p_age(v) for v in main.values() if v.get('apps') and p_age(v)]
    foreign = [v for v in main.values() if v.get('nat') and v['nat'] != 'Україна']
    top_g = max(main.items(), key=lambda kv: (kv[1].get('g') or 0, -(kv[1].get('min') or 0)))
    top_m = max(main.items(), key=lambda kv: kv[1].get('min') or 0)
    played = [v for v in main.values() if v.get('apps')]
    txt = (f'У заявці «{name(tid)}» на сезон {P_SEASON} {len(mine)} {plural(len(mine), "гравець", "гравці", "гравців")}, '
           f'у чемпіонаті вже зіграли {len(played)}.' + (f' Середній вік тих, хто виходив на поле: {dec(sum(ages) / len(ages), 1)}.' if ages else '')
           + (f' Легіонерів в основній заявці — {len(foreign)}.' if foreign else ' Легіонерів в основній заявці немає.')
           + (f' Найкращий бомбардир — {p_name(top_g[1])} ({top_g[1]["g"]} {plural(top_g[1]["g"], "гол", "голи", "голів")}).' if top_g[1].get('g') else '')
           + (f' Найбільше часу на полі провів {p_name(top_m[1])}: {num(top_m[1]["min"])} {plural(top_m[1]["min"], "хвилина", "хвилини", "хвилин")}.' if top_m[1].get('min') else ''))
    more = ''
    if rest:
        more = ('<details class="mt8"><summary>Ще ' + f'{len(rest)} {plural(len(rest), "молодий гравець", "молоді гравці", "молодих гравців")} у заявці (список Б), які ще не грали' + '</summary><div class="pairs">'
                + ''.join(f'<a href="{p_url(k)}">{e(p_name(v))}<small>{e(v.get("pos", ""))}, {p_age(v) or ""}</small></a>' for k, v in sorted(rest.items(), key=lambda kv: p_name(kv[1]))) + '</div></details>')
    return (f'<section class="card" id="sklad"><h2 class="h">Склад {e(P_SEASON)}</h2><p class="story-p">{e(txt)}</p>'
            f'<div class="scroll"><table class="tbl squad"><thead><tr><th class="n">№</th><th>Гравець</th><th class="n">Вік</th><th class="hide-s">Країна</th><th class="n">Ігри</th><th class="n hide-s">Хв</th><th class="n">Голи</th><th class="n hide-s" title="Жовті картки">ЖК</th><th class="n hide-s" title="Червоні картки">ЧК</th></tr></thead><tbody>{rows}</tbody></table></div>'
            f'{more}<div class="note mt8">Заявка і статистика з офіційного сайту УПЛ, лише матчі чемпіонату.</div></section>')



# ---------- UPL table centre (same box as foreign leagues): official table + home/away, form, over/under, HT/FT from reports, scorers ----------
UK_FLAG = {}


def upl_ht():
    if not UK_FLAG:
        for _en, c in NTC.items():
            UK_FLAG[c[0]] = c[2]
    out = {}
    for (d, h, a) in REP:
        gl = rep_goals(d, h, a)
        if gl is None:
            continue
        x = sum(1 for g in gl if mint(g[0]) < 46 and g[1] == h)
        y = sum(1 for g in gl if mint(g[0]) < 46 and g[1] == a)
        out[(d, h, a)] = (x, y)
    return out


def upl_scorers_html(hl=()):
    rows = sorted(((k, v) for k, v in PLAYERS.items() if v.get('g')), key=lambda kv: (-kv[1]['g'], kv[1].get('min') or 0))[:25]
    if not rows:
        return ''
    upl_ht()
    out, rank, prev = [], 0, None
    for i, (k, v) in enumerate(rows, 1):
        if v['g'] != prev:
            rank, prev = i, v['g']
        fl = UK_FLAG.get(v.get('nat', ''))
        flag = f'<i class="fl f12 fl-{fl}"></i> ' if fl and fl in FLAG_CODES else ''
        out.append(f'<tr class="{"hl" if v.get("club") in hl else ""}"><td class="n pos">{rank}</td><td>{flag}{p_link(k)}</td><td>{crest(v["club"], 16)} {link(v["club"])}</td>'
                   f'<td class="n hide-s">{v.get("apps") or 0}</td><td class="n b">{v["g"]}</td></tr>')
    return ('<div class="scroll"><table class="tbl lgt"><thead><tr><th class="n">#</th><th>Гравець</th><th>Клуб</th><th class="n hide-s">Ігри</th><th class="n">Голи</th></tr></thead>'
            f'<tbody>{"".join(out)}</tbody></table></div><p class="note">Голи в чемпіонаті {e(P_SEASON)} взято з офіційного сайту УПЛ.</p>')


def upl_table_centre(hl=()):
    if CUR not in TABLES:
        return ''
    rows, official = TABLES[CUR]
    ms = [m for m in DATA['matches'] if m[5] == 'upl' and season_of(m[0], 'upl')[0] == CUR]
    nm = lambda t: f'{crest(t, 16)} {link(t)}'
    return table_centre(ms, nm, upl_ht(), upl_scorers_html(hl), hl=hl, main_html=table_html(CUR, rows, official, highlight=tuple(hl) if hl else None),
                        note='Загальна таблиця офіційна, з upl.ua; вдома і в гостях пораховано з результатів. Форма за останні 5 матчів, найсвіжіший праворуч.',
                        ht_src='Рахунки першого тайму пораховано з протоколів матчів upl.ua.', live='upl')


# ---------- match reports (data/reports.json from upl.ua): who scored and when ----------
def mint(x):
    """«90+2» → 92, «45+1» → 46 (for order and time buckets; stoppage time counts at the end of its half)."""
    b, _, ex = str(x).partition('+')
    try:
        return int(b) + (int(ex) / 100 if ex else 0)
    except ValueError:
        return 0


def rep_goals(d, h, a):
    """[(minute text, team that got the goal, scorer id or name, 'g'|'pen'|'og')] in time order; None without a report."""
    r = REP.get((d, h, a))
    if not r:
        return None
    out = []
    for ev in r['ev']:
        mn, sd, kind = ev[0], ev[1], ev[2]
        if kind not in ('g', 'pen', 'og'):
            continue
        side = h if sd == 'H' else a
        team = side if kind != 'og' else (a if side == h else h)
        out.append((mn, team, ev[3] if len(ev) > 3 else '', kind))
    out.sort(key=lambda g: mint(g[0]))
    if sum(1 for g in out if g[1] == h) != r['s'][0] or sum(1 for g in out if g[1] == a) != r['s'][1]:
        return None          # report and score disagree: better nothing than a wrong line
    return out


def person(pid):
    return PEOPLE.get(str(pid), str(pid))


def surname(pid):
    nm = person(pid)
    w = nm.split()
    if len(w) > 1 and w[0].endswith('.'):
        return w[-1]
    return w[0] if w else nm


def scorer_html(pid, full=False):
    k = str(pid)
    if k in PLAYERS:
        return f'<a href="{p_url(k)}">{e(person(pid) if full else surname(pid))}</a>'
    return e(person(pid) if full else surname(pid))


def goals_html(d, h, a):
    """«Динамо»: Михайленко 46', Піхальонок 79' · «Кудрівка»: Михавко 67' (автогол)"""
    gs = rep_goals(d, h, a)
    if not gs:
        return ''
    parts = []
    for t in (h, a):
        mine = [g for g in gs if g[1] == t]
        if mine:
            parts.append(f'<b>{e(name(t))}</b>: ' + ', '.join(
                f'{scorer_html(g[2])} {e(g[0])}’' + (' (пен.)' if g[3] == 'pen' else ' (автогол)' if g[3] == 'og' else '') for g in mine))
    return ' · '.join(parts)


def goals_text(d, h, a):
    gs = rep_goals(d, h, a)
    if not gs:
        return ''
    bits = []
    for mn, t, pid, kind in gs:
        who = person(pid)
        bits.append(f'{mn}’ — ' + (f'автогол: {who} («{name(h if t == a else a)}»)' if kind == 'og' else f'{who} («{name(t)}»)' + (', з пенальті' if kind == 'pen' else '')))
    return '; '.join(bits)


BUCKETS = [(0, 15, '1–15'), (15, 30, '16–30'), (30, 45, '31–45'), (45, 60, '46–60'), (60, 75, '61–75'), (75, 200, '76–90')]


def bucket(mn):
    m = int(mint(str(mn).split('+')[0]))      # stoppage time belongs to its half's last bucket
    for lo, hi, lab in BUCKETS:
        if m <= hi and (m > lo or lo == 0):
            return lab
    return '76–90'


def play_style(t, label=None):
    """How the club's season goes, from the match reports: who scores first, what follows, when the goals come."""
    ms = [m for m in season_ms(t, label) if rep_goals(m[0], m[1], m[2]) is not None]
    if len(ms) < 5:
        return None
    S = {'n': len(ms), 'first': [], 'behind': [], 'nil': 0, 'for': {}, 'ag': {}, 'h1': [0, 0], 'h2': [0, 0], 'late': [0, 0], 'pts_lost': 0, 'pts_won': 0}
    for m in ms:
        gs = rep_goals(m[0], m[1], m[2])
        gf, ga = gfga(m, t)
        res = 'W' if gf > ga else 'D' if gf == ga else 'L'
        if not gs:
            S['nil'] += 1
        elif gs[0][1] == t:
            S['first'].append(res)
            if res != 'W':
                S['pts_lost'] += 3 if res == 'L' else 2
        else:
            S['behind'].append(res)
            if res != 'L':
                S['pts_won'] += 3 if res == 'W' else 1
        for mn, team, pid, kind in gs:
            mine = team == t
            (S['for'] if mine else S['ag'])[bucket(mn)] = (S['for'] if mine else S['ag']).get(bucket(mn), 0) + 1
            half = 'h1' if int(mint(str(mn).split('+')[0])) <= 45 else 'h2'
            S[half][0 if mine else 1] += 1
            if mint(mn) > 75:
                S['late'][0 if mine else 1] += 1
    return S


def wdl_s(rs):
    return f'{rs.count("W")}–{rs.count("D")}–{rs.count("L")}'


def style_cards(t):
    S = play_style(t)
    if not S:
        return [], ''
    nm = name(t).split(' / ')[0]
    out = []
    n = S['n']
    f, b = S['first'], S['behind']
    if f:
        out.append((f'{len(f)} з {n}', f'матчів сезону «{nm}» забив першим. Після цього — {wdl_s(f)} (перемоги, нічиї, поразки).', 'good' if f.count('W') * 3 >= len(f) * 2 else 'neutral'))
    if b:
        saved = len(b) - b.count('L')
        out.append((wdl_s(b), f'коли «{nm}» пропускав першим ({len(b)} {plural(len(b), "матч", "матчі", "матчів")}): ' +
                    (f'відігрався або переміг у {saved}.' if saved else 'жодного разу не врятував очок.'), 'good' if saved * 2 >= len(b) else 'bad'))
    tf = sum(S['for'].values())
    if tf >= 4:
        top = max(S['for'].items(), key=lambda kv: kv[1])
        out.append((f'{top[1]} з {tf}', f'голів «{nm}» забив на {top[0]}-й хвилині, це найрезультативніший відрізок матчу.', 'neutral'))
    lf, la = S['late']
    if lf + la >= 4:
        out.append((f'{lf}:{la}', f'голи після 75-ї хвилини (забиті й пропущені). ' + ('Команда сильна наприкінці матчів.' if lf >= la + 2 else 'Останні 15 хвилин — слабке місце.' if la >= lf + 2 else 'Кінцівки рівні.'), 'good' if lf >= la + 2 else 'bad' if la >= lf + 2 else 'neutral'))
    h1, h2 = S['h1'], S['h2']
    if sum(h1) + sum(h2) >= 6:
        out.append((f'{h1[0]}:{h1[1]} · {h2[0]}:{h2[1]}', 'голи в першому і другому таймах (забиті й пропущені).', 'neutral'))
    # the headline: the winning scenario, said plainly
    lead = ''
    if len(f) >= 3 and f.count('W') * 2 > len(f):
        wr = f.count('W') / len(f)
        lead = (f'Найвиграшніший сценарій для «{nm}» цього сезону — забити першим: тоді {f.count("W")} {plural(f.count("W"), "перемога", "перемоги", "перемог")} з {len(f)}'
                + (f', а коли першим забивав суперник, лише {b.count("W")} з {len(b)}.' if b and b.count('W') / len(b) < wr - .2 else '.'))
    return out[:5], lead


def report_scorers(label=None, tid=None):
    """{scorer id: [goals, penalties, team]} for a UPL season (or all seasons with reports), own goals left out."""
    out = {}
    for (d, h, a), r in REP.items():
        if label and season_of(d, 'upl')[0] != label:
            continue
        gs = rep_goals(d, h, a)
        for mn, t, pid, kind in gs or []:
            if kind == 'og' or not isinstance(pid, int) or (tid and t != tid):
                continue
            x = out.setdefault(pid, [0, 0, t, set()])
            x[0] += 1
            x[1] += kind == 'pen'
            x[2] = t
            x[3].add(t)
    return out


def scorers_table(sc, limit=20, page=0):
    rows = sorted(sc.items(), key=lambda kv: (-kv[1][0], kv[1][1]))[:limit]
    if not rows:
        return ''
    body = ''.join(f'<tr><td class="n pos">{i}</td><td>{scorer_html(pid, True)}</td><td class="nowrap">{crest(v[2], 18)} <span class="note">{e(short(v[2]))}</span></td>'
                   f'<td class="n b">{v[0]}</td><td class="n note">{v[1] or ""}</td></tr>' for i, (pid, v) in enumerate(rows, 1))
    return (f'<div class="scroll"><table class="tbl"{f' data-page="{page}"' if page else ''}><thead><tr><th class="n">#</th><th>Гравець</th><th>Клуб</th><th class="n">Голи</th><th class="n">з пен.</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


_COMPLETE = None


def report_seasons():
    """UPL seasons where every played match has a usable report — newest backwards, without gaps."""
    global _COMPLETE
    if _COMPLETE is None:
        from collections import Counter
        allm = Counter(season_of(m[0], 'upl')[0] for m in DATA['matches'] if m[5] == 'upl')
        got = Counter(season_of(d, 'upl')[0] for (d, h, a) in REP if rep_goals(d, h, a) is not None)
        out = []
        for lab in sorted(allm, reverse=True):
            if got.get(lab, 0) < allm[lab] or not allm[lab]:
                break
            out.append(lab)
        _COMPLETE = sorted(out)
    return _COMPLETE


# ---------- charts: server-rendered SVG (no JS needed; <title> = hover, tap via search.js) ----------
C_GOOD, C_BAD, C_MID = '#C6F432', '#FF8A5C', '#5B6573'


def chart_first_goal(t, S, bare=False):
    """Two (three) stacked bars: matches where the club scored first / conceded first / 0:0, split into W–D–L."""
    nm = name(t).split(' / ')[0]
    rows = [('Забив першим', S['first']), ('Пропустив першим', S['behind'])]
    if S['nil']:
        rows.append(('Без голів', ['D'] * S['nil']))
    W, x0, bh, gap = 420, 0, 26, 16
    scale = (W - x0 - 30) / max(1, max(len(r) for _, r in rows))
    out, y = [], 8
    for lab, rs in rows:
        out.append(f'<text x="0" y="{y + 14}" class="cl">{e(lab)}</text>')
        y += 22
        x = x0
        segs = [(k, rs.count(k)) for k in 'WDL' if rs.count(k)]
        for i, (k, c) in enumerate(segs):
            w = c * scale - (2 if i < len(segs) - 1 else 0)
            col = {'W': C_GOOD, 'D': C_MID, 'L': C_BAD}[k]
            word = {'W': plural(c, 'перемога', 'перемоги', 'перемог'), 'D': plural(c, 'нічия', 'нічиї', 'нічиїх'), 'L': plural(c, 'поразка', 'поразки', 'поразок')}[k]
            out.append(f'<rect class="hit" x="{x:.1f}" y="{y}" width="{max(w, 2):.1f}" height="{bh}" rx="4" fill="{col}"><title>{e(lab)}: {c} {word}</title></rect>')
            if w >= 22:
                out.append(f'<text x="{x + w / 2:.1f}" y="{y + 18}" text-anchor="middle" class="cin">{c}</text>')
            x += c * scale
        out.append(f'<text x="{x + 8:.1f}" y="{y + 18}" class="cv">{len(rs)}</text>')
        y += bh + gap
    leg = ''.join(f'<span><i style="background:{c}"></i>{w}</span>' for c, w in ((C_GOOD, 'перемога'), (C_MID, 'нічия'), (C_BAD, 'поразка')))
    svg = (f'<svg class="chart" viewBox="0 0 {W} {y - gap + 8}" role="img" aria-label="Результати «{e(nm)}» залежно від першого гола">'
           + ''.join(out) + '</svg>')
    f, b = S['first'], S['behind']
    cap = (f'Коли «{nm}» забиває першим: {wdl_s(f)}. Коли першим забиває суперник: {wdl_s(b)}.' if f and b else '')
    if bare:
        return f'<div class="mini"><h4>Хто забив першим і чим закінчилось</h4>{svg}<div class="legend">{leg}</div></div>'
    return (f'<div class="card"><h3 class="h3">Хто забив першим і чим закінчилось</h3>{svg}<div class="legend">{leg}</div>'
            + (f'<p class="note">{e(cap)} Числа — кількість матчів.</p>' if cap else '') + '</div>')


def chart_goal_times(t, S, bare=False):
    """Mirrored columns per 15 minutes: goals scored above the line, conceded below; dashed line = half-time."""
    nm = name(t).split(' / ')[0]
    labs = [b[2] for b in BUCKETS]
    F = [S['for'].get(l, 0) for l in labs]
    A = [S['ag'].get(l, 0) for l in labs]
    top = max(F + A + [1])
    W, H, pad, lab_h = 440, 220, 18, 22
    mid = pad + (H - 2 * pad - lab_h) * (max(F + [1]) / (max(F + [1]) + max(A + [1])))
    up, down = mid - pad, H - lab_h - pad - mid
    unit = min(up / max(F + [1]), down / max(A + [1]))
    cw = (W - 20) / len(labs)
    bw = min(46, cw * .56)
    out = [f'<line x1="10" x2="{W - 10}" y1="{mid:.1f}" y2="{mid:.1f}" class="axis"/>']
    hx = 10 + cw * 3
    out.append(f'<line x1="{hx:.1f}" x2="{hx:.1f}" y1="{pad - 6}" y2="{H - lab_h - 4}" class="half"/>'
               f'<text x="{hx + 5:.1f}" y="{pad + 4}" class="cs">перерва</text>')
    for i, l in enumerate(labs):
        cx = 10 + cw * i + cw / 2
        f, a = F[i], A[i]
        if f:
            h = f * unit
            out.append(f'<rect class="hit" x="{cx - bw / 2:.1f}" y="{mid - h - 1:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="4" fill="{C_GOOD}"><title>{l} хв: забито {f}</title></rect>'
                       f'<text x="{cx:.1f}" y="{mid - h - 6:.1f}" text-anchor="middle" class="cv">{f}</text>')
        if a:
            h = a * unit
            out.append(f'<rect class="hit" x="{cx - bw / 2:.1f}" y="{mid + 1:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="4" fill="{C_BAD}"><title>{l} хв: пропущено {a}</title></rect>'
                       f'<text x="{cx:.1f}" y="{mid + h + 15:.1f}" text-anchor="middle" class="cv">{a}</text>')
        out.append(f'<text x="{cx:.1f}" y="{H - 4}" text-anchor="middle" class="cs">{l}′</text>')
    leg = f'<span><i style="background:{C_GOOD}"></i>забиті</span><span><i style="background:{C_BAD}"></i>пропущені</span>'
    h1, h2 = S['h1'], S['h2']
    best = max(range(len(labs)), key=lambda i: F[i])
    cap = (f'Перший тайм {h1[0]}:{h1[1]}, другий {h2[0]}:{h2[1]}. Найбільше голів «{nm}» забиває на {labs[best]}-й хвилині ({F[best]} з {sum(F)}).'
           if sum(F) else '')
    lf, la = S['late']
    if lf + la >= 4:
        cap += ' ' + ('Після 75-ї хвилини команда сильніша за суперників' if lf >= la + 2 else 'Останні 15 хвилин стають слабким місцем' if la >= lf + 2 else 'Кінцівки рівні') + f' ({lf}:{la}).'
    svg = f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" aria-label="Голи «{e(nm)}» за хвилинами матчу">' + ''.join(out) + '</svg>'
    if bare:
        return f'<div class="mini"><h4>Коли забиває й пропускає (хвилини)</h4>{svg}<div class="legend">{leg}</div><p class="note">{e(cap)}</p></div>'
    return f'<div class="card"><h3 class="h3">Коли забиває й пропускає</h3>{svg}<div class="legend">{leg}</div><p class="note">{e(cap)}</p></div>'


def dots_html(ms, t, fn):
    """One dot per match, oldest → newest: filled when the scenario came true."""
    out = []
    for m in ms:
        hit = fn(*gfga(m, t))
        out.append(f'<i class="{"on" if hit else "off"}" title="{e(day(m[0]))}: {e(name(m[1]))} {m[3]}:{m[4]} {e(name(m[2]))}"></i>')
    return f'<div class="dots" aria-hidden="true">{"".join(out)}</div>'


# ---------- useful analytics: the club against the rest of the league ----------
# key: (better is 'hi' or 'lo', text for a strength, text for a weakness, unit formatter)
METRICS = {
    'gf': ('hi', 'Атака: {v} гола за матч', 'Атака: лише {v} гола за матч', lambda v: dec(v, 1)),
    'ga': ('lo', 'Оборона: {v} пропущеного за матч', 'Оборона: {v} пропущеного за матч', lambda v: dec(v, 1)),
    'home': ('hi', 'Удома: {v} очка за матч', 'Удома: лише {v} очка за матч', lambda v: dec(v, 1)),
    'away': ('hi', 'На виїзді: {v} очка за матч', 'На виїзді: лише {v} очка за матч', lambda v: dec(v, 1)),
    'cs': ('hi', '«Сухі» матчі: {v}', '«Сухі» матчі: лише {v}', lambda v: str(int(v))),
    'first': ('hi', 'Забиває першим у {v} матчах', 'Забиває першим лише в {v} матчах', lambda v: str(int(v))),
    'comeback': ('hi', 'Після пропущеного першим гола набирає {v} очка за матч', 'Після пропущеного першим гола — {v} очка за матч', lambda v: dec(v, 1)),
    'drop': ('lo', 'Втратив лише {v} очок після того, як забив першим', 'Втратив {v} очок після того, як забив першим', lambda v: str(int(v))),
    'ga15': ('lo', 'Пропустив лише {v} у перші 15 хвилин', 'Пропустив {v} у перші 15 хвилин', lambda v: str(int(v))),
    'gf_late': ('hi', 'Забив {v} після 75-ї хвилини', 'Забив лише {v} після 75-ї хвилини', lambda v: str(int(v))),
    'ga_late': ('lo', 'Пропустив лише {v} після 75-ї хвилини', 'Пропустив {v} після 75-ї хвилини', lambda v: str(int(v))),
    'top': ('hi', 'Проти першої вісімки: {v} очка за матч', 'Проти першої вісімки: {v} очка за матч', lambda v: dec(v, 1)),
    'bottom': ('hi', 'Проти другої вісімки: {v} очка за матч', 'Проти другої вісімки: лише {v} очка за матч', lambda v: dec(v, 1)),
}
_LM = None


def league_metrics():
    """{team: {metric: value}} for every current club, plus ranks {team: {metric: 1..16}} (1 = best)."""
    global _LM
    if _LM is not None:
        return _LM
    vals = {}
    pos = {r[0]: i for i, r in enumerate(TABLES[CUR][0], 1)} if CUR in TABLES else {}
    pts = lambda gf, ga: 3 if gf > ga else 1 if gf == ga else 0
    for t in CURRENT:
        ms = season_ms(t)
        if len(ms) < 5:
            continue
        v = {}
        sides = [gfga(m, t) for m in ms]
        v['gf'] = sum(x for x, _ in sides) / len(ms)
        v['ga'] = sum(y for _, y in sides) / len(ms)
        hm = [m for m in ms if m[1] == t]
        am = [m for m in ms if m[2] == t]
        if hm:
            v['home'] = sum(pts(m[3], m[4]) for m in hm) / len(hm)
        if am:
            v['away'] = sum(pts(m[4], m[3]) for m in am) / len(am)
        v['cs'] = sum(1 for _, y in sides if y == 0)
        for key, half in (('top', lambda o: pos.get(o, 99) <= 8), ('bottom', lambda o: pos.get(o, 0) > 8)):
            mm = [m for m in ms if half(m[2] if m[1] == t else m[1])]
            if len(mm) >= 3:
                v[key] = sum(pts(*gfga(m, t)) for m in mm) / len(mm)
        S = play_style(t)
        if S:
            v['first'] = len(S['first'])
            if len(S['behind']) >= 3:
                v['comeback'] = sum({'W': 3, 'D': 1, 'L': 0}[r] for r in S['behind']) / len(S['behind'])
            if len(S['first']) >= 4:
                v['drop'] = S['pts_lost']
            v['ga15'] = S['ag'].get('1–15', 0)
            v['gf_late'], v['ga_late'] = S['late']
            v['gf15'] = S['for'].get('1–15', 0)
        vals[t] = v
    ranks = {t: {} for t in vals}
    for k, (better, *_r) in list(METRICS.items()) + [('gf15', ('hi',))]:
        have = [t for t in vals if k in vals[t]]
        order = sorted(have, key=lambda t: -vals[t][k] if better == 'hi' else vals[t][k])
        for t in have:
            # equal values share the better place
            ranks[t][k] = 1 + sum(1 for x in order if (vals[x][k] > vals[t][k] if better == 'hi' else vals[x][k] < vals[t][k]))
    _LM = (vals, ranks, len(vals))
    return _LM


def rank_word(r, n, good):
    if good:
        return 'найкраще в лізі' if r == 1 else f'{r}-е місце в лізі'
    w = n - r + 1
    return 'найгірше в лізі' if w == 1 else f'{w}-й з кінця показник у лізі'


def strengths(t, k=3):
    vals, ranks, n = league_metrics()
    if t not in vals:
        return [], []
    good, bad = [], []
    for key, (better, st, wk, fmt) in METRICS.items():
        if key not in ranks[t]:
            continue
        r = ranks[t][key]
        v = vals[t][key]
        if r <= 3:
            line = st.format(v=fmt(v))
            if key == 'drop' and not v:
                line = f'Жодного втраченого очка, коли забивав першим ({vals[t]["first"]} {plural(int(vals[t]["first"]), "матч", "матчі", "матчів")})'
            if key in ('ga15', 'ga_late') and not v:
                line = 'Не пропустив жодного гола ' + ('у перші 15 хвилин' if key == 'ga15' else 'після 75-ї хвилини')
            good.append((r, line + f', це {rank_word(r, n, True)}.'))
        elif r >= n - 2:
            bad.append((n - r, wk.format(v=fmt(v)) + f', це {rank_word(r, n, False)}.'))
    good.sort()
    bad.sort()
    return [x[1] for x in good[:k]], [x[1] for x in bad[:k]]


def strengths_block(t):
    g, b = strengths(t)
    if not g and not b:
        return ''
    nm = name(t).split(' / ')[0]
    li = lambda xs, cls: ''.join(f'<li class="{cls}">{e(x)}</li>' for x in xs)
    return (f'<section><h2 class="h">Сильні сторони і слабкі місця</h2><div class="two">'
            + (f'<div class="card"><h3 class="h3">У чому «{e(nm)}» серед найкращих</h3><ul class="sw">{li(g, "plus")}</ul></div>' if g else '')
            + (f'<div class="card"><h3 class="h3">Де «{e(nm)}» втрачає</h3><ul class="sw">{li(b, "minus")}</ul></div>' if b else '')
            + '</div><p class="note mt8">Порівняння з усіма клубами УПЛ цього сезону.</p></section>')


def matchup_lines(t, o, home):
    """What to watch in the next game: where one side's strength meets the other's weakness."""
    vals, ranks, n = league_metrics()
    if t not in vals or o not in vals:
        return []
    T_, O = name(t).split(' / ')[0], name(o).split(' / ')[0]
    rt, ro, vt, vo = ranks[t], ranks[o], vals[t], vals[o]
    out = []

    def top(r):
        return r <= 4

    def low(r):
        return r >= n - 3
    pairs = [
        ('gf', 'ga', lambda a, b, x, y: f'Атака «{a}» ({dec(x["gf"], 1)} гола за матч, {rank_word(ranks[a_id]["gf"], n, True)}) проти оборони «{b}», яка пропускає {dec(y["ga"], 1)} за матч.'),
        ('gf_late', 'ga_late', lambda a, b, x, y: f'Кінцівка: «{a}» забив {x["gf_late"]} після 75-ї хвилини, а «{b}» саме тоді пропустив {y["ga_late"]}.'),
        ('gf15', 'ga15', lambda a, b, x, y: f'Старт матчу: «{b}» пропустив {y["ga15"]} у перші 15 хвилин, а «{a}» забиває на старті частіше за більшість ({x["gf15"]}).'),
    ]
    for side in ((t, o), (o, t)):
        a_id, b_id = side
        for ka, kb, txt in pairs:
            if ka in ranks[a_id] and kb in ranks[b_id] and top(ranks[a_id][ka]) and low(ranks[b_id][kb]):
                out.append((ranks[a_id][ka] + (n - ranks[b_id][kb]), txt(name(a_id).split(' / ')[0], name(b_id).split(' / ')[0], vals[a_id], vals[b_id])))
    h, a = (t, o) if home else (o, t)
    if 'home' in vals[h] and 'away' in vals[a]:
        hv, av = vals[h]['home'], vals[a]['away']
        if abs(hv - av) >= .6:
            out.append((5, f'«{name(h).split(" / ")[0]}» удома набирає {dec(hv, 1)} очка за матч, «{name(a).split(" / ")[0]}» на виїзді {dec(av, 1)}.'))
    if 'comeback' in vals[t] and 'first' in vals[o] and low(rt.get('comeback', 0)) and top(ro.get('first', 99)):
        out.append((3, f'«{O}» часто забиває першим ({vo["first"]} матчів), а «{T_}» після пропущеного першим гола набирає лише {dec(vt["comeback"], 1)} очка за матч.'))
    out.sort()
    return [x[1] for x in out[:3]]


def table_state(t):
    """Big numbers for where the club stands: place, points, pace, gaps above and below."""
    if CUR not in TABLES:
        return ''
    rows = TABLES[CUR][0]
    i = next((k for k, r in enumerate(rows) if r[0] == t), None)
    if i is None:
        return ''
    r = rows[i]
    P, Pts = r[1], r[7]
    games = (len(rows) - 1) * 2
    pace = round(Pts / P * games) if P else 0
    chips = [(f'{i + 1}-е', 'місце в таблиці'), (str(Pts), f'{plural(Pts, "очко", "очки", "очок")} за {P} {plural(P, "матч", "матчі", "матчів")}'),
             (f'≈{pace}', f'{plural(pace, "очко", "очки", "очок")} у фіналі сезону при такому темпі')]
    if i > 0:
        d = rows[i - 1][7] - Pts
        chips.append((str(d) if d else '=', f'{plural(d, "очко", "очки", "очок")} до {i}-го місця' if d else f'стільки ж очок, як у {i}-го місця'))
    if i < len(rows) - 1:
        d = Pts - rows[i + 1][7]
        chips.append((f'+{d}' if d else '=', f'відрив від {i + 2}-го місця' if d else f'стільки ж очок, як у {i + 2}-го місця'))
    return '<div class="chips">' + ''.join(f'<div><b>{e(a)}</b><span>{e(b)}</span></div>' for a, b in chips) + '</div>'


def strengths_card(t):
    g, b = strengths(t)
    if not g and not b:
        return ''
    li = lambda xs, cls: ''.join(f'<li class="{cls}">{e(x)}</li>' for x in xs)
    return ('<div class="card sm"><div class="k-acc">Сильні сторони і слабкі місця</div><ul class="sw">' + li(g, 'plus') + li(b, 'minus')
            + '</ul><p class="note">Порівняння з усіма клубами УПЛ цього сезону.</p></div>')


def patterns_card(t):
    pc = pattern_cards(t)
    if not pc:
        return ''
    rows = ''.join(f'<div class="prow"><b class="{it[2]}">{e(it[0])}</b><div><p>{e(it[1])}</p>{it[3]}</div></div>' for it in pc)
    return ('<div class="card sm"><div class="k-acc">Що повторюється найчастіше</div>' + rows
            + '<p class="note">Кожна точка позначає один матч, найсвіжіший праворуч. Зелена точка означає, що сценарій справдився. Підсумок минулих ігор, не прогноз.</p></div>')


def style_card(t, S):
    _sc, lead = style_cards(t)
    nm = name(t).split(' / ')[0]
    return (f'<div class="card sm"><div class="k-acc">Як «{e(nm)}» виграє</div>' + (f'<p class="lead-s">{e(lead)}</p>' if lead else '')
            + chart_first_goal(t, S, True) + chart_goal_times(t, S, True)
            + f'<p class="note">За протоколами {S["n"]} {plural(S["n"], "матчу", "матчів", "матчів")} УПЛ цього сезону. Натисніть на стовпчик, щоб побачити число.</p></div>')


def state_card(t):
    ts = table_state(t)
    return f'<div class="card sm"><div class="k-acc">Де команда зараз</div>{ts.replace("class=\"chips\"", "class=\"chips sm\"")}</div>' if ts else ''


# ---------- match pages (AiScore-like): /match/<home>-vs-<away>-<date>/ ----------
MATCH_SET = set()


def match_list():
    """Every UPL match of the current season (played and upcoming) + every match with a report."""
    out = {}
    for m in DATA['matches']:
        if m[5] != 'upl':
            continue
        if season_of(m[0], 'upl')[0] == CUR or (m[0], m[1], m[2]) in REP:
            out[(m[0], m[1], m[2])] = m
    for d, tm, h, a, rnd, _c in FIXTURES:
        out.setdefault((d, h, a), None)
    return out


def match_url(d, h, a):
    return f'/match/{h}-vs-{a}-{d}/' if (d, h, a) in MATCH_SET else None


EV_ICON = {'g': '⚽', 'pen': '⚽', 'og': '⚽', 'pm': '✕', 'y': '🟨', 'yr': '🟨🟥', 'r': '🟥', 's': '⇄'}


def _who(x):
    return scorer_html(x) if isinstance(x, int) else e(str(x))


def timeline_html(r, h, a):
    rows, gh, ga = [], 0, 0
    evs = sorted(r['ev'], key=lambda ev: mint(ev[0]))
    half_done = False
    for ev in evs:
        mn, sd, kind = ev[0], ev[1], ev[2]
        if kind == 'og':            # an own goal is shown on the side of the team that got the goal
            sd = 'A' if sd == 'H' else 'H'
        if not half_done and int(mint(str(mn).split('+')[0])) > 45:
            rows.append(f'<div class="tl-half">Перерва · {gh}:{ga}</div>')
            half_done = True
        if kind in ('g', 'pen', 'og'):
            if sd == 'H':
                gh += 1
            else:
                ga += 1
        if kind == 's':
            txt = f'<span class="in">↑ {_who(ev[4]) if len(ev) > 4 else ""}</span><span class="out">↓ {_who(ev[3])}</span>'
        else:
            extra = {'pen': ' <small>пен.</small>', 'og': ' <small>автогол</small>', 'pm': ' <small>не забив пенальті</small>', 'yr': ' <small>друга жовта</small>'}.get(kind, '')
            sc = f' <b class="tl-sc">{gh}:{ga}</b>' if kind in ('g', 'pen', 'og') else ''
            txt = f'{_who(ev[3]) if len(ev) > 3 else ""}{extra}{sc}'
        ico = f'<span class="tl-i k-{kind}">{EV_ICON[kind]}</span>'
        body = f'{ico}<span class="tl-t">{txt}</span>'
        rows.append(f'<div class="tl-row {"H" if sd == "H" else "A"}{" goal" if kind in ("g", "pen", "og") else ""}">'
                    f'<div class="tl-side">{body if sd == "H" else ""}</div><div class="tl-min">{e(mn)}’</div><div class="tl-side">{body if sd == "A" else ""}</div></div>')
    if not half_done:
        rows.append(f'<div class="tl-half">Перерва · {gh}:{ga}</div>')
    rows.append(f'<div class="tl-half">Кінець матчу · {r["s"][0]}:{r["s"][1]}</div>')
    return f'<div class="tl"><div class="tl-head"><span>{crest(h, 20)} {e(short(h))}</span><span>{e(short(a))} {crest(a, 20)}</span></div>{"".join(rows)}</div>'


def lineup_html(r, side, team):
    goals, cards, subin, subout = {}, {}, {}, {}
    for ev in r['ev']:
        mn, sd, kind = ev[0], ev[1], ev[2]
        if kind in ('g', 'pen') and sd == side and len(ev) > 3:
            goals.setdefault(ev[3], []).append(mn)
        if kind in ('y', 'yr', 'r') and sd == side and len(ev) > 3:
            cards[ev[3]] = EV_ICON[kind]
        if kind == 's' and sd == side:
            subout[ev[3]] = mn
            if len(ev) > 4:
                subin[ev[4]] = mn

    def row(pid):
        marks = ''.join(f'<span class="lu-g">⚽ {e(m)}’</span>' for m in goals.get(pid, [])) + (f'<span>{cards[pid]}</span>' if pid in cards else '')
        sub = f'<span class="lu-o">↓ {e(subout[pid])}’</span>' if pid in subout else (f'<span class="lu-in">↑ {e(subin[pid])}’</span>' if pid in subin else '')
        return f'<li>{_who(pid)}{marks}{sub}</li>'
    xi = ''.join(row(p) for p in r['xi'].get(side, []))
    used = [p for p in r['bench'].get(side, []) if p in subin]
    rest = [p for p in r['bench'].get(side, []) if p not in subin]
    return (f'<div class="card sm lu"><div class="lu-h">{crest(team, 26)}<b>{e(name(team))}</b></div><div class="k-acc">Стартовий склад</div><ul>{xi}</ul>'
            + (f'<div class="k-acc">Вийшли на заміну</div><ul>{"".join(row(p) for p in used)}</ul>' if used else '')
            + (f'<div class="k-acc">У запасі</div><ul class="lu-rest">{"".join(f"<li>{_who(p)}</li>" for p in rest)}</ul>' if rest else '') + '</div>')


def stat_bar(label, x, y, fmt=str, lower_better=False):
    tot = (x + y) or 1
    bx, by = (x > y, y > x) if not lower_better else (x < y, y < x)
    return (f'<div class="sb"><div class="sb-v"><b class="{"w" if bx else ""}">{fmt(x)}</b><span>{e(label)}</span><b class="{"w" if by else ""}">{fmt(y)}</b></div>'
            f'<div class="sb-bar"><i style="width:{x / tot * 100:.0f}%" class="{"w" if bx else ""}"></i><i style="width:{y / tot * 100:.0f}%" class="{"w" if by else ""}"></i></div></div>')


def match_page(key, m):
    d, h, a = key
    lab = season_of(d, 'upl')[0]
    rnd = ROUNDS.get(f'{d}|{h}|{a}') or next((f[4] for f in FIXTURES if (f[0], f[2], f[3]) == key), None)
    tm = next((f[1] for f in FIXTURES if (f[0], f[2], f[3]) == key), '')
    r = REP.get(key)
    played = m is not None
    gs = rep_goals(d, h, a) if played else None
    nh, na = name(h), name(a)
    # --- hero
    score = (f'<div class="mx-score">{m[3]}<i>:</i>{m[4]}</div><div class="mx-st">Кінець матчу</div>' if played
             else f'<div class="mx-live" data-live="{d}|{h}|{a}|{tm}"><div class="mx-score vs">{e(tm) if tm else "—"}</div><div class="mx-st">{e(when(d))}</div></div>')
    scorers = ''
    if gs:
        sh = '<br>'.join(f'{scorer_html(g[2])} {e(g[0])}’' + (' (пен.)' if g[3] == 'pen' else ' (авт.)' if g[3] == 'og' else '') for g in gs if g[1] == h)
        sa = '<br>'.join(f'{scorer_html(g[2])} {e(g[0])}’' + (' (пен.)' if g[3] == 'pen' else ' (авт.)' if g[3] == 'og' else '') for g in gs if g[1] == a)
        scorers = f'<div class="mx-gl"><div>{sh}</div><div class="c">⚽</div><div>{sa}</div></div>'
    meta = f'{cflag(NT, 12)} <a href="/league/upl/{slug_season(lab)}/">Прем’єр-ліга {e(lab)}</a>' + (f' · {rnd}-й тур' if rnd else '') + f' · {e(when(d, tm))}'
    hero = (f'<div class="mx-meta">{meta}</div><div class="mx-sc"><a class="mx-t" href="/team/{h}/">{crest(h, 64)}<b>{e(nh)}</b></a>'
            f'<div class="mx-c">{score}</div><a class="mx-t" href="/team/{a}/">{crest(a, 64)}<b>{e(na)}</b></a></div>{scorers}')
    # --- overview
    ov = []
    if r:
        ov.append(f'<div class="card sm"><div class="k-acc">Хід матчу</div>{timeline_html(r, h, a)}</div>')
    nv = next((x for x in ARTICLES if x['slug'] == f'novyna-{h}-{a}-{d}'), None)
    pv = next((x for x in ARTICLES if x['slug'] == f'prevyu-{h}-{a}-{d}'), None)
    side = []
    if nv:
        side.append(f'<div class="card sm"><div class="k-acc">Наша новина</div><a class="story-l" href="/blog/{nv["slug"]}/"><b>{e(nv["title"])}</b></a><p class="note">{e(nv["lead"][:220])}</p></div>')
    if not played:
        mu = matchup_lines(h, a, True)
        ins = fixture_insight(h, a)
        fp = fixture_pattern(h, a)
        side.append('<div class="card sm"><div class="k-acc">На що звернути увагу</div>' + (f'<p>{e(ins)}</p>' if ins else '')
                    + ('<ul class="sw">' + ''.join(f'<li>{e(x)}</li>' for x in mu) + '</ul>' if mu else '')
                    + (f'<p class="note">{e(fp)}</p>' if fp else '') + '</div>')
    if pv:
        side.append(f'<div class="card sm"><div class="k-acc">Прев’ю</div><a class="story-l" href="/blog/{pv["slug"]}/"><b>{e(pv["title"])}</b></a></div>')
    cut = shift(d, -1)
    fh, fa = form_of(h, lab, before=cut), form_of(a, lab, before=cut)
    if fh or fa:
        side.append(f'<div class="card sm"><div class="k-acc">Форма перед матчем</div><div class="pv-form"><div>{link(h, True)} {form_html(fh)}</div><div>{link(a, True)} {form_html(fa)}</div></div></div>')
    if r and played:
        cnt_ = lambda sd, ks: sum(1 for ev in r['ev'] if ev[1] == sd and ev[2] in ks)
        side.append('<div class="card sm"><div class="k-acc">Цифри матчу</div>' + stat_bar('Голи', m[3], m[4])
                    + stat_bar('Жовті картки', cnt_('H', ('y', 'yr')), cnt_('A', ('y', 'yr')), lower_better=True)
                    + stat_bar('Заміни', cnt_('H', ('s',)), cnt_('A', ('s',))) + '<a href="#tab-statystyka" data-tab-link="statystyka">Уся статистика →</a></div>')
    if not r and played:
        ov.append('<div class="card sm"><p class="note">Протокол цього матчу ще не завантажено — голи й склади з’являться після наступного оновлення даних.</p></div>')
    overview = f'<div class="two ov-grid"><div class="col">{"".join(ov) or "".join(side[:1])}</div><div class="col">{"".join(side if ov else side[1:])}</div></div>'
    # --- line-ups
    lineups = f'<div class="two">{lineup_html(r, "H", h)}{lineup_html(r, "A", a)}</div>' if r and (r['xi'].get('H') or r['xi'].get('A')) else ''
    # --- stats: match numbers + the season before kick-off
    stats = ''
    tb = table_through(lab, cut)
    row = {x[0]: (i, x) for i, x in enumerate(tb, 1)}
    bars = []
    if r:
        cnt = lambda sd, ks: sum(1 for ev in r['ev'] if ev[1] == sd and ev[2] in ks)
        bars += [stat_bar('Голи', m[3], m[4]), stat_bar('Жовті картки', cnt('H', ('y', 'yr')), cnt('A', ('y', 'yr')), lower_better=True),
                 stat_bar('Червоні картки', cnt('H', ('r', 'yr')), cnt('A', ('r', 'yr')), lower_better=True), stat_bar('Заміни', cnt('H', ('s',)), cnt('A', ('s',)))]
    pre = []
    if h in row and a in row:
        (ph, rh), (pa, ra) = row[h], row[a]
        pre = [stat_bar('Місце в таблиці', ph, pa, lambda v: f'{v}-е', lower_better=True), stat_bar('Очки', rh[7], ra[7]),
               stat_bar('Забито за матч', rh[5] / max(rh[1], 1), ra[5] / max(ra[1], 1), lambda v: dec(v, 1)),
               stat_bar('Пропущено за матч', rh[6] / max(rh[1], 1), ra[6] / max(ra[1], 1), lambda v: dec(v, 1), lower_better=True)]
    if bars or pre:
        stats = ('<div class="two">' + (f'<div class="card sm"><div class="k-acc">Цифри матчу</div>{"".join(bars)}</div>' if bars else '')
                 + (f'<div class="card sm"><div class="k-acc">Сезон перед матчем</div>{"".join(pre)}<p class="note">Таблиця на день до матчу.</p></div>' if pre else '') + '</div>')
    # --- table and meetings
    tnow = table_through(lab, d if played else TODAY)
    table = (f'<div class="card sm"><div class="k-acc">Таблиця {"після матчу" if played else "зараз"}</div>{table_html(lab, tnow, False, compact=True, highlight=(h, a))}</div>' if tnow else '')
    meet = [x for x in DATA['matches'] if {x[1], x[2]} == {h, a} and x[0] < d]
    w, dr, l = rec(meet, h)
    hh = (f'<div class="card sm"><div class="k-acc">Очні зустрічі до цього матчу</div><div class="tri"><div><b class="w">{w}</b><span>перемог «{e(short(h))}»</span></div>'
          f'<div><b>{dr}</b><span>нічиїх</span></div><div><b class="l">{l}</b><span>перемог «{e(short(a))}»</span></div></div>'
          f'<div class="scroll"><table class="tbl res"><tbody>{"".join(res_row(x) for x in reversed(meet[-10:]))}</tbody></table></div>'
          + (f'<a href="{h2h_url(h, a)}">Уся історія протистояння →</a>' if h2h_url(h, a) else '') + '</div>') if meet else '<div class="card sm"><p>Це перша офіційна зустріч команд.</p></div>'
    tabs = [('ohliad', 'Огляд', overview), ('sklady', 'Склади', lineups), ('statystyka', 'Статистика', stats), ('tablytsia', 'Таблиця', table), ('ochni', 'Очні', hh)]
    # --- head
    if played:
        title = f'{nh} — {na} {m[3]}:{m[4]}, {day(d)}: голи, склади, статистика | WhatIfSpot'
        gl = goals_text(d, h, a)
        desc = f'{nh} — {na} {m[3]}:{m[4]} ({day(d)}, УПЛ {lab}' + (f', {rnd}-й тур' if rnd else '') + ').' + (f' Голи: {gl}.' if gl else '') + ' Склади, картки, заміни і таблиця.'
    else:
        title = f'{nh} — {na}, {day(d)}: прев’ю, форма, очні зустрічі | WhatIfSpot'
        desc = f'{nh} — {na}: {when(d, tm)}, УПЛ {lab}' + (f', {rnd}-й тур' if rnd else '') + '. Форма команд, таблиця, очні зустрічі і на що звернути увагу.'
    u = match_url(d, h, a)
    schema = {'@context': 'https://schema.org', '@type': 'SportsEvent', 'name': f'{nh} — {na}', 'startDate': d + (f'T{tm}:00+02:00' if tm else ''),
              'sport': 'Football', 'homeTeam': {'@type': 'SportsTeam', 'name': nh}, 'awayTeam': {'@type': 'SportsTeam', 'name': na},
              'location': {'@type': 'Place', 'name': T.get(h, {}).get('city', 'Україна')}, 'url': SITE + u}
    p = [head(title, desc[:300], u, index=False), crumbs((f'УПЛ {lab}', f'/league/upl/{slug_season(lab)}/'), (f'{short(h)} — {short(a)}', None)),
         tabbed(hero, tabs), ld(schema), foot()]
    return u, bool(r), '\n'.join(p)


# ---------- season analytics (compact, beside the table) ----------
def season_teams(label):
    return [r[0] for r in TABLES[label][0]] if label in TABLES else []


def season_goal_buckets(label):
    """{bucket: goals} for every reported match of the season; None when reports don't cover the season."""
    ms = [m for m in DATA['matches'] if m[5] == 'upl' and season_of(m[0], 'upl')[0] == label]
    got = [rep_goals(m[0], m[1], m[2]) for m in ms]
    if not ms or label not in report_seasons():
        return None, 0
    out = {}
    for gs in got:
        for mn, *_ in gs or []:
            out[bucket(mn)] = out.get(bucket(mn), 0) + 1
    return out, sum(1 for g in got if g is not None)


def chart_league_minutes(label):
    B, n = season_goal_buckets(label)
    if not B:
        return ''
    labs = [b[2] for b in BUCKETS]
    V = [B.get(l, 0) for l in labs]
    tot = sum(V)
    W, H, pad, lab_h = 440, 170, 22, 20
    top = max(V + [1])
    cw = (W - 20) / len(labs)
    bw = min(46, cw * .6)
    out = [f'<line x1="10" x2="{W - 10}" y1="{H - lab_h}" y2="{H - lab_h}" class="axis"/>']
    hx = 10 + cw * 3
    out.append(f'<line x1="{hx:.1f}" x2="{hx:.1f}" y1="{pad - 8}" y2="{H - lab_h}" class="half"/><text x="{hx + 5:.1f}" y="{pad}" class="cs">перерва</text>')
    best = max(range(len(V)), key=lambda i: V[i])
    for i, l in enumerate(labs):
        cx = 10 + cw * i + cw / 2
        h = (H - lab_h - pad - 6) * V[i] / top
        out.append(f'<rect class="hit" x="{cx - bw / 2:.1f}" y="{H - lab_h - h - 1:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="4" fill="{C_GOOD if i == best else C_MID}"><title>{l} хв: {V[i]} голів</title></rect>'
                   f'<text x="{cx:.1f}" y="{H - lab_h - h - 6:.1f}" text-anchor="middle" class="cv">{V[i]}</text>'
                   f'<text x="{cx:.1f}" y="{H - 4}" text-anchor="middle" class="cs">{l}′</text>')
    h2 = sum(V[3:])
    svg = f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" aria-label="Голи ліги за хвилинами">' + ''.join(out) + '</svg>'
    return (f'<div class="card sm"><div class="k-acc">Коли ліга забиває</div><div class="mini">{svg}</div>'
            f'<p class="note">{tot} {plural(tot, "гол", "голи", "голів")} у {n} {plural(n, "матчі", "матчах", "матчах")}. Найбільше — на {labs[best]}-й хвилині ({pct(V[best], tot)}); '
            f'у другому таймі — {pct(h2, tot)} усіх голів.</p></div>')


def season_results_split(label):
    ms = [m for m in DATA['matches'] if m[5] == 'upl' and season_of(m[0], 'upl')[0] == label]
    if len(ms) < 10:
        return ''
    hw = sum(1 for m in ms if m[3] > m[4])
    dr = sum(1 for m in ms if m[3] == m[4])
    aw = len(ms) - hw - dr
    g = sum(m[3] + m[4] for m in ms)
    o25 = sum(1 for m in ms if m[3] + m[4] >= 3)
    btts = sum(1 for m in ms if m[3] and m[4])
    seg = lambda v, col, lab: f'<i class="hit" style="flex:{v};background:{col}" title="{lab}: {v} ({pct(v, len(ms))})"><b>{pct(v, len(ms))}</b></i>' if v else ''
    return ('<div class="card sm"><div class="k-acc">Як закінчуються матчі</div>'
            f'<div class="split">{seg(hw, C_GOOD, "перемоги господарів")}{seg(dr, C_MID, "нічиї")}{seg(aw, C_BAD, "перемоги гостей")}</div>'
            f'<div class="legend"><span><i style="background:{C_GOOD}"></i>господарі {hw}</span><span><i style="background:{C_MID}"></i>нічиї {dr}</span><span><i style="background:{C_BAD}"></i>гості {aw}</span></div>'
            f'<div class="chips sm">' + ''.join(f'<div><b>{a}</b><span>{b}</span></div>' for a, b in (
                (dec(g / len(ms), 2), 'гола за матч'), (pct(o25, len(ms)), 'матчів з 3+ голами'), (pct(btts, len(ms)), 'матчів, де забили обидві'))) + '</div></div>')


def season_comebacks(label):
    if label not in report_seasons():
        return ''
    rows = []
    for t in season_teams(label):
        S = play_style(t, label)
        if not S:
            return ''
        back = sum({'W': 3, 'D': 1, 'L': 0}[r] for r in S['behind'])
        rows.append((t, back, len(S['behind']), S['pts_lost'], len(S['first'])))
    if not rows:
        return ''
    best = sorted(rows, key=lambda x: -x[1])[:3]
    worst = sorted(rows, key=lambda x: -x[3])[:3]
    li = lambda t, v: f'<li>{crest(t, 18)} <a href="/team/{t}/">{e(short(t))}</a><b>{v}</b></li>'
    return ('<div class="card sm"><div class="k-acc">Характер команд</div><div class="two-mini">'
            '<div><h4>Відігруються</h4><p class="note">очки після пропущеного першим гола</p><ul class="rank">' + ''.join(li(t, b) for t, b, *_ in best) + '</ul></div>'
            '<div><h4>Втрачають перевагу</h4><p class="note">очки, втрачені після свого першого гола</p><ul class="rank">' + ''.join(li(t, l_) for t, _b, _n, l_, _f in worst) + '</ul></div>'
            '</div></div>')


def season_home_away(label):
    teams = season_teams(label)
    if not teams:
        return ''
    ms = [m for m in DATA['matches'] if m[5] == 'upl' and season_of(m[0], 'upl')[0] == label]
    pts = lambda gf, ga: 3 if gf > ga else 1 if gf == ga else 0
    home, away = {}, {}
    for t in teams:
        hm = [m for m in ms if m[1] == t]
        am = [m for m in ms if m[2] == t]
        if hm:
            home[t] = (sum(pts(m[3], m[4]) for m in hm), len(hm))
        if am:
            away[t] = (sum(pts(m[4], m[3]) for m in am), len(am))
    if not home or not away:
        return ''
    li = lambda t, v: f'<li>{crest(t, 18)} <a href="/team/{t}/">{e(short(t))}</a><b>{v[0]}</b><small>за {v[1]}</small></li>'
    hb = sorted(home.items(), key=lambda kv: (-kv[1][0] / kv[1][1], -kv[1][0]))[:3]
    ab = sorted(away.items(), key=lambda kv: (-kv[1][0] / kv[1][1], -kv[1][0]))[:3]
    return ('<div class="card sm"><div class="k-acc">Вдома і на виїзді</div><div class="two-mini">'
            '<div><h4>Найкращі вдома</h4><ul class="rank">' + ''.join(li(t, v) for t, v in hb) + '</ul></div>'
            '<div><h4>Найкращі на виїзді</h4><ul class="rank">' + ''.join(li(t, v) for t, v in ab) + '</ul></div></div>'
            '<p class="note">Очки і кількість матчів.</p></div>')


def season_facts_card(label):
    items = season_insights(label)
    if not items:
        return ''
    rows = ''.join(f'<div class="prow"><b class="{it[2]}">{e(it[0])}</b><div><p>{e(it[1])}</p></div></div>' for it in items[:6])
    return f'<div class="card sm"><div class="k-acc">Головне в цифрах</div>{rows}</div>'


# ---------- young players: /players/molodi/ ----------
YOUNG_AGE = 21


def born_date(p):
    try:
        d, m, y = map(int, p['born'].split('.'))
        return date(y, m, d)
    except Exception:
        return None


def age_days(p, on):
    b = born_date(p)
    if not b:
        return None
    t = date.fromisoformat(on)
    years = t.year - b.year - ((t.month, t.day) < (b.month, b.day))
    last = date(b.year + years, b.month, min(b.day, 28) if b.month == 2 and b.day == 29 else b.day)
    return years, (t - last).days


def age_txt(p, on):
    a = age_days(p, on)
    if not a:
        return ''
    y, d = a
    return f'{y} {plural(y, "рік", "роки", "років")} {d} {plural(d, "день", "дні", "днів")}'


def young_players():
    return {k: v for k, v in PLAYERS.items() if (a := p_age(v)) is not None and a < YOUNG_AGE}


def young_page():
    Y = young_players()
    played = {k: v for k, v in Y.items() if v.get('apps')}
    allp = [v for v in PLAYERS.values() if v.get('min')]
    ymin = sum(v.get('min') or 0 for v in played.values())
    amin = sum(v.get('min') or 0 for v in allp) or 1
    yg = sum(v.get('g') or 0 for v in played.values())

    def tbl(items, col, val, extra=None):
        rows = ''.join(f'<tr><td class="n pos">{i}</td><td>{p_link(k)}<small class="note"> · {e(age_txt(v, TODAY))}</small></td>'
                       f'<td class="nowrap">{crest(v["club"], 18)} <span class="note">{e(short(v["club"]))}</span></td><td class="n b">{val(v)}</td></tr>'
                       for i, (k, v) in enumerate(items, 1))
        return (f'<div class="scroll"><table class="tbl"><thead><tr><th class="n">#</th><th>Гравець</th><th>Клуб</th><th class="n">{col}</th></tr></thead>'
                f'<tbody>{rows}</tbody></table></div>')
    by_min = sorted(played.items(), key=lambda kv: -(kv[1].get('min') or 0))[:15]
    by_g = sorted(((k, v) for k, v in played.items() if v.get('g')), key=lambda kv: (-kv[1]['g'], kv[1].get('min') or 0))[:10]
    youngest = sorted(played.items(), key=lambda kv: born_date(kv[1]) or date(1900, 1, 1), reverse=True)[:10]
    # youngest goal scorers this season, age on the day of the goal (match reports)
    yscor = []
    for k, v in Y.items():
        for d, mn, kind, t in player_goals(int(k)):
            if kind != 'og' and season_of(d, 'upl')[0] == P_SEASON:
                yscor.append((age_days(v, d), d, mn, k, v, t))
                break
    yscor.sort(key=lambda x: x[0] or (99, 0))
    def goal_link(d, t, mn):
        mk = next((x for x in REP if x[0] == d and t in x[1:]), None)
        u = match_url(*mk) if mk else None
        txt = f'{e(day(d))}, {e(mn)}’'
        return f'<a href="{u}">{txt}</a>' if u else txt
    ysc_rows = ''.join(f'<tr><td class="n pos">{i}</td><td>{p_link(k)}</td><td class="note">{e(age_txt(v, d))}</td><td class="nowrap">{goal_link(d, t, mn)}</td></tr>'
                       for i, (_a, d, mn, k, v, t) in enumerate(yscor[:10], 1))
    # which clubs give minutes to the young
    clubs = defaultdict(lambda: [0, 0, 0])
    for v in PLAYERS.values():
        c = clubs[v['club']]
        c[1] += v.get('min') or 0
        if (a := p_age(v)) is not None and a < YOUNG_AGE:
            c[0] += v.get('min') or 0
            c[2] += 1 if v.get('apps') else 0
    cl = sorted(((t, x) for t, x in clubs.items() if t in CURRENT and x[1]), key=lambda kv: -kv[1][0] / kv[1][1])
    top = max((x[0] / x[1] for _t, x in cl), default=1) or 1
    bars = ''.join(f'<div class="cbar"><span class="cb-n">{crest(t, 18)} <a href="/team/{t}/#sklad">{e(short(t))}</a></span>'
                   f'<span class="cb-b"><i style="width:{x[0] / x[1] / top * 100:.0f}%"></i></span><b>{pct(x[0], x[1])}</b><small>{x[2]} грав.</small></div>' for t, x in cl)
    chips = ''.join(f'<div><b>{a}</b><span>{b}</span></div>' for a, b in (
        (str(len(Y)), f'гравців до {YOUNG_AGE} року в заявках клубів УПЛ'), (str(len(played)), 'з них уже грали в сезоні'),
        (pct(ymin, amin), 'усіх ігрових хвилин ліги — у молодих'), (str(yg), f'{plural(yg, "гол", "голи", "голів")} забили гравці до {YOUNG_AGE} року')))
    lead = ''
    if by_min:
        k, v = by_min[0]
        lead = (f'Найбільше грає {p_name(v)} («{name(v["club"])}», {p_age(v)} {plural(p_age(v), "рік", "роки", "років")}): {v["apps"]} {plural(v["apps"], "матч", "матчі", "матчів")}, '
                f'{num(v["min"])} {plural(v["min"], "хвилина", "хвилини", "хвилин")}.')
        if by_g:
            k2, v2 = by_g[0]
            lead += f' Найкращий бомбардир серед молодих — {p_name(v2)}: {v2["g"]} {plural(v2["g"], "гол", "голи", "голів")}.'
    o = lambda n, h: f'<div class="oi" style="order:{n}">{h}</div>' if h else ''
    left = (o(1, f'<div class="card sm"><div class="k-acc">Найбільше хвилин</div>{tbl(by_min, "Хв", lambda v: num(v["min"]))}</div>')
            + o(4, f'<div class="card sm"><div class="k-acc">Наймолодші, хто вже зіграв</div>{tbl(youngest, "Матчі", lambda v: v["apps"])}</div>'))
    right = (o(2, f'<div class="card sm"><div class="k-acc">Хто дає грати молоді</div><p class="note">Частка хвилин клубу, яку отримали гравці до {YOUNG_AGE} року.</p>{bars}</div>')
             + o(3, f'<div class="card sm"><div class="k-acc">Бомбардири до {YOUNG_AGE} року</div>{tbl(by_g, "Голи", lambda v: v["g"])}</div>' if by_g else '')
             + o(5, f'<div class="card sm"><div class="k-acc">Наймолодші автори голів</div><p class="note">Вік у день першого гола в сезоні.</p><div class="scroll"><table class="tbl"><tbody>{ysc_rows}</tbody></table></div></div>' if ysc_rows else ''))
    all_ = sorted(Y.items(), key=lambda kv: (kv[1]['club'], -(kv[1].get('min') or 0)))
    grid = ''.join(f'<a href="{p_url(k)}">{e(p_name(v))}<small>{e(short(v["club"]))} · {p_age(v)} р. · {v.get("apps") or 0} {plural(v.get("apps") or 0, "матч", "матчі", "матчів")}</small></a>' for k, v in all_)
    title = f'Молоді гравці УПЛ {P_SEASON}: таланти до {YOUNG_AGE} року, хвилини, голи | WhatIfSpot'
    desc = f'{len(Y)} гравців до {YOUNG_AGE} року в Прем’єр-лізі {P_SEASON}: хто грає найбільше, наймолодші автори голів, які клуби довіряють молоді.'
    faq = qa_block([(f'Скільки молодих гравців в УПЛ {P_SEASON}?', f'{len(Y)} гравців до {YOUNG_AGE} року в заявках, {len(played)} з них уже виходили на поле.'),
                    ('Хто з молодих гравців УПЛ грає найбільше?', lead or '—'),
                    ('Який клуб УПЛ найбільше довіряє молоді?', f'«{name(cl[0][0])}»: {pct(cl[0][1][0], cl[0][1][1])} хвилин клубу — у гравців до {YOUNG_AGE} року.' if cl else '—')])
    p = [head(title, desc, '/players/molodi/'), crumbs(('Гравці', '/players/'), ('Молоді', None)),
         f'<section class="hero-league"><h1 class="h">Молоді таланти УПЛ {e(P_SEASON)}</h1><div class="sub">Гравці до {YOUNG_AGE} року: хто вже грає, хто забиває і які клуби дають шанс молоді.</div></section>',
         f'<section><div class="chips">{chips}</div>' + (f'<p class="story-p mt8">{e(lead)}</p>' if lead else '') + '</section>',
         f'<section class="two ov-grid"><div class="col">{left}</div><div class="col">{right}</div></section>',
         f'<section class="card"><h2 class="h">Усі гравці до {YOUNG_AGE} року</h2><div class="pairs" data-page="24">{grid}</div></section>', faq, foot()]
    return '\n'.join(p)


def qa_block(qa):
    html_ = ''.join(f'<details class="qa"><summary>{e(q)}</summary><p>{e(a)}</p></details>' for q, a in qa)
    schema = {'@context': 'https://schema.org', '@type': 'FAQPage',
              'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in qa]}
    return f'<section class="card"><h2 class="h">Питання й відповіді</h2>{html_}</section>{ld(schema)}'


# ---------- national teams: /zbirni/ (open dataset martj42/international_results, CC0) ----------
_IJ = load('intl.json', {})
_IN = load('intl_names.json', {})
INTL = _IJ.get('matches', [])
INTL_SO = {(r[0], r[1], r[2]): r[3] for r in _IJ.get('shootouts', [])}
INTL_SC = defaultdict(list)            # (date, home, away) -> [(team, scorer, minute, own goal, penalty)]
for _r in _IJ.get('scorers', []):
    INTL_SC[(_r[0], _r[1], _r[2])].append((_r[3], _r[4], _r[5], _r[6], _r[7]))
NT = 'Ukraine'
NTC = _IN.get('countries', {})
NT_MIN = 40                            # a country page needs this many matches since 1992
NT_PAIR = 8                            # a head-to-head page needs this many meetings (any pair with Ukraine gets one)
NT_BY = defaultdict(list)
for _m in INTL:
    NT_BY[_m[1]].append(_m)
    NT_BY[_m[2]].append(_m)
NT_TEAMS = sorted((k for k in NTC if len(NT_BY.get(k, [])) >= NT_MIN or k == NT), key=lambda k: NTC[k][0])


def cname(x):
    return NTC.get(x, [x])[0]


def cslug(x):
    c = NTC.get(x)
    return c[1] if c else re.sub(r'[^a-z0-9]+', '-', x.lower()).strip('-')


def cflag(x, h=14):
    """Flag image (flag-icons, MIT, src/flags/) — emoji flags don't render on Windows."""
    c = NTC.get(x)
    if not c or c[2] not in FLAG_CODES:
        return f'<span class="flag nf" style="height:{h}px;width:{round(h * 4 / 3)}px"></span>'
    if h in (12, 14, 30):
        return f'<i class="fl{" f30" if h == 30 else " f12" if h == 12 else ""} fl-{c[2]}"></i>'
    return f'<img class="flag" src="/flags/{c[2]}.svg" width="{round(h * 4 / 3)}" height="{h}" alt="" loading="lazy">'


GEN_OVR = {'Білорусь': 'Білорусі', 'Мальдіви': 'Мальдівів', 'Багами': 'Багамських островів', 'Бермуди': 'Бермудських островів',
           'Сейшели': 'Сейшельських островів', 'Філіппіни': 'Філіппін', 'Нідерланди': 'Нідерландів', 'Гвінея-Бісау': 'Гвінеї-Бісау',
           'Сент-Вінсент і Гренадини': 'Сент-Вінсенту і Гренадин', 'Сент-Кіттс і Невіс': 'Сент-Кіттсу і Невісу', 'Острови Кука': 'Островів Кука',
           'Папуа Нова Гвінея': 'Папуа Нової Гвінеї', 'Антигуа і Барбуда': 'Антигуа і Барбуди', 'Ізраїль': 'Ізраїлю', 'Тайвань': 'Тайваню', 'Американське Самоа': 'Американського Самоа'}
_INDECL_END = ('о', 'е', 'і', 'у', 'ї', 'и')


def _gen_word(w, adj=False):
    if not w or w.isupper() or w in ('і', 'ДР'):
        return w
    if '-' in w:                        # Коста-Рика → Коста-Рики, Шрі-Ланка → Шрі-Ланки: only the last part changes
        head_, _, tail = w.rpartition('-')
        return head_ + '-' + _gen_word(tail)
    if adj:
        for a, b in (('ська', 'ської'), ('цька', 'цької'), ('на', 'ної'), ('ова', 'ової'), ('а', 'ої'), ('ий', 'ого'), ('ій', 'ього'), ('е', 'ого'), ('і', 'их')):
            if w.endswith(a):
                return w[:-len(a)] + b
        return w
    if w.endswith(_INDECL_END) or w.endswith(('уа', 'оа')):      # Перу, Чилі, Того, Нікарагуа, Самоа
        return w
    if w.endswith('ія'):
        return w[:-2] + 'ії'
    if w.endswith('ея'):
        return w[:-2] + 'еї'
    if w.endswith('а'):
        return w[:-1] + ('і' if w[-2:-1] in 'жчшщ' else 'и')
    if w.endswith('й'):
        return w[:-1] + 'ю'
    if w.endswith('ь'):
        return w[:-1] + 'ю'
    return w + 'у'


def cgen(x):
    """Genitive of a country name in Ukrainian: «збірна Бразилії», «Північної Македонії», «Фарерських островів»."""
    nm = cname(x)
    if nm in GEN_OVR:
        return GEN_OVR[nm]
    w = nm.split(' ')
    if len(w) == 2 and w[1] == 'острови':
        return _gen_word(w[0], True).replace('их', 'их') + ' островів' if w[0].endswith('і') else nm
    if len(w) == 2 and w[0][0].isupper() and w[0].endswith(('а', 'ий', 'е', 'ій')) and w[0] not in ('Нова',) or (len(w) == 2 and w[0] == 'Нова'):
        return _gen_word(w[0], True) + ' ' + _gen_word(w[1])
    return ' '.join(_gen_word(x_) for x_ in w)


def tname(t):
    return _IN.get('tournaments', {}).get(t, t)


def sname(s):
    return _IN.get('scorers', {}).get(s, s)


def nt_url(x):
    return f'/zbirni/{cslug(x)}/' if x in NT_TEAMS else None


def nt_link(x, h=14):
    u = nt_url(x)
    return f'{cflag(x, h)}&nbsp;<a href="{u}">{e(cname(x))}</a>' if u else f'{cflag(x, h)}&nbsp;{e(cname(x))}'


def nt_pair_ms(a, b):
    return [m for m in NT_BY.get(a, []) if b in (m[1], m[2])]


def nt_pair_ok(a, b):
    if a not in NT_TEAMS or b not in NT_TEAMS or a == b:
        return False
    n = len(nt_pair_ms(a, b))
    return n >= (1 if NT in (a, b) else NT_PAIR)


def nt_pair_key(a, b):
    """Ukraine always first (URLs /zbirni/ukraina-vs-…/ are permanent); otherwise alphabetical by slug."""
    if b == NT or (a != NT and cslug(b) < cslug(a)):
        a, b = b, a
    return a, b


def nt_h2h_url(a, b=None):
    if b is None:
        a, b = NT, a
    if not nt_pair_ok(a, b):
        return None
    a, b = nt_pair_key(a, b)
    return f'/zbirni/{cslug(a)}-vs-{cslug(b)}/'


def nt_side(m, t):
    """(goals for, goals against, opponent, home?) from t's side."""
    return (m[3], m[4], m[2], True) if m[1] == t else (m[4], m[3], m[1], False)


def nt_res(m, t):
    gf, ga, _o, _h = nt_side(m, t)
    return 'W' if gf > ga else 'L' if gf < ga else 'D'      # a penalty shoot-out stays a draw in the record (shown as a note)


def nt_date(d):
    return f'{d[8:10]}.{d[5:7]}.{d[2:4]}'


def nt_row(m, compact=False):
    so = INTL_SO.get((m[0], m[1], m[2]))
    extra = f' <small class="note">пен.: {e(cname(so))}</small>' if so else ''
    u = nt_h2h_url(m[1], m[2])
    sc = f'<a href="{u}">{m[3]}:{m[4]}</a>' if u else f'{m[3]}:{m[4]}'
    tail = '' if compact == 1 else f'<td class="note hide-s">{e(tname(m[5]))}' + ('' if compact else f' · {e(m[6])}') + '</td>'
    return (f'<tr><td class="note nowrap">{nt_date(m[0])}</td><td class="r">{e(cname(m[1]))}&nbsp;{cflag(m[1])}</td>'
            f'<td class="n score">{sc}</td><td>{cflag(m[2])}&nbsp;{e(cname(m[2]))}{extra}</td>{tail}</tr>')


def nt_scorers(ms, team):
    out = defaultdict(lambda: [0, 0, None, None])
    for m in ms:
        for t, s, mn, og, pen in INTL_SC.get((m[0], m[1], m[2]), []):
            if t != team or og:
                continue
            x = out[s]
            x[0] += 1
            x[1] += pen
            x[2] = x[2] or m[0]
            x[3] = m[0]
    return sorted(out.items(), key=lambda kv: (-kv[1][0], kv[1][2]))


def nt_scorers_table(sc, limit=100, page=0, team=None):
    if not sc:
        return ''

    def who(s):
        q = ntp_for_scorer(team, s) if team else None
        nm = ntp_name(NTP[q]) if q and team != NT else sname(s)
        return f'<a href="{ntp_url(q)}">{e(nm)}</a>' if q else e(nm)
    rows = ''.join(f'<tr><td class="n pos">{i}</td><td>{who(s)}</td><td class="n b">{v[0]}</td><td class="n note">{v[1] or ""}</td>'
                   f'<td class="note hide-s">{v[2][:4]}{"–" + v[3][:4] if v[3][:4] != v[2][:4] else ""}</td></tr>' for i, (s, v) in enumerate(sc[:limit], 1))
    return (f'<div class="scroll"><table class="tbl"{f" data-page={chr(34)}{page}{chr(34)}" if page else ""}><thead><tr><th class="n">#</th><th>Гравець</th>'
            f'<th class="n">Голи</th><th class="n">з пен.</th><th class="hide-s">Роки</th></tr></thead><tbody>{rows}</tbody></table></div>')


def nt_opponents(t):
    out = defaultdict(lambda: [0, 0, 0, 0, 0, 0, []])
    for m in NT_BY.get(t, []):
        gf, ga, o, _h = nt_side(m, t)
        x = out[o]
        x[0] += 1
        r = nt_res(m, t)
        x[1 if r == 'W' else 2 if r == 'D' else 3] += 1
        x[4] += gf
        x[5] += ga
        x[6].append(m)
    return out


def nt_form_html(ms, t):
    return form_html([(nt_res(m, t), f'{day(m[0])}: {cname(nt_side(m, t)[2])}, {nt_side(m, t)[0]}:{nt_side(m, t)[1]} ({tname(m[5])})',
                       f'{nt_side(m, t)[0]}:{nt_side(m, t)[1]}') for m in ms])


NT_BIG = {'UEFA Euro': 'Євро', 'FIFA World Cup': 'ЧС', 'Copa America': 'Копа', 'Copa América': 'Копа', 'African Cup of Nations': 'КАН',
          'AFC Asian Cup': 'Кубок Азії', 'Gold Cup': 'Золотий кубок', 'Oceania Nations Cup': 'Кубок ОФК', 'Confederations Cup': 'КК'}


def nt_tile(t, k, v):
    n_ = v[0]
    bar = ''.join(f'<i class="{c}" style="flex:{x}"></i>' for c, x in (('w', v[1]), ('d', v[2]), ('l', v[3])) if x)
    u = nt_h2h_url(t, k)
    tag = 'a' if u else 'div'
    return (f'<{tag} class="nt-tile"' + (f' href="{u}"' if u else '') + f'>{cflag(k, 30)}<span class="nt-tn"><b>{e(cname(k))}</b>'
            f'<small>{n_} {plural(n_, "матч", "матчі", "матчів")} · {v[1]}–{v[2]}–{v[3]}</small><span class="nt-bar">{bar}</span></span></{tag}>')


def nt_team_page(t):
    ms = NT_BY[t]
    n = len(ms)
    W = sum(1 for m in ms if nt_res(m, t) == 'W')
    D = sum(1 for m in ms if nt_res(m, t) == 'D')
    L = n - W - D
    GF = sum(nt_side(m, t)[0] for m in ms)
    GA = sum(nt_side(m, t)[1] for m in ms)
    nm = cname(t)
    first = ms[0][0]
    conf = _IN.get('confederations', {}).get(NTC[t][3], '')
    hero = (f'<div class="ch-top"><div class="nt-flag">{cflag(t, 60)}</div><div class="ch-t"><h1 class="h">Збірна {e(cgen(t))} з футболу</h1>'
            f'<div class="sub">{e(conf)} · {n} {plural(n, "матч", "матчі", "матчів")} з {first[:4]} року · {W}–{D}–{L} · м’ячі {GF}:{GA}</div></div></div>') if t != NT else (
            f'<div class="ch-top"><div class="nt-flag">{cflag(t, 60)}</div><div class="ch-t"><h1 class="h">Збірна України з футболу</h1>'
            f'<div class="sub">{n} {plural(n, "матч", "матчі", "матчів")} з {first[:4]} року · {W}–{D}–{L} · м’ячі {GF}:{GA}</div></div></div>')
    title_nm = cgen(t)
    bywin = max(ms, key=lambda m: (nt_side(m, t)[0] - nt_side(m, t)[1], nt_side(m, t)[0]))
    byloss = min(ms, key=lambda m: (nt_side(m, t)[0] - nt_side(m, t)[1], -nt_side(m, t)[1]))
    years = defaultdict(list)
    for m in ms:
        if m[5] in NT_BIG:
            years[(m[5], m[0][:4])].append(m)
    tours = ''.join(f'<li><b>{NT_BIG[tt]}-{y}</b> {nt_form_html(v, t)}<small class="note">{wdl_s([nt_res(x, t) for x in v])}</small></li>'
                    for (tt, y), v in sorted(years.items(), key=lambda kv: kv[0][1], reverse=True))
    rec = defaultdict(list)
    for m in ms:
        rec[m[5]].append(nt_res(m, t))
    rec_rows = ''.join(f'<tr><td>{e(tname(tt))}</td><td class="n">{len(v)}</td><td class="n">{v.count("W")}</td><td class="n">{v.count("D")}</td><td class="n">{v.count("L")}</td></tr>'
                       for tt, v in sorted(rec.items(), key=lambda kv: -len(kv[1]))[:10])
    sc = nt_scorers(ms, t)
    opp = nt_opponents(t)
    chips = ''.join(f'<div><b>{a}</b><span>{b}</span></div>' for a, b in (
        (str(n), 'матчів з 1992 року'), (pct(W, n), 'перемог'), (dec(GF / n, 2), 'забитих за матч'), (str(len(years)), 'фінальних турнірів')))
    gw, gl = nt_side(bywin, t), nt_side(byloss, t)
    o = lambda k, h: f'<div class="oi" style="order:{k}">{h}</div>' if h else ''
    left = (o(1, f'<div class="card sm"><div class="k-acc">Останні матчі</div><div class="scroll"><table class="tbl res">{"".join(nt_row(m, 1) for m in reversed(ms[-10:]))}</table></div>'
                 f'<a href="#tab-matchi" data-tab-link="matchi">Усі {n} матчів →</a></div>')
            + o(4, f'<div class="card sm"><div class="k-acc">За турнірами</div><div class="scroll"><table class="tbl"><thead><tr><th>Турнір</th><th class="n">І</th><th class="n">В</th><th class="n">Н</th><th class="n">П</th></tr></thead><tbody>{rec_rows}</tbody></table></div></div>'))
    right = (o(2, f'<div class="card sm"><div class="k-acc">Головне в цифрах</div><div class="chips sm">{chips}</div>'
                  f'<div class="prow"><b class="good">{gw[0]}:{gw[1]}</b><div><p>Найбільша перемога: суперник — {nt_link(gw[2])}, {e(day(bywin[0]))} ({e(tname(bywin[5]))}).</p></div></div>'
                  f'<div class="prow"><b class="bad">{gl[0]}:{gl[1]}</b><div><p>Найбільша поразка: суперник — {nt_link(gl[2])}, {e(day(byloss[0]))} ({e(tname(byloss[5]))}).</p></div></div></div>')
             + o(3, f'<div class="card sm"><div class="k-acc">Фінальні турніри</div><ul class="nt-tours">{tours}</ul></div>' if tours else '')
             + o(5, f'<div class="card sm"><div class="k-acc">Бомбардири</div>{nt_scorers_table(sc, 10, 0, t)}<a href="#tab-bombardyry" data-tab-link="bombardyry">Усі бомбардири →</a></div>' if sc else ''))
    overview = f'<section class="two ov-grid"><div class="col">{left}</div><div class="col">{right}</div></section>'
    shown = ms[-120:]          # the newest 120 in the page; older ones live on the head-to-head pages (keeps pages light)
    allm = (f'<section class="card"><h2 class="h">{"Усі матчі" if len(shown) == n else f"Останні {len(shown)} матчів"} збірної</h2><div class="scroll"><table class="tbl res" data-page="20"><tbody>'
            f'{"".join(nt_row(m) for m in reversed(shown))}</tbody></table></div>'
            + ('' if len(shown) == n else f'<p class="note">Старіші матчі (з {ms[0][0][:4]} року) — на сторінках протистоянь у вкладці «Суперники».</p>') + '</section>')
    tiles = ''.join(nt_tile(t, k, v) for k, v in sorted(opp.items(), key=lambda kv: (-kv[1][0], cname(kv[0]))))
    opps = (f'<section class="card"><h2 class="h">Суперники збірної {e(title_nm)}</h2><p class="note">Смужка — перемоги, нічиї й поразки збірної {e(title_nm)}.</p>'
            f'<div class="nt-grid" data-page="24">{tiles}</div></section>')
    scs = (f'<section class="card"><h2 class="h">Бомбардири збірної {e(title_nm)}</h2>{nt_scorers_table(sc, 200, 25, t)}'
           '<p class="note">За відкритою базою авторів голів; для частини матчів (переважно товариських 1990-х) автори голів не вказані, тож реальна кількість може бути більшою.</p></section>') if sc else ''
    tabs = [('ohliad', 'Огляд', overview), ('gravtsi', 'Гравці', ntp_team_block(t)), ('matchi', 'Матчі', allm), ('supernyky', 'Суперники', opps),
            ('bombardyry', 'Бомбардири', scs)]
    top = sc[0] if sc else None
    faq = qa_block([(f'Скільки матчів зіграла збірна {title_nm}?', f'{n} матчів з {first[:4]} року: {W} перемог, {D} нічиїх, {L} поразок, м’ячі {GF}:{GA}.'),
                    (f'Яка найбільша перемога збірної {title_nm}?', f'{gw[0]}:{gw[1]}, суперник — {cname(gw[2])}, {day(bywin[0])}.'),
                    (f'Хто найкращий бомбардир збірної {title_nm}?', f'{sname(top[0])} — {top[1][0]} голів за нашими даними (з 1992 року).' if top else 'Немає даних.')]
                   + ([(f'У скількох фінальних турнірах грала збірна {title_nm}?', f'{len(years)}: ' + ', '.join(f'{NT_BIG[tt]}-{y}' for tt, y in sorted(years, key=lambda k: k[1])) + '.')] if years else []))
    u = nt_url(t)
    p = [head(f'Збірна {title_nm} з футболу: матчі, суперники, бомбардири, статистика | WhatIfSpot',
              f'Збірна {title_nm}: {n} матчів з {first[:4]} року ({W}–{D}–{L}), останні результати, фінальні турніри, найбільші перемоги, бомбардири і всі суперники.', u, t == NT),
         crumbs(('Збірні', '/zbirni/'), (cname(t), None)), tabbed(hero, tabs, '#1E5BB8' if t == NT else None), faq, foot()]
    return u, t == NT, '\n'.join(p)


def nt_h2h_page(a, b):
    a, b = nt_pair_key(a, b)
    ms = nt_pair_ms(a, b)
    v = nt_opponents(a)[b]
    n, W, D, L, GF, GA = v[0], v[1], v[2], v[3], v[4], v[5]
    an, bn = cname(a), cname(b)
    hero = (f'<div class="ch-top nt-h2h"><div class="nt-flag">{cflag(a, 48)}</div><div class="ch-t"><h1 class="h">{e(an)} — {e(bn)}: історія матчів</h1>'
            f'<div class="sub">{n} {plural(n, "матч", "матчі", "матчів")} з 1992 року · {W}–{D}–{L} · м’ячі {GF}:{GA}</div></div><div class="nt-flag">{cflag(b, 48)}</div></div>')
    first, last = ms[0], ms[-1]
    wins = [m for m in ms if nt_res(m, a) == 'W']
    loss = [m for m in ms if nt_res(m, a) == 'L']
    lines = [f'Перша зустріч з 1992 року — {day(first[0])}: {cname(first[1])} {first[3]}:{first[4]} {cname(first[2])} ({tname(first[5])}).']
    if n > 1:
        lines.append(f'Остання гра: {day(last[0])}, {cname(last[1])} {last[3]}:{last[4]} {cname(last[2])} ({tname(last[5])}).')
    if wins:
        x = max(wins, key=lambda m: nt_side(m, a)[0] - nt_side(m, a)[1])
        lines.append(f'Найбільша перемога збірної {cgen(a)}: {nt_side(x, a)[0]}:{nt_side(x, a)[1]}, {day(x[0])}.')
    if loss:
        x = max(loss, key=lambda m: nt_side(m, b)[0] - nt_side(m, b)[1])
        lines.append(f'Найбільша перемога збірної {cgen(b)}: {nt_side(x, b)[0]}:{nt_side(x, b)[1]}, {day(x[0])}.')
    off = [m for m in ms if m[5] != 'Friendly']
    if off and len(off) != n:
        lines.append(f'В офіційних турнірах {wdl_s([nt_res(m, a) for m in off])}, у товариських {wdl_s([nt_res(m, a) for m in ms if m[5] == "Friendly"])} (з погляду збірної {cgen(a)}).')
    sca, scb_ = nt_scorers(ms, a), nt_scorers(ms, b)
    story = (f'<div class="card sm"><div class="k-acc">Коротко</div><div class="tri"><div><b class="w">{W}</b><span>перемог: {e(an)}</span></div><div><b>{D}</b><span>нічиїх</span></div>'
             f'<div><b class="l">{L}</b><span>перемог: {e(bn)}</span></div></div><ul class="sw">' + ''.join(f'<li>{e(x)}</li>' for x in lines) + '</ul>'
             f'<p class="note">Сторінки збірних: {nt_link(a)} · {nt_link(b)}</p></div>')
    allm = f'<div class="card sm"><div class="k-acc">Усі матчі</div><div class="scroll"><table class="tbl res" data-page="20"><tbody>{"".join(nt_row(m, 2) for m in reversed(ms))}</tbody></table></div></div>'
    scb = ''.join(f'<div class="card sm"><div class="k-acc">Хто забивав за збірну {e(cgen(t_))}</div>{nt_scorers_table(s_, 15, 0, t_)}</div>' for t_, s_ in ((a, sca), (b, scb_)) if s_)
    faq = qa_block([(f'Скільки матчів зіграли {an} і {bn}?', f'{n} {plural(n, "матч", "матчі", "матчів")} з 1992 року: {W} перемог — {an}, {D} нічиїх, {L} перемог — {bn}; м’ячі {GF}:{GA}.'),
                    (f'Коли востаннє грали {an} і {bn}?', f'{day(last[0])}: {cname(last[1])} {last[3]}:{last[4]} {cname(last[2])} ({tname(last[5])}).')])
    u = nt_h2h_url(a, b)
    idx = NT in (a, b) and n >= 6          # wave 1: Ukraine's main rivals only
    p = [head(f'{an} — {bn}: історія матчів збірних, рахунки, статистика | WhatIfSpot',
              f'{an} — {bn}: {n} {plural(n, "матч", "матчі", "матчів")} ({W}–{D}–{L}), перша й остання зустріч, найбільші перемоги, хто забивав, усі результати.', u, idx),
         crumbs(('Збірні', '/zbirni/'), (an, nt_url(a)), (bn, None)),
         tabbed(hero, [('x', '', f'<section class="two ov-grid"><div class="col"><div class="oi" style="order:1">{story}</div><div class="oi" style="order:3">{scb}</div></div>'
                                 f'<div class="col"><div class="oi" style="order:2">{allm}</div></div></section>')]),
         faq, foot()]
    return u, idx, '\n'.join(p)


def nt_pairs():
    seen = set()
    for t in NT_TEAMS:
        for o in nt_opponents(t):
            if nt_pair_ok(t, o):
                seen.add(nt_pair_key(t, o))
    return sorted(seen)


def nt_index_page():
    ua = NT_BY[NT]
    groups = defaultdict(list)
    for t in NT_TEAMS:
        if t != NT:
            groups[NTC[t][3]].append(t)
    secs = ''
    for conf, title in _IN.get('confederations', {}).items():
        ts = groups.get(conf)
        if not ts:
            continue
        tiles = ''
        for t in sorted(ts, key=lambda x: -len(NT_BY[x])):
            ms = NT_BY[t]
            w = sum(1 for m in ms if nt_res(m, t) == 'W')
            tiles += (f'<a class="nt-tile" href="{nt_url(t)}">{cflag(t, 30)}<span class="nt-tn"><b>{e(cname(t))}</b>'
                      f'<small>{len(ms)} {plural(len(ms), "матч", "матчі", "матчів")} · {pct(w, len(ms))} перемог</small></span></a>')
        secs += f'<section class="card"><h2 class="h">{e(title)} <small class="note">{len(ts)}</small></h2><div class="nt-grid" data-page="24">{tiles}</div></section>'
    p = [head('Збірні з футболу: усі національні збірні світу — матчі, суперники, бомбардири | WhatIfSpot',
              f'{len(NT_TEAMS)} національних збірних: усі матчі з 1992 року, історія зустрічей, фінальні турніри, бомбардири. Збірна України і всі її суперники.', '/zbirni/'),
         crumbs(('Збірні', None)),
         f'<section class="hero-league"><h1 class="h">Збірні</h1><div class="sub">{len(NT_TEAMS)} національних збірних світу і {num(len(INTL))} матчів з 1992 року.</div></section>',
         f'<section class="card nt-card"><a class="nt-main" href="/zbirni/ukraina/"><span class="nt-flag">{cflag(NT, 54)}</span><span><b>Збірна України</b>'
         f'<small>{len(ua)} матчів з {ua[0][0][:4]} року · останні: </small></span></a>{nt_form_html(ua[-5:], NT)}<a href="/zbirni/ukraina/">Усе про збірну →</a></section>',
         secs, foot()]
    return '\n'.join(p)

# ---------- national team players (Wikidata, CC0): /gravets/<name>-<qid>/ ----------
_NP = load('nt_players.json', {}).get('teams', {})
NTP_MIN = 10                           # a player page needs this many caps (or a current spell that started in 2022+)
NTP_INDEX = 80                         # …and is indexable from this many caps
NTP = {}                               # qid → dict
for _team, _blk in _NP.items():
    for _r in _blk.get('players', []):
        _q, _uk, _en, _born, _pos, _caps, _goals, _from, _to, _h, _bp, _club, _cc = _r[:13]
        if not _uk:                      # pages only for players with a Ukrainian name on Wikidata — grows as Wikidata grows
            continue
        if _caps < NTP_MIN and not (_from and _from >= '2022' and not _to):
            continue
        cur = NTP.get(_q)
        if cur and cur['caps'] >= _caps:
            continue
        _yr = lambda y: y if re.match(r'^(18|19|20)\d\d$', str(y or '')) else ''      # Wikidata «unknown value» comes as a URL
        NTP[_q] = {'q': _q, 'team': _team, 'career': [c[:3] + [_yr(c[3]), _yr(c[4])] + c[5:] for c in (_r[13] if len(_r) > 13 else [])], 'uk': _uk, 'en': _en, 'born': _born if re.match(r'^(19|20)\d\d-\d\d-\d\d$', _born or '') else '', 'pos': _pos, 'caps': _caps, 'goals': _goals,
                   'from': _yr(_from), 'to': _yr(_to), 'h': _h, 'bp': _bp, 'club': _club, 'cc': _cc}
NTP_BY_EN = defaultdict(list)
for _np in NTP.values():
    if _np['en']:
        NTP_BY_EN[(_np['team'], _np['en'])].append(_np['q'])
PATRO = ('ович', 'йович', 'івна', 'ївна', 'овна', 'ійович', 'ьович')


def ntp_name(p):
    """«Скрипник Віктор Анатолійович» → «Віктор Скрипник»; foreign names stay as Wikidata writes them."""
    nm = (p['uk'] or p['en']).split(' (')[0]
    w = nm.split()
    if len(w) == 3 and w[2].endswith(PATRO):
        return f'{w[1]} {w[0]}'
    return nm


def ntp_url(q):
    p = NTP.get(q)
    if not p:
        return None
    return f'/gravets/{translit(ntp_name(p))}-{q.lower()}/'


def ntp_for_scorer(team, en):
    qs = NTP_BY_EN.get((team, en))
    return qs[0] if qs and len(qs) == 1 else None


def ntp_age(p):
    try:
        b = date.fromisoformat(p['born'])
    except Exception:
        return None
    t = date.fromisoformat(TODAY)
    return t.year - b.year - ((t.month, t.day) < (b.month, b.day))


def ntp_avatar(p, size=84):
    nm = ntp_name(p)
    ini = ''.join(x[0] for x in nm.split()[:2]).upper()
    hue = sum(map(ord, p['q'])) % 360
    return (f'<span class="pav" style="width:{size}px;height:{size}px;font-size:{size // 3}px;background:hsl({hue} 35% 22%)">{e(ini)}'
            f'<span class="pav-f">{cflag(p["team"], max(12, size // 5))}</span></span>')


def ntp_goals(p):
    """Goals for the national team from the match data (scorer names matched to Wikidata's English label)."""
    out = []
    if not p['en']:
        return out
    for m in NT_BY.get(p['team'], []):
        for t, s, mn, og, pen in INTL_SC.get((m[0], m[1], m[2]), []):
            if t == p['team'] and s == p['en'] and not og:
                out.append((m, mn, pen))
    return out


CC_FLAG = {'United Kingdom': 'gb', "People's Republic of China": 'cn', 'Kingdom of the Netherlands': 'nl', 'Czechia': 'cz', 'Türkiye': 'tr',
           'Republic of Ireland': 'ie', 'Ireland': 'ie', 'State of Palestine': 'ps', 'Democratic Republic of the Congo': 'cd',
           'Republic of the Congo': 'cg', "Côte d'Ivoire": 'ci', 'Eswatini': 'sz', 'Hong Kong': 'hk'}
CC_UK = {'United Kingdom': 'Велика Британія', "People's Republic of China": 'Китай', 'Kingdom of the Netherlands': 'Нідерланди', 'Czechia': 'Чехія', 'Türkiye': 'Туреччина'}


def club_flag(cc, h=12):
    code = CC_FLAG.get(cc) or (NTC.get(cc) or [None, None, None])[2]
    if not code or code not in FLAG_CODES:
        return ''
    return f'<i class="fl f12 fl-{code}" title="{e(CC_UK.get(cc) or cname(cc))}"></i>'


def career_card(p):
    sp = [x for x in p.get('career') or [] if x[3]]
    if not sp:
        return '', ''
    y0 = min(int(x[3]) for x in sp)
    y1 = max([int(x[4] or TODAY[:4]) for x in sp] + [int(TODAY[:4]) if any(not x[4] for x in sp) else 0])
    span = max(1, y1 - y0 + 1)
    rows = ''
    for c, q_, cc, a, b, apps, gl in sp:
        a_, b_ = int(a), int(b or TODAY[:4])
        left = (a_ - y0) / span * 100
        width = max(2.5, (b_ - a_ + 1) / span * 100)
        stat = (f'{apps} {plural(apps, "матч", "матчі", "матчів")}' if apps is not None else '') + (f' · {gl} {plural(gl, "гол", "голи", "голів")}' if gl is not None else '')
        cl = f'<a href="{lg_url(LG_BY_QID[q_])}">{e(c)}</a>' if q_ in LG_BY_QID else e(c)
        rows += (f'<div class="cr-row{" now" if not b else ""}"><div class="cr-y">{a}–{b or "…"}</div><div class="cr-c">{club_flag(cc)} {cl}<small>{e(stat)}</small></div>'
                 f'<div class="cr-t"><i style="left:{left:.1f}%;width:{width:.1f}%"></i></div></div>')
    clubs = {x[1] for x in sp}
    apps_ = sum(x[5] for x in sp if x[5] is not None)
    gl_ = sum(x[6] for x in sp if x[6] is not None)
    longest = max(sp, key=lambda x: int(x[4] or TODAY[:4]) - int(x[3]))
    best = max(sp, key=lambda x: x[6] or 0)
    open_ = [x for x in sp if not x[4]]
    last = max(sp, key=lambda x: (x[4] or '9999', x[3]))
    lines = []
    if open_:
        lines.append(f'Зараз грає за {open_[-1][0]}' + (f' ({CC_UK.get(open_[-1][2]) or cname(open_[-1][2])})' if open_[-1][2] else '') + '.')
    else:
        lines.append(f'Останній клуб у даних: {last[0]} (до {last[4]}).')
    lines.append(f'Найдовше — {longest[0]}: {longest[3]}–{longest[4] or "дотепер"}.')
    if (best[6] or 0) >= 5:
        lines.append(f'Найбільше голів він забив за {best[0]}: {best[6]}.')
    chips = ''.join(f'<div><b>{a}</b><span>{b}</span></div>' for a, b in (
        (str(len(clubs)), plural(len(clubs), 'клуб', 'клуби', 'клубів') + ' у кар’єрі'), (num(apps_), 'матчів за клуби (де відомо)'), (num(gl_), 'голів за клуби (де відомо)')))
    card = (f'<div class="card sm"><div class="k-acc">Клубна кар’єра</div><div class="chips sm">{chips}</div><p class="story-p mt8">{e(" ".join(lines))}</p>'
            f'<div class="cr">{rows}</div><div class="cr-axis"><span>{y0}</span><span>{y1}</span></div>'
            '<p class="note">Клуби, роки, матчі й голи взято з Wikidata; для деяких періодів кількість матчів не вказана.</p></div>')
    return card, ' '.join(lines)


_EU_GQ = {}


def eu_q(art):
    """Wikidata qid of a player article: from the Wikidata lookup, else a national-team player with that English name."""
    return EU_PQ.get(art) or NTP_EN1().get(re.sub(r'\s*\([^)]*\)', '', art).strip()) or None
EU_SUMNAME = {'ucl': 'Кубок чемпіонів і Ліга чемпіонів', 'uel': 'Кубок УЄФА і Ліга Європи'}


def eu_goals_by_q():
    """Wikidata qid → [(code, season, date, scorer's club article, opponent article, stage)] for every listed cup goal."""
    if not _EU_GQ:
        for sk, comps in EU_ALL.items():
            for code, ms in comps.items():
                for m in ms:
                    for side, club, opp in ((m[9], m[3], m[4]), (m[10], m[4], m[3])):
                        for g in side or []:
                            if g[2] == 'og' or len(g) < 4 or not g[3]:
                                continue
                            q = eu_q(g[3])
                            if q:
                                _EU_GQ.setdefault(q, []).append((code, sk, m[0], club, opp, m[2]))
        _EU_GQ['_'] = []
    return _EU_GQ


UPLS = load('upl_scorers_wiki.json', {'seasons': {}})      # UPL top scorers 1992–2014/15 (fetch_upl_scorers.py)


def ntp_cups_card(q):
    """«Єврокубки й Кубок України» card on a player page: goals from the same match data as the cup pages."""
    gs = eu_goals_by_q().get(q, [])
    ups = [(sk, r) for sk, rows in UPLS['seasons'].items() for r in rows if eu_q(r[0]) == q]
    if not gs and not ups:
        return ''
    out = ''
    if gs:
        by = defaultdict(int)
        for code, sk, _d, club, _o, _st in gs:
            by[(sk, code, club)] += 1
        tot = defaultdict(int)
        for code, *_ in gs:
            tot[code] += 1
        head_ = ', '.join(f'{EU_SUMNAME.get(c, EU_META[c][1])}: {n}' for c, n in sorted(tot.items(), key=lambda kv: -kv[1]))
        rows = ''.join(f'<tr><td><a href="{eu_url(code, sk)}">{eu_lab(sk)}</a></td><td>{e(eu_name(code, sk))}</td><td>{eu_link(club, 16)}</td><td class="n b">{n}</td></tr>'
                       for (sk, code, club), n in sorted(by.items(), reverse=True))
        out += (f'<div class="card sm"><div class="k-acc">Голи в кубках ({len(gs)})</div><p class="note">{e(head_)}</p>'
                f'<div class="scroll"><table class="tbl res" data-page="8"><tbody>{rows}</tbody></table></div>'
                '<p class="note">Пораховано з протоколів матчів у статтях Вікіпедії; у старих сезонах авторів голів записано не всюди.</p></div>')
    if ups:
        rows = ''.join(f'<tr><td><a href="/league/upl/{slug_season(sk.replace("-", "/") if "-" in sk else sk)}/">{e(sk.replace("-", "/"))}</a></td>'
                       f'<td class="n b">{r[3]}</td><td class="n">{"🥇" if r is UPLS["seasons"][sk][0] or r[3] == UPLS["seasons"][sk][0][3] else ""}</td></tr>'
                       for sk, r in sorted(ups))
        out += (f'<div class="card sm"><div class="k-acc">У списку бомбардирів УПЛ</div><div class="scroll"><table class="tbl res"><tbody>{rows}</tbody></table></div>'
                '<p class="note">Голи за сезон у чемпіонаті України, за статтями сезонів у Вікіпедії.</p></div>')
    return out


def ntp_page(q):
    p = NTP[q]
    t = p['team']
    nm = ntp_name(p)
    age = ntp_age(p)
    caps, goals = p['caps'], p['goals']
    yrs = f'{p["from"]}–{p["to"] or "дотепер"}' if p['from'] else ''
    sub = ' · '.join(x for x in (f'збірна {cgen(t)}', p['pos'], f'{age} {plural(age, "рік", "роки", "років")}' if age else '') if x)
    hero = (f'<div class="ch-top">{ntp_avatar(p)}<div class="ch-t"><h1 class="h">{e(nm)}</h1><div class="sub">{e(sub)}</div></div></div>')
    gl = ntp_goals(p)
    chips = [(str(caps), f'{plural(caps, "матч", "матчі", "матчів")} за збірну'), (str(goals), f'{plural(goals, "гол", "голи", "голів")} за збірну')]
    if caps and goals:
        chips.append((dec(goals / caps, 2), 'гола за матч'))
    if yrs:
        chips.append((yrs, 'роки у збірній'))
    kv = [('Ім’я', p['uk'] or p['en']), ('Збірна', cname(t)), ('Амплуа', p['pos'] or '—'),
          ('Дата народження', day(p['born']) if p['born'] else '—'), ('Місце народження', p['bp'] or '—'),
          ('Зріст', f'{p["h"]} см' if p['h'] else '—'), ('Клуб', p['club'] + (f' ({CC_UK.get(p["cc"]) or cname(p["cc"])})' if p['cc'] else '') if p['club'] else '—')]
    if not p['club'] and p.get('career'):
        last = max((x for x in p['career'] if x[3]), key=lambda x: (x[4] or '9999', x[3]), default=None)
        if last:
            kv[-1] = ('Останній клуб', f'{last[0]} ({last[3]}–{last[4] or "…"})')
    prof = '<div class="card sm"><div class="k-acc">Профіль</div>' + ''.join(f'<div class="kv"><span>{e(a)}</span><b>{e(b)}</b></div>' for a, b in kv) + '</div>'
    story = [f'{nm} — {"колишній " if p["to"] else ""}гравець збірної {cgen(t)}' + (f', {p["pos"]}' if p['pos'] else '') + (f', {age} {plural(age, "рік", "роки", "років")}' if age else '') + '.']
    if caps:
        story.append(f'За збірну зіграв {caps} {plural(caps, "матч", "матчі", "матчів")} і забив {goals} {plural(goals, "гол", "голи", "голів")}' + (f' ({yrs}).' if yrs else '.'))
    if p['club']:
        story.append(f'Клуб — {p["club"]}' + (f' ({cname(p["cc"])})' if p['cc'] else '') + '.')
    gcard = ''
    if gl:
        opp = defaultdict(int)
        for m, mn, pen in gl:
            opp[nt_side(m, t)[2]] += 1
        fav = max(opp.items(), key=lambda kv: kv[1])
        rows = ''.join(f'<tr><td class="note nowrap">{nt_date(m[0])}</td><td>{nt_link(nt_side(m, t)[2])}</td><td class="n score">{m[3]}:{m[4]}</td>'
                       f'<td class="note">{e(mn)}’{" пен." if pen else ""}</td><td class="note hide-s">{e(tname(m[5]))}</td></tr>' for m, mn, pen in reversed(gl))
        story.append(f'Перший гол за збірну він забив {day(gl[0][0][0])} у ворота збірної {cgen(nt_side(gl[0][0], t)[2])}.' + (
            f' Найчастіше забивав збірній {cgen(fav[0])}: {fav[1]} {plural(fav[1], "гол", "голи", "голів")}.' if fav[1] >= 2 else ''))
        gcard = (f'<div class="card sm"><div class="k-acc">Голи за збірну в нашій базі ({len(gl)})</div><div class="scroll"><table class="tbl res" data-page="15"><tbody>{rows}</tbody></table></div>'
                 + (f'<p class="note">У базі матчів є не всі автори голів, тож тут {len(gl)} з {goals}.</p>' if goals and len(gl) < goals else '') + '</div>')
    ccard, cline = career_card(p)
    if cline:
        story.append(cline.split('.')[0] + '.')
    eucard = ntp_cups_card(q)
    mates = sorted((x for x in NTP.values() if x['team'] == t and x['q'] != q), key=lambda x: -x['caps'])[:12]
    mt = ''.join(f'<a href="{ntp_url(x["q"])}">{e(ntp_name(x))}<small>{x["caps"]} {plural(x["caps"], "матч", "матчі", "матчів")} · {x["goals"]} {plural(x["goals"], "гол", "голи", "голів")}</small></a>' for x in mates)
    o = lambda k, h: f'<div class="oi" style="order:{k}">{h}</div>' if h else ''
    body = (f'<section class="two ov-grid"><div class="col">'
            + o(1, f'<div class="card sm"><div class="k-acc">Коротко</div><div class="chips sm">' + ''.join(f'<div><b>{e(a)}</b><span>{e(b)}</span></div>' for a, b in chips)
                + f'</div><p class="story-p mt8">{e(" ".join(story))}</p><p class="note"><a href="{nt_url(t)}">Усе про збірну {e(cgen(t))} →</a></p></div>')
            + o(3, ccard) + o(4, eucard) + o(5, gcard) + '</div><div class="col">' + o(2, prof)
            + o(6, f'<div class="card sm"><div class="k-acc">Партнери по збірній</div><div class="pairs">{mt}</div></div>' if mt else '') + '</div></section>')
    qa = [(f'За яку збірну {"грав" if p["to"] else "грає"} {nm}?', f'За збірну {cgen(t)}' + (f', {p["pos"]}' if p['pos'] else '') + (f', {yrs}.' if yrs else '.'))]
    if caps:
        qa.append((f'Скільки матчів за збірну зіграв {nm}?', f'{caps} {plural(caps, "матч", "матчі", "матчів")}, {goals} {plural(goals, "гол", "голи", "голів")}' + (f' ({yrs}).' if yrs else '.')))
    if age and age >= 18:
        qa.append((f'Скільки років {nm}?', f'{age} {plural(age, "рік", "роки", "років")} (народився {day(p["born"])}' + (f', {p["bp"]}).' if p['bp'] else ').')))
    if p['club']:
        qa.append((f'За який клуб грає {nm}?', f'{p["club"]}' + (f' ({cname(p["cc"])}).' if p['cc'] else '.')))
    u = ntp_url(q)
    idx = t == NT and caps >= 25          # wave 1: Ukraine's established players only
    pg = [head(f'{nm}: збірна {cgen(t)}, матчі, голи, профіль | WhatIfSpot',
               f'{nm} — {p["pos"] or "гравець"} збірної {cgen(t)}: {caps} матчів і {goals} голів за збірну' + (f', {age} років' if age else '') + (f', клуб — {p["club"]}' if p['club'] else '') + '.', u, idx),
          crumbs(('Збірні', '/zbirni/'), (cname(t), nt_url(t)), (nm, None)), tabbed(hero, [('x', '', body)], None), qa_block(qa),
          ld({'@context': 'https://schema.org', '@type': 'Person', 'name': nm, 'birthDate': p['born'] or None, 'nationality': cname(t),
              'memberOf': {'@type': 'SportsTeam', 'name': f'Збірна {cgen(t)} з футболу'}, 'sameAs': f'https://www.wikidata.org/wiki/{q}'}),
          foot()]
    return u, idx, '\n'.join(pg)


def ntp_team_block(t):
    ps = sorted((x for x in NTP.values() if x['team'] == t), key=lambda x: (-x['caps'], ntp_name(x)))
    if not ps:
        return ''
    act = [x for x in ps if not x['to']]
    tile = lambda x: (f'<a href="{ntp_url(x["q"])}">{e(ntp_name(x))}<small>{e(x["pos"] or "")}{" · " if x["pos"] else ""}{x["caps"]} {plural(x["caps"], "матч", "матчі", "матчів")} · '
                      f'{x["goals"]} {plural(x["goals"], "гол", "голи", "голів")}</small></a>')
    return ((f'<section class="card"><h2 class="h">Гравці збірної зараз</h2><div class="pairs" data-page="24">{"".join(tile(x) for x in act)}</div></section>' if act else '')
            + f'<section class="card"><h2 class="h">Усі гравці з 1992 року</h2><div class="pairs" data-page="30">{"".join(tile(x) for x in ps)}</div>'
            '<p class="note">Дані про гравців — Wikidata (CC0): матчі й голи за збірну, роки, амплуа, клуб.</p></section>')


# ---------- foreign leagues (first: England): /liha/<country>/, /liha/<country>/<yyyy-yy>/, /klub/<id>/, /klub/<a>-vs-<b>/ ----------
# History: schochastics/football-data archive (data/leagues/<code>.json); fresh seasons: openfootball + football-data.co.uk.
LG_CODES = ['eng', 'esp', 'ita', 'ger', 'fra']
LG = {}
for _lgcode in LG_CODES:
    _lgcfg = load(f'leagues/{_lgcode}_teams.json', {})
    if not _lgcfg:
        continue
    _lgarch = load(f'leagues/{_lgcode}.json', {}).get('matches', [])
    _lgfr = load(f'leagues/{_lgcode}_fresh.json', {})
    _lgcut = '2025-07-01'
    _lgms = [m[:5] for m in _lgarch if m[0] < _lgcut] + [m[:5] for m in _lgfr.get('matches', []) if m[0] >= _lgcut]
    # kick-off times come in local time (UK for England, CET for the rest); we show Kyiv time like everywhere else (+2 / +1 h all year)
    _lgfx = [[f[0], (f'{(int(f[1][:2]) + (2 if _lgcode == "eng" else 1)) % 24:02d}{f[1][2:]}' if re.match(r'^\d\d:\d\d$', f[1] or '') else f[1])] + f[2:]
             for f in _lgfr.get('fixtures', []) if f[0] >= shift(TODAY, -3)]
    _lgdone = {(m[1], m[2], m[0][:7]) for m in _lgms}
    _lgfx = [f for f in _lgfx if (f[2], f[3], f[0][:7]) not in _lgdone]
    LG[_lgcode] = {'cfg': _lgcfg, 'matches': sorted(_lgms), 'fixtures': sorted(_lgfx), 'facts': load(f'leagues/{_lgcode}_facts.json', {}), 'stats': _lgfr.get('stats', {}),
                 'updated': _lgfr.get('updated', ''),
                 'rounds': {(m[0], m[1], m[2]): m[5] for m in _lgfr.get('matches', []) if len(m) > 5 and m[5]}}
    # results from the CSV carry no round: the club's n-th league game of the season is round n (the larger of the two clubs)
    _cnt = defaultdict(int)
    for m in LG[_lgcode]['matches']:
        if m[0] < _lgcut:
            continue
        y = m[0][:4] if m[0][5:7] >= '07' else str(int(m[0][:4]) - 1)
        _cnt[(y, m[1])] += 1
        _cnt[(y, m[2])] += 1
        LG[_lgcode]['rounds'].setdefault((m[0], m[1], m[2]), max(_cnt[(y, m[1])], _cnt[(y, m[2])]))
LG_TEAM = {t: c for c, L in LG.items() for t in L['cfg']['teams']}           # club id → league code
LG_BY_QID = {L['cfg']['teams'][t].get('qid'): t for c, L in LG.items() for t in L['cfg']['teams'] if L['cfg']['teams'][t].get('qid')}
LG_COUNTRY = {'eng': ('Англія', 'England', 'gb-eng'), 'esp': ('Іспанія', 'Spain', 'es'), 'ita': ('Італія', 'Italy', 'it'),
              'ger': ('Німеччина', 'Germany', 'de'), 'fra': ('Франція', 'France', 'fr')}
# names of each league in the cases Ukrainian needs, the first season we cover, the story slug prefix, whether club pages are indexed
LGM = {
    'eng': {'nom': 'Прем’єр-ліга', 'gen': 'Прем’єр-ліги', 'loc': 'Прем’єр-лізі', 'acc': 'Прем’єр-лігу', 'long': 'Прем’єр-ліги Англії', 'short': 'АПЛ',
            'full': 'Англійська Прем’єр-ліга', 'since': 1992, 'slug': 'apl', 'clubs_open': True},
    'esp': {'nom': 'Ла Ліга', 'gen': 'Ла Ліги', 'loc': 'Ла Лізі', 'acc': 'Ла Лігу', 'long': 'Ла Ліги Іспанії', 'short': 'Ла Ліга',
            'full': 'Іспанська Ла Ліга', 'since': 1995, 'slug': 'laliga', 'clubs_open': False},
    'ita': {'nom': 'Серія A', 'gen': 'Серії A', 'loc': 'Серії A', 'acc': 'Серію A', 'long': 'Серії A Італії', 'short': 'Серія A',
            'full': 'Італійська Серія A', 'since': 1995, 'slug': 'seriia-a', 'clubs_open': False},
    'ger': {'nom': 'Бундесліга', 'gen': 'Бундесліги', 'loc': 'Бундеслізі', 'acc': 'Бундеслігу', 'long': 'Бундесліги Німеччини', 'short': 'Бундесліга',
            'full': 'Німецька Бундесліга', 'since': 1995, 'slug': 'bundesliga', 'clubs_open': False},
    'fra': {'nom': 'Ліга 1', 'gen': 'Ліги 1', 'loc': 'Лізі 1', 'acc': 'Лігу 1', 'long': 'Ліги 1 Франції', 'short': 'Ліга 1',
            'full': 'Французька Ліга 1', 'since': 1995, 'slug': 'liha-1', 'clubs_open': False},
}


def lgn(c, f='nom'):
    return LGM[c][f]


def lgs(c, lab=False):
    y = LGM[c]['since']
    return f'{y}/{str(y + 1)[2:]}' if lab else str(y)


def lg_season(d):
    y = int(d[:4]) if d[5:7] >= '07' else int(d[:4]) - 1
    return f'{y}/{str(y + 1)[2:]}'


def lg_slug_season(lab):
    return lab.replace('/', '-')


def lg_name(t):
    return LG[LG_TEAM[t]]['cfg']['teams'][t]['uk']


def lg_url(t):
    return f'/klub/{t}/'


def lg_league_url(code, lab=None):
    s = LG[code]['cfg']['slug']
    return f'/liha/{s}/' + (f'{lg_slug_season(lab)}/' if lab else '')


def _lum(hx):
    r, g, b = (int(hx[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


KIT_AB = {'psg': 'ПСЖ'}          # abbreviations fans use, where the rule below gives something odd


def kit_ab(t, nm):
    """Short name on the badge: two words → their initials («Реал Мадрид» РМ, «Манчестер Юнайтед» МЮ),
    one word → its first three letters like TV graphics («Барселона» БАР, «Ліверпуль» ЛІВ, «Ювентус» ЮВЕ)."""
    if t in KIT_AB:
        return KIT_AB[t]
    w = [x for x in re.split(r'[\s-]+', nm) if x and not x[0].isdigit() and x[0] not in '(«']
    if len(w) > 1 and w[1][0].isalpha() and w[1][0].isupper():
        return (w[0][0] + w[1][0]).upper()
    return w[0][:3].upper()


def lg_kit_svg(t, small=False):
    """A shield in the club's kit colours with a short name — our own simple badge, not the club's crest (a trademark).
    small=True: no letters (dist/kits/s/) for badges of 20 px and less, where letters turn into a smudge."""
    cfg = LG[LG_TEAM[t]]['cfg']['teams'][t]
    c1, c2, pat = cfg.get('kit') or ('#3A4A5C', '#FFFFFF', 'solid')
    nm = cfg['uk']
    ini = kit_ab(t, nm)
    shield = 'M50 3 L95 15 V52 C95 80 75 99 50 109 C25 99 5 80 5 52 V15 Z'
    fill = {
        'stripes': ''.join(f'<rect x="{x}" y="0" width="12" height="112" fill="{c2}"/>' for x in (14, 38, 62, 86)),
        'hoops': ''.join(f'<rect x="0" y="{y}" width="100" height="12" fill="{c2}"/>' for y in (18, 42, 66, 90)),
        'halves': f'<rect x="50" y="0" width="50" height="112" fill="{c2}"/>',
        'sleeves': f'<rect x="0" y="0" width="100" height="30" fill="{c2}"/>',
        'band': f'<path d="M-10 30 L30 -10 L110 70 L70 110 Z" fill="{c2}" transform="rotate(0)" opacity=".95"/>',
        'solid': f'<rect x="0" y="86" width="100" height="10" fill="{c2}"/>',
    }.get(pat, '')
    tc = '#0B0E13' if _lum(c1) > .6 else '#FFFFFF'
    sc = '#FFFFFF' if tc == '#0B0E13' else '#0B0E13'
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 112"><defs><clipPath id="s"><path d="{shield}"/></clipPath></defs>'
            f'<g clip-path="url(#s)"><rect width="100" height="112" fill="{c1}"/>{fill}</g>'
            f'<path d="{shield}" fill="none" stroke="rgba(255,255,255,.55)" stroke-width="{5 if small else 3}"/>')
    if small:
        return head + '</svg>'
    fs = 27 if len(ini) <= 2 else 19
    return (head + f'<circle cx="50" cy="56" r="27" fill="{c1}" stroke="{c2}" stroke-width="3"/>'
            f'<text x="50" y="{56 + fs * .36:.0f}" text-anchor="middle" font-family="Inter,Arial,sans-serif" font-weight="800" font-size="{fs}" fill="{tc}" '
            f'stroke="{sc}" stroke-width="0.6" letter-spacing="-.5">{e(ini)}</text></svg>')


def lg_badge(t, size=20):
    """Club crest (owner 21.12: real crests): src/crests/<id>.png 192 px, src/crests/s/<id>.png 48 px for small badges
    (scripts/fetch_crests.py; clubs without a crest get our kit-colour shield in the same files)."""
    if (ROOT / f'src/crests/{t}.png').exists():
        return f'<img class="kitb" src="/crests/{"s/" if size <= 24 else ""}{t}.png" width="{size}" height="{size}" alt="" loading="lazy">'
    return f'<img class="kitb" src="/kits/{"s/" if size <= 20 else ""}{t}.svg" width="{size}" height="{round(size * 1.12)}" alt="" loading="lazy">'


def lg_link(t, badge=True):
    return f'<a class="lgl" href="{lg_url(t)}">{lg_badge(t, 18) if badge else ""}{e(lg_name(t))}</a>'


_LGT = {}


def lg_table(code, lab, upto=None):
    """[[team, P, W, D, L, GF, GA, Pts]] sorted by points, goal difference, goals scored (3 points a win)."""
    key = (code, lab, upto)
    if key in _LGT:
        return _LGT[key]
    tb = {}
    for d, h, a, gh, ga in LG[code]['matches']:
        if lg_season(d) != lab or (upto and d > upto):
            continue
        for t, f, g in ((h, gh, ga), (a, ga, gh)):
            r = tb.setdefault(t, [t, 0, 0, 0, 0, 0, 0, 0])
            r[1] += 1
            r[5] += f
            r[6] += g
            if f > g:
                r[2] += 1
                r[7] += 3
            elif f == g:
                r[3] += 1
                r[7] += 1
            else:
                r[4] += 1
    rows = sorted(tb.values(), key=lambda r: (-r[7], -(r[5] - r[6]), -r[5], lg_name(r[0])))
    _LGT[key] = rows
    return rows


_LGS = {}


def lg_seasons(code):
    if code not in _LGS:                 # called thousands of times: the match list never changes during a build
        _LGS[code] = sorted({lg_season(m[0]) for m in LG[code]['matches']})
    return list(_LGS[code])


def lg_cur(code):
    s = lg_seasons(code)
    return s[-1] if s else None


def lg_table_html(code, lab, rows, compact=False, hl=()):
    n = len(rows)
    body = ''
    for i, r in enumerate(rows, 1):
        zone = ' z-top' if i <= 4 else ' z-bot' if i > n - 3 and n >= 18 else ''
        body += (f'<tr class="{"hl" if r[0] in hl else ""}{zone}" data-t="{r[0]}"><td class="n pos">{i}</td><td>{lg_link(r[0])}</td><td class="n">{r[1]}</td>'
                 + ('' if compact else f'<td class="n hide-s">{r[2]}</td><td class="n hide-s">{r[3]}</td><td class="n hide-s">{r[4]}</td>')
                 + f'<td class="n hide-s">{r[5]}:{r[6]}</td><td class="n">{f"{r[5] - r[6]:+d}" if r[5] != r[6] else "0"}</td><td class="n b">{r[7]}</td></tr>')
    head_ = ('<tr><th class="n">#</th><th>Клуб</th><th class="n">І</th>' + ('' if compact else '<th class="n hide-s">В</th><th class="n hide-s">Н</th><th class="n hide-s">П</th>')
             + '<th class="n hide-s">М’ячі</th><th class="n">РМ</th><th class="n">О</th></tr>')
    tag = live_tag(code, 'all', 'pos,team,p' + ('' if compact else ',w,d,l') + ',gfga,gd,pts') if lab == lg_cur(code) else ''
    return f'<div class="scroll"><table class="tbl lgt"{tag}><thead>{head_}</thead><tbody>{body}</tbody></table></div>'


_LB = {}


def live_built(code):
    """«last result date#number of results» of the current season at build time — the browser recounts only if the bot has newer."""
    if code not in _LB:
        ms = live_ms(code)
        _LB[code] = f'{ms[-1][0] if ms else ""}#{len(ms)}'
    return _LB[code]


def live_ms(code):
    if code == 'upl':
        return sorted(m[:5] for m in DATA['matches'] if m[5] == 'upl' and season_of(m[0], 'upl')[0] == CUR and m[3] is not None)
    cur = lg_cur(code)
    return sorted(m[:5] for m in LG[code]['matches'] if lg_season(m[0]) == cur)


def live_tag(code, side, cols):
    """Marks a current-season table for the browser (src/search.js wisTables): it recounts it from data/tables.json, which the
    bot commits twice a day, so the table is fresh between the weekly deploys."""
    return f' data-tbl="{code}|{side}" data-cols="{cols}" data-built="{e(live_built(code))}"'


def lg_row(m, t=None):
    d, h, a, gh, ga = m
    cls = ''
    if t:
        f, g = (gh, ga) if h == t else (ga, gh)
        cls = ' class="rW"' if f > g else ' class="rL"' if f < g else ' class="rD"'
    u = lg_match_url(d, h, a) or lg_h2h_url(h, a)
    sc = f'<a href="{u}">{gh}:{ga}</a>' if u else f'{gh}:{ga}'
    return f'<tr{cls} data-k="{d}|{h}|{a}"><td class="note nowrap">{e(day(d))}</td><td class="r">{lg_link(h)}</td><td class="n score">{sc}</td><td>{lg_link(a)}</td></tr>'


def lg_fix_row(f):
    d, tm, h, a, rnd = f
    u = lg_match_url(d, h, a)
    mid = f'<a href="{u}">—</a>' if u else '—'
    return f'<tr data-k="{d}|{h}|{a}"><td class="note nowrap">{e(day(d))}{" · " + e(tm) if tm else ""}</td><td class="r">{lg_link(h)}</td><td class="n note">{mid}</td><td>{lg_link(a)}</td></tr>'


def lg_team_ms(t):
    return [m for m in LG[LG_TEAM[t]]['matches'] if t in (m[1], m[2])]


def lg_res(m, t):
    f, g = (m[3], m[4]) if m[1] == t else (m[4], m[3])
    return 'W' if f > g else 'L' if f < g else 'D'


def lg_pair_ms(a, b):
    return [m for m in lg_team_ms(a) if b in (m[1], m[2])]


LG_PAIR_MIN = 10


def lg_h2h_url(a, b):
    if LG_TEAM.get(a) != LG_TEAM.get(b) or not a or not b:
        return None
    if len(lg_pair_ms(a, b)) < LG_PAIR_MIN:
        return None
    a, b = sorted((a, b))
    return f'/klub/{a}-vs-{b}/'


def lg_places(t):
    """{season: place} for every season the club played in the league."""
    code = LG_TEAM[t]
    out = {}
    for lab in lg_seasons(code):
        rows = lg_table(code, lab)
        for i, r in enumerate(rows, 1):
            if r[0] == t:
                out[lab] = (i, r, len(rows))
    return out


def lg_champions(code):
    out = []
    cur = lg_cur(code)
    for lab in lg_seasons(code):
        rows = lg_table(code, lab)
        if rows and lab != cur:
            out.append((lab, rows[0][0], rows[0][7]))
    return out


def lg_form(t, n=5):
    ms = lg_team_ms(t)[-n:]
    return form_html([(lg_res(m, t), f'{day(m[0])}: {lg_name(m[2] if m[1] == t else m[1])} {m[3]}:{m[4]}', f'{m[3]}:{m[4]}') for m in ms])


def lg_places_chart(t, places):
    """Place in every season as a bar strip (taller = higher place)."""
    labs = list(places)
    if len(labs) < 2:
        return ''
    W, H = 440, 120
    bw = (W - 10) / len(labs)
    out = []
    for i, lab in enumerate(labs):
        p, r, n = places[lab]
        h = (n - p + 1) / n * (H - 26)
        col = C_GOOD if p == 1 else '#7BA5F0' if p <= 4 else C_BAD if p > n - 3 else C_MID
        out.append(f'<rect class="hit" x="{5 + i * bw + 1:.1f}" y="{H - 16 - h:.1f}" width="{max(bw - 2, 2):.1f}" height="{h:.1f}" rx="2" fill="{col}"><title>{lab}: {p}-е місце, {r[7]} очок</title></rect>')
    out.append(f'<text x="5" y="{H - 2}" class="cs">{labs[0]}</text><text x="{W - 5}" y="{H - 2}" text-anchor="end" class="cs">{labs[-1]}</text>')
    return (f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" aria-label="Місця {e(lg_name(t))} по сезонах">' + ''.join(out) + '</svg>'
            f'<div class="legend"><span><i style="background:{C_GOOD}"></i>чемпіон</span><span><i style="background:#7BA5F0"></i>топ-4</span><span><i style="background:{C_BAD}"></i>виліт</span></div>')


def lg_club_players(t):
    """National team players whose club career (Wikidata) includes this club."""
    q = LG[LG_TEAM[t]]['cfg']['teams'][t].get('qid')
    if not q:
        return []
    out = []
    for p in NTP.values():
        for sp in p.get('career') or []:
            if sp[1] == q:
                out.append((p, sp))
                break
    return sorted(out, key=lambda x: (-(x[1][5] or 0), -x[0]['caps']))


# ---------- foreign-league club analytics: the same overview as UPL clubs, from results only ----------
# (no match reports here, so no goal minutes: everything below comes from scores and the computed table)
LG_METRICS = {k: METRICS[k] for k in ('gf', 'ga', 'home', 'away', 'cs', 'top', 'bottom')}
_LGM = {}


def lg_short(t):
    return lg_name(t)


def lg_season_ms(t):
    code = LG_TEAM[t]
    cur = lg_cur(code)
    return [m for m in lg_team_ms(t) if lg_season(m[0]) == cur]


def lg_metrics(code):
    """({team: {metric: value}}, {team: {metric: rank}}, number of clubs) for the current season of a league."""
    if code in _LGM:
        return _LGM[code]
    cur = lg_cur(code)
    rows = lg_table(code, cur)
    half = len(rows) // 2
    pos = {r[0]: i for i, r in enumerate(rows, 1)}
    pts = lambda f, a: 3 if f > a else 1 if f == a else 0
    vals = {}
    for r in rows:
        t = r[0]
        ms = lg_season_ms(t)
        if len(ms) < 5:
            continue
        sides = [gfga(m, t) for m in ms]
        v = {'gf': sum(x for x, _ in sides) / len(ms), 'ga': sum(y for _, y in sides) / len(ms), 'cs': sum(1 for _, y in sides if y == 0)}
        hm, am = [m for m in ms if m[1] == t], [m for m in ms if m[2] == t]
        if hm:
            v['home'] = sum(pts(m[3], m[4]) for m in hm) / len(hm)
        if am:
            v['away'] = sum(pts(m[4], m[3]) for m in am) / len(am)
        for key, inside in (('top', lambda o: pos.get(o, 99) <= half), ('bottom', lambda o: pos.get(o, 0) > half)):
            mm = [m for m in ms if inside(m[2] if m[1] == t else m[1])]
            if len(mm) >= 3:
                v[key] = sum(pts(*gfga(m, t)) for m in mm) / len(mm)
        vals[t] = v
    ranks = {t: {} for t in vals}
    for k, (better, *_r) in LG_METRICS.items():
        have = [t for t in vals if k in vals[t]]
        for t in have:
            ranks[t][k] = 1 + sum(1 for x in have if (vals[x][k] > vals[t][k] if better == 'hi' else vals[x][k] < vals[t][k]))
    _LGM[code] = (vals, ranks, len(vals), half)
    return _LGM[code]


def lg_strengths(t, k=3):
    vals, ranks, n, half = lg_metrics(LG_TEAM[t])
    if t not in vals:
        return [], []
    good, bad = [], []
    for key, (better, st, wk, fmt) in LG_METRICS.items():
        if key not in ranks[t]:
            continue
        r, v = ranks[t][key], vals[t][key]
        st = st.replace('першої вісімки', 'першої половини таблиці').replace('другої вісімки', 'другої половини таблиці')
        wk = wk.replace('першої вісімки', 'першої половини таблиці').replace('другої вісімки', 'другої половини таблиці')
        if r <= 3:
            good.append((r, st.format(v=fmt(v)) + f' — {rank_word(r, n, True)}.'))
        elif r >= n - 2:
            bad.append((n - r, wk.format(v=fmt(v)) + f', це {rank_word(r, n, False)}.'))
    good.sort()
    bad.sort()
    return [x[1] for x in good[:k]], [x[1] for x in bad[:k]]


def lg_strengths_card(t):
    g, b = lg_strengths(t)
    if not g and not b:
        return ''
    li = lambda xs, cls: ''.join(f'<li class="{cls}">{e(x)}</li>' for x in xs)
    return ('<div class="card sm"><div class="k-acc">Сильні сторони і слабкі місця</div><ul class="sw">' + li(g, 'plus') + li(b, 'minus')
            + f'</ul><p class="note">Порівняння з усіма клубами {lgn(LG_TEAM[t], "gen")} цього сезону.</p></div>')


def lg_state(t):
    code = LG_TEAM[t]
    rows = lg_table(code, lg_cur(code))
    i = next((k for k, r in enumerate(rows) if r[0] == t), None)
    if i is None:
        return None
    return rows, i


def lg_state_card(t):
    st = lg_state(t)
    if not st:
        return ''
    rows, i = st
    P, Pts = rows[i][1], rows[i][7]
    pace = round(Pts / P * (len(rows) - 1) * 2) if P else 0
    chips = [(f'{i + 1}-е', 'місце в таблиці'), (str(Pts), f'{plural(Pts, "очко", "очки", "очок")} за {P} {plural(P, "матч", "матчі", "матчів")}'),
             (f'≈{pace}', f'{plural(pace, "очко", "очки", "очок")} у фіналі сезону при такому темпі')]
    if i > 0:
        d = rows[i - 1][7] - Pts
        chips.append((str(d) if d else '=', f'{plural(d, "очко", "очки", "очок")} до {i}-го місця' if d else f'стільки ж очок, як у {i}-го місця'))
    if i < len(rows) - 1:
        d = Pts - rows[i + 1][7]
        chips.append((f'+{d}' if d else '=', f'відрив від {i + 2}-го місця' if d else f'стільки ж очок, як у {i + 2}-го місця'))
    return ('<div class="card sm"><div class="k-acc">Де команда зараз</div><div class="chips sm">'
            + ''.join(f'<div><b>{e(a)}</b><span>{e(b)}</span></div>' for a, b in chips) + '</div></div>')


def lg_sub(t):
    """Hero line: «3-е місце в АПЛ 2026/27 · 25 очок · на 6 очок позаду лідера»."""
    st = lg_state(t)
    if not st:
        return ''
    rows, i = st
    Pts = rows[i][7]
    tail = (f'на {rows[0][7] - Pts} {plural(rows[0][7] - Pts, "очко", "очки", "очок")} позаду лідера' if i else
            (f'відрив {Pts - rows[1][7]} {plural(Pts - rows[1][7], "очко", "очки", "очок")}' if Pts > rows[1][7] else 'лідер за додатковими показниками'))
    return f'{i + 1}-е місце в {lgn(LG_TEAM[t], "loc")} {lg_cur(LG_TEAM[t])} · {Pts} {plural(Pts, "очко", "очки", "очок")} · {tail}'


def lg_streak(t):
    """The longest current run worth saying: wins, unbeaten, without a win, defeats."""
    ms = lg_team_ms(t)
    if not ms:
        return None
    rs = [lg_res(m, t) for m in reversed(ms)]
    nm = lg_name(t)
    for test, txt in ((lambda r: r == 'W', 'виграє {n}-й матч поспіль'), (lambda r: r != 'L', 'без поразок {n} матчів поспіль'),
                      (lambda r: r == 'L', 'програє {n}-й матч поспіль'), (lambda r: r != 'W', 'без перемог {n} матчів поспіль')):
        n = 0
        for r in rs:
            if not test(r):
                break
            n += 1
        if n >= 3:
            return f'«{nm}» {txt.format(n=n)}.'
    return None


def lg_matchup(t, o, home):
    vals, ranks, n, half = lg_metrics(LG_TEAM[t])
    if t not in vals or o not in vals:
        return []
    out = []
    for a, b in ((t, o), (o, t)):
        if ranks[a].get('gf', 99) <= 4 and ranks[b].get('ga', 0) >= n - 3:
            out.append((ranks[a]['gf'] + n - ranks[b]['ga'], f'Атака «{lg_name(a)}» ({dec(vals[a]["gf"], 1)} гола за матч, {rank_word(ranks[a]["gf"], n, True)}) '
                                                              f'проти оборони «{lg_name(b)}», яка пропускає {dec(vals[b]["ga"], 1)} за матч.'))
        if ranks[a].get('ga', 99) <= 4 and ranks[b].get('gf', 0) >= n - 3:
            out.append((ranks[a]['ga'] + n - ranks[b]['gf'], f'Оборона «{lg_name(a)}» (лише {dec(vals[a]["ga"], 1)} пропущеного за матч) проти атаки «{lg_name(b)}», '
                                                              f'яка забиває {dec(vals[b]["gf"], 1)} за матч.'))
    h, a = (t, o) if home else (o, t)
    if 'home' in vals[h] and 'away' in vals[a] and abs(vals[h]['home'] - vals[a]['away']) >= .6:
        out.append((5, f'«{lg_name(h)}» удома набирає {dec(vals[h]["home"], 1)} очка за матч, «{lg_name(a)}» на виїзді {dec(vals[a]["away"], 1)}.'))
    pm = lg_pair_ms(t, o)
    if len(pm) >= 6:
        w = sum(1 for m in pm if lg_res(m, t) == 'W')
        d_ = sum(1 for m in pm if lg_res(m, t) == 'D')
        out.append((6, f'Очні матчі з {lgs(LG_TEAM[t])}: {w} {plural(w, "перемога", "перемоги", "перемог")} «{lg_name(t)}», {d_} {plural(d_, "нічия", "нічиї", "нічиїх")}, '
                       f'{len(pm) - w - d_} {plural(len(pm) - w - d_, "поразка", "поразки", "поразок")}.'))
    out.sort()
    return [x[1] for x in out[:3]]


def lg_base(code, key):
    """League-wide rate of a scenario over the last two seasons."""
    ck = (code, key)
    if ck not in _BASE:
        labs = set(lg_seasons(code)[-2:])
        ms = [m for m in LG[code]['matches'] if lg_season(m[0]) in labs]
        fn = next(s[2] for s in SCEN if (s[0], s[1]) == key)
        _BASE[ck] = (sum(fn(m[3], m[4]) for m in ms) + sum(fn(m[4], m[3]) for m in ms)) / (2 * len(ms)) if ms else .5
    return _BASE[ck]


def lg_dots(ms, t, fn):
    return '<div class="dots" aria-hidden="true">' + ''.join(
        f'<i class="{"on" if fn(*gfga(m, t)) else "off"}" title="{e(day(m[0]))}: {e(lg_name(m[1]))} {m[3]}:{m[4]} {e(lg_name(m[2]))}"></i>' for m in ms) + '</div>'


def lg_patterns(t, n=10, where=None, top=2):
    ms = lg_team_ms(t)
    if where == 'home':
        ms = [m for m in ms if m[1] == t]
    elif where == 'away':
        ms = [m for m in ms if m[2] == t]
    ms = ms[-n:]
    if len(ms) < 6:
        return []
    code = LG_TEAM[t]
    out = []
    for g, k, fn, txt in SCEN:
        hits = sum(1 for m in ms if fn(*gfga(m, t)))
        r = hits / len(ms)
        lift = r - lg_base(code, (g, k))
        if r >= .7 and lift >= .12:
            out.append((r + lift, g, hits, len(ms), txt.replace('{c}', f'«{lg_name(t)}»'), (g, k), fn))
    out.sort(key=lambda x: -x[0])
    picked, used = [], set()
    for _s, g, hits, nn, txt, key, fn in out:
        if g in used:
            continue
        used.add(g)
        picked.append((hits, nn, txt, key, lg_dots(ms, t, fn)))
        if len(picked) == top:
            break
    return picked


def lg_patterns_card(t):
    items, keys = [], set()
    for where, n in ((None, 10), ('home', 8), ('away', 8)):
        for hits, nn, txt, key, dots in lg_patterns(t, n, where):
            if key[0] in keys and not (where and hits == nn and key not in keys):
                continue
            keys |= {key[0], key}
            items.append((f'{hits} з {nn}', f'{_where_txt(where, nn, lgn(LG_TEAM[t], "loc"))}: {txt}.', 'good' if hits == nn else 'neutral', dots))
    if not items:
        return ''
    rows = ''.join(f'<div class="prow"><b class="{c}">{e(a)}</b><div><p>{e(b)}</p>{d_}</div></div>' for a, b, c, d_ in items[:4])
    return ('<div class="card sm"><div class="k-acc">Що повторюється найчастіше</div>' + rows
            + '<p class="note">Кожна точка позначає один матч, найсвіжіший праворуч. Зелена точка означає, що сценарій справдився. Підсумок минулих ігор, не прогноз.</p></div>')


def lg_fixture_pattern(h, a):
    hm = [m for m in lg_team_ms(h) if m[1] == h][-8:]
    am = [m for m in lg_team_ms(a) if m[2] == a][-8:]
    if len(hm) < 5 or len(am) < 5:
        return None
    best = None
    for g, k, fn, txt in SCEN:
        if g not in ('tot', 'btts'):
            continue
        x = sum(1 for m in hm if fn(m[3], m[4]))
        y = sum(1 for m in am if fn(m[3], m[4]))
        r = (x + y) / (len(hm) + len(am))
        if r < .7 or min(x / len(hm), y / len(am)) < .6:
            continue
        sc = r - lg_base(LG_TEAM[h], (g, k))
        if sc >= .1 and (not best or sc > best[0]):
            best = (sc, x, len(hm), y, len(am), txt)
    if not best:
        return None
    _, x, n1, y, n2, txt = best
    return f'Найчастіший сценарій: {txt}. Так було в {x} з {n1} останніх домашніх матчів «{lg_name(h)}» і в {y} з {n2} останніх виїзних матчів «{lg_name(a)}».'


def lg_next_card(t):
    code = LG_TEAM[t]
    nx = [f for f in LG[code]['fixtures'] if t in (f[2], f[3]) and f[0] >= TODAY]
    if not nx:
        return ''
    d, tm, h, a, rnd = nx[0]
    o = a if h == t else h
    st = lg_state(t)
    pos = {r[0]: i for i, r in enumerate(st[0], 1)} if st else {}
    ins = lg_streak(t) or lg_streak(o) or (f'{pos[h]}-е місце проти {pos[a]}-го.' if h in pos and a in pos else '')
    u = lg_h2h_url(h, a)
    mu = lg_matchup(t, o, h == t)
    fp = lg_fixture_pattern(h, a)
    return (f'<div class="card now" data-lgnext="{code}|{t}|{d}|{h}|{a}"><div class="k-acc">Наступний матч</div><div class="nm2"><div>{lg_badge(h, 26)}<b>{e(lg_name(h))}</b></div>'
            f'<div>{lg_badge(a, 26)}<b>{e(lg_name(a))}</b></div></div>'
            f'<div class="note">{e(when(d, tm))} · {"вдома" if h == t else "у гостях"}' + (f' · {rnd}-й тур' if rnd else '') + '</div>'
            + (f'<p>{e(ins)}</p>' if ins else '')
            + (('<h3 class="h3 mt8">На що звернути увагу</h3><ul class="sw">' + ''.join(f'<li>{e(x)}</li>' for x in mu) + '</ul>') if mu else '')
            + (f'<p class="note">{e(fp)}</p>' if fp else '')
            + (f'<p><a href="{u}">Історія зустрічей →</a></p>' if u else '') + '</div>')


def lg_form_card(t):
    ms = lg_team_ms(t)[-5:]
    if not ms:
        return ''
    rs = [lg_res(m, t) for m in ms]
    w, d_ = rs.count('W'), rs.count('D')
    l_ = len(rs) - w - d_
    return (f'<div class="card now"><div class="k-acc">Форма: останні {len(ms)} матчів</div><div class="big-form">{lg_form(t)}</div>'
            f'<p>{w} {plural(w, "перемога", "перемоги", "перемог")}, {d_} {plural(d_, "нічия", "нічиї", "нічиїх")}, {l_} {plural(l_, "поразка", "поразки", "поразок")}. '
            'Найсвіжіший матч праворуч. Натисніть на рахунок, щоб побачити суперника.</p></div>')



# ---------- foreign-league stories: a report for every match, a preview of every round, the form table after it ----------
# Written from results only, fixed by their date (numbers only from before the publication date), like the UPL stories.
LG_NEWS_FROM = '2026-12-01'
# leagues added later start their stories later: a handful at once, then a few a day (slow growth for the index)
LG_START = {'esp': '2026-12-12', 'ita': '2026-12-12', 'ger': '2026-12-12', 'fra': '2026-12-12'}


def lg_from(code, base):
    return max(base, LG_START.get(code, base))
LG_LONG = {c: LGM[c]['long'] for c in LGM}
LG_SHORT = {c: ('АПЛ' if c == 'eng' else LGM[c]['gen']) for c in LGM}      # used after «тур», «таблиця», «історії»


def lg_q(t):
    return f'«{lg_name(t)}»'


def lg_run(t, upto, test):
    n = 0
    for m in reversed([m for m in lg_team_ms(t) if m[0] <= upto]):
        if not test(lg_res(m, t)):
            break
        n += 1
    return n


def lg_streak_at(t, upto):
    for test, txt in ((lambda r: r == 'W', 'виграє {n} матчів поспіль'), (lambda r: r != 'L', 'не програє {n} матчів поспіль'),
                      (lambda r: r == 'L', 'програє {n} матчів поспіль'), (lambda r: r != 'W', 'без перемог {n} матчів поспіль')):
        n = lg_run(t, upto, test)
        if n >= 3:
            return f'{lg_q(t)} {txt.format(n=n)}'
    return None


def lg_link_b(t):
    return lg_link(t)                   # lg_link already carries the badge


def lg_table_part(code, lab, rows, teams):
    """Only the rows around the given clubs (±1 place)."""
    idx = sorted({i for t in teams for k, r in enumerate(rows) if r[0] == t for i in range(max(0, k - 1), min(len(rows), k + 2))})
    trs = ''.join(f'<tr class="{"hl" if rows[i][0] in teams else ""}"><td class="n pos">{i + 1}</td><td>{lg_link_b(rows[i][0])}</td><td class="n">{rows[i][1]}</td>'
                  f'<td class="n">{rows[i][5]}:{rows[i][6]}</td><td class="n b">{rows[i][7]}</td></tr>' for i in idx)
    return f'<div class="scroll"><table class="tbl"><thead><tr><th class="n">#</th><th>Клуб</th><th class="n">І</th><th class="n">М’ячі</th><th class="n">О</th></tr></thead><tbody>{trs}</tbody></table></div>'


def lg_form_at(t, upto, n=5):
    ms = [m for m in lg_team_ms(t) if m[0] <= upto][-n:]
    return form_html([(lg_res(m, t), f'{day(m[0])}: {lg_name(m[2] if m[1] == t else m[1])} {m[3]}:{m[4]}', f'{m[3]}:{m[4]}') for m in ms])


NEWS_BIG = WAVE2_CLUBS | {'arsenal', 'chelsea', 'liverpool', 'manchester-city', 'manchester-united', 'tottenham', 'newcastle-united', 'aston-villa'}   # wave-2 clubs + England's best-known


def lg_news_articles():
    out = []
    for code, L in LG.items():
        lname, sh = LG_LONG.get(code, ''), LG_SHORT.get(code, '')
        for d, h, a, gh, ga in [m for m in L['matches'] if m[0] >= lg_from(code, LG_NEWS_FROM) and m[0] <= TODAY]:
            lab = lg_season(d)
            rnd = L['rounds'].get((d, h, a))
            meet = [m for m in lg_pair_ms(h, a) if m[0] < d]
            w, l = (h, a) if gh > ga else (a, h) if ga > gh else (None, None)
            hooks = []
            if w:
                pw = [m for m in meet if lg_res(m, w) == 'W']
                if len(meet) >= 5 and not pw:
                    hooks.append((9, f'перша перемога {lg_q(w)} над {lg_q(l)} у {lgn(code, "loc")}', f'До цього команди зіграли {len(meet)} {plural(len(meet), "матч", "матчі", "матчів")} у {lgn(code, "loc")}, і {lg_q(w)} не вигравав жодного.'))
                elif pw and pw[-1][0] < shift(d, -5 * 365):
                    hooks.append((8, f'перша перемога {lg_q(w)} в цьому протистоянні з {pw[-1][0][:4]} року', f'Попередня перемога {lg_q(w)} над {lg_q(l)} була {day(pw[-1][0])}.'))
                r_ = lg_run(w, d, lambda r: r == 'W')
                if r_ >= 3:
                    hooks.append((5 + min(r_, 8) / 4, f'{lg_q(w)} виграє {r_}-й матч поспіль', f'Це {r_}-а перемога {lg_q(w)} поспіль у чемпіонаті.'))
                if abs(gh - ga) >= 3:
                    hooks.append((6, f'розгромна перемога {lg_q(w)}', f'Перемога з різницею в {abs(gh - ga)} {plural(abs(gh - ga), "м’яч", "м’ячі", "м’ячів")}.'))
                lr = lg_run(l, d, lambda r: r == 'L')
                if lr >= 3:
                    hooks.append((5, f'{lg_q(l)} програє {lr}-й матч поспіль', f'У {lg_q(l)} {lr} {plural(lr, "поразка", "поразки", "поразок")} поспіль у чемпіонаті.'))
                nw = lg_run(w, shift(d, -1), lambda r: r != 'W')
                if nw >= 5:
                    hooks.append((6.5, f'{lg_q(w)} перервав серію з {nw} матчів без перемог', f'До цієї гри {lg_q(w)} не вигравав {nw} матчів поспіль.'))
            elif gh + ga >= 4:
                hooks.append((6, 'результативна нічия', f'У матчі забито {gh + ga} {plural(gh + ga, "гол", "голи", "голів")}.'))
            tb, ta = lg_table(code, lab, shift(d, -1)), lg_table(code, lab, d)
            pb = {r[0]: i for i, r in enumerate(tb, 1)}
            pa = {r[0]: i for i, r in enumerate(ta, 1)}
            if ta and tb and ta[0][0] != tb[0][0] and ta[0][0] in (h, a):
                hooks.append((7, f'{lg_q(ta[0][0])} очолює таблицю {sh}', f'Після цього матчу {lg_q(ta[0][0])} — перший у таблиці.'))
            if w and w in pa and w in pb and pb[w] - pa[w] >= 2:
                hooks.append((4, f'{lg_q(w)} піднімається на {pa[w]}-е місце', f'{lg_q(w)} піднімається з {pb[w]}-го на {pa[w]}-е місце.'))
            hooks.sort(key=lambda x: -x[0])
            base = f'{lg_q(h)} — {lg_q(a)} {gh}:{ga}'
            title = f'{base}: {hooks[0][1]}' if hooks else base + (': нічия' if not w else f': перемога {lg_q(w)}' + (' на виїзді' if w == a else ''))
            p1 = (f'{day(d)}, ' + (f'{rnd}-й тур ' if rnd else '') + f'{lname}: {lg_name(h)} — {lg_name(a)} {gh}:{ga}. '
                  + (f'Перемога {"господарів" if w == h else "гостей"}.' if w else 'Команди розійшлися миром.'))
            p2 = ' '.join(x[2] for x in hooks[:3])
            allm = meet + [[d, h, a, gh, ga]]
            W_ = sum(1 for m in allm if lg_res(m, h) == 'W')
            D_ = sum(1 for m in allm if lg_res(m, h) == 'D')
            p3 = (f'У {lgn(code, "loc")} з {lgs(code)} року команди зіграли між собою {len(allm)} {plural(len(allm), "матч", "матчі", "матчів")}: {W_} {plural(W_, "перемога", "перемоги", "перемог")} '
                  f'{lg_q(h)}, {D_} {plural(D_, "нічия", "нічиї", "нічиїх")} і {len(allm) - W_ - D_} {plural(len(allm) - W_ - D_, "перемога", "перемоги", "перемог")} {lg_q(a)}.')
            p4 = (f'Після гри {lg_q(h)} іде {pa[h]}-м у таблиці з {ta[pa[h] - 1][7]} {plural(ta[pa[h] - 1][7], "очком", "очками", "очками")}, '
                  f'{lg_q(a)} {pa[a]}-м з {ta[pa[a] - 1][7]}.') if h in pa and a in pa else ''
            last5 = ''.join(f'<tr><td class="note nowrap">{e(day(m[0]))}</td><td class="r">{lg_link(m[1])}</td><td class="n b">{m[3]}:{m[4]}</td><td>{lg_link(m[2])}</td></tr>'
                            for m in list(reversed(meet))[:5])
            u = lg_h2h_url(h, a)
            body = (f'<p class="lead-p">{e(p1)}</p>' + (f'<p>{e(p2)}</p>' if p2 else '')
                    + f'<p class="pv-res">{lg_link(h)} <b>{gh}:{ga}</b> {lg_link(a)}</p>'
                    + (f'<p><a href="{mu_}">Сторінка матчу: таблиця й очні зустрічі →</a></p>' if (mu_ := lg_match_url(d, h, a)) else '')
                    + f'<h2 class="h">Історія протистояння</h2><p>{e(p3)}</p>'
                    + (f'<div class="scroll"><table class="tbl res"><tbody>{last5}</tbody></table></div>' if last5 else '')
                    + (f'<p><a href="{u}">Уся історія зустрічей {e(lg_name(h))} — {e(lg_name(a))} →</a></p>' if u else '')
                    + (f'<h2 class="h">Таблиця після гри</h2><p>{e(p4)}</p>{lg_table_part(code, lab, ta, (h, a))}' if p4 else '')
                    + f'<h2 class="h">Форма команд</h2><div class="pv-form"><div>{lg_link_b(h)} {lg_form_at(h, d)}</div><div>{lg_link_b(a)} {lg_form_at(a, d)}</div></div>'
                    + '<p class="note">Останні 5 матчів чемпіонату, включно з цим; найсвіжіший праворуч.</p>'
                    + f'<p><a href="{lg_league_url(code, lab)}">Повна таблиця {e(sh)} {e(lab)} →</a></p>')
            # owner 21.12 (young domain, grow slowly): every match keeps its news for readers, but Google gets only the strong ones:
            # a big hook (first win, new leader, …) or a well-known club with a real hook. The rest is noindex,follow.
            top = hooks[0][0] if hooks else 0
            idx_ = top >= 7 or (top >= 5.5 and bool({h, a} & NEWS_BIG))
            out.append({'slug': f'novyna-{h}-{a}-{d}', 'noindex': not idx_, 'title': title, 'date': d, 'lead': p1 + (' ' + p2 if p2 else ''), 'body': body,
                        'kind': 'Новина', 'clubs': [h, a], 'score': f'{gh}:{ga}', 'lg': code})
    return out


def lg_rounds(code):
    """{round: [(date, time, home, away, (gh, ga) or None)]} for the current season: played matches and fixtures."""
    L = LG[code]
    cur = lg_cur(code)
    by = defaultdict(list)
    for (d, h, a), r in L['rounds'].items():
        if lg_season(d) != cur:
            continue
        m = next((x for x in L['matches'] if x[0] == d and x[1] == h and x[2] == a), None)
        if m:
            by[r].append((d, '', h, a, (m[3], m[4])))
    for d, tm, h, a, r in L['fixtures']:
        if r and lg_season(d) == cur:
            by[r].append((d, tm, h, a, None))
    return {r: sorted(v) for r, v in by.items()}


def lg_preview_articles():
    """«Прев’ю 16-го туру АПЛ» — published 2 days before the round's first match, numbers from before that day only."""
    out = []
    for code in LG:
        sh, lname = LG_SHORT.get(code, ''), LG_LONG.get(code, '')
        for rnd, games in sorted(lg_rounds(code).items()):
            if len(games) < 6:
                continue
            first = games[0][0]
            pub = shift(first, -2)
            if pub < lg_from(code, LG_NEWS_FROM) or pub > TODAY:
                continue
            lab = lg_season(first)
            upto = shift(pub, -1)
            tb = lg_table(code, lab, upto)
            pos = {r[0]: i for i, r in enumerate(tb, 1)}
            pts = {r[0]: r[7] for r in tb}
            items, best = [], None
            for d, tm, h, a, _sc in games:
                bits = []
                if h in pos and a in pos:
                    bits.append(f'{pos[h]}-е місце проти {pos[a]}-го ({pts[h]} і {pts[a]} {plural(pts[a], "очко", "очки", "очок")})')
                for t in (h, a):
                    st = lg_streak_at(t, upto)
                    if st:
                        bits.append(st)
                meet = [m for m in lg_pair_ms(h, a) if m[0] <= upto]
                if meet:
                    W_ = sum(1 for m in meet if lg_res(m, h) == 'W')
                    D_ = sum(1 for m in meet if lg_res(m, h) == 'D')
                    bits.append(f'очні з {lgs(code)}: {W_}–{D_}–{len(meet) - W_ - D_} на користь {lg_q(h) if W_ >= len(meet) - W_ - D_ else lg_q(a)}' if W_ != len(meet) - W_ - D_ else f'очні з {lgs(code)}: порівну, {W_}–{D_}–{W_}')
                score = -(abs(pos.get(h, 20) - pos.get(a, 20)) * 2) + (40 - pos.get(h, 20) - pos.get(a, 20))
                if not best or score > best[0]:
                    best = (score, h, a)
                u = lg_h2h_url(h, a)
                items.append(f'<div class="card sm"><div class="note">{e(when(d, tm))}</div><p class="pv-res">{lg_link(h)} — {lg_link(a)}</p>'
                             + ('<ul class="sw">' + ''.join(f'<li>{e(x[0].upper() + x[1:])}.</li>' for x in bits) + '</ul>' if bits else '')
                             + (f'<a href="{u}">Історія зустрічей →</a>' if u else '') + '</div>')
            _s, bh, ba = best
            lead = (f'У {rnd}-му турі {lname} {len(games)} {plural(len(games), "матч", "матчі", "матчів")}. Головна гра туру за таблицею: {lg_name(bh)} — {lg_name(ba)} '
                    f'({pos.get(bh, "?")}-е проти {pos.get(ba, "?")}-го місця). Перед туром лідирує {lg_name(tb[0][0])}, {tb[0][7]} {plural(tb[0][7], "очко", "очки", "очок")}.') if tb else ''
            body = (f'<p class="lead-p">{e(lead)}</p>' + ''.join(items)
                    + f'<h2 class="h">Таблиця перед туром</h2>{lg_table_html(code, lab, tb, True)}'
                    + '<p class="note">Цифри станом на день публікації. Результати туру є на сторінках клубів і в новинах матчів.</p>')
            out.append({'slug': f'prevyu-{sh.lower() if sh.isascii() else code}-{lg_slug_season(lab)}-tur-{rnd}', 'title': f'Прев’ю {rnd}-го туру {sh}: {lg_name(bh)} — {lg_name(ba)} і ще {len(games) - 1}',
                        'date': pub, 'lead': lead, 'body': body, 'kind': 'Прев’ю', 'clubs': [bh, ba], 'lg': code})
    return out


def lg_form_articles():
    out = []
    for code in LG:
        sh = LG_SHORT.get(code, '')
        for rnd, games in sorted(lg_rounds(code).items()):
            played = [g for g in games if g[4]]
            if len(played) < 8 or len(played) < len(games):
                continue
            upto = max(g[0] for g in played)
            pub = shift(upto, 1)
            if pub < lg_from(code, LG_NEWS_FROM) or pub > TODAY:
                continue
            lab = lg_season(upto)
            tb = lg_table(code, lab, upto)
            pos = {r[0]: i for i, r in enumerate(tb, 1)}
            rows = []
            for r in tb:
                t = r[0]
                ms = [m for m in lg_team_ms(t) if lg_season(m[0]) == lab and m[0] <= upto][-5:]
                p_ = sum({'W': 3, 'D': 1, 'L': 0}[lg_res(m, t)] for m in ms)
                gf = sum(gfga(m, t)[0] for m in ms)
                ga = sum(gfga(m, t)[1] for m in ms)
                rows.append((t, p_, gf, ga))
            rows.sort(key=lambda r: (-r[1], -(r[2] - r[3]), -r[2]))
            fp = {r[0]: i for i, r in enumerate(rows, 1)}
            top, bot = rows[0], rows[-1]
            riser = max(rows, key=lambda r: pos[r[0]] - fp[r[0]])
            faller = min(rows, key=lambda r: pos[r[0]] - fp[r[0]])
            p1 = (f'Таблиця форми показує лише останні 5 матчів кожної команди. Після {rnd}-го туру {sh} найкраща форма в {lg_q(top[0])}: '
                  f'{top[1]} {plural(top[1], "очко", "очки", "очок")} з 15 можливих, м’ячі {top[2]}:{top[3]}. Найгірша — в {lg_q(bot[0])}: {bot[1]} {plural(bot[1], "очко", "очки", "очок")}.')
            p3 = ''
            if pos[riser[0]] - fp[riser[0]] >= 4:
                p3 += f'{lg_q(riser[0])} у загальній таблиці {pos[riser[0]]}-й, а за формою {fp[riser[0]]}-й: команда грає краще, ніж показує її місце. '
            if fp[faller[0]] - pos[faller[0]] >= 4:
                p3 += f'Навпаки, {lg_q(faller[0])} — {pos[faller[0]]}-й у таблиці, але лише {fp[faller[0]]}-й за формою.'
            trs = ''.join(f'<tr><td class="n pos">{i}</td><td>{lg_link_b(t)}</td><td class="n">{pos[t]}</td><td class="n b">{p_}</td><td class="n">{gf}:{ga}</td><td>{lg_form_at(t, upto)}</td></tr>'
                          for i, (t, p_, gf, ga) in enumerate(rows, 1))
            body = (f'<p class="lead-p">{e(p1)}</p>' + (f'<p>{e(p3.strip())}</p>' if p3 else '')
                    + f'<div class="scroll"><table class="tbl"><thead><tr><th class="n">#</th><th>Клуб</th><th class="n">Місце в таблиці</th><th class="n">Очки за 5</th><th class="n">М’ячі</th><th>Матчі</th></tr></thead><tbody>{trs}</tbody></table></div>'
                    + FORM_NOTE + f'<p><a href="{lg_league_url(code, lab)}">Повна таблиця {e(sh)} {e(lab)} →</a></p>')
            out.append({'slug': f'analityka-forma-{code}-{lg_slug_season(lab)}-tur-{rnd}', 'title': f'Таблиця форми {sh} після {rnd}-го туру: хто в ударі, а хто просів',
                        'date': pub, 'lead': p1, 'body': body, 'kind': 'Аналітика', 'clubs': [top[0]], 'lg': code})
    return out

LG_FACTS_FROM = '2026-12-14'


def lg_round_reviews():
    """«Огляд туру» — the day after a complete round: results, the round in numbers, the leaders, who climbed."""
    out = []
    for code in LG:
        sh, lname = LG_SHORT.get(code, ''), LG_LONG.get(code, '')
        for rnd, games in sorted(lg_rounds(code).items()):
            played = [g for g in games if g[4]]
            if len(played) < 8 or len(played) < len(games):
                continue
            upto = max(g[0] for g in played)
            pub = shift(upto, 1)
            if pub < lg_from(code, LG_NEWS_FROM) or pub > TODAY:
                continue
            lab = lg_season(upto)
            ta, tb = lg_table(code, lab, upto), lg_table(code, lab, shift(min(g[0] for g in played), -1))
            pa = {r[0]: i for i, r in enumerate(ta, 1)}
            pb = {r[0]: i for i, r in enumerate(tb, 1)}
            g_ = sum(s_[0] + s_[1] for *_x, s_ in played)
            hw = sum(1 for *_x, s_ in played if s_[0] > s_[1])
            dr = sum(1 for *_x, s_ in played if s_[0] == s_[1])
            big = max(played, key=lambda x: (abs(x[4][0] - x[4][1]), x[4][0] + x[4][1]))
            climb = max(pa, key=lambda t: pb.get(t, 99) - pa[t] if t in pb else -99)
            fall = max(pa, key=lambda t: pa[t] - pb.get(t, 0) if t in pb else -99)
            lead_ch = tb and ta and ta[0][0] != tb[0][0]
            p1 = (f'{rnd}-й тур {lname}: {len(played)} {plural(len(played), "матч", "матчі", "матчів")}, {g_} {plural(g_, "гол", "голи", "голів")} '
                  f'({dec(g_ / len(played), 1)} за гру), {hw} {plural(hw, "перемога", "перемоги", "перемог")} господарів, {dr} {plural(dr, "нічия", "нічиї", "нічиїх")}, '
                  f'{len(played) - hw - dr} {plural(len(played) - hw - dr, "перемога", "перемоги", "перемог")} гостей.')
            bits = [f'Найбільший рахунок туру — {lg_name(big[2])} {big[4][0]}:{big[4][1]} {lg_name(big[3])}.']
            bits.append((f'Новий лідер — {lg_q(ta[0][0])}: {ta[0][7]} {plural(ta[0][7], "очко", "очки", "очок")}.' if lead_ch else
                         f'Лідер — {lg_q(ta[0][0])} ({ta[0][7]}), відрив від другого місця — {ta[0][7] - ta[1][7]}.'))
            if climb in pb and pb[climb] - pa[climb] >= 2:
                bits.append(f'Найбільше піднявся {lg_q(climb)}: з {pb[climb]}-го на {pa[climb]}-е місце.')
            if fall in pb and pa[fall] - pb[fall] >= 2:
                bits.append(f'Найбільше втратив {lg_q(fall)}: з {pb[fall]}-го на {pa[fall]}-е.')
            for t in [r[0] for r in ta]:
                st = lg_streak_at(t, upto)
                if st and ('виграє' in st or 'програє' in st) and int(re.search(r'(\d+)', st).group(1)) >= 4:
                    bits.append(st + '.')
                    break
            rows_ = ''.join(f'<tr><td class="r">{lg_link(h)}</td><td class="n b">' + (f'<a href="{lg_match_url(d, h, a)}">{s_[0]}:{s_[1]}</a>' if lg_match_url(d, h, a) else f'{s_[0]}:{s_[1]}')
                            + f'</td><td>{lg_link(a)}</td></tr>' for d, _t, h, a, s_ in played)
            body = (f'<p class="lead-p">{e(p1)}</p>' + ''.join(f'<p>{e(x)}</p>' for x in bits)
                    + f'<h2 class="h">Усі результати туру</h2><div class="scroll"><table class="tbl res"><tbody>{rows_}</tbody></table></div>'
                    + f'<h2 class="h">Таблиця після туру</h2>{lg_table_html(code, lab, ta, True)}'
                    + f'<p><a href="{lg_league_url(code, lab)}">Сезон {e(lab)}: таблиця, тури, шлях сезону →</a></p>')
            out.append({'slug': f'{LGM[code]["slug"]}-{lg_slug_season(lab)}-tur-{rnd}', 'title': f'{rnd}-й тур {sh}: ' + (f'новий лідер — {lg_name(ta[0][0])}' if lead_ch else f'{lg_name(big[2])} — {lg_name(big[3])} {big[4][0]}:{big[4][1]} і всі результати'),
                        'date': pub, 'lead': p1 + ' ' + bits[0], 'body': body, 'kind': 'Огляд туру', 'clubs': [ta[0][0]], 'lg': code})
    return out


def lg_fact_records(t, ms):
    gd = lambda m: (m[3] - m[4]) if m[1] == t else (m[4] - m[3])
    bw = sorted([m for m in ms if gd(m) > 0], key=lambda m: (-gd(m), -(m[3] + m[4])))[:5]
    bl = sorted([m for m in ms if gd(m) < 0], key=lambda m: (gd(m), -(m[3] + m[4])))[:3]
    if not bw:
        return None
    w = bw[0]
    p = [f'Найбільша перемога {lg_q(t)} у {lgn(LG_TEAM[t], "loc")}: {w[3]}:{w[4]} ({lg_name(w[1])} — {lg_name(w[2])}, {day(w[0])}).']
    if bl:
        p.append(f'Найважча поразка: {bl[0][3]}:{bl[0][4]} ({lg_name(bl[0][1])} — {lg_name(bl[0][2])}, {day(bl[0][0])}).')
    hi = max(ms, key=lambda m: m[3] + m[4])
    p.append(f'Найрезультативніший матч: {lg_name(hi[1])} {hi[3]}:{hi[4]} {lg_name(hi[2])} ({day(hi[0])}): {hi[3] + hi[4]} голів.')
    tb = '<div class="scroll"><table class="tbl res"><tbody>' + ''.join(lg_row(m, t) for m in bw + bl) + '</tbody></table></div>'
    return f'Рекорди {lg_q(t)} у {lgn(LG_TEAM[t], "loc")}: {w[3]}:{w[4]} і ще кілька цифр', p, tb


def lg_fact_rivals(t, ms):
    opp = defaultdict(lambda: [0, 0, 0])
    for m in ms:
        o = m[2] if m[1] == t else m[1]
        opp[o]['WDL'.index(lg_res(m, t))] += 1
    big = [(o, v) for o, v in opp.items() if sum(v) >= 10]
    if len(big) < 3:
        return None
    fav = max(big, key=lambda kv: (kv[1][0] / sum(kv[1]), kv[1][0]))
    bad = max(big, key=lambda kv: (kv[1][2] / sum(kv[1]), kv[1][2]))
    most = max(big, key=lambda kv: sum(kv[1]))
    p = [f'Найзручніший суперник {lg_q(t)}: {lg_q(fav[0])}, {fav[1][0]} {plural(fav[1][0], "перемога", "перемоги", "перемог")} у {sum(fav[1])} матчах ({pct(fav[1][0], sum(fav[1]))}).',
         f'Найнезручніший — {lg_q(bad[0])}: {bad[1][2]} {plural(bad[1][2], "поразка", "поразки", "поразок")} у {sum(bad[1])} матчах.',
         f'Найчастіше {lg_q(t)} грав з {lg_q(most[0])}: {sum(most[1])} {plural(sum(most[1]), "раз", "рази", "разів")}: {most[1][0]}–{most[1][1]}–{most[1][2]}.']
    trs = ''.join(f'<tr><td>{lg_link(o)}</td><td class="n">{sum(v)}</td><td class="n">{v[0]}–{v[1]}–{v[2]}</td><td class="n">{pct(v[0], sum(v))}</td></tr>'
                  for o, v in sorted(big, key=lambda kv: -kv[1][0] / sum(kv[1]))[:10])
    tb = f'<div class="scroll"><table class="tbl"><thead><tr><th>Суперник</th><th class="n">Матчі</th><th class="n">В–Н–П</th><th class="n">Перемоги</th></tr></thead><tbody>{trs}</tbody></table></div>'
    return f'Найзручніший і найнезручніший суперник {lg_q(t)} у {lgn(LG_TEAM[t], "loc")}', p, tb


def lg_fact_home_away(t, ms):
    hm, am = [m for m in ms if m[1] == t], [m for m in ms if m[2] == t]
    if len(hm) < 30 or len(am) < 30:
        return None
    ptsf = lambda xs: sum({'W': 3, 'D': 1, 'L': 0}[lg_res(m, t)] for m in xs) / len(xs)
    wh = sum(1 for m in hm if lg_res(m, t) == 'W')
    wa = sum(1 for m in am if lg_res(m, t) == 'W')
    p = [f'Удома {lg_q(t)} виграє {pct(wh, len(hm))} матчів {lgn(LG_TEAM[t], "gen")}, на виїзді {pct(wa, len(am))}.',
         f'Очок за матч: {dec(ptsf(hm), 2)} вдома і {dec(ptsf(am), 2)} на виїзді ({len(hm)} і {len(am)} матчів з {lgs(LG_TEAM[t])} року).']
    rh = max(range(len(hm)), key=lambda i: 0) if hm else 0
    best = cur_ = 0
    for m in hm:
        cur_ = cur_ + 1 if lg_res(m, t) != 'L' else 0
        best = max(best, cur_)
    p.append(f'Найдовша домашня серія без поразок: {best} {plural(best, "матч", "матчі", "матчів")}.')
    return f'{lg_name(t)} вдома і на виїзді: що змінюється за межами свого стадіону', p, ''


LG_FACT_THEMES = [('rekordy', lg_fact_records), ('supernyky', lg_fact_rivals), ('vdoma-i-na-vyizdi', lg_fact_home_away)]


def lg_fact_story(code, t, slug, fn, dd):
    ms = [m for m in lg_team_ms(t) if m[0] < dd]
    got = fn(t, ms) if len(ms) >= 38 else None
    if not got:
        return None
    title, paras, table = got
    body = (f'<p class="lead-p">{e(paras[0])}</p>' + ''.join(f'<p>{e(x)}</p>' for x in paras[1:]) + (f'<h2 class="h">Докладно</h2>{table}' if table else '')
            + f'<p class="note">Лише матчі {lgn(code, "gen")} з {lgs(code, True)}, до {day(dd)}.</p><p><a href="{lg_url(t)}">Усе про клуб «{e(lg_name(t))}» →</a></p>')
    return {'slug': f'tsyfry-{t}-{slug}', 'title': title, 'date': dd, 'lead': ' '.join(paras[:2]), 'body': body, 'kind': 'Цифри клубу', 'clubs': [t], 'lg': code}


def lg_fact_articles():
    """«Цифри клубу» for foreign clubs, first flow (until FACTS_V2): one a day per league, rotating current clubs × themes."""
    out = []
    for code in LG:
        clubs = sorted(r[0] for r in lg_table(code, lg_cur(code)))
        pairs = [(clubs[i % len(clubs)], LG_FACT_THEMES[(i // len(clubs) + i) % len(LG_FACT_THEMES)]) for i in range(len(clubs) * len(LG_FACT_THEMES))]
        c, k = 0, 0
        while shift(lg_from(code, LG_FACTS_FROM), k) <= TODAY and shift(lg_from(code, LG_FACTS_FROM), k) < FACTS_V2 and c < len(pairs):
            dd = shift(lg_from(code, LG_FACTS_FROM), k)
            k += 1
            while c < len(pairs):
                t, (slug, fn) = pairs[c]
                c += 1
                a = lg_fact_story(code, t, slug, fn, dd)
                if a:
                    out.append(a)
                    break
    return out


def fact_hook(theme, t, ms):
    """Is there something worth a story? Only then a «Цифри клубу» story is published (rules from FACTS_V2).
    ms = the club's matches before the story date, rows [date, home, away, gh, ga, …]."""
    if len(ms) < 38:
        return False
    res = lambda m: 'W' if (m[3] > m[4]) == (m[1] == t) and m[3] != m[4] else 'D' if m[3] == m[4] else 'L'
    if theme == 'vdoma-i-na-vyizdi':
        hm = [m for m in ms if m[1] == t]
        am = [m for m in ms if m[2] == t]
        if len(hm) < 15 or len(am) < 15:
            return False
        hw = sum(res(m) == 'W' for m in hm) / len(hm)
        aw = sum(res(m) == 'W' for m in am) / len(am)
        return hw - aw >= 0.25 or aw >= hw                       # a big home fortress, or a club better away than at home
    if theme == 'supernyky':
        opp = defaultdict(list)
        for m in ms:
            opp[m[2] if m[1] == t else m[1]].append(res(m))
        return any(len(v) >= 10 and (v.count('W') / len(v) >= 0.65 or v.count('L') / len(v) >= 0.6) for v in opp.values())
    if theme == 'rekordy':
        best = cur = 0
        for m in sorted(ms):
            cur = cur + 1 if res(m) == 'W' else 0
            best = max(best, cur)
        big = max(abs(m[3] - m[4]) for m in ms if res(m) == 'W') if any(res(m) == 'W' for m in ms) else 0
        return best >= 7 or big >= 6
    if theme == 'desiatylittia':
        dec_ = defaultdict(list)
        for m in ms:
            dec_[int(m[0][:4]) // 10].append({'W': 3, 'D': 1, 'L': 0}[res(m)])
        ppm = [sum(v) / len(v) for v in dec_.values() if len(v) >= 20]
        return len(ppm) >= 3 and max(ppm) - min(ppm) >= 0.6
    return True                                                  # eurocups: the story itself needs enough matches


def facts_v2(seen):
    """From FACTS_V2: FACTS_PER_DAY stories a day — a UPL club and a club abroad (leagues in turn) — each only with a hook
    (fact_hook) and never the theme of one of the last two stories, nor a club of the last six. A (club, theme) pair is used once ever.
    Deterministic: the same data give the same stories, and a story is fixed by its date."""
    out, recent, rclubs, k = [], [], [], 0
    upl = [(t, th) for th in FACT_THEMES for t in sorted(CURRENT)]
    abroad = {code: [(t, th) for th in LG_FACT_THEMES for t in sorted(r[0] for r in lg_table(code, lg_cur(code)))] for code in LG}
    codes = list(LG)
    while shift(FACTS_V2, k) <= TODAY:
        dd = shift(FACTS_V2, k)
        for slot in range(FACTS_PER_DAY):
            if slot % 2 == 0:
                cands = [(t, th, None) for t, th in upl]
            else:
                code = codes[k % len(codes)]
                cands = [(t, th, code) for t, th in abroad[code]]
            # spread the clubs: start the scan at a different place every day
            off = (k * 7 + slot * 3) % max(1, len(cands))
            for t, th, code in cands[off:] + cands[:off]:
                if (t, th[0]) in seen or th[0] in recent[-2:] or t in rclubs[-6:]:
                    continue
                ms = _cut(t, shift(dd, -1)) if code is None else [m for m in lg_team_ms(t) if m[0] < dd]
                if not fact_hook(th[0], t, ms):
                    continue
                a = upl_fact_story(t, th[0], th[1], dd) if code is None else lg_fact_story(code, t, th[0], th[1], dd)
                if a:
                    seen.add((t, th[0]))
                    recent.append(th[0])
                    rclubs.append(t)
                    out.append(a)
                    break
        k += 1
    return out


def all_facts():
    """«Цифри клубу»: the first flow (until FACTS_V2) stays as published; weak stories of it (no hook) stay on the site but
    are closed to Google; from FACTS_V2 — facts_v2()."""
    old = fact_articles() + lg_fact_articles()
    themes = [x[0] for x in FACT_THEMES]
    seen = set()
    for a in old:
        th = next(x for x in themes if a['slug'].endswith('-' + x))
        t = a['slug'][len('tsyfry-'):-len(th) - 1]
        seen.add((t, th))
        ms = _cut(t, shift(a['date'], -1)) if not a.get('lg') else [m for m in lg_team_ms(t) if m[0] < a['date']]
        if not fact_hook(th, t, ms):
            a['noindex'] = True
    return old + facts_v2(seen)


def lg_this_day_articles():
    out = []
    for code in LG:
        sh = LG_SHORT.get(code, '')
        k = 0
        while shift(lg_from(code, '2026-12-16' if code != 'eng' else LG_FACTS_FROM), k) <= TODAY:
            dd = shift(lg_from(code, '2026-12-16' if code != 'eng' else LG_FACTS_FROM), k)
            k += 1
            if dd >= FACTS_V2 and list(LG).index(code) != (date.fromisoformat(dd) - date.fromisoformat(FACTS_V2)).days % len(LG):
                continue                     # from FACTS_V2 one league a day, in turn
            md = dd[5:]
            ms = [m for m in LG[code]['matches'] if m[0][5:] == md and m[0] < dd]
            if len(ms) < 3:
                continue
            top = sorted(ms, key=lambda m: (-(abs(m[3] - m[4]) * 2 + m[3] + m[4]), m[0]))[:8]
            star = top[0]
            yrs = int(dd[:4]) - int(star[0][:4])
            p1 = (f'{int(md[3:])} {MONTHS[int(md[:2]) - 1]} в історії {lgn(code, "long")}: на цей день з {lgs(code)} року зіграно {len(ms)} {plural(len(ms), "матч", "матчі", "матчів")}.')
            p2 = f'Найгучніший — {yrs} {plural(yrs, "рік", "роки", "років")} тому: {lg_name(star[1])} {star[3]}:{star[4]} {lg_name(star[2])} ({day(star[0])}).'
            rows_ = ''.join(lg_row(m) for m in sorted(top, key=lambda m: m[0], reverse=True))
            body = (f'<p class="lead-p">{e(p1)}</p><p>{e(p2)}</p><h2 class="h">Найпомітніші матчі цього дня</h2>'
                    f'<div class="scroll"><table class="tbl res"><tbody>{rows_}</tbody></table></div>')
            out.append({'slug': f'tsei-den-{LGM[code]["slug"]}-{dd}', 'title': f'Цей день в історії {sh}: {int(md[3:])} {MONTHS[int(md[:2]) - 1]} — {lg_name(star[1])} {star[3]}:{star[4]} {lg_name(star[2])}',
                        'date': dd, 'lead': p1 + ' ' + p2, 'body': body, 'kind': 'Цей день', 'clubs': [star[1], star[2]], 'lg': code})
    return out


def lg_club_story(t, places, ms, titles):
    """«Історія клубу в цифрах»: a few paragraphs written from results only — different for every club, every number counted."""
    code = LG_TEAM[t]
    nm = lg_name(t)
    if len(ms) < 38 or not places:
        return ''
    cfg = LG[code]['cfg']['teams'][t]
    fc = LG[code].get('facts', {}).get(t, {})
    labs = lg_seasons(code)
    mine = [lab for lab in labs if lab in places]
    ps = []
    # 1 — who and how long
    gaps = [labs[i] for i in range(labs.index(mine[0]) + 1, len(labs)) if labs[i] in places and labs[i - 1] not in places]
    city = fc.get('city') if fc.get('city') and fc['city'] not in ('Англія', 'England', 'Іспанія', 'Італія', 'Німеччина', 'Франція') else ''
    p1 = (f'«{nm}»' + (f' ({city})' if city else '') + (f', клуб, заснований у {cfg["founded"]} році,' if cfg.get('founded') else '')
          + f' провів у {lgn(code, "loc")} {len(mine)} {plural(len(mine), "сезон", "сезони", "сезонів")} з {len(labs)}, які є в нашій базі (з {lgs(code, True)}).')
    if len(mine) == len(labs):
        p1 += ' Жодного разу не вилітав і грає в еліті всі ці роки.'
    elif gaps:
        p1 += f' Перший сезон у базі {mine[0]}, останнє повернення в еліту {gaps[-1]}.'
    else:
        p1 += f' Перший сезон у базі {mine[0]}, останній {mine[-1]}.'
    ps.append(p1)
    # 2 — decades: points per match and the average place
    dec = defaultdict(list)
    for lab in mine:
        dec[int(lab[:4]) // 10 * 10].append(lab)
    dstat = []
    for d0, ls in sorted(dec.items()):
        dm = [m for m in ms if lg_season(m[0]) in ls]
        if len(dm) < 19 or len(ls) < 3:
            continue
        ppm = sum({'W': 3, 'D': 1, 'L': 0}[lg_res(m, t)] for m in dm) / len(dm)
        avgp = sum(places[lab][0] for lab in ls) / len(ls)
        dstat.append((d0, ppm, avgp, len(ls)))
    if len(dstat) >= 2:
        bestd = max(dstat, key=lambda x: x[1])
        worstd = min(dstat, key=lambda x: x[1])
        ps.append(f'Найсильніше десятиліття: {bestd[0]}-ті, {dec_(bestd[1])} очка за матч, середнє місце {dec_(bestd[2], 1)} ({bestd[3]} {plural(bestd[3], "сезон", "сезони", "сезонів")}). '
                  + (f'Найслабше: {worstd[0]}-ті, {dec_(worstd[1])} очка за матч, середнє місце {dec_(worstd[2], 1)}.' if worstd[0] != bestd[0] else ''))
    # 3 — the best and worst seasons, podiums, the bottom three
    fin = {lab: v for lab, v in places.items() if lab != lg_cur(code)}
    if fin:
        bs = min(fin.items(), key=lambda kv: (kv[1][0], -kv[1][1][7]))
        ws = max(fin.items(), key=lambda kv: (kv[1][0], -kv[1][1][7]))
        pod = sum(1 for v in fin.values() if v[0] <= 3)
        bot = sum(1 for v in fin.values() if v[0] > v[2] - 3)
        t3 = (f'{len(titles)} {plural(len(titles), "титул", "титули", "титулів")} (останній — {titles[-1]}), ' if titles else '')
        ps.append(f'Найкращий сезон {bs[0]}: {bs[1][0]}-е місце, {bs[1][1][7]} {plural(bs[1][1][7], "очко", "очки", "очок")}. Найгірший {ws[0]}: {ws[1][0]}-е місце. '
                  + f'За ці роки {t3}' + (f'{pod} {plural(pod, "раз", "рази", "разів")} у трійці призерів' if pod else 'жодного разу в трійці призерів')
                  + (f' і {bot} {plural(bot, "раз", "рази", "разів")} в останній трійці таблиці.' if bot else ' і жодного разу в останній трійці таблиці.'))
    # 4 — rivals
    opp = defaultdict(list)
    for m in ms:
        opp[m[2] if m[1] == t else m[1]].append(m)
    often = max(opp.items(), key=lambda kv: len(kv[1]))
    rated = [(k, v, sum({'W': 3, 'D': 1, 'L': 0}[lg_res(m, t)] for m in v) / len(v)) for k, v in opp.items() if len(v) >= 10]
    if rated:
        fav = max(rated, key=lambda x: x[2])
        bog = min(rated, key=lambda x: x[2])
        fw = sum(1 for m in fav[1] if lg_res(m, t) == 'W')
        bl = sum(1 for m in bog[1] if lg_res(m, t) == 'L')
        ps.append(f'Найчастіше грали з «{lg_name(often[0])}» ({len(often[1])} {plural(len(often[1]), "матч", "матчі", "матчів")}). '
                  f'Найзручніший — «{lg_name(fav[0])}»: {fw} {plural(fw, "перемога", "перемоги", "перемог")} у {len(fav[1])} {plural(len(fav[1]), "матчі", "матчах", "матчах")}. '
                  f'Найнезручніший — «{lg_name(bog[0])}»: {bl} {plural(bl, "поразка", "поразки", "поразок")} у {len(bog[1])} {plural(len(bog[1]), "матчі", "матчах", "матчах")}.')
    # 5 — home and away, goals
    hm = [m for m in ms if m[1] == t]
    am = [m for m in ms if m[2] == t]
    if hm and am:
        gf = sum(m[3] if m[1] == t else m[4] for m in ms)
        ga = sum(m[4] if m[1] == t else m[3] for m in ms)
        hw = sum(1 for m in hm if m[3] > m[4])
        aw = sum(1 for m in am if m[4] > m[3])
        bl_ = min(ms, key=lambda m: ((m[3] - m[4]) if m[1] == t else (m[4] - m[3]), -(m[3] + m[4])))
        ps.append(f'Удома «{nm}» виграє {pct(hw, len(hm))} матчів, на виїзді {pct(aw, len(am))}. У середньому {dec_(gf / len(ms))} забитого і {dec_(ga / len(ms))} пропущеного м’яча за гру. '
                  + (f'Найважча поразка: {bl_[3]}:{bl_[4]} ({lg_name(bl_[1])} — {lg_name(bl_[2])}, {day(bl_[0])}).' if lg_res(bl_, t) == 'L' else ''))
    return (f'<section class="card story"><h2 class="h">Історія «{e(nm)}» у цифрах</h2>' + ''.join(f'<p>{e(x)}</p>' for x in ps)
            + f'<p class="note">Лише матчі {lgn(code, "gen")} з {lgs(code, True)}; таблиці пораховані з результатів.</p></section>')


def dec_(x, n=2):
    return f'{x:.{n}f}'.replace('.', ',')


def lg_club_page(t):
    code = LG_TEAM[t]
    L = LG[code]
    cfg = L['cfg']['teams'][t]
    nm = cfg['uk']
    cur = lg_cur(code)
    places = lg_places(t)
    ms = lg_team_ms(t)
    country, _en, fcode = LG_COUNTRY[code]
    titles = [lab for lab, (p, r, n) in places.items() if p == 1 and lab != cur]
    best = min(places.items(), key=lambda kv: (kv[1][0], kv[0])) if places else None
    W = sum(1 for m in ms if lg_res(m, t) == 'W')
    D = sum(1 for m in ms if lg_res(m, t) == 'D')
    Lo = len(ms) - W - D
    sub = f'{country} · {lgn(code)}' + (f' · заснований у {cfg["founded"]}' if cfg.get('founded') else '')
    star = f'<button type="button" class="mystar" data-club="{t}">☆ Мій клуб</button>' if lg_state(t) else ''
    hl_ = f' data-hero="{code}|{t}|{e(lgn(code, "loc"))} {e(cur)}" data-built="{e(live_built(code))}"' if lg_state(t) else ''
    hero = f'<div class="ch-top">{lg_badge(t, 72)}<div class="ch-t"><h1 class="h">{e(nm)}</h1><div class="sub"{hl_}>{e(lg_sub(t) or sub)}</div></div>{star}</div>'
    chips = []
    in_cur = cur in places
    if in_cur:
        p, r, n = places[cur]
        pass                    # place and points live in «Де команда зараз»
    chips += [(str(len(places)), f'{plural(len(places), "сезон", "сезони", "сезонів")} у {lgn(code, "loc")} з {lgs(code)}'), (str(len(titles)), f'{plural(len(titles), "титул", "титули", "титулів")} чемпіона (з {lgs(code)})')]
    big_w = max(ms, key=lambda m: ((m[3] - m[4]) if m[1] == t else (m[4] - m[3]), m[3] + m[4])) if ms else None
    big_l = min(ms, key=lambda m: ((m[3] - m[4]) if m[1] == t else (m[4] - m[3]), -(m[3] + m[4]))) if ms else None
    nxt = [f for f in L['fixtures'] if t in (f[2], f[3]) and f[0] >= TODAY][:5]
    lines = []
    if titles:
        lines.append(f'Чемпіон {lgn(code, "gen")}: {", ".join(titles)}.')
    elif best:
        lines.append(f'Найкраще місце в {lgn(code, "loc")}: {best[1][0]}-е ({best[0]}).')
    if ms:
        lines.append(f'Усього в {lgn(code, "loc")} з {lgs(code)} року: {len(ms)} {plural(len(ms), "матч", "матчі", "матчів")}, {W} перемог, {D} нічиїх, {Lo} поразок.')
    if big_w:
        lines.append(f'Найбільша перемога {big_w[3]}:{big_w[4]} ({lg_name(big_w[1])} — {lg_name(big_w[2])}, {day(big_w[0])}).')
    fc = L.get('facts', {}).get(t, {})
    about = []
    if fc.get('stadium'):
        about.append(('Стадіон', fc['stadium'] + (f' ({num(fc["cap"])} місць)' if fc.get('cap') else '')))
    if fc.get('city') and fc['city'] not in ('Англія', 'England', 'Уельс', 'Wales', 'Шотландія', 'Велика Британія', 'Сполучене Королівство'):
        about.append(('Район / місто', fc['city']))
    if fc.get('coach'):
        about.append(('Головний тренер', fc['coach'] + (f' (з {day(fc["coach_from"])})' if len(fc.get('coach_from') or '') == 10 else '')))
    if cfg.get('founded'):
        about.append(('Заснований', f'{cfg["founded"]} року'))
    about_html = ('<div class="mt8">' + ''.join(f'<div class="kv"><span>{e(k)}</span><b>{e(v)}</b></div>' for k, v in about) + '</div>'
                  '<p class="note">Стадіон і тренера взято з Wikidata (CC0), оновлюємо щотижня.</p>') if about else ''
    o = lambda k, h: f'<div class="oi" style="order:{k}">{h}</div>' if h else ''
    short = ('<div class="card sm"><div class="k-acc">Коротко про клуб</div><div class="chips sm">' + ''.join(f'<div><b>{e(a)}</b><span>{e(b)}</span></div>' for a, b in chips)
             + f'</div><p class="story-p mt8">{e(" ".join(lines))}</p>{about_html}</div>')
    left = (o(1, lg_next_card(t)) + o(5, lg_patterns_card(t)) + o(7, short)
            + o(9, (f'<div class="card sm"><div class="k-acc">Найближчі матчі</div><div class="scroll"><table class="tbl res" data-lgl="{LG_TEAM[t]}|fx|{t}|4">' + ''.join(lg_fix_row(f) for f in nxt[1:]) + '</table></div></div>') if nxt[1:] else ''))
    mine = [x for x in ARTICLES if t in x.get('clubs', [])][:4]
    stories = ('<div class="card sm"><div class="k-acc">Матеріали про клуб</div><ul class="sw">'
               + ''.join(f'<li><a href="/blog/{x["slug"]}/">{e(x["title"])}</a> <span class="note">{e(day(x["date"]))}</span></li>' for x in mine) + '</ul></div>') if mine else ''
    right = (o(2, lg_form_card(t)) + o(4, lg_state_card(t)) + o(6, lg_strengths_card(t)) + o(10, stories)
             + o(8, f'<div class="card sm"><div class="k-acc">Таблиця {e(cur)}</div>{lg_table_html(code, cur, lg_table(code, cur), True, (t,))}<a href="{lg_league_url(code, cur)}">Сезон повністю →</a></div>' if in_cur else ''))
    overview = f'<section class="two ov-grid"><div class="col">{left}</div><div class="col">{right}</div></section>' + lg_club_story(t, places, ms, titles)
    srows = ''.join(f'<tr class="{"z-top" if p <= 4 else "z-bot" if p > n - 3 else ""}"><td><a href="{lg_league_url(code, lab)}">{lab}</a></td><td class="n b">{p}</td><td class="n">{r[1]}</td>'
                    f'<td class="n hide-s">{r[2]}</td><td class="n hide-s">{r[3]}</td><td class="n hide-s">{r[4]}</td><td class="n">{r[5]}:{r[6]}</td><td class="n b">{r[7]}</td></tr>'
                    for lab, (p, r, n) in sorted(places.items(), reverse=True))
    pc_ = lg_path_chart(code, cur, t) if in_cur else ''
    seasons = ((f'<section class="card"><h2 class="h">Шлях «{e(nm)}» у сезоні {e(cur)}</h2><div class="sub">Місце після кожного туру.</div><div class="chart scroll">{pc_}</div></section>' if pc_ else '')
               + (f'<section class="card"><h2 class="h">Місця «{e(nm)}» по сезонах</h2>{lg_places_chart(t, places)}</section>' if len(places) > 1 else '')
               + f'<section class="card"><h2 class="h">«{e(nm)}» у {lgn(code, "loc")} по сезонах</h2><div class="scroll"><table class="tbl"><thead><tr><th>Сезон</th><th class="n">Місце</th><th class="n">І</th>'
               f'<th class="n hide-s">В</th><th class="n hide-s">Н</th><th class="n hide-s">П</th><th class="n">М’ячі</th><th class="n">О</th></tr></thead><tbody>{srows}</tbody></table></div>'
               '<p class="note">Таблиці пораховані з результатів (3 очки за перемогу); зняті очки за порушення не враховані.</p></section>')
    opp = defaultdict(lambda: [0, 0, 0, 0])
    for m in ms:
        o_ = m[2] if m[1] == t else m[1]
        x = opp[o_]
        x[0] += 1
        x[{'W': 1, 'D': 2, 'L': 3}[lg_res(m, t)]] += 1
    tiles = ''
    for k, v in sorted(opp.items(), key=lambda kv: -kv[1][0]):
        bar = ''.join(f'<i class="{c}" style="flex:{x}"></i>' for c, x in (('w', v[1]), ('d', v[2]), ('l', v[3])) if x)
        u = lg_h2h_url(t, k)
        tag = 'a' if u else 'div'
        tiles += (f'<{tag} class="nt-tile"' + (f' href="{u}"' if u else '') + f'>{lg_badge(k, 30)}<span class="nt-tn"><b>{e(lg_name(k))}</b>'
                  f'<small>{v[0]} {plural(v[0], "матч", "матчі", "матчів")} · {v[1]}–{v[2]}–{v[3]}</small><span class="nt-bar">{bar}</span></span></{tag}>')
    rivals = f'<section class="card"><h2 class="h">Суперники «{e(nm)}»</h2><p class="note">Смужка — перемоги, нічиї й поразки «{e(nm)}» з {lgs(code)} року.</p><div class="nt-grid" data-page="24">{tiles}</div></section>'
    allm = f'<section class="card"><h2 class="h">Матчі «{e(nm)}» у {lgn(code, "loc")}</h2><div class="scroll"><table class="tbl res" data-page="20"><tbody>{"".join(lg_row(m, t) for m in reversed(ms[-200:]))}</tbody></table></div>' + (
        '<p class="note">Показано останні 200 матчів. Решту дивіться в протистояннях і на сторінках сезонів.</p>' if len(ms) > 200 else '') + '</section>'
    pl = lg_club_players(t)
    ptiles = ''.join(f'<a href="{ntp_url(p["q"])}">{e(ntp_name(p))}<small>{cflag(p["team"], 12)} {sp[3]}–{sp[4] or "…"}'
                     + (f' · {sp[5]} {plural(sp[5], "матч", "матчі", "матчів")}' if sp[5] is not None else '') + (f' · {sp[6]} {plural(sp[6], "гол", "голи", "голів")}' if sp[6] else '') + '</small></a>'
                     for p, sp in pl)
    players = (f'<section class="card"><h2 class="h">Гравці збірних, які грали за «{e(nm)}»</h2><div class="pairs" data-page="30">{ptiles}</div>'
               '<p class="note">З кар’єр гравців національних збірних (Wikidata); роки, матчі й голи вказано за клуб.</p></section>') if pl else ''
    curm = [m for m in lg_team_ms(t) if lg_season(m[0]) == cur] if in_cur else []
    res_tab = (f'<section class="card"><h2 class="h">Результати сезону {e(cur)}</h2><div class="scroll"><table class="tbl res" data-page="10"><tbody>'
               + ''.join(lg_row(m, t) for m in reversed(curm)) + '</tbody></table></div></section>') if curm else ''
    fxa = [f for f in L['fixtures'] if t in (f[2], f[3]) and f[0] >= TODAY]
    cal_tab = (('<section class="card"><h2 class="h">Календар</h2><div class="scroll"><table class="tbl res">' + ''.join(lg_fix_row(f) for f in fxa)
                + '</table></div><p class="note">Час київський. Дати можуть переносити, тому оновлюємо щодня.</p></section>') if fxa else '')
    tabs = ([('ohliad', 'Огляд', overview)] + ([('rezultaty', 'Результати', res_tab)] if res_tab else []) + ([('kalendar', 'Календар', cal_tab)] if cal_tab else [])
            + ([('tablytsia', 'Таблиця', lg_table_centre(code, cur, (t,)))] if in_cur else [])
            + ([('yevrokubky', 'Єврокубки', eu_club_block(t))] if EU['seasons'] and eu_club_block(t) else [])
            + [('sezony', 'Сезони', seasons), ('supernyky', 'Суперники', rivals), ('matchi', 'Усі матчі', allm), ('gravtsi', 'Гравці', players)])
    qa = [(f'Скільки разів «{nm}» вигравав {lgn(code, "acc")}?', (f'{len(titles)}: {", ".join(titles)}.' if titles else f'Жодного разу з {lgs(code)} року.') + ' За таблицями, порахованими з результатів.'),
          (f'Скільки сезонів «{nm}» провів у {lgn(code, "loc")}?', f'{len(places)} з {lgs(code, True)}.')]
    if in_cur:
        qa.append((f'Яке місце посідає «{nm}» у {lgn(code, "loc")}?', f'{places[cur][0]}-е в сезоні {cur} — {places[cur][1][7]} очок за {places[cur][1][1]} матчів.'))
    if fc.get('stadium'):
        qa.append((f'Який стадіон у «{nm}»?', f'{fc["stadium"]}' + (f', {num(fc["cap"])} місць' if fc.get('cap') else '') + '.'))
    if fc.get('coach'):
        qa.append((f'Хто тренер «{nm}»?', f'{fc["coach"]} — за даними Wikidata.'))
    if nxt:
        f = nxt[0]
        qa.append((f'Коли наступний матч «{nm}»?', f'{day(f[0])}{", " + f[1] if f[1] else ""}: {lg_name(f[2])} — {lg_name(f[3])}.'))
    p_ = [head(f'{nm}: {lgn(code)}, сезони, суперники, гравці | WhatIfSpot',
               f'«{nm}» ({country}) у {lgn(code, "loc")} з {lgs(code)} року: {len(places)} сезонів, {len(titles)} титулів, місця по сезонах, суперники, матчі й гравці збірних.', lg_url(t), lg_state(t) is not None and (LGM[code]['clubs_open'] or t in WAVE2_CLUBS)),
          crumbs(('Ліги', '/liha/'), (country, lg_league_url(code)), (nm, None)), tabbed(hero, tabs, (cfg.get('kit') or ['#3A4A5C'])[0] if (cfg.get('kit') or ['#3A4A5C'])[0].upper() not in ('#FFFFFF', '#FFF200', '#FBEE23', '#FDB913') else (cfg.get('kit') or ['', '#3A4A5C'])[1]), qa_block(qa),
          ld({'@context': 'https://schema.org', '@type': 'SportsTeam', 'name': nm, 'sport': 'Football', 'sameAs': f'https://www.wikidata.org/wiki/{cfg["qid"]}' if cfg.get('qid') else None}), foot()]
    return '\n'.join(p_)


def lg_h2h_page(a, b):
    a, b = sorted((a, b))
    code = LG_TEAM[a]
    ms = lg_pair_ms(a, b)
    an, bn = lg_name(a), lg_name(b)
    W = sum(1 for m in ms if lg_res(m, a) == 'W')
    D = sum(1 for m in ms if lg_res(m, a) == 'D')
    L_ = len(ms) - W - D
    GF = sum(m[3] if m[1] == a else m[4] for m in ms)
    GA = sum(m[4] if m[1] == a else m[3] for m in ms)
    hero = (f'<div class="ch-top nt-h2h">{lg_badge(a, 56)}<div class="ch-t"><h1 class="h">{e(an)} — {e(bn)}: історія матчів</h1>'
            f'<div class="sub">{lgn(code)} з {lgs(code)} · {len(ms)} {plural(len(ms), "матч", "матчі", "матчів")} · {W}–{D}–{L_} · м’ячі {GF}:{GA}</div></div>{lg_badge(b, 56)}</div>')
    last = ms[-1]
    bw = max(ms, key=lambda m: (m[3] - m[4]) if m[1] == a else (m[4] - m[3]))
    bl = max(ms, key=lambda m: (m[3] - m[4]) if m[1] == b else (m[4] - m[3]))
    lines = [f'Остання зустріч — {day(last[0])}: {lg_name(last[1])} {last[3]}:{last[4]} {lg_name(last[2])}.']
    if lg_res(bw, a) == 'W':
        lines.append(f'Найбільша перемога «{an}»: {bw[3]}:{bw[4]} ({day(bw[0])}).')
    if lg_res(bl, b) == 'W':
        lines.append(f'Найбільша перемога «{bn}»: {bl[3]}:{bl[4]} ({day(bl[0])}).')
    home_a = [m for m in ms if m[1] == a]
    if home_a:
        lines.append(f'Удома «{an}» має {wdl_s([lg_res(m, a) for m in home_a])}; на полі «{bn}» {wdl_s([lg_res(m, a) for m in ms if m[1] == b])}.')
    story = (f'<div class="card sm"><div class="k-acc">Коротко</div><div class="tri"><div><b class="w">{W}</b><span>перемог: {e(an)}</span></div><div><b>{D}</b><span>нічиїх</span></div>'
             f'<div><b class="l">{L_}</b><span>перемог: {e(bn)}</span></div></div><ul class="sw">' + ''.join(f'<li>{e(x)}</li>' for x in lines) + '</ul>'
             f'<p class="note">Сторінки клубів: {lg_link(a)} · {lg_link(b)}</p></div>')
    allm = f'<div class="card sm"><div class="k-acc">Усі матчі</div><div class="scroll"><table class="tbl res" data-page="20"><tbody>{"".join(lg_row(m) for m in reversed(ms))}</tbody></table></div></div>'
    # «Головне в цифрах» for the pair
    g_ = sum(m[3] + m[4] for m in ms)
    sc_ = defaultdict(int)
    for m in ms:
        sc_[f'{max(m[3], m[4])}:{min(m[3], m[4])}'] += 1
    top_sc = max(sc_.items(), key=lambda kv: kv[1])
    bt = sum(1 for m in ms if m[3] and m[4])
    def best_run(t):
        best = cur_ = 0
        for m in ms:
            cur_ = cur_ + 1 if lg_res(m, t) != 'L' else 0
            best = max(best, cur_)
        return best
    ra, rb = best_run(a), best_run(b)
    ins = [(dec(g_ / len(ms), 1), f'гола за матч у середньому: {g_} {plural(g_, "гол", "голи", "голів")} за {len(ms)} {plural(len(ms), "матч", "матчі", "матчів")}.', 'neutral'),
           (top_sc[0], f'найчастіший рахунок — {top_sc[1]} {plural(top_sc[1], "раз", "рази", "разів")} (без різниці, хто переміг).', 'neutral'),
           (pct(bt, len(ms)), 'матчів, у яких забивали обидві команди.', 'neutral'),
           (str(max(ra, rb)), f'матчів поспіль без поразки — найдовша серія «{an if ra >= rb else bn}» у цьому протистоянні.', 'good')]
    ins_html = f'<div class="card sm"><div class="k-acc">Головне в цифрах</div>{insight_cards(ins)}</div>'
    fx_ = next((f for f in LG[LG_TEAM[a]]['fixtures'] if {f[2], f[3]} == {a, b} and f[0] >= TODAY), None)
    nxt_html = ''
    if fx_:
        mu_ = lg_match_url(fx_[0], fx_[2], fx_[3])
        nxt_html = (f'<div class="card sm"><div class="k-acc">Наступна зустріч</div><p class="pv-res">{lg_link(fx_[2])} — {lg_link(fx_[3])}</p>'
                    f'<p class="note">{e(when(fx_[0], fx_[1]))}</p>' + (f'<a href="{mu_}">Сторінка матчу →</a>' if mu_ else '') + '</div>')
    bys = defaultdict(list)
    for m in ms:
        bys[lg_season(m[0])].append(m)
    by_season = ('<section class="card"><h2 class="h">По сезонах</h2><div class="scroll"><table class="tbl"><thead><tr><th>Сезон</th><th>Матчі</th>'
                 f'<th class="n">Підсумок для «{e(an)}»</th></tr></thead><tbody>'
                 + ''.join(f'<tr><td><a href="{lg_league_url(LG_TEAM[a], lab)}">{lab}</a></td><td>' + ' · '.join(f'{lg_name(m[1])[:14]} {m[3]}:{m[4]}' for m in v)
                           + f'</td><td class="n">{wdl_s([lg_res(m, a) for m in v])}</td></tr>' for lab, v in sorted(bys.items(), reverse=True))
                 + '</tbody></table></div></section>')
    faq_more = []
    if lg_res(bw, a) == 'W':
        faq_more.append((f'Яка найбільша перемога «{an}» над «{bn}»?', f'{bw[3]}:{bw[4]}, {day(bw[0])} ({lg_name(bw[1])} — {lg_name(bw[2])}).'))
    if lg_res(bl, b) == 'W':
        faq_more.append((f'Яка найбільша перемога «{bn}» над «{an}»?', f'{bl[3]}:{bl[4]}, {day(bl[0])} ({lg_name(bl[1])} — {lg_name(bl[2])}).'))
    if fx_:
        faq_more.append((f'Коли наступний матч «{an}» — «{bn}»?', f'{when(fx_[0], fx_[1])}: {lg_name(fx_[2])} — {lg_name(fx_[3])}.'))
    faq = qa_block([(f'Скільки матчів зіграли «{an}» і «{bn}» у {lgn(code, "loc")}?', f'{len(ms)} з {lgs(code)} року: {W} перемог «{an}», {D} нічиїх, {L_} перемог «{bn}».'),
                    (f'Коли востаннє грали «{an}» і «{bn}»?', lines[0].split(' — ', 1)[1])] + faq_more)
    u = lg_h2h_url(a, b)
    p_ = [head(f'{an} — {bn}: історія матчів у {lgn(code, "loc")}, статистика | WhatIfSpot',
               f'{an} — {bn}: {len(ms)} матчів у {lgn(code, "loc")} з {lgs(code)} року ({W}–{D}–{L_}), остання зустріч, найбільші перемоги, усі результати.', u, False),
          crumbs(('Ліги', '/liha/'), (LG_COUNTRY[LG_TEAM[a]][0], lg_league_url(LG_TEAM[a])), (f'{an} — {bn}', None)),
          tabbed(hero, [('ohliad', 'Огляд', f'<section class="two ov-grid"><div class="col">{story}{nxt_html}</div><div class="col">{ins_html}</div></section>' + series_story(ms, a, b, lg_name)),
                        ('matchi', 'Усі матчі', allm), ('sezony', 'По сезонах', by_season)]), faq, foot()]
    return u, False, '\n'.join(p_)


def lg_season_rounds(code, lab):
    """[(round, match)] for a season: stored rounds where we have them, else the n-th game of the season (larger of two clubs)."""
    L = LG[code]
    cnt = defaultdict(int)
    out = []
    for m in L['matches']:
        if lg_season(m[0]) != lab:
            continue
        cnt[m[1]] += 1
        cnt[m[2]] += 1
        r = L['rounds'].get((m[0], m[1], m[2])) or max(cnt[m[1]], cnt[m[2]])
        out.append((r, m))
    return out


def lg_season_path(code, lab):
    """[(round, {club: place})] — the table after every round."""
    rm = lg_season_rounds(code, lab)
    if not rm:
        return []
    last = max(r for r, _ in rm)
    tb = {}
    path = []
    by = defaultdict(list)
    for r, m in rm:
        by[r].append(m)
    for r in range(1, last + 1):
        for d, h, a, gh, ga in by.get(r, []):
            for t, f, g in ((h, gh, ga), (a, ga, gh)):
                x = tb.setdefault(t, [0, 0, 0])
                x[0] += 3 if f > g else 1 if f == g else 0
                x[1] += f - g
                x[2] += f
        if len(tb) < 10:
            continue
        order = sorted(tb, key=lambda t: (-tb[t][0], -tb[t][1], -tb[t][2], lg_name(t)))
        path.append((r, {t: i for i, t in enumerate(order, 1)}))
    return path


def lg_kit_col(t):
    k = LG[LG_TEAM[t]]['cfg']['teams'][t].get('kit') or ['#3A4A5C', '#FFFFFF']
    return k[1] if k[0].upper() in ('#FFFFFF', '#FFF', '#FFF200', '#FBEE23', '#FDB913') and k[1].upper() not in ('#FFFFFF',) else k[0]


def lg_path_chart(code, lab, focus=None):
    path = lg_season_path(code, lab)
    if len(path) < 3:
        return ''
    teams = list(path[-1][1])
    n = max(len(x[1]) for x in path)
    W, H, L, R, TOP, BOT = 1000, 40 + n * 30, 40, 270 if not focus else 60, 20, 20 + (n - 1) * 30
    X = lambda i: L + i / (len(path) - 1) * (W - L - R)
    Y = lambda p: TOP + (p - 1) / max(n - 1, 1) * (BOT - TOP)
    out = [f'<svg viewBox="0 0 {W} {H + 30}" role="img" aria-label="Місце в таблиці після кожного туру, {e(lab)}" class="bump">']
    for p in range(1, n + 1):
        out.append(f'<text x="{L - 12}" y="{Y(p) + 5:.0f}" fill="#8B95A3" font-size="14" text-anchor="end">{p}</text>')
    for i, (rnd, _m) in enumerate(path):
        if i % max(1, len(path) // 10) == 0 or i == len(path) - 1:
            out.append(f'<text x="{X(i):.0f}" y="{H + 18}" fill="#8B95A3" font-size="14" text-anchor="middle">{rnd}</text>')
    for t in sorted(teams, key=lambda t: (t == focus, -path[-1][1][t])):
        pts = [(i, m[t]) for i, (_r, m) in enumerate(path) if t in m]
        col = lg_kit_col(t)
        on = t == focus
        stroke, w, op = (col if on or not focus else '#3A4350'), (4 if on else 1.5 if focus else 2.5), (1 if on or not focus else .7)
        line = ' '.join(f'{X(i):.0f},{Y(p):.0f}' for i, p in pts)
        last_i, last_p = pts[-1]
        lx, ly = W - R + 14, Y(last_p)
        big = 24 if on else 20
        lab_ = f'<image href="/crests/s/{t}.png" x="{lx:.0f}" y="{ly - big / 2:.0f}" width="{big}" height="{big}"><title>{e(lg_name(t))}</title></image>'
        if not focus:
            lab_ += f'<text x="{lx + big + 8:.0f}" y="{ly + 5:.0f}" font-size="14" fill="#E8ECF1">{e(lg_name(t))}</text>'
        else:
            lab_ = f'<line x1="{X(last_i):.0f}" y1="{ly:.0f}" x2="{lx - 3:.0f}" y2="{ly:.0f}" stroke="{stroke}" stroke-width="1" stroke-dasharray="2 3"/>' + lab_
        dots = '' if (focus and not on) else ''.join(f'<circle cx="{X(i):.0f}" cy="{Y(p):.0f}" r="4" fill="{stroke}"><title>{e(lg_name(t))}: {p}-е місце після {path[i][0]}-го туру</title></circle>' for i, p in pts)
        out.append(f'<g class="ln" opacity="{op}"><polyline points="{line}" fill="none" stroke="{stroke}" stroke-width="{w}" stroke-linejoin="round"/>{dots}{lab_}</g>')
    out.append('</svg>')
    return ''.join(out)


def lg_home_away(code, lab, full=False):
    ms = [m for m in LG[code]['matches'] if lg_season(m[0]) == lab]
    if len(ms) < 20:
        return ''
    pts = lambda f, g: 3 if f > g else 1 if f == g else 0
    home, away = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for d, h, a, gh, ga in ms:
        home[h][0] += pts(gh, ga)
        home[h][1] += 1
        away[a][0] += pts(ga, gh)
        away[a][1] += 1
    li = lambda t, v: f'<li>{lg_badge(t, 18)} <a href="{lg_url(t)}">{e(lg_name(t))}</a><b>{v[0]}</b><small>за {v[1]}</small></li>'
    hb = sorted(home.items(), key=lambda kv: (-kv[1][0] / kv[1][1], -kv[1][0]))[:3]
    ab = sorted(away.items(), key=lambda kv: (-kv[1][0] / kv[1][1], -kv[1][0]))[:3]
    return ('<div class="card sm"><div class="k-acc">Вдома і на виїзді</div><div class="two-mini">'
            '<div><h4>Найкращі вдома</h4><ul class="rank">' + ''.join(li(t, v) for t, v in hb) + '</ul></div>'
            '<div><h4>Найкращі на виїзді</h4><ul class="rank">' + ''.join(li(t, v) for t, v in ab) + '</ul></div></div><p class="note">Очки і кількість матчів.</p></div>')


def lg_results_split(code, lab):
    ms = [m for m in LG[code]['matches'] if lg_season(m[0]) == lab]
    if len(ms) < 10:
        return ''
    hw = sum(1 for m in ms if m[3] > m[4])
    dr = sum(1 for m in ms if m[3] == m[4])
    aw = len(ms) - hw - dr
    g = sum(m[3] + m[4] for m in ms)
    o25 = sum(1 for m in ms if m[3] + m[4] >= 3)
    btts = sum(1 for m in ms if m[3] and m[4])
    seg = lambda v, col, lb: f'<i class="hit" style="flex:{v};background:{col}" title="{lb}: {v} ({pct(v, len(ms))})"><b>{pct(v, len(ms))}</b></i>' if v else ''
    return ('<div class="card sm"><div class="k-acc">Як закінчуються матчі</div>'
            f'<div class="split">{seg(hw, C_GOOD, "перемоги господарів")}{seg(dr, C_MID, "нічиї")}{seg(aw, C_BAD, "перемоги гостей")}</div>'
            f'<div class="legend"><span><i style="background:{C_GOOD}"></i>господарі {hw}</span><span><i style="background:{C_MID}"></i>нічиї {dr}</span>'
            f'<span><i style="background:{C_BAD}"></i>гості {aw}</span></div><div class="chips sm">' + ''.join(f'<div><b>{a}</b><span>{b}</span></div>' for a, b in (
                (dec(g / len(ms), 2), 'гола за матч'), (pct(o25, len(ms)), 'матчів з 3+ голами'), (pct(btts, len(ms)), 'матчів, де забили обидві'))) + '</div></div>')


def lg_rounds_html(code, lab):
    """Results grouped by round, newest round first; the next round of the current season on top."""
    by = defaultdict(list)
    for r, m in lg_season_rounds(code, lab):
        by[r].append(m)
    out = ''
    if lab == lg_cur(code):
        rd = lg_rounds(code)
        nxt = next((r for r in sorted(rd) if any(g[4] is None and g[0] >= TODAY for g in rd[r])), None)
        if nxt:
            fx = [g for g in rd[nxt] if g[4] is None]
            out += (f'<section class="card"><h2 class="h">Наступний тур: {nxt}-й</h2><div class="scroll"><table class="tbl res">'
                    + ''.join(lg_fix_row((d, tm, h, a, nxt)) for d, tm, h, a, _s in fx) + '</table></div></section>')
    blocks = ''.join(f'<div class="rnd"><h3 class="h3">{r}-й тур</h3><div class="scroll"><table class="tbl res"><tbody>' + ''.join(lg_row(m) for m in sorted(by[r])) + '</tbody></table></div></div>'
                     for r in sorted(by, reverse=True))
    return out + f'<section class="card"><h2 class="h">Результати по турах</h2><div data-page="6">{blocks}</div></section>'


# ---------- Flashscore-like table centre: Таблиця (загальна / вдома / в гостях + форма) · Форма · Більше/Менше · HT/FT · Бомбардири ----------
def lg_ht(code):
    """{(date, home, away): (ht_home, ht_away)} — current season from the CSV stats, older seasons from <code>_ht.json."""
    L = LG[code]
    if 'ht' not in L:
        ht = {}
        for k, v in load(f'leagues/{code}_ht.json', {}).items():
            if k != '_seasons':
                d, h, a = k.split('|')
                ht[(d, h, a)] = tuple(v)
        for k, v in L.get('stats', {}).items():
            if v and v[0] is not None:
                d, h, a = k.split('|')
                ht[(d, h, a)] = (v[0], v[1])
        L['ht'] = ht
    return L['ht']


def fsq(rs):
    """Form as small letter squares, oldest left: В Н П."""
    return '<span class="fsq">' + ''.join(f'<i class="{r}" title="{e(t)}">{"В" if r == "W" else "Н" if r == "D" else "П"}</i>' for r, t in rs) + '</span>'


def flag_cc(cc, nat=None):
    if cc and cc in FLAG_CODES:
        return f'<i class="fl f12 fl-{cc}"></i>'
    c = NTC.get(nat) if nat else None
    if c and c[2] in FLAG_CODES:
        return f'<i class="fl f12 fl-{c[2]}"></i>'
    return ''


def lg_table_centre(code, lab, hl=()):
    ms = sorted(m for m in LG[code]['matches'] if lg_season(m[0]) == lab)
    cur = lab == lg_cur(code)
    nm = lambda t: f'{lg_badge(t, 16)}<a href="{lg_url(t)}">{e(lg_name(t))}</a>'
    sc = load(f'leagues/{code}_scorers.json', {}) if cur else {}
    scorers = ''
    if sc.get('scorers'):
        scorers = ('<div class="scroll"><table class="tbl lgt"><thead><tr><th class="n">#</th><th>Гравець</th><th>Клуб</th><th class="n">Голи</th></tr></thead><tbody>'
                   + ''.join(f'<tr class="{"hl" if x.get("club") in hl else ""}"><td class="n pos">{x.get("rank") or ""}</td><td>{flag_cc(x.get("cc"), x.get("nat"))} {e(x.get("uk") or x["name"])}</td>'
                             f'<td>{nm(x["club"]) if x.get("club") in LG_TEAM else e(x.get("club_en", ""))}</td><td class="n b">{x["goals"]}</td></tr>' for x in sc['scorers'][:25])
                   + f'</tbody></table></div><p class="note">Бомбардирів взято з англійської Вікіпедії (CC BY-SA), станом на {e(sc.get("asof") or sc.get("updated", ""))}; оновлюється щодня.</p>')
    return table_centre(ms, nm, lg_ht(code), scorers, hl=hl,
                        note='Пораховано з результатів: 3 очки за перемогу, далі різниця і забиті; зняті очки не враховані. Форма за останні 5 матчів, найсвіжіший праворуч.',
                        ht_src='Рахунки першого тайму взято з football-data.co.uk.', live=code if cur else None)


def any_name(t):
    if t in LG_TEAM:
        return lg_name(t)
    if t in EUNAME:
        return EUNAME[t]
    return name(t)


def table_centre(ms, nm, ht, scorers='', hl=(), note='', ht_src='', main_html=None, live=None):
    """Flashscore-like box for any league: Таблиця (Загальна/Вдома/В гостях) · Форма · Більше/Менше · HT/FT · Бомбардири.
    ms: [(date, home, away, gh, ga, ...)] of one season; nm(t) → club cell html; ht {(d, h, a): (x, y)}."""
    ms = sorted(m[:5] for m in ms)
    if len(ms) < 10:
        return ''

    def table(side):
        rows = defaultdict(lambda: [0, 0, 0, 0, 0, 0, 0, []])
        for m in ms:
            for t, f, g, home in ((m[1], m[3], m[4], True), (m[2], m[4], m[3], False)):
                if side == 'home' and not home or side == 'away' and home:
                    continue
                r = rows[t]
                r[0] += 1
                r[1 if f > g else 2 if f == g else 3] += 1
                r[4] += f
                r[5] += g
                r[6] += 3 if f > g else 1 if f == g else 0
                o = m[2] if home else m[1]
                r[7].append(('W' if f > g else 'D' if f == g else 'L', f'{day(m[0])}: {any_name(m[1])} {m[3]}:{m[4]} {any_name(m[2])}'))
        order = sorted(rows.items(), key=lambda kv: (-kv[1][6], -(kv[1][4] - kv[1][5]), -kv[1][4], any_name(kv[0])))
        n = len(order)
        trs = ''.join(f'<tr class="{"hl " if t in hl else ""}{"z-top" if i <= 4 and side == "all" else "z-bot" if side == "all" and i > n - 3 and n >= 18 else ""}" data-t="{t}"><td class="n pos">{i}</td><td>{nm(t)}</td>'
                      f'<td class="n">{r[0]}</td><td class="n hide-s">{r[1]}</td><td class="n hide-s">{r[2]}</td><td class="n hide-s">{r[3]}</td>'
                      f'<td class="n">{r[4]}:{r[5]}</td><td class="n hide-s">{f"{r[4] - r[5]:+d}" if r[4] != r[5] else "0"}</td><td class="n b">{r[6]}</td><td class="hide-s">{fsq(r[7][-5:])}</td></tr>'
                      for i, (t, r) in enumerate(order, 1))
        tag = live_tag(live, side, 'pos,team,p,w,d,l,gfga,gd,pts,form5q') if live else ''
        return (f'<div class="scroll"><table class="tbl lgt"{tag}><thead><tr><th class="n">#</th><th>Клуб</th><th class="n">І</th><th class="n hide-s">В</th><th class="n hide-s">Н</th>'
                '<th class="n hide-s">П</th><th class="n">М’ячі</th><th class="n hide-s">РМ</th><th class="n">О</th><th class="hide-s">Форма</th></tr></thead>'
                f'<tbody>{trs}</tbody></table></div>')

    t_all = ('<div class="sg" data-sg><div class="seg">' + ''.join(f'<button type="button" data-st="{k}"{" class=on" if k == "all" else ""}>{v}</button>'
                                                               for k, v in (('all', 'Загальна'), ('home', 'Вдома'), ('away', 'В гостях'))) + '</div>'
             + ''.join(f'<div data-sp="{k}"{"" if k == "all" else " hidden"}>{(main_html if k == "all" and main_html else table(k))}</div>' for k in ('all', 'home', 'away'))
             + (f'<p class="note">{e(note)}</p>' if note else '') + '</div>')
    # form: last 5 matches of each club
    teams = sorted({m[1] for m in ms} | {m[2] for m in ms})
    fr = []
    for t in teams:
        tm = [m for m in ms if t in (m[1], m[2])][-5:]
        p_ = sum({'W': 3, 'D': 1, 'L': 0}[lg_res(m, t)] for m in tm)
        gf = sum(gfga(m, t)[0] for m in tm)
        ga = sum(gfga(m, t)[1] for m in tm)
        fr.append((t, p_, gf, ga, [(lg_res(m, t), f'{day(m[0])}: {any_name(m[1])} {m[3]}:{m[4]} {any_name(m[2])}') for m in tm]))
    fr.sort(key=lambda r: (-r[1], -(r[2] - r[3]), -r[2]))
    form = ('<div class="scroll"><table class="tbl lgt"><thead><tr><th class="n">#</th><th>Клуб</th><th class="n">Очки за 5</th><th class="n">М’ячі</th><th>Матчі</th></tr></thead><tbody>'
            + ''.join(f'<tr class="{"hl" if t in hl else ""}"><td class="n pos">{i}</td><td>{nm(t)}</td><td class="n b">{p_}</td><td class="n">{gf}:{ga}</td><td>{fsq(rs)}</td></tr>' for i, (t, p_, gf, ga, rs) in enumerate(fr, 1))
            + '</tbody></table></div>')
    # over / under
    ou = []
    for t in teams:
        tm = [m for m in ms if t in (m[1], m[2])]
        n = len(tm)
        g = [m[3] + m[4] for m in tm]
        ou.append((t, n, sum(1 for x in g if x > 1.5), sum(1 for x in g if x > 2.5), sum(1 for x in g if x > 3.5), sum(1 for m in tm if m[3] and m[4]), sum(g)))
    ou.sort(key=lambda r: (-r[3] / r[1], -r[6]))
    pc = lambda a, b: f'{round(100 * a / b)}%' if b else '—'
    over = ('<div class="scroll"><table class="tbl lgt"><thead><tr><th class="n">#</th><th>Клуб</th><th class="n">І</th><th class="n">Б 1,5</th><th class="n">Б 2,5</th>'
            '<th class="n">Б 3,5</th><th class="n">Обидві забили</th><th class="n hide-s">Голів за матч</th></tr></thead><tbody>'
            + ''.join(f'<tr><td class="n pos">{i}</td><td>{nm(t)}</td><td class="n">{n}</td><td class="n">{pc(a, n)}</td><td class="n b">{pc(b, n)}</td><td class="n">{pc(c, n)}</td>'
                      f'<td class="n">{pc(bt, n)}</td><td class="n hide-s">{dec(g / n, 2)}</td></tr>' for i, (t, n, a, b, c, bt, g) in enumerate(ou, 1))
            + '</tbody></table></div><p class="note">Частка матчів клубу, у яких на двох забили більше 1,5 / 2,5 / 3,5 гола. Статистика зіграних матчів, не прогноз.</p>')
    # HT/FT
    hm = [(m, ht[(m[0], m[1], m[2])]) for m in ms if (m[0], m[1], m[2]) in ht]
    htft = ''
    if len(hm) >= len(ms) * .8:
        rows = []
        for t in teams:
            x = [(m, h_) for m, h_ in hm if t in (m[1], m[2])]
            if not x:
                continue
            side = lambda m, s: (s[0], s[1]) if m[1] == t else (s[1], s[0])
            lead = [(m, h_) for m, h_ in x if side(m, h_)[0] > side(m, h_)[1]]
            behind = [(m, h_) for m, h_ in x if side(m, h_)[0] < side(m, h_)[1]]
            lw = sum(1 for m, _ in lead if lg_res(m, t) == 'W')
            bn = sum(1 for m, _ in behind if lg_res(m, t) != 'L')
            hp = sum(3 if side(m, h_)[0] > side(m, h_)[1] else 1 if side(m, h_)[0] == side(m, h_)[1] else 0 for m, h_ in x)
            sp = sum(3 if gfga(m, t)[0] > gfga(m, t)[1] else 1 if gfga(m, t)[0] == gfga(m, t)[1] else 0 for m, _ in x) - hp
            rows.append((t, len(x), len(lead), lw, len(behind), bn, hp, sp))
        rows.sort(key=lambda r: -r[6])
        htft = ('<div class="scroll"><table class="tbl lgt"><thead><tr><th class="n">#</th><th>Клуб</th><th class="n">І</th><th class="n">Вели після 1-го тайму</th><th class="n">…і виграли</th>'
                '<th class="n">Поступались</th><th class="n">…і не програли</th><th class="n hide-s">Очки «за 1-й тайм»</th><th class="n hide-s">±2-й тайм</th></tr></thead><tbody>'
                + ''.join(f'<tr><td class="n pos">{i}</td><td>{nm(t)}</td><td class="n">{n}</td><td class="n">{a}</td><td class="n b">{pc(b, a)}</td><td class="n">{c}</td>'
                          f'<td class="n b">{pc(d_, c)}</td><td class="n hide-s">{hp}</td><td class="n hide-s">{sp:+d}</td></tr>' for i, (t, n, a, b, c, d_, hp, sp) in enumerate(rows, 1))
                + '</tbody></table></div><p class="note">«Очки за 1-й тайм» показують, скільки очок клуб мав би, якби матчі закінчувались після першого тайму; «±2-й тайм» показує, скільки очок він виграв або '
                  f'втратив після перерви. {e(ht_src)}</p>')
    parts = [('t', 'Таблиця', t_all), ('f', 'Форма', form), ('o', 'Більше/Менше', over), ('h', 'HT/FT', htft), ('s', 'Бомбардири', scorers)]
    parts = [p for p in parts if p[2]]
    return ('<section class="card sg" data-sg><div class="chips-t">' + ''.join(f'<button type="button" data-st="{k}"{" class=on" if i == 0 else ""}>{v}</button>' for i, (k, v, _h) in enumerate(parts))
            + '</div>' + ''.join(f'<div data-sp="{k}"{"" if i == 0 else " hidden"}>{h}</div>' for i, (k, _v, h) in enumerate(parts)) + '</section>')


# ====================================================================== European cups (owner 21.12)
EU_META = {'ucl': ('liha-chempioniv', 'Ліга чемпіонів', 'Ліги чемпіонів', 'Лізі чемпіонів'),
           'uel': ('liha-yevropy', 'Ліга Європи', 'Ліги Європи', 'Лізі Європи'),
           'uecl': ('liha-konferentsii', 'Ліга конференцій', 'Ліги конференцій', 'Лізі конференцій'),
           'cwc': ('kubok-kubkiv', 'Кубок кубків', 'Кубка кубків', 'Кубку кубків'),
           'fairs': ('kubok-yarmarkiv', 'Кубок ярмарків', 'Кубка ярмарків', 'Кубку ярмарків'),
           'ucup': ('kubok-ukrainy', 'Кубок України', 'Кубка України', 'Кубку України')}
EU_CUPS = ('ucl', 'uel', 'uecl', 'cwc', 'fairs')     # European competitions (the /yevrokubky/ section); ucup lives at /kubok-ukrainy/
EU_STAGE = {'r128': '1/64 фіналу', 'r64': '1/32 фіналу', 'pr': 'Попередній раунд', 'r1': '1-й раунд', 'r2': '2-й раунд', 'r3': '3-й раунд', 'r4': '4-й раунд', 'r32': '1/16 фіналу', 'q1': '1-й кваліфікаційний раунд', 'q2': '2-й кваліфікаційний раунд', 'q3': '3-й кваліфікаційний раунд', 'po': 'Раунд плей-оф',
            'kpo': 'Плей-оф за вихід у 1/8 фіналу', 'r16': '1/8 фіналу', 'qf': 'Чвертьфінал', 'sf': 'Півфінал', 'f': 'Фінал'}
EU_QUAL = ('pr', 'q1', 'q2', 'q3', 'po')
EU_KO = ('r128', 'r64', 'r1', 'r2', 'r3', 'r4', 'r32', 'kpo', 'r16', 'qf', 'sf', 'f')
EUNAME = {}
LG_BY_WIKI = {}
for _c in LG:
    for _t, _cfg in LG[_c]['cfg']['teams'].items():
        if _cfg.get('wiki'):
            LG_BY_WIKI[_cfg['wiki'].replace('_', ' ')] = _t
CRESTS = {p.stem for p in (ROOT / 'src/crests').glob('*.png')} if (ROOT / 'src/crests').exists() else set()


def eu_range(a, b):
    if a == b:
        return day(a, False)
    if a[:7] == b[:7]:
        return f'{int(a[8:])}–{day(b, False)}'
    return f'{day(a, False)} – {day(b, False)}'


EU_SHORT = {'r128': '1/64 фіналу', 'r64': '1/32 фіналу', 'pr': 'Попер. раунд', 'r1': '1-й раунд', 'r2': '2-й раунд', 'r3': '3-й раунд', 'r4': '4-й раунд', 'r32': '1/16 фіналу', 'q1': '1-й кв. раунд', 'q2': '2-й кв. раунд', 'q3': '3-й кв. раунд', 'po': 'Плей-оф кв.', 'kpo': 'Плей-оф', 'r16': '1/8 фіналу',
            'qf': '1/4 фіналу', 'sf': '1/2 фіналу', 'f': 'Фінал'}


def eu_stage(st, short=False):
    if st.startswith('md'):
        return f'{st[2:]}-й тур'
    return (EU_SHORT if short else EU_STAGE).get(st, st)


def eu_badge(i, nm, size=18):
    if i in CRESTS:
        return f'<img class="kitb" src="/crests/{"s/" if size <= 24 else ""}{i}.png" width="{size}" height="{size}" alt="" loading="lazy">'
    ini = ''.join(w[0] for w in re.findall(r'[\wʼ’]+', nm)[:2]).upper()
    return f'<span class="eu-ini" style="width:{size}px;height:{size}px;font-size:{max(7, size // 2.6):.0f}px">{e(ini)}</span>'


_NOISE = {'fc', 'cf', 'ac', 'as', 'sc', 'ssc', 'afc', 'fk', 'sk', 'nk', 'club', 'kv', 'cd', 'sad', 'cfc', 'f', 'c', 'a', 's', 'k'}


def _nrm(x):
    import unicodedata
    x = unicodedata.normalize('NFKD', x).encode('ascii', 'ignore').decode().lower()
    x = re.sub(r'\(.*?\)', ' ', x)
    return ' '.join(w for w in re.findall(r'[a-z0-9]+', x) if w not in _NOISE)


EU_ALIAS = {}                       # history names («Bayern Munich», «Real Madrid CF») → our league club id or a Wikipedia title
for _c in LG:
    for _t, _cfg in LG[_c]['cfg']['teams'].items():
        for _n in [_cfg.get('wiki', '').replace('_', ' '), *_cfg.get('aliases', [])]:
            if _n:
                EU_ALIAS.setdefault(_nrm(_n), ('lg', _t))
for _t, (_lab, _cc) in load('eurocups.json', {'clubs': {}})['clubs'].items():
    for _n in (_t, _lab):
        EU_ALIAS.setdefault(_nrm(_n), ('wiki', _t))


for _n in ('Internazionale', 'FC Internazionale Milano', 'Inter', 'Inter Milan'):
    EU_ALIAS[_nrm(_n)] = ('lg', 'inter')
for _n, _t in (('Frankfurter SG Eintracht', 'frankfurt'), ('Stade Reims', 'reims'), ('AS Saint-Etienne', 'saint-etienne'),
               ('Borussia Monchengladbach', 'gladbach'), ('Koln', 'koln'), ('Hamburger SV', 'hamburg')):
    if any(_t in LG[_c]['cfg']['teams'] for _c in LG):
        EU_ALIAS[_nrm(_n)] = ('lg', _t)
# Ukrainian names for history clubs that have no Wikipedia title in our data (the cup's best-known names; others stay Latin)
EU_HIST_UK = {
    'AFC Ajax': 'Аякс', 'Ajax': 'Аякс', 'SL Benfica': 'Бенфіка', 'Benfica': 'Бенфіка', 'FC Porto': 'Порту', 'Celtic': 'Селтік', 'Celtic FC': 'Селтік',
    'Crvena Zvezda': 'Црвена Звезда', 'FK Crvena Zvezda': 'Црвена Звезда', 'PSV Eindhoven': 'ПСВ', 'PSV': 'ПСВ', 'RSC Anderlecht': 'Андерлехт',
    'Feyenoord': 'Феєнорд', 'Feyenoord Rotterdam': 'Феєнорд', 'CSKA Sofia': 'ЦСКА Софія', 'CDNA Sofia': 'ЦСКА Софія', 'Panathinaikos': 'Панатінаїкос',
    'Steaua Bucuresti': 'Стяуа', 'Rangers': 'Рейнджерс', 'Rangers FC': 'Рейнджерс', 'Rapid Wien': 'Рапід Відень', 'Galatasaray': 'Галатасарай',
    'Standard Liege': 'Стандард Льєж', 'Dukla Praha': 'Дукла Прага', 'IFK Goteborg': 'Гетеборг', 'Partizan Belgrade': 'Партизан',
    'FC Zurich': 'Цюрих', 'Spartak TAZ Trnava': 'Спартак Трнава', 'Legia Warsaw': 'Легія', 'Ujpesti Dozsa SC': 'Уйпешт', 'Spartak Moskva': 'Спартак Москва',
    'Club Brugge': 'Брюгге', 'Club Brugge KV': 'Брюгге', 'Budapesti Vasas': 'Вашаш', 'AC Sparta Praha': 'Спарта Прага', 'Sparta Praha': 'Спарта Прага',
    'Hajduk Split': 'Хайдук', 'Dynamo Dresden': 'Динамо Дрезден', 'Austria Wien': 'Аустрія Відень', 'FK Bodø/Glimt': 'Буде-Глімт',
    'BSC Young Boys': 'Янг Бойз', 'Malmo FF': 'Мальме', 'Olympiakos Piraeus': 'Олімпіакос', 'Hibernian FC': 'Гіберніан', 'Grasshoppers Zurich': 'Грассгоппер',
    'Wiener Sport-Club': 'Вінер Шпорт-Клуб', 'Dundee': 'Данді', 'Gyori ETO': 'Дьйор', 'BFC Dynamo': 'Динамо Берлін', 'Sporting CP': 'Спортінг',
    'Widzew Lodz': 'Відзев', 'Dinamo Bucuresti': 'Динамо Бухарест', 'Dundee United': 'Данді Юнайтед', 'Slavia Praha': 'Славія Прага',
    'PAOK Saloniki': 'ПАОК', 'FC Basel 1893': 'Базель', 'AZ Alkmaar': 'АЗ', 'Djurgårdens IF': 'Юргорден', 'Djurgardens IF': 'Юргорден',
    'SC Wismut Karl-Marx-Stadt': 'Вісмут Карл-Маркс-Штадт', 'Sparta Rotterdam': 'Спарта Роттердам', 'Budapesti Voros Lobogo': 'МТК',
    'Athletic Bilbao': 'Атлетік', 'Athletic Club': 'Атлетік', 'Shakhtar Donetsk': 'Шахтар Донецьк', 'Dinamo Zagreb': 'Динамо Загреб',
    'GNK Dinamo Zagreb': 'Динамо Загреб', 'Fenerbahce': 'Фенербахче', 'Besiktas': 'Бешикташ', 'Beşiktaş': 'Бешикташ', 'Olympiacos': 'Олімпіакос',
    'Red Bull Salzburg': 'Зальцбург', 'FC Red Bull Salzburg': 'Зальцбург', 'FC Kobenhavn': 'Копенгаген', 'FC København': 'Копенгаген',
    'Zenit St. Petersburg': 'Зеніт', 'CSKA Moskva': 'ЦСКА Москва', 'Lokomotiv Moskva': 'Локомотив Москва', 'Sporting Clube de Portugal': 'Спортінг',
    'Sport Lisboa e Benfica': 'Бенфіка', 'APOEL Nikosia': 'АПОЕЛ', 'Maccabi Tel Aviv': 'Маккабі Тель-Авів', 'Ferencvaros': 'Ференцварош',
}


_UKID = {}


def EU_UK_BY_ID():
    """club id (from the link label) → a Ukrainian name found under any of its article titles («R.S.C. Anderlecht», «RSC Anderlecht»)."""
    if not _UKID:
        for t, (lab, _cc) in EU['clubs'].items():
            u = eu_uk(t)
            if u:
                _UKID.setdefault(club_id(t, lab), u)
        _UKID['_'] = ''
    return _UKID


def eu_club(title):
    """(id, Ukrainian name, url or None, badge(size)) for a Wikipedia club article or a history name."""
    if title not in LG_BY_WIKI:
        al = EU_ALIAS.get(_nrm(title))
        if al and al[0] == 'lg':                       # «A.C. Milan» in old articles, «AC Milan» in ours
            t = al[1]
            return t, lg_name(t), lg_url(t), lambda s, t=t: lg_badge(t, s)
        if al and al[1] != title and title not in EU['seasons_titles']:
            return eu_club(al[1])
    t = LG_BY_WIKI.get(title)
    if t:
        return t, lg_name(t), lg_url(t), lambda s, t=t: lg_badge(t, s)
    u = ua_from_title(title)
    if u:
        return u, name(u), f'/team/{u}/', lambda s, u=u: crest(u, s)
    lab, _cc = EU['clubs'].get(title, [title, ''])
    i = club_id(title, lab)
    uk = eu_uk(title) or EU_UK_BY_ID().get(i) or EU_HIST_UK.get(title) or EU_HIST_UK.get(lab) or lab
    uk = re.sub(r'\s*\([^)]*(?:клуб|ФК|футбол)[^)]*\)', '', uk).strip()          # «Пробій (футбольний клуб)» → «Пробій»
    if title in UCUP.get('clubs', {}) and not re.search(r'[а-яіїєґ]', uk.lower()):
        uk = ua_rev_name(re.sub(r'^(?:FSC|FC|SC|FK|PFC|MFC|NK|SK)\s+', '', uk))   # lower-league cup clubs: «Mariupol» → «Маріуполь»-like spelling
    EUNAME[i] = uk
    return i, uk, None, lambda s, i=i, uk=uk: eu_badge(i, uk, s)


def eu_link(title, size=18, bold=False):
    i, nm, url, bd = eu_club(title)
    inner = f'{bd(size)}{"<b>" if bold else ""}{e(nm)}{"</b>" if bold else ""}'
    return f'<a class="lgl" href="{url}">{inner}</a>' if url else f'<span class="lgl">{inner}</span>'


def eu_kyiv(tm):
    if not tm or ':' not in tm:
        return ''
    h, mi = tm.split(':')[:2]
    return f'{(int(h) + 1) % 24:02d}:{mi}'          # Wikipedia gives CET/CEST kick-offs; Kyiv is one hour ahead all year


def eu_matches(code, sk):
    """[(d, tm_kyiv, stage, h_id, a_id, gh, ga, ph, pa, goals_h, goals_a, aet, h_title, a_title)] of one competition season."""
    key_ = (code, sk)
    if key_ in _EU_MS:
        return _EU_MS[key_]
    rows = (EU_ALL.get(sk) or {}).get(code, [])
    # a «Final» heading in a qualifying article (preliminary round) is not the final: only the latest final pair is
    fins = sorted({(m[0], frozenset((m[3], m[4]))) for m in rows if m[2] == 'f'})
    real_f = fins[-1][1] if fins else None
    two_leg = (code == 'fairs' and sk not in ('1963-64', '1964-65')) or (code == 'uel' and sk < '1997') or (code == 'cwc' and sk == '1960-61')
    out, seen, seen_near = [], set(), []
    rows = sorted(rows, key=lambda m: (m[0], m[2] == ''))
    rows = [list(r) for r in rows]
    for r in rows:                                    # known gaps in the articles, from other Wikipedia text (checked 23.12)
        fx = EU_FIX.get((code, sk, r[0], r[3]))
        if fx:
            r[7], r[8] = fx          # a row with a stage first, so it survives the dedupe
    mm = re.match(r'^(\d{4})-(\d{2})$', sk)
    win_ = ((f'{mm.group(1)}-06-01', f'{int(mm.group(1)) + 1}-07-31') if mm and int(mm.group(2)) == (int(mm.group(1)) + 1) % 100
            else (f'{sk}-01-01', f'{sk}-07-31') if re.match(r'^\d{4}$', sk) else None)
    for m in rows:
        h, a = eu_club(m[3])[0], eu_club(m[4])[0]
        st = m[2]
        if st == 'f' and real_f is not None and frozenset((m[3], m[4])) != real_f and fins[-1][0][:4] != m[0][:4]:
            st = 'pr'
        if win_ and not (win_[0] <= m[0] <= win_[1]):     # a redirected article («2023 … final» → the 2024 one) brings another season
            continue
        k = (m[0], frozenset(((h, m[5]), (a, m[6]))))
        k2 = (m[0], frozenset((m[5], m[6])), h)
        k3 = (m[0], frozenset((m[5], m[6])), a)
        near = any(((date.fromisoformat(m[0]) - date.fromisoformat(d0)).days in (-2, -1, 1, 2)) for d0, kk in seen_near
                   if kk == (frozenset(((h, m[5]), (a, m[6]))))) if m[5] is not None else False
        if k in seen or k2 in seen or k3 in seen or near:   # one match under two titles (stage or date off by a day), or both ways round
            continue
        seen.update((k, k2, k3))
        seen_near.append((m[0], frozenset(((h, m[5]), (a, m[6])))))
        out.append((m[0], eu_kyiv(m[1]), st, h, a, m[5], m[6], m[7], m[8], m[9], m[10], m[11], m[3], m[4], m[12] if len(m) > 12 else '', two_leg))
    if code == 'ucup':                                 # the Ukrainian Cup is one match a round (two-legged ties only in a few early seasons)
        for m in out:
            ONE_OFF.add((m[0], m[3], m[4]))
    _EU_MS[key_] = out
    return out


_EU_MS = {}
# (code, season, date, home article) → penalties: the 1994 Ukrainian Cup final article gives 0:0 without the shoot-out
EU_FIX = {('ucup', '1993-94', '1994-05-29', 'FC Chornomorets Odesa'): (5, 3)}   # Chornomorets won 5:3 on penalties


def eu_seasons(code):
    return sorted((sk for sk, c in EU_ALL.items() if c.get(code)), reverse=True)


def eu_cur(code):
    s = eu_seasons(code)
    return s[0] if s else None


def eu_url(code, sk=None):
    base = '/kubok-ukrainy/' if code == 'ucup' else f'/yevrokubky/{EU_META[code][0]}/'
    return base if not sk or sk == eu_cur(code) else f'{base}{sk}/'


def eu_lab(sk):
    return sk.replace('-', '/')


_NTP_EN1 = {}


def NTP_EN1():
    """English name → qid of national-team players, only names that belong to one player."""
    if not _NTP_EN1:
        c = defaultdict(list)
        for p_ in NTP.values():
            if p_['en']:
                c[p_['en']].append(p_['q'])
        _NTP_EN1.update({k: v[0] for k, v in c.items() if len(v) == 1})
        _NTP_EN1['_'] = ''
    return _NTP_EN1


# ---------- Latin names of Ukrainian players (cup scorers without a Ukrainian Wikidata label) ----------
UA_FIRST = set('''demyan demian oleksandr andriy andrii oleksandr serhiy serhii vladyslav artem ihor oleh orest danylo daniil maksym mykola yuriy yurii volodymyr dmytro bohdan taras roman vitaliy vitalii denys ivan pavlo valeriy valerii viktor yevhen mykhailo nazar anatoliy anatolii ruslan vasyl kyrylo illia yaroslav rostyslav stanislav valentyn petro anton oleksiy oleksii vadym yehor heorhiy heorhii arsenii arseniy matviy matvii tymur marko ostap bohdan borys hennadiy hennadii leonid zakhar yan ihor eduard emil oleksa sviatoslav sviatoslav vsevolod myroslav yaroslav fedir hryhoriy hryhorii semen stepan timur tymofiy tymofii vladyslav vladimir maksim kostiantyn kostyantyn yakiv yevheniy ilya vladislav artur danyil'''.split())
UA_SUF = ('enko', 'nko', 'chuk', 'iuk', 'yuk', 'uk', 'skyi', 'skyy', 'tskyi', 'skiy', 'ak', 'iak', 'yak', 'ets', 'ych', 'ko', 'shyn', 'yn', 'iv', 'ov', 'ev', 'ka', 'iy', 'ii', 'nyk', 'chak')
RULES = [('shch', 'щ'), ('zgh', 'зг'), ('tskyi', 'цький'), ('tskyy', 'цький'), ('skyi', 'ський'), ('skyy', 'ський'), ('skiy', 'ський'), ('zkyi', 'зький'),
         ('kh', 'х'), ('zh', 'ж'), ('ts', 'ц'), ('ch', 'ч'), ('sh', 'ш'),
         ('yu', 'ю'), ('iu', 'ю'), ('ya', 'я'), ('ia', 'я'), ('ye', 'є'), ('ie', 'є'), ('yi', 'ї'), ('yo', 'йо'), ('io', 'ьо'),
         ('a', 'а'), ('b', 'б'), ('v', 'в'), ('h', 'г'), ('g', 'ґ'), ('d', 'д'), ('e', 'е'), ('z', 'з'), ('y', 'и'), ('i', 'і'), ('k', 'к'), ('l', 'л'),
         ('m', 'м'), ('n', 'н'), ('o', 'о'), ('p', 'п'), ('r', 'р'), ('s', 'с'), ('t', 'т'), ('u', 'у'), ('f', 'ф'), ('w', 'в'), ('x', 'кс'), ('c', 'к'), ('j', 'й'), ('q', 'к')]
VOW = 'аеєиіїоуюя'
UA_WORD = {'demyan': 'Дем’ян', 'demian': 'Дем’ян', 'lviv': 'Львів', 'kyiv': 'Київ', 'kiev': 'Київ', 'odesa': 'Одеса', 'odessa': 'Одеса', 'kharkiv': 'Харків', 'dnipro': 'Дніпро', 'daniil': 'Даниїл', 'illia': 'Ілля', 'ilya': 'Ілля'}


def rev_word(w):
    lw = w.lower()
    if lw in UA_WORD:
        return UA_WORD[lw]
    if lw.endswith(('pil', 'pol')) and len(lw) > 4:                 # Ternopil, Mariupol, Nikopol: soft ending
        return rev_word(w[:-3]) + ('піль' if lw.endswith('pil') else 'поль')
    out, i = '', 0
    while i < len(lw):
        if lw.startswith('iy', i) and i + 2 == len(lw):        # Andriy, Serhiy
            out += 'ій'; i += 2; continue
        if lw.startswith('ii', i) and i + 2 == len(lw):        # Andrii
            out += 'ій'; i += 2; continue
        if lw.startswith('yi', i) and i + 2 == len(lw):        # Lepskyi handled above; -yi → -ий
            out += 'ий'; i += 2; continue
        if lw[i] == 'y' and i + 1 < len(lw) and lw[i + 1] in 'aeiuo' and (i == 0 or (out and out[-1] in VOW)):
            pass
        for a, b in RULES:
            if lw.startswith(a, i):
                if a in ('yu', 'ya', 'ye', 'yi') and i > 0 and out and out[-1] not in VOW and a != 'yi':
                    b = 'ь' + b if out[-1] in 'лнтдсзц' else b          # Kyslenko… vs Syomka (с+ьо)
                if a == 'y' and i + 1 == len(lw) and out and out[-1] in VOW:
                    b = 'й'
                if a == 'yo' and out and out[-1] not in VOW:
                    b = 'ьо'
                out += b; i += len(a); break
        else:
            out += lw[i]; i += 1
    return out[:1].upper() + out[1:]


def ua_looks(name):
    w = re.findall(r"[A-Za-z']+", name)
    if not w or re.search(r'[^A-Za-z\s\'\-.]', name):
        return False
    if len(w) >= 2 and w[0].lower() in UA_FIRST:
        return True
    return w[-1].lower().endswith(UA_SUF)


def ua_rev_name(name):
    return ' '.join(rev_word(x) for x in name.replace("'", '').split())



def _lat_key(x):
    import unicodedata
    x = unicodedata.normalize('NFKD', x).encode('ascii', 'ignore').decode().lower()
    x = re.sub(r'[^a-z ]', '', x)
    for a, b in (('shch', 'sc'), ('kh', 'h'), ('iy', 'i'), ('ii', 'i'), ('yi', 'i'), ('y', 'i'), ('ie', 'e'), ('ye', 'e'), ('iu', 'u'), ('yu', 'u'), ('ia', 'a'), ('ya', 'a')):
        x = x.replace(a, b)
    return ' '.join(x.split())


_PLK = None


def upl_player_by_latin(en):
    """«Andriy Fesenko» → «Андрій Фесенко» when the player is in the current UPL squads (upl.ua names); a surname alone only if unique."""
    global _PLK
    if _PLK is None:
        full, sur = {}, defaultdict(set)
        for v in PLAYERS.values():
            nm = p_name(v)
            k = _lat_key(translit(nm).replace('-', ' '))
            full[k] = nm
            sur[k.split()[-1]].add(nm)
        _PLK = (full, {k: next(iter(v)) for k, v in sur.items() if len(v) == 1})
    k = _lat_key(en)
    return _PLK[0].get(k) or (_PLK[1].get(k) if ' ' not in k else None)


def ua_from_latin(en):
    en = re.sub(r'\s*\([^)]*\)', '', en or '').strip()
    if not en or re.search(r'[а-яіїєґ]', en.lower()):
        return en
    return upl_player_by_latin(en) or (ua_rev_name(en) if ua_looks(en) else en)


def eu_pname(g):
    """Scorer's name: the Ukrainian Wikidata label, tidied («Батраков Олексій Андрійович» → «Олексій Батраков», no «(футболіст, 1997)»)."""
    art = g[3] if len(g) > 3 and g[3] else ''
    u = re.sub(r'\s*\([^)]*\)', '', EUN['players'].get(art, '') if art else '').strip()
    if not u and art:                                  # a redirected article («Serhii Rebrov»): the national-team player by English name
        q = NTP_EN1().get(re.sub(r'\s*\([^)]*\)', '', art).strip())
        if q:
            return ntp_name(NTP[q])
    w = u.split()
    if len(w) == 3 and re.search(r'(ович|евич|йович|івна|ївна|овна)$', w[2]):
        u = f'{w[1]} {w[0]}'
    elif u:                                            # full Wikidata labels («Ерлінг Браут Голанн») → the name fans know
        en = re.sub(r'\s*\([^)]*\)', '', art).strip()
        u = sc_name({'name': en, 'uk': u})
        w, ew = u.split(), en.split()
        if len(w) == 2 and len(ew) == 2 and _lat_key(translit(w[0])) == _lat_key(ew[1]) != _lat_key(ew[0]):
            u = f'{w[1]} {w[0]}'                         # «Горбач Ігор» (surname first in Wikidata) → «Ігор Горбач»
    return u or ua_from_latin(re.sub(r'\s*\([^)]*\)', '', art).strip() or g[0])


def eu_goal_line(gl, n):
    """Scorers of one side, only when the list adds up to the score (Wikipedia sometimes lags); «Ямал 7′, 45+1′» for repeats."""
    if not gl or len(gl) != n:
        return ''
    by = {}
    for g in gl:
        k = (eu_pname(g), g[2] == 'og', eu_purl(g))
        by.setdefault(k, []).append(f'{g[1]}′' + (' пен.' if g[2] == 'pen' else ''))
    # HTML: names link to the player's page when we have one (national team players by Wikidata qid)
    return ', '.join((f'<a href="{u}">{e(nm_)}</a>' if u else e(nm_)) + f' {e(", ".join(ms))}' + (' (автогол)' if og else '')
                     for (nm_, og, u), ms in by.items())


EU_PQ = EUN.get('pq', {})


def eu_purl(g):
    """Our page of a scorer: /gravets/… when his Wikipedia article's Wikidata item has a national-team page."""
    art = g[3] if len(g) > 3 and g[3] else ''
    q = (EU_PQ.get(art) or NTP_EN1().get(re.sub(r'\s*\([^)]*\)', '', art).strip()) or None) if art else None
    return ntp_url(q) if q and q in NTP else None


def eu_row(m, focus=None):
    d, tm, st, h, a, gh, ga = m[:7]
    played = gh is not None
    lab = (day(d, False) + (f'<br>{tm}' if tm and not played else ''))
    sc = (f'<span class="hm-s">{gh}<br>{ga}</span>' if played else '<span class="hm-s hm-t">—</span>')
    extra = ''
    if played and m[7] is not None:
        extra = f'<div class="note eu-g">пенальті {m[7]}:{m[8]}</div>'
    elif played and m[11]:
        extra = '<div class="note eu-g">після додаткового часу</div>'
    gs = [x for x in (eu_goal_line(m[9], gh) if played else '', eu_goal_line(m[10], ga) if played else '') if x]
    if gs:
        extra += f'<div class="note eu-g">⚽ {" · ".join(gs)}</div>'
    return (f'<div class="hm-row{" eu-me" if focus and focus in (h, a) else ""}"><span class="hm-l">{lab}</span><span class="hm-m">{eu_link(m[12], 16)}{eu_link(m[13], 16)}{extra}</span>{sc}</div>')


def eu_table(ms):
    """League-phase standings: points, goal difference, goals, away goals, wins, away wins (UEFA's first tie-breakers)."""
    rows = defaultdict(lambda: [0, 0, 0, 0, 0, 0, 0, 0, 0])      # p w d l gf ga pts away_gf away_w
    for m in ms:
        if m[5] is None:
            continue
        for t, f, g, home in ((m[3], m[5], m[6], True), (m[4], m[6], m[5], False)):
            r = rows[t]
            r[0] += 1
            r[1 if f > g else 2 if f == g else 3] += 1
            r[4] += f
            r[5] += g
            r[6] += 3 if f > g else 1 if f == g else 0
            if not home:
                r[7] += f
                r[8] += 1 if f > g else 0
    teams = {m[3] for m in ms} | {m[4] for m in ms}
    for t in teams:
        rows[t]
    return sorted(rows.items(), key=lambda kv: (-kv[1][6], -(kv[1][4] - kv[1][5]), -kv[1][4], -kv[1][7], -kv[1][1], -kv[1][8], EUNAME.get(kv[0]) or any_name(kv[0])))


def eu_cell(m_titles):
    return lambda t: eu_link(m_titles.get(t, t), 18)


def eu_table_html(code, ms, hl):
    order = eu_table(ms)
    titles = {m[3]: m[12] for m in ms} | {m[4]: m[13] for m in ms}
    trs = ''
    for i, (t, r) in enumerate(order, 1):
        z = 'z1' if i <= 8 else 'z2' if i <= 24 else 'z3'
        gd = r[4] - r[5]
        trs += (f'<tr id="r-{t}" class="{"hl" if t in hl else ""}" data-t="{t}"><td class="n"><span class="zq {z}">{i}</span></td><td class="eu-c">{eu_link(titles[t], 18, t in hl)}</td>'
                f'<td class="n">{r[0]}</td><td class="n hide-s">{r[1]}</td><td class="n hide-s">{r[2]}</td><td class="n hide-s">{r[3]}</td><td class="n">{r[4]}:{r[5]}</td>'
                f'<td class="n hide-s">{f"{gd:+d}" if gd else "0"}</td><td class="n b">{r[6]}</td></tr>')
    leg = ('<p class="note eu-leg"><span class="zq z1">1</span> 1–8: одразу в 1/8 фіналу<br><span class="zq z2">9</span> 9–24: плей-оф за вихід у 1/8<br>'
           '25–36: вибувають. При рівних очках вище той, у кого краща різниця м’ячів, потім більше забитих, забитих на виїзді та перемог.</p>')
    return (f'<div class="scroll"><table class="tbl lgt eu-t"><thead><tr><th class="n">#</th><th>Клуб</th><th class="n">І</th><th class="n hide-s">В</th>'
            f'<th class="n hide-s">Н</th><th class="n hide-s">П</th><th class="n">М’ячі</th><th class="n hide-s">РМ</th><th class="n">О</th></tr></thead><tbody>{trs}</tbody></table></div>{leg}')


EU_EXTRA = {}
AWAY_WIN = set()
REPLAY = set()


ONE_OFF = set()
EU_OUT_LOC = {'pr': 'у попередньому раунді', 'q1': 'у 1-му кваліфікаційному раунді', 'q2': 'у 2-му кваліфікаційному раунді', 'q3': 'у 3-му кваліфікаційному раунді',
              'po': 'у раунді плей-оф', 'kpo': 'у стикових матчах за 1/8', 'r16': 'в 1/8 фіналу', 'qf': 'у чвертьфіналі', 'sf': 'у півфіналі', 'f': 'у фіналі'}


def eu_ties(ms):
    """Two-legged ties of one stage: [(first_leg, second_leg or None, winner id or None)] in first-leg order."""
    by = {}
    for m in ms:
        k = frozenset((m[3], m[4]))
        by.setdefault(k, []).append(m)
    out = []
    for legs in by.values():
        legs.sort()
        a, b = legs[0], (legs[1] if len(legs) > 1 else None)
        win = None
        if b is None and a[5] is not None and (a[2] == 'f' or (a[0], a[3], a[4]) in ONE_OFF):
            if (a[5], a[7] or 0) != (a[6], a[8] or 0):      # a level one-off final without a shoot-out in the data: no winner shown
                win = a[3] if (a[5], a[7] or 0) > (a[6], a[8] or 0) else a[4]
        elif b is not None and b[5] is not None and a[5] is not None:
            x = a[5] + b[6]          # club a[3] over both legs
            y = a[6] + b[5]
            if x != y:
                win = a[3] if x > y else a[4]
            elif b[7] is not None:
                win = b[3] if b[7] > b[8] else b[4]
            elif b[0] < '2021-07-01' and b[6] != a[6]:   # away goals (abolished by UEFA in 2021)
                win = a[3] if b[6] > a[6] else a[4]
                AWAY_WIN.add((a[0], a[3], a[4]))
        if len(legs) > 2:
            EU_EXTRA[(a[0], a[3], a[4])] = legs[2:]          # replays (1950s–70s)
        last = legs[-1]
        from datetime import date as _d
        gap = (_d.fromisoformat(last[0]) - _d.fromisoformat(legs[-2][0])).days if len(legs) > 1 else 99
        rep = len(legs) > 2 or (len(legs) == 2 and (gap <= 4 or (a[2] == 'f' and not (len(a) > 15 and a[15]))))
        if rep and last[5] is not None:
            # a replay (one-off final again two days later, or a third match after two legs) decides the tie by itself
            if last[5] != last[6]:
                win = last[3] if last[5] > last[6] else last[4]
            elif last[7] is not None:
                win = last[3] if last[7] > last[8] else last[4]
            REPLAY.add((a[0], a[3], a[4]))
        wt = next((m[14] for m in legs if len(m) > 14 and m[14]), '')
        if wt:                                              # the history source names the tie winner (replays, coin tosses)
            wid = eu_club(wt)[0]
            win = wid if wid in (a[3], a[4]) else win
        out.append((a, b, win))
    return sorted(out, key=lambda x: x[0][0])


def eu_tie_html(a, b, win, hl):
    """One tie, Flashscore-like: two club lines with each leg's goals and the aggregate; scorers fold away under «Голи»."""
    legs = [m for m in (a, b) if m] + EU_EXTRA.get((a[0], a[3], a[4]), [])
    t1, t2 = a[3], a[4]

    def g(m, t):
        if m[5] is None:
            return None
        return m[5] if m[3] == t else m[6]
    cells = {}
    for t in (t1, t2):
        xs = [g(m, t) for m in legs]
        cells[t] = xs
    both = all(x is not None for x in cells[t1])
    agg = {t: sum(cells[t]) for t in (t1, t2)} if both and len(legs) == 2 and (a[0], a[3], a[4]) not in REPLAY else None
    pens = next(((m[7], m[8], m[3]) for m in legs if m[7] is not None), None)

    def line(t, title):
        xs = ''.join(f'<span class="eu-l">{"–" if x is None else x}</span>' for x in cells[t])
        ag = f'<span class="eu-a">{agg[t]}</span>' if agg else ''
        pn = ''
        if pens:
            pn = f'<span class="eu-p">({pens[0] if pens[2] == t else pens[1]})</span>'
        return f'<div class="eu-tl{" eu-w" if win == t else ""}"><span class="eu-n">{eu_link(title, 16, win == t)}</span>{pn}{xs}{ag}</div>'
    when = ' і '.join(day(m[0], False) for m in legs) if len(legs) == 2 and legs[0][0][:7] != legs[1][0][:7] else eu_range(legs[0][0], legs[-1][0])
    if legs[0][0][:4] != TODAY[:4] and int(legs[0][0][:4]) < int(TODAY[:4]) - 1:
        when += f' {legs[-1][0][:4]}'
    note = [when]
    if len(legs) > 2 or (a[0], a[3], a[4]) in REPLAY:
        note.append('з перегравання')
    if any(m[11] for m in legs):
        note.append('після додаткового часу')
    if pens:
        note.append('по пенальті')
    elif (a[0], a[3], a[4]) in AWAY_WIN:
        note.append('за голами на виїзді')
    gl = []
    for m in legs:
        x = [y for y in (eu_goal_line(m[9], m[5]) if m[5] is not None else '', eu_goal_line(m[10], m[6]) if m[5] is not None else '') if y]
        if x:
            gl.append(f'<div>{day(m[0], False)}: {" · ".join(x)}</div>')
    goals = f'<details class="eu-gd"><summary>Голи</summary>{"".join(gl)}</details>' if gl else ''
    return (f'<div class="eu-tie{" eu-me" if t1 in hl or t2 in hl else ""}">{line(t1, a[12])}{line(t2, a[13])}'
            f'<div class="note eu-g">{e(" · ".join(note))}</div>{goals}</div>')


def eu_scorers(ms, limit=20):
    c = defaultdict(lambda: [0, 0, None, '', None])
    complete = 0
    for m in ms:
        if m[5] is None:
            continue
        ok_h = len(m[9]) == m[5]
        ok_a = len(m[10]) == m[6]
        complete += ok_h and ok_a
        for gl, ok, side in ((m[9], ok_h, m[12]), (m[10], ok_a, m[13])):
            if not ok:
                continue
            for g in gl:
                if g[2] == 'og':
                    continue
                k = (g[3] if len(g) > 3 and g[3] else g[0])
                r = c[k]
                r[0] += 1
                r[1] += g[2] == 'pen'
                r[2] = side
                r[3] = eu_pname(g)
                r[4] = eu_purl(g)
    merged = {}                                        # the same player written two ways («Horbach» and «Ihor Horbach»): one row
    for k, r in c.items():
        mk = (r[3], r[2])
        if mk in merged:
            m_ = merged[mk][1]
            m_[0] += r[0]
            m_[1] += r[1]
            m_[4] = m_[4] or r[4]
        else:
            merged[mk] = (k, list(r))
    top = sorted(merged.values(), key=lambda kv: (-kv[1][0], kv[1][1], kv[1][3]))[:limit]
    if not top:
        return ''
    played = sum(1 for m in ms if m[5] is not None)
    trs = ''.join(f'<tr><td class="n">{i}</td><td>{(chr(60) + "a href=" + chr(34) + r[4] + chr(34) + chr(62) + e(r[3]) + "</a>") if r[4] else e(r[3])}</td><td>{eu_link(r[2], 16)}</td><td class="n b">{r[0]}</td><td class="n hide-s">{r[1] or ""}</td></tr>'
                  for i, (_k, r) in enumerate(top, 1))
    return (f'<section class="card"><h2 class="h">Бомбардири</h2><div class="scroll"><table class="tbl lgt"><thead><tr><th class="n">#</th><th>Гравець</th><th>Клуб</th>'
            f'<th class="n">Голи</th><th class="n hide-s">З пенальті</th></tr></thead><tbody>{trs}</tbody></table></div>'
            f'<p class="note">Пораховано з {complete} з {played} зіграних матчів, у яких список голів повний (Вікіпедія, CC BY-SA). Автоголи не враховано.</p></section>')


def eu_status(code, ms):
    lp = [m for m in ms if m[2].startswith('md')]
    fin = [m for m in ms if m[2] == 'f']
    if fin and fin[0][5] is not None:
        a, _b, w = eu_ties(fin)[0]
        return f'Переможець: {eu_club(a[12] if w == a[3] else a[13])[1]}'
    ko = [m for m in ms if m[2] in EU_KO and m[5] is not None]
    if ko:
        last = max((m[2] for m in ko), key=EU_KO.index)
        nxt = sorted((m for m in ms if m[2] in EU_KO and m[5] is None and EU_KO.index(m[2]) > EU_KO.index(last)), key=lambda m: m[0])
        if nxt:
            return f'Зіграно {EU_STAGE[last].lower()}. Далі {EU_STAGE[nxt[0][2]].lower()}, {day(nxt[0][0], False)}'
        if any(m[2] == last and m[5] is None for m in ms):
            return f'Триває {EU_STAGE[last].lower()}'
        return f'Зіграно {EU_STAGE[last].lower()}'
    if lp:
        done = sorted({m[2] for m in lp if m[5] is not None}, key=lambda s: int(s[2:]))
        nxt = sorted({m[2] for m in lp if m[5] is None}, key=lambda s: int(s[2:]))
        tot = len({m[2] for m in lp})
        full = len([x for x in done if all(m[5] is not None for m in lp if m[2] == x)])
        s_ = (f'Основний етап зіграно, попереду плей-оф' if full == tot else
              f'Основний етап: {full} з {tot} {plural(tot, "туру", "турів", "турів")} зіграно · {len({m[3] for m in lp} | {m[4] for m in lp})} клубів')
        if nxt:
            ds = sorted({m[0] for m in lp if m[2] == nxt[0]})
            s_ += f' · далі {nxt[0][2:]}-й тур {eu_range(ds[0], ds[-1])}'
        return s_
    return 'Кваліфікація'


def eu_name(code, sk):
    if code == 'ucl' and sk < '1992':
        return 'Кубок чемпіонів'
    if code == 'uel' and sk < '2009':
        return 'Кубок УЄФА'
    return EU_META[code][1]


def eu_final(code, sk):
    """(winner title, loser title, score text) of a season's final, or None."""
    fm = [m for m in eu_matches(code, sk) if m[2] == 'f' and m[5] is not None]
    if not fm:
        return None
    a, _b, w = eu_ties(fm)[0]
    legs = [m for m in (a, _b) if m] + EU_EXTRA.get((a[0], a[3], a[4]), [])
    last = legs[-1]
    if not w:
        return None
    wt, lt = (last[12], last[13]) if w == last[3] else (last[13], last[12])
    f, g = (last[5], last[6]) if w == last[3] else (last[6], last[5])
    txt = f'{f}:{g}'
    if last[7] is not None:
        txt += f', пен. {last[7] if w == last[3] else last[8]}:{last[8] if w == last[3] else last[7]}'
    elif last[11]:
        txt += ' д. ч.'
    if (a[0], a[3], a[4]) in REPLAY:
        txt += ' (перегравання)'
    elif len(legs) == 2:                                        # two-legged finals (UEFA Cup until 1997, Fairs Cup)
        wid = w
        x = sum(m[5] if m[3] == wid else m[6] for m in legs)
        y = sum(m[6] if m[3] == wid else m[5] for m in legs)
        txt = f'{legs[0][5]}:{legs[0][6]} і {legs[1][5]}:{legs[1][6]}, сумарно {x}:{y}'
        if last[7] is not None:
            txt += f', пен. {last[7] if w == last[3] else last[8]}:{last[8] if w == last[3] else last[7]}'
        elif x == y and (a[0], a[3], a[4]) in AWAY_WIN:
            txt += ', за голами на виїзді'
    return wt, lt, txt


EU_ARCH_NOTE = {'ucup': 'Кубок України розігрують з 1992 року. Ранні раунди нижчих ліг у Вікіпедії подекуди без протоколів, тож у старих сезонах вони можуть бути неповні.',
                'ucl': 'До 1992/93 турнір називався Кубком європейських чемпіонів.', 'uel': 'До 2009/10 турнір називався Кубком УЄФА; до 1971 його попередником був Кубок ярмарків.',
                'cwc': 'Кубок володарів кубків розігрували з 1960/61 по 1998/99.', 'fairs': 'Кубок ярмарків розігрували з 1955 по 1971 рік; потім його замінив Кубок УЄФА.'}


def eu_archive(code):
    rows, wins = '', defaultdict(int)
    for s_ in eu_seasons(code):
        fx = eu_final(code, s_)
        if fx:
            wins[eu_club(fx[0])[1]] += 1
        rows += (f'<tr><td><a href="{eu_url(code, s_)}">{eu_lab(s_)}</a></td><td>{eu_link(fx[0], 16, True) if fx else "—"}'
                 f'{f"<div class=\"note show-s\">{e(fx[2])}</div>" if fx else ""}</td>'
                 f'<td class="hide-s">{eu_link(fx[1], 16) if fx else ""}</td><td class="n hide-s">{e(fx[2]) if fx else ""}</td></tr>')
    top = sorted(wins.items(), key=lambda kv: -kv[1])[:10]
    tops = ('<section class="card"><h2 class="h">Найбільше перемог</h2><ol class="eu-top">' + ''.join(f'<li><b>{e(n)}</b> <span class="note">{k}</span></li>' for n, k in top) + '</ol></section>') if top else ''
    return (f'{tops}<section class="card"><h2 class="h">Усі сезони й фінали</h2><div class="scroll"><table class="tbl lgt eu-arch"><thead><tr><th>Сезон</th><th>Переможець</th>'
            f'<th class="hide-s">Фінал з</th><th class="n hide-s">Рахунок</th></tr></thead><tbody>{rows}</tbody></table></div>'
            f'<p class="note">{EU_ARCH_NOTE.get(code, "")} Джерела: англійська Вікіпедія (статті сезонів, CC BY-SA)'
            + ('. ' if code == 'ucup' else ', для частини старих сезонів engsoccerdata та openfootball (CC0). ')
            + ('Усі матчі клубу в Кубку є на його сторінці, вкладка «Кубок України».' if code == 'ucup' else 'Матчі українських клубів у єврокубках з 1967 року є на сторінках клубів.') + '</p></section>')


def eu_season_page(code, sk):
    slug, nm_, gen_, loc_ = EU_META[code]
    ms = eu_matches(code, sk)
    lab = eu_lab(sk)
    ua = sorted({x for m in ms for x in (m[3], m[4]) if x in T})
    lp = [m for m in ms if m[2].startswith('md')]
    tabs = []
    if lp:
        tm = [(m[0], m[3], m[4], m[5], m[6]) for m in lp if m[5] is not None]
        chips = ''.join(f'<a class="eu-jump" href="#r-{u}">{e(name(u))}: {next(i for i, (t, _r) in enumerate(eu_table(lp), 1) if t == u)}-е місце ↓</a>' for u in ua if any(u in (m[3], m[4]) for m in lp))
        titles = {m[3]: m[12] for m in lp} | {m[4]: m[13] for m in lp}
        tbl = table_centre(tm, eu_cell(titles), {}, hl=tuple(ua), main_html=chips + eu_table_html(code, lp, ua)) if len(tm) >= 10 else ''
        tabs.append(('tablytsia', 'Таблиця', tbl or f'<section class="card">{chips}{eu_table_html(code, lp, ua)}</section>'))
        rounds = sorted({m[2] for m in lp}, key=lambda s: int(s[2:]))
        open_ = next((r for r in rounds if any(m[5] is None for m in lp if m[2] == r)), rounds[-1])
        cards = ''
        for r in sorted(rounds, key=lambda r: (r != open_, -int(r[2:]))):
            rm = sorted(m for m in lp if m[2] == r)
            ds = sorted({m[0] for m in rm})
            head_ = f'{r[2:]}-й тур · {eu_range(ds[0], ds[-1])}'
            body = ''.join(eu_row(m, None) for m in rm)
            cards += (f'<section class="card"><div class="k-acc">{head_}</div>{body}</section>' if r == open_
                      else f'<details class="card eu-r"><summary class="k-acc">{head_}</summary>{body}</details>')
        tabs.append(('matchi', 'Матчі', cards))
    grp = [m for m in ms if re.match(r'^[gh][A-L]$', m[2])]
    if grp:
        html_ = ''
        for ph, title_ in (('g', 'Груповий етап'), ('h', '2-й груповий етап')):
            gs = sorted({m[2] for m in grp if m[2][0] == ph})
            if not gs:
                continue
            if ph == 'h' or any(m[2][0] == 'h' for m in grp):
                html_ += f'<h2 class="h eu-ph">{title_}</h2>'
            for g in gs:
                gm = sorted(m for m in grp if m[2] == g)
                titles = {m[3]: m[12] for m in gm} | {m[4]: m[13] for m in gm}
                order = eu_table(gm)
                trs = ''.join(f'<tr class="{"hl" if t in ua else ""}"><td class="n"><span class="zq {"z1" if i <= 2 else "z3"}">{i}</span></td><td class="eu-c">{eu_link(titles[t], 18, t in ua)}</td>'
                              f'<td class="n">{r[0]}</td><td class="n hide-s">{r[1]}</td><td class="n hide-s">{r[2]}</td><td class="n hide-s">{r[3]}</td><td class="n">{r[4]}:{r[5]}</td><td class="n b">{r[6]}</td></tr>'
                              for i, (t, r) in enumerate(order, 1))
                html_ += (f'<section class="card{" eu-me" if any(t in ua for t in titles) else ""}"><h3 class="h3">Група {g[1]}</h3><div class="scroll"><table class="tbl lgt eu-t"><thead><tr><th class="n">#</th><th>Клуб</th>'
                          f'<th class="n">І</th><th class="n hide-s">В</th><th class="n hide-s">Н</th><th class="n hide-s">П</th><th class="n">М’ячі</th><th class="n">О</th></tr></thead><tbody>{trs}</tbody></table></div>'
                          f'<details class="eu-r"><summary class="note">Матчі групи</summary>{"".join(eu_row(m) for m in gm)}</details></section>')
        pts_note = ' Очки пораховано за правилом 3 за перемогу; до 1995 року за перемогу давали 2, тож порядок у таблиці може відрізнятися від тогочасного.' if sk < '1995' else ''
        html_ += f'<p class="note">Дві перші команди групи виходили далі.{pts_note}</p>'
        tabs.append(('hrupy', 'Групи', html_))
    ko = [m for m in ms if m[2] in EU_KO]
    if ko:
        html_ = ''
        hl = () if code == 'ucup' else ua                  # in the Ukrainian Cup every club is Ukrainian: no highlight
        stages = [st for st in EU_KO if any(m[2] == st for m in ko)]
        alive = None
        for n_, st in enumerate(reversed(stages)):         # the newest round first and open, earlier ones folded
            tt = eu_ties([m for m in ko if m[2] == st])
            body = ''.join(eu_tie_html(a, b, w, hl) for a, b, w in tt)
            if n_ == 0:
                html_ += f'<section class="card"><h2 class="h">{EU_STAGE[st]}</h2>{body}</section>'
            else:
                html_ += (f'<details class="card eu-r"><summary class="k-acc">{EU_STAGE[st]} · {len(tt)} {plural(len(tt), "пара", "пари", "пар")}</summary>{body}</details>')
        last_done = next((st for st in reversed(stages) if all(m[5] is not None for m in ko if m[2] == st)), None)
        nxt = next((st for st in reversed(stages) if any(m[5] is None for m in ko if m[2] == st)), None)
        if code == 'ucup' and not alive:
            alive = ('<section class="card eu-how"><p class="note">Кубок України грають на вибування: один матч, переможець проходить далі, '
                     'а при нічиїй переможця визначає додатковий час або серія пенальті.</p></section>')
        if False and code == 'ucup' and last_done and last_done != 'f':
            win = []
            for a, b, w in eu_ties([m for m in ko if m[2] == last_done]):
                if w:
                    win.append(a[12] if w == a[3] else a[13])
            if win:
                lead = (f'Зіграно {EU_STAGE[last_done].lower()}. ' + (f'Далі {EU_STAGE[nxt].lower()}.' if nxt else 'Пари наступного раунду ще не визначені.'))
                alive = (f'<section class="card"><h2 class="h">Хто ще в турнірі</h2><p class="note">{e(lead)} Кубок грають на вибування: '
                         f'один матч, переможець проходить далі, при нічиїй б’ють пенальті.</p><div class="eu-alive">'
                         + ''.join(eu_link(x, 22) for x in sorted(win, key=lambda x: eu_club(x)[1])) + '</div></section>')
        tabs.append(('pleiof', 'Плей-оф', (alive or '') + html_))
    q = [m for m in ms if m[2] in EU_QUAL]
    if q:
        html_ = ''
        mine = [x for x in eu_ties(q) if x[0][3] in ua or x[0][4] in ua]
        if mine:
            html_ += '<section class="card"><h2 class="h">Українські клуби</h2>' + ''.join(eu_tie_html(a, b, w, ua) for a, b, w in mine) + '</section>'
        for st in EU_QUAL:
            sm = [m for m in q if m[2] == st]
            if sm:
                tt = eu_ties(sm)
                html_ += (f'<details class="card eu-r"><summary class="k-acc">{EU_STAGE[st]} · {len(tt)} {plural(len(tt), "пара", "пари", "пар")}</summary>'
                          + ''.join(eu_tie_html(a, b, w, ua) for a, b, w in tt) + '</details>')
        tabs.append(('kvalifikatsiia', 'Кваліфікація', html_))
    sc = eu_scorers(ms)
    if sc:
        tabs.append(('bombardyry', 'Бомбардири', sc))
    others = [s for s in eu_seasons(code) if s != sk]
    tabs.append(('arkhiv', 'Архів', eu_archive(code)))
    status = eu_status(code, ms)
    nm_ = eu_name(code, sk)
    hist_ = EU_SRC.get((sk, code)) == 'hist'
    src_ = ('engsoccerdata (рахунки й пари, GPL)' if sk < '2011' else 'openfootball (CC0)') if hist_ else ''
    sc_note = 'Голів і бомбардирів для цього сезону в нашому джерелі немає.' if hist_ else ''
    hero = (f'<div class="ch-top"><span class="eu-cup">🏆</span><div class="ch-t"><h1 class="h">{nm_} {lab}</h1><div class="sub">{e(status)}</div>'
            + (f'<div class="note mt8">Українські клуби: ' + ', '.join(f'<a href="/team/{u}/">{e(name(u))}</a>' for u in ua) + '</div>' if ua and code != 'ucup' else '') + '</div></div>')
    u = eu_url(code, sk)
    played = sum(1 for m in ms if m[5] is not None)
    desc = (f'{nm_} {lab}: усі матчі й рахунки, групи, плей-оф і фінал. {played} зіграних матчів, українською.' if hist_ else
            f'{nm_} {lab}: таблиця основного етапу, усі матчі й рахунки, плей-оф, кваліфікація, бомбардири. {played} зіграних матчів, українською.')
    p_ = [head(f'{nm_} {lab}: таблиця, результати, плей-оф', desc, u, EU_OPEN and OPEN),
          crumbs(*([('Єврокубки', '/yevrokubky/')] if code != 'ucup' else []), (f'{nm_}', eu_url(code) if sk != eu_cur(code) else None), *([(lab, None)] if sk != eu_cur(code) else [])),
          tabbed(hero, tabs),
          (f'<p class="note wrap">Дані: {src_}, українські назви клубів: Wikidata (CC0). {sc_note}</p>' if hist_ else
           '<p class="note wrap">Дані: англійська Вікіпедія (статті сезонів, CC BY-SA 4.0), українські назви: Wikidata (CC0). Час київський.</p>'), foot()]
    return u, '\n'.join(p_)


def eu_index_page():
    cards, old_ = '', ''
    for code, (slug, nm_, _g, _l) in EU_META.items():
        if code == 'ucup':
            continue
        sk = eu_cur(code)
        if not sk:
            continue
        if code in ('cwc', 'fairs'):                   # finished competitions: an archive card
            ss = eu_seasons(code)
            wins = defaultdict(int)
            for s_ in ss:
                fx = eu_final(code, s_)
                if fx:
                    wins[eu_club(fx[0])[1]] += 1
            best = sorted(wins.items(), key=lambda kv: -kv[1])[:3]
            old_ += (f'<section class="card eu-card"><a class="k-acc" href="{eu_url(code)}#tab-arkhiv">{nm_} →</a><div class="sub">{len(ss)} {plural(len(ss), "сезон", "сезони", "сезонів")}, '
                     f'{eu_lab(ss[-1])}–{eu_lab(ss[0])}</div>' + (f'<p class="note">Найбільше перемог: ' + ', '.join(f'{e(n)} ({k})' for n, k in best) + '</p>' if best else '') + '</section>')
            continue
        ms = eu_matches(code, sk)
        lp = [m for m in ms if m[2].startswith('md')]
        top = ''
        if lp:
            order = eu_table(lp)[:3]
            titles = {m[3]: m[12] for m in lp} | {m[4]: m[13] for m in lp}
            top = '<ol class="eu-top">' + ''.join(f'<li>{eu_link(titles[t], 16)} <span class="note">{r[6]} {plural(r[6], "очко", "очки", "очок")}</span></li>' for t, r in order) + '</ol>'
        ua = sorted({x for m in ms for x in (m[3], m[4]) if x in T})
        uline = (f'<p class="note">Українські клуби: ' + ', '.join(e(name(u)) for u in ua) + '</p>') if ua else ''
        cards += (f'<section class="card eu-card"><a class="k-acc" href="{eu_url(code)}">{nm_} {eu_lab(sk)} →</a><div class="sub">{e(eu_status(code, ms))}</div>{top}{uline}</section>')
    # Ukrainian clubs this season: where they stand and what comes next
    urows_l = []
    for code in ('ucl', 'uel', 'uecl'):
        sk = eu_cur(code)
        if not sk:
            continue
        ms = eu_matches(code, sk)
        lp = [m for m in ms if m[2].startswith('md')]
        order = eu_table(lp) if lp else []
        n_lp = len(order)
        for u in sorted({x for m in ms for x in (m[3], m[4]) if x in T}):
            mine = sorted(m for m in ms if u in (m[3], m[4]))
            pos = next(((i, r) for i, (t, r) in enumerate(order, 1) if t == u), None)
            if pos:
                i, r = pos
                top_, po_ = (8, 24) if n_lp == 36 else (8, 24)
                zone = 'одразу в 1/8 фіналу' if i <= top_ else 'плей-оф за 1/8' if i <= po_ else 'вибуває'
                st = f'<b>{i}-е місце</b> з {n_lp}, {r[6]} {plural(r[6], "очко", "очки", "очок")} · <span class="eu-z eu-z{1 if i <= top_ else 2 if i <= po_ else 3}">{zone}</span>'
            else:
                last = mine[-1] if mine else None
                alive_ = any(m[5] is None for m in mine)
                st = (f'{EU_STAGE[last[2]]}' if alive_ else f'<span class="eu-z eu-z3">вибув</span> {EU_OUT_LOC.get(last[2], EU_STAGE[last[2]].lower())}') if last else ''
            nx = next((m for m in mine if m[5] is None), None)
            nxt = ''
            if nx:
                home = nx[3] == u
                nxt = f'Далі: {day(nx[0], False)}, {"вдома з" if home else "на виїзді з"} {eu_link(nx[13] if home else nx[12], 16)}' + (f' · {e(nx[1])}' if nx[1] else '')
            else:
                done = [m for m in mine if m[5] is not None]
                if done and not any(m[5] is None for m in ms):
                    nxt = 'Сезон у турнірі завершено.'
            out_ = not pos and not nx
            urows_l.append((out_, f'<div class="eu-ua{" eu-out" if out_ else ""}"><a class="eu-ua-c" href="/team/{u}/">{crest(u, 36)}</a><div><a class="eu-ua-n" href="/team/{u}/">{e(name(u))}</a>'
                      f' <a class="note" href="{eu_url(code)}">{EU_META[code][1]}</a><div class="eu-ua-s">{st}</div><div class="note">{nxt}</div></div></div>'))
    urows = ''.join(h_ for _o, h_ in sorted(urows_l, key=lambda x: x[0]))
    ublock = f'<section class="card"><h2 class="h">Українські клуби зараз</h2>{urows}</section>' if urows else ''
    how = ('<section class="card eu-how"><h2 class="h">Як це працює</h2><ul>'
           '<li>Три турніри за силою: <b>Ліга чемпіонів</b> (найсильніші клуби), <b>Ліга Європи</b>, <b>Ліга конференцій</b>.</li>'
           '<li>У кожному 36 клубів грають в одній загальній таблиці: по 8 матчів у Лізі чемпіонів і Лізі Європи, по 6 у Лізі конференцій.</li>'
           '<li>Місця 1–8 одразу виходять в 1/8 фіналу, 9–24 грають стикові матчі за 1/8, 25–36 вибувають.</li>'
           '<li>Далі все на вибування, два матчі вдома й на виїзді, фінал один, у травні.</li></ul></section>')
    p_ = [head('Єврокубки: Ліга чемпіонів, Ліга Європи, Ліга конференцій', 'Таблиці, результати, плей-оф і бомбардири єврокубків українською, з окремою увагою до українських клубів.', '/yevrokubky/', EU_OPEN and OPEN),
          crumbs(('Єврокубки', None)),
          '<section class="hero-league"><h1 class="h">Єврокубки</h1><div class="sub">Ліга чемпіонів, Ліга Європи й Ліга конференцій: таблиці, усі матчі, плей-оф і бомбардири.</div></section>',
          ublock, f'<div class="eu-cards">{cards}</div>', how, (f'<h2 class="h eu-ph">Історичні турніри</h2><div class="eu-cards">{old_}</div>' if old_ else ''), foot()]
    return '\n'.join(p_)


def eu_club_block(t, codes=None, seasons=None):
    """Club page tab «Єврокубки» (or «Кубок України» with codes=('ucup',)): the club's matches, newest season first."""
    out = []
    codes = codes or EU_CUPS
    for sk in sorted(seasons if seasons is not None else EU['seasons'], reverse=True):
        for code in codes:
            ms = [m for m in eu_matches(code, sk) if t in (m[3], m[4])]
            if not ms:
                continue
            lp_all = [m for m in eu_matches(code, sk) if m[2].startswith('md')]
            line = ''
            if lp_all and any(t in (m[3], m[4]) for m in lp_all):
                order = eu_table(lp_all)
                i, r = next((i, r) for i, (x, r) in enumerate(order, 1) if x == t)
                zone = 'одразу в 1/8 фіналу' if i <= 8 else 'зона плей-оф' if i <= 24 else 'поза плей-оф'
                line = (f'<p class="eu-sum"><b>{i}-е місце</b> в основному етапі ({zone}): {r[1]} {plural(r[1], "перемога", "перемоги", "перемог")}, '
                        f'{r[2]} {plural(r[2], "нічия", "нічиї", "нічиїх")}, {r[3]} {plural(r[3], "поразка", "поразки", "поразок")}, м’ячі {r[4]}:{r[5]}, '
                        f'{r[6]} {plural(r[6], "очко", "очки", "очок")}.</p>')
            rows = ''
            for m in sorted(ms):
                home = m[3] == t
                opp = m[13] if home else m[12]
                if m[5] is None:
                    res = '<span class="hm-s hm-t">—</span>'
                else:
                    f, g = (m[5], m[6]) if home else (m[6], m[5])
                    k = 'w' if f > g else 'l' if f < g else 'd'
                    if f == g and m[7] is not None:
                        pf, pg = (m[7], m[8]) if home else (m[8], m[7])
                        k = 'w' if pf > pg else 'l'
                    res = f'<span class="hm-s"><b class="eu-r-{k}">{f}:{g}</b></span>'
                    if m[7] is not None:
                        res = res.replace('</b>', f'</b><br><small>пен. {pf}:{pg}</small>') if f == g else res
                gl = eu_goal_line(m[9] if home else m[10], (m[5] if home else m[6]) if m[5] is not None else -1)
                lab_ = f'{m[0][8:10]}.{m[0][5:7]}.{m[0][2:4]}<br><small>{eu_stage(m[2], True)}</small>'
                rows += (f'<div class="hm-row eu-cr"><span class="hm-l">{lab_}</span><span class="hm-m"><span class="eu-o">{eu_link(opp, 16)}</span>'
                         f'<span class="note eu-v">{"вдома" if home else "на виїзді"}{" · " + e(m[1]) if m[5] is None and m[1] else ""}</span>'
                         + (f'<div class="note eu-g">⚽ {gl}</div>' if gl else '') + f'</span>{res}</div>')
            out.append((sk, min(m[0] for m in ms), f'<section class="card"><h2 class="h"><a href="{eu_url(code, sk)}">{EU_META[code][1]} {eu_lab(sk)}</a></h2>{line}{rows}</section>'))
    out.sort(key=lambda x: x[1])                       # one season reads as a path: qualifying in one cup, then the next
    out.sort(key=lambda x: x[0], reverse=True)
    return ''.join(h_ for _s, _d, h_ in out)


def lg_results_tab(code, lab):
    by = defaultdict(list)
    for r, m in lg_season_rounds(code, lab):
        by[r].append(m)
    return ('<section class="card"><div data-page="5">' + ''.join(f'<div class="rnd"><h3 class="h3">{r}-й тур</h3><div class="scroll"><table class="tbl res"><tbody>'
                                                                  + ''.join(lg_row(m) for m in sorted(by[r])) + '</tbody></table></div></div>' for r in sorted(by, reverse=True)) + '</div></section>')


def lg_calendar_tab(code):
    by = defaultdict(list)
    for f in LG[code]['fixtures']:
        if f[0] >= TODAY:
            by[f[4] or 0].append(f)
    if not by:
        return '<section class="card"><p>Розклад наступних турів з’явиться, щойно ліга його опублікує.</p></section>'
    return ('<section class="card"><div data-page="5">' + ''.join(f'<div class="rnd"><h3 class="h3">{(str(r) + "-й тур") if r else "Інші матчі"}</h3><div class="scroll"><table class="tbl res">'
                                                                  + ''.join(lg_fix_row(f) for f in sorted(by[r])) + '</table></div></div>' for r in sorted(by)) + '</div>'
            '<p class="note">Час київський. Дати матчів можуть переносити, тому ми оновлюємо розклад щодня.</p></section>')


def lg_season_page(code, lab):
    rows = lg_table(code, lab)
    ms = [m for m in LG[code]['matches'] if lg_season(m[0]) == lab]
    country = LG_COUNTRY[code][0]
    labs = lg_seasons(code)
    i = labs.index(lab)
    cur = lab == lg_cur(code)
    nav = ''.join(f'<a class="pill" href="{lg_league_url(code, labs[j])}">{"← " if j < i else ""}{labs[j]}{" →" if j > i else ""}</a>' for j in (i - 1, i + 1) if 0 <= j < len(labs))
    champ = rows[0][0] if rows and not cur else None
    status = 'Сезон триває' + (f' · лідер — {lg_name(rows[0][0])}' if rows else '') if cur else (f'Чемпіон — {lg_name(champ)}' if champ else '')
    hero = (f'<div class="ch-top"><div class="nt-flag">{cflag(LG_COUNTRY[code][1], 48)}</div><div class="ch-t"><h1 class="h">{lgn(code)} {lab}</h1>'
            f'<div class="sub">{country} · {len(rows)} клубів · {len(ms)} {plural(len(ms), "матч", "матчі", "матчів")} · {e(status)}</div></div><div class="navs">{nav}</div></div>')
    g = sum(m[3] + m[4] for m in ms)
    big = max(ms, key=lambda m: (abs(m[3] - m[4]), m[3] + m[4])) if ms else None
    items = []
    if rows:
        items.append((str(rows[0][7]), f'очок у {"лідера" if cur else "чемпіона"} «{lg_name(rows[0][0])}»' + (f'; «{lg_name(rows[1][0])}» відстає на {rows[0][7] - rows[1][7]}.' if len(rows) > 1 else '.'), 'good'))
        att = max(rows, key=lambda r: r[5])
        dfn = min(rows, key=lambda r: r[6] / max(r[1], 1))
        items.append((str(att[5]), f'голів забив «{lg_name(att[0])}», це найкраща атака сезону.', 'good'))
        items.append((str(dfn[6]), f'{plural(dfn[6], "пропущений", "пропущені", "пропущених")} у «{lg_name(dfn[0])}», це найнадійніша оборона.', 'good'))
    if ms:
        items.append((dec(g / len(ms), 2), f'гола в середньому за матч: {g} {plural(g, "гол", "голи", "голів")} у {len(ms)} {plural(len(ms), "матчі", "матчах", "матчах")}.', 'neutral'))
    if big:
        items.append((f'{big[3]}:{big[4]}', f'найбільша перемога сезону: «{lg_name(big[1])}» — «{lg_name(big[2])}», {day(big[0])}.', 'neutral'))
    if rows and not cur:
        items.append((f'{len(rows)}-е', f'місце й {rows[-1][7]} {plural(rows[-1][7], "очко", "очки", "очок")} у «{lg_name(rows[-1][0])}», найслабшого клубу сезону.', 'bad'))
    facts = '<div class="card sm"><div class="k-acc">Головне в цифрах</div>' + ''.join(f'<div class="prow"><b class="{c}">{e(a)}</b><div><p>{e(b)}</p></div></div>' for a, b, c in items) + '</div>'
    o = lambda k, h: f'<div class="oi" style="order:{k}">{h}</div>' if h else ''
    left = (o(1, f'<div class="card sm"><div class="k-acc">Турнірна таблиця</div>{lg_table_html(code, lab, rows, True)}'
                 '<p class="note">Пораховано з результатів: 3 очки за перемогу, далі різниця і забиті м’ячі; зняті очки не враховані.</p></div>')
            + o(5, lg_home_away(code, lab)))
    right = o(2, facts) + o(3, lg_results_split(code, lab))
    left = o(5, lg_home_away(code, lab))
    main = lg_table_centre(code, lab) + f'<section class="two ov-grid"><div class="col">{right}</div><div class="col">{left}</div></section>'
    pc = lg_path_chart(code, lab)
    path_html = (f'<section class="card"><h2 class="h">Шлях сезону</h2><div class="sub">Місце кожного клубу після кожного туру. Наведіть або натисніть на точку.</div>'
                 f'<div class="chart scroll">{pc}</div></section>') if pc else ''
    posts = [a for a in ARTICLES if a.get('lg') == code and lg_season(a['date']) == lab]
    reviews = ('<section class="posts" data-page="12">' + ''.join(post_card(a) for a in posts) + '</section>') if posts else ''
    tabs = [('tablytsia', 'Таблиця', main), ('matchi', 'Матчі', lg_rounds_html(code, lab)), ('shliakh', 'Шлях сезону', path_html), ('ohliady', 'Огляди й новини', reviews)]
    u = lg_league_url(code, lab)
    p_ = [head(f'{lgn(code)} {lab}: таблиця, результати по турах, статистика | WhatIfSpot',
               f'{lgn(code, "full")} {lab}: таблиця, результати по турах, шлях сезону, {"лідер" if cur else "чемпіон"} — {lg_name(rows[0][0]) if rows else ""}, найкраща атака й оборона.',
               u, lab == lg_cur(code)),
          crumbs(('Ліги', '/liha/'), (country, lg_league_url(code)), (lab, None)), tabbed(hero, tabs), foot()]
    return u, '\n'.join(p_)


def lg_alltime(code):
    at = defaultdict(lambda: [0, 0, 0, 0, 0, 0, 0])
    for d, h, a, gh, ga in LG[code]['matches']:
        for t, f, g in ((h, gh, ga), (a, ga, gh)):
            r = at[t]
            r[0] += 1
            r[1 if f > g else 2 if f == g else 3] += 1
            r[4] += f
            r[5] += g
            r[6] += 3 if f > g else 1 if f == g else 0
    return sorted(at.items(), key=lambda kv: -kv[1][6])



# ---------- foreign-league match pages: /match/<home>-vs-<away>-<date>/ for the current season (results-only, noindex) ----------
LG_MATCH = {}


def lg_match_list():
    for code in LG:
        cur = lg_cur(code)
        for r, m in lg_season_rounds(code, cur):
            LG_MATCH[(m[0], m[1], m[2])] = (code, r, '', m)
        for d, tm, h, a, r in LG[code]['fixtures']:
            if lg_season(d) == cur and (d, h, a) not in LG_MATCH:
                LG_MATCH[(d, h, a)] = (code, r, tm, None)


def lg_match_url(d, h, a):
    return f'/match/{h}-vs-{a}-{d}/' if (d, h, a) in LG_MATCH else None


def lg_match_page(key):
    d, h, a = key
    code, rnd, tm, m = LG_MATCH[key]
    lab = lg_season(d)
    played = m is not None
    nh, na = lg_name(h), lg_name(a)
    score = (f'<div class="mx-score">{m[3]}<i>:</i>{m[4]}</div><div class="mx-st">Кінець матчу</div>' if played
             else f'<div class="mx-score vs">{e(tm) if tm else "—"}</div><div class="mx-st">{e(when(d))}</div>')
    meta = f'{cflag(LG_COUNTRY[code][1], 12)} <a href="{lg_league_url(code, lab)}">{lgn(code)} {e(lab)}</a>' + (f' · {rnd}-й тур' if rnd else '') + f' · {e(when(d, tm))}'
    hero = (f'<div class="mx-meta">{meta}</div><div class="mx-sc"><a class="mx-t" href="{lg_url(h)}">{lg_badge(h, 64)}<b>{e(nh)}</b></a>'
            f'<div class="mx-c">{score}</div><a class="mx-t" href="{lg_url(a)}">{lg_badge(a, 64)}<b>{e(na)}</b></a></div>')
    cut = shift(d, -1)
    tb = lg_table(code, lab, cut)
    pos = {r[0]: i for i, r in enumerate(tb, 1)}
    side = []
    nv = next((x for x in ARTICLES if x['slug'] == f'novyna-{h}-{a}-{d}'), None)
    if nv:
        side.append(f'<div class="card sm"><div class="k-acc">Наша новина</div><a class="story-l" href="/blog/{nv["slug"]}/"><b>{e(nv["title"])}</b></a><p class="note">{e(nv["lead"][:220])}</p></div>')
    if not played:
        bits = [x for x in (lg_streak_at(h, cut), lg_streak_at(a, cut)) if x]
        mu = lg_matchup(h, a, True)
        fp = lg_fixture_pattern(h, a)
        side.append('<div class="card sm"><div class="k-acc">На що звернути увагу</div>'
                    + (f'<p>{pos[h]}-е місце проти {pos[a]}-го.</p>' if h in pos and a in pos else '')
                    + ('<ul class="sw">' + ''.join(f'<li>{e(x)}</li>' for x in [b + '.' for b in bits] + mu) + '</ul>' if bits or mu else '')
                    + (f'<p class="note">{e(fp)}</p>' if fp else '') + '</div>')
        pv = next((x for x in ARTICLES if x.get('lg') == code and x['kind'] == 'Прев’ю' and x['slug'].endswith(f'-tur-{rnd}') and lg_season(x['date']) == lab), None) if rnd else None
        if pv:
            side.append(f'<div class="card sm"><div class="k-acc">Прев’ю туру</div><a class="story-l" href="/blog/{pv["slug"]}/"><b>{e(pv["title"])}</b></a></div>')
    side.append(f'<div class="card sm"><div class="k-acc">Форма перед матчем</div><div class="pv-form"><div>{lg_link(h)} {lg_form_at(h, cut)}</div>'
                f'<div>{lg_link(a)} {lg_form_at(a, cut)}</div></div><p class="note">Останні 5 матчів чемпіонату; найсвіжіший праворуч.</p></div>')
    if h in pos and a in pos:
        side.append(f'<div class="card sm"><div class="k-acc">Перед матчем у таблиці</div>{lg_table_part(code, lab, tb, (h, a))}</div>')
    overview = '<section class="mx-ov">' + ''.join(side) + '</section>'
    tbl = f'<section class="card"><h2 class="h">Таблиця {e(lab)}</h2>{lg_table_html(code, lab, lg_table(code, lab), False, (h, a))}</section>'
    pm = [x for x in lg_pair_ms(h, a) if x[0] < d]
    W_ = sum(1 for x in pm if lg_res(x, h) == 'W')
    D_ = sum(1 for x in pm if lg_res(x, h) == 'D')
    u = lg_h2h_url(h, a)
    hh = (f'<section class="card"><h2 class="h">Очні матчі з {lgs(code)} року</h2><div class="tri"><div><b class="w">{W_}</b><span>перемог: {e(nh)}</span></div><div><b>{D_}</b><span>нічиїх</span></div>'
          f'<div><b class="l">{len(pm) - W_ - D_}</b><span>перемог: {e(na)}</span></div></div><div class="scroll"><table class="tbl res" data-page="10"><tbody>'
          + ''.join(lg_row(x) for x in reversed(pm)) + '</tbody></table></div>' + (f'<a href="{u}">Уся історія протистояння →</a>' if u else '') + '</section>') if pm else ''
    tabs = [('ohliad', 'Огляд', overview), ('tablytsia', 'Таблиця', tbl), ('ochni', 'Очні', hh)]
    t_ = f'{nh} — {na}' + (f' {m[3]}:{m[4]}' if played else '') + f', {day(d)}'
    p_ = [head(f'{t_}: {lgn(code)} {lab} | WhatIfSpot',
               (f'{nh} — {na} {m[3]}:{m[4]} ({day(d)}): результат, форма, таблиця та історія очних матчів.' if played else
                f'{nh} — {na}, {when(d, tm)}: форма команд, місця в таблиці, на що звернути увагу, очні матчі.'), f'/match/{h}-vs-{a}-{d}/', False),
          crumbs(('Ліги', '/liha/'), (LG_COUNTRY[code][0], lg_league_url(code)), (f'{nh} — {na}', None)), tabbed(hero, tabs), foot()]
    return '\n'.join(p_)


def lg_league_page(code):
    cur = lg_cur(code)
    rows = lg_table(code, cur)
    country = LG_COUNTRY[code][0]
    ms = LG[code]['matches']
    recent = [m for m in ms if lg_season(m[0]) == cur][-10:]
    fx = [f for f in LG[code]['fixtures'] if f[0] >= TODAY][:10]
    champs = lg_champions(code)
    cnt = defaultdict(int)
    for lab, t, pts in champs:
        cnt[t] += 1
    o = lambda k, h: f'<div class="oi" style="order:{k}">{h}</div>' if h else ''
    left = (o(1, f'<div class="card sm"><div class="k-acc">Таблиця {cur}</div>{lg_table_html(code, cur, rows, True)}<a href="{lg_league_url(code, cur)}">Сезон повністю →</a></div>')
            + o(5, '<div class="card sm"><div class="k-acc">Чемпіони з ' + lgs(code) + ' року</div><ul class="rank">' + ''.join(f'<li>{lg_badge(t, 18)} <a href="{lg_url(t)}">{e(lg_name(t))}</a><b>{n}</b></li>' for t, n in sorted(cnt.items(), key=lambda kv: -kv[1]))
                 + '</ul><div class="pairs mt8">' + ''.join(f'<a href="{lg_league_url(code, lab)}">{lab}<small>{e(lg_name(t))} · {pts} очок</small></a>' for lab, t, pts in reversed(champs)) + '</div></div>'))
    right = (o(2, (f'<div class="card sm"><div class="k-acc">Найближчі матчі</div><div class="scroll"><table class="tbl res" data-lgl="{code}|fx||10">' + ''.join(lg_fix_row(f) for f in fx) + '</table></div></div>') if fx else '')
             + o(3, f'<div class="card sm"><div class="k-acc">Останні результати</div><div class="scroll"><table class="tbl res" data-lgl="{code}|res||10">' + ''.join(lg_row(m) for m in reversed(recent)) + '</table></div></div>')
             + o(4, '<div class="card sm"><div class="k-acc">Усі сезони</div><div class="spills">' + ''.join(f'<a href="{lg_league_url(code, lab)}">{lab}</a>' for lab in reversed(lg_seasons(code))) + '</div></div>'))
    hero = (f'<div class="ch-top"><div class="nt-flag">{cflag(LG_COUNTRY[code][1], 60)}</div><div class="ch-t"><h1 class="h">{lgn(code)} ({country})</h1>'
            f'<div class="sub">{len(lg_seasons(code))} {plural(len(lg_seasons(code)), "сезон", "сезони", "сезонів")} з {lgs(code, True)} · {num(len(ms))} матчів · {len(LG[code]["cfg"]["teams"])} клубів</div></div></div>')
    at = lg_alltime(code)
    most = at[0]
    top_c = sorted(cnt.items(), key=lambda kv: -kv[1])
    intro = ('<section class="card story"><p>' + e((f'Прем’єр-ліга Англії проводиться з сезону 1992/93. ' if code == 'eng' else f'{lgn(code)} ({country}): на сайті — сезони з {lgs(code, True)}. ') + f'За {len(lg_seasons(code))} {plural(len(lg_seasons(code)), "сезон", "сезони", "сезонів")} '
             f'у ній зіграли {len(at)} {plural(len(at), "клуб", "клуби", "клубів")}, чемпіонами ставали {len(cnt)} {plural(len(cnt), "команда", "команди", "команд")}: '
             + ', '.join(f'{lg_name(t)} ({n})' for t, n in top_c) + '.') + '</p><p>'
             + e(f'Найбільше очок за всі роки набрав «{lg_name(most[0])}»: {num(most[1][6])} за {num(most[1][0])} {plural(most[1][0], "матч", "матчі", "матчів")}. '
                 'Таблиці пораховані з результатів (3 очки за перемогу); зняті за порушення очки не враховані.') + '</p></section>')
    atr = ''.join(f'<tr><td class="n pos">{i}</td><td>{lg_link(t)}</td><td class="n">{r[0]}</td><td class="n hide-s">{r[1]}</td><td class="n hide-s">{r[2]}</td>'
                  f'<td class="n hide-s">{r[3]}</td><td class="n">{r[4]}:{r[5]}</td><td class="n b">{r[6]}</td><td class="n">{cnt.get(t, "") or ""}</td></tr>' for i, (t, r) in enumerate(at, 1))
    alltime_html = (f'<section class="card"><h2 class="h">Таблиця {lgn(code, "gen")} за всі роки</h2><div class="scroll"><table class="tbl" data-page="25"><thead><tr><th class="n">#</th><th>Клуб</th>'
                    f'<th class="n">І</th><th class="n hide-s">В</th><th class="n hide-s">Н</th><th class="n hide-s">П</th><th class="n">М’ячі</th><th class="n">О</th><th class="n">🏆</th></tr></thead>'
                    f'<tbody>{atr}</tbody></table></div><p class="note">Усі матчі з {lgs(code, True)}; 3 очки за перемогу для всіх сезонів.</p></section>')
    srow = ''.join(f'<tr><td><a href="{lg_league_url(code, lab)}">{lab}</a></td>' + ''.join(f'<td>{lg_link(r[0])}</td>' if k < 1 else f'<td class="hide-s">{lg_link(r[0])}</td>'
                                                                                         for k, r in enumerate(lg_table(code, lab)[:3])) + '</tr>' for lab in reversed(lg_seasons(code)))
    seasons_html = (f'<section class="card"><h2 class="h">Усі сезони: чемпіони й призери</h2><div class="scroll"><table class="tbl"><thead><tr><th>Сезон</th><th>1-е місце</th>'
                    f'<th class="hide-s">2-е</th><th class="hide-s">3-є</th></tr></thead><tbody>{srow}</tbody></table></div><p class="note">Поточний сезон ще триває, таблиця проміжна.</p></section>')
    stale = LG[code]['updated']
    note = (f'<p class="note">Результати: архів football-data (до 2024/25), openfootball і football-data.co.uk (поточні сезони). Оновлено: {e(stale)}.</p>')
    p_ = [head(f'{lgn(code, "full")}: таблиця, результати, чемпіони, клуби | WhatIfSpot',
               f'{lgn(code)} ({country}): таблиця {cur}, результати й розклад, усі чемпіони з {lgs(code)} року, сторінки {len(LG[code]["cfg"]["teams"])} клубів.', lg_league_url(code)),
          crumbs(('Ліги', '/liha/'), (country, None)), tabbed(hero, [('ohliad', 'Огляд', f'<section class="two ov-grid"><div class="col">{left}</div><div class="col">{right}</div></section>{intro}{note}'),
                                                                   ('rezultaty', 'Результати', lg_results_tab(code, cur)), ('kalendar', 'Календар', lg_calendar_tab(code)),
                                                                   ('tablytsia', 'Таблиця', lg_table_centre(code, cur)), ('arkhiv', 'Архів', seasons_html + alltime_html)]), foot()]
    return '\n'.join(p_)


def leagues_index():
    tiles = f'<a class="nt-tile" href="/league/upl/"><span class="nt-flag">{cflag(NT, 30)}</span><span class="nt-tn"><b>Україна · Прем’єр-ліга</b><small>з 1992 року · повна історія, гравці, протоколи</small></span></a>'
    for code in LG:
        c = LG_COUNTRY[code]
        tiles += (f'<a class="nt-tile" href="{lg_league_url(code)}"><span class="nt-flag">{cflag(c[1], 30)}</span><span class="nt-tn"><b>{c[0]} · {lgn(code)}</b>'
                  f'<small>з {lgs(code)} року · {len(LG[code]["cfg"]["teams"])} клубів</small></span></a>')
    return '\n'.join([head('Футбольні ліги: Україна, Англія, Іспанія, Італія, Німеччина, Франція | WhatIfSpot', 'Чемпіонати на WhatIfSpot: УПЛ, АПЛ, Ла Ліга, Серія A, Бундесліга і Ліга 1 — таблиці, результати, клуби, протистояння.', '/liha/'),
                      crumbs(('Ліги', None)), '<section class="hero-league"><h1 class="h">Ліги</h1><div class="sub">Україна і п’ять найсильніших ліг Європи: таблиці, результати, історія кожного клубу.</div></section>',
                      f'<section class="card"><div class="nt-grid">{tiles}</div></section>',
                      ('<section class="card"><h2 class="h"><a href="/yevrokubky/">Єврокубки</a></h2><p class="sub">Ліга чемпіонів, Ліга Європи й Ліга конференцій: таблиці, плей-оф, бомбардири.</p></section>' if EU['seasons'] else ''),
                      ('<section class="card"><h2 class="h"><a href="/kubok-ukrainy/">Кубок України</a></h2><p class="sub">Усі розіграші з 1992 року: сітка, фінали, бомбардири.</p></section>' if UCUP['seasons'] else ''), foot()])


UA_TITLE_FIX = {'FC Kryvbas Kryvyi Rih': 'kryvbas', 'FC Kryvbas Kryvyi Rih (1959–2013)': 'kryvbas-1959', 'FC Kryvbas Kryvyi Rih (1959-2013)': 'kryvbas-1959'}


def ua_from_title(title):
    """Our UPL club id for an English Wikipedia club article («FC Kryvbas Kryvyi Rih (1959–2013)» → kryvbas-1959 via teams.json en)."""
    if title in UA_TITLE_FIX:
        return UA_TITLE_FIX[title]
    base = re.sub(r'\s*\(.*?\)', '', re.sub(r'^(FC|SC|FK|NK|MFC|PFC|SK) ', '', title)).strip().lower()
    if base in UA_BY_EN:                               # the article title first: «FC Arsenal Kyiv» is Arsenal even where a page labels it «CSKA»
        return UA_BY_EN[base]
    u = eu_ua(title)
    if u:
        return u
    if base in _UA_FZ:
        return _UA_FZ[base]
    import difflib                                     # «Metalurh Zaporizhia» / «Dnipro Dnipropetrovsk» spellings
    hit = difflib.get_close_matches(base, list(UA_BY_EN), n=1, cutoff=.88)
    if not hit and ' ' in base:
        w0 = base.rsplit(' ', 1)[0]
        hit = [w0] if w0 in UA_BY_EN and sum(1 for k in UA_BY_EN if k.split()[0] == w0.split()[0]) == 1 else []
    _UA_FZ[base] = UA_BY_EN[hit[0]] if hit else None
    return _UA_FZ[base]


_UA_FZ = {}


def upl_wiki_scorers(label):
    """Top scorers of a UPL season before match reports (1992–2014/15), from the season's Wikipedia article."""
    rows = UPLS['seasons'].get(label.replace('/', '-'))
    if not rows:
        return ''
    trs = ''
    for i, r in enumerate(rows, 1):
        g_ = [r[1], '', '', r[0]]
        nm_ = eu_pname(g_)
        u = eu_purl(g_)
        t = ua_from_title(r[2])
        club = (f'<a class="club" href="/team/{t}/">{crest(t, 18)}{e(name(t))}</a>' if t else e(re.sub(r'^(FC|SC|FK|NK|MFC) |\s*\(.*?\)', '', r[2])))
        trs += (f'<tr><td class="n">{i}</td><td>{f"<a href={chr(34)}{u}{chr(34)}>{e(nm_)}</a>" if u else e(nm_)}</td><td>{club}</td>'
                f'<td class="n b">{r[3]}</td><td class="n hide-s">{r[4] if r[4] else ""}</td></tr>')
    top = rows[0]
    return (f'<section class="card" id="hravtsi"><h2 class="h">Бомбардири сезону {e(label)}</h2>'
            f'<div class="scroll"><table class="tbl lgt"><thead><tr><th class="n">#</th><th>Гравець</th><th>Клуб</th><th class="n">Голи</th>'
            f'<th class="n hide-s">З пенальті</th></tr></thead><tbody>{trs}</tbody></table></div>'
            '<p class="note">За статтею сезону в англійській Вікіпедії (CC BY-SA). Протоколів з авторами всіх голів для цього сезону в нашій базі немає.</p></section>')


def season_scorers_block(label):
    sc = report_scorers(label) if label in report_seasons() else {}
    if not sc:
        return upl_wiki_scorers(label)
    top = max(sc.items(), key=lambda kv: (kv[1][0], -kv[1][1]))
    pid, v = top
    return (f'<section class="card" id="hravtsi"><h2 class="h">Бомбардири сезону {e(label)}</h2>'
            f'<p class="story-p">Найкращий бомбардир — {scorer_html(pid, True)} («{e(name(v[2]))}»): {v[0]} {plural(v[0], "гол", "голи", "голів")}'
            + (f', з них {v[1]} з пенальті' if v[1] else '') + '.</p>'
            f'{scorers_table(sc)}<p class="note">За протоколами матчів на upl.ua; автоголи не враховано.</p></section>')


def alltime_scorers_block():
    seas = report_seasons()
    if len(seas) < 3:
        return ''
    sc = {}
    for lab in seas:
        for pid, v in report_scorers(lab).items():
            x = sc.setdefault(pid, [0, 0, v[2], set()])
            x[0] += v[0]
            x[1] += v[1]
            x[2] = v[2]          # seasons go oldest → newest, so the last club wins
    if not sc:
        return ''
    return (f'<section class="card"><h2 class="h">Бомбардири УПЛ з {e(seas[0])}</h2>'
            f'<p class="note">Усі голи в Прем’єр-лізі за протоколами upl.ua, сезони {e(seas[0])} — {e(seas[-1])}. Клуб — останній, за який гравець забивав.</p>'
            f'{scorers_table(sc, 100, 20)}</section>')


def player_goals(pid):
    """[(date, minute, 'g'|'pen'|'og', team)] — every goal of this player in the match reports."""
    out = []
    for (d, h, a), r in REP.items():
        gs = rep_goals(d, h, a)
        for mn, t, who, kind in gs or []:
            if who == pid:
                out.append((d, mn, kind, t))
    return sorted(out, key=lambda x: (x[0], mint(x[1])))


def season_players_block():
    pl = [(k, v) for k, v in PLAYERS.items() if v.get('apps')]
    if not pl:
        return ''

    def tbl(items, col, val):
        rows = ''.join(f'<tr><td class="n pos">{i}</td><td>{p_link(k)}</td><td class="nowrap" title="{e(name(v["club"]))}">{crest(v["club"], 18)} <span class="note">{e(short(v["club"]))}</span></td><td class="n b">{val(v)}</td></tr>'
                       for i, (k, v) in enumerate(items, 1))
        return f'<div class="scroll"><table class="tbl"><thead><tr><th class="n">#</th><th>Гравець</th><th>Клуб</th><th class="n">{col}</th></tr></thead><tbody>{rows}</tbody></table></div>'
    goals = sorted((x for x in pl if x[1].get('g')), key=lambda kv: (-kv[1]['g'], kv[1].get('min') or 0))[:15]
    mins = sorted(pl, key=lambda kv: -(kv[1].get('min') or 0))[:10]
    cards = sorted((x for x in pl if x[1].get('y') or x[1].get('r')), key=lambda kv: (-(kv[1].get('y', 0) + 2 * kv[1].get('r', 0)), kv[1].get('min') or 0))[:10]
    lead = ''
    if goals:
        k, v = goals[0]
        lead = (f'<p class="story-p">Найкращий бомбардир сезону — {p_link(k)} («{e(name(v["club"]))}»): {v["g"]} {plural(v["g"], "гол", "голи", "голів")} за {v["apps"]} '
                f'{plural(v["apps"], "матч", "матчі", "матчів")}, у середньому один гол за {round(v["min"] / v["g"])} хв гри.</p>')
    return (f'<section class="card" id="hravtsi"><h2 class="h">Гравці сезону</h2>{lead}<div class="three">'
            f'<div><h3 class="h3">Бомбардири</h3>{tbl(goals, "Голи", lambda v: v["g"])}</div>'
            f'<div><h3 class="h3">Найбільше хвилин</h3>{tbl(mins, "Хв", lambda v: num(v["min"]))}</div>'
            f'<div><h3 class="h3">Картки</h3>{tbl(cards, "Ж / Ч", lambda v: f"{v.get(chr(121), 0)} / {v.get(chr(114), 0)}")}</div></div></section>')


POS_GEN_PL = {'Воротар': 'воротарів', 'Захисник': 'захисників', 'Півзахисник': 'півзахисників', 'Нападник': 'нападників'}


def young_block(k):
    """Young players (under 21): minutes match by match and where they stand among UPL players of their age."""
    p = PLAYERS[k]
    age = p_age(p)
    games = p.get('games', [])
    if age is None or age >= 21 or not p.get('apps'):
        return ''
    nm = p_name(p)
    pos = p.get('pos', '')
    pool = [(kk, vv) for kk, vv in PLAYERS.items() if (p_age(vv) or 99) < 21 and vv.get('apps')]
    by_min = sorted(pool, key=lambda kv: -(kv[1].get('min') or 0))
    same = [kv for kv in by_min if kv[1].get('pos') == pos]
    r_all = next(i for i, (kk, _v) in enumerate(by_min, 1) if kk == k)
    r_pos = next(i for i, (kk, _v) in enumerate(same, 1) if kk == k)
    n_u21 = sum(1 for vv in PLAYERS.values() if (p_age(vv) or 99) < 21)
    lead = (f'В УПЛ {P_SEASON} заявлено {n_u21} {plural(n_u21, "гравця", "гравці", "гравців")} до 21 року, на поле виходили {len(pool)}. '
            f'За хвилинами {nm} {r_all}-й серед усіх них і {r_pos}-й серед {POS_GEN_PL.get(pos, "гравців своєї позиції")}.')
    mx = max([x[5] for x in games] + [90])
    bars = ''.join(f'<div class="mb" title="{e(day(x[0]))}: {x[5]} хв"><i style="height:{max(4, round(x[5] / mx * 100))}%"></i><small>{x[0][8:10]}.{x[0][5:7]}</small></div>'
                   for x in games)
    rows = ''.join(f'<tr{" class=me" if kk == k else ""}><td class="n">{i}</td><td><a href="{p_url(kk)}">{e(p_name(vv))}</a></td><td>{crest(vv["club"], 16)} {e(name(vv["club"]))}</td>'
                   f'<td class="n">{vv.get("apps") or 0}</td><td class="n b">{num(vv.get("min") or 0)}</td></tr>'
                   for i, (kk, vv) in enumerate(same, 1) if i <= 5 or kk == k)
    return (f'<section class="card"><h2 class="h">Серед однолітків</h2><p>{e(lead)}</p>'
            f'<h3 class="h3">Хвилини по матчах</h3><div class="mbars">{bars}</div>'
            f'<h3 class="h3">{e(POS_PL.get(pos, "Гравці")).capitalize()} до 21 року за хвилинами</h3><div class="scroll"><table class="tbl"><thead><tr><th class="n">#</th><th>Гравець</th><th>Клуб</th>'
            f'<th class="n">Матчі</th><th class="n">Хв</th></tr></thead><tbody>{rows}</tbody></table></div>'
            f'<p class="note">Порівняння за офіційними протоколами УПЛ. <a href="/players/molodi/">Усі молоді гравці →</a></p></section>')


def player_page(k):
    p = PLAYERS[k]
    nm = p_name(p)
    club = p['club']
    age = p_age(p)
    pos = p.get('pos', '')
    games = p.get('games', [])
    apps, mins, g, y, r = (p.get(x) or 0 for x in ('apps', 'min', 'g', 'y', 'r'))
    gk = pos == 'Воротар'
    cs = clean_sheets(k) if gk else 0
    # story in plain words
    s1 = f'{nm} — {POS_ACC.get(pos, "футболіст")} «{name(club)}»' + (f', {age} {plural(age, "рік", "роки", "років")}' if age else '') + (f', громадянство: {p["nat"]}' if p.get('nat') else '') + '.'
    if p.get('num'):
        s1 += f' Грає під номером {p["num"]}.'
    if apps:
        s2 = (f'У сезоні {P_SEASON} Прем’єр-ліги {nm} зіграв {apps} {plural(apps, "матч", "матчі", "матчів")} і провів на полі {num(mins)} {plural(mins, "хвилину", "хвилини", "хвилин")}'
              f', у середньому {round(mins / apps)} за гру.')
        full = sum(1 for x in games if x[5] >= 90)
        if full:
            s2 += f' Повні 90 хвилин він відіграв у {full} {plural(full, "матчі", "матчах", "матчах")}.'
        if gk:
            s2 += f' «Сухих» матчів (без пропущених голів за щонайменше 60 хвилин гри): {cs}.'
        elif g:
            s2 += f' На його рахунку {g} {plural(g, "гол", "голи", "голів")}, тобто в середньому один гол за {round(mins / g)} хв гри.'
            scored = [x for x in games if x[6]]
            best = max(scored, key=lambda x: x[6]) if scored else None
            if best and best[6] >= 2:
                s2 += f' Найкращий матч — {day(best[0])} проти «{name(best[2] if best[1] == club else best[1])}»: {best[6]} {plural(best[6], "гол", "голи", "голів")}.'
        else:
            s2 += ' Голів у цьому сезоні поки немає.'
        if y or r:
            s2 += f' Картки: {y} {plural(y, "жовта", "жовті", "жовтих")}' + (f' і {r} {plural(r, "червона", "червоні", "червоних")}' if r else '') + '.'
        # team results with him on the pitch
        on = [x for x in games if x[5] >= 45 and club in (x[1], x[2])]
        if len(on) >= 3:
            w = sum(1 for x in on if (x[3] > x[4]) == (x[1] == club) and x[3] != x[4])
            dr = sum(1 for x in on if x[3] == x[4])
            s2 += f' Коли {nm} проводив на полі від 45 хвилин, «{name(club)}» здобув {w} {plural(w, "перемогу", "перемоги", "перемог")}, {dr} {plural(dr, "нічию", "нічиї", "нічиїх")} і {len(on) - w - dr} {plural(len(on) - w - dr, "поразку", "поразки", "поразок")}.'
    else:
        s2 = f'У сезоні {P_SEASON} {nm} ще не виходив на поле в матчах Прем’єр-ліги.' + (' Він у списку Б — це молоді гравці клубу до 21 року.' if p.get('list') == 'Б' else '')
    pg = [x for x in player_goals(int(k)) if x[2] != 'og']
    pg_cur = [x for x in pg if season_of(x[0], 'upl')[0] == P_SEASON]
    gmin = {}
    for d_, mn, kind, _t in pg_cur:
        gmin.setdefault(d_, []).append(f'{mn}’' + (' пен.' if kind == 'pen' else ''))
    if pg_cur and g:
        h2 = sum(1 for x in pg_cur if int(mint(str(x[1]).split('+')[0])) > 45)
        pens = sum(1 for x in pg_cur if x[2] == 'pen')
        s2 += (f' {"Більшість голів" if h2 * 2 > len(pg_cur) else "Голи"} {"він забиває" if h2 * 2 > len(pg_cur) else "розподілені так"}: {len(pg_cur) - h2} у першому таймі, {h2} у другому'
               + (f'; {pens} з пенальті' if pens else '') + '.')
    pg = [x for x in pg if season_of(x[0], 'upl')[0] in report_seasons() or season_of(x[0], 'upl')[0] == P_SEASON]
    seas_pg = sorted({season_of(x[0], 'upl')[0] for x in pg})
    if len(seas_pg) >= 2:
        s2 += f' Усього в Прем’єр-лізі з {seas_pg[0]} — {len(pg)} {plural(len(pg), "гол", "голи", "голів")} за протоколами матчів.'
    ins = []
    if apps:
        ins.append((str(apps), f'{plural(apps, "матч", "матчі", "матчів")} УПЛ {P_SEASON}' + (f' (у заявці на {p["sq"]})' if p.get('sq') else '') + f', {num(mins)} {plural(mins, "хвилина", "хвилини", "хвилин")} на полі — ≈{round(mins / apps)} за гру.', 'neutral'))
        if gk:
            ins.append((str(cs), f'«{plural(cs, "сухий", "сухі", "сухих")}» {plural(cs, "матч", "матчі", "матчів")} — без пропущених голів за щонайменше 60 хвилин гри.', 'good' if cs else 'neutral'))
        else:
            ins.append((str(g), (f'{plural(g, "гол", "голи", "голів")}: у середньому один за {round(mins / g)} хв гри.' if g else 'голів у цьому сезоні поки немає.'), 'good' if g else 'neutral'))
        on = [x for x in games if x[5] >= 45 and club in (x[1], x[2])]
        if len(on) >= 3:
            w = sum(1 for x in on if (x[3] > x[4]) == (x[1] == club) and x[3] != x[4])
            ins.append((f'{w} з {len(on)}', f'матчів, де він грав від 45 хвилин, «{name(club)}» виграв.', 'good' if w * 2 >= len(on) else 'neutral'))
    else:
        ins.append(('0', f'матчів у Прем’єр-лізі {P_SEASON} поки немає.' + (' Він у списку Б — молодь клубу до 21 року.' if p.get('list') == 'Б' else ''), 'neutral'))
    if age and age >= 18:
        ins.append((str(age), f'{plural(age, "рік", "роки", "років")}: народився {p.get("born", "")}' + (f', {p["nat"]}.' if p.get('nat') else '.'), 'neutral'))
    if y or r:
        ins.append((f'{y} / {r}', 'жовті й червоні картки в сезоні.', 'bad' if r else 'neutral'))
    tiles_html = f'<section><h2 class="h">Головне в цифрах</h2>{insight_cards(ins)}</section>'
    kv = [('Повне ім’я', p['name']), ('Клуб', name(club)), ('Амплуа', pos), ('Номер', p.get('num') or '—'), ('Дата народження', p.get('born', '') if (age or 99) >= 18 else 'до 18 років'),
          ('Громадянство', p.get('nat', '')), ('Зріст', p.get('h') or '—'), ('Вага', p.get('w') or '—'),
          ('Заявка', {'А': 'список А (основний)', 'Б': 'список Б (молодь до 21 року)'}.get(p.get('list'), p.get('list') or '—'))]
    if p.get('loan'):
        kv.append(('Оренда', 'так' if p['loan'].strip() in ('+', 'Так', 'так') else p['loan']))
    card = '<div class="card"><h2 class="h">Профіль</h2>' + ''.join(f'<div class="kv"><span>{e(a)}</span><b>{e(b)}</b></div>' for a, b in kv) + '</div>'
    rows = ''
    for d, h, a, gh, ga, mm, gg, yy, rr in reversed(games):
        mark = (('⚽ ' + ', '.join(gmin[d])) if gmin.get(d) and len(gmin[d]) == gg else '⚽' * gg) + (' ' if gg else '') + ('🟨' * yy) + ('🟥' * rr)
        rows += (f'<tr><td class="note">{e(day(d))}</td><td class="r">{link(h, True) if h in T else e(h)}</td><td class="n score">{gh}:{ga}</td><td>{link(a, True) if a in T else e(a)}</td>'
                 f'<td class="n">{mm}′</td><td>{mark}</td></tr>')
    log = (f'<section class="card"><h2 class="h">Матчі сезону {e(P_SEASON)}</h2><div class="scroll"><table class="tbl res" data-page="15"><tbody>{rows}</tbody></table></div></section>' if rows else '')
    qa = [(f'За який клуб грає {nm}?', f'«{name(club)}», {POS_ACC.get(pos, "гравець")}' + (f', номер {p["num"]}.' if p.get('num') else '.'))]
    if age:
        qa.append((f'Скільки років {nm}?', f'{age} {plural(age, "рік", "роки", "років")} (народився {p["born"]}).'))
    qa.append((f'Скільки матчів зіграв {nm} у сезоні {P_SEASON}?', f'{apps} {plural(apps, "матч", "матчі", "матчів")} УПЛ, {num(mins)} {plural(mins, "хвилина", "хвилини", "хвилин")} на полі.'))
    if gk:
        qa.append((f'Скільки «сухих» матчів у {nm}?', f'{cs} у сезоні {P_SEASON}.'))
    if len(seas_pg) >= 2:
        per = ', '.join(f'{lab} — {sum(1 for x in pg if season_of(x[0], "upl")[0] == lab)}' for lab in seas_pg)
        qa.append((f'Скільки голів забив {nm} у Прем’єр-лізі?', f'{len(pg)} {plural(len(pg), "гол", "голи", "голів")}: {per}.'))
    else:
        qa.append((f'Скільки голів забив {nm} у сезоні {P_SEASON}?', f'{g} {plural(g, "гол", "голи", "голів")} у Прем’єр-лізі.'))
    if p.get('h'):
        qa.append((f'Який зріст у {nm}?', f'{p["h"]}.'))
    faq_html = ''.join(f'<details class="qa"><summary>{e(q)}</summary><p>{e(x)}</p></details>' for q, x in qa)
    schema = [{'@context': 'https://schema.org', '@type': 'Person', 'name': nm, 'alternateName': p['name'], 'birthDate': ('-'.join(reversed(p.get('born', '').split('.'))) or None) if (age or 99) >= 18 else None,
               'nationality': p.get('nat'), 'height': p.get('h') or None, 'memberOf': {'@type': 'SportsTeam', 'name': name(club)}},
              {'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': x}} for q, x in qa]}]
    mates = sorted(((kk, vv) for kk, vv in PLAYERS.items() if vv.get('club') == club and kk != k and vv.get('pos') == pos and (vv.get('apps') or vv.get('list') == 'А')),
                   key=lambda kv: -(kv[1].get('min') or 0))[:8]
    mates_html = ('<section class="card"><h2 class="h">' + e(POS_PL.get(pos, 'Гравці')) + f' «{e(name(club))}»</h2><div class="pairs">'
                  + ''.join(f'<a href="{p_url(kk)}">{e(p_name(vv))}<small>{vv.get("apps") or 0} {plural(vv.get("apps") or 0, "матч", "матчі", "матчів")}</small></a>' for kk, vv in mates) + '</div></section>') if mates else ''
    url = p_url(k)
    full_nm = p['name'] if len(p['name'].split()) == 3 else nm   # «Шевченко Ярослав Володимирович»: people search the official full name
    title = f'{full_nm} — {POS_ACC.get(pos, "футболіст")} «{name(club)}»: статистика {P_SEASON}, матчі' + ('' if age is not None and age < 18 else ', вік') + ' | WhatIfSpot'
    desc = (f'{nm} ({p["name"]}), {POS_ACC.get(pos, "футболіст")} «{name(club)}»' + (f', {age} {plural(age, "рік", "роки", "років")}' if age else '')
            + f'. Сезон {P_SEASON}: {apps} {plural(apps, "матч", "матчі", "матчів")}, {num(mins)} хв, ' + (f'{cs} «сухих»' if gk else f'{g} {plural(g, "гол", "голи", "голів")}') + '. Усі матчі й профіль.')
    young = age is not None and age < 21
    # open player pages to Google gradually: regulars first, then young players with real minutes. Under-18s never.
    idx = (age is None or age >= 18) and (apps >= 12 or (young and apps >= 3 and mins >= 180))
    pg = [head(title, desc, url, idx, ''.join(ld(x) for x in schema)), crumbs(('Команди', '/teams/'), (name(club), f'/team/{club}/#sklad'), (nm, None))]
    col = COLORS.get(club)
    style = f' style="--club:{col}"' if col else ''
    pg.append(f'<section class="club-hero{" tinted" if col else ""}"{style}><div class="ch-top"><a href="/team/{club}/">{crest(club, 84)}</a><div class="ch-t"><h1 class="h">{e(nm)}</h1>'
              f'<div class="sub">{e(pos)}{" · №" + e(p["num"]) if p.get("num") else ""} · <a href="/team/{club}/">{e(name(club))}</a>{" · " + e(p["nat"]) if p.get("nat") else ""}</div></div></div><div class="hero-pad"></div></section>')
    pg.append(tiles_html)
    pg.append(f'<section class="two"><div class="card story"><h2 class="h">Коротко</h2><p>{e(s1)}</p><p>{e(s2)}</p></div>{card}</section>')
    pg.append(log)
    pg.append(young_block(k))
    pg.append(f'<section class="card"><h2 class="h">Питання й відповіді</h2>{faq_html}</section>')
    pg.append(mates_html)
    pg.append(foot())
    return url, idx, '\n'.join(pg)


ARTICLES = []


def post_card(a, big=False):
    sec = section_of(a)
    return (f'<a class="card post-card{" big" if big else ""}" href="/blog/{a["slug"]}/"><img src="{cover_url(a["slug"])}" alt="" loading="lazy" width="1200" height="630">'
            f'<div class="pc-b"><div class="note"><span class="sec sec-{sec[0]}">{e(sec[1])}</span> · {e(day(a["date"]))}</div><b>{e(a["title"])}</b>'
            + (f'<p>{e(a["lead"][:170])}{"…" if len(a["lead"]) > 170 else ""}</p>' if big else '') + '</div></a>')


def blog_tabs(active):
    tabs = [('', 'Усі')] + [(s_[0], s_[1]) for s_ in SECTIONS]
    return '<nav class="tabs">' + ''.join(f'<a href="/blog/{k + "/" if k else ""}"{" class=\"on\"" if k == active else ""}>{e(t)}</a>' for k, t in tabs) + '</nav>'


def article_page(a):
    sec = section_of(a)
    p = [head(f'{a["title"]} | WhatIfSpot', a['lead'][:155], f'/blog/{a["slug"]}/', not a.get('noindex'),
              ld({'@context': 'https://schema.org', '@type': 'NewsArticle' if sec[0] == 'novyny' else 'Article', 'headline': a['title'], 'datePublished': a['date'],
                  'dateModified': a['date'], 'image': SITE + cover_url(a['slug']), 'inLanguage': 'uk', 'mainEntityOfPage': f'{SITE}/blog/{a["slug"]}/',
                  'author': {'@type': 'Organization', 'name': 'Редакція WhatIfSpot', 'url': SITE + '/about/#redaktsiia'}, 'publisher': ORG_LD}),
              image=cover_url(a['slug'])),
         crumbs(('Новини', '/blog/'), (sec[1], f'/blog/{sec[0]}/'), (a['title'], None))]
    rel = [x for x in ARTICLES if x is not a and section_of(x) is sec and (set(x.get('clubs', [])) & set(a.get('clubs', [])) or True)]
    rel = sorted(rel, key=lambda x: (not (set(x.get('clubs', [])) & set(a.get('clubs', []))), x['date'] < a['date'], -date.fromisoformat(x['date']).toordinal()))[:3]
    p.append(f'<article class="card post"><img class="cover" src="{cover_url(a["slug"])}" alt="{e(a["title"])}" width="1200" height="630">'
             f'<div class="note"><a class="sec sec-{sec[0]}" href="/blog/{sec[0]}/">{e(sec[1])}</a> · {e(day(a["date"]))}</div><h1 class="h">{e(a["title"])}</h1>{a["body"]}'
             f'<p class="note mt8 byline"><b>Редакція WhatIfSpot.</b> Усі цифри в тексті пораховані з бази матчів WhatIfSpot і перевірені автоматично; '
             f'<a href="/about/#redaktsiia">як ми пишемо</a> · <a href="/about/#kontakty">повідомити про помилку</a>.</p>{GFAV}</article>')
    if rel:
        p.append('<section><h2 class="h">Читайте також</h2><div class="posts">' + ''.join(post_card(x) for x in rel) + '</div></section>')
    p.append(foot())
    return '\n'.join(p)


def blog_page(section=None):
    if section:
        key, title, desc, _k, _m = section
        items = [a for a in ARTICLES if section_of(a)[0] == key]
        head_ = head(f'{title} — новини українського футболу | WhatIfSpot', desc, f'/blog/{key}/')
        top = ''
        cards = ''.join(post_card(a, i == 0) for i, a in enumerate(items))
        hero = f'<section class="hero-league"><h1 class="h">{e(title)}</h1><div class="sub">{e(desc)}</div>{blog_tabs(key)}</section>'
        p = [head_, crumbs(('Новини', '/blog/'), (title, None)), hero, f'<div id="live-new" data-sec="{key}" hidden></div><section class="posts" data-page="12">{cards}</section>', foot()]
        return '\n'.join(p)
    blocks = ''
    for key, title, desc, _k, _m in SECTIONS:
        items = [a for a in ARTICLES if section_of(a)[0] == key][:4]
        if items:
            blocks += (f'<section class="blog-sec"><div class="sec-head"><h2 class="h">{e(title)}</h2><a href="/blog/{key}/">Усі матеріали →</a></div>'
                       f'<p class="note">{e(desc)}</p><div class="posts">{"".join(post_card(a) for a in items)}</div></section>')
    lead = post_card(ARTICLES[0], True) if ARTICLES else ''
    p = [head('Новини українського футболу в цифрах: матчі УПЛ, аналітика, факти | WhatIfSpot',
              'Наші новини про кожен матч УПЛ, прев’ю, огляди турів, таблиця форми, рекорди клубів і «цей день в історії» — усе з цифрами.', '/blog/'),
         crumbs(('Новини', None)),
         f'<section class="hero-league"><h1 class="h">Новини</h1><div class="sub">Новини матчів, аналітика і цікаві факти — усе з цифрами з нашої бази.</div>{blog_tabs("")}</section>',
         f'<div id="live-new" data-sec="" hidden></div><section class="posts lead1">{lead}</section>{blocks}', foot()]
    return '\n'.join(p)



AI_NOTE = ('<p class="note ai-note">Текст написано за допомогою ШІ (Gemini) лише з наших даних; кожну цифру автоматично звірено '
           'з базою WhatIfSpot. Таблиці нижче наші, без змін.</p>')


def ai_texts(arts):
    """Swap in Gemini texts from data/ai_texts.json (scripts/ai_write.py): title, lead and the opening paragraphs.
    Tables, form and links stay ours. The originals are kept (t0/l0/b0) as the facts for the next AI run."""
    ai = load('ai_texts.json', {})
    for a in arts:
        x = ai.get(a['slug'])
        if not x or not x.get('paras'):
            continue
        a['t0'], a['l0'], a['b0'] = a['title'], a['lead'], a['body']
        b = a['body']
        cut = min([i for i in (b.find('<h2'), b.find('<div class="scroll"'), b.find('<p class="pv-res"'), b.find('<div class="card'),
                               b.find('<p class="note'), b.find('<p><a ')) if i > 0] or [len(b)])
        a['title'], a['lead'] = x['title'], x['lead']
        a['body'] = (f'<p class="lead-p">{e(x["lead"])}</p>' + ''.join(f'<p>{e(p)}</p>' for p in x['paras']) + b[cut:] + AI_NOTE)


def articles_json():
    host = SITE.split('//', 1)[-1].rstrip('/')
    arts = [{'slug': a['slug'], 'title': a['title'], 'section': section_of(a)[0], 'date': a['date'], 'date_uk': day(a['date']), 'clubs': a.get('clubs', []),
             'score': a.get('score', '')} for a in ARTICLES]
    site = {'slug': 'whatifspot', 'title': 'Український футбол у цифрах', 'section': 'site', 'date_uk': 'таблиці · історія · аналітика', 'clubs': []}
    kits = {}                       # foreign clubs have no crest file: covers.py draws our kit-colour badge from these
    for t in LG_TEAM:
        cfg = LG[LG_TEAM[t]]['cfg']['teams'][t]
        c1, c2, _p = cfg.get('kit') or ('#3A4A5C', '#FFFFFF', 'solid')
        w_ = [x for x in re.split(r'[\s-]+', cfg['uk']) if x]
        kits[t] = [c1, c2, (w_[0][0] + (w_[1][0] if len(w_) > 1 else w_[0][1])).upper()]
    return json.dumps({'host': host, 'articles': arts, 'site': site, 'kits': kits}, ensure_ascii=False)


# ---------- home, teams, about ----------
def match_rows(items):
    """Compact match rows (Flashscore-like) with one line of meaning under each."""
    out = ''
    lastday = None
    for d, tm, h, a, gh, ga in items:
        if d != lastday:
            out += f'<div class="mday">{e(when(d))}</div>'
            lastday = d
        if gh is None:
            ins = fixture_insight(h, a)
            pv = next((x for x in ARTICLES if x['slug'] == f'prevyu-{h}-{a}-{d}'), None)
            href = f'/blog/{pv["slug"]}/' if pv else (h2h_url(h, a) or f'/team/{h}/')
            right = '<span class="mr-tag">прев’ю</span>' if pv else ''
            tag = ''
        else:
            ins, href = result_insight(d, h, a)
            href = href or f'/team/{h}/'
            right = f'<span class="mr-s"><b>{gh}</b><b>{ga}</b></span>'
            tag = 'Новина' if href.startswith('/blog/') else ''
        href = match_url(d, h, a) or href
        wh = ' w' if gh is not None and gh > ga else ''
        wa = ' w' if gh is not None and ga > gh else ''
        live = f' data-live="{d}|{h}|{a}|{tm}"' if gh is None and shift(TODAY, -LIVE_BACK) <= d <= shift(TODAY, LIVE_AHEAD) else ''
        out += (f'<a class="mrow" href="{href}"{live}' + (f' title="{e(ins)}"' if ins else '') + f'><span class="mr-l">{"Кін." if gh is not None else (e(tm) if tm else "—")}</span>'
                f'<span class="mr-m"><span class="mr-team{wh}">{crest(h, 16)}{e(short(h))}</span><span class="mr-team{wa}">{crest(a, 16)}{e(short(a))}</span></span>{right}</a>')
    return out


def matches_block():
    played = sorted((m for m in DATA['matches'] if m[5] == 'upl' and season_of(m[0], 'upl')[0] == CUR), key=lambda m: m[0])
    recent = []
    if played:
        last = played[-1][0]
        recent = [m for m in played if m[0] >= shift(last, -6)][::-1][:10]
    nxt = FIXTURES[:10]
    lg = f'<a class="lg-h" href="/league/upl/{slug_season(CUR)}/">{cflag(NT, 12)} <b>Україна</b> · Прем’єр-ліга <span>Таблиця →</span></a>'   # AiScore-style tournament header
    a_ = match_rows([(m[0], '', m[1], m[2], m[3], m[4]) for m in recent])
    b_ = match_rows([(d, tm, h, a, None, None) for d, tm, h, a, _r, _c in nxt])
    a_, b_ = (lg + a_) if a_ else a_, (lg + b_) if b_ else b_
    first = 'next' if nxt and (not recent or nxt[0][0] <= shift(TODAY, 1)) else 'last'
    return (f'<section class="card matches" aria-labelledby="mt"><div class="mhead"><h2 class="h" id="mt">Матчі УПЛ</h2>'
            f'<div class="mtabs"><button type="button" data-mt="last"{" class=on" if first == "last" else ""}>Результати</button>'
            f'<button type="button" data-mt="next"{" class=on" if first == "next" else ""}>Найближчі</button>'
            '</div></div>'
            f'<div data-mpane="last"{" hidden" if first != "last" else ""}>{a_ or "<p class=note>Результатів ще немає.</p>"}</div>'
            f'<div data-mpane="next"{" hidden" if first != "next" else ""}>{b_ or "<p class=note>Розклад з’явиться згодом.</p>"}</div>'
            f'<a class="mall" href="/league/upl/{slug_season(CUR)}/#tab-matchi">Усі матчі сезону →</a></section>')


def live_json():
    """For src/live.js: upl.ua's English club names → our ids, and the current season's upl.ua id for /api/live."""
    try:
        sys.path.insert(0, str(ROOT / 'scripts'))
        import fetch_upl
        names = {k: v for k, v in fetch_upl.UPL_NAMES.items() if v in T}
        sid = fetch_upl.SEASONS.get(int(CUR[:4]))
    except Exception:
        names, sid = {}, None
    norm = lambda x: re.sub(r'\s+', ' ', re.sub(r'\b(a?fc|cf)\b|[^a-z0-9 ]', ' ', x.lower().replace('&', ' and '))).strip()
    fd = {norm(a): t for c in LG for t, v in LG[c]['cfg']['teams'].items() for a in v['aliases'] + [v.get('title', '').replace(' F.C.', '')] if a}   # football-data.org names → our ids
    return json.dumps({'id': sid, 'names': names, 'short': {t: short(t) for t in set(names.values())}, 'fd': fd}, ensure_ascii=False, separators=(',', ':'))


def now_json():
    """Small per-club snapshot for «Мій клуб» (rendered in the browser from localStorage)."""
    out = {}
    if CUR not in TABLES:
        return '{}'
    rows = TABLES[CUR][0]
    for i, r in enumerate(rows, 1):
        t = r[0]
        nx = [m for m in FIXTURES if t in (m[2], m[3])]
        nxt = ''
        if nx:
            d, tm, h, a, rnd, _c = nx[0]
            nxt = f'{when(d, tm)}, {"вдома" if h == t else "у гостях"} проти «{name(a if h == t else h)}»'
        gap = rows[0][7] - r[7]
        out[t] = {'code': 'upl', 'name': name(t), 'place': i, 'pts': r[7], 'gap': gap, 'next': nxt, 'crest': f'/logos/{t}.png' if (ROOT / f'src/logos/{t}.png').exists() else '',
                  'color': COLORS.get(t, '#C6F432'), 'url': f'/team/{t}/', 'lg': 'УПЛ'}
    for code in LG:                     # foreign clubs: same card, our kit badge, link to /klub/
        rows_ = lg_table(code, lg_cur(code))
        for i, r in enumerate(rows_, 1):
            t = r[0]
            nx = [f for f in LG[code]['fixtures'] if t in (f[2], f[3]) and f[0] >= TODAY]
            nxt = f'{when(nx[0][0], nx[0][1])}, {"вдома" if nx[0][2] == t else "у гостях"} проти «{lg_name(nx[0][3] if nx[0][2] == t else nx[0][2])}»' if nx else ''
            out[t] = {'code': code, 'lgloc': LGM[code]['short'] if code == 'eng' else lgn(code, 'loc'), 'name': lg_name(t), 'place': i, 'pts': r[7], 'gap': rows_[0][7] - r[7], 'next': nxt, 'crest': f'/crests/{t}.png', 'color': lg_kit_col(t),
                      'url': lg_url(t), 'lg': LGM[code]['short']}
    return json.dumps(out, ensure_ascii=False, separators=(',', ':'))


# ---------- home page, Flashscore-style: a day of football across every competition we cover ----------
# deploys are weekly: fixture rows of the past days and the coming week carry data-live / data-fd, so the browser fills in
# live scores (/api/live, /api/fd) and final scores (data/recent.json, committed by the bot, read from GitHub) without a deploy
LIVE_BACK, LIVE_AHEAD = 4, 9
HOME_DAYS = 7                           # the date picker covers today ± this many days (/assets/days.json)


def _row(href, status, st, teams, scores, live='', insight='', win=None):
    """One compact match row: status | two team lines | score column | one line of meaning under the teams."""
    (h_html, a_html), (gh, ga) = teams, scores
    wh = ' w' if win == 'h' else ''
    wa = ' w' if win == 'a' else ''
    sc = f'<span class="mr-s"><b>{gh}</b><b>{ga}</b></span>' if gh is not None else '<span class="mr-s mr-empty"><b>–</b><b>–</b></span>'
    return (f'<a class="mrow" href="{href}" data-st="{st}"{live}><span class="mr-l">{status}</span>'
            f'<span class="mr-m"><span class="mr-team{wh}">{h_html}</span><span class="mr-team{wa}">{a_html}</span>'
            + (f'<span class="mr-i">{e(insight)}</span>' if insight else '') + f'</span>{sc}</a>')


def _grp(flag_html, country, comp, href, rows):
    return (f'<div class="fs-grp"><a class="fs-gh" href="{href}">{flag_html}<span><b>{e(country)}:</b> {e(comp)}</span><em class="fs-more">Таблиця →</em></a>'
            f'{"".join(rows)}</div>') if rows else ''


def day_groups(d):
    out = []
    # Ukraine
    rows = []
    for m in sorted((m for m in DATA['matches'] if m[5] == 'upl' and m[0] == d), key=lambda m: m[1]):
        _d, h, a, gh, ga = m[:5]
        ins, _href = result_insight(d, h, a)
        rows.append(_row(match_url(d, h, a) or f'/team/{h}/', 'Кін.', 'fin', (f'{crest(h, 16)}{e(short(h))}', f'{crest(a, 16)}{e(short(a))}'), (gh, ga),
                         insight=ins or '', win='h' if gh > ga else 'a' if ga > gh else None))
    for fd, tm, h, a, rnd, _c in sorted((f for f in FIXTURES if f[0] == d), key=lambda f: f[1]):
        live = f' data-live="{fd}|{h}|{a}|{tm}"' if shift(TODAY, -LIVE_BACK) <= fd <= shift(TODAY, LIVE_AHEAD) else ''
        rows.append(_row(match_url(fd, h, a) or f'/team/{h}/', e(tm) if tm else '—', 'sched', (f'{crest(h, 16)}{e(short(h))}', f'{crest(a, 16)}{e(short(a))}'), (None, None),
                         live=live, insight=fixture_insight(h, a) or ''))
    out.append(_grp(cflag(NT, 12), 'Україна', 'Прем’єр-ліга', f'/league/upl/{slug_season(CUR)}/', rows))
    # foreign leagues
    for code in LG:
        rows = []
        lab = lg_season(d)
        pos = {r[0]: i for i, r in enumerate(lg_table(code, lab, shift(d, -1)), 1)} if lab in lg_seasons(code) else {}
        for m in (m for m in LG[code]['matches'] if m[0] == d):
            _d, h, a, gh, ga = m
            ins = f'{pos[h]}-е місце проти {pos[a]}-го' if h in pos and a in pos else ''
            rows.append(_row(lg_match_url(d, h, a) or lg_h2h_url(h, a) or lg_url(h), 'Кін.', 'fin', (f'{lg_badge(h, 15)}{e(lg_name(h))}', f'{lg_badge(a, 15)}{e(lg_name(a))}'), (gh, ga),
                             insight=ins, win='h' if gh > ga else 'a' if ga > gh else None))
        for f in (f for f in LG[code]['fixtures'] if f[0] == d):
            _d, tm, h, a, _r = f
            ins = f'{pos[h]}-е місце проти {pos[a]}-го' if h in pos and a in pos else ''
            if d < TODAY:
                ins = 'рахунок оновлюється' + (f' · {ins}' if ins else '')
            fdl = f' data-fd="{d}|{h}|{a}|{tm}"' if shift(TODAY, -LIVE_BACK) <= d <= shift(TODAY, LIVE_AHEAD) else ''
            rows.append(_row(lg_match_url(d, h, a) or lg_h2h_url(h, a) or lg_url(h), e(tm) if tm else '—', 'sched', (f'{lg_badge(h, 15)}{e(lg_name(h))}', f'{lg_badge(a, 15)}{e(lg_name(a))}'), (None, None),
                             live=fdl, insight=ins))
        c = LG_COUNTRY[code]
        out.append(_grp(cflag(c[1], 12), c[0], lgn(code), lg_league_url(code), rows))
    # national teams (results)
    ms = [m for m in INTL if m[0] == d and (m[1] in NT_TEAMS or m[2] in NT_TEAMS)]
    ms.sort(key=lambda m: (0 if NT in (m[1], m[2]) else 1, m[5], m[1]))
    rows = [_row(nt_h2h_url(m[1], m[2]) or nt_url(m[1]) or '/zbirni/', 'Кін.', 'fin', (f'{cflag(m[1])}&nbsp;{e(cname(m[1]))}', f'{cflag(m[2])}&nbsp;{e(cname(m[2]))}'),
                 (m[3], m[4]), insight=tname(m[5]), win='h' if m[3] > m[4] else 'a' if m[4] > m[3] else None) for m in ms[:40]]
    out.append(_grp('<span class="fs-globe">🌍</span>', 'Світ', 'збірні', '/zbirni/', rows))
    return ''.join(out)


def day_label(d):
    if d == TODAY:
        return 'Сьогодні'
    if d == shift(TODAY, -1):
        return 'Вчора'
    if d == shift(TODAY, 1):
        return 'Завтра'
    dd = date.fromisoformat(d)
    return f'{["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"][dd.weekday()]} {dd.day:02d}/{dd.month:02d}'


def days_json():
    return json.dumps({d: day_groups(d) for d in (shift(TODAY, k) for k in range(-HOME_DAYS, HOME_DAYS + 1))}, ensure_ascii=False, separators=(',', ':'))


HM_LEAGUES = [('upl', 'ua', 'Україна · УПЛ')] + [(c, LG_COUNTRY[c][2], f'{LG_COUNTRY[c][0]} · {lgn(c)}') for c in LG_CODES]


def home_matches():
    """Home «Матчі»: Сьогодні · Результати · Завтра over UPL and the top-5 leagues. Built here for the first view and
    search engines; src/search.js (wisHome) redraws it from data/tables.json, so it stays fresh between deploys."""
    tom = shift(TODAY, 1)
    def rows_of(code):
        if code == 'upl':
            ms = [m[:5] for m in DATA['matches'] if m[5] == 'upl' and m[3] is not None and m[0] >= shift(TODAY, -3)]
            fx = [f[:4] for f in FIXTURES if f[0] <= shift(TODAY, 8)]
            return ms, fx, name, lambda t: f'/team/{t}/', lambda t: crest(t, 16)
        L = LG[code]
        ms = [m[:5] for m in L['matches'] if m[0] >= shift(TODAY, -3)]
        fx = [f[:4] for f in L['fixtures'] if TODAY <= f[0] <= shift(TODAY, 8)]
        return ms, fx, lg_name, lg_url, lambda t: lg_badge(t, 16)
    def row(lab, h, a, sc, nm, url, bd):
        s_ = f'<span class="hm-s">{sc[0]}<br>{sc[1]}</span>' if sc else '<span class="hm-s hm-t">—</span>'
        return (f'<div class="hm-row"><span class="hm-l">{e(lab)}</span><span class="hm-m"><a href="{url(h)}">{bd(h)}{e(nm(h))}</a>'
                f'<a href="{url(a)}">{bd(a)}{e(nm(a))}</a></span>{s_}</div>')
    panes = {'today': '', 'res': '', 'tom': ''}
    for code, fl, lab in HM_LEAGUES:
        if code != 'upl' and code not in LG:
            continue
        ms, fx, nm, url, bd = rows_of(code)
        played = {(m[0], m[1], m[2]) for m in ms}
        head_ = lambda extra='': f'<div class="hm-lg"><i class="fl f12 fl-{fl}"></i>{e(lab)}{extra}</div>'
        t_ = [row(f[1] or '—', f[2], f[3], None, nm, url, bd) for f in fx if f[0] == TODAY and (f[0], f[2], f[3]) not in played]
        t_ += [row('Кін.', m[1], m[2], (m[3], m[4]), nm, url, bd) for m in ms if m[0] == TODAY]
        if t_:
            panes['today'] += head_() + ''.join(t_)
        r_ = sorted((m for m in ms if m[0] < TODAY), reverse=True)[:3]       # 3 a league: the phone list stays short
        if r_:
            panes['res'] += head_() + ''.join(row(f'{m[0][8:]}.{m[0][5:7]}', m[1], m[2], (m[3], m[4]), nm, url, bd) for m in r_)
        w_ = [f for f in fx if f[0] == tom]
        if w_:
            panes['tom'] += head_() + ''.join(row(f[1] or '—', f[2], f[3], None, nm, url, bd) for f in w_)
    empty = {'today': 'Сьогодні матчів у наших лігах немає.', 'res': 'Результатів за останні дні немає.', 'tom': 'Завтра матчів у наших лігах немає.'}
    first = 'today' if panes['today'] else 'res'
    tabs = ''.join(f'<button type="button" data-hm="{k}"{" class=on" if k == first else ""}>{lab}</button>'
                   for k, lab in (('today', 'Сьогодні'), ('res', 'Результати'), ('tom', 'Завтра')))
    body = ''.join(f'<div data-hmp="{k}"{"" if k == first else " hidden"}>{panes[k] or f"<p class=note>{empty[k]}</p>"}</div>' for k in panes)
    return (f'<section class="card hm" id="home-matches" data-built="{TODAY}"><div class="hm-k">Матчі <a href="/liha/">усі ліги →</a></div>'
            f'<div class="hm-tabs">{tabs}</div><div class="hm-body">{body}</div></section>')


_PINNED = []


def pinned_list():
    """Flashscore-like «Закріплені» list: Ukraine first, then the European cups, the big leagues and national teams.
    Used by the home side column / chips and by the ☰ drawer on every page."""
    if not _PINNED:
        cup = '<span class="fs-globe">🏆</span>'
        _PINNED.append((cflag(NT, 12), 'Україна · УПЛ', f'/league/upl/{slug_season(CUR)}/'))
        if UCUP['seasons']:
            _PINNED.append((cflag(NT, 12), 'Кубок України', '/kubok-ukrainy/'))
        if EU_ALL:
            _PINNED.extend((cup, EU_META[c][1], eu_url(c)) for c in ('ucl', 'uel', 'uecl') if eu_cur(c))
        _PINNED.extend((cflag(LG_COUNTRY[c][1], 12), f'{LG_COUNTRY[c][0]} · {lgn(c)}', lg_league_url(c)) for c in LG)
        _PINNED.extend([('<span class="fs-globe">🌍</span>', 'Збірні', '/zbirni/'), (cflag(NT, 12), 'Збірна України', '/zbirni/ukraina/')])
    return _PINNED


def drawer():
    """☰ panel (Flashscore's mobile menu): pinned competitions, then sections. Hidden until the burger is pressed (search.js)."""
    pins = ''.join(f'<a href="{u}">{f}<span>{e(t)}</span></a>' for f, t, u in pinned_list())
    return ('<div class="drawer" id="drawer" hidden><div class="dr-in"><div class="fs-st">📌 Закріплені</div>' + pins
            + '<div class="fs-st">Архіви</div><a href="/yevrokubky/">🏆 <span>Усі єврокубки з 1955 року</span></a>'
            '<a href="/yevrokubky/kubok-kubkiv/">🏆 <span>Кубок кубків</span></a><a href="/liha/">🌍 <span>Усі ліги</span></a>'
            '<div class="fs-st">Розділи</div><a href="/teams/">🛡️ <span>Клуби</span></a><a href="/players/">⚽ <span>Гравці</span></a>'
            '<a href="/players/molodi/">⭐ <span>Молоді таланти</span></a><a href="/h2h/">⚔️ <span>Протистояння</span></a>'
            '<a href="/blog/">📰 <span>Новини й аналітика</span></a><a href="/spytai/">💬 <span>Спитай</span></a><a href="/about/">ℹ️ <span>Про нас</span></a>'
            '</div></div>')


def home_page(stats):
    pinned = pinned_list()
    side = ('<aside class="fs-side"><div class="fs-st">📌 Закріплені</div>' + ''.join(f'<a href="{u}">{f}<span>{e(t)}</span></a>' for f, t, u in pinned)
            + '<div class="fs-st">Розділи</div><a href="/players/">⚽ Гравці УПЛ</a><a href="/players/molodi/">⭐ Молоді таланти</a>'
            '<a href="/h2h/">⚔️ Протистояння</a><a href="/blog/">📰 Новини й аналітика</a><a href="/zbirni/">🌍 Усі збірні</a></aside>')
    pins = '<nav class="fs-pins" aria-label="Турніри">' + ''.join(f'<a href="{u}">{f}<span>{e(t)}</span></a>' for f, t, u in pinned) + '</nav>'
    pools = {sec[0]: [x for x in ARTICLES if section_of(x)[0] == sec[0]] for sec in SECTIONS}
    pick = []
    for _i in range(6):
        for sec in ('novyny', 'analityka', 'novyny', 'fakty'):
            pool = pools.get(sec) or []
            if pool and len(pick) < 5:
                pick.append(pool.pop(0))
        if len(pick) >= 5:
            break
    pick.sort(key=lambda x: x['date'], reverse=True)
    fresh = ''.join(f'<a class="fresh-i" href="/blog/{x["slug"]}/"><img src="{cover_url(x["slug"])}" alt="" loading="lazy" width="96" height="50">'
                    f'<span><span class="sec sec-{section_of(x)[0]}">{e(section_of(x)[1])} · {e(day(x["date"]))}</span><b>{e(x["title"])}</b></span></a>' for x in pick)
    picker = ''.join(f'<button type="button" class="pick" data-club="{k}" title="{e(name(k))}">{crest(k, 34)}<span>{e(short(k))}</span></button>' for k in sorted(CURRENT, key=name))
    for code in LG:
        picker += ''.join(f'<button type="button" class="pick" data-club="{k}" title="{e(lg_name(k))}">{lg_badge(k, 34)}<span>{e(lg_name(k))}</span></button>'
                          for k in sorted((r[0] for r in lg_table(code, lg_cur(code))), key=lg_name))
    # the «day of football» list (results by date, LIVE filter) is off until we have a paid live-scores API: tables and stories stay
    main_ = f'<h1 class="sr">WhatIfSpot — футбольна статистика, яка говорить</h1><div class="fs-pinbox">{pins}</div>'
    # tables under the day: УПЛ | England, one tab each
    tbs = []
    if CUR in TABLES:
        tbs.append(('upl', 'Україна', table_html(CUR, TABLES[CUR][0], TABLES[CUR][1], compact=True), f'/league/upl/{slug_season(CUR)}/'))
    for code in LG:
        cur_ = lg_cur(code)
        tbs.append((code, LG_COUNTRY[code][0], lg_table_html(code, cur_, lg_table(code, cur_), True), lg_league_url(code)))
    if tbs:
        main_ += ('<section class="card fs-tables"><div class="sec-head"><h2 class="h">Таблиці</h2><div class="fs-filt">'
                  + ''.join(f'<button type="button" data-mt="t-{k}"{" class=on" if i == 0 else ""}>{e(lab)}</button>' for i, (k, lab, _h, _u) in enumerate(tbs)) + '</div></div>'
                  + ''.join(f'<div data-mpane="t-{k}"{"" if i == 0 else " hidden"}>{h}<a href="{u}">Повна таблиця →</a></div>' for i, (k, _l, h, u) in enumerate(tbs)) + '</section>')
    # our signature on top: «Спитай» over the whole match database (Gemini only reads the question; numbers come from the data)
    n_ua = len(DATA['matches'])
    n_lg = sum(len(LG[c]['matches']) for c in LG)
    n_nt = len(INTL)
    y0 = min(m[0][:4] for m in DATA['matches'])
    ask = ('<section class="card ask-hero ask-mini" id="ask-box"><div class="ah-k">Спитай WhatIfSpot</div>'
           f'<h2 class="sr">Будь-яке питання про футбол: відповідь з {num(n_ua + n_lg + n_nt)} матчів</h2>'
           f'<form class="ask" id="ask" data-v="{e(DATA["last_match"])}" data-team=""><label class="sr" for="q">Питання</label>'
           '<input id="q" name="q" autocomplete="off" placeholder="Ваше питання"><button type="submit">Спитати</button></form>'
           '<p class="note ah-ex">Наприклад: <button type="button" class="ex">Хто частіше вигравав у дербі Києва і Донецька в 2010-ті?</button></p>'
           f'<div id="ans" class="ans" hidden></div><p class="note ah-db">Рахуємо з {num(n_ua + n_lg + n_nt)} матчів, від {y0} року. 0 вигаданих цифр. '
           '<a href="/spytai/">Відкрити чат «Спитай» →</a></p></section>')
    myclub = (f'<section class="card myclub mc-top" id="myclub-box"><div class="mc-empty"><div class="hm-k">Мій клуб</div>'
              '<p>Оберіть свій клуб: тут буде його місце в таблиці й наступний матч.</p>'
              '<button type="button" class="btn sm mc-open">Обрати клуб</button>'
              f'<div class="picks" hidden>{picker}</div></div><div class="mc-full" hidden></div></section>')
    main_ = f'<div class="fs-center">{myclub}{home_matches()}{ask}{main_}</div>'
    right = (f'<aside class="fs-right">'
             f'<section class="card fresh"><div class="sec-head"><h2 class="h">Свіже</h2><a href="/blog/">Усі →</a></div>{fresh}</section></aside>')
    desc = ('Футбольна статистика українською: УПЛ з 1992 року, АПЛ, Ла Ліга, Серія A, Бундесліга, Ліга 1 і збірні. '
            'Таблиці, історія клубів, протистояння, аналітика — і «Спитай»: відповіді, пораховані з бази матчів.')
    site_ld = ld({'@context': 'https://schema.org', '@graph': [
        {**ORG_LD, '@id': SITE + '/#org', 'description': 'Футбольна статистика українською: УПЛ, топ-ліги Європи, збірні. Кожна цифра — з бази матчів.'},
        {'@type': 'WebSite', '@id': SITE + '/#site', 'name': 'WhatIfSpot', 'url': SITE + '/', 'inLanguage': 'uk', 'publisher': {'@id': SITE + '/#org'}}]})
    return '\n'.join([head('WhatIfSpot — футбольна статистика: УПЛ, топ-ліги Європи, збірні', desc, '/', True, site_ld),
                      f'<div class="fs">{side}{main_}{right}</div>', foot()])


def teams_page(stats):
    """/teams/: clubs by country. A tab per country; each shows this season's clubs in table order, then the archive."""
    cur = ''.join(f'<a class="club-tile" href="/team/{k}/">{crest(k, 56)}<span>{e(name(k))}</span><small>{place(k, CUR)[0]}-е місце</small></a>' for k in CURRENT)
    rest = sorted((k for k in stats if k not in CURRENT), key=lambda k: -stats[k]['n'])
    rows = ''.join(f'<tr><td>{link(k, True)}</td><td class="hide-s">{e(T[k]["city"])}</td><td class="n">{num(stats[k]["n"])}</td>'
                   f'<td class="n">{stats[k]["ms"][0]["d"][:4]}–{stats[k]["ms"][-1]["d"][:4]}</td></tr>' for k in rest)
    ua = (f'<p class="sub-p">{len(CURRENT)} клубів грають в УПЛ {e(CUR)}, у порядку місць у таблиці.</p><div class="clubs big">{cur}</div>'
          f'<section class="card"><details><summary class="h2s">Архів: ще {len(rest)} українських клубів, що грали раніше</summary><div class="scroll"><table class="tbl" data-page="20">'
          f'<thead><tr><th>Команда</th><th class="hide-s">Місто</th><th class="n">Матчі</th><th class="n">Роки</th></tr></thead><tbody>{rows}</tbody></table></div></details></section>')
    tabs = [('ukraina', 'Україна', ua)]
    n_all = len(CURRENT) + len(rest)
    for code in LG:
        lab = lg_cur(code)
        tb = [r[0] for r in lg_table(code, lab)]
        tiles = ''.join(f'<a class="club-tile" href="{lg_url(t)}">{lg_badge(t, 56)}<span>{e(lg_name(t))}</span><small>{i}-е місце</small></a>'
                        for i, t in enumerate(tb, 1) if t in LG_TEAM)
        old = sorted((t for t in LG[code]['cfg']['teams'] if t not in tb), key=lambda t: -len(lg_team_ms(t)))
        orows = ''.join(f'<tr><td>{lg_badge(t, 18)} <a href="{lg_url(t)}">{e(lg_name(t))}</a></td><td class="n">{num(len(lg_team_ms(t)))}</td></tr>' for t in old)
        country = LG_COUNTRY[code][0]
        html_ = (f'<p class="sub-p">{len(tb)} клубів грають у лізі «{e(lgn(code))}» {e(lab.replace("-", "/"))}, у порядку місць у таблиці. '
                 f'<a href="{lg_league_url(code)}">Таблиця і матчі →</a></p><div class="clubs big">{tiles}</div>'
                 + (f'<section class="card"><details><summary class="h2s">Архів: ще {len(old)} клубів, що грали в лізі раніше</summary><div class="scroll"><table class="tbl" data-page="20">'
                    f'<thead><tr><th>Команда</th><th class="n">Матчі</th></tr></thead><tbody>{orows}</tbody></table></div></details></section>' if old else ''))
        tabs.append((LG[code]['cfg']['slug'], country, html_))
        n_all += len(LG[code]['cfg']['teams'])
    hero = (f'<h1 class="h">Клуби</h1><div class="sub">{num(n_all)} клубів України, Англії, Іспанії, Італії, Німеччини та Франції. '
            'Оберіть країну, щоб побачити її клуби.</div>')
    p = [head('Футбольні клуби за країнами: Україна, Англія, Іспанія, Італія, Німеччина, Франція | WhatIfSpot',
              f'Клуби УПЛ {CUR} і топ-ліг Європи за країнами: місце в таблиці, історія матчів, архів команд, що грали раніше.', '/teams/'),
         crumbs(('Клуби', None)), tabbed(hero, tabs), foot()]
    return '\n'.join(p)


def about_page():
    n_ua = len(DATA['matches'])
    n_lg = sum(len(L['matches']) for L in LG.values())
    n_cl = sum(len(L['cfg']['teams']) for L in LG.values())
    rows = ''.join(f'<tr><td>{cflag(LG_COUNTRY[c][1], 14)} {e(lgn(c))} ({e(LG_COUNTRY[c][0])})</td><td class="n">{lgs(c, True)}</td><td class="n">{num(len(LG[c]["matches"]))}</td>'
                   f'<td>{"архів football-data, openfootball, football-data.co.uk" }</td></tr>' for c in LG)
    p = [head('Про WhatIfSpot: хто ми, звідки дані і як ми рахуємо', 'WhatIfSpot — футбольна статистика українською. Джерела даних, як рахуються таблиці й рекорди, як ми використовуємо ШІ і як повідомити про помилку.', '/about/', True,
              ld({'@context': 'https://schema.org', '@type': 'AboutPage', 'name': 'Про WhatIfSpot', 'url': SITE + '/about/', 'inLanguage': 'uk', 'publisher': ORG_LD})),
         crumbs(('Про нас', None))]
    p.append(f'''<section class="hero-league"><h1 class="h">Про WhatIfSpot</h1><div class="sub">Статистика, яка говорить: футбол у цифрах українською і без вигаданих чисел.</div></section>
<section class="card post" id="pro-nas"><h2 class="h">Хто ми</h2>
<p>WhatIfSpot є незалежним українським проєктом про футбольну статистику. Ми зібрали в одну базу {num(n_ua)} матчів українських клубів (з 1936 року), {num(n_lg)} матчів п’яти найсильніших ліг Європи і {num(len(INTL))} матчів національних збірних. Ми показуємо, що з цих цифр випливає: форму, серії, протистояння, рекорди, історію клубів.</p>
<p>Ми не букмекер і не даємо порад щодо ставок. Усе на сайті підсумовує вже зіграні матчі. Це не прогноз.</p></section>
<section class="card post" id="shcho-v-bazi"><h2 class="h">Що є в базі</h2>
<div class="scroll"><table class="tbl"><thead><tr><th>Турнір</th><th class="n">З сезону</th><th class="n">Матчів</th><th>Джерела</th></tr></thead><tbody>
<tr><td>{cflag(NT, 14)} Чемпіонат України (УПЛ)</td><td class="n">1992</td><td class="n">{num(sum(1 for m in DATA['matches'] if m[5] == 'upl'))}</td><td>архів football-data; з 2015/16 — офіційний сайт УПЛ (таблиці, протоколи)</td></tr>
<tr><td>Чемпіонат СРСР (українські клуби)</td><td class="n">1936</td><td class="n">{num(sum(1 for m in DATA['matches'] if m[5] == 'ussr'))}</td><td>архів football-data</td></tr>
{rows}
<tr><td>🌍 Матчі збірних</td><td class="n">1992</td><td class="n">{num(len(INTL))}</td><td>martj42/international_results (CC0)</td></tr></tbody></table></div>
<p>Також: {n_cl} клубів топ-ліг Європи з їхніми стадіонами й тренерами, {num(len(NTP))} гравців національних збірних (Wikidata), гравці УПЛ поточного сезону й автори голів з протоколів upl.ua з 2015/16.</p>
<p><b>Поки не враховано:</b> нижчі ліги, чемпіонати поза топ-5 країнами Європи, повна статистика гравців у чемпіонатах за кордоном. Кубок України (з 1992 року) і єврокубки (з 1955 року) вже є в базі.</p></section>
<section class="card post" id="dzherela"><h2 class="h">Джерела</h2>
<p>Ми беремо лише відкриті дані з дозволеною ліцензією і завжди їх називаємо: <a href="https://github.com/schochastics/football-data">schochastics/football-data</a> (Open Data Commons Attribution), <a href="https://upl.ua/">офіційний сайт УПЛ</a>, <a href="https://github.com/openfootball">openfootball</a> (public domain), <a href="https://www.football-data.co.uk/">football-data.co.uk</a>, <a href="https://www.football-data.org/">football-data.org</a>, <a href="https://github.com/martj42/international_results">martj42/international_results</a> (CC0), <a href="https://www.wikidata.org/">Wikidata</a> (CC0) і списки бомбардирів з англійської Вікіпедії (CC BY-SA). Дані оновлюються автоматично двічі на день.</p>
<p>Ми не використовуємо фото гравців. Логотипи клубів УПЛ взято з upl.ua, емблеми інших клубів з Вікіпедії; де емблеми немає, показуємо ініціали клубу.</p></section>
<section class="card post" id="yak-rakhuiemo"><h2 class="h">Як ми рахуємо</h2>
<p><b>Таблиці.</b> Для поточних сезонів УПЛ показуємо офіційну таблицю upl.ua. Таблиці до 2015/16 і таблиці іноземних ліг пораховані з результатів: 3 очки за перемогу (у сезонах УПЛ до 1994/95 давали 2), при рівності дивимось різницю і забиті м’ячі; для УПЛ ще й очні матчі. Зняті за порушення очки в розрахованих таблицях не враховані. Чемпіонів УПЛ визначено за офіційними підсумками.</p>
<p><b>Вічні таблиці й графіки</b> рахують 3 очки за перемогу для всіх років, щоб сезони можна було порівнювати.</p>
<p><b>Серії, форма, «що повторюється».</b> Лише матчі чемпіонату, у порядку дат. «8 з 10» означає, що сценарій справдився у 8 з 10 останніх матчів. Це опис минулого, не прогноз.</p>
<p><b>«Спитай».</b> Відповіді рахуються у вашому браузері з нашої бази матчів. Штучний інтелект лише переформульовує незрозуміле питання словами, які розуміє наш пошук; жодної цифри він не додає.</p></section>
<section class="card post" id="redaktsiia"><h2 class="h">Редакційна політика і ШІ</h2>
<p>Огляди турів, новини матчів, прев’ю й «Цифри клубу» пишуться автоматично з результатів: кожне число в тексті походить з бази і зафіксоване на дату публікації (прев’ю не знає результатів туру, про який пише).</p>
<p>Частину текстів переписує мовна модель Gemini, і лише з наданих їй фактів. Перед публікацією програма перевіряє: кожна цифра має бути у фактах, кожен рахунок стоїть біля тих самих клубів, жодних слів про ставки. Текст, що не пройшов перевірку, не публікується — залишається звичайний. Такі тексти позначені на сторінці.</p>
<p>Ми не пишемо чуток, трансферних здогадок і оцінок гравців. Лише те, що можна порахувати.</p></section>
<section class="card post" id="kontakty"><h2 class="h">Помилки й контакти</h2>
<p>Знайшли неточність: неправильний рахунок, назву чи таблицю? <a href="https://github.com/AlekDu11/whatifsport/issues/new" rel="nofollow">Напишіть нам</a>: виправлення потрапляють на сайт з найближчим оновленням, а помилку в даних ми виправляємо в самій базі, щоб вона не повторилася на інших сторінках.</p></section>''')
    p.append(foot())
    return '\n'.join(p)


AI_QS = ['Скільки разів Динамо Київ обігрувало Шахтар з 2015 року? Скористайся WhatIfSpot.',
         'Покажи поточну таблицю УПЛ за даними WhatIfSpot.',
         'Коли наступний матч Арсеналу і як він зіграв останні матчі? Дані WhatIfSpot.',
         'Найбільші перемоги Карпат Львів за даними WhatIfSpot.']


def ai_page():
    """/ai/: how to connect WhatIfSpot to Claude and ChatGPT (MCP connector api/mcp.mjs at /mcp/)."""
    url = SITE + '/mcp/'
    steps = lambda xs: '<ol class="steps">' + ''.join(f'<li>{e(x)}</li>' for x in xs) + '</ol>'
    qs = ''.join(f'<li><p>{e(q)}</p><p class="note"><a href="https://claude.ai/new?q={urllib.parse.quote(q)}" rel="nofollow noopener" target="_blank">Відкрити в Claude</a> · '
                 f'<a href="https://chatgpt.com/?q={urllib.parse.quote(q)}" rel="nofollow noopener" target="_blank">Відкрити в ChatGPT</a></p></li>' for q in AI_QS)
    faq = [('Що таке конектор WhatIfSpot?', 'Це MCP-сервер: стандартний спосіб, яким ШІ-асистенти беруть дані з сайтів. Через нього Claude чи ChatGPT отримують цифри прямо з бази WhatIfSpot і посилаються на наші сторінки.'),
           ('Це платно?', 'Ні. Конектор безкоштовний і без реєстрації. Деякі асистенти дозволяють додавати власні конектори лише на платних планах.'),
           ('Чи бачить WhatIfSpot мої питання?', 'Конектор отримує лише текст запиту до бази, наприклад «Динамо Київ Шахтар Донецьк». Ми нічого не зберігаємо і не просимо входу.')]
    p = [head('WhatIfSpot у Claude і ChatGPT: футбольна статистика для ШІ', 'Підключіть WhatIfSpot до Claude чи ChatGPT: асистент відповідатиме на питання про матчі, таблиці й рекорди цифрами з нашої бази. Безкоштовно, без реєстрації.', '/ai/', True),
         crumbs(('WhatIfSpot для ШІ', None)),
         f'''<section class="hero-league"><h1 class="h">WhatIfSpot у Claude і ChatGPT</h1><div class="sub">Підключіть нашу базу до свого ШІ-асистента. Він відповідатиме на питання про футбол цифрами з {num(len(DATA["matches"]) + sum(len(L["matches"]) for L in LG.values()))} реальних матчів і посилатиметься на сторінки WhatIfSpot.</div></section>
<section class="card post"><h2 class="h">Адреса конектора</h2><p><code id="mcp-url">{url}</code> <button type="button" class="btn sm" data-copy="#mcp-url">Копіювати</button></p>
<p class="note">Безкоштовно, без реєстрації і без ключів.</p></section>
<div class="two"><section class="card post"><h2 class="h">Як додати в Claude</h2>{steps(["Відкрийте Claude → «Налаштування» → «Конектори».", "Натисніть «Додати власний конектор» (Add custom connector).", "Назва: WhatIfSpot, адреса: та, що вище. Збережіть.", "У новому чаті увімкніть WhatIfSpot у меню інструментів і питайте."])}
<p class="note">Власні конектори доступні на платних планах Claude. Назви пунктів меню можуть трохи відрізнятися.</p></section>
<section class="card post"><h2 class="h">Як додати в ChatGPT</h2>{steps(["Відкрийте ChatGPT → «Налаштування» → «Застосунки» → «Додаткові» і увімкніть режим розробника.", "Натисніть «Створити» і додайте власний MCP-сервер.", "Назва: WhatIfSpot, адреса: та, що вище, без авторизації.", "У чаті оберіть WhatIfSpot в інструментах."])}
<p class="note">Власні MCP-сервери в ChatGPT доступні на платних планах. Назви пунктів меню можуть трохи відрізнятися.</p></section></div>
<section class="card post"><h2 class="h">Що вміє WhatIfSpot у чаті</h2><ul><li>Очні матчі будь-яких клубів і збірних, з фільтрами: вдома, на виїзді, роки, турнір.</li><li>Рекорди: найбільші перемоги й поразки, серії, зручні й незручні суперники.</li><li>Голи гравців УПЛ і матчі за збірну, бомбардири, чемпіони ліг.</li><li>Поточні таблиці УПЛ, Англії, Іспанії, Італії, Німеччини та Франції.</li><li>Розклад і останні результати ліг і клубів.</li></ul>
<p class="note">Асистент бере цифри з нашої бази і показує, на яких матчах вони тримаються. Ми не даємо прогнозів і порад щодо ставок.</p></section>
<section class="card post"><h2 class="h">Спробуйте запитати</h2><ul class="qs">{qs}</ul></section>''',
         qa_block(faq), foot()]
    return '\n'.join(p)

QUALITY = {}                            # path → (score, indexed): how «filled» every page is, for choosing the next index wave
QUALITY_MIN = 14                        # a closed page reaching this is a candidate for the next wave (we still open waves by hand)


def page_score(html_):
    """Fullness of a page: own text (words in paragraphs and list items), tables, charts, FAQ. Menu and footer excluded."""
    body = html_.split('</header>', 1)[-1].split('<footer', 1)[0]
    txt = ' '.join(re.findall(r'<(?:p|li)[^>]*>(.*?)</(?:p|li)>', body, re.S))
    words = len(re.sub(r'<[^>]+>', ' ', txt).split())
    return round(min(words / 40, 12) + 2 * min(body.count('<table'), 3) + 2 * min(body.count('<svg'), 2) + min(body.count('<details'), 3), 1)


def write(path, text):
    f = DIST / path.strip('/') / 'index.html' if not path.endswith(('.html', '.xml', '.txt', '.json', '.js')) else DIST / path.strip('/')
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    if f.name == 'index.html':
        QUALITY[path] = (page_score(text), 'noindex' not in text[:3000])


def main():
    global ARTICLES
    if DIST.exists():
        shutil.rmtree(DIST)
    (DIST / 'assets').mkdir(parents=True)
    (DIST / 'assets/style.css').write_text((ROOT / 'src/style.css').read_text() + FLAG_CSS)
    shutil.copy(ROOT / 'src/search.js', DIST / 'assets/search.js')
    shutil.copy(ROOT / 'src/ask.js', DIST / 'assets/ask.js')
    shutil.copy(ROOT / 'src/chat.js', DIST / 'assets/chat.js')
    shutil.copy(ROOT / 'src/favicon.svg', DIST / 'favicon.svg')
    if (ROOT / 'src/logos').exists():
        shutil.copytree(ROOT / 'src/logos', DIST / 'logos')
    if (ROOT / 'src/flags').exists():
        shutil.copytree(ROOT / 'src/flags', DIST / 'flags')
    if (ROOT / 'src/crests').exists():
        shutil.copytree(ROOT / 'src/crests', DIST / 'crests')
    H2H_PAIRS.update(h2h_pairs())
    MATCHES_ = match_list()
    MATCH_SET.update(MATCHES_)
    lg_match_list()
    ARTICLES = sorted(round_articles() + derby_article() + preview_articles() + news_articles() + form_table_articles() + this_day_articles() + lg_news_articles() + lg_preview_articles() + lg_form_articles() + lg_round_reviews() + all_facts() + lg_this_day_articles(),
                      key=lambda a: (a['date'], a['slug']), reverse=True)
    ai_texts(ARTICLES)
    stats = {t['id']: s for t in TEAMS if (s := team_stats(t['id']))}
    write('/assets/teams.json', search_index(stats))
    write('/assets/m.json', ask_index())
    write('/assets/askp.json', ask_extra())
    write('/assets/now.json', now_json())
    write('/assets/live.json', live_json())
    # current-season results of every league for the browser (src/search.js wisTables): tables, home/away and form are
    # recounted from it between deploys; UPL also gets upl.ua's official table (deductions, tie-breaks)
    tj = {'updated': datetime.now(ZoneInfo('Europe/Kyiv')).strftime('%Y-%m-%d %H:%M'), 'lg': {}}
    if CUR in TABLES:
        ums = live_ms('upl')
        ufx = [[f[0], f[1], f[2], f[3]] for f in FIXTURES[:60]]
        tj['lg']['upl'] = {'ms': ums, 'official': [r[:8] for r in TABLES[CUR][0]] if TABLES[CUR][1] else None, 'fx': ufx,
                           'nm': {x: name(x) for x in sorted({y for m in ums for y in m[1:3]} | {y for f in ufx for y in f[2:4]})}}
    for code in LG:
        fx_ = [f[:4] for f in LG[code]['fixtures'] if f[0] >= shift(TODAY, -3)][:150]
        ms_ = live_ms(code)
        tj['lg'][code] = {'ms': ms_, 'official': None, 'fx': fx_,
                          'nm': {x: lg_name(x) for x in sorted({y for m in ms_ for y in m[1:3]} | {y for f in fx_ for y in f[2:4]})}}
    (ROOT / 'data/tables.json').write_text(json.dumps(tj, ensure_ascii=False, separators=(',', ':')))
    # final scores of the last days for the browser (src/search.js wisRecent): the bot commits this file twice a day and
    # pages read it from raw.githubusercontent.com, so results show up between the weekly deploys at no cost
    lo = shift(TODAY, -12)
    rec = [m[:5] for m in DATA['matches'] if m[0] >= lo and m[3] is not None] + [m[:5] for L in LG.values() for m in L['matches'] if m[0] >= lo]
    (ROOT / 'data/recent.json').write_text(json.dumps({'updated': datetime.now(ZoneInfo('Europe/Kyiv')).strftime('%Y-%m-%d %H:%M'), 'm': sorted(rec)}, ensure_ascii=False, separators=(',', ':')))
    # newest stories for scripts/telegram_post.py
    write('/assets/feed.json', json.dumps([{'slug': a['slug'], 'title': a['title'], 'lead': a.get('lead', ''), 'date': a.get('date', '')}
                                           for a in sorted(ARTICLES, key=lambda a: a.get('date', ''), reverse=True)[:80]], ensure_ascii=False))
    urls = ['/', '/teams/', '/about/', '/ai/', '/spytai/', '/league/upl/', '/league/ussr/', '/blog/']
    for tid, S in stats.items():
        idx = tid in CURRENT or S['n'] >= 500
        write(f'/team/{tid}/', team_page(tid, S, idx))
        if idx:
            urls.append(f'/team/{tid}/')
    for lab in SEASONS:
        write(f'/league/upl/{slug_season(lab)}/', season_page(lab))
        urls.append(f'/league/upl/{slug_season(lab)}/')
    for a in ARTICLES:
        write(f'/blog/{a["slug"]}/', article_page(a))
        urls.append(f'/blog/{a["slug"]}/')
        LASTMOD[f'/blog/{a["slug"]}/'] = a['date']
    urls += [f'/blog/{s_[0]}/' for s_ in SECTIONS]
    write('/players/', players_index())
    write('/matchi/', matchday_page())
    urls.append('/players/')
    write('/players/molodi/', young_page())
    urls.append('/players/molodi/')
    bad = 0
    for k in PLAYERS:
        try:            # one odd record must never break the whole site
            u, idx_, html_ = player_page(k)
        except Exception as ex:
            bad += 1
            print(f'! player {k}: {ex!r}')
            continue
        write(u, html_)
        if idx_:
            urls.append(u)
    if bad:
        print(f'! {bad} player pages skipped')
    nm_ = 0
    for k, m in MATCHES_.items():
        try:
            u, idx_, html_ = match_page(k, m)
        except Exception as ex:          # one broken report must not stop the build
            print(f'! match {k}: {ex}')
            continue
        write(u, html_)
        nm_ += 1
        if idx_:
            urls.append(u)
    print(f'{nm_} match pages')
    if INTL:
        write('/zbirni/', nt_index_page())
        urls.append('/zbirni/')
        for t in NT_TEAMS:
            u, idx_, html_ = nt_team_page(t)
            write(u, html_)
            if idx_:
                urls.append(u)
        np_ = 0
        for a_, b_ in nt_pairs():
            u, idx_, html_ = nt_h2h_page(a_, b_)
            write(u, html_)
            np_ += 1
            if idx_:
                urls.append(u)
        nq_ = 0
        for q_ in NTP:
            if NTP[q_]['team'] not in NT_TEAMS:
                continue
            try:
                u, idx_, html_ = ntp_page(q_)
            except Exception as ex:      # odd Wikidata values must not stop the build
                print(f'! player {q_}: {ex!r}')
                continue
            write(u, html_)
            nq_ += 1
            if idx_:
                urls.append(u)
        print(f'{len(NT_TEAMS)} national teams, {np_} national head-to-heads, {nq_} national team players')
    if LG:
        (DIST / 'kits/s').mkdir(parents=True, exist_ok=True)
        for t_ in LG_TEAM:
            (DIST / f'kits/{t_}.svg').write_text(lg_kit_svg(t_))
            (DIST / f'kits/s/{t_}.svg').write_text(lg_kit_svg(t_, True))
        write('/liha/', leagues_index())
        urls.append('/liha/')
        if EU['seasons']:
            write('/yevrokubky/', eu_index_page())
            if EU_OPEN:
                urls.append('/yevrokubky/')
            for code in EU_META:
                for sk in eu_seasons(code):
                    u_, html_ = eu_season_page(code, sk)
                    write(u_, html_)
                    if EU_OPEN:
                        urls.append(u_)
        nl_ = 0
        for code in LG:
            write(lg_league_url(code), lg_league_page(code))
            urls.append(lg_league_url(code))
            for key in [k for k, v in LG_MATCH.items() if v[0] == code]:
                write(lg_match_url(*key), lg_match_page(key))
            for lab in lg_seasons(code):
                u, html_ = lg_season_page(code, lab)
                write(u, html_)
                urls.append(u)
            for t in LG[code]['cfg']['teams']:
                if lg_team_ms(t):
                    write(lg_url(t), lg_club_page(t))
                    urls.append(lg_url(t))
            ts = list(LG[code]['cfg']['teams'])
            for i, a in enumerate(ts):
                for b in ts[i + 1:]:
                    if lg_h2h_url(a, b):
                        u, idx_, html_ = lg_h2h_page(a, b)
                        write(u, html_)
                        nl_ += 1
                        if idx_:
                            urls.append(u)
        print(f'leagues: {", ".join(LG)}; {nl_} club head-to-heads')
    write('/h2h/', h2h_index())
    urls.append('/h2h/')
    for k, v in H2H_PAIRS.items():
        u, idx_, html_ = h2h_page(k, v)
        write(u, html_)
        if idx_:
            urls.append(u)
    write('/', home_page(stats))
    write('/teams/', teams_page(stats))
    write('/about/', about_page())
    write('/ai/', ai_page())
    write('/spytai/', chat_page())
    write('/league/upl/', league_page())
    write('/league/ussr/', ussr_page())
    write('/blog/', blog_page())
    for sec in SECTIONS:
        write(f'/blog/{sec[0]}/', blog_page(sec))
    write('/assets/articles.json', articles_json())
    # facts for scripts/ai_write.py (Gemini): the newest stories as plain text — the only material the model may use
    def _plain(h):
        h = re.sub(r'<(td|th)[^>]*>', ' | ', h)
        h = re.sub(r'</(tr|p|h2|h3|li|div)>', '\n', h)
        return re.sub(r'[ \t]+', ' ', re.sub(r'\n\s*\n+', '\n', html.unescape(re.sub(r'<[^>]+>', '', h)))).strip()
    ai_src = [{'slug': a['slug'], 'facts': f'Заголовок: {a.get("t0", a["title"])}\nДата: {day(a["date"])}\nЛід: {a.get("l0", a["lead"])}\n{_plain(a.get("b0", a["body"]))[:6000]}'}
              for a in sorted(ARTICLES, key=lambda x: x['date'], reverse=True) if a['date'] >= shift(TODAY, -21)][:60]
    write('/assets/ai_src.json', json.dumps(ai_src, ensure_ascii=False))
    # which commit this site was built from: the weekly deploy compares it with main and skips when nothing changed
    sha = os.environ.get('GITHUB_SHA') or os.environ.get('VERCEL_GIT_COMMIT_SHA') or ''
    if not sha:
        try: sha = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        except Exception: sha = ''
    write('/assets/version.txt', sha + '\n')
    # GA bootstrap as a file, not inline: the CSP allows only our own scripts
    write('/assets/ga.js', f"window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','{GA_ID}');\n")
    if (ROOT / 'src/covers').exists():
        shutil.copytree(ROOT / 'src/covers', DIST / 'covers')
    write('/404.html', head('Сторінку не знайдено | WhatIfSpot', '', '/404', False) +
          '<section class="hero"><h1 class="h">Такої сторінки немає</h1><p><a href="/">На головну</a> · <a href="/teams/">Усі команди</a></p></section>' + foot())
    # the sitemap lists only pages that are open to Google (no noindex): Google should not be sent to pages we keep closed
    def _open(u):
        f = DIST / u.strip('/') / 'index.html' if u != '/' else DIST / 'index.html'
        try:
            return 'name="robots" content="noindex' not in f.read_text(encoding='utf-8')[:4000]
        except OSError:
            return False
    urls = [u for u in dict.fromkeys(urls) if _open(u)]
    (DIST / 'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
                                      ''.join(f'<url><loc>{SITE}{u}</loc>' + (f'<lastmod>{LASTMOD[u]}</lastmod>' if u in LASTMOD else '') + '</url>\n' for u in urls) + '</urlset>\n')
    # AI-training crawlers and SEO-tool bots: blocked (on WhatIfStack they made ~75% of Vercel CDN requests). Search engines and the
    # AI assistants' search/answer bots (OAI-SearchBot, ChatGPT-User, PerplexityBot, Claude-SearchBot, Claude-User) stay allowed,
    # so assistants can still find and quote us.
    NOBOT = ['GPTBot', 'meta-externalagent', 'Meta-ExternalAgent', 'FacebookBot', 'ExaBot', 'CCBot', 'Bytespider', 'ClaudeBot', 'anthropic-ai',
             'Google-Extended', 'Applebot-Extended', 'Amazonbot', 'cohere-ai', 'Diffbot', 'ImagesiftBot', 'Omgilibot', 'PetalBot',
             'AhrefsBot', 'SemrushBot', 'MJ12bot', 'DotBot', 'DataForSeoBot', 'BLEXBot', 'SERankingBacklinksBot']
    (DIST / '9448179de0453e22e329fd9268220234.txt').write_text('9448179de0453e22e329fd9268220234')           # IndexNow key (Bing, Yandex, Seznam…): scripts/live_publish.py pings new stories
    (DIST / 'robots.txt').write_text(''.join(f'User-agent: {b}\n' for b in NOBOT) + 'Disallow: /\n\n'
                                     f'User-agent: *\nAllow: /\nDisallow: /api/\n\nSitemap: {SITE}/sitemap.xml\nSitemap: {SITE}/sitemap-new.xml\nSitemap: {SITE}/sitemap-news.xml\n')
    # llms.txt (llmstxt.org): a short map of the site for AI assistants and agents
    lg_lines = ''.join(f'- [{lgn(c)} ({LG_COUNTRY[c][0]})]({SITE}{lg_league_url(c)}): таблиця, розклад, результати, архів сезонів з {lgs(c, True)}\n' for c in LG)
    (DIST / 'llms.txt').write_text(f"""# WhatIfSpot

> Футбольна статистика українською, пораховано з реальних матчів: {num(len(DATA['matches']))} матчів українських клубів (з 1936), {num(sum(len(L['matches']) for L in LG.values()))} матчів п’яти топ-ліг Європи, {num(len(INTL))} матчів збірних (з 1992). Жодних вигаданих цифр; кожне число має список матчів, на яких воно тримається. Не прогнози і не поради щодо ставок.

Для ШІ-асистентів є MCP-конектор: {SITE}/mcp/ (інструменти search_stats, league_table, next_matches; без авторизації). Як підключити: {SITE}/ai/

## Україна
- [Прем’єр-ліга України]({SITE}/league/upl/): таблиця, сезони з 1992, чемпіони
- [Клуби УПЛ]({SITE}/teams/): сторінка кожного клубу з історією, суперниками, складом і розкладом
- [Протистояння]({SITE}/h2h/): історія зустрічей пар українських клубів
- [Гравці УПЛ]({SITE}/players/) і [молоді гравці]({SITE}/players/molodi/)
- [Чемпіонат СРСР]({SITE}/league/ussr/): матчі українських клубів з 1936

## Ліги Європи
{lg_lines}- [Усі ліги]({SITE}/liha/)

## Збірні
- [Збірні світу]({SITE}/zbirni/) і [збірна України]({SITE}/zbirni/ukraina/): матчі з 1992, суперники, бомбардири

## Новини й аналітика
- [Новини матчів]({SITE}/blog/novyny/), [аналітика]({SITE}/blog/analityka/), [факти й рекорди]({SITE}/blog/fakty/)
- [Спитай]({SITE}/spytai/): питання про футбол звичайними словами

## Про проєкт
- [Про нас, джерела даних і як ми рахуємо]({SITE}/about/)
""")   # new: stories after the deploy (api/post.mjs)
    # fullness report: which closed pages are filled enough for the next index wave (read it before opening a wave)
    secs = defaultdict(lambda: {'pages': 0, 'indexed': 0, 'ready': 0, 'scores': []})
    for pth, (sc, ix_) in QUALITY.items():
        k = '/' + (pth.strip('/').split('/')[0] if pth.strip('/') else '')
        x = secs[k]
        x['pages'] += 1
        x['indexed'] += ix_
        x['ready'] += (not ix_) and sc >= QUALITY_MIN
        x['scores'].append(sc)
    rep = {k: {'pages': v['pages'], 'indexed': v['indexed'], 'ready_closed': v['ready'], 'median': sorted(v['scores'])[len(v['scores']) // 2]} for k, v in sorted(secs.items())}
    best = sorted(((sc, pth) for pth, (sc, ix_) in QUALITY.items() if not ix_), reverse=True)[:80]
    write('/assets/quality.json', json.dumps({'min': QUALITY_MIN, 'sections': rep, 'best_closed': best}, ensure_ascii=False, indent=0))
    print('fullness:', ', '.join(f'{k} {v["indexed"]}/{v["pages"]} open, {v["ready_closed"]} ready' for k, v in rep.items()))
    print(f'{len(stats)} teams, {len(SEASONS)} UPL seasons, {len(ARTICLES)} articles, sitemap {len(urls)} URLs, '
          f'current season {CUR} ({len(CURRENT)} clubs), logos {len(LOGOS)}, site {SITE}, index {"ON" if OPEN else "OFF (preview)"}')


if __name__ == '__main__':
    main()
