"""Post our new stories to the Telegram channel: match news and previews, one message each, never twice.

Usage: TELEGRAM_BOT_TOKEN=… TELEGRAM_CHAT=@channel python3 scripts/telegram_post.py   (step in .github/workflows/fresh.yml)
Reads  dist/assets/feed.json (written by build.py) — slug, title, lead, date of the newest stories.
Keeps  data/telegram_posted.json — slugs already posted.
Does nothing without the two secrets, so the workflow is safe before the channel exists.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = os.environ.get('SITE_URL', 'https://whatifsport.vercel.app').rstrip('/')
MAX_PER_RUN = 6                        # a channel that posts 40 things at once loses readers
KINDS = ('novyna-', 'prevyu-', 'upl-', 'apl-', 'laliga-', 'seriia-a-', 'bundesliga-', 'liha-1-', 'tsyfry-', 'tsei-den-')   # match news, previews, round reviews, club numbers, this day


def send(token, chat, text):
    data = urllib.parse.urlencode({'chat_id': chat, 'text': text, 'parse_mode': 'HTML', 'disable_web_page_preview': 'false'}).encode()
    with urllib.request.urlopen(f'https://api.telegram.org/bot{token}/sendMessage', data=data, timeout=30) as r:
        return json.loads(r.read()).get('ok')


def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def main():
    token, chat = os.environ.get('TELEGRAM_BOT_TOKEN'), os.environ.get('TELEGRAM_CHAT')
    p = ROOT / 'data/telegram_posted.json'
    if not token or not chat:
        if not p.exists():
            p.write_text('[]')              # the workflow commits this file, so it must exist
        print('telegram: no TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT secrets — skipped')
        return
    arts = json.loads((ROOT / 'dist/assets/feed.json').read_text())
    posted = set(json.loads(p.read_text())) if p.exists() else set()
    first_run = not posted
    new = [a for a in arts if a['slug'].startswith(KINDS) and a['slug'] not in posted]
    new.sort(key=lambda a: a.get('date', ''))
    if first_run:                         # on the first run don't flood the channel with history: mark all, post the latest 3
        posted.update(a['slug'] for a in new[:-3])
        new = new[-3:]
    sent = 0
    for a in new[:MAX_PER_RUN]:
        text = f'<b>{esc(a["title"])}</b>\n\n{esc(a.get("lead", "")[:600])}\n\n{SITE}/blog/{a["slug"]}/'
        try:
            if send(token, chat, text):
                posted.add(a['slug'])
                sent += 1
        except Exception as ex:
            print(f'! telegram {a["slug"]}: {ex}', file=sys.stderr)
        time.sleep(3)
    p.write_text(json.dumps(sorted(posted), ensure_ascii=False))
    print(f'telegram: {sent} posted, {max(0, len(new) - MAX_PER_RUN)} waiting for the next run')


if __name__ == '__main__':
    main()
