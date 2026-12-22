"""Every past season of the European club cups from English Wikipedia (owner 22.12: collect all the data first).

Same reader as fetch_eurocups.py (Football box → match row with scorers), for the seasons before FIRST_LIVE:
  ucl   European Cup 1955/56–1991/92, Champions League 1992/93–2024/25
  uel   UEFA Cup 1971/72–2008/09, Europa League 2009/10–2024/25
  uecl  Conference League 2021/22–2024/25
  cwc   Cup Winners' Cup 1960/61–1998/99
  fairs Inter-Cities Fairs Cup 1955/58–1970/71
Output data/eurocups_wiki.json = {"seasons": {key: {code: [row, …]}}, "clubs": {title: [label, country]}, "pages": {title: n}}.
Seasons already in the file are skipped unless --force; a season with no matches is not stored (tried again next run).
Run on GitHub (workflow «Euro history»): Wikimedia rate-limits the sandbox. Args: codes to fetch (default all), --force.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_eurocups as fe  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'data/eurocups_wiki.json'
VER = 3                                # bump when the reader improves: older entries are fetched again
FIRST_LIVE = 2025                       # from 2025/26 the daily fetch_eurocups.py run has the seasons


def lab(y):
    return f'{y}–{str(y + 1)[2:]}'


def titles(code, y):
    L = lab(y)
    if code == 'ucl':
        if y <= 1991:
            return [f'{L} European Cup', f'{y + 1} European Cup final']
        return [f'{L} UEFA Champions League'] + [f'{L} UEFA Champions League {p}' for p in (
            'qualifying phase and play-off round', 'qualifying rounds', 'qualifying', 'group stage', 'first group stage', 'second group stage',
            'knockout phase', 'knockout stage', 'league phase')] + [f'{y + 1} UEFA Champions League final']
    if code == 'uel':
        if y <= 2008:
            return [f'{L} UEFA Cup'] + [f'{L} UEFA Cup {p}' for p in ('qualifying rounds', 'qualifying round', 'first round', 'second round', 'third round',
                                                                    'fourth round', 'final phase', 'group stage', 'knockout stage')] \
                + [f'{y + 1} UEFA Cup final']
        return [f'{L} UEFA Europa League'] + [f'{L} UEFA Europa League {p}' for p in (
            'qualifying phase and play-off round', 'qualifying rounds', 'qualifying', 'group stage', 'knockout phase', 'knockout stage', 'league phase')] \
            + [f'{y + 1} UEFA Europa League final']
    if code == 'uecl':
        return [f'{L} UEFA Europa Conference League'] + [f'{L} UEFA Europa Conference League {p}' for p in (
            'qualifying phase and play-off round', 'qualifying', 'group stage', 'knockout phase', 'league phase')] \
            + [f'{L} UEFA Conference League {p}' for p in ('qualifying (first and second round matches)', 'qualifying (third and play-off round matches)',
                                                           'league phase', 'knockout phase')] \
            + [f'{y + 1} UEFA Europa Conference League final', f'{y + 1} UEFA Conference League final']
    if code == 'cwc':
        return [f"{L} European Cup Winners' Cup", f"{L} UEFA Cup Winners' Cup", f"{y + 1} European Cup Winners' Cup final",
                f"{y + 1} UEFA Cup Winners' Cup final"]
    if code == 'fairs':
        return [f'{L} Inter-Cities Fairs Cup', f'{y + 1} Inter-Cities Fairs Cup final']
    return []


SEASONS = {
    'ucl': list(range(1955, FIRST_LIVE)),
    'uel': list(range(1971, FIRST_LIVE)),
    'uecl': list(range(2021, FIRST_LIVE)),
    'cwc': list(range(1960, 1999)),
    'fairs': list(range(1960, 1971)),
}
FAIRS_EARLY = {'1955-58': '1955–58 Inter-Cities Fairs Cup', '1958-60': '1958–60 Inter-Cities Fairs Cup'}


def fetch(ts, data):
    ms, seen = [], set()
    for t in ts:
        try:
            w = fe.wikitext(t)
        except Exception as ex:
            print(f'  {t}: {ex}')
            time.sleep(5)
            continue
        time.sleep(1)
        if not w:
            continue
        xs = fe.parse(w)
        data['pages'][t] = len(xs)
        tail = t.lower().rsplit(' cup ', 1)[-1] if ' cup ' in t.lower() else ''
        by_title = fe.stage_of(tail) if tail and tail not in ('final phase', 'group stage', 'knockout stage') else ''
        for x in xs:
            if 'final' in t.lower() and t[:4].isdigit() and not x['m'][2]:
                x['m'][2] = 'f'
            if not x['m'][2] and by_title:               # «2001–02 UEFA Cup first round»: one round per article, ties as headings
                x['m'][2] = by_title
            k = (x['m'][0], x['m'][3], x['m'][4])
            if k in seen:
                continue
            seen.add(k)
            ms.append(x['m'])
            for c, v in x['c'].items():
                old = data['clubs'].get(c)
                if not old or (not old[1] and v[1]):
                    data['clubs'][c] = [old[0] if old else v[0], v[1] or (old[1] if old else '')]
        print(f'  {t}: {len(xs)}')
    return replays(sorted(ms))


def replays(ms):
    """Old cups settled a level tie with a «Play-off» match: give it the round of the pair's earlier legs."""
    rnd = {}
    for m in ms:
        if m[2] not in ('po', ''):
            rnd[frozenset((m[3], m[4]))] = m[2]
    for m in ms:
        k = frozenset((m[3], m[4]))
        if m[2] in ('po', '') and k in rnd:
            m[2] = rnd[k]
    return ms


def main():
    force = '--force' in sys.argv
    codes = [a for a in sys.argv[1:] if not a.startswith('--')] or list(SEASONS)
    data = json.loads(OUT.read_text()) if OUT.exists() else {'seasons': {}, 'clubs': {}, 'pages': {}}
    data.setdefault('pages', {})
    data.setdefault('ver', {})
    t0 = time.time()
    for code in codes:
        jobs = [(f'{y}-{str(y + 1)[2:]}', titles(code, y)) for y in SEASONS[code]]
        if code == 'fairs':
            jobs = [(k, [t]) for k, t in FAIRS_EARLY.items()] + jobs
        for key, ts in jobs:
            v = data['ver'].get(f'{key}|{code}', 0)
            have = data['seasons'].get(key, {}).get(code, [])
            # v2 → v3 only changed «3&ndash;1» scores and the «UEFA Cup Winners' Cup» titles: refetch seasons that show it
            if not force and (v == VER or (v == 2 and have and all(m[5] is not None for m in have))):
                continue
            ms = fetch(ts, data)
            stg = sorted({m[2] for m in ms})
            print(f'{key} {code}: {len(ms)} matches, stages {stg}, {sum(1 for m in ms if m[9] or m[10])} with scorers')
            if ms:
                data['seasons'].setdefault(key, {})[code] = ms
            data['ver'][f'{key}|{code}'] = VER
            OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')))     # after every season: a timeout keeps the rest
            if time.time() - t0 > 100 * 60:
                print('time limit: the rest next run')
                return
    n = sum(len(x) for v in data['seasons'].values() for x in v.values())
    print(f'wiki history: {len(data["seasons"])} seasons, {n} matches, {len(data["clubs"])} clubs')


if __name__ == '__main__':
    main()
