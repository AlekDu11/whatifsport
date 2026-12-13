"""Players of every national team from Wikidata (CC0): caps, goals, years, birth date, position, height, birthplace, current club.

Usage: python3 scripts/fetch_nt_players.py [Country ...]     (run weekly by .github/workflows/players.yml)
Writes data/nt_players.json {"source", "updated", "teams": {"Brazil": {"qid": "Q83459", "players": [...]}}}
Each player: [qid, uk name, en name, born, position, caps, goals, from, to, height cm, birthplace, club, club country, (career)]
career: [[club, club qid, country, from, to, apps, goals], ...] — only for players who get a page on the site
Only players whose national-team spell reaches 1992 or later are kept (our match data starts in 1992).
No photos: player photos are not ours to publish.
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = 'https://query.wikidata.org/sparql'
UA = 'WhatIfSpot data bot (+https://github.com/AlekDu11/whatifsport; football statistics site)'
# English Wikipedia article of each men's national team: «<name> national football team», except these
ALIAS = {'United States': "United States men's national soccer team", 'Canada': "Canada men's national soccer team",
         'Australia': "Australia men's national soccer team", 'New Zealand': "New Zealand men's national football team",
         'Taiwan': 'Chinese Taipei national football team'}


def sparql(q, tries=4):
    url = API + '?' + urllib.parse.urlencode({'query': q, 'format': 'json'})
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/sparql-results+json'})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())['results']['bindings']
        except Exception as ex:
            print(f'  retry {i + 1}: {ex}')
            time.sleep(10 * (i + 1))
    return []


def v(b, k):
    x = b.get(k)
    return x['value'] if x else ''


def num(s):
    """Caps/goals as an int; Wikidata's «unknown value» comes as a URI — treat it as 0."""
    try:
        return int(float(s))
    except (TypeError, ValueError):
        return 0


def team_ids(names):
    """Our country name → Wikidata item of its men's senior national team, found through its English Wikipedia article."""
    title = {n: ALIAS.get(n, f'{n} national football team') for n in names}
    out = {}
    items = list(title.items())
    for i in range(0, len(items), 60):
        vals = ' '.join('"%s"@en' % t.replace('"', '\\"') for _n, t in items[i:i + 60])
        rows = sparql('SELECT ?name ?t WHERE { VALUES ?name { %s } ?a schema:about ?t ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?name . }' % vals)
        back = {t: n for n, t in items[i:i + 60]}
        for b in rows:
            out[back[v(b, 'name')]] = v(b, 't').rsplit('/', 1)[1]
        time.sleep(1)
    return out


PLAYERS_Q = '''SELECT ?p ?uk ?en ?born ?caps ?goals ?start ?end ?posL ?h ?bpL WHERE {
  ?p p:P54 ?st . ?st ps:P54 wd:%s .
  OPTIONAL { ?st pq:P1350 ?caps } OPTIONAL { ?st pq:P1351 ?goals } OPTIONAL { ?st pq:P580 ?start } OPTIONAL { ?st pq:P582 ?end }
  FILTER(!BOUND(?end) || YEAR(?end) >= 1992)
  OPTIONAL { ?p wdt:P569 ?born } OPTIONAL { ?p wdt:P2048 ?h }
  OPTIONAL { ?p wdt:P413 ?pos . ?pos rdfs:label ?posL FILTER(lang(?posL) = "uk") }
  OPTIONAL { ?p wdt:P19 ?bp . ?bp rdfs:label ?bpL FILTER(lang(?bpL) = "uk") }
  OPTIONAL { ?p rdfs:label ?uk FILTER(lang(?uk) = "uk") }
  OPTIONAL { ?p rdfs:label ?en FILTER(lang(?en) = "en") }
}'''
CAREER_Q = '''SELECT ?p ?c ?cL ?cE ?start ?end ?apps ?goals ?cc WHERE { VALUES ?p { %s }
  ?p p:P54 ?st . ?st ps:P54 ?c .
  OPTIONAL { ?st pq:P580 ?start } OPTIONAL { ?st pq:P582 ?end } OPTIONAL { ?st pq:P1350 ?apps } OPTIONAL { ?st pq:P1351 ?goals }
  OPTIONAL { ?c wdt:P17 ?cn . ?cn rdfs:label ?cc FILTER(lang(?cc) = "en") }
  OPTIONAL { ?c rdfs:label ?cL FILTER(lang(?cL) = "uk") } OPTIONAL { ?c rdfs:label ?cE FILTER(lang(?cE) = "en") }
  FILTER(!REGEX(STR(?cE), "national|Olympic|under-|U-?[0-9]{2}", "i")) }'''
CAREER_MIN = 10          # career only for players who get a page on the site (same rule as build.py NTP_MIN)


def players(qid):
    rows = sparql(PLAYERS_Q % qid)
    by = {}
    for b in rows:
        pid = v(b, 'p').rsplit('/', 1)[1]
        en = v(b, 'en')
        if not en and not v(b, 'uk'):
            continue
        cur = by.get(pid)
        caps = num(v(b, 'caps'))
        if cur and cur[5] >= caps:
            continue
        h = v(b, 'h')
        try:
            h = round(float(h) * (100 if float(h) < 3 else 1))
        except ValueError:
            h = 0
        by[pid] = [pid, v(b, 'uk'), en, v(b, 'born')[:10], v(b, 'posL'), caps, num(v(b, 'goals')),
                   v(b, 'start')[:4], v(b, 'end')[:4], h, v(b, 'bpL'), '', '']
    # club career (only for players who get a page): [club, club qid, country, from, to, apps, goals] per spell;
    # the current club = an open spell with the latest start
    ids = [k for k, r in by.items() if r[1] and (r[5] >= CAREER_MIN or (r[7] >= '2022' and not r[8]))]
    for i in range(0, len(ids), 80):
        rows = sparql(CAREER_Q % ' '.join('wd:' + x for x in ids[i:i + 80]))
        car = {}
        for b in rows:
            pid = v(b, 'p').rsplit('/', 1)[1]
            spell = [v(b, 'cL') or v(b, 'cE'), v(b, 'c').rsplit('/', 1)[1], v(b, 'cc'), v(b, 'start')[:4], v(b, 'end')[:4],
                     num(v(b, 'apps')) if v(b, 'apps') else None, num(v(b, 'goals')) if v(b, 'goals') else None]
            if spell[0] and spell not in car.setdefault(pid, []):
                car[pid].append(spell)
        for pid, sp in car.items():
            # one row per club spell (Wikidata sometimes repeats a spell with different qualifiers: keep the fullest)
            best = {}
            for s in sp:
                k = (s[1], s[3])
                if k not in best or (s[5] or 0) > (best[k][5] or 0) or (s[4] and not best[k][4]):
                    best[k] = s
            sp = sorted(best.values(), key=lambda s: (s[3] or '9999', s[4] or '9999'))
            open_ = [s for s in sp if not s[4] and s[3]]
            if open_:
                cur = max(open_, key=lambda s: s[3])
                by[pid][11], by[pid][12] = cur[0], cur[2]
            by[pid].append(sp)
        time.sleep(1)
    return sorted(by.values(), key=lambda r: (-r[5], r[2]))


def main(only):
    names = json.loads((ROOT / 'data/intl_names.json').read_text())['countries']
    want = [n for n in names if not only or n in only]
    p = ROOT / 'data/nt_players.json'
    old = json.loads(p.read_text()) if p.exists() else {'teams': {}}
    ids = team_ids(want)
    print(f'{len(ids)} of {len(want)} national teams found on Wikidata; missing: {sorted(set(want) - set(ids))}')
    def save():
        old['source'] = 'Wikidata (CC0 1.0)'
        old['updated'] = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
        lines = [f'"{k}":' + json.dumps(t, ensure_ascii=False, separators=(',', ':')) for k, t in sorted(old['teams'].items())]
        p.write_text('{"source":"%s","updated":"%s","teams":{\n%s\n}}\n' % (old['source'], old['updated'], ',\n'.join(lines)))
    for i, (n, qid) in enumerate(sorted(ids.items())):
        try:
            ps = players(qid)
        except Exception as ex:                  # one team's odd data must not stop the other 200
            print(f'! {n}: {ex!r}', flush=True)
            ps = []
        if ps:                                   # a failed query keeps last week's list
            old['teams'][n] = {'qid': qid, 'players': ps}
        print(f'{n}: {len(ps)} players', flush=True)
        if i % 20 == 19:
            save()
        time.sleep(1)
    save()


if __name__ == '__main__':
    main(set(sys.argv[1:]))
