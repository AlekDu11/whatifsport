// Near-live scores for the big European leagues from football-data.org (free plan: 12 competitions, scores a few minutes
// behind, 10 requests a minute). Needs the FOOTBALL_DATA_KEY environment variable in Vercel; without it returns nothing.
// The CDN keeps the answer for 60 s, so whatever our traffic we call football-data.org at most once a minute.
export default async function handler(req, res) {
  const key = process.env.FOOTBALL_DATA_KEY;
  res.setHeader('Cache-Control', 'public, s-maxage=60, stale-while-revalidate=60');
  if (!key) return res.status(200).json({ matches: [], note: 'no FOOTBALL_DATA_KEY' });
  try {
    const kyivDay = (d) => d.toLocaleDateString('en-CA', { timeZone: 'Europe/Kyiv' });
    const now = new Date();
    const back = Math.min(7, Math.max(1, parseInt((req.query && req.query.back) || '1', 10) || 1));   // the nightly bot asks for 4 days back
    const from = kyivDay(new Date(now.getTime() - back * 86400000));
    const to = kyivDay(new Date(now.getTime() + 86400000));
    const r = await fetch(`https://api.football-data.org/v4/matches?dateFrom=${from}&dateTo=${to}`, { headers: { 'X-Auth-Token': key } });
    const j = await r.json();
    const out = (j.matches || []).map((m) => ({
      date: kyivDay(new Date(m.utcDate)),
      comp: m.competition && m.competition.code,
      home: [m.homeTeam && m.homeTeam.name, m.homeTeam && m.homeTeam.shortName],
      away: [m.awayTeam && m.awayTeam.name, m.awayTeam && m.awayTeam.shortName],
      status: m.status,                                   // SCHEDULED · TIMED · IN_PLAY · PAUSED · FINISHED · POSTPONED
      gh: m.score && m.score.fullTime ? m.score.fullTime.home : null,
      ga: m.score && m.score.fullTime ? m.score.fullTime.away : null,
    }));
    res.status(200).json({ updated: now.toISOString(), matches: out });
  } catch (e) {
    res.setHeader('Cache-Control', 'public, s-maxage=20');
    res.status(200).json({ matches: [], error: 'football-data.org unreachable' });
  }
}
