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
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# code: (openfootball path template — {s} is the season «2025-26», football-data.co.uk division)
LEAGUES = {'eng': ('england/master/{s}/1-premierleague.txt', 'E0'),
           'esp': ('espana/master/{s}/1-liga.txt', 'SP1'),
           'ita': ('italy/master/{s}/1-seriea.txt', 'I1'),
           'ger': ('deutschland/master/{s}/1-bundesliga.txt', 'D1'),
           'fra': ('europe/master/france/{s}_fr1.txt', 'F1')}
# football-data.co.uk CSVs (free; results within a day or two) fill in what openfootball's volunteers haven't typed yet
UA = 'WhatIfSpot/1.0 (https://whatifsport.vercel.app; football stats from open data)'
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
        b = r.read()
    try:
        return b.decode('utf-8')
    except UnicodeDecodeError:
        return b.decode('latin-1')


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


SITE_API = 'https://whatif-sport.com'
FD_COMP = {'eng': 'PL', 'esp': 'PD', 'ita': 'SA', 'ger': 'BL1', 'fra': 'FL1'}


def norm_fd(x):
    import re
    return re.sub(r'\s+', ' ', re.sub(r'\b(a?fc|cf)\b|[^a-z0-9 ]', ' ', x.lower().replace('&', ' and '))).strip()


def history_ht(code, div, alias):
    """Half-time scores of past seasons from football-data.co.uk (1995/96 →), downloaded once into data/leagues/<code>_ht.json."""
    import csv
    import io
    f = ROOT / f'data/leagues/{code}_ht.json'
    have = json.loads(f.read_text()) if f.exists() else {}
    today = date.today()
    cur = today.year if today.month >= 7 else today.year - 1
    got = 0
    for y in range(1995, cur):
        yy = f'{str(y)[2:]}{str(y + 1)[2:]}'
        if yy in have.get('_seasons', []):
            continue
        try:
            rows = list(csv.DictReader(io.StringIO(get(FD_CSV.format(yy=yy, div=div)).lstrip('\ufeff'))))
        except Exception as ex:
            print(f'! {code} ht {yy}: {ex}')
            continue
        for r in rows:
            if not r.get('Date') or not (r.get('HTHG') or '').isdigit():
                continue
            dd, mm, y2 = r['Date'].split('/')
            d = f'{("19" if int(y2) > 50 else "20") + y2 if len(y2) == 2 else y2}-{mm}-{dd}'
            h, a = alias.get(r.get('HomeTeam')), alias.get(r.get('AwayTeam'))
            if h and a:
                have[f'{d}|{h}|{a}'] = [int(r['HTHG']), int(r['HTAG'])]
        have.setdefault('_seasons', []).append(yy)
        got += 1
    if got:
        f.write_text(json.dumps(have, separators=(',', ':')))
        print(f'{code}: half-time scores for {got} more seasons')


WIKI = {'eng': '{y}–{y2} Premier League', 'esp': '{y}–{y2} La Liga', 'ita': '{y}–{y2} Serie A', 'ger': '{y}–{y2} Bundesliga', 'fra': '{y}–{y2} Ligue 1'}


def scorers(code, cur, alias):
    """Top scorers of the current season from the English Wikipedia season article (CC BY-SA, credited on the page),
    Ukrainian names from Wikidata labels → data/leagues/<code>_scorers.json."""
    import html as H
    import re
    from html.parser import HTMLParser
    if code not in WIKI:
        return
    title = WIKI[code].format(y=cur, y2=str(cur + 1)[2:])
    try:
        url = 'https://en.wikipedia.org/w/api.php?' + urllib.parse.urlencode({'action': 'parse', 'page': title, 'prop': 'text', 'format': 'json', 'formatversion': 2})
        page = json.loads(get(url))['parse']['text']
    except Exception as ex:
        print(f'! {code} scorers: {ex}')
        return
    i = next((k for k in (page.find(f'id="{x}"') for x in ('Top_scorers', 'Top_goalscorers', 'Goalscorers')) if k >= 0), -1)
    if i < 0:
        print(f'! {code} scorers: no Top scorers section')
        return
    t0 = page.find('<table', i)
    t1 = page.find('</table>', t0)
    tbl = page[t0:t1]
    asof = re.search(r'(?:As of|Updated to)[^0-9]{0,30}([0-9]{1,2} [A-Z][a-z]+ 20[0-9]{2})', H.unescape(re.sub(r'<[^>]+>', ' ', page[i:t1 + 3000])))

    class P(HTMLParser):
        def __init__(self):
            super().__init__()
            self.rows, self.cell, self.cells, self.links, self.flag, self.td = [], None, [], [], None, False

        def handle_starttag(self, tag, at):
            at = dict(at)
            if tag == 'tr':
                self.cells, self.links, self.flag = [], [], None
            elif tag in ('td', 'th'):
                self.td, self.cell = True, ''
            elif tag == 'a' and self.td and at.get('title'):
                self.links.append((len(self.cells), at['title']))
            elif tag == 'img' and self.td and at.get('alt') and not self.flag:
                self.flag = at['alt']
            elif tag == 'span' and 'flagicon' in (at.get('class') or ''):
                pass

        def handle_data(self, d):
            if self.td:
                self.cell += d

        def handle_endtag(self, tag):
            if tag in ('td', 'th'):
                self.cells.append(self.cell.strip())
                self.td = False
            elif tag == 'tr' and self.cells:
                self.rows.append((self.cells, self.links, self.flag))

    pr = P()
    pr.feed(tbl)
    out, rank, goals = [], None, None
    for cells, links, flag in pr.rows:
        cells = [c for c in cells]
        if not cells or cells[0].startswith('Rank'):
            continue
        # rank and goals cells span the rows of tied players, so a row may lack either. Find the cells by what they hold:
        # the player is the first cell with letters, the club the next one, goals the last number after the club.
        txt = [i for i, c in enumerate(cells) if re.search(r'[^\W\d_]', c)]
        if len(txt) < 2:
            continue
        k = txt[0]
        if k > 0 and cells[0].strip().rstrip('=').isdigit():
            rank = int(cells[0].strip().rstrip('='))
        tail = [c for c in cells[txt[1] + 1:] if re.fullmatch(r'\d+(\s*\(\d+\))?', c.strip())]
        if tail:
            goals = int(re.match(r'\d+', tail[-1].strip()).group())
        if goals is None or rank is None:
            continue
        if txt[1] != k + 1:
            continue
        player, club = cells[k], cells[k + 1]
        pl = [t for c, t in links if c == k]
        ptitle = pl[-1] if pl else player                    # the first link of the cell is the flag's country
        nat = pl[0] if len(pl) > 1 else None
        ctitle = next((t for c, t in links if c == k + 1), club)
        cid = alias.get(club) or next((tid for a_, tid in alias.items() if a_ and a_.lower() in ctitle.lower()), None)
        out.append({'rank': rank, 'name': player, 'title': ptitle, 'club': cid, 'club_en': club, 'goals': goals, 'nat': nat})
    # Ukrainian names: Wikidata label of the player's English article
    try:
        titles = list({x['title'] for x in out})
        q = ('SELECT ?t ?uk ?ctry WHERE { VALUES ?t { ' + ' '.join('"' + t.replace('"', '') + '"@en' for t in titles) + ' } '
             '?a schema:name ?t ; schema:isPartOf <https://en.wikipedia.org/> ; schema:about ?p . '
             'OPTIONAL { ?p rdfs:label ?uk FILTER(lang(?uk) = "uk") } OPTIONAL { ?p wdt:P1532 ?c . ?c wdt:P297 ?ctry } }')
        req = urllib.request.Request('https://query.wikidata.org/sparql?' + urllib.parse.urlencode({'query': q, 'format': 'json'}),
                                     headers={'User-Agent': UA, 'Accept': 'application/sparql-results+json'})
        with urllib.request.urlopen(req, timeout=60) as r:
            res = json.loads(r.read())['results']['bindings']
        uk = {b['t']['value']: b.get('uk', {}).get('value') for b in res}
        cc = {b['t']['value']: b.get('ctry', {}).get('value', '').lower() for b in res if b.get('ctry')}
        for x in out:
            x['uk'] = uk.get(x['title'])
            x['cc'] = cc.get(x['title'])
    except Exception as ex:
        print(f'! {code} scorers wikidata: {ex}')
    (ROOT / f'data/leagues/{code}_scorers.json').write_text(json.dumps(
        {'source': f'en.wikipedia.org/wiki/{title}', 'asof': asof.group(1) if asof else '', 'updated': date.today().isoformat(), 'scorers': out},
        ensure_ascii=False, indent=0))
    print(f'{code}: {len(out)} scorers from Wikipedia (as of {asof.group(1) if asof else "?"})')


def main():
    today = date.today()
    cur = today.year if today.month >= 7 else today.year - 1
    only = set(sys.argv[1:])
    for code, (path, div) in LEAGUES.items():
        if only and code not in only:
            continue
        cfg = json.loads((ROOT / f'data/leagues/{code}_teams.json').read_text())
        alias = {a: tid for tid, t in cfg['teams'].items() for a in t['aliases']}
        played, fixtures, miss, stats = [], [], set(), {}
        for y in range(FIRST, cur + 1):
            season = f'{y}-{str(y + 1)[2:]}'
            try:
                text = get('https://raw.githubusercontent.com/openfootball/' + path.format(s=season))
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
                # half-time score and match numbers (shots, on target, corners, fouls, cards, referee) for match pages / HT-FT tables
                n_ = lambda k: int(r[k]) if (r.get(k) or '').strip().lstrip('-').isdigit() else None
                stats[f'{d}|{h}|{a}'] = [n_(k) for k in ('HTHG', 'HTAG', 'HS', 'AS', 'HST', 'AST', 'HC', 'AC', 'HF', 'AF', 'HY', 'AY', 'HR', 'AR')] + [r.get('Referee', '')]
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
                    tm = r.get('Time', '')
                    if code != 'eng' and re.match(r'^\d\d:\d\d$', tm):        # the CSV is in UK time; openfootball keeps local (CET) time
                        tm = f'{(int(tm[:2]) + 1) % 24:02d}{tm[2:]}'
                    real[(h, a)] = (f'{"20" + yy if len(yy) == 2 else yy}-{mm}-{dd}', tm)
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
        # results the CSV doesn't have yet (it lags a few days): finished matches from football-data.org via our own cached
        # /api/fd (the key stays in Vercel), last 4 days
        try:
            j = json.loads(get(f'{SITE_API}/api/fd/?back=4'))
            have = {(m[0], m[1], m[2]) for m in played}
            pairs = {(m[1], m[2]) for m in played if m[0] >= f'{cur}-07-01'}
            nal = {norm_fd(k): v for k, v in alias.items()}
            add2 = 0
            for m in j.get('matches', []):
                if m.get('comp') != FD_COMP.get(code) or m.get('status') != 'FINISHED' or m.get('gh') is None:
                    continue
                h = next((nal.get(norm_fd(x)) for x in m['home'] if x and nal.get(norm_fd(x))), None)
                a = next((nal.get(norm_fd(x)) for x in m['away'] if x and nal.get(norm_fd(x))), None)
                if h and a and (h, a) not in pairs and (m['date'], h, a) not in have:
                    played.append([m['date'], h, a, m['gh'], m['ga'], None])
                    pairs.add((h, a))
                    add2 += 1
                elif not (h and a):
                    print(f'! {code} fd.org name: {m["home"]} / {m["away"]}')
            if add2:
                print(f'{code}: +{add2} results from football-data.org')
                fixtures = [f for f in fixtures if (f[2], f[3]) not in pairs]
        except Exception as ex:
            print(f'! {code} football-data.org: {ex}')
        out = {'source': 'openfootball (public domain)', 'updated': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
               'matches': sorted(played), 'fixtures': sorted(fixtures), 'stats': stats}
        history_ht(code, div, alias)
        scorers(code, cur, alias)
        (ROOT / f'data/leagues/{code}_fresh.json').write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')))


if __name__ == '__main__':
    main()
