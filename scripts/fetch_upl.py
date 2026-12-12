"""Ukrainian Premier League data from the official site upl.ua (free; pages are plain server-rendered HTML).

Usage:  python3 scripts/fetch_upl.py               daily: current season results, fixtures, table, missing logos
        python3 scripts/fetch_upl.py --backfill    every season upl.ua has (2015/16 →)
Stdlib only. Run daily by .github/workflows/fresh.yml.

upl.ua is the source of truth for every season it covers (FROM_SEASON →): build.py drops the archive's UPL rows
for those seasons, because the archive has a few wrong or doubled results there.

Writes data/fresh.json      {"from_season", "matches": [[date, home, away, gh, ga, "upl"]], "rounds": {"date|home|away": round}}
       data/fixtures.json   upcoming matches of the current season [[date, kickoff, home, away, round, "upl"]]
                            + postponed: [[round, original date or '', home, away]] — no new date yet
       data/standings.json  official tables {"2023/24": [[team, P, W, D, L, GF, GA, Pts], ...]}
       data/unmatched.json  club names upl.ua uses that UPL_NAMES / teams.json do not know yet (add them by hand)
       src/logos/<team>.png club crests (downloaded once)
       data/clubs.json      club facts from upl.ua club pages (founded, coach, stadium, president, site), weekly
       data/news.json       UPL news headlines (title, date, link) tagged by club
       data/reports.json    match reports: goals with minutes (penalties, own goals), cards, substitutions, line-ups
       data/players.json    squads of the current clubs + each player's UPL season (games, minutes, goals, cards, match log)
"""
import html
import json
import re
import sys
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = 'https://upl.ua'
URL = BASE + '/en/tournaments/championship?tab={tab}&id={id}'
# season start year → upl.ua season id (the season switcher on the calendar page). Add the new id every summer.
SEASONS = {2015: 20, 2016: 3, 2017: 22, 2018: 401, 2019: 406, 2020: 410, 2021: 414, 2022: 418,
           2023: 421, 2024: 424, 2025: 428, 2026: 432}
FROM_SEASON = min(SEASONS)
# names as upl.ua writes them → our team ids (data/teams.json)
UPL_NAMES = {
    'Dynamo': 'dynamo-kyiv', 'Shakhtar': 'shakhtar-donetsk', 'Zorya': 'zorya-luhansk', 'Zoria': 'zorya-luhansk',
    'Kolos': 'kolos-kovalivka', 'Kryvbas': 'kryvbas', 'Karpaty': 'karpaty-lviv', 'Veres': 'veres-rivne',
    'Chornomorets': 'chornomorets-odesa', 'Polissya': 'polissya-zhytomyr', 'Epicentr': 'epitsentr', 'Obolon': 'obolon-kyiv',
    'Bukovyna': 'bukovyna-chernivtsi', 'LNZ': 'lnz-cherkasy', 'Kudrivka': 'kudrivka', 'Livyi Bereh': 'livyi-bereh',
    'Metalist 1925': 'metalist-1925',
    'Kharkiv': 'metalist-1925',          # upl.ua club 1810 (founded 17.08.2016) = Metalist 1925, renamed «Kharkiv»
    'Olexandriya': 'oleksandriya', 'Ruh': 'rukh-lviv', 'Minaj': 'mynai', 'Vorskla': 'vorskla-poltava',
    'Dnipro-1': 'dnipro-1', 'Inhulets': 'inhulets', 'Poltava': 'poltava', 'Desna': 'desna-chernihiv', 'Lviv': 'fc-lviv',
    'Mariupol': 'mariupol', 'Arsenal-Kyiv': 'arsenal-kyiv', 'Olimpik': 'olimpik-donetsk', 'Stal': 'stal-kamianske',
    'Zirka': 'zirka-kropyvnytskyi', 'Dnipro': 'dnipro', 'Volyn': 'volyn-lutsk', 'Hoverla': 'hoverla-uzhhorod',
    'Metalurh': 'metalurh-zaporizhzhia', 'Metalist': 'metalist-kharkiv',
}
TOKEN = re.compile(r'class="(tour-title|tour-date|tour-match)"')
TEAM = re.compile(r'class="team (first|second)-team">(.*?)</div>\s*([^<]+?)\s*</div>', re.S)
RESULT = re.compile(r'class="resualt">\s*(?:<a[^>]*>)?\s*([^<]*?)\s*(?:</a>)?\s*</div>', re.S)
SCORE = re.compile(r'^(\d+) : (\d+)$')       # played; a kickoff time looks like «18:00», a postponed match like «-»
IMG = re.compile(r'<img src="([^"]+)"')


def parse_all(page, logos=None):
    """Yield every match on a calendar page: (round, YYYY-MM-DD or None, home, away, result text)."""
    body = page[page.find('list-tours'):]
    marks = list(TOKEN.finditer(body))
    day, rnd = None, None
    for i, m in enumerate(marks):
        chunk = body[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(body)]
        kind = m.group(1)
        if kind == 'tour-title':
            day = None
            r = re.search(r'(\d+)', chunk)
            rnd = int(r.group(1)) if r else None
        elif kind == 'tour-date':
            d = re.search(r'(\d\d)\.(\d\d)\.(\d{4})', chunk)
            day = f'{d.group(3)}-{d.group(2)}-{d.group(1)}' if d else None
        else:
            teams = {}
            for t in TEAM.finditer(chunk):
                nm = html.unescape(t.group(3)).strip()
                teams[t.group(1)] = nm
                im = IMG.search(t.group(2))
                if logos is not None and im and nm not in logos:
                    logos[nm] = html.unescape(im.group(1))
            r = RESULT.search(chunk)
            if 'first' in teams and 'second' in teams:
                yield rnd, day, teams['first'], teams['second'], (r.group(1).strip() if r else '')


def parse(page):
    """Yield (YYYY-MM-DD, home name, away name, gh, ga) for every played match on a calendar page."""
    for _, day, a, b, res in parse_all(page):
        s = SCORE.match(res)
        if day and s and day <= date.today().isoformat():
            yield day, a, b, int(s.group(1)), int(s.group(2))


def fixtures(page):
    """Yield (round, YYYY-MM-DD, kickoff HH:MM or '', home name, away name) for scheduled matches from today on."""
    today = date.today().isoformat()
    for rnd, day, a, b, res in parse_all(page):
        if day and day >= today and not SCORE.match(res):
            t = re.match(r'^(\d\d?:\d\d)$', res)
            yield rnd, day, t.group(1) if t else '', a, b


def postponed(page):
    """Yield (round, original date or None, home name, away name) for unplayed matches whose day has passed or has no date: postponed games."""
    today = date.today().isoformat()
    for rnd, day, a, b, res in parse_all(page):
        if (day is None or day < today) and not SCORE.match(res):
            yield rnd, day, a, b


def table(page):
    """Yield (upl name, P, W, D, L, GF, GA, Pts) for every row of the official table."""
    body = page[page.find('<tbody'): page.find('</tbody>')]
    for row in re.findall(r'<tr[^>]*>(.*?)</tr>', body, re.S):
        name = re.search(r'<a [^>]*>(.*?)</a>', row, re.S)
        nums = [int(x) for x in re.findall(r'<td>\s*(-?\d+)\s*</td>', row)]
        if not name or len(nums) < 9:
            continue
        nm = html.unescape(re.sub(r'<[^>]+>', '', name.group(1))).strip()
        inner = re.search(r'«(.+?)»', nm)
        cid = re.search(r'/clubs/view/(\d+)', row)
        _pos, P, W, D, L, GF, GA, _gd, Pts = nums[:9]
        yield (inner.group(1) if inner else nm), int(cid.group(1)) if cid else None, P, W, D, L, GF, GA, Pts


def fetch(url, binary=False):
    req = urllib.request.Request(url, headers={'User-Agent': 'WhatIfSpot data bot (+https://github.com/AlekDu11/whatifsport)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    return data if binary else data.decode('utf-8', 'replace')


CLUB_FIELDS = {'founded': 'Дата заснування', 'president': 'Президент', 'coach': 'Тренер', 'site': 'Сайт', 'stadium': 'Стадіон'}


def clubs_update(club_ids):
    """Club card facts (founded, coach, stadium…) from upl.ua club pages, refreshed weekly."""
    p = ROOT / 'data/clubs.json'
    clubs = json.loads(p.read_text()) if p.exists() else {}
    today = date.today()
    for t, cid in club_ids.items():
        old = clubs.get(t, {})
        if old.get('checked') and (today - date.fromisoformat(old['checked'])).days < 7:
            continue
        try:
            page = fetch(f'{BASE}/ua/clubs/view/{cid}')
            box = re.search(r'class="team-info"([\s\S]*?)class="part-form"', page)
            txt = re.sub(r'<[^>]+>', '\n', box.group(1) if box else '')
        except Exception as ex:
            print(f'! club {t}: {ex}')
            continue
        info = {'upl_id': cid, 'checked': today.isoformat()}
        for k, lab in CLUB_FIELDS.items():
            m = re.search(lab + r':\s*\n?\s*([^\n]+)', txt)
            if m and m.group(1).strip():
                info[k] = html.unescape(m.group(1)).strip()   # quotes are normalised by build.py
        if 'founded' in info:
            dd, mm, yy = (info['founded'].split('.') + ['', '', ''])[:3]
            info['founded'] = f'{yy}-{mm}-{dd}' if yy else info['founded']
        clubs[t] = info
    p.write_text(json.dumps(clubs, ensure_ascii=False, indent=1))


# how Ukrainian news headlines on upl.ua name the clubs: «…» in any grammatical case → match the stem
NEWS_STEMS = {'Динамо': 'dynamo-kyiv', 'Шахтар': 'shakhtar-donetsk', 'Зор': 'zorya-luhansk', 'Колос': 'kolos-kovalivka',
              'Кривбас': 'kryvbas', 'Карпат': 'karpaty-lviv', 'Верес': 'veres-rivne', 'Чорномор': 'chornomorets-odesa',
              'Поліс': 'polissya-zhytomyr', 'Епіцентр': 'epitsentr', 'Оболон': 'obolon-kyiv', 'Буковин': 'bukovyna-chernivtsi',
              'Кудрівк': 'kudrivka', 'Лів': 'livyi-bereh', 'Харк': 'metalist-1925', 'Металіст 1925': 'metalist-1925',
              'Олександрі': 'oleksandriya', 'Рух': 'rukh-lviv', 'Мина': 'mynai', 'Ворскл': 'vorskla-poltava',
              'Інгул': 'inhulets', 'Полтав': 'poltava'}


def news_clubs(title):
    tags = {t for stem, t in NEWS_STEMS.items() for q in re.findall(r'«([^»]+)»', title) if q.startswith(stem)}
    if re.search(r'\bЛНЗ\b', title):
        tags.add('lnz-cherkasy')
    return sorted(tags)


def news_update(pages=5):
    """Latest UPL news headlines (title, date, link — no article text) tagged with the clubs they mention."""
    p = ROOT / 'data/news.json'
    items = {n['url']: n for n in (json.loads(p.read_text()) if p.exists() else [])}
    for page in range(1, pages + 1):
        try:
            h = fetch(f'{BASE}/ua/news/index?page={page}')
        except Exception as ex:
            print(f'! news page {page}: {ex}')
            break
        for block in h.split('class="item-news"')[1:]:
            a = re.search(r'<div class="news-title"><a href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
            d = re.search(r'<div class="date">(\d\d)\.(\d\d)\.(\d{4})', block)
            if not a or not d:
                continue
            title = html.unescape(re.sub(r'<[^>]+>', '', a.group(2))).strip()
            tags = news_clubs(title)
            items[BASE + a.group(1)] = {'url': BASE + a.group(1), 'title': title, 'date': f'{d.group(3)}-{d.group(2)}-{d.group(1)}', 'clubs': tags}
    keep = sorted(items.values(), key=lambda n: (n['date'], n['url']), reverse=True)[:400]
    p.write_text(json.dumps(keep, ensure_ascii=False, indent=0))
    print(f'news: {len(keep)} headlines')


# ---------- players: squads of the current clubs + every player's season ----------
def ua_tid(name):
    """Club id from a short Ukrainian name on upl.ua/ua pages («Динамо», «Лівий Берег», «Харків»)."""
    nm = name.strip()
    best = None
    for stem, t in NEWS_STEMS.items():
        if nm.startswith(stem) and (best is None or len(stem) > len(best[0])):
            best = (stem, t)
    if nm.startswith('ЛНЗ'):
        return 'lnz-cherkasy'
    return best[1] if best else None


def _txt(x):
    return html.unescape(re.sub(r'<[^>]+>', ' ', x)).replace('\xa0', ' ').strip()


def squad(page):
    """Yield dicts for every player in a club's list view."""
    for blk in page.split('class="list-page-item item-list"')[1:]:
        pid = re.search(r'/people/view/(\d+)', blk)
        if not pid:
            continue
        f = lambda cls: _txt((re.search(rf'<div class="{cls}">([\s\S]*?)</div>', blk) or [None, ''])[1])
        name = re.sub(r'\s+', ' ', _txt(re.search(r'<a href="/ua/people/view/\d+">([\s\S]*?)</a>', blk).group(1)))
        yield {'id': int(pid.group(1)), 'name': name, 'num': f('pnum'), 'pos': f('amplua'), 'born': f('birthday'),
               'nat': f('country').replace('`', '’'), 'list': f('list'), 'loan': f('loan'), 'gone': f('not_auth')}


def player_page(page):
    """Personal data and this season's UPL games from a player's page."""
    out = {}
    m = re.search(r'Вага:</div>\s*<div class="value">([^<]+)', page)
    out['w'] = m.group(1).strip() if m else ''
    m = re.search(r'Зріст:</div>\s*<div class="value">([^<]+)', page)
    out['h'] = m.group(1).strip() if m else ''
    foot = re.search(r'Ігор:\s*(\d+)\s*\((\d+)\)[\s\S]*?Хвилин:\s*(\d+)[\s\S]*?М\'ячів:\s*(\d+)[\s\S]*?Жовтих:\s*(\d+)[\s\S]*?Червоних:\s*(\d+)', page)
    if foot:
        out['apps'], out['sq'], out['min'], out['g'], out['y'], out['r'] = map(int, foot.groups())
    games = []
    body = page[page.find('<tbody', page.find('Матч, дата')):]
    body = body[:body.find('</tbody>')]
    for row in re.findall(r'<tr data-key="\d+">([\s\S]*?)</tr>', body):
        d = re.search(r'tour-date">(\d\d)\.(\d\d)\.(\d{4})', row)
        t1 = re.search(r'first-team">[\s\S]*?</div>\s*([^<]+)</div>', row)
        t2 = re.search(r'second-team">[\s\S]*?</div>\s*([^<]+)</div>', row)
        sc = re.search(r'resualt">[\s\S]*?(\d+)\s*:\s*(\d+)', row)
        tds = re.findall(r'<td>([\s\S]*?)</td>', row)
        if not (d and t1 and t2 and sc and len(tds) >= 5):
            continue
        mins = re.sub(r'\D', '', _txt(tds[1])) or '0'
        goals = len(re.findall(r'<li>', tds[2]))
        ycard = len(re.findall(r'<li>', tds[3]))
        rcard = len(re.findall(r'<li>', tds[4]))
        games.append([f'{d.group(3)}-{d.group(2)}-{d.group(1)}', ua_tid(_txt(t1.group(1))) or _txt(t1.group(1)),
                      ua_tid(_txt(t2.group(1))) or _txt(t2.group(1)), int(sc.group(1)), int(sc.group(2)), int(mins), goals, ycard, rcard])
    out['games'] = sorted(games)
    return out


def players_update(club_ids, season_label, year=None):
    """data/players.json — every player registered by a current club: who he is and his UPL season.
    Players who play are refreshed every day, the rest once a week (to be gentle with upl.ua)."""
    import time
    p = ROOT / 'data/players.json'
    old = json.loads(p.read_text()) if p.exists() else {}
    if old.get('season') != season_label or old.get('v') != 2:   # v2: stats are asked for this season's UPL explicitly
        old = {'season': season_label, 'v': 2, 'players': {}}
    pl = old['players']
    today = date.today()
    seen, todo = set(), []
    for t, cid in club_ids.items():
        try:
            page = fetch(f'{BASE}/ua/clubs/view/{cid}?viewType=list')
        except Exception as ex:
            print(f'! squad {t}: {ex}')
            continue
        for row in squad(page):
            k = str(row['id'])
            seen.add(k)
            cur = pl.get(k, {})
            cur.update(row)
            cur['club'] = t
            pl[k] = cur
            fresh = cur.get('checked') and (today - date.fromisoformat(cur['checked'])).days < (1 if cur.get('apps') else 7)
            if not fresh:
                todo.append(k)

    def one(k):
        try:
            # without these parameters upl.ua shows the player's latest season with games — possibly last season or the cup
            q = f'?season={year - 1990}&tournament={SEASONS[year]}' if year in SEASONS else ''
            data = player_page(fetch(f'{BASE}/ua/people/view/{k}{q}'))
            time.sleep(0.2)
            return k, data
        except Exception as ex:
            print(f'! player {k}: {ex}')
            return k, None
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as ex:      # 4 at a time: fast enough, still gentle with upl.ua
        for k, data in ex.map(one, todo):
            if data is not None:
                pl[k].update(data)
                pl[k]['checked'] = today.isoformat()
    for k in list(pl):        # players no longer registered by any current club keep their data but lose the club
        if k not in seen:
            pl[k]['club_left'] = pl[k].pop('club', pl[k].get('club_left'))
    p.write_text(json.dumps(old, ensure_ascii=False, separators=(',', ':')))
    print(f'players: {len(seen)} registered, {sum(1 for v in pl.values() if v.get("apps"))} have played')


# ---------- match reports: goals, cards, substitutions, line-ups (/ua/report/view/<id>) ----------
# Event classes on upl.ua: type-score-1 goal, -2 own goal (listed on the side of the player who put it in his own net),
# -3 penalty goal, -4 missed penalty; type-card-0 yellow, -1 second yellow, -2 red; type-change substitution (off<br>on).
EV_KIND = {'score-1': 'g', 'score-2': 'og', 'score-3': 'pen', 'score-4': 'pm', 'card-0': 'y', 'card-1': 'yr', 'card-2': 'r', 'change': 's'}
REPORTS_V = 1
REPORTS_PER_RUN = 600          # older seasons are filled in over a few daily runs, gently


def report_page(page):
    """{'s': [gh, ga], 'xi': {'H': [ids], 'A': [ids]}, 'bench': {...}, 'ev': [[minute, side, kind, id or name, (id on)]], 'names': {id: name}}"""
    names, side_of, xi, bench = {}, {}, {'H': [], 'A': []}, {'H': [], 'A': []}
    # the two line-up blocks come in page order: home first, then away
    blocks = page.split('class="list-title"')
    side_i = -1
    for blk in blocks[1:]:
        title = _txt(blk[:blk.find('</div>')].lstrip('>'))
        if title.startswith('Стартовий'):
            side_i += 1
        sd = 'HA'[min(max(side_i, 0), 1)]
        for pid, nm in re.findall(r'/people/view/(\d+)">[\s\S]*?class="player-name">([^<]+)</div>', blk):
            nm = re.sub(r'\s+', ' ', html.unescape(nm)).replace(' (К)', '').strip()
            names[pid] = nm
            side_of[(sd, nm)] = pid
            if title.startswith('Стартовий'):
                xi[sd].append(int(pid))
            elif title.startswith('Запасні'):
                bench[sd].append(int(pid))
    sc = re.search(r'class="center-part">[\s\S]*?class="resualt">\s*(\d+)\s*:\s*(\d+)', page)
    ev = []
    info = page[page.find('class="match-info"'):]
    for kind, chunk in re.findall(r'class="event type-([a-z]+-?\d?)">([\s\S]*?)(?=class="event type-|class="list-title"|$)', info):
        if kind not in EV_KIND:
            continue
        pt = chunk.find('class="point"')
        left = chunk[:pt]
        sd = 'H' if 'class="players"' in left else 'A'
        pl = re.search(r'class="players">([\s\S]*?)</div>', chunk)
        mn = re.search(r'class="point">\s*([^<]*?)\s*</div>', chunk)
        if not (pl and mn):
            continue
        who = [re.sub(r'\s+', ' ', html.unescape(x)).strip() for x in re.split(r'<br\s*/?>', pl.group(1)) if x.strip()]
        ids = [int(side_of[(sd, w)]) if (sd, w) in side_of else w for w in who]
        ev.append([mn.group(1).replace("'", ''), sd, EV_KIND[kind]] + ids[:2])
    return {'s': [int(sc.group(1)), int(sc.group(2))] if sc else None, 'xi': xi, 'bench': bench, 'ev': ev, 'names': names}


def reports_update(found):
    """data/reports.json — one entry per played UPL match since 2015/16, keyed by upl.ua report id.
    found: {report id: [date, home, away]} from the calendars read in this run.
    New matches and those from the last three days are (re)read; older seasons fill in REPORTS_PER_RUN at a time."""
    import time
    p = ROOT / 'data/reports.json'
    old = json.loads(p.read_text()) if p.exists() else {}
    if old.get('v') != REPORTS_V:
        old = {'v': REPORTS_V, 'matches': {}, 'people': {}, 'todo': {}}
    ms, people, todo = old['matches'], old['people'], old.setdefault('todo', {})
    todo.update({k: v for k, v in found.items() if k not in ms})
    recent = (date.today().toordinal() - 3)
    redo = [k for k, v in found.items() if k in ms and date.fromisoformat(v[0]).toordinal() >= recent]
    # newest first, so the current season is always complete before history is filled in
    queue = redo + sorted(todo, key=lambda k: todo[k][0], reverse=True)[:REPORTS_PER_RUN]

    def one(k):
        try:
            data = report_page(fetch(f'{BASE}/ua/report/view/{k}'))
            time.sleep(0.2)
            return k, data
        except Exception as ex:
            print(f'! report {k}: {ex}')
            return k, None
    from concurrent.futures import ThreadPoolExecutor
    got = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        for k, data in ex.map(one, queue):
            if not data or not data['s']:
                continue
            meta = found.get(k) or todo.get(k)
            people.update(data.pop('names'))
            ms[k] = {'d': meta[0], 'h': meta[1], 'a': meta[2], **data}
            todo.pop(k, None)
            got += 1
    p.write_text(json.dumps(old, ensure_ascii=False, separators=(',', ':')))
    print(f'reports: {got} read, {len(ms)} stored, {len(todo)} still to read')


def report_ids(years, known_tid):
    """{report id: [date, home, away]} for every played match in the given seasons' calendars."""
    out = {}
    for y in years:
        try:
            page = fetch(URL.format(tab='calendar', id=SEASONS[y]))
        except Exception as ex:
            print(f'! calendar {y}: {ex}')
            continue
        out.update(_rids(page, known_tid))
    return out


def _rids(page, known_tid):
    out = {}
    body = page[page.find('list-tours'):]
    marks = list(TOKEN.finditer(body))
    day = None
    for i, m in enumerate(marks):
        chunk = body[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(body)]
        if m.group(1) == 'tour-date':
            d = re.search(r'(\d\d)\.(\d\d)\.(\d{4})', chunk)
            day = f'{d.group(3)}-{d.group(2)}-{d.group(1)}' if d else None
        elif m.group(1) == 'tour-match':
            rid = re.search(r'/report/view/(\d+)', chunk)
            r = RESULT.search(chunk)
            teams = {t.group(1): html.unescape(t.group(3)).strip() for t in TEAM.finditer(chunk)}
            if rid and day and r and SCORE.match(r.group(1).strip()) and len(teams) == 2:
                h, a = known_tid(teams['first']), known_tid(teams['second'])
                if h and a:
                    out[rid.group(1)] = [day, h, a]
    return out


def label(y):
    return f'{y}/{str(y + 1)[2:]}'


def main(backfill):
    known = {t['id'] for t in json.loads((ROOT / 'data/teams.json').read_text())}
    fp, sp = ROOT / 'data/fresh.json', ROOT / 'data/standings.json'
    fresh = json.loads(fp.read_text()) if fp.exists() else {}
    rows = {(m[0], m[1], m[2]): m for m in fresh.get('matches', [])}
    rounds = fresh.get('rounds', {})
    standings = json.loads(sp.read_text()) if sp.exists() else {}
    today = date.today()
    cur = today.year if today.month >= 7 else today.year - 1
    years = sorted(SEASONS, reverse=True) if backfill else [y for y in SEASONS if y == cur]
    unmatched, logos, upcoming, added, club_ids, moved = {}, {}, [], 0, {}, []

    found = {}
    known_tid = lambda nm: UPL_NAMES.get(nm) if UPL_NAMES.get(nm) in known else None

    def tid(nm, where):
        t = UPL_NAMES.get(nm)
        if t not in known:
            unmatched[nm] = where
            return None
        return t

    for y in years:
        page = fetch(URL.format(tab='calendar', id=SEASONS[y]))
        n = 0
        found.update(_rids(page, known_tid))
        for rnd, d, a, b, res in parse_all(page, logos):
            s = SCORE.match(res)
            if not (d and s and d <= today.isoformat()):
                continue
            h, w = tid(a, label(y)), tid(b, label(y))
            if not (h and w):
                continue
            key = (d, h, w)
            new = [d, h, w, int(s.group(1)), int(s.group(2)), 'upl']
            if rows.get(key) != new:
                added += 1
            rows[key] = new
            if rnd:
                rounds['|'.join(key)] = rnd
            n += 1
        if y == cur:
            for rnd, d, t, a, b in fixtures(page):
                h, w = tid(a, 'fixtures'), tid(b, 'fixtures')
                if h and w:
                    upcoming.append([d, t, h, w, rnd, 'upl'])
            for rnd, d, a, b in postponed(page):
                h, w = tid(a, 'postponed'), tid(b, 'postponed')
                if h and w:
                    moved.append([rnd, d or '', h, w])
        tbl = []
        for nm, cid, *nums in table(fetch(URL.format(tab='table', id=SEASONS[y]))):
            t = tid(nm, 'table ' + label(y))
            if t:
                tbl.append([t] + nums)
                if y == cur and cid:
                    club_ids[t] = cid
        if tbl:
            standings[label(y)] = tbl
        print(f'season {label(y)}: {n} played matches, table {len(tbl)} rows')

    stamp = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    fp.write_text(json.dumps({'source': 'upl.ua official calendar', 'updated': stamp, 'from_season': FROM_SEASON,
                              'matches': sorted(rows.values()), 'rounds': rounds, 'foreign': fresh.get('foreign', {})},
                             ensure_ascii=False, separators=(',', ':')))
    sp.write_text(json.dumps(standings, ensure_ascii=False, separators=(',', ':')))
    if cur in years:
        (ROOT / 'data/fixtures.json').write_text(json.dumps(
            {'source': 'upl.ua official calendar', 'updated': stamp, 'matches': sorted(upcoming), 'postponed': sorted(moved)},
            ensure_ascii=False, separators=(',', ':')))
    (ROOT / 'data/unmatched.json').write_text(json.dumps(unmatched, ensure_ascii=False, indent=1))
    # club crests: the calendar shows a 40 px thumbnail (/glide/uploads/…); the original file lives at /uploads/…
    ld = ROOT / 'src/logos'
    ld.mkdir(parents=True, exist_ok=True)
    got = 0
    for nm, src in logos.items():
        t = UPL_NAMES.get(nm)
        if not t or (ld / f'{t}.png').exists():
            continue
        path = src.split('?')[0].replace('/glide/', '/')
        try:
            (ld / f'{t}.png').write_bytes(fetch(BASE + path if path.startswith('/') else path, binary=True))
            got += 1
        except Exception as ex:          # a missing crest must never stop the data update
            print(f'! logo {nm}: {ex}')
    clubs_update(club_ids)
    news_update()
    if club_ids:
        players_update(club_ids, label(cur), cur)
    rp = ROOT / 'data/reports.json'
    rj = json.loads(rp.read_text()) if rp.exists() else {}
    if rj.get('v') != REPORTS_V or not rj.get('listed'):
        # first run: list the report pages of every older season once; reports_update keeps them in «todo»
        found.update(report_ids([y for y in SEASONS if y not in years], known_tid))
    try:
        reports_update(found)
        rj = json.loads(rp.read_text())
        rj['listed'] = True
        rp.write_text(json.dumps(rj, ensure_ascii=False, separators=(',', ':')))
    except Exception as ex:               # reports must never stop the data update
        print(f'! reports: {ex}')
    print(f'+{added} new/changed results, {len(rows)} upl.ua matches, {len(upcoming)} fixtures, {got} new logos, '
          f'unknown clubs: {sorted(unmatched) or "none"}')


if __name__ == '__main__':
    main('--backfill' in sys.argv)
