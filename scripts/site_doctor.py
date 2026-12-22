"""Site doctor: a check of the built site (dist/) that finds what a reader or Google would trip over.

  • internal links and images that point to nothing (404);
  • crests/logos/kits that are missing;
  • indexable pages that became thin (few words of own text);
  • titles or descriptions that are empty or repeated.
Runs after the build in fresh.yml (weekly by default, any day with --now). Prints a short report, writes
dist/assets/doctor.json and exits 1 when something new is broken, so GitHub e-mails the owner.
Usage: python3 scripts/site_doctor.py [--now] [--max-broken N]
"""
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / 'dist'
LIVE = ROOT / 'live'
SKIP = ('/api/', '/mcp', '/_vercel/', '/cdn-cgi/', '/covers/', '/sitemap', '/blog/', '/robots')   # served by functions or the live fallback
HREF = re.compile(r'(?:href|src)="(/[^"#?]*)')
TITLE = re.compile(r'<title>(.*?)</title>', re.S)
DESC = re.compile(r'<meta name="description" content="([^"]*)"')


def exists(path):
    p = DIST / path.lstrip('/')
    if p.is_file():
        return True
    if (p / 'index.html').is_file():
        return True
    return False


def words(html):
    m = re.search(r'<main[^>]*>(.*)</main>', html, re.S) or re.search(r'<body[^>]*>(.*)</body>', html, re.S)
    t = m.group(1) if m else html
    t = re.sub(r'<(script|style|table|nav|footer)[^>]*>.*?</\1>', ' ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', ' ', t)
    return len(re.findall(r'\w{2,}', t))


def main():
    if '--now' not in sys.argv and date.today().weekday() != 0:
        print('doctor: runs on Mondays (use --now)')
        return 0
    mx = int(sys.argv[sys.argv.index('--max-broken') + 1]) if '--max-broken' in sys.argv else 0
    broken = defaultdict(set)          # target → pages that link to it
    thin, titles, descs, pages = [], Counter(), Counter(), 0
    live_blog = {p.stem for p in (LIVE / 'blog').glob('*.html')} if (LIVE / 'blog').exists() else set()
    for f in DIST.rglob('index.html'):
        pages += 1
        h = f.read_text(encoding='utf-8', errors='ignore')
        url = '/' + str(f.parent.relative_to(DIST)).replace('\\', '/') + '/'
        url = '/' if url == '/./' else url
        for t in set(HREF.findall(h)):
            if t.startswith(SKIP) and not t.startswith(('/blog/', '/covers/')):
                continue
            if t.startswith('/blog/'):
                slug = t.strip('/').split('/')[-1]
                if exists(t) or slug in live_blog or t in ('/blog/',):
                    continue
            elif t.startswith('/covers/'):
                if exists(t) or (ROOT / 'src' / t.lstrip('/')).exists():
                    continue
            elif exists(t):
                continue
            broken[t].add(url)
        if 'noindex' not in h[:4000]:
            n = words(h)
            if n < 120:
                thin.append((url, n))
            m = TITLE.search(h)
            titles[(m.group(1).strip() if m else '')] += 1
            d = DESC.search(h)
            descs[(d.group(1).strip() if d else '')] += 1
    imgs = {t: v for t, v in broken.items() if t.startswith(('/crests/', '/logos/', '/kits/', '/flags/'))}
    links = {t: v for t, v in broken.items() if t not in imgs}
    dup_t = [(t, n) for t, n in titles.items() if n > 1]
    rep = {
        'date': date.today().isoformat(), 'pages': pages,
        'broken_links': len(links), 'broken_images': len(imgs), 'thin_indexable': len(thin),
        'empty_titles': titles.get('', 0), 'duplicate_titles': len(dup_t), 'empty_descriptions': descs.get('', 0),
        'examples': {
            'links': [[t, sorted(v)[:3]] for t, v in sorted(links.items(), key=lambda kv: -len(kv[1]))[:20]],
            'images': [[t, sorted(v)[:2]] for t, v in sorted(imgs.items())[:20]],
            'thin': sorted(thin, key=lambda x: x[1])[:20],
            'duplicate_titles': sorted(dup_t, key=lambda x: -x[1])[:10],
        },
    }
    (DIST / 'assets').mkdir(exist_ok=True)
    (DIST / 'assets/doctor.json').write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    print(f"doctor: {pages} pages · broken links {len(links)} · broken images {len(imgs)} · thin indexable {len(thin)} · "
          f"empty titles {rep['empty_titles']} · duplicate titles {len(dup_t)} · empty descriptions {rep['empty_descriptions']}")
    for t, v in rep['examples']['links'][:10]:
        print(f'  404 {t}  ← {", ".join(v)}')
    for t, v in rep['examples']['images'][:10]:
        print(f'  img {t}  ← {", ".join(v)}')
    for u, n in rep['examples']['thin'][:10]:
        print(f'  thin {u} ({n} words)')
    for t, n in rep['examples']['duplicate_titles'][:5]:
        print(f'  title ×{n}: {t[:90]}')
    bad = len(links) + len(imgs) + rep['empty_titles']
    return 1 if bad > mx else 0


if __name__ == '__main__':
    sys.exit(main())
