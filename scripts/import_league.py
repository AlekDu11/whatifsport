"""Import a foreign top league from the schochastics/football-data archive (ODC-By) — history up to the summer of 2025.

Usage:  python3 scripts/import_league.py /path/to/games.parquet eng
Needs:  pandas + pyarrow (only here).
Reads:  data/leagues/<code>_teams.json (our ids, Ukrainian names, the archive's name variants in «aliases»)
Writes: data/leagues/<code>.json {"source", "matches": [[date, home, away, gh, ga]]} — seasons from «from» to 2024/25.
Fresh seasons (2025/26 →) come from scripts/fetch_openfootball.py.
"""
import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE_COMP = {'eng': 'england', 'esp': 'spain', 'ita': 'italy', 'ger': 'germany', 'fra': 'france'}
UNTIL = dt.date(2025, 7, 31)


def main(src, code):
    cfg = json.loads((ROOT / f'data/leagues/{code}_teams.json').read_text())
    alias = {a: tid for tid, t in cfg['teams'].items() for a in t['aliases']}
    g = pd.read_parquet(src)
    g = g[(g.competition == ARCHIVE_COMP[code])].dropna(subset=['gh', 'ga', 'date'])
    g = g[(g.date >= dt.date.fromisoformat(cfg['from'])) & (g.date <= UNTIL)]
    out, miss = [], set()
    for r in g.itertuples():
        h, a = alias.get(r.home), alias.get(r.away)
        if not h or not a:
            miss.update(x for x, y in ((r.home, h), (r.away, a)) if not y)
            continue
        out.append([str(r.date), h, a, int(r.gh), int(r.ga)])
    if miss:
        print('unknown names (add to aliases):', sorted(miss))
    out.sort()
    (ROOT / f'data/leagues/{code}.json').write_text(json.dumps(
        {'source': 'schochastics/football-data (ODC-By)', 'matches': out}, ensure_ascii=False, separators=(',', ':')))
    print(f'{code}: {len(out)} matches {out[0][0]} … {out[-1][0]}')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
