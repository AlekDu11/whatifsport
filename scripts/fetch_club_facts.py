"""Club facts for foreign leagues from Wikidata (CC0): stadium (+ capacity, city), head coach, nickname-free basics.

Usage: python3 scripts/fetch_club_facts.py   (weekly in .github/workflows/players.yml)
Reads  data/leagues/<code>_teams.json (club qids)   Writes data/leagues/<code>_facts.json {club id: {stadium, cap, city, coach, coach_q}}
"""
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = 'WhatIfSpot/1.0 (https://whatifsport.vercel.app; football stats from open data)'
Q = '''SELECT ?club ?venueLabel ?venueUk ?cap ?cityLabel ?cityUk ?coachLabel ?coachUk ?coach ?cs WHERE {
  VALUES ?club { %s }
  OPTIONAL { ?club p:P115 ?vs . ?vs ps:P115 ?venue . FILTER NOT EXISTS { ?vs pq:P582 ?vend }
             OPTIONAL { ?venue wdt:P1083 ?cap } OPTIONAL { ?venue wdt:P131 ?city . OPTIONAL { ?city rdfs:label ?cityUk FILTER(lang(?cityUk) = "uk") } }
             OPTIONAL { ?venue rdfs:label ?venueUk FILTER(lang(?venueUk) = "uk") } }
  OPTIONAL { ?club p:P286 ?st . ?st ps:P286 ?coach . FILTER NOT EXISTS { ?st pq:P582 ?end } OPTIONAL { ?st pq:P580 ?cs }
             OPTIONAL { ?coach rdfs:label ?coachUk FILTER(lang(?coachUk) = "uk") } }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
}'''


def sparql(q, tries=4):
    url = 'https://query.wikidata.org/sparql?' + urllib.parse.urlencode({'query': q, 'format': 'json'})
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/sparql-results+json'})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())['results']['bindings']
        except Exception as ex:
            print(f'! wikidata try {i + 1}: {ex}', file=sys.stderr)
            time.sleep(10 * (i + 1))
    return []


def v(b, k):
    return b[k]['value'] if k in b else None


def main():
    for f in sorted((ROOT / 'data/leagues').glob('*_teams.json')):
        code = f.name.split('_')[0]
        teams = json.loads(f.read_text())['teams']
        by_q = {c['qid']: t for t, c in teams.items() if c.get('qid')}
        out = {}
        rows = sparql(Q % ' '.join(f'wd:{q}' for q in by_q))
        for b in rows:
            t = by_q.get(v(b, 'club').rsplit('/', 1)[-1])
            if not t:
                continue
            x = out.setdefault(t, {})
            if v(b, 'venueLabel') and 'stadium' not in x:
                x['stadium'] = v(b, 'venueUk') or v(b, 'venueLabel')
                if v(b, 'cap'):
                    try:
                        x['cap'] = int(float(v(b, 'cap')))
                    except ValueError:
                        pass
                if v(b, 'cityLabel'):
                    x['city'] = v(b, 'cityUk') or v(b, 'cityLabel')
            if v(b, 'coach'):
                cs = (v(b, 'cs') or '')[:10]
                if 'coach' not in x or cs > x.get('coach_from', ''):   # the latest appointment wins
                    x.update(coach=v(b, 'coachUk') or v(b, 'coachLabel'), coach_q=v(b, 'coach').rsplit('/', 1)[-1], coach_from=cs)
        if out:
            (ROOT / f'data/leagues/{code}_facts.json').write_text(json.dumps(out, ensure_ascii=False, indent=0, sort_keys=True))
        print(f'{code}: facts for {len(out)} of {len(teams)} clubs')


if __name__ == '__main__':
    main()
