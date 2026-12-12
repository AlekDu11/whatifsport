"""Import Ukrainian club matches from the schochastics/football-data archive.

Usage:  python3 scripts/import_archive.py /path/to/football-data/data/results/games.parquet
Needs:  pandas + pyarrow (only here; the site build itself is stdlib only).
Writes: data/matches.json — every match of a Ukrainian club (USSR league, UPL, European cups).

Source: https://github.com/schochastics/football-data (Open Data Commons Attribution License).
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
COMP = {
    'ukraine': 'upl',          # Ukrainian Premier League, 1992 →
    'ddr': 'ussr',             # the archive labels the Soviet Top League «ddr»
    'UEFA CL': 'ucl',          # European Cup / Champions League
    'UEFA EL': 'uel',          # UEFA Cup / Europa League
    'UEFA CONF L': 'uecl',
    'UEFA ITC': 'uitc',        # Intertoto Cup
    'UEFA SC': 'usc',          # UEFA Super Cup
}


def main(src):
    teams = json.loads((ROOT / 'data/teams.json').read_text())
    ident2id = {i: t['id'] for t in teams for i in t['idents']}

    g = pd.read_parquet(src)
    ua = g[(g.home_country == 'ukraine') | (g.away_country == 'ukraine')].copy()
    ua = ua.dropna(subset=['gh', 'ga', 'date'])
    ua = ua[(ua.home_ident.str.len() > 0) & (ua.away_ident.str.len() > 0)]

    foreign = {}

    def tid(ident, name, country):
        if not str(name).strip():
            return None                      # nameless rows in the archive
        if ident in ident2id:
            return ident2id[ident]
        if ident.endswith('(Ukraine)'):
            return None                      # unknown Ukrainian club: add it to teams.json first
        if ident not in foreign:
            foreign[ident] = {'id': f'f{len(foreign) + 1}', 'en': name, 'country': country}
        return foreign[ident]['id']

    rows, skipped = [], 0
    for r in ua.sort_values('date').itertuples():
        h = tid(r.home_ident, r.home, r.home_country)
        a = tid(r.away_ident, r.away, r.away_country)
        c = COMP.get(r.competition)
        if not h or not a or not c:
            skipped += 1
            continue
        rows.append([str(r.date)[:10], h, a, int(r.gh), int(r.ga), c])

    out = {
        'source': 'schochastics/football-data (ODC-By 1.0)',
        'last_match': rows[-1][0],
        'foreign': {v['id']: [v['en'], v['country']] for v in foreign.values()},
        'matches': rows,
    }
    (ROOT / 'data/matches.json').write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')))
    print(f'{len(rows)} matches, {len(foreign)} foreign clubs, {skipped} skipped, last {out["last_match"]}')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else str(ROOT.parent / 'fd/repo/data/results/games.parquet'))
