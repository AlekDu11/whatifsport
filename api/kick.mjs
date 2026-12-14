// Vercel Cron → starts the GitHub «Fresh matches» workflow. GitHub's own schedule is often hours late (13.12.2026: 15 h;
// 14.12.2026: the morning run never came), Vercel Cron fires on time. Needs env GH_DISPATCH_TOKEN (fine-grained token,
// repo AlekDu11/whatifsport, permission Actions: read & write) — added by the owner. CRON_SECRET guards the URL.
export default async function handler(req, res) {
  if (process.env.CRON_SECRET && req.headers.authorization !== `Bearer ${process.env.CRON_SECRET}`) return res.status(401).end();
  const tok = process.env.GH_DISPATCH_TOKEN;
  if (!tok) return res.status(200).json({ ok: false, note: 'no GH_DISPATCH_TOKEN' });
  const H = { Authorization: `Bearer ${tok}`, Accept: 'application/vnd.github+json', 'User-Agent': 'whatifspot-cron' };
  // the URL is public: never start more than one run per 2 hours, whoever calls it
  const last = await (await fetch('https://api.github.com/repos/AlekDu11/whatifsport/actions/workflows/fresh.yml/runs?per_page=1', { headers: H })).json();
  const lr = last.workflow_runs && last.workflow_runs[0];
  if (lr && Date.now() - new Date(lr.created_at).getTime() < 2 * 3600e3) return res.status(200).json({ ok: false, note: 'a run started less than 2 h ago', last: lr.created_at });
  const r = await fetch('https://api.github.com/repos/AlekDu11/whatifsport/actions/workflows/fresh.yml/dispatches', {
    method: 'POST',
    headers: H,
    body: JSON.stringify({ ref: 'main' }),
  });
  res.status(200).json({ ok: r.status === 204, status: r.status });
}
