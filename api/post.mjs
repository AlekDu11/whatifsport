// Stories newer than the deploy: vercel.json sends /blog/<slug>/ here only when the site has no static page for it, and
// /sitemap-new.xml always. The bot (scripts/live_publish.py) keeps the finished pages in live/ on GitHub; we serve them
// as they are. CDN cache 10 min, so GitHub is read at most a few times an hour per page whatever the traffic.
const RAW = 'https://raw.githubusercontent.com/AlekDu11/whatifsport/main/live/';

export default async function handler(req, res) {
  const q = req.query || {};
  const sm = q.sm === '1' || q.sm === 'news';
  const slug = String(q.s || '');
  if (!sm && !/^[a-z0-9][a-z0-9-]{2,150}$/.test(slug)) return notFound(res);
  try {
    const r = await fetch(RAW + (sm ? (q.sm === 'news' ? 'sitemap-news.xml' : 'sitemap-new.xml') : `blog/${slug}.html`));
    if (!r.ok) return sm ? empty(res) : notFound(res);
    const body = await r.text();
    res.setHeader('Content-Type', sm ? 'application/xml; charset=utf-8' : 'text/html; charset=utf-8');
    res.setHeader('Cache-Control', 'public, max-age=300');
    res.setHeader('CDN-Cache-Control', 'public, s-maxage=600, stale-while-revalidate=86400');
    res.setHeader('X-Rendered', 'live');
    return res.status(200).send(body);
  } catch (e) {
    return sm ? empty(res) : notFound(res);
  }
}

function empty(res) {
  res.setHeader('Content-Type', 'application/xml; charset=utf-8');
  res.setHeader('CDN-Cache-Control', 'public, s-maxage=600');
  return res.status(200).send('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n</urlset>\n');
}

async function notFound(res) {
  res.setHeader('Cache-Control', 'public, max-age=60');
  res.setHeader('CDN-Cache-Control', 'public, s-maxage=300');
  res.setHeader('Content-Type', 'text/html; charset=utf-8');
  let page = '<!doctype html><meta charset="utf-8"><title>Сторінку не знайдено</title><p>Сторінку не знайдено. <a href="/">На головну</a></p>';
  try {
    const r = await fetch('https://whatif-sport.com/404.html');
    if (r.ok) page = await r.text();
  } catch (e) { /* keep the short page */ }
  return res.status(404).send(page);
}
