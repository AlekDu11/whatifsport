"""European club cups from English Wikipedia (owner 21.12: Champions League, Europa League, Conference League).

Wikipedia's season articles keep every match as a «Football box» (date, CET kick-off, both clubs as links to their
articles, score, penalties, scorers with minutes, stadium). We read the wikitext of each phase article through the
MediaWiki API (text CC BY-SA: credited on every page that uses it) and keep only facts:
  data/eurocups.json = {"updated", "seasons": {"2026-27": {"ucl": [match, …], "uel": […], "uecl": […]}}, "clubs": {wiki title: [label, country]}}
  match = [date, time_cet, stage, home_wiki, away_wiki, gh, ga, pen_h, pen_a, goals_h, goals_a, aet]
  goals = [[scorer label, minute text, kind]] with kind '' | 'pen' | 'og' (an own goal sits on the side it counted for)
Unplayed matches have gh = ga = None. Club titles are matched to our clubs by build.py (teams' «wiki» field).
Run: python3 scripts/fetch_eurocups.py [season …]   (default: the current season and the one before)
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'data/eurocups.json'
UA = {'User-Agent': 'WhatIfSpot/1.0 (https://whatif-sport.com; football statistics)'}
COMPS = {'ucl': 'UEFA Champions League', 'uel': 'UEFA Europa League', 'uecl': 'UEFA Conference League'}
PHASES = ['qualifying phase and play-off round', 'league phase', 'knockout phase']
STAGE_UK = [  # heading text (lower case, startswith) → our stage code
    ('first qualifying', 'q1'), ('second qualifying', 'q2'), ('third qualifying', 'q3'), ('play-off', 'po'), ('playoff', 'po'),
    ('matchday', 'md'), ('knockout phase play-off', 'kpo'), ('round of 16', 'r16'), ('quarter', 'qf'), ('semi', 'sf'), ('final', 'f'),
]


def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
                return r.read()
        except Exception as ex:
            if i == tries - 1:
                raise
            time.sleep((30 if '429' in str(ex) else 4) * (i + 1))


def wikitext(title):
    q = urllib.parse.urlencode({'action': 'parse', 'page': title, 'prop': 'wikitext', 'format': 'json', 'formatversion': 2, 'redirects': 1})
    j = json.loads(get('https://en.wikipedia.org/w/api.php?' + q))
    return (j.get('parse') or {}).get('wikitext', '')


def field(box, key):
    m = re.search(r'^\|\s*' + key + r'\s*=(.*?)(?=^\|\s*\w+\s*=|\Z)', box, re.S | re.M)
    return m.group(1).strip() if m else ''


def team(txt):
    m = re.search(r'\[\[([^|\]]+)(?:\|([^\]]+))?\]\]', txt)
    if not m:
        return None, None, None
    cc = re.search(r'\{\{fbaicon\|(\w+)', txt)
    return m.group(1).strip(), (m.group(2) or m.group(1)).strip(), cc.group(1) if cc else ''


def goals(txt):
    out = []
    for line in re.findall(r'^\*(.*)$', txt, re.M):
        who = re.search(r'\[\[(?:[^|\]]+\|)?([^\]]+)\]\]', line)
        name = who.group(1).strip() if who else re.sub(r'\{\{.*?\}\}', '', line).strip()
        for g in re.findall(r'\{\{goal\|([^}]*)\}\}', line):
            parts = [p.strip() for p in g.split('|')]
            # {{goal|21}} · {{goal|20||22}} (two goals) · {{goal|45+2|pen}} · {{goal|60|o.g.}}
            i = 0
            while i < len(parts):
                mi = parts[i]
                kind = parts[i + 1] if i + 1 < len(parts) else ''
                if mi and re.match(r'^\d', mi):
                    k = 'pen' if kind.startswith('pen') else 'og' if kind.startswith('o') else ''
                    out.append([name, mi, k])
                i += 2
    return out


def score(txt):
    t = re.sub(r'<ref.*?(</ref>|/>)', '', txt, flags=re.S)
    m = re.search(r'(\d+)\s*[–\-−—]\s*(\d+)', t)
    if not m:
        return None, None, False
    return int(m.group(1)), int(m.group(2)), 'a.e.t' in t or 'aet' in t.lower()


def stage_of(heading):
    h = heading.lower()
    for k, v in STAGE_UK:
        if h.startswith(k) or (k in h and v in ('po', 'kpo', 'r16', 'qf', 'sf')):
            if v == 'md':
                n = re.search(r'\d+', h)
                return f'md{n.group(0)}' if n else 'md'
            return v
    return ''


def parse(w):
    out = []
    pos = 0
    heads = [(m.start(), m.group(1).strip()) for m in re.finditer(r'\n=+\s*([^=\n]+?)\s*=+', w)]
    for m in re.finditer(r'\{\{#invoke:Football box\|main(.*?)\n\}\}', w, re.S):
        box = m.group(1)
        stage = ''
        for p, h in heads:
            if p < m.start():
                s = stage_of(h)
                if s:
                    stage = s
            else:
                break
        d = re.search(r'\{\{Start date\|(\d{4})\|(\d{1,2})\|(\d{1,2})', field(box, 'date'))
        if not d:
            continue
        dd = f'{int(d.group(1)):04d}-{int(d.group(2)):02d}-{int(d.group(3)):02d}'
        tm = re.match(r'\s*(\d{1,2}:\d{2})', re.sub(r'&nbsp;', ' ', field(box, 'time')))
        h_w, h_l, h_c = team(field(box, 'team1'))
        a_w, a_l, a_c = team(field(box, 'team2'))
        if not h_w or not a_w:
            continue
        gh, ga, aet = score(field(box, 'score'))
        if gh is not None and dd > date.today().isoformat():
            gh = ga = None                       # a date in the future never has a real score
        ph = pa = None
        ps = re.search(r'(\d+)\s*[–\-−—]\s*(\d+)', field(box, 'penaltyscore'))
        if ps:
            ph, pa = int(ps.group(1)), int(ps.group(2))
        out.append({'m': [dd, tm.group(1) if tm else '', stage, h_w, a_w, gh, ga, ph, pa,
                          goals(field(box, 'goals1')) if gh is not None else [], goals(field(box, 'goals2')) if gh is not None else [], aet],
                    'c': {h_w: [h_l, h_c], a_w: [a_l, a_c]}})
    return out


def season_label(y):
    return f'{y}–{str(y + 1)[2:]}'


def main():
    today = date.today()
    cur = today.year if today.month >= 7 else today.year - 1
    seasons = [int(a[:4]) for a in sys.argv[1:] if re.match(r'^\d{4}', a)] or [cur - 1, cur]
    data = json.loads(OUT.read_text()) if OUT.exists() else {'seasons': {}, 'clubs': {}}
    for y in seasons:
        key = f'{y}-{str(y + 1)[2:]}'
        got = {}
        for code, comp in COMPS.items():
            ms, seen = [], set()
            for ph in PHASES:
                title = f'{season_label(y)} {comp} {ph}'
                try:
                    w = wikitext(title)
                except Exception as ex:
                    print(f'{title}: {ex}')
                    continue
                xs = parse(w)
                print(f'  {title}: {len(w)} chars, {len(xs)} matches')
                for x in xs:
                    k = (x['m'][0], x['m'][3], x['m'][4])
                    if k in seen:
                        continue
                    seen.add(k)
                    ms.append(x['m'])
                    for t, v in x['c'].items():
                        data['clubs'].setdefault(t, v)
                time.sleep(1)
            if ms:
                got[code] = sorted(ms)
            played = sum(1 for m in ms if m[5] is not None)
            print(f'{key} {code}: {len(ms)} matches, {played} played')
        if got:
            data['seasons'][key] = got
    data['updated'] = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')))


if __name__ == '__main__':
    main()
