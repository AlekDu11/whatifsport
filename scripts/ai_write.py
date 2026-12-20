"""Better-written stories with Gemini — from our numbers only (nightly, after the build, before the commit).

Input  dist/assets/ai_src.json  (built by build.py: recent stories, their facts as plain text)
Output data/ai_texts.json       {slug: {"title", "lead", "paras": [...], "model", "date"}} — build.py swaps them in.

Rules (owner, Dec 2026): the model writes words, never numbers. Every number in its text must appear in the facts we
gave it, no betting language, otherwise the text is dropped and the page keeps our own template text.
Needs the GEMINI_API_KEY secret; without it does nothing. Free tier: a few requests a minute → ≤ MAX per run.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from live_text import check as live_check   # noqa: E402
OUT = ROOT / 'data/ai_texts.json'
MAX = 15
PAUSE = 13          # seconds between calls (free tier ≈ 5 requests a minute)
API = 'https://generativelanguage.googleapis.com/v1beta'
BAD = re.compile(r'ставк|коефіц|прохідн|букмекер|прогноз на матч|гарантован', re.I)

PROMPT = """Ти — спортивний журналіст українського футбольного сайту WhatIfSpot («статистика, яка говорить»).
Перепиши статтю живою, природною українською мовою для вболівальників.

Суворі правила:
1. Використовуй ЛИШЕ факти з блоку ФАКТИ. Не додавай жодних нових чисел, дат, рахунків, імен, трансферів, травм чи цитат.
2. Кожне число в тексті має бути саме з фактів (рахунки пиши як 2:1).
3. Ніяких порад щодо ставок, коефіцієнтів чи прогнозів. Це підсумок минулих матчів.
4. Без емодзі. Назви клубів як у фактах, у лапках «…».
5. Заголовок до 90 символів, лід 1–2 речення, далі 2–4 абзаци по 2–4 речення.

Як писати (живий текст, а не текст ШІ):
- Перше речення ліду одразу каже головне: рахунок, рекорд або цифру. Без розгону («Давайте розберемося», «Не секрет, що»).
- Короткі речення, активний стан, прості дієслова. Не «була зафіксована перемога», а «команда виграла». Не «слугує», а «є».
- Довге тире (—) майже не вживай: хіба в назві матчу «А» — «Б». Замість тире крапка, кома або двокрапка.
- Заборонено: «не просто X, а Y», «відіграє ключову роль», «варто зазначити», «важливо розуміти», «новий рівень»,
  «справжній прорив», «змінює правила гри», «безпрецедентний», «у світі футболу», «підсумовуючи», «на завершення».
- Не закінчуй абзац пафосним висновком, що повторює абзац. Не вигадуй «експертів» і невидимих опонентів.
- Не роби трійок за звичкою: стільки пунктів, скільки є фактів. Чергуй короткі й довші речення.
- Порожніх слів на кшталт «чимало насичених дуелей», «яскравий», «потужний» не треба: краще ще одна цифра з фактів.

Відповідай тільки JSON: {"title": "...", "lead": "...", "paras": ["...", "..."]}

ФАКТИ:
"""


def nums(s):
    """Numbers as they matter: scores 2:1, decimals 1,5 → '1.5', plain integers."""
    s = s.replace(',', '.')
    out = set(re.findall(r'\d+:\d+', s))
    s2 = re.sub(r'\d+:\d+', ' ', s)
    for x in re.findall(r'\d+(?:\.\d+)?', s2):
        out.add(str(float(x)).rstrip('0').rstrip('.') if '.' in x else str(int(x)))
    return out


def pick_models(key):
    try:
        with urllib.request.urlopen(f'{API}/models?key={key}&pageSize=200', timeout=30) as r:
            ms = json.loads(r.read()).get('models', [])
    except Exception as ex:
        print(f'! gemini models: {ex}')
        return []
    ok = [m['name'] for m in ms if 'generateContent' in m.get('supportedGenerationMethods', [])
          and 'flash' in m['name'] and not re.search(r'image|tts|live|audio|thinking|exp|preview', m['name'])]
    # lite models first: their free daily quota is the largest (full flash ran out after 2 stories on 18.12)
    ok.sort(key=lambda n: ('lite' not in n, [-int(x) for x in re.findall(r'\d+', n)][:3]))
    return ok


def ask(key, model, facts):
    body = {'contents': [{'parts': [{'text': PROMPT + facts}]}],
            'generationConfig': {'temperature': 0.7, 'responseMimeType': 'application/json'}}
    req = urllib.request.Request(f'{API}/{model}:generateContent?key={key}', data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=90) as r:
        j = json.loads(r.read())
    txt = j['candidates'][0]['content']['parts'][0]['text']
    return json.loads(re.sub(r'^```(?:json)?|```$', '', txt.strip()))



NAME = r"[А-ЯІЇЄҐ][\w’'\-]+(?: (?:[А-ЯІЇЄҐ0-9][\w’'\-]*))*"


def club_stems(facts):
    """Stems of the club names in the facts: names in «…» and both sides of «A — B» pairs."""
    names = set(re.findall(r'«([^»]+)»', facts))
    for a, b in re.findall(f'({NAME}) — ({NAME})', facts):
        names |= {a, b}
    for ln in facts.splitlines():                       # table rows: « | Ліверпуль | 0:0 | Лідс Юнайтед»
        if re.search(r'\|\s*\d+:\d+\s*\|', ln):
            names |= {c.strip() for c in ln.split('|') if re.fullmatch(NAME, c.strip() or '-') and not re.search(r'\d{4}', c)}
    st = set()
    for n in names:
        for w in re.split(r"[\s\-]+", n):
            w = w.lower().replace('’', '').replace("'", '')
            if len(w) >= 4 and not w.isdigit():
                st.add(w[:max(4, len(w) - 2)])
    return st


def stems_in(text, st):
    out = set()
    for w in re.findall(r"[А-ЯІЇЄҐа-яіїєґ’'\-]{4,}", text):
        w = w.lower().replace('’', '').replace("'", '')
        for x in st:
            if w.startswith(x):
                out.add(x)
    return out


def pair_check(text, facts):
    """Every score in the text must sit next to the clubs it belongs to: the sentence that names clubs and a score needs a line
    of the facts with that score (either way round) and those clubs. Catches «Динамо — Зоря 2:1» when 2:1 was Динамо — Шахтар."""
    st = club_stems(facts)
    if not st:
        return None
    lines = [(set(re.findall(r'\d+:\d+', ln)), stems_in(ln, st)) for ln in facts.splitlines()]
    # clause by clause: «A обіграв B 2:1, а C зіграв 0:0 із D» holds two separate claims
    for sent in re.split(r'(?<=[.!?…])\s+|[,;]\s+(?:а\s+|і\s+|й\s+|та\s+|тоді як\s+)?', text):
        for sc in set(re.findall(r'\d+:\d+', sent)):
            cl = stems_in(sent, st)
            if not cl:
                continue
            g1, g2 = sc.split(':')
            want = {sc, f'{g2}:{g1}'}
            need = cl if len(cl) <= 2 else None
            ok = any(want & scs and (need <= cls if need is not None else len(cl & cls) >= 2) for scs, cls in lines)
            if not ok:
                return f'score {sc} with clubs not as in facts'
    return None

def check(out, facts):
    if not isinstance(out, dict) or not out.get('title') or not out.get('lead') or not isinstance(out.get('paras'), list):
        return 'bad shape'
    text = ' '.join([out['title'], out['lead']] + [str(p) for p in out['paras']])
    if BAD.search(text):
        return 'betting words'
    extra = nums(text) - nums(facts)
    if extra:
        return f'numbers not in facts: {sorted(extra)[:5]}'
    bad_pair = pair_check(text, facts)
    if bad_pair:
        return bad_pair
    if len(out['title']) > 110 or not 1 <= len(out['paras']) <= 6:
        return 'length'
    live = live_check(text)                         # «Живий текст»: clichés, «не просто X, а Y», AI dashes, chat leftovers
    if live['errors']:
        return 'live text: ' + live['errors'][0][:120]
    return None


def main():
    key = os.environ.get('GEMINI_API_KEY')
    if not key:
        print('ai_write: no GEMINI_API_KEY — skipped')
        return
    src = ROOT / 'dist/assets/ai_src.json'
    if not src.exists():
        print('ai_write: no ai_src.json (build first)')
        return
    items = json.loads(src.read_text())
    have = json.loads(OUT.read_text()) if OUT.exists() else {}
    have = {k: v for k, v in have.items() if v.get('paras') or 'error' not in v.get('why', '')}   # retry network/quota errors
    todo = [a for a in items if a['slug'] not in have or (have[a['slug']].get('fail', 0) and have[a['slug']]['fail'] < 2 and not have[a['slug']].get('paras'))]
    todo = [a for a in todo if not have.get(a['slug'], {}).get('paras')][:MAX]
    if not todo:
        print('ai_write: nothing new')
        return
    models = pick_models(key)
    if not models:
        print('ai_write: no usable Gemini model')
        return
    mi = 0
    print(f'ai_write: {len(todo)} stories, models {[m.split("/")[-1] for m in models[:4]]}')
    done, i = 0, 0
    while i < len(todo) and mi < len(models):
        a, model = todo[i], models[mi]
        if done or i:
            time.sleep(PAUSE)
        out, why = None, None
        for attempt in (1, 2):                      # free quota: on 429 wait once, then move to the next model
            try:
                out = ask(key, model, a['facts'])
                why = check(out, a['facts'])
                break
            except Exception as ex:                 # any failure — never lose the texts already written this run
                code = getattr(ex, 'code', None)
                if code == 429 and attempt == 1:
                    print(f'  … 429 on {model.split("/")[-1]}, waiting')
                    time.sleep(65)
                    continue
                out, why = None, ('quota' if code == 429 else f'error {code or str(ex)[:80]}')
                break
        if why == 'quota':
            mi += 1
            print(f'  → quota spent, next model {models[mi].split("/")[-1] if mi < len(models) else "none"}')
            continue
        i += 1
        if why:
            rec = have.get(a['slug'], {})
            have[a['slug']] = {'fail': rec.get('fail', 0) + 1, 'why': why}
            print(f'  ✗ {a["slug"]}: {why}')
            continue
        have[a['slug']] = {'title': out['title'].strip(), 'lead': out['lead'].strip(), 'paras': [str(p).strip() for p in out['paras'] if str(p).strip()],
                           'model': model.split('/')[-1], 'date': date.today().isoformat()}
        done += 1
        print(f'  ✓ {a["slug"]} ({model.split("/")[-1]})')
        OUT.write_text(json.dumps(have, ensure_ascii=False, indent=0, sort_keys=True))     # saved after every text
    OUT.write_text(json.dumps(have, ensure_ascii=False, indent=0, sort_keys=True))
    print(f'ai_write: {done} new texts')


if __name__ == '__main__':
    main()
