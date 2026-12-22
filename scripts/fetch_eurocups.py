"""European club cups from English Wikipedia (owner 21.12: Champions League, Europa League, Conference League).

Wikipedia's season articles keep every match as a «Football box» (date, CET kick-off, both clubs as links to their
articles, score, penalties, scorers with minutes, stadium). We read the wikitext of each phase article through the
MediaWiki API (text CC BY-SA: credited on every page that uses it) and keep only facts:
  data/eurocups.json = {"updated", "seasons": {"2026-27": {"ucl": [match, …], "uel": […], "uecl": […]}}, "clubs": {wiki title: [label, country]}}
  match = [date, time_cet, stage, home_wiki, away_wiki, gh, ga, pen_h, pen_a, goals_h, goals_a, aet]
  goals = [[scorer label, minute text, kind, enwiki article]] with kind '' | 'pen' | 'og' (an own goal sits on the side it counted for)
Unplayed matches have gh = ga = None. Club titles are matched to our clubs by build.py (teams' «wiki» field).
Run: python3 scripts/fetch_eurocups.py [season …]   (default: the current season and the one before)
"""
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'data/eurocups.json'
UA = {'User-Agent': 'WhatIfSpot/1.0 (https://whatif-sport.com; football statistics)'}
COMPS = {'ucl': 'UEFA Champions League', 'uel': 'UEFA Europa League', 'uecl': 'UEFA Conference League'}
PHASES = ['qualifying phase and play-off round', 'qualifying (first and second round matches)', 'qualifying (third and play-off round matches)',
          'league phase', 'knockout phase']      # UECL splits its qualifying into two articles
STAGE_UK = [  # heading text (lower case, startswith) → our stage code
    ('knockout phase play-off', 'kpo'), ('knockout round play-off', 'kpo'),
    ('first qualifying', 'q1'), ('second qualifying', 'q2'), ('third qualifying', 'q3'), ('play-off', 'po'), ('playoff', 'po'),
    ('matchday', 'md'), ('round of 16', 'r16'), ('quarter', 'qf'), ('semi', 'sf'), ('final', 'f'),
    # older cups (UEFA Cup, Cup Winners' Cup, Fairs Cup, 1955–2009)
    ('preliminary', 'pr'), ('qualifying round', 'q1'), ('first round', 'r1'), ('second round', 'r2'), ('third round', 'r3'),
    ('fourth round', 'r4'), ('round of 32', 'r32'), ('eighth-final', 'r16'), ('eighthfinal', 'r16'),
    ('round of 128', 'r128'), ('round of 64', 'r64'),       # Ukrainian Cup
]


def club_id(title, label):
    """Our id for a club that has no page of its own yet: a latin slug of its Wikipedia label («PSV Eindhoven» → psv-eindhoven).
    build.py and fetch_crests.py use the same function, so crest files and badges line up."""
    import unicodedata
    t = unicodedata.normalize('NFKD', label or title).encode('ascii', 'ignore').decode().lower()
    t = re.sub(r'\(.*?\)', '', t)
    return 'eu-' + re.sub(r'[^a-z0-9]+', '-', t).strip('-')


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
    # action=raw: the plain wikitext, much lighter for Wikimedia than the API (and not rate-limited the same way)
    for _hop in range(3):                     # follow «#REDIRECT [[…]]» (the qualifying articles were renamed)
        try:
            w = get('https://en.wikipedia.org/w/index.php?' + urllib.parse.urlencode({'title': title, 'action': 'raw'})).decode('utf-8')
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                return ''
            raise
        r = re.match(r'\s*#REDIRECT\s*\[\[([^\]|#]+)', w, re.I)
        if not r:
            return w
        title = r.group(1).strip()
    return ''


def field(box, key):
    m = re.search(r'^\|\s*' + key + r'\s*=(.*?)(?=^\|\s*\w+\s*=|\Z)', box, re.S | re.M)
    return m.group(1).strip() if m else ''


LABELS = {}                     # «Monaco» → «AS Monaco FC»: Wikipedia links a club only at its first mention on a page


def team(txt):
    cc = re.search(r'\{\{fbaicon\|(\w+)', txt)
    cc = cc.group(1) if cc else ''
    # skip division tags like «([[Vyscha Liha|PL]])» or «(2L)» before the club (Ukrainian Cup articles)
    ms_ = [x for x in re.finditer(r'\[\[([^|\]]+)(?:\|([^\]]+))?\]\]', txt)
           if not re.search(r'Liha|League|Amateur|Football Championship', x.group(1)) and not x.group(1).startswith(('File:', 'Image:'))]
    m = ms_[0] if ms_ else None
    if m:
        title, label = m.group(1).strip(), (m.group(2) or m.group(1)).strip()
        LABELS[(label, cc)] = title
        return title, label, cc
    label = re.sub(r'\{\{.*?\}\}|<ref.*?(</ref>|/>)|\'\'+', '', txt, flags=re.S).strip()
    title = LABELS.get((label, cc)) or next((t for (l, c), t in LABELS.items() if l == label), None)
    return (title, label, cc) if title else (None, None, None)


def goals(txt):
    out = []
    # one scorer a line: «*[[X]] {{goal|…}}», older articles also «[[X]] {{goal|…}}<br />[[Y]] …» without the star
    for line in re.split(r'\n|<br\s*/?>', txt):
        line = line.strip().lstrip('*').strip()
        if '{{goal' not in line.lower():
            continue
        who = re.search(r'\[\[([^|\]]+)(?:\|([^\]]+))?\]\]', line)
        name = (who.group(2) or who.group(1)).strip() if who else re.sub(r'\{\{.*?\}\}', '', line).strip()
        art = who.group(1).strip() if who else ''          # the player's article, for his Ukrainian name (fetch_euro_names.py)
        for g in re.findall(r'\{\{[Gg]oal\|([^}]*)\}\}', line):
            parts = [p.strip() for p in g.split('|')]
            # {{goal|21}} · {{goal|20||22}} (two goals) · {{goal|45+2|pen}} · {{goal|60|o.g.}}
            i = 0
            while i < len(parts):
                mi = parts[i]
                kind = parts[i + 1] if i + 1 < len(parts) else ''
                if mi and re.match(r'^\d', mi):
                    k = 'pen' if kind.startswith('pen') else 'og' if kind.startswith('o') else ''
                    out.append([name, mi, k, art])
                i += 2
    return out


def score(txt):
    t = re.sub(r'<ref.*?(</ref>|/>)', '', txt, flags=re.S)
    t = re.sub(r'&(?:ndash|mdash|minus);|\{\{(?:ndash|snd|spaced ndash)\}\}', '-', t)      # older articles write «3&ndash;1»
    m = re.search(r'(\d+)\s*[–\-−—]\s*(\d+)', t)
    if not m:
        return None, None, False
    return int(m.group(1)), int(m.group(2)), 'a.e.t' in t or 'aet' in t.lower()


MONTHS = {m: i for i, m in enumerate(['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
                                         'November', 'December'], 1)}


def stage_of(heading):
    h = heading.lower()
    g = re.match(r'group ([a-l])$', h.strip())
    if g:
        return 'g' + g.group(1).upper()
    for k, v in STAGE_UK:
        if h.startswith(k) or (k in h and v in ('po', 'kpo', 'r16', 'qf', 'sf')):
            if v == 'md':
                n = re.search(r'\d+', h)
                return f'md{n.group(0)}' if n else 'md'
            return v
    return ''


def infobox_match(w):
    """A final article without a Football box: its «Infobox football match» (team1, team1score, team2, team2score, date)."""
    m = re.search(r'\{\{\s*Infobox football match(.*?)\n\}\}', w, re.S | re.I)
    if not m:
        return None
    box = m.group(1)
    f = lambda k: (re.search(r'^\|\s*' + k + r'\s*=(.*)$', box, re.M) or [None, ''])[1].strip()
    t1, t2 = team(f('team1')), team(f('team2'))
    s1, s2 = re.match(r'^\d+', f('team1score')), re.match(r'^\d+', f('team2score'))
    if not t1[0] or not t2[0] or not s1 or not s2:
        return None
    t_ = re.sub(r'\[\[|\]\]', '', f('date'))
    d = re.search(r'(\d{1,2})\s+([A-Z][a-z]+)\s+(\d{4})', t_) or re.search(r'([A-Z][a-z]+)\s+(\d{1,2}),?\s+(\d{4})', t_)
    if not d:
        return None
    a_, b_, y_ = d.groups()
    dd_, mo_ = (a_, b_) if a_.isdigit() else (b_, a_)
    if mo_ not in MONTHS:
        return None
    p1 = re.search(r'\d+', f('team1penalties') or f('penalties1') or '')
    p2 = re.search(r'\d+', f('team2penalties') or f('penalties2') or '')
    aet = bool(re.search(r'a\.?e\.?t|extra time', f('team1score') + f('team2score') + f('details'), re.I))
    row = [f'{int(y_):04d}-{MONTHS[mo_]:02d}-{int(dd_):02d}', '', 'f', t1[0], t2[0], int(s1.group()), int(s2.group()),
           int(p1.group()) if p1 and p2 else None, int(p2.group()) if p1 and p2 else None, [], [], aet]
    return {'m': row, 'c': {t1[0]: [t1[1], t1[2]], t2[0]: [t2[1], t2[2]]}}


def parse(w):
    out = []
    pos = 0
    heads = [(m.start(), m.group(1).strip()) for m in re.finditer(r'\n=+\s*([^=\n]+?)\s*=+', w)]
    # «{{#invoke:Football box|main …}}» (league phase) and the older «{{Football box …}}» (qualifying, knockouts)
    # a box runs from its «{{Football box» to the next box or heading: nested templates (refn, plainlist) end with «}}» too
    for t_, l_ in re.findall(r'\[\[([^|\]]+)\|([^\]]+)\]\]\s*\{\{fbaicon', w):
        LABELS.setdefault((l_.strip(), ''), t_.strip())
    starts = [m.start() for m in re.finditer(r'\{\{\s*(?:#invoke:\s*)?Football ?box', w, re.I)]
    stops = sorted(set(starts + [p for p, _h in heads] + [len(w)]))
    for st in starts:
        en = next(x for x in stops if x > st)
        box = w[st:en].split('\n', 1)[1] if '\n' in w[st:en] else ''
        m = type('M', (), {'start': lambda self, _s=st: _s})()
        stage = ''
        for p, h in heads:
            if p < m.start():
                s = stage_of(h)
                if s:
                    stage = s
            else:
                break
        d = re.search(r'\{\{Start date\|(\d{4})\|(\d{1,2})\|(\d{1,2})', field(box, 'date'))
        if d:
            dd = f'{int(d.group(1)):04d}-{int(d.group(2)):02d}-{int(d.group(3)):02d}'
        elif re.search(r'(\d{4})-(\d{2})-(\d{2})', field(box, 'date')):          # «1998-05-31»
            d = re.search(r'(\d{4})-(\d{2})-(\d{2})', field(box, 'date'))
            dd = f'{d.group(1)}-{d.group(2)}-{d.group(3)}'
        else:                                    # older articles: «14 September 1975» or «September 14, 1975»
            t_ = re.sub(r'\[\[|\]\]', '', field(box, 'date'))
            d = re.search(r'(\d{1,2})\s+([A-Z][a-z]+)\s+(\d{4})', t_) or re.search(r'([A-Z][a-z]+)\s+(\d{1,2}),?\s+(\d{4})', t_)
            if not d:
                continue
            a_, b_, y_ = d.groups()
            dd_, mo_ = (a_, b_) if a_.isdigit() else (b_, a_)
            if mo_ not in MONTHS:
                continue
            dd = f'{int(y_):04d}-{MONTHS[mo_]:02d}-{int(dd_):02d}'
        tm = re.match(r'\s*(\d{1,2}:\d{2})', re.sub(r'&nbsp;', ' ', field(box, 'time')))
        h_w, h_l, h_c = team(field(box, 'team1'))
        a_w, a_l, a_c = team(field(box, 'team2'))
        if not h_w or not a_w:
            continue
        gh, ga, aet = score(field(box, 'score'))
        aet = aet or field(box, 'aet').lower().startswith('y')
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
            for ph in PHASES + ['final']:
                title = f'{y + 1} {comp} final' if ph == 'final' else f'{season_label(y)} {comp} {ph}'
                try:
                    w = wikitext(title)
                except Exception as ex:
                    print(f'{title}: {ex}')
                    continue
                xs = parse(w)
                print(f'  {title}: {len(w)} chars, {len(xs)} matches')
                for x in xs:
                    if ph == 'final' and not x['m'][2]:
                        x['m'][2] = 'f'
                    k = (x['m'][0], x['m'][3], x['m'][4])
                    if k in seen:
                        continue
                    seen.add(k)
                    ms.append(x['m'])
                    for t, v in x['c'].items():
                        old = data['clubs'].get(t)
                        if not old or (not old[1] and v[1]):      # keep the first label, fill the country when it shows up
                            data['clubs'][t] = [old[0] if old else v[0], v[1] or (old[1] if old else '')]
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
