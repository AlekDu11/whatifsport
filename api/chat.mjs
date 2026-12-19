// «Спитай» chat: Gemini talks, our database counts.
// POST /api/chat  {contents: [...Gemini contents...]}  →  {content: <model turn>} or {quota: true} / {error: …}
// The model has one tool, search_stats(query): the browser runs the query on our own data (src/ask.js → wisEngine)
// and sends the result back as a functionResponse. The model may only repeat numbers that came from those results;
// src/chat.js checks that before showing the text. Stateless: the browser keeps the conversation.
const MODELS = ['gemini-flash-lite-latest', 'gemini-3.6-flash', 'gemini-flash-latest'];

const SYSTEM = `Ти — асистент футбольного сайту WhatIfSpot. Відповідаєш українською, коротко й по-людськи, як знайомий, що знається на статистиці.
У тебе є база матчів: чемпіонат України (УПЛ з 1992, СРСР з 1936 для українських клубів), єврокубки українських клубів, англійська Прем'єр-ліга (з 1992/93), Ла Ліга, Серія A, Бундесліга, Ліга 1 (з 1995/96), матчі збірних (з 1992), автори голів УПЛ з 2015/16, матчі й голи гравців за збірні, чемпіони ліг.
Будь-яку цифру, рахунок, дату чи факт про матчі ти береш ТІЛЬКИ з інструмента search_stats. Сам нічого не рахуєш і не згадуєш з пам'яті.
Як писати запит до search_stats (українською, лише потрібні частини):
- клуб або два клуби в називному відмінку: «Динамо Київ Шахтар Донецьк», «Арсенал Челсі», «Реал Мадрид Барселона»; збірні: «збірна Україна збірна Франція»
- фільтри: «вдома», «на виїзді», «з 2015», «2010-2019», «до 2000», «сезон 2019», «єврокубки», «чемпіонат»
- тип: «найбільші перемоги», «найбільші поразки», «незручні суперники», «зручні суперники», «серії», «найрезультативніші»
- без клубу, про лігу: «найсильніші команди УПЛ з 2015», «найкраща атака АПЛ», «найкраща оборона Бундесліги», «чемпіони Ла Ліги»
- гравці й титули: «скільки голів у Мудрика», «бомбардири Динамо», «бомбардири АПЛ», «скільки разів Шахтар чемпіон»
- розклад: «наступний матч Динамо Київ», «наступний матч Динамо Київ Шахтар Донецьк» (найближча зустріч) — є календар УПЛ і п'яти топ-ліг Європи
Для порівняння роби кілька викликів (наприклад, окремо «Динамо Київ з 2015» і «Шахтар Донецьк з 2015»). Враховуй попередні повідомлення: «а вдома?» означає те саме питання з фільтром «вдома».
Відповідь: 2–5 речень, головне — на початку. Повторюй лише ті цифри, що є в результатах інструмента. Таблицю переписувати не треба — людина її бачить під відповіддю.
Якщо інструмент нічого не знайшов або такого в базі немає (трансфери, зарплати, склади, травми, новини, розклад кубків, єврокубків і збірних) — чесно скажи, що в базі цього немає, і запропонуй, що можна спитати.
Ніяких порад щодо ставок, прогнозів на результат і коефіцієнтів. Дату й час наступного матчу можна називати — їх дає інструмент. Не про футбол — ввічливо поверни розмову до футболу.`;

const TOOLS = [{
  functionDeclarations: [{
    name: 'search_stats',
    description: 'Шукає й рахує статистику в базі матчів WhatIfSpot. Повертає текст з цифрами й таблицею матчів.',
    parameters: { type: 'OBJECT', properties: { query: { type: 'STRING', description: 'Запит у форматі з інструкції, українською' } }, required: ['query'] },
  }],
}];

function clean(contents) {
  // only what a chat needs: roles user/model, text / functionCall / functionResponse parts; capped in size
  if (!Array.isArray(contents)) return null;
  const out = contents.slice(-24).map((c) => ({
    role: c.role === 'model' ? 'model' : 'user',
    parts: (c.parts || []).slice(0, 6).map((p) => {
      if (p.text != null) return { text: String(p.text).slice(0, 4000), ...(p.thoughtSignature ? { thoughtSignature: p.thoughtSignature } : {}) };
      if (p.functionCall) return { functionCall: { name: 'search_stats', args: { query: String((p.functionCall.args || {}).query || '').slice(0, 200) } }, ...(p.thoughtSignature ? { thoughtSignature: p.thoughtSignature } : {}) };
      if (p.functionResponse) return { functionResponse: { name: 'search_stats', response: { result: String(((p.functionResponse.response || {}).result) || '').slice(0, 4000) } } };
      return null;
    }).filter(Boolean),
  })).filter((c) => c.parts.length);
  return JSON.stringify(out).length < 60000 ? out : null;
}

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (req.method !== 'POST') return res.status(405).json({ error: 'POST only' });
  // its own key (another Google project = its own free quota) keeps the chat from eating the stories' quota
  const key = process.env.GEMINI_CHAT_KEY || process.env.GEMINI_API_KEY;
  if (!key) return res.status(200).json({ quota: true });
  let body = req.body;
  if (typeof body === 'string') { try { body = JSON.parse(body); } catch (e) { body = {}; } }
  const contents = clean(body && body.contents);
  if (!contents || !contents.length) return res.status(400).json({ error: 'bad request' });
  const prefer = body && body.model && MODELS.includes(body.model) ? [body.model, ...MODELS.filter((m) => m !== body.model)] : MODELS;
  let limited = false;
  for (const m of prefer) {
    try {
      const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${m}:generateContent?key=${key}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ systemInstruction: { parts: [{ text: SYSTEM }] }, contents, tools: TOOLS,
                               generationConfig: { temperature: 0.3, maxOutputTokens: 700 } }),
      });
      if (r.status === 429) { limited = true; continue; }
      if (r.status === 404) continue;
      const j = await r.json();
      const content = ((j.candidates || [])[0] || {}).content;
      if (!content || !content.parts) continue;
      // the model's turn goes back to the browser exactly as it came (thought signatures must be echoed next time)
      return res.status(200).json({ content, model: m });
    } catch (e) { /* next model */ }
  }
  return res.status(200).json(limited ? { quota: true } : { error: 'unavailable' });
}
