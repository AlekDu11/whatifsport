"""Ukrainian Cup, every season since 1992, from English Wikipedia (Football box per match: date, clubs, score, pens, scorers).

Titles: «1992 Ukrainian Cup», «1992–93 Ukrainian Cup» …, finals often in «1993 Ukrainian Cup final».
Early rounds of lower-league clubs are sometimes plain tables without boxes: those are not read (the page says so).
Output data/ua_cup.json = {"seasons": {"2010-11": [row, …]}, "clubs": {title: [label, cc]}, "ver": {key: n}} with the
match rows of fetch_eurocups.py. The current and previous seasons are fetched again every run (daily in fresh.yml),
older ones once (`--all` refetches everything).
"""
import json
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_eurocups as fe  # noqa: E402
from fetch_euro_wiki_hist import replays  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'data/ua_cup.json'
VER = 1


def key_of(y):
    return '1992' if y == 1991 else f'{y}-{str(y + 1)[2:]}'


def titles(y):
    if y == 1991:                                   # the first cup was played in spring 1992
        return ['1992 Ukrainian Cup', '1992 Ukrainian Cup final']
    L = f'{y}–{str(y + 1)[2:]}'
    return [f'{L} Ukrainian Cup', f'{y + 1} Ukrainian Cup final', f'{y + 1} Ukrainian Cup Final']


def main():
    allf = '--all' in sys.argv
    data = json.loads(OUT.read_text()) if OUT.exists() else {'seasons': {}, 'clubs': {}, 'ver': {}}
    today = date.today()
    cur = today.year if today.month >= 7 else today.year - 1
    for y in [1991] + list(range(1992, cur + 1)):
        k = key_of(y)
        if not allf and y < cur - 1 and data['ver'].get(k) == VER:
            continue
        ms, seen = [], set()
        for t in titles(y):
            try:
                w = fe.wikitext(t)
            except Exception as ex:
                print(f'  {t}: {ex}')
                time.sleep(10)
                continue
            time.sleep(1.5)
            if not w:
                continue
            xs = fe.parse(w)
            if not xs and 'final' in t.lower():           # some final articles have only the infobox
                ib = fe.infobox_match(w)
                xs = [ib] if ib else []
            for x in xs:
                m = x['m']
                if 'final' in t.lower() and not m[2]:
                    m[2] = 'f'
                kk = (m[0], m[3], m[4])
                if kk in seen or not m[3] or not m[4]:
                    continue
                seen.add(kk)
                ms.append(m)
                for c, v in x['c'].items():
                    data['clubs'].setdefault(c, v)
        ms = replays(sorted(ms))
        print(f'{k}: {len(ms)} matches, stages {sorted({m[2] for m in ms})}, '
              f'{sum(1 for m in ms if m[5] is not None and len(m[9]) == m[5] and len(m[10]) == m[6])} with full scorers')
        if ms:
            data['seasons'][k] = ms
        data['ver'][k] = VER
        OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')))


if __name__ == '__main__':
    main()
