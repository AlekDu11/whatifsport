"""Fresh seasons of foreign leagues: openfootball (public domain, github.com/openfootball) for results + fixtures,
football-data.co.uk (free CSVs) for the latest results openfootball has not got yet.

Usage: python3 scripts/fetch_openfootball.py        (run daily by .github/workflows/fresh.yml)
Writes data/leagues/<code>_fresh.json {"source", "updated", "matches": [[date, home, away, gh, ga, round]],
                                       "fixtures": [[date, time (local), home, away, round]]}
Seasons from 2025/26 to the current one (the archive in data/leagues/<code>.json covers everything before).
Two text formats are in use: «Home  4-2 (1-0)  Away» (2025/26) and «Home v Away 3-0 (2-0)» (2026/27).
"""
import json
import re
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEAGUES = {'eng': ('england', '1-premierleague.txt', 'E0')}
# football-data.co.uk CSVs (free; results within a day or two) fill in what openfootball's volunteers haven't typed yet
FD_CSV = 'https://www.football-data.co.uk/mmz4281/{yy}/{div}.csv'
FD_FIX = 'https://www.football-data.co.uk/fixtures.csv'      # this week's fixtures with real dates and times (UK time)
FIRST = 2025
MON = {m: i for i, m in enumerate(['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'], 1)}
DAY = re.compile(r'^\s*(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+([A-Z][a-z]{2})\s+(\d{1,2})(?:\s+(\d{4}))?\s*$')
RND = re.compile(r'^\s*▪\s*(?:Matchday|Regular Season\s*-)\s*(\d+)')
FMT_V = re.compile(r'^\s+(?:(\d{1,2}[:.]\d\d)\s+)?(.+?)\s+v\s+(.+?)(?:\s+(\d+)-(\d+)(?:\s+\([^)]*\))?(?:\s+\S.*)?)?\s*$')
FMT_S = re.compile(r'^\s+(?:(\d{1,2}[:.]\d\d)\s+)?(.+?)\s+(\d+)-(\d+)(?:\s+\([^)]*\))?\s+(.+?)\s*$')


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'WhatIfSpot data bot (+https://github.com/AlekDu11/whatifsport)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode('utf-8')


def parse(text, y0):
    played, fixtures = [], []
    day = tm = None
    rnd = None
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith(('#', '=', '(')) or "'" in line and '(' in line and ' v ' not in line:
            continue
        m = RND.match(line)
        if m:
            rnd = int(m.group(1))
            continue
        m = DAY.match(line)
        if m:
            mon, d = MON[m.group(1)], int(m.group(2))
            y = int(m.group(3)) if m.group(3) else (y0 if mon >= 7 else y0 + 1)
            day = date(y, mon, d).isoformat()
            continue
        if not day:
            continue
        m = FMT_V.match(line)
        if m:
            t, h, a, gh, ga = m.groups()
            tm = (t or tm or '').replace('.', ':')
            if gh is not None:
                played.append([day, h.strip(), a.strip(), int(gh), int(ga), rnd])
            else:
                fixtures.append([day, tm, h.strip(), a.strip(), rnd])
            continue
        m = FMT_S.match(line)
        if m:
            t, h, gh, ga, a = m.groups()
            tm = (t or tm or '').replace('.', ':')
            played.append([day, h.strip(), a.strip(), int(gh), int(ga), rnd])
    return played, fixtures


def main():
    today = date.today()
    cur = today.year if today.month >= 7 else today.year - 1
    for code, (repo, fname, div) in LEAGUES.items():
        cfg = json.loads((ROOT / f'data/leagues/{code}_teams.json').read_text())
        alias = {a: tid for tid, t in cfg['teams'].items() for a in t['aliases']}
        played, fixtures, miss = [], [], set()
        for y in range(FIRST, cur + 1):
            season = f'{y}-{str(y + 1)[2:]}'
            try:
                text = get(f'https://raw.githubusercontent.com/openfootball/{repo}/master/{season}/{fname}')
            except Exception as ex:
                print(f'! {code} {season}: {ex}')
                continue
            p, f = parse(text, y)
            for row in p:
                h, a = alias.get(row[1]), alias.get(row[2])
                if h and a:
                    played.append([row[0], h, a] + row[3:])
                else:
                    miss.update(x for x, t in ((row[1], h), (row[2], a)) if not t)
            for row in f:
                h, a = alias.get(row[2]), alias.get(row[3])
                if h and a:
                    fixtures.append([row[0], row[1], h, a, row[4]])
                else:
                    miss.update(x for x, t in ((row[2], h), (row[3], a)) if not t)
            print(f'{code} {season}: {len(p)} played, {len(f)} to play')
        # newer results from football-data.co.uk for the current season (the CSV has every played match of the season)
        try:
            import csv
            import io
            rows = list(csv.DictReader(io.StringIO(get(FD_CSV.format(yy=f'{str(cur)[2:]}{str(cur + 1)[2:]}', div=div)).lstrip('\ufeff'))))
            have = {(r[0], r[1], r[2]) for r in played}
            add = 0
            for r in rows:
                if not r.get('FTHG') or not r.get('Date'):
                    continue
                dd, mm, yy = r['Date'].split('/')
                d = f'{"20" + yy if len(yy) == 2 else yy}-{mm}-{dd}'
                h, a = alias.get(r['HomeTeam']), alias.get(r['AwayTeam'])
                if not h or not a:
                    miss.update(x for x, t in ((r['HomeTeam'], h), (r['AwayTeam'], a)) if not t)
                    continue
                if (d, h, a) not in have:
                    played.append([d, h, a, int(r['FTHG']), int(r['FTAG']), None])
                    add += 1
            done = {(r[1], r[2]) for r in played if r[0] >= f'{cur}-07-01'}
            fixtures = [f for f in fixtures if (f[2], f[3]) not in done]
            # this week's real dates and kick-off times (openfootball keeps the original schedule; football-data.co.uk follows moves)
            try:
                fx = list(csv.DictReader(io.StringIO(get(FD_FIX).lstrip('\ufeff'))))
                real = {}
                for r in fx:
                    if r.get('Div') != div:
                        continue
                    h, a = alias.get(r['HomeTeam']), alias.get(r['AwayTeam'])
                    if not h or not a:
                        miss.update(x for x, t in ((r['HomeTeam'], h), (r['AwayTeam'], a)) if not t)
                        continue
                    dd, mm, yy = r['Date'].split('/')
                    real[(h, a)] = (f'{"20" + yy if len(yy) == 2 else yy}-{mm}-{dd}', r.get('Time', ''))
                moved = 0
                for f in fixtures:
                    if (f[2], f[3]) in real:
                        nd, nt = real.pop((f[2], f[3]))
                        moved += (nd, nt) != (f[0], f[1])
                        f[0], f[1] = nd, nt or f[1]
                fixtures += [[d, tm, h, a, None] for (h, a), (d, tm) in real.items() if (h, a) not in done]
                print(f'{code}: {moved} fixtures re-dated from football-data.co.uk')
            except Exception as ex:
                print(f'! {code} football-data.co.uk fixtures: {ex}')
            fixtures.sort()
            print(f'{code}: +{add} results from football-data.co.uk')
        except Exception as ex:
            print(f'! {code} football-data.co.uk: {ex}')
        if miss:
            print(f'! {code}: unknown team names (add to aliases in data/leagues/{code}_teams.json):', sorted(miss))
        out = {'source': 'openfootball (public domain)', 'updated': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
               'matches': sorted(played), 'fixtures': sorted(fixtures)}
        (ROOT / f'data/leagues/{code}_fresh.json').write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')))


if __name__ == '__main__':
    main()
