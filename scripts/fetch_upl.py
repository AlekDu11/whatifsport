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

    def tid(nm, where):
        t = UPL_NAMES.get(nm)
        if t not in known:
            unmatched[nm] = where
            return None
        return t

    for y in years:
        page = fetch(URL.format(tab='calendar', id=SEASONS[y]))
        n = 0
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
    print(f'+{added} new/changed results, {len(rows)} upl.ua matches, {len(upcoming)} fixtures, {got} new logos, '
          f'unknown clubs: {sorted(unmatched) or "none"}')


if __name__ == '__main__':
    main('--backfill' in sys.argv)
