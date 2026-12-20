#!/usr/bin/env python3
"""«Живий текст» — перевірка тексту на ознаки письма ШІ (uk, ru, en). Копія скіла zhyvyi-tekst, підлаштована під WhatIfSpot:
тире між двома назвами клубів («Динамо Київ» — «Шахтар», Динамо Київ — Шахтар) — це назва матчу, вона не рахується.

Використання:
  python3 check.py file.md [file2.md ...]      # звіт по файлах
  python3 check.py --stdin < text.md            # текст зі stdin
  python3 check.py --quiet ...                  # лише підсумок
Код виходу: 0 = чисто або лише попередження, 1 = є помилки (текст треба виправити).

Що вважається помилкою:
  * забагато довгих тире (—, а також « – » між словами): більше ніж max(2, слів/250);
  * штампи зі списку нижче (uk/ru/en);
  * шаблон «не просто X, а Y» / «not just X, but Y»;
  * залишки чату («сподіваюся, це допомогло», «I hope this helps»).
Попередження: 3+ речення поспіль з одного слова, списки з емодзі, забагато жирного.
Front matter, шорткоди {{…}}, адреси посилань, таблиці, код і розділ «Джерела/Sources» не перевіряються.
Немає залежностей, лише стандартна бібліотека Python 3.
"""
import re
import sys

CLICHES = {
    'uk': [
        r"відіграє\s+(ключову|важливу|вирішальну|значну|провідну)\s+роль",
        r"\bграє\s+(ключову|важливу|вирішальну)\s+роль",
        r"варто\s+(зазначити|відзначити|підкреслити|наголосити)",
        r"важливо\s+(розуміти|пам'ятати|пам’ятати|зазначити|відзначити|підкреслити)",
        r"слід\s+(зазначити|відзначити|підкреслити)",
        r"у\s+сучасному\s+світі", r"в\s+сучасному\s+світі", r"у\s+світі,\s+де",
        r"в\s+епоху\b", r"у\s+динамічному\s+світі",
        r"підсумовуючи", r"на\s+завершення", r"отже,\s+можна\s+(сказати|зробити\s+висновок)",
        r"ключов(ий|а|е|і|им|ою)\s+(фактор|момент|аспект|гравц)",
        r"є\s+свідченням", r"не\s+можна\s+недооцінювати",
        r"відкриває\s+(нові\s+)?(можливості|горизонти|двері)",
        r"нов(ий|ого)\s+рівень", r"справжн(ій|ім)\s+прорив", r"змінює\s+правила\s+гри",
        r"наріжн(ий|им)\s+кам", r"багатогранн", r"надзвичайно\s+важлив",
        r"давайте\s+(розберемо|розберемося|поглянемо|зануримося)", r"зануримося",
        r"у\s+цій\s+статті\s+(ми\s+)?(розглянемо|розберемо|поговоримо)",
        r"без\s+перебільшення", r"не\s+секрет,\s+що",
        r"підкреслює\s+(важливість|значення)", r"свідчить\s+про\s+важливість",
        r"безпрецедентн", r"революційн", r"інноваційн(ий|а|е|і)\s+підхід",
    ],
    'ru': [
        r"играет\s+(ключевую|важную|решающую|значительную)\s+роль",
        r"стоит\s+(отметить|подчеркнуть|упомянуть)", r"следует\s+(отметить|подчеркнуть)",
        r"важно\s+(понимать|помнить|отметить|подчеркнуть)",
        r"в\s+современном\s+мире", r"в\s+мире,\s+где", r"в\s+эпоху\b",
        r"подводя\s+итог", r"в\s+заключение", r"таким\s+образом,\s+можно",
        r"ключев(ой|ая|ое|ые|ым)\s+(фактор|момент|аспект|игрок)",
        r"является\s+свидетельством", r"нельзя\s+недооценивать",
        r"открывает\s+(новые\s+)?(возможности|горизонты|двери)",
        r"нов(ый|ого)\s+уровень", r"настоящ(ий|им)\s+прорыв", r"меняет\s+правила\s+игры",
        r"краеугольн", r"многогранн", r"чрезвычайно\s+важн",
        r"давайте\s+(разберем|разберёмся|разберемся|посмотрим|погрузимся)", r"погрузимся",
        r"в\s+этой\s+статье\s+(мы\s+)?(рассмотрим|разберем|разберём|поговорим)",
        r"без\s+преувеличения", r"не\s+секрет,\s+что",
        r"подчеркивает\s+(важность|значение)", r"беспрецедентн", r"революционн",
    ],
    'en': [
        r"\bdelve", r"\blandscape\b", r"\btestament\b", r"\btapestry\b",
        r"plays?\s+an?\s+(crucial|vital|key|pivotal|significant|important)\s+role",
        r"it'?s\s+worth\s+noting", r"it\s+is\s+worth\s+noting", r"it'?s\s+important\s+to\s+(note|remember|understand)",
        r"in\s+today'?s\s+(fast-paced\s+|digital\s+|modern\s+)?world", r"in\s+an?\s+era\s+of",
        r"\bnavigat(e|ing)\s+the\b", r"\bunlock(s|ing)?\s+(the|new)\b", r"game[- ]changer",
        r"\bunderscor(e|es|ing)\b", r"\bshowcas(e|es|ing)\b", r"\bseamless(ly)?\b",
        r"\bin\s+conclusion\b", r"\bto\s+sum\s+up\b", r"\bstands\s+as\b", r"\bserves\s+as\s+a\b",
        r"\brich\s+(history|heritage)\b", r"\benduring\s+legacy\b", r"\bever-evolving\b",
        r"\bcutting-edge\b", r"\bparadigm\s+shift\b", r"\bunprecedented\b", r"\brevolutioni[sz]",
        r"let'?s\s+(dive|delve|explore|take\s+a\s+look)", r"in\s+this\s+article,?\s+we('ll|\s+will)",
    ],
}
NOT_JUST = [
    r"\bне\s+просто\b[^.!?\n]{0,80}?[,—–-]\s*(а|це|але)\b",        # uk/ru
    r"\bце\s+не\s+(лише|тільки)\b[^.!?\n]{0,80}?[,—–-]\s*(а|це)\b",
    r"\bэто\s+не\s+(только|просто)\b[^.!?\n]{0,80}?[,—–-]\s*(а|это)\b",
    r"\b(is|are|it'?s|isn'?t|wasn'?t)\s+not\s+just\b[^.!?\n]{0,80}?\b(it'?s|but)\b",
    r"\bisn'?t\s+just\b[^.!?\n]{0,80}?\b(it'?s|but)\b",
    r"\bnot\s+(only|just)\s+[^.!?\n]{0,60}?,\s*but\b",
]
CHAT = [
    r"сподіваюся,?\s+(це|ця|стаття|вам)", r"надеюсь,?\s+(это|эта|статья|вам)",
    r"i\s+hope\s+this\s+(helps|was)", r"great\s+question", r"як\s+(ші|штучний\s+інтелект|мовна\s+модель)",
    r"as\s+an\s+ai\b", r"чудове\s+питання", r"отличный\s+вопрос",
]
EMOJI = re.compile('[\U0001F300-\U0001FAFF\u2600-\u27BF\U0001F1E6-\U0001F1FF]')
SRC_HEAD = re.compile(r'^#{1,4}\s*(джерела|источники|sources|fuentes|来源|参考)', re.I)


def clean(text):
    """Text a reader sees, without front matter, shortcodes, URLs, tables, code and the sources section."""
    if text.startswith('---'):
        end = text.find('\n---', 3)
        if end != -1:
            text = text[end + 4:]
    out, code = [], False
    for line in text.split('\n'):
        s = line.strip()
        if s.startswith('```'):
            code = not code
            continue
        if code:
            continue
        if SRC_HEAD.match(s):
            break
        if s.startswith('|'):
            continue
        out.append(line)
    t = '\n'.join(out)
    t = re.sub(r'\{\{[^}]*\}\}', ' X ', t)
    t = re.sub(r'\]\([^)]*\)', ']', t)
    t = re.sub(r'https?://\S+', ' ', t)
    return t


def check(text):
    t = clean(text)
    low = t.lower()
    words = len(re.findall(r"\w+", t))
    errors, warns = [], []
    # a match name «A» — «B» / A — B (both sides capitalised) is sports typography, not an AI dash
    t_d = re.sub(r'(«[^»]{1,40}»|[A-ZА-ЯІЇЄҐ][\w’\'.-]*(?:\s[A-ZА-ЯІЇЄҐ0-9][\w’\'.-]*){0,3})\s+[—–]\s+(?=«|[A-ZА-ЯІЇЄҐ])', r'\1 vs ', t)
    dashes = len(re.findall(r'—', t_d)) + len(re.findall(r'\s–\s', t_d))
    cyr = len(re.findall(r'[а-яіїєґё]', low)) > len(re.findall(r'[a-z]', low))
    # Ukrainian/Russian grammar needs the dash in «X — це Y» and in omitted verbs, so the norm is looser there.
    limit = max(3, words // 100) if cyr else max(2, words // 250)
    if dashes > limit:
        errors.append(f'довгих тире {dashes} (норма до {limit} на {words} слів): заміни на крапку, кому або двокрапку')
    found = []
    for lang, pats in CLICHES.items():
        for p in pats:
            for m in re.finditer(p, low):
                found.append(m.group(0))
    if found:
        errors.append('штампи: ' + '; '.join(sorted(set(found))))
    nj = [m.group(0)[:70] for p in NOT_JUST for m in re.finditer(p, low)]
    if nj:
        errors.append('шаблон «не просто X, а Y»: ' + ' | '.join(nj))
    ch = [m.group(0) for p in CHAT for m in re.finditer(p, low)]
    if ch:
        errors.append('залишки чату: ' + '; '.join(ch))
    # warnings
    sents = [s.strip() for s in re.split(r'(?<=[.!?])\s+', re.sub(r'\s+', ' ', t)) if s.strip()]
    firsts = [re.sub(r'[^\w]', '', s.split()[0].lower()) if s.split() else '' for s in sents]
    for i in range(len(firsts) - 2):
        if firsts[i] and firsts[i] == firsts[i + 1] == firsts[i + 2]:
            warns.append(f'3 речення поспіль починаються з «{firsts[i]}»')
            break
    emo = [l for l in t.split('\n') if re.match(r'^\s*[-*]\s*', l) and EMOJI.search(l[:6])]
    if emo:
        warns.append(f'списки з емодзі: {len(emo)} рядків')
    bold = len(re.findall(r'\*\*[^*]+\*\*', t))
    if words and bold > max(3, words // 60):
        warns.append(f'забагато жирного: {bold} на {words} слів')
    return {'words': words, 'dashes': dashes, 'errors': errors, 'warnings': warns}


def main(argv):
    quiet = '--quiet' in argv
    files = [a for a in argv if not a.startswith('--')]
    items = [('stdin', sys.stdin.read())] if '--stdin' in argv else [(f, open(f, encoding='utf-8').read()) for f in files]
    if not items:
        print(__doc__)
        return 2
    bad = 0
    for name, text in items:
        r = check(text)
        ok = not r['errors']
        bad += 0 if ok else 1
        if quiet and ok:
            continue
        print(f"{'OK ' if ok else 'FIX'} {name}  ({r['words']} слів, тире {r['dashes']})")
        for e in r['errors']:
            print('   ✗ ' + e)
        for w in r['warnings']:
            print('   · ' + w)
    if len(items) > 1:
        print(f'\n{len(items) - bad} з {len(items)} чисті, {bad} треба виправити')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
