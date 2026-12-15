// «Спитай» helper: Gemini turns a free-form football question into a short query in the words our own parser knows
// (src/ask.js). It never answers and never gives numbers — the answer is always computed in the browser from our data.
// GET /api/ask?q=… → {q: "<canonical query>"} ; CDN-cached for a day per question, so repeats cost nothing.
const MODELS = ['gemini-flash-lite-latest', 'gemini-3.6-flash', 'gemini-flash-latest'];
const PROMPT = `Перетвори питання вболівальника про футбол на короткий запит для пошуку в базі матчів.
Формат запиту (українською, лише потрібні частини, через пробіл):
<Клуб або збірна 1> [<Клуб 2>] [вдома | на виїзді] [з РРРР | РРРР-РРРР | до РРРР | сезон РРРР] [єврокубки | чемпіонат | англія]
[найбільші перемоги | найбільші поразки | незручні суперники | зручні суперники | серії | найрезультативніші]
Якщо в питанні немає конкретного клубу (питання про всю лігу), пиши так: [найсильніші команди | найкраща атака | найкраща оборона | найбільші перемоги | найрезультативніші] [УПЛ | АПЛ] [з РРРР | РРРР-РРРР].
Назви клубів — у називному відмінку, як їх звуть в Україні (Динамо Київ, Шахтар Донецьк, Арсенал, Манчестер Юнайтед). Для збірних пиши «збірна» і країну: збірна Україна, збірна Франція.
«2010-ті» → 2010-2019. Не відповідай на питання і не пиши жодних цифр, крім років.
Якщо це не питання про матчі клубів або збірних, відповідай: НІ
Відповідай тільки запитом, одним рядком.
Питання: `;

export default async function handler(req, res) {
  const q = String((req.query && req.query.q) || '').slice(0, 200).trim();
  const key = process.env.GEMINI_API_KEY;
  if (!q || !key) return res.status(200).json({ q: null });
  for (const m of MODELS) {
    try {
      const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${m}:generateContent?key=${key}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ contents: [{ parts: [{ text: PROMPT + q }] }], generationConfig: { temperature: 0, maxOutputTokens: 60 } }),
      });
      if (r.status === 429 || r.status === 404) continue;
      const j = await r.json();
      let out = ((((j.candidates || [])[0] || {}).content || {}).parts || [{}])[0].text || '';
      out = out.split('\n')[0].replace(/[«»"`*]/g, '').trim().slice(0, 160);
      if (!out || /^НІ\b/i.test(out)) {
        res.setHeader('Cache-Control', 'public, s-maxage=86400');
        return res.status(200).json({ q: null });
      }
      res.setHeader('Cache-Control', 'public, s-maxage=86400, stale-while-revalidate=86400');
      return res.status(200).json({ q: out, model: m });
    } catch (e) { /* next model */ }
  }
  res.setHeader('Cache-Control', 'public, s-maxage=60');
  return res.status(200).json({ q: null });
}
