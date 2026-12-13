// Live UPL scores for today: reads the upl.ua calendar (server-side, because the browser can't — CORS),
// returns {"updated": ISO, "matches": [{"date": "2026-12-13", "home": "Kolos", "away": "Zorya", "res": "0 : 1"}]}.
// The CDN keeps the answer for 45 s, so upl.ua gets at most ~2 requests a minute whatever our traffic.
export default async function handler(req, res) {
  const id = String(req.query.id || '').replace(/\D/g, '') || '432';
  try {
    const r = await fetch(`https://upl.ua/en/tournaments/championship?tab=calendar&id=${id}`, {
      headers: { 'User-Agent': 'WhatIfSpot live scores (+https://github.com/AlekDu11/whatifsport)' },
    });
    const html = await r.text();
    const kyiv = (d) => new Date(d.toLocaleString('en-US', { timeZone: 'Europe/Kyiv' }));
    const now = kyiv(new Date());
    const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    const want = new Set([iso(now), iso(new Date(now.getTime() - 86400000))]);
    const body = html.slice(html.indexOf('list-tours'));
    const tok = /class="(tour-date|tour-match)"/g;
    const marks = [];
    let m;
    while ((m = tok.exec(body))) marks.push([m.index + m[0].length, m[1]]);
    const out = [];
    let day = null;
    const txt = (s) => s.replace(/<[^>]+>/g, ' ').replace(/&amp;/g, '&').replace(/&#039;|&apos;/g, "'").replace(/\s+/g, ' ').trim();
    for (let i = 0; i < marks.length; i++) {
      const chunk = body.slice(marks[i][0], i + 1 < marks.length ? marks[i + 1][0] : body.length);
      if (marks[i][1] === 'tour-date') {
        const d = chunk.match(/(\d\d)\.(\d\d)\.(\d{4})/);
        day = d ? `${d[3]}-${d[2]}-${d[1]}` : null;
      } else if (day && want.has(day)) {
        const h = chunk.match(/first-team">([\s\S]*?)<\/div>\s*<div class="resualt/);
        const rs = chunk.match(/class="resualt">([\s\S]*?)<\/div>/);
        const a = chunk.match(/second-team">([\s\S]*?)<\/div>\s*<\/div>/);
        if (h && rs && a) out.push({ date: day, home: txt(h[1]), away: txt(a[1]), res: txt(rs[1]) });
      }
    }
    res.setHeader('Cache-Control', 'public, s-maxage=45, stale-while-revalidate=30');
    res.status(200).json({ updated: new Date().toISOString(), matches: out });
  } catch (e) {
    res.setHeader('Cache-Control', 'public, s-maxage=20');
    res.status(200).json({ updated: new Date().toISOString(), matches: [], error: 'upl.ua unreachable' });
  }
}
