"""Club crests for foreign leagues (owner 21.12: real crests, sharp and good-looking).

For every club in data/leagues/<code>_teams.json we take the lead image of its English Wikipedia article (the infobox
crest, nearly always an SVG), rasterise it once with rsvg-convert and keep two transparent square PNGs:
  src/crests/<id>.png    192 px — page heroes, cards, covers
  src/crests/s/<id>.png   48 px — tables and lists (18–24 px on screen, sharp on 2× screens)
data/leagues/crests.json records the source file of each crest (credit and re-checks). Crests are the clubs' trademarks:
used only to identify the club next to its name, never changed or recoloured.
Run: python3 scripts/fetch_crests.py [--force] [id ...]
"""
import json
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'src/crests'
UA = {'User-Agent': 'WhatIfSpot/1.0 (https://whatif-sport.com; crest fetcher)'}
# where the article's lead image is not the crest, name the Commons/enwiki file here
FILE_OVR = {}
# navy crests with no light rim, checked by eye on the dark site background (21.12)
# Ukrainian clubs of the UPL history without a logo from upl.ua (those come from fetch_upl.py): crest from en.wikipedia
UPL_WIKI = {
    'tavriya-simferopol': 'SC Tavriya Simferopol', 'kryvbas-1959': 'FC Kryvbas Kryvyi Rih', 'metalurh-donetsk': 'FC Metalurh Donetsk',
    'nyva-ternopil': 'FC Nyva Ternopil', 'torpedo-zaporizhzhia': 'FC Torpedo Zaporizhzhia', 'prykarpattia': 'FC Prykarpattia Ivano-Frankivsk',
    'kremin-kremenchuk': 'FC Kremin Kremenchuk', 'nyva-vinnytsia': 'FC Nyva Vinnytsia', 'veres-rivne-90s': 'NK Veres Rivne',
    'fc-kharkiv': 'FC Kharkiv', 'mykolaiv': 'MFC Mykolaiv', 'sk-odesa': 'SK Odesa', 'temp-shepetivka': 'FC Temp Shepetivka',
    'stal-alchevsk': 'FC Stal Alchevsk', 'sevastopol': 'FC Sevastopol', 'borysfen-boryspil': 'FC Borysfen Boryspil',
    'naftovyk-okhtyrka': 'FC Naftovyk-Ukrnafta Okhtyrka', 'spartak-kharkiv': 'FC Spartak Kharkiv', 'silmash-kharkiv': 'FC Silmash Kharkiv',
    'lokomotyv-kyiv': 'FC Lokomotyv Kyiv', 'cska-kyiv': 'FC CSKA Kyiv',
}
LOGOS = ROOT / 'src/logos'
# the infobox image is a photo (city skyline, church, stadium), not a crest: initials instead (checked 22.12)
SKIP = {'eu-frankfurt-xi', 'eu-odense-xi', 'eu-stockerau', 'eu-dos-utrecht'}
OUTLINE = {'luton-town', 'tottenham', 'modena', 'eu-ararat-armenia', 'eu-zira', 'mykolaiv'}


def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
                return r.read()
        except Exception as ex:
            if i == tries - 1:
                raise
            time.sleep((30 if '429' in str(ex) else 3) * (i + 1))


def lead_images(titles):
    """enwiki title → (original image URL, file name) via prop=pageimages, 40 titles a call."""
    out = {}
    for i in range(0, len(titles), 40):
        part = titles[i:i + 40]
        q = urllib.parse.urlencode({'action': 'query', 'titles': '|'.join(part), 'prop': 'pageimages', 'piprop': 'original|name',
                                    'redirects': 1, 'format': 'json'})
        j = json.loads(get('https://en.wikipedia.org/w/api.php?' + q))
        back = {}
        for r in j['query'].get('normalized', []) + j['query'].get('redirects', []):
            back[r['to']] = back.get(r['from'], r['from'])
        for p in j['query']['pages'].values():
            src = (p.get('original') or {}).get('source')
            if src:
                t = p['title']
                while t in back and back[t] != t:
                    t = back[t]
                out[t] = (src, p.get('pageimage', ''))
        time.sleep(1)
    return out


def infobox_files(titles):
    """enwiki title → the infobox «image» / «logo» file name (non-free crests are not served by prop=pageimages)."""
    import re
    out = {}
    for i in range(0, len(titles), 40):
        part = titles[i:i + 40]
        q = urllib.parse.urlencode({'action': 'query', 'titles': '|'.join(part), 'prop': 'revisions', 'rvprop': 'content', 'rvslots': 'main',
                                    'redirects': 1, 'format': 'json', 'formatversion': 2})
        j = json.loads(get('https://en.wikipedia.org/w/api.php?' + q))
        back = {}
        for r in j['query'].get('normalized', []) + j['query'].get('redirects', []):
            back[r['to']] = back.get(r['from'], r['from'])
        for p in j['query']['pages']:
            try:
                txt = p['revisions'][0]['slots']['main']['content']
            except (KeyError, IndexError):
                continue
            m = re.search(r'\|\s*(?:image|logo|crest|badge)\s*=\s*(?:\[\[)?(?:File:|Image:)?([^|\]\n<{]+\.(?:svg|png|gif|jpg|jpeg))', txt, re.I)
            if m:
                t = p['title']
                while t in back and back[t] != t:
                    t = back[t]
                out[t] = m.group(1).strip()
        time.sleep(1)
    return out


def thumb_url(name, width=500):
    q = urllib.parse.urlencode({'action': 'query', 'titles': 'File:' + name, 'prop': 'imageinfo', 'iiprop': 'url', 'iiurlwidth': width, 'format': 'json'})
    j = json.loads(get('https://en.wikipedia.org/w/api.php?' + q))
    for p in j['query']['pages'].values():
        ii = p.get('imageinfo')
        if ii:
            return ii[0].get('thumburl') or ii[0]['url']
    return None


def file_url(name):
    q = urllib.parse.urlencode({'action': 'query', 'titles': 'File:' + name, 'prop': 'imageinfo', 'iiprop': 'url', 'format': 'json'})
    j = json.loads(get('https://en.wikipedia.org/w/api.php?' + q))
    for p in j['query']['pages'].values():
        ii = p.get('imageinfo')
        if ii:
            return ii[0]['url']
    return None


def render(raw, ext, dst, size):
    """Any SVG/PNG → transparent size×size PNG, crest centred with a 4 % margin. A dark crest (Juventus' black logo)
    gets a thin white outline, otherwise it disappears on our dark pages."""
    from io import BytesIO
    from PIL import Image, ImageFilter
    if ext == 'svg':
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / 'in.svg'
            src.write_bytes(raw)
            raw = subprocess.run(['rsvg-convert', '-h', '600', '-a', str(src)], check=True, capture_output=True).stdout
    im = Image.open(BytesIO(raw)).convert('RGBA')
    bb = im.getchannel('A').point(lambda a: 255 if a > 8 else 0).getbbox()
    if bb:
        im = im.crop(bb)
    px = [p for p in im.resize((64, 64)).getdata() if p[3] > 128]
    lum = sum(.299 * r + .587 * g + .114 * b for r, g, b, a in px) / max(len(px), 1) / 255
    inner = round(size * .92)
    im.thumbnail((inner, inner), Image.LANCZOS)
    out = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    pos = ((size - im.width) // 2, (size - im.height) // 2)
    if lum < .28 or Path(dst).stem in OUTLINE:     # black or navy crests: white outline
        k = max(3, size // 40) | 1
        a = Image.new('L', (size, size), 0)
        a.paste(im.getchannel('A'), pos)
        halo = a.filter(ImageFilter.MaxFilter(k))
        white = Image.new('RGBA', (size, size), (255, 255, 255, 0))
        white.putalpha(halo.point(lambda v: int(v * .92)))
        out.alpha_composite(white)
    out.alpha_composite(im, pos)
    out.save(dst, optimize=True)


def main():
    force = '--force' in sys.argv
    only = {a for a in sys.argv[1:] if not a.startswith('--')}
    (OUT / 's').mkdir(parents=True, exist_ok=True)
    meta_p = ROOT / 'data/leagues/crests.json'
    meta = json.loads(meta_p.read_text()) if meta_p.exists() else {}
    clubs = {}
    for f in sorted((ROOT / 'data/leagues').glob('*_teams.json')):
        for t, c in json.loads(f.read_text())['teams'].items():
            if c.get('wiki') and (not only or t in only) and (force or not (OUT / f'{t}.png').exists()):
                clubs[t] = c['wiki']
    # clubs of the European cups that are not in our leagues (data/eurocups.json): ids «eu-<slug>» (fetch_eurocups.club_id)
    eu_p = ROOT / 'data/eurocups.json'
    if eu_p.exists():
        import sys as _s
        _s.path.insert(0, str(ROOT / 'scripts'))
        from fetch_eurocups import club_id
        ours = {c.get('wiki', '').replace('_', ' ') for f in (ROOT / 'data/leagues').glob('*_teams.json')
                for c in json.loads(f.read_text())['teams'].values()}
        cl = json.loads(eu_p.read_text())['clubs']
        wp = ROOT / 'data/eurocups_wiki.json'
        if wp.exists():
            cl = {**json.loads(wp.read_text())['clubs'], **cl}
        up = ROOT / 'data/ua_cup.json'
        ucup = json.loads(up.read_text())['clubs'] if up.exists() else {}
        for title, (label, cc) in ucup.items():                         # Ukrainian Cup clubs from the lower leagues
            t = club_id(title, label)
            if t not in SKIP and (not only or t in only) and (force or not (OUT / f'{t}.png').exists()):
                clubs[t] = title
        for title, (label, cc) in cl.items():
            t = club_id(title, label)
            if t not in SKIP and title not in ours and cc != 'UKR' and 'Ukrain' not in title and (not only or t in only) and (force or not (OUT / f'{t}.png').exists()):
                clubs[t] = title
    for t, title in UPL_WIKI.items():
        if (not only or t in only) and (force or not (LOGOS / f'{t}.png').exists()):
            clubs['upl:' + t] = title
    imgs = lead_images(sorted(set(clubs.values())))
    boxes = infobox_files(sorted(set(clubs.values())))
    done, miss = 0, []
    for t, title in sorted(clubs.items()):
        try:
            key = title.replace('_', ' ')
            name = FILE_OVR.get(t) or boxes.get(key) or boxes.get(title)
            if name:                                          # the infobox crest (usually a non-free SVG), as a 500 px thumbnail
                src = thumb_url(name)
            elif t.startswith(('eu-', 'upl:')):                        # cup clubs: the infobox crest or nothing (a lead image can be a stadium photo)
                src = None
            else:
                src, name = imgs.get(key, imgs.get(title, (None, None)))
            if not src:
                miss.append(t)
                continue
            # Wikimedia asks bots for thumbnails in its standard widths (originals get 429): a 500 px PNG is plenty for 192 px
            if '/thumb/' not in src and src.lower().endswith(('.svg', '.png', '.jpg', '.jpeg', '.gif', '.webp')):
                base, fn = src.rsplit('/', 1)
                src_t = base.replace('/wikipedia/en/', '/wikipedia/en/thumb/').replace('/wikipedia/commons/', '/wikipedia/commons/thumb/') + f'/{fn}/500px-{fn}' + ('.png' if fn.lower().endswith('.svg') else '')
            else:
                src_t = src
            raw = get(src_t)
            ext = 'png'
            if t.startswith('upl:'):                         # UPL history clubs: same place and size as the upl.ua logos
                render(raw, ext, LOGOS / f'{t[4:]}.png', 150)
            else:
                render(raw, ext, OUT / f'{t}.png', 192)
                render(raw, ext, OUT / 's' / f'{t}.png', 48)
            meta[t] = {'file': name, 'url': src, 'wiki': title}
            done += 1
            time.sleep(1)
        except Exception as ex:
            print(f'{t}: {ex}')
            miss.append(t)
    meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=0, sort_keys=True))
    print(f'crests: {done} saved, missing {len(miss)}: {" ".join(miss)}')


if __name__ == '__main__':
    main()
