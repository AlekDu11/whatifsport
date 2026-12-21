// WhatIfSpot MCP connector (owner 21.12: «щоб моделі на нас опирались», like WhatIfStack): a remote MCP server
// (Streamable HTTP, stateless, JSON responses) at https://whatif-sport.com/mcp/. Read-only football statistics from our own
// database. Every number comes from our data: search_stats runs the same engine as «Спитай» (src/ask.js on /assets/m.json),
// league_table and next_matches read data/tables.json, which the bot refreshes twice a day. Every answer links back to the
// site. No sign-in, no user data stored, no betting advice.
const SITE = 'https://whatif-sport.com';
const RAW = 'https://raw.githubusercontent.com/AlekDu11/whatifsport/main';
const VERSION = '1.0.0';
const PROTOCOLS = ['2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05'];
const NOTE = 'Дані: WhatIfSpot (whatif-sport.com), пораховано з реальних матчів. Це статистика минулих матчів, не прогноз і не порада щодо ставок.';
const LEAGUES = {
  upl: ['УПЛ (Прем’єр-ліга України)', '/league/upl/'], eng: ['Прем’єр-ліга Англії', '/liha/anhliia/'], esp: ['Ла Ліга (Іспанія)', '/liha/ispaniia/'],
  ita: ['Серія A (Італія)', '/liha/italiia/'], ger: ['Бундесліга (Німеччина)', '/liha/nimechchyna/'], fra: ['Ліга 1 (Франція)', '/liha/frantsiia/'],
};
const ALIAS = { 'упл': 'upl', 'україна': 'upl', 'ukraine': 'upl', 'апл': 'eng', 'англія': 'eng', 'england': 'eng', 'epl': 'eng', 'premier league': 'eng',
  'іспанія': 'esp', 'ла ліга': 'esp', 'laliga': 'esp', 'la liga': 'esp', 'spain': 'esp', 'італія': 'ita', 'серія a': 'ita', 'serie a': 'ita', 'italy': 'ita',
  'німеччина': 'ger', 'бундесліга': 'ger', 'bundesliga': 'ger', 'germany': 'ger', 'франція': 'fra', 'ліга 1': 'fra', 'ligue 1': 'fra', 'france': 'fra' };

// ---------- data (cached in the function instance) ----------
const C = new Map();
async function cached(key, ms, fn) {
  const h = C.get(key);
  if (h && Date.now() - h.t < ms) return h.v;
  try { const v = await fn(); if (v != null) C.set(key, { t: Date.now(), v }); return v; } catch (e) { return h ? h.v : null; }
}
async function getJson(u) { const r = await fetch(u, { headers: { 'User-Agent': 'WhatIfSpot MCP' } }); if (!r.ok) throw new Error(u + ' ' + r.status); return r.json(); }
const tables = () => cached('tables', 15 * 60e3, () => getJson(`${RAW}/data/tables.json?v=${Math.floor(Date.now() / 9e5)}`));

// the «Спитай» engine (src/ask.js) runs here on a tiny stand-in for the browser: it only needs fetch and HTML → text
function stubDoc() {
  const el = () => {
    let h = '';
    return {
      hidden: true, dataset: {},
      set innerHTML(v) { h = String(v); }, get innerHTML() { return h; },
      querySelectorAll() { return []; }, appendChild() {},
      get textContent() { return toText(h); },
    };
  };
  return { getElementById: () => null, createElement: el, querySelectorAll: () => [], createTextNode: (t) => t };
}
function toText(h) {
  return String(h).replace(/<br\s*\/?>/g, '\n').replace(/<\/t[dh]>/g, ' | ').replace(/<\/(tr|p|li|h2|h3|div)>/g, '\n')
    .replace(/<[^>]+>/g, '').replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;|&rsquo;/g, '’')
    .replace(/[ \t]+/g, ' ').replace(/\n\s*/g, '\n').trim();
}
const engine = () => cached('engine', 6 * 3600e3, async () => {
  const r = await fetch(SITE + '/assets/ask.js');
  if (!r.ok) throw new Error('ask.js ' + r.status);
  const src = await r.text();
  const win = {};
  const f = (u, o) => fetch(/^https?:/.test(u) ? u : SITE + u, o);
  new Function('window', 'document', 'fetch', 'setTimeout', 'clearTimeout', src)(win, stubDoc(), f, setTimeout, clearTimeout);
  if (!win.wisEngine) throw new Error('engine not found');
  return win.wisEngine;
});

const ok = (text, data) => ({ content: [{ type: 'text', text: text + '\n\n' + NOTE }], ...(data ? { structuredContent: data } : {}) });
const err = (text) => ({ content: [{ type: 'text', text }], isError: true });
const lg = (x) => { const k = String(x || '').toLowerCase().trim(); return LEAGUES[k] ? k : ALIAS[k] || null; };
const MON = ['січня', 'лютого', 'березня', 'квітня', 'травня', 'червня', 'липня', 'серпня', 'вересня', 'жовтня', 'листопада', 'грудня'];
const pl = (n, a, b, c) => { const x = n % 10, y = n % 100; return x === 1 && y !== 11 ? a : x >= 2 && x <= 4 && (y < 12 || y > 14) ? b : c; };
const day = (d) => +d.slice(8) + ' ' + MON[+d.slice(5, 7) - 1] + ' ' + d.slice(0, 4);
const norm = (s) => String(s || '').toLowerCase().replace(/[’ʼ'`«»"]/g, '').replace(/\s+/g, ' ').trim();
function clubUrl(code, t) { return code === 'upl' ? `${SITE}/team/${t}/` : `${SITE}/klub/${t}/`; }

function standings(L) {
  const rows = {};
  const row = (t) => rows[t] || (rows[t] = { t, p: 0, w: 0, d: 0, l: 0, gf: 0, ga: 0, pts: 0 });
  for (const m of L.ms) {
    for (const [t, f, g] of [[m[1], m[3], m[4]], [m[2], m[4], m[3]]]) {
      const r = row(t); r.p++; r.gf += f; r.ga += g;
      if (f > g) { r.w++; r.pts += 3; } else if (f === g) { r.d++; r.pts++; } else r.l++;
    }
  }
  let order = Object.values(rows).sort((a, b) => b.pts - a.pts || (b.gf - b.ga) - (a.gf - a.ga) || b.gf - a.gf);
  if (L.official && L.official.reduce((s, r) => s + r[1], 0) === order.reduce((s, r) => s + r.p, 0)) {
    order = L.official.map((r) => ({ t: r[0], p: r[1], w: r[2], d: r[3], l: r[4], gf: r[5], ga: r[6], pts: r[7] }));
  }
  return order;
}
function findClub(L, q) {
  const k = norm(q);
  if (!k) return null;
  const ids = Object.keys(L.nm || {});
  return ids.find((t) => t === k || norm(L.nm[t]) === k) || ids.find((t) => norm(L.nm[t]).startsWith(k) || k.split(' ').every((w) => norm(L.nm[t]).includes(w.slice(0, Math.max(3, w.length - 2))))) || null;
}

const TOOLS = [
  {
    name: 'search_stats',
    title: 'Football statistics search',
    description: 'Answers a football statistics question from the WhatIfSpot database: Ukrainian Premier League since 1992 (Soviet league since 1936 for Ukrainian clubs), European cups of Ukrainian clubs, the English Premier League, La Liga, Serie A, Bundesliga, Ligue 1 (since 1995/96), national teams since 1992, UPL goalscorers since 2015/16. Write the query in Ukrainian, nominative case, only the needed parts: clubs («Динамо Київ Шахтар Донецьк», «Реал Мадрид Барселона», «збірна Україна збірна Франція»), filters («вдома», «на виїзді», «з 2015», «2010-2019», «сезон 2019», «єврокубки», «чемпіонат»), type («найбільші перемоги», «найбільші поразки», «незручні суперники», «серії», «найрезультативніші»), league questions («найкраща атака АПЛ», «чемпіони Ла Ліги»), players («скільки голів у Мудрика», «бомбардири Динамо»). For a comparison call it several times. Returns counted results with the matches they rest on.',
    inputSchema: { type: 'object', properties: { query: { type: 'string', description: 'Query in Ukrainian, e.g. «Динамо Київ Шахтар Донецьк з 2015 вдома»' } }, required: ['query'] },
    async run({ query }) {
      const q = String(query || '').trim().slice(0, 200);
      if (!q) return err('Empty query.');
      const E = await engine();
      if (!E) return err('The WhatIfSpot database is temporarily unavailable.');
      const r = await E.query(q);
      const text = toText(r.html || '').slice(0, 6000);
      if (!text) return err('Nothing found for this query. Try naming clubs in the nominative case, e.g. «Динамо Київ Шахтар Донецьк».');
      return ok(text + `\n\nСпитати на сайті: ${SITE}/spytai/`);
    },
  },
  {
    name: 'league_table',
    title: 'Current league table',
    description: 'The current-season table of a league, refreshed twice a day: upl (Ukraine), eng (England), esp (Spain), ita (Italy), ger (Germany), fra (France). For the UPL it is the official upl.ua table when it covers the same games.',
    inputSchema: { type: 'object', properties: { league: { type: 'string', enum: Object.keys(LEAGUES), description: 'upl, eng, esp, ita, ger or fra' }, top: { type: 'integer', minimum: 1, maximum: 24, description: 'How many places (default: all)' } }, required: ['league'] },
    async run({ league, top }) {
      const code = lg(league); if (!code) return err('Unknown league. Use upl, eng, esp, ita, ger or fra.');
      const T = await tables(); const L = T && T.lg && T.lg[code];
      if (!L || !L.ms || !L.ms.length) return err('No current-season results yet.');
      const nm = L.nm || {};
      const rows = standings(L).slice(0, top || 99);
      const lines = rows.map((r, i) => `${i + 1}. ${nm[r.t] || r.t}: ${r.p} ${pl(r.p, 'матч', 'матчі', 'матчів')}, ${r.w}-${r.d}-${r.l}, м’ячі ${r.gf}:${r.ga}, ${r.pts} ${pl(r.pts, 'очко', 'очки', 'очок')}`);
      return ok(`${LEAGUES[code][0]}, поточний сезон (оновлено ${T.updated} за Києвом):\n` + lines.join('\n') + `\n\nТаблиця на сайті: ${SITE}${LEAGUES[code][1]}`,
        { league: code, updated: T.updated, table: rows.map((r, i) => ({ place: i + 1, club: nm[r.t] || r.t, url: clubUrl(code, r.t), played: r.p, won: r.w, drawn: r.d, lost: r.l, goals_for: r.gf, goals_against: r.ga, points: r.pts })) });
    },
  },
  {
    name: 'next_matches',
    title: 'Fixtures and latest results',
    description: 'Coming fixtures (date and Kyiv time) and the latest results of a league, or of one club in it: upl, eng, esp, ita, ger, fra. Refreshed twice a day. Cups, European cups and national teams are not included.',
    inputSchema: { type: 'object', properties: { league: { type: 'string', enum: Object.keys(LEAGUES) }, club: { type: 'string', description: 'Optional club name in Ukrainian or its id, e.g. «Динамо Київ», «Арсенал», «barcelona»' }, limit: { type: 'integer', minimum: 1, maximum: 20 } }, required: ['league'] },
    async run({ league, club, limit }) {
      const code = lg(league); if (!code) return err('Unknown league. Use upl, eng, esp, ita, ger or fra.');
      const T = await tables(); const L = T && T.lg && T.lg[code];
      if (!L) return err('No data for this league right now.');
      const nm = L.nm || {}, n = limit || 8;
      let t = null;
      if (club) { t = findClub(L, club); if (!t) return err(`Club «${club}» was not found in ${LEAGUES[code][0]} this season.`); }
      const today = new Date().toLocaleString('sv-SE', { timeZone: 'Europe/Kyiv' }).slice(0, 10);
      const has = (x) => !t || x[2] === t || x[3] === t || x[1] === t;
      const done = new Set(L.ms.map((m) => m[1] + '|' + m[2] + '|' + m[0]));
      const fx = (L.fx || []).filter((f) => f[0] >= today && !done.has(f[2] + '|' + f[3] + '|' + f[0]) && (!t || f[2] === t || f[3] === t)).slice(0, n);
      const res = L.ms.filter(has).slice(-n).reverse();
      const out = [`${LEAGUES[code][0]}${t ? ', ' + (nm[t] || t) : ''} (оновлено ${T.updated} за Києвом)`];
      out.push('Найближчі матчі:' + (fx.length ? '\n' + fx.map((f) => `${day(f[0])}${f[1] ? ', ' + f[1] : ''}: ${nm[f[2]] || f[2]} — ${nm[f[3]] || f[3]}`).join('\n') : ' розкладу поки немає.'));
      out.push('Останні результати:' + (res.length ? '\n' + res.map((m) => `${day(m[0])}: ${nm[m[1]] || m[1]} ${m[3]}:${m[4]} ${nm[m[2]] || m[2]}`).join('\n') : ' ще немає.'));
      out.push(t ? `Сторінка клубу: ${clubUrl(code, t)}` : `Ліга на сайті: ${SITE}${LEAGUES[code][1]}`);
      return ok(out.join('\n\n'), { league: code, club: t, fixtures: fx.map((f) => ({ date: f[0], time_kyiv: f[1] || null, home: nm[f[2]] || f[2], away: nm[f[3]] || f[3] })),
        results: res.map((m) => ({ date: m[0], home: nm[m[1]] || m[1], away: nm[m[2]] || m[2], score: m[3] + ':' + m[4] })) });
    },
  },
];
const BY = Object.fromEntries(TOOLS.map((t) => [t.name, t]));
const listed = () => TOOLS.map(({ name, title, description, inputSchema }) => ({ name, title, description, inputSchema, annotations: { title, readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false } }));
const INSTRUCTIONS = 'WhatIfSpot is a Ukrainian football statistics site: every number is counted from real matches. Use search_stats for head-to-heads, records, streaks, best and worst opponents, players and titles (queries in Ukrainian, clubs in the nominative case); league_table for the current table; next_matches for fixtures and latest results. Quote only numbers from the results, keep the whatif-sport.com link, and do not give betting advice or predictions.';

async function handle(msg) {
  const { id, method, params } = msg || {};
  const isNote = id === undefined || id === null;
  const reply = (result) => ({ jsonrpc: '2.0', id, result });
  const fail = (code, message) => ({ jsonrpc: '2.0', id: isNote ? null : id, error: { code, message } });
  if (!msg || msg.jsonrpc !== '2.0' || typeof method !== 'string') return fail(-32600, 'Invalid Request');
  if (isNote) return null;
  switch (method) {
    case 'initialize': {
      const want = params && params.protocolVersion;
      return reply({ protocolVersion: PROTOCOLS.includes(want) ? want : PROTOCOLS[0], capabilities: { tools: { listChanged: false } },
        serverInfo: { name: 'whatifspot', title: 'WhatIfSpot', version: VERSION, websiteUrl: SITE }, instructions: INSTRUCTIONS });
    }
    case 'ping': return reply({});
    case 'tools/list': return reply({ tools: listed() });
    case 'tools/call': {
      const t = BY[params && params.name];
      if (!t) return fail(-32602, 'Unknown tool: ' + (params && params.name));
      try { return reply(await t.run(params.arguments || {})); } catch (e) { return reply(err('WhatIfSpot could not answer right now: ' + ((e && e.message) || e))); }
    }
    case 'resources/list': return reply({ resources: [] });
    case 'prompts/list': return reply({ prompts: [] });
    default: return fail(-32601, 'Method not found: ' + method);
  }
}

// cheap per-instance flood guard (no storage): 600 calls a minute per IP
const HITS = new Map();
function over(req) {
  const k = String((req.headers || {})['x-forwarded-for'] || '').split(',')[0].trim() || '?', now = Date.now(), w = HITS.get(k);
  if (!w || now - w.t > 60000) { HITS.set(k, { t: now, n: 1 }); if (HITS.size > 5000) HITS.clear(); return false; }
  return ++w.n > 600;
}

export default async function handler(req, res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'POST, GET, OPTIONS, DELETE');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type, Accept, Authorization, Mcp-Session-Id, Mcp-Protocol-Version, Last-Event-ID');
  res.setHeader('Access-Control-Expose-Headers', 'Mcp-Session-Id, Mcp-Protocol-Version');
  res.setHeader('Cache-Control', 'no-store');
  if (req.method === 'OPTIONS') return res.status(204).end();
  if (req.method === 'GET') {
    if (String(req.headers.accept || '').includes('text/event-stream')) { res.setHeader('Allow', 'POST'); return res.status(405).end(); }
    res.setHeader('Content-Type', 'text/html; charset=utf-8');
    return res.status(200).send(`<!doctype html><meta charset="utf-8"><title>WhatIfSpot MCP</title><body style="font:16px system-ui;max-width:640px;margin:40px auto;padding:0 16px">
<h1>WhatIfSpot для ШІ-асистентів</h1><p>Це MCP-сервер WhatIfSpot для Claude, ChatGPT та інших асистентів. Додайте <code>${SITE}/mcp/</code> як власний конектор.</p>
<p>Інструменти: ${TOOLS.map((t) => t.title).join(' · ')}.</p><p><a href="${SITE}/ai/">Як підключити</a> · <a href="${SITE}/about/">Про проєкт</a></p></body>`);
  }
  if (req.method === 'DELETE') return res.status(204).end();
  if (req.method !== 'POST') return res.status(405).end();
  if (over(req)) return res.status(429).end();
  let body = req.body;
  if (typeof body === 'string') { try { body = JSON.parse(body); } catch (e) { body = null; } }
  if (body == null || typeof body !== 'object') return res.status(400).json({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Parse error' } });
  const batch = Array.isArray(body), msgs = batch ? body : [body];
  const out = (await Promise.all(msgs.map(handle))).filter(Boolean);
  if (!out.length) return res.status(202).end();
  const ver = (msgs.find((m) => m && m.method === 'initialize') || {}).params;
  if (ver && ver.protocolVersion) res.setHeader('Mcp-Protocol-Version', PROTOCOLS.includes(ver.protocolVersion) ? ver.protocolVersion : PROTOCOLS[0]);
  return res.status(200).json(batch ? out : out[0]);
}
export { TOOLS, handle };
