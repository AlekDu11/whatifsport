"""Daily health check (last step of .github/workflows/fresh.yml): fails the run when data went stale, so GitHub e-mails
the owner, and — if the TELEGRAM_BOT_TOKEN and TELEGRAM_ADMIN secrets exist — sends him a short Telegram message.
Checks: upl.ua data refreshed within 2 days, England within 3 days, the build produced the home page and the feed."""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
now = datetime.now(timezone.utc)
problems = []


def age_days(stamp):
    try:
        return (now - datetime.strptime(stamp[:16], '%Y-%m-%d %H:%M').replace(tzinfo=timezone.utc)).total_seconds() / 86400
    except Exception:
        return 99


for f, label, limit in (('data/fresh.json', 'УПЛ (upl.ua)', 2), ('data/leagues/eng_fresh.json', 'Англія', 3)):
    try:
        upd = json.loads((ROOT / f).read_text()).get('updated', '')
    except Exception:
        upd = ''
    if age_days(upd) > limit:
        problems.append(f'{label}: дані не оновлювались з {upd or "?"}')
for f in ('dist/index.html', 'dist/assets/feed.json'):
    if not (ROOT / f).exists():
        problems.append(f'немає {f} — сайт не зібрався')

if not problems:
    print('health: ok')
    sys.exit(0)
msg = 'WhatIfSpot: щось не так після нічного оновлення\n' + '\n'.join('• ' + p for p in problems)
print(msg, file=sys.stderr)
tok, chat = os.environ.get('TELEGRAM_BOT_TOKEN'), os.environ.get('TELEGRAM_ADMIN')
if tok and chat:
    try:
        urllib.request.urlopen(f'https://api.telegram.org/bot{tok}/sendMessage',
                               data=urllib.parse.urlencode({'chat_id': chat, 'text': msg}).encode(), timeout=20)
    except Exception as ex:
        print(f'telegram alert failed: {ex}', file=sys.stderr)
sys.exit(1)
