"""History of the European cups before our Wikipedia seasons (data/eurocups.json starts with 2025/26).

Sources (both on GitHub, results only, no scorers):
  • engsoccerdata (jalapic/engsoccerdata, data-raw/champs.csv): European Cup / Champions League 1955/56–2017/18,
    every round with qualifying, legs, replays, extra time, penalties and the tie winner. We take it up to 2010/11.
  • openfootball/champions-league (CC0): Champions League from 2011/12, Europa League from 2020/21,
    Conference League from 2021/22, qualifying for the last seasons; kick-off times (CET).
Output data/eurocups_hist.json = {"seasons": {"1967-68": {"ucl": [row, …]}}, "clubs": {name: [label, country]}}
with the same match rows as fetch_eurocups.py plus an optional 13th field, the tie winner's name (engsoccerdata).
Run by hand (python3 scripts/fetch_euro_history.py <engsoccerdata dir> <openfootball dir>): history does not change.
"""
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'data/eurocups_hist.json'
FIRST_WIKI = 2025                              # seasons from 2025/26 come from Wikipedia (fetch_eurocups.py)
ESD_LAST = 2010                                # engsoccerdata up to 2010/11, openfootball from 2011/12

# Ukrainian clubs under the names the two sources use → the English names in data/teams.json, so build.py links them
UA = {'Dinamo Kiev': 'Dynamo Kyiv', 'Dynamo Kyiv': 'Dynamo Kyiv', 'Dnepr Dnepropetrovsk': 'Dnipro', 'Metalist Kharkiv': 'Metalist Kharkiv',
      'Shakhtar Donetsk': 'Shakhtar Donetsk', 'FK Shakhtar Donetsk': 'Shakhtar Donetsk', 'Tavriya Simferopol': 'Tavriya Simferopol',
      'Zorya Voroshilovgrad': 'Zorya Luhansk', 'Zorya Lugansk': 'Zorya Luhansk', 'FK Oleksandriya': 'Oleksandriya',
      'Kryvbas Kryvyi Rih': 'Kryvbas', 'Polissya Zhytomyr': 'Polissya Zhytomyr', 'SK Dnipro-1': 'SC Dnipro-1'}

ESD_STAGE = {'prelim': 'pr', 'PrelimF': 'pr', 'Q-1': 'q1', 'Q-2': 'q2', 'Q-3': 'q3', 'Q-PO': 'po', 'Round1': 'r1', '1': 'r1',
             'Round2': 'r2', 'R16': 'r16', 'QF': 'qf', 'SF': 'sf', 'final': 'f'}


def esd(path, clubs):
    seasons = {}
    for r in csv.DictReader(open(path, encoding='utf-8')):
        y = int(r['Season'])
        if y > ESD_LAST:
            continue
        rd = r['round']
        g = re.match(r'Group([A-H])(-prelim|-inter)?$', rd)
        st = ('h' if g.group(2) == '-inter' else 'g') + g.group(1) if g else ESD_STAGE.get(rd)
        if not st:
            print('unknown round', rd)
            continue
        num = lambda x: None if x in ('', 'NA') else int(x)
        gh, ga = num(r['hgoal']), num(r['vgoal'])
        aet = r['aet'] not in ('', 'NA')
        if aet and r['aethgoal'] not in ('', 'NA'):
            gh, ga = num(r['aethgoal']), num(r['aetvgoal'])
        ph = pa = None
        m = re.match(r'(\d+)\s*-\s*(\d+)', r['pens'].strip())
        if m:
            ph, pa = int(m.group(1)), int(m.group(2))
        win = r['tiewinner'] if r['tiewinner'] not in ('', 'NA') else ''
        h, a = r['home'], r['visitor']
        for t, cc in ((h, r['hcountry']), (a, r['vcountry'])):
            clubs.setdefault(t, [UA.get(t, t), cc if cc != 'NA' else ''])
        key = f'{y}-{str(y + 1)[2:]}'
        row = [r['Date'], '', st, h, a, gh, ga, ph, pa, [], [], aet, win]
        if r['pens'] == 'coin toss':
            row.append('coin')
        seasons.setdefault(key, {}).setdefault('ucl', []).append(row)
    return seasons


MON = {m: i for i, m in enumerate(['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'], 1)}
LINE = re.compile(r'^\s*(?:(\d\d[:.]\d\d)\s+)?(.+?)\s+\(([A-Z]{3})\)\s+v\s+(.+?)\s+\(([A-Z]{3})\)\s+(.*?)\s*$')
FILES = {'cl.txt': 'ucl', 'clq.txt': 'ucl', 'el.txt': 'uel', 'elq.txt': 'uel', 'conf.txt': 'uecl', 'confq.txt': 'uecl'}


def stage(head, md, qual, letter_free):
    h = head.replace('Finals, ', '')
    g = re.match(r'(?:Group|Gruppe)\s+([A-L])$', h)
    if g:
        return 'g' + g.group(1)
    if h == 'Group':
        return letter_free                          # 2023/24 has no letters: groups found later from who played whom
    if h in ('League', 'League phase'):
        return f'md{md}' if md else 'md?'             # 2024/25 EL and UECL: no matchday lines, counted per club below
    if h in ('Playoffs', 'Play-offs'):
        return 'po' if qual else 'kpo'
    r = re.match(r'(?:Round (\d)|(\d)\. Round)$', h)
    if r:
        return f'q{r.group(1) or r.group(2)}'
    return {'Sechzehntelfinale': 'r32', 'Round of 32': 'r32', 'Round of 16': 'r16', 'Achtelfinale': 'r16', 'Quarterfinals': 'qf',
            'Viertelfinale': 'qf', 'Semifinals': 'sf', 'Halbfinale': 'sf', 'Final': 'f', 'Finale': 'f'}.get(h)


def score(s):
    """«3-1 (2-0)», «4-1 a.e.t. (3-1, 1-0)», «4-3 pen. 1-0 a.e.t. (1-0, 1-0)» → (gh, ga, ph, pa, aet)."""
    m = re.match(r'(\d+)-(\d+) pen\.\s+(\d+)-(\d+)', s)
    if m:
        return int(m.group(3)), int(m.group(4)), int(m.group(1)), int(m.group(2)), True
    m = re.match(r'(\d+)-(\d+)', s)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), None, None, 'a.e.t' in s


def openfootball(root, clubs):
    seasons = {}
    for d in sorted(Path(root).iterdir()):
        if not re.match(r'^\d{4}-\d\d$', d.name) or int(d.name[:4]) >= FIRST_WIKI:
            continue
        for fn, code in FILES.items():
            p = d / fn
            if not p.exists():
                continue
            qual = fn.endswith('q.txt')
            y0 = int(d.name[:4])
            head, md, day_ = '', 0, None
            rows = []
            for ln in p.read_text(encoding='utf-8').splitlines():
                if ln.startswith('▪'):
                    head = ln[1:].strip()
                    mm = re.search(r',\s*(?:Matchday|Spieltag)\s*(\d+)', head)
                    md = int(mm.group(1)) if mm else 0
                    head = re.sub(r',\s*(?:Matchday|Spieltag).*$', '', head).strip()
                    continue
                dm = re.match(r'^\s+(?:[A-Z][a-z]{2})\s+([A-Z][a-z]{2})\s+(\d{1,2})(?:\s+(\d{4}))?\s*$', ln)
                if dm:                                   # files go group by group, so dates jump back: the year comes from the season
                    day_ = (MON[dm.group(1)], int(dm.group(2)), int(dm.group(3)) if dm.group(3) else None)
                    continue
                m = LINE.match(ln)
                if not m or not day_:
                    continue
                tm, h, hc, a, ac, rest = m.groups()
                sc = score(rest)
                st = stage(head, md, qual, 'g?')
                if not st:
                    print('unknown stage', d.name, fn, head)
                    continue
                for t, cc in ((h.strip(), hc), (a.strip(), ac)):
                    clubs.setdefault(t, [UA.get(t, t), cc])
                gh, ga, ph, pa, aet = sc if sc else (None, None, None, None, False)
                mo, dd, yy = day_
                if not yy:
                    yy = y0 if mo >= 7 or (mo == 6 and st[0] in 'qp') else y0 + 1
                rows.append([date(yy, mo, dd).isoformat(), (tm or '').replace('.', ':'), st, h.strip(), a.strip(), gh, ga, ph, pa, [], [], aet])
            # groups without letters: connected clubs of the group stage, lettered by first appearance
            loose = [r for r in rows if r[2] == 'g?']
            if loose:
                comp = {}
                for r in loose:
                    for t in (r[3], r[4]):
                        comp.setdefault(t, {t})
                    s_ = comp[r[3]] | comp[r[4]]
                    for t in s_:
                        comp[t] = s_
                order = []
                for r in loose:
                    k = frozenset(comp[r[3]])
                    if k not in order:
                        order.append(k)
                for r in loose:
                    r[2] = 'g' + 'ABCDEFGHIJKL'[order.index(frozenset(comp[r[3]]))]
            loose = sorted((r for r in rows if r[2] == 'md?'), key=lambda r: (r[0], r[1]))
            n_ = {}
            for r in loose:
                k = max(n_.get(r[3], 0), n_.get(r[4], 0)) + 1
                n_[r[3]] = n_[r[4]] = k
                r[2] = f'md{k}'
            key = d.name
            seasons.setdefault(key, {}).setdefault(code, []).extend(rows)
    return seasons


def main():
    esd_dir, of_dir = sys.argv[1], sys.argv[2]
    clubs = {}
    seasons = esd(Path(esd_dir) / 'data-raw/champs.csv', clubs)
    for k, v in openfootball(of_dir, clubs).items():
        for code, rows in v.items():
            seasons.setdefault(k, {}).setdefault(code, []).extend(rows)
    for v in seasons.values():
        for code in v:
            v[code].sort(key=lambda r: (r[0], r[1], r[3]))
    OUT.write_text(json.dumps({'seasons': dict(sorted(seasons.items())), 'clubs': clubs}, ensure_ascii=False, separators=(',', ':')))
    n = sum(len(x) for v in seasons.values() for x in v.values())
    print(f'history: {len(seasons)} seasons, {n} matches, {len(clubs)} clubs → {OUT.name} ({OUT.stat().st_size // 1024} KB)')


if __name__ == '__main__':
    main()
