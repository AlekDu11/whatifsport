"""Players of every national team from Wikidata (CC0): caps, goals, years, birth date, position, height, birthplace, current club.

Usage: python3 scripts/fetch_nt_players.py [Country ...]     (run weekly by .github/workflows/players.yml)
Writes data/nt_players.json {"source", "updated", "teams": {"Brazil": {"qid": "Q83459", "players": [...]}}}
Each player: [qid, uk name, en name, born, position, caps, goals, from, to, height cm, birthplace, club, club country]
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
CLUBS_Q = '''SELECT ?p ?cL ?start ?cc WHERE { VALUES ?p { %s }
  ?p p:P54 ?st . ?st ps:P54 ?c . FILTER NOT EXISTS { ?st pq:P582 ?e } OPTIONAL { ?st pq:P580 ?start }
  ?c wdt:P31 wd:Q476028 . OPTIONAL { ?c wdt:P17 ?cn . ?cn rdfs:label ?cc FILTER(lang(?cc) = "en") }
  ?c rdfs:label ?cL FILTER(lang(?cL) = "uk") }'''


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
    # current club: a club spell without an end date, the latest start wins
    ids = list(by)
    for i in range(0, len(ids), 150):
        rows = sparql(CLUBS_Q % ' '.join('wd:' + x for x in ids[i:i + 150]))
        best = {}
        for b in rows:
            pid = v(b, 'p').rsplit('/', 1)[1]
            s = v(b, 'start')
            if pid not in best or s > best[pid][0]:
                best[pid] = (s, v(b, 'cL'), v(b, 'cc'))
        for pid, (_s, c, cc) in best.items():
            by[pid][11], by[pid][12] = c, cc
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
