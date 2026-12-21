"""Cover images (1200×630 PNG) for every article in WhatIfSpot's own style -> src/covers/<slug>.jpg

Reads dist/assets/articles.json written by build.py, so run build.py first. Only missing covers are drawn
(an article's cover never changes once made); `--all` redraws everything after a design change.
Needs Pillow and the Inter fonts in fonts/ (SIL OFL). Runs in the daily GitHub workflow.
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'src/covers'
W, H = 1200, 630
BG = (11, 14, 19)
ACC = (198, 244, 50)
WHITE = (255, 255, 255)
MUTED = (174, 182, 194)
LINE = (47, 55, 68)
F_BOLD = str(ROOT / 'fonts/InterDisplay-Bold.otf')
F_SEMI = str(ROOT / 'fonts/Inter-SemiBold.otf')
F_MED = str(ROOT / 'fonts/Inter-Medium.otf')
SECTION_UK = {'novyny': 'НОВИНИ', 'analityka': 'АНАЛІТИКА', 'fakty': 'ЦІКАВІ ФАКТИ', 'site': 'WHATIFSPOT'}


def font(path, size):
    return ImageFont.truetype(path, size)


def hexrgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def background(col):
    """Dark canvas with a soft glow in the club colour (or the brand lime) from the right."""
    im = Image.new('RGB', (W, H), BG)
    glow = Image.new('RGB', (W, H), col)
    mask = Image.new('L', (W // 4, H // 4), 0)          # drawn small and blurred: a soft glow, no visible edge
    ImageDraw.Draw(mask).ellipse((W // 4 - 120, -30, W // 4 + 80, H // 4 + 30), fill=62)
    mask = mask.filter(ImageFilter.GaussianBlur(38)).resize((W, H), Image.BILINEAR)
    im.paste(glow, (0, 0), mask)
    d = ImageDraw.Draw(im)
    for x in range(W - 420, W + H, 46):   # faint pitch-line texture, only under the glow
        d.line((x, H, x + H, 0), fill=(255, 255, 255) if False else tuple(min(255, c + 9) for c in BG), width=1)
    return im


def brand(d, x, y):
    d.ellipse((x, y, x + 40, y + 40), outline=ACC, width=6)
    d.ellipse((x + 14, y + 14, x + 26, y + 26), fill=ACC)
    f = font(F_BOLD, 34)
    d.text((x + 54, y - 1), 'WhatIf', font=f, fill=WHITE)
    d.text((x + 54 + d.textlength('WhatIf', font=f), y - 1), 'Spot', font=f, fill=ACC)


def wrap(d, text, f, width, max_lines):
    words, lines, cur = text.split(), [], ''
    for w in words:
        t = (cur + ' ' + w).strip()
        if d.textlength(t, font=f) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while d.textlength(lines[-1] + '…', font=f) > width and ' ' in lines[-1]:
            lines[-1] = lines[-1].rsplit(' ', 1)[0]
        lines[-1] += '…'
    return lines


KITS = {}


def crest(team, size):
    p = ROOT / f'src/logos/{team}.png'
    if not p.exists() and (ROOT / f'src/crests/{team}.png').exists():
        p = ROOT / f'src/crests/{team}.png'          # foreign club crest (scripts/fetch_crests.py)
    disc = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    dd = ImageDraw.Draw(disc)
    if not p.exists() and team in KITS:          # foreign club: our kit-colour badge with initials (never the real crest)
        c1, c2, ini = KITS[team]
        dd.ellipse((0, 0, size - 1, size - 1), fill=hexrgb(c1) + (255,), outline=hexrgb(c2) + (255,), width=max(4, size // 18))
        lum = sum(x * k for x, k in zip(hexrgb(c1), (.299, .587, .114))) / 255
        f = font(F_BOLD, int(size * .38))
        tw = dd.textlength(ini, font=f)
        dd.text(((size - tw) / 2, size * .27), ini, font=f, fill=(11, 14, 19) if lum > .6 else (255, 255, 255))
        return disc
    dd.ellipse((0, 0, size - 1, size - 1), fill=(255, 255, 255, 240))
    if p.exists():
        lg = Image.open(p).convert('RGBA')
        inner = int(size * 0.72)
        lg.thumbnail((inner, inner), Image.LANCZOS)
        disc.alpha_composite(lg, ((size - lg.width) // 2, (size - lg.height) // 2))
    return disc


def draw(a, colors, host):
    clubs = [c for c in a.get('clubs', []) if c][:2]
    col = hexrgb(colors.get(clubs[0], '#C6F432')) if clubs else ACC
    im = background(col).convert('RGBA')
    d = ImageDraw.Draw(im)
    brand(d, 64, 56)
    # section pill
    lab = SECTION_UK.get(a.get('section', 'site'), 'WHATIFSPOT')
    fp = font(F_SEMI, 22)
    tw = d.textlength(lab, font=fp)
    d.rounded_rectangle((W - 64 - tw - 36, 58, W - 64, 98), radius=20, outline=ACC, width=2)
    d.text((W - 64 - tw - 18, 65), lab, font=fp, fill=ACC)
    # crests on the right
    text_w = W - 128
    if len(clubs) == 2:
        s = 150
        x0, y0 = W - 64 - s * 2 - 40, 210
        im.alpha_composite(crest(clubs[0], s), (x0, y0))
        im.alpha_composite(crest(clubs[1], s), (x0 + s + 40, y0))
        if a.get('score'):
            fs = font(F_BOLD, 54)
            sc = a['score']
            sw = d.textlength(sc, font=fs)
            cx = x0 + s + 20
            d.rounded_rectangle((cx - sw / 2 - 16, y0 + s + 26, cx + sw / 2 + 16, y0 + s + 98), radius=14, fill=(11, 14, 19))
            d.text((cx - sw / 2, y0 + s + 30), sc, font=fs, fill=WHITE)
        text_w = x0 - 64 - 40
    elif a.get('section') == 'site':   # brand mark instead of crests
        cx, cy, r = W - 64 - 150, 330, 140
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=ACC, width=26)
        d.ellipse((cx - 46, cy - 46, cx + 46, cy + 46), fill=ACC)
        text_w = W - 64 - 2 * r - 64 - 60
    elif len(clubs) == 1:
        s = 230
        im.alpha_composite(crest(clubs[0], s), (W - 64 - s, 190))
        text_w = W - 64 - s - 64 - 50
    # title
    size = 62
    while True:
        ft = font(F_BOLD, size)
        lines = wrap(d, a['title'], ft, text_w, 4)
        if (len(lines) <= 3 and not lines[-1].endswith('…')) or size <= 44:
            break
        size -= 4
    y = 170 if len(lines) <= 3 else 150
    for ln in lines:
        d.text((64, y), ln, font=ft, fill=WHITE)
        y += int(size * 1.18)
    # bottom line
    d.line((64, H - 92, W - 64, H - 92), fill=LINE, width=2)
    fm = font(F_MED, 26)
    d.text((64, H - 70), a.get('date_uk', ''), font=fm, fill=MUTED)
    hw = d.textlength(host, font=fm)
    d.text((W - 64 - hw, H - 70), host, font=fm, fill=MUTED)
    return im.convert('RGB')


def main():
    data = json.loads((ROOT / 'dist/assets/articles.json').read_text())
    colors = json.loads((ROOT / 'data/colors.json').read_text()) if (ROOT / 'data/colors.json').exists() else {}
    KITS.update(data.get('kits', {}))
    for k, v in KITS.items():
        colors.setdefault(k, v[0] if v[0].upper() not in ('#FFFFFF', '#FFF') else v[1])
    host = data['host']
    OUT.mkdir(parents=True, exist_ok=True)
    redo = '--all' in sys.argv
    n = 0
    for a in data['articles'] + [data['site']]:
        p = OUT / f'{a["slug"]}.jpg'
        if p.exists() and not redo:
            continue
        draw(a, colors, host).save(p, quality=82, progressive=True)
        n += 1
    print(f'covers: {n} drawn, {len(list(OUT.glob("*.jpg")))} in total')


if __name__ == '__main__':
    main()
