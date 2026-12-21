"""Stories without a deploy: the bot publishes pages of stories the live site doesn't have yet.

After the bot's build, every story in dist/ whose slug is not in the deployed /assets/articles.json gets its finished page
copied to live/blog/<slug>.html. On the site, vercel.json sends /blog/<slug>/ to api/post.mjs only when no static file
exists, and the function serves that page from GitHub (CDN-cached). The next deploy makes them static again; their live
copies are then removed here. Also writes:
  live/sitemap-new.xml — the indexable new stories (served as /sitemap-new.xml, listed in robots.txt);
  live/sitemap-news.xml — Google News sitemap: indexable stories of the last 2 days (/sitemap-news.xml);
  live/index.json — the same stories for the «Нові матеріали» lists on /blog/ (src/search.js).
Nothing changes when the deployed list can't be read (we never guess what is live).
"""
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta
from xml.sax.saxutils import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / 'dist'
LIVE = ROOT / 'live'
SITE = 'https://whatif-sport.com'
INDEXNOW_KEY = '9448179de0453e22e329fd9268220234'                 # its file /<key>.txt is written by build.py


def indexnow(urls, sent_p):
    """Tell Bing and the other IndexNow engines about new indexable stories, each URL once (data/indexnow_sent.json)."""
    try:
        sent = set(json.loads(sent_p.read_text())) if sent_p.exists() else set()
    except Exception:
        sent = set()
    new = [u for u in urls if u not in sent]
    if not new:
        return
    body = json.dumps({'host': 'whatif-sport.com', 'key': INDEXNOW_KEY, 'keyLocation': f'{SITE}/{INDEXNOW_KEY}.txt', 'urlList': new[:500]}).encode()
    try:
        req = urllib.request.Request('https://api.indexnow.org/indexnow', data=body, headers={'Content-Type': 'application/json; charset=utf-8'})
        with urllib.request.urlopen(req, timeout=30) as r:
            code = r.status
    except urllib.error.HTTPError as ex:
        code = ex.code
    except Exception as ex:
        print(f'indexnow: {ex}')
        return
    print(f'indexnow: {len(new)} URLs → HTTP {code}')
    if code in (200, 202):
        sent_p.write_text(json.dumps(sorted(sent | set(new))[-3000:], indent=0))


def main():
    try:
        req = urllib.request.Request(SITE + '/assets/articles.json', headers={'User-Agent': 'whatifsport-bot'})
        with urllib.request.urlopen(req, timeout=30) as r:
            deployed = {a['slug'] for a in json.loads(r.read())['articles']}
    except Exception as ex:
        print(f'live: cannot read the deployed story list ({ex}) — nothing changed')
        return
    cur = json.loads((DIST / 'assets/articles.json').read_text())['articles']
    new = [a for a in cur if a['slug'] not in deployed]
    (LIVE / 'blog').mkdir(parents=True, exist_ok=True)
    keep, rows, urls = set(), [], []
    for a in new:
        src = DIST / 'blog' / a['slug'] / 'index.html'
        if not src.exists():
            continue
        html = src.read_text()
        dst = LIVE / 'blog' / f'{a["slug"]}.html'
        if not dst.exists() or dst.read_text() != html:
            dst.write_text(html)
        keep.add(dst.name)
        indexable = not re.search(r'<meta name="robots" content="noindex', html[:4000])
        lead = re.search(r'<meta name="description" content="([^"]*)"', html[:4000])
        rows.append({'slug': a['slug'], 'title': a['title'], 'section': a['section'], 'date_uk': a['date_uk'], 'lead': lead.group(1) if lead else ''})
        if indexable:
            urls.append(a['slug'])
    for f in (LIVE / 'blog').glob('*.html'):
        if f.name not in keep:                                  # deployed since (now static) or no longer a story
            f.unlink()
    (LIVE / 'index.json').write_text(json.dumps({'stories': rows}, ensure_ascii=False, separators=(',', ':')))
    # never an empty file (Search Console reports an empty sitemap as an error right after a deploy): add the newest
    # indexable stories of the site too, 20 at most in all; Google counts a URL listed twice once
    sm_urls = list(urls)
    for a in cur:
        if len(sm_urls) >= max(20, len(urls)):
            break
        src = DIST / 'blog' / a['slug'] / 'index.html'
        if a['slug'] not in sm_urls and src.exists() and not re.search(r'<meta name="robots" content="noindex', src.read_text()[:4000]):
            sm_urls.append(a['slug'])
    (LIVE / 'sitemap-new.xml').write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + ''.join(f'<url><loc>{SITE}/blog/{s}/</loc></url>\n' for s in sm_urls) + '</urlset>\n')
    # Google News sitemap: every indexable story of the last 2 days, deployed or not (Google reads only those)
    lo = (date.today() - timedelta(days=2)).isoformat()
    news = []
    for a in cur:
        if (a.get('date') or '') < lo:
            continue
        src = DIST / 'blog' / a['slug'] / 'index.html'
        if src.exists() and not re.search(r'<meta name="robots" content="noindex', src.read_text()[:4000]):
            news.append(a)
    (LIVE / 'sitemap-news.xml').write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">\n'
        + ''.join(f'<url><loc>{SITE}/blog/{a["slug"]}/</loc><news:news><news:publication><news:name>WhatIfSpot</news:name>'
                  f'<news:language>uk</news:language></news:publication><news:publication_date>{a["date"]}</news:publication_date>'
                  f'<news:title>{escape(a["title"])}</news:title></news:news></url>\n' for a in news) + '</urlset>\n')
    print(f'live: {len(news)} stories in the news sitemap')
    indexnow([f'{SITE}/blog/{s}/' for s in urls], ROOT / 'data/indexnow_sent.json')
    print(f'live: {len(rows)} stories not in the deployed site ({len(urls)} indexable), {len(deployed)} deployed')


if __name__ == '__main__':
    sys.exit(main())
