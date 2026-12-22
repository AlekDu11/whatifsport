"""Ukrainian names for the clubs and scorers of the European cups (data/eurocups.json), from Wikidata (CC0).

English Wikipedia article → Wikidata item (wbgetentities, sites=enwiki, 50 titles a call) → its Ukrainian label.
  data/euro_names.json = {"clubs": {article: [uk label or "", qid]}, "players": {article: uk label or ""}}
Only titles not asked before are fetched, so a daily run makes a few calls at most. A missing Ukrainian label stays ""
(the page shows the club's or player's Latin name, never a guessed transliteration).
"""
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'data/euro_names.json'
UA = {'User-Agent': 'WhatIfSpot/1.0 (https://whatif-sport.com; football statistics)'}


def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
                return json.loads(r.read())
        except Exception as ex:
            if i == tries - 1:
                raise
            time.sleep((30 if '429' in str(ex) else 4) * (i + 1))


def labels(titles, save=None):
    out = {}
    for i in range(0, len(titles), 50):
        if save and i and i % 1000 == 0:
            save(out)                                    # progress survives a timeout (thousands of history scorers)
        part = titles[i:i + 50]
        j = get('https://www.wikidata.org/w/api.php?' + urllib.parse.urlencode({
            'action': 'wbgetentities', 'sites': 'enwiki', 'titles': '|'.join(part), 'props': 'labels|sitelinks',
            'languages': 'uk', 'sitefilter': 'enwiki', 'format': 'json'}))   # no «normalize»: Wikidata allows it for one title only
        if 'error' in j or 'entities' not in j:
            raise RuntimeError(f"wikidata: {j.get('error')}")        # never store misses after a failed call
        for qid, e in (j.get('entities') or {}).items():
            t = ((e.get('sitelinks') or {}).get('enwiki') or {}).get('title')
            if t and qid.startswith('Q'):
                out[t] = [((e.get('labels') or {}).get('uk') or {}).get('value', ''), qid]
        for t in part:                                   # remember misses too, so they are not asked every day
            out.setdefault(t.replace('_', ' '), ['', ''])
        time.sleep(1)
    return out


def main():
    eu = json.loads((ROOT / 'data/eurocups.json').read_text())
    wp = ROOT / 'data/eurocups_wiki.json'                # past seasons (fetch_euro_wiki_hist.py)
    if wp.exists():
        w = json.loads(wp.read_text())
        eu['clubs'] = {**w['clubs'], **eu['clubs']}
        eu['seasons'] = {**{f'w{k}': v for k, v in w['seasons'].items()}, **eu['seasons']}
    for extra in ('data/ua_cup.json',):                    # Ukrainian Cup (fetch_ua_cup.py): clubs and scorers too
        xp = ROOT / extra
        if xp.exists():
            x = json.loads(xp.read_text())
            eu['clubs'] = {**x['clubs'], **eu['clubs']}
            eu['seasons'] = {**{f'c{k}': {'ucup': v} for k, v in x['seasons'].items()}, **eu['seasons']}
    up = ROOT / 'data/upl_scorers_wiki.json'               # UPL top scorers before 2015/16 (fetch_upl_scorers.py)
    upl_players, upl_clubs = set(), set()
    if up.exists():
        for rows in json.loads(up.read_text())['seasons'].values():
            for r in rows:
                upl_players.add(r[0])
                upl_clubs.add(r[2])
    have = json.loads(OUT.read_text()) if OUT.exists() else {'clubs': {}, 'players': {}}
    have.setdefault('pq', {})                              # player article → Wikidata qid (links to /gravets/<…>-<qid>/)
    if not any(v[0] for v in have['clubs'].values()):          # the first run (21.12) stored only misses: ask again
        have = {'clubs': {}, 'players': {}}
    clubs = sorted((set(eu['clubs']) | upl_clubs) - set(have['clubs']))
    players = sorted(({g[3] for s in eu['seasons'].values() for ms in s.values() for m in ms for side in (m[9], m[10])
                       for g in side if len(g) > 3 and g[3]} | upl_players) - set(have['pq']))
    if clubs:
        have['clubs'].update(labels(clubs))
    def save_p(part):
        have['players'].update({t: v[0] for t, v in part.items()})
        have['pq'].update({t: v[1] for t, v in part.items()})
        OUT.write_text(json.dumps(have, ensure_ascii=False, indent=0, sort_keys=True))
    if clubs:
        OUT.write_text(json.dumps(have, ensure_ascii=False, indent=0, sort_keys=True))
    if players:
        save_p(labels(players, save_p))
    OUT.write_text(json.dumps(have, ensure_ascii=False, indent=0, sort_keys=True))
    print(f'euro names: {len(clubs)} new clubs, {len(players)} new players; '
          f'{sum(1 for v in have["clubs"].values() if v[0])}/{len(have["clubs"])} clubs and '
          f'{sum(1 for v in have["players"].values() if v)}/{len(have["players"])} players have a Ukrainian name')


if __name__ == '__main__':
    main()
