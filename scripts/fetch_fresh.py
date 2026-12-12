"""Add matches played after the archive (data/matches.json) from API-Football — free plan, 100 requests/day.

Usage:  APIFOOTBALL_KEY=... python3 scripts/fetch_fresh.py            (daily update: current seasons only)
        APIFOOTBALL_KEY=... python3 scripts/fetch_fresh.py --backfill (first run: every season since the archive ends)
Stdlib only. Typical cost: 4–8 requests a run (one per competition and season).

Writes data/fresh.json  {"matches": [[date, home, away, gh, ga, comp], ...], "updated": "..."}
       data/unmatched.json — Ukrainian clubs the API names that teams.json does not know yet (add them by hand).
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = 'https://v3.football.api-sports.io'
KEY = os.environ.get('APIFOOTBALL_KEY', '')
# API-Football league ids are looked up once by name and cached in data/api_config.json
WANT = {'upl': ('Premier League', 'Ukraine'), 'ucl': ('UEFA Champions League', 'World'),
        'uel': ('UEFA Europa League', 'World'), 'uecl': ('UEFA Europa Conference League', 'World')}
DONE = {'FT', 'AET', 'PEN'}
used = 0


def get(path):
    global used
    used += 1
    req = urllib.request.Request(API + path, headers={'x-apisports-key': KEY})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    if data.get('errors'):
        raise SystemExit(f'API error on {path}: {data["errors"]}')
    return data['response']


def league_ids():
    p = ROOT / 'data/api_config.json'
    cfg = json.loads(p.read_text()) if p.exists() else {}
    for comp, (name, country) in WANT.items():
        if comp in cfg:
            continue
        res = get(f'/leagues?name={urllib.parse.quote(name)}&country={urllib.parse.quote(country)}')
        if not res:
            print(f'! league not found: {name} / {country}')
            continue
        cfg[comp] = res[0]['league']['id']
    p.write_text(json.dumps(cfg, indent=1))
    return cfg


def norm(s):
    return ''.join(ch for ch in s.lower() if ch.isalnum())


def main(backfill):
    if not KEY:
        raise SystemExit('Set APIFOOTBALL_KEY (GitHub secret) first.')
    teams = json.loads((ROOT / 'data/teams.json').read_text())
    by_name = {}
    for t in teams:
        for n in [t['en'], t['uk']] + t.get('api_names', []) + [i.rsplit(' (', 1)[0] for i in t['idents']]:
            by_name[norm(n)] = t['id']
    archive = json.loads((ROOT / 'data/matches.json').read_text())
    since = archive['last_match']
    fp = ROOT / 'data/fresh.json'
    fresh = json.loads(fp.read_text()) if fp.exists() else {'matches': [], 'foreign': {}}
    foreign = fresh.setdefault('foreign', {})
    fkey = {(v[0], v[1]): k for k, v in {**archive['foreign'], **foreign}.items()}
    unmatched = {}

    today = date.today()
    cur = today.year if today.month >= 7 else today.year - 1
    first = int(since[:4]) if int(since[5:7]) >= 7 else int(since[:4]) - 1
    seasons = range(first, cur + 1) if backfill else [cur]
    ids = league_ids()
    seen = {(m[0], m[1], m[2]) for m in fresh['matches']}
    added = 0
    for comp, lid in ids.items():
        for season in seasons:
            for fx in get(f'/fixtures?league={lid}&season={season}'):
                if fx['fixture']['status']['short'] not in DONE:
                    continue
                d = fx['fixture']['date'][:10]
                if d <= since:
                    continue
                side = []
                for k in ('home', 'away'):
                    tm = fx['teams'][k]
                    tid = by_name.get(norm(tm['name']))
                    if not tid and comp == 'upl':
                        unmatched[tm['name']] = tm['id']
                    side.append(tid or tm['name'])
                if comp != 'upl' and not any(s in {t['id'] for t in teams} for s in side):
                    continue                                   # European cup match without a Ukrainian club
                if comp == 'upl' and not all(s in {t['id'] for t in teams} for s in side):
                    continue                                   # wait until the club is added to teams.json
                for i, s in enumerate(side):
                    if s not in {t['id'] for t in teams}:      # foreign opponent
                        ctry = ''                              # the API gives no club country for cup ties
                        key = (s, ctry)
                        if key not in fkey:
                            fid = f'x{len(foreign) + 1}'
                            foreign[fid] = [s, ctry]
                            fkey[key] = fid
                        side[i] = fkey[key]
                gh, ga = fx['goals']['home'], fx['goals']['away']
                if gh is None or ga is None:
                    continue
                row = [d, side[0], side[1], int(gh), int(ga), comp]
                if (d, row[1], row[2]) not in seen:
                    fresh['matches'].append(row)
                    seen.add((d, row[1], row[2]))
                    added += 1
    fresh['matches'].sort()
    fresh['updated'] = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    fp.write_text(json.dumps(fresh, ensure_ascii=False, separators=(',', ':')))
    (ROOT / 'data/unmatched.json').write_text(json.dumps(unmatched, ensure_ascii=False, indent=1))
    print(f'+{added} matches (total fresh {len(fresh["matches"])}), {len(unmatched)} unknown Ukrainian clubs, {used} API requests')


if __name__ == '__main__':
    main('--backfill' in sys.argv)
