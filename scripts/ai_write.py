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
4. Без кліше на кшталт «у світі футболу». Без емодзі. Назви клубів — як у фактах, у лапках «…».
5. Заголовок до 90 символів, лід — 1–2 речення, далі 2–4 абзаци по 2–4 речення.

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
    # newest full flash first, then the lite ones (they usually have a larger free quota)
    ok.sort(key=lambda n: ('lite' in n, [-int(x) for x in re.findall(r'\d+', n)][:3]))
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


def check(out, facts):
    if not isinstance(out, dict) or not out.get('title') or not out.get('lead') or not isinstance(out.get('paras'), list):
        return 'bad shape'
    text = ' '.join([out['title'], out['lead']] + [str(p) for p in out['paras']])
    if BAD.search(text):
        return 'betting words'
    extra = nums(text) - nums(facts)
    if extra:
        return f'numbers not in facts: {sorted(extra)[:5]}'
    if len(out['title']) > 110 or not 1 <= len(out['paras']) <= 6:
        return 'length'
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
        try:
            out = ask(key, model, a['facts'])
            why = check(out, a['facts'])
        except urllib.error.HTTPError as ex:
            if ex.code == 429:                      # free quota: wait once, then try the next model
                print(f'  … 429 on {model.split("/")[-1]}, waiting')
                time.sleep(65)
                try:
                    out = ask(key, model, a['facts'])
                    why = check(out, a['facts'])
                except urllib.error.HTTPError as ex2:
                    if ex2.code == 429:
                        mi += 1
                        print(f'  → quota spent, next model {models[mi].split("/")[-1] if mi < len(models) else "none"}')
                        continue
                    out, why = None, f'error {ex2.code}'
            else:
                out, why = None, f'error {ex.code}'
        except Exception as ex:
            out, why = None, f'error {str(ex)[:80]}'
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
    OUT.write_text(json.dumps(have, ensure_ascii=False, indent=0, sort_keys=True))
    print(f'ai_write: {done} new texts')


if __name__ == '__main__':
    main()
