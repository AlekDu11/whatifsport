"""Top scorers of every UPL season before 2015/16 (from 2015/16 match reports give every goal) from English Wikipedia.

The season articles («1992–93 Vyshcha Liha», «2008–09 Ukrainian Premier League») have a «Top goal scorers» table:
player link, club link, goals and sometimes «(penalties)». Output data/upl_scorers_wiki.json =
{"seasons": {"1992-93": [[player article, player label, club article, goals, pens or null], …]}}.
Ukrainian names come from data/euro_names.json (fetch_euro_names.py reads this file too).
Run by hand or in the «Euro history» workflow: python3 scripts/fetch_upl_scorers.py [--force]
"""
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_eurocups as fe  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'data/upl_scorers_wiki.json'
LINK = re.compile(r'\[\[([^\]|#]+)(?:\|([^\]]+))?\]\]')


def titles(y):
    if y == 1991:
        return ['1992 Vyshcha Liha', '1992 Ukrainian Top League']
    L = f'{y}–{str(y + 1)[2:]}'
    return [f'{L} Vyshcha Liha', f'{L} Ukrainian Premier League', f'{L} Ukrainian Top League']


def is_club(t):
    return bool(re.search(r'\b(FC|SC|FK|MFC|NK|SK|PFC|FSC|Football Club)\b|Kyiv|Donetsk|Dnipro|Kharkiv|Odesa|Lviv|Luhansk|Zaporizh|'
                          r'Simferopol|Poltava|Mykolaiv|Rivne|Lutsk|Ternopil|Kryvyi|Mariupol|Uzhhorod|Chernihiv|Kremenchuk|Vinnytsia|'
                          r'Ivano-Frankivsk|Sevastopol|Alchevsk|Okhtyrka|Boryspil|Shepetivka|Cherkasy|Oleksandriya|Zhytomyr|Kovalivka|Kropyvnytskyi', t))


def parse(w):
    m = re.search(r'^==+\s*(?:Top\s*(?:goal)?\s*scorers?|Top goalscorers|Goalscorers|Scorers|Leading goalscorers)\s*==+\s*$', w, re.M | re.I)
    if not m:
        return []
    sec = w[m.end():]
    nxt = re.search(r'^==[^=]', sec, re.M)
    sec = sec[:nxt.start()] if nxt else sec
    sec = re.sub(r'<ref.*?(</ref>|/>)', '', sec, flags=re.S)
    out = []
    for row in re.split(r'^\|-.*$', sec, flags=re.M):
        links = [(a.strip(), (b or a).strip()) for a, b in LINK.findall(row) if not a.startswith(('File:', 'Image:'))]
        sn = re.search(r'\{\{\s*sortname\s*\|([^|}]+)\|([^|}]+)(?:\|([^|}]+))?', row)
        player = None
        if sn:
            player = ((sn.group(3) or f'{sn.group(1)} {sn.group(2)}').strip(), f'{sn.group(1)} {sn.group(2)}'.strip())
        clubs = [l for l in links if is_club(l[0])]
        people = [l for l in links if not is_club(l[0])]
        if not player and people:
            player = people[0]
        if not player or not clubs:
            continue
        cells = [c.strip() for c in re.split(r'\n\||\|\|', row)]
        goals = pens = None
        pi = next((i for i, c in enumerate(cells) if player[0] in c or (sn and 'sortname' in c.lower())), 0)
        for c in cells[pi + 1:]:                         # the goals cell comes after the player (the rank cell before)
            c2 = re.sub(r'^(?:\s*(?:align|style|rowspan|colspan)\s*=\s*"?[^|"]*"?\s*)+\|', '', c).strip()
            c2 = re.sub(r'\{\{\s*(?:center|nowrap|centre)\s*\|([^}]*)\}\}', r'\1', c2).strip()
            g = re.match(r"^'*(\d{1,2})'*\s*(?:\((\d{1,2})\))?\s*$", c2)
            if g:
                goals, pens = int(g.group(1)), (int(g.group(2)) if g.group(2) else None)
                break
        if goals is None or goals > 60:
            continue
        out.append([player[0], player[1], clubs[0][0], goals, pens])
    out.sort(key=lambda r: -r[3])
    # a table that is not the season's scorers (hat-tricks, «players of the round»): too short or too few goals
    if len(out) < 5 or out[0][3] < 7:
        return []
    return out


def main():
    force = '--force' in sys.argv
    data = json.loads(OUT.read_text()) if OUT.exists() else {'seasons': {}}
    for y in range(1991, 2015):                      # 1991 = the spring 1992 season, then 1992-93 …
        key = '1992' if y == 1991 else f'{y}-{str(y + 1)[2:]}'
        if data['seasons'].get(key) and not force:
            continue
        rows = []
        for t in titles(y):
            try:
                w = fe.wikitext(t)
            except Exception as ex:
                print(f'  {t}: {ex}')
                time.sleep(10)
                continue
            time.sleep(2)
            if w:
                rows = parse(w)
                if rows:
                    break
        print(f'{key}: {len(rows)} scorers' + (f', top {rows[0][1]} {rows[0][3]}' if rows else ''))
        if rows:
            data['seasons'][key] = rows
        OUT.write_text(json.dumps(data, ensure_ascii=False, indent=0))


if __name__ == '__main__':
    main()
