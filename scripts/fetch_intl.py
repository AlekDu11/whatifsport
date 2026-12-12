"""National teams from the open dataset martj42/international_results (CC0 1.0, github.com/martj42/international_results).

Usage: python3 scripts/fetch_intl.py      (run daily by .github/workflows/fresh.yml)
Writes data/intl.json {"source", "updated", "teams": [...], "matches": [[date, home, away, hs, as, tournament, city, country, neutral]],
                       "scorers": [[date, home, away, team, scorer, minute, own_goal, penalty]], "shootouts": [[date, home, away, winner]]}
Only the teams in TEAMS are kept for now (Ukraine first); add a team to TEAMS to build its pages.
"""
import csv
import io
import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = 'https://raw.githubusercontent.com/martj42/international_results/master/'
TEAMS = None             # None = every national team; a list limits the file (e.g. ['Ukraine'])
FROM = '1992-01-01'       # independent Ukraine's national team (first match 29.04.1992); earlier rows are the Ukrainian SSR side


def rows(name):
    req = urllib.request.Request(RAW + name, headers={'User-Agent': 'WhatIfSpot data bot (+https://github.com/AlekDu11/whatifsport)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return list(csv.DictReader(io.StringIO(r.read().decode('utf-8'))))


def main():
    keep = lambda r: r['date'] >= FROM and (TEAMS is None or r['home_team'] in TEAMS or r['away_team'] in TEAMS)
    ms = [[r['date'], r['home_team'], r['away_team'], int(r['home_score']), int(r['away_score']), r['tournament'], r['city'], r['country'],
           r['neutral'] == 'TRUE'] for r in rows('results.csv') if keep(r) and r['home_score'] not in ('NA', '')]
    sc = [[r['date'], r['home_team'], r['away_team'], r['team'], r['scorer'], r['minute'], r['own_goal'] == 'TRUE', r['penalty'] == 'TRUE']
          for r in rows('goalscorers.csv') if keep(r)]
    so = [[r['date'], r['home_team'], r['away_team'], r['winner']] for r in rows('shootouts.csv') if keep(r)]
    out = {'source': 'martj42/international_results (CC0 1.0)', 'updated': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
           'teams': TEAMS or 'all', 'matches': sorted(ms), 'scorers': sorted(sc), 'shootouts': sorted(so)}
    # one row per line: git stores only the new lines each day instead of a whole new 5 MB blob
    head = {k: v for k, v in out.items() if k not in ('matches', 'scorers', 'shootouts')}
    parts = [json.dumps(head, ensure_ascii=False)[:-1]]
    for k in ('matches', 'scorers', 'shootouts'):
        parts.append(f',"{k}":[\n' + ',\n'.join(json.dumps(r, ensure_ascii=False, separators=(',', ':')) for r in out[k]) + '\n]')
    (ROOT / 'data/intl.json').write_text(''.join(parts) + '}\n')
    print(f'intl: {len(ms)} matches, {len(sc)} goals with scorers, {len(so)} shoot-outs')


if __name__ == '__main__':
    main()
