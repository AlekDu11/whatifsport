"""Main colour of every club crest -> data/colors.json  {team id: "#rrggbb"}.

Works for any number of clubs: it only looks at src/logos/<id>.png, so when new
crests are added (more leagues, national teams) their colours appear on the next run.
Needs Pillow (installed in the GitHub workflow; not needed for the Vercel build).
"""
import colorsys
import json
from collections import Counter
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def main_colour(path):
    im = Image.open(path).convert('RGBA')
    im.thumbnail((64, 64))
    counts = Counter()
    for r, g, b, a in getattr(im, "get_flattened_data", im.getdata)():
        if a < 200:
            continue
        h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        if l > 0.9 or l < 0.16 or s < 0.3:      # skip white, near-black and greys: we want the club colour
            continue
        counts[(r // 24 * 24 + 12, g // 24 * 24 + 12, b // 24 * 24 + 12)] += 0.5 + s   # vivid colours win over dull ones
    if not counts:
        return None
    r, g, b = counts.most_common(1)[0][0]
    return f'#{r:02x}{g:02x}{b:02x}'


def main():
    out = {}
    for p in sorted((ROOT / 'src/logos').glob('*.png')):
        c = main_colour(p)
        if c:
            out[p.stem] = c
    (ROOT / 'data/colors.json').write_text(json.dumps(out, indent=1))
    print(f'colours for {len(out)} crests')


if __name__ == '__main__':
    main()
