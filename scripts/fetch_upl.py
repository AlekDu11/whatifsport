"""Add Ukrainian Premier League matches played after the archive, from the official calendar on upl.ua (free).

Usage:  python3 scripts/fetch_upl.py                 (daily: the current season)
        python3 scripts/fetch_upl.py --backfill      (every season since the archive ends)
Stdlib only. One page per season. Run daily by .github/workflows/fresh.yml.

Writes data/fresh.json      {"matches": [[date, home, away, gh, ga, "upl"], ...], "updated": "...", "source": ...}
       data/unmatched.json  club names upl.ua uses that UPL_NAMES / teams.json do not know yet (add them by hand)
"""
import html
import json
import re
import sys
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
URL = 'https://upl.ua/en/tournaments/championship?tab=calendar&id={}'
# upl.ua season ids (the season switcher on the calendar page); add the next season's id each summer
SEASONS = {2025: 428, 2026: 432}
# names as upl.ua writes them → our team ids (data/teams.json)
UPL_NAMES = {
    'Dynamo': 'dynamo-kyiv', 'Shakhtar': 'shakhtar-donetsk', 'Zorya': 'zorya-luhansk', 'Kolos': 'kolos-kovalivka',
    'Kryvbas': 'kryvbas', 'Karpaty': 'karpaty-lviv', 'Veres': 'veres-rivne', 'Chornomorets': 'chornomorets-odesa',
    'Polissya': 'polissya-zhytomyr', 'Epicentr': 'epitsentr', 'Obolon': 'obolon-kyiv', 'Bukovyna': 'bukovyna-chernivtsi',
    'LNZ': 'lnz-cherkasy', 'Kudrivka': 'kudrivka', 'Livyi Bereh': 'livyi-bereh', 'Metalist 1925': 'metalist-1925',
    'Kharkiv': 'metalist-1925',          # upl.ua club 1810 (founded 17.08.2016) = Metalist 1925, renamed «Kharkiv»
    'Olexandriya': 'oleksandriya', 'Ruh': 'rukh-lviv', 'Minaj': 'mynai', 'Vorskla': 'vorskla-poltava',
    'Dnipro-1': 'dnipro-1', 'Inhulets': 'inhulets', 'Poltava': 'poltava',
}
TOKEN = re.compile(r'class="(tour-title|tour-date|tour-match)"')
TEAM = re.compile(r'class="team (first|second)-team">.*?</div>\s*([^<]+?)\s*</div>', re.S)
RESULT = re.compile(r'class="resualt">\s*(?:<a[^>]*>)?\s*([^<]*?)\s*(?:</a>)?\s*</div>', re.S)
SCORE = re.compile(r'^(\d+) : (\d+)$')       # played; a kickoff time looks like «18:00», a postponed match like «-»


def parse(page):
    """Yield (YYYY-MM-DD, home name, away name, gh, ga) for every played match on a calendar page."""
    body = page[page.find('list-tours'):]
    marks = list(TOKEN.finditer(body))
    day = None
    for i, m in enumerate(marks):
        chunk = body[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(body)]
        kind = m.group(1)
        if kind == 'tour-title':
            day = None
        elif kind == 'tour-date':
            d = re.search(r'(\d\d)\.(\d\d)\.(\d{4})', chunk)
            day = f'{d.group(3)}-{d.group(2)}-{d.group(1)}' if d else None
        else:
            teams = {t.group(1): html.unescape(t.group(2)).strip() for t in TEAM.finditer(chunk)}
            r = RESULT.search(chunk)
            s = SCORE.match(r.group(1).strip()) if r else None
            if day and s and 'first' in teams and 'second' in teams and day <= date.today().isoformat():
                yield day, teams['first'], teams['second'], int(s.group(1)), int(s.group(2))


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'WhatIfSpot data bot (+https://github.com/AlekDu11/whatifsport)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode('utf-8', 'replace')


def main(backfill):
    known = {t['id'] for t in json.loads((ROOT / 'data/teams.json').read_text())}
    since = json.loads((ROOT / 'data/matches.json').read_text())['last_match']
    fp = ROOT / 'data/fresh.json'
    fresh = json.loads(fp.read_text()) if fp.exists() else {}
    rows = {(m[0], m[1], m[2]): m for m in fresh.get('matches', [])}
    today = date.today()
    cur = today.year if today.month >= 7 else today.year - 1
    years = [y for y in SEASONS if backfill or y == cur]
    unmatched, added = {}, 0
    for y in years:
        n = 0
        for d, a, b, gh, ga in parse(fetch(URL.format(SEASONS[y]))):
            if d <= since:
                continue
            h, w = UPL_NAMES.get(a), UPL_NAMES.get(b)
            for nm, tid in ((a, h), (b, w)):
                if not tid or tid not in known:
                    unmatched[nm] = f'season {y}/{str(y + 1)[2:]}'
            if not (h in known and w in known):
                continue
            key = (d, h, w)
            if key not in rows or rows[key][3:5] != [gh, ga]:
                added += 1
            rows[key] = [d, h, w, gh, ga, 'upl']
            n += 1
        print(f'season {y}/{str(y + 1)[2:]}: {n} played matches after {since}')
    out = {'source': 'upl.ua official calendar', 'updated': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
           'matches': sorted(rows.values()), 'foreign': fresh.get('foreign', {})}
    fp.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')))
    (ROOT / 'data/unmatched.json').write_text(json.dumps(unmatched, ensure_ascii=False, indent=1))
    print(f'+{added} new/changed, {len(out["matches"])} fresh matches in total, unknown clubs: {sorted(unmatched) or "none"}')
    if unmatched and not out['matches']:
        sys.exit(1)


if __name__ == '__main__':
    main('--backfill' in sys.argv)
