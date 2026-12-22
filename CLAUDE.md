# WhatIfSpot — project brief for Claude

Owner: AlekDu11 (also owns WhatIfStack — github.com/AlekDu11/whatif-invest). Claude acts as product + engineering + data + SEO.

## What it is
Ukrainian football history in numbers: a page for every Ukrainian club with charts, records, opponents and seasons, and later an AI field where people ask questions in plain words. AI never invents numbers: question → query to our data → exact numbers → plain-language explanation + the list of matches behind it.

## Scope (owner 2026-12-12)
Start with UKRAINE ONLY (≈335 indexable pages at full size), make every page right, then grow. No historical betting odds. Own domain, separate from whatifstack.com.

## Architecture (same pattern as WhatIfStack)
- data/matches.json from scripts/import_archive.py (archive: schochastics/football-data, ODC-By — credit it in the footer and /about/).
- scripts/build.py — static site into dist/, Python stdlib only; Vercel runs it (vercel.json).
- UPL from upl.ua (free, server-rendered): scripts/fetch_upl.py → data/fresh.json (results + round numbers, seasons 2015/16 →; upl.ua replaces the archive for these seasons because the archive has wrong results there, e.g. 2023/24), data/standings.json (official tables), data/fixtures.json, src/logos/<team>.png (crests, downloaded once). Season ids in SEASONS — add the new season's id every summer. Run daily by .github/workflows/fresh.yml; backfill=true reloads every season.
- Tables before 2015/16 are computed (2 pts/win until 1994/95, then 3; ties: head-to-head, GD, GF); champions come from the CHAMPIONS dict in build.py (official). Soviet tables are NOT computed: the archive holds only matches of Ukrainian clubs and its Soviet data is incomplete.
- Pages: /league/upl/, /league/upl/<yyyy-yy>/, /league/ussr/, /blog/ (round reviews for the current and previous season, written from data, + the Dynamo–Shakhtar article).
- API-Football's free plan only covers seasons 2022–2024 (tested 2026-12-12) — not usable for fresh data; owner chose free sources only.
- Upcoming fixtures (current season) come from the same upl.ua page → data/fixtures.json; build.py shows the next 5 on team pages and the next round on the home page, with the all-time head-to-head.
- New club names on upl.ua are listed in data/unmatched.json — add them to UPL_NAMES (and teams.json); their matches wait until then.
- European cup matches after 22.09.2025 are not covered yet (needs another free source).

## SEO rules (learned the hard way on WhatIfStack — never repeat)
1. Grow the index slowly. INDEX_MIN in build.py: only teams with ≥ 200 matches are indexable now (23 pages); the rest are live but noindex,follow and out of the sitemap. Lower the threshold in steps, judge after 4–6 weeks.
2. Quality over quantity: an indexable page needs real, unique data (facts, charts, seasons), never a thin template.
3. Never rename URLs: /team/<slug>/ is permanent; a renamed club keeps its slug.
4. One language (Ukrainian) until Search Console shows demand for another.

## Data notes
- The archive labels the Soviet Top League «ddr» — mapped to `ussr` on import.
- Points in charts = 3 per win for every year (stated on every page).
- teams.json entries with "review": possible duplicates of one club (Veres, Obolon, Kryvbas) — check history before merging.
- Not in the data yet: domestic cups, lower leagues, goal scorers for the UPL.

## Club pages (Dec 2026)
- `data/clubs.json` — facts from upl.ua club pages (`/ua/clubs/view/<id>`, ids taken from the table links): founded, president, coach, site, stadium. Refreshed weekly by `fetch_upl.py`; quotes normalised in `build.py quoted()`.
- `data/news.json` — upl.ua headlines only (title, date, link; never article text), tagged to clubs by the «Name» stems in `NEWS_STEMS`. Keeps 400.
- Team page = «Про клуб» text written from data + key-facts card + news + FAQ (FAQPage JSON-LD). Season/league pages have data-written intros.
- Stylesheet is linked as `style.css?v=<md5>` so a CSS change reaches every browser at once.

## Own stories and «Спитай» (Dec 2026)
- `preview_articles()`: a preview for every UPL match from STORIES_FROM, published 2 days before kick-off, numbers only from before kick-off (never changes later; the result is appended after the match).
- `fact_articles()`: «Цифри клубу» — 8 on launch day, then 2 a day, rotating current clubs × FACT_THEMES (records, rivals, home/away, decades, eurocups). Each is fixed by its date. Add new themes to FACT_THEMES to keep the daily flow unique.
- Team pages list the club's stories («Матеріали про клуб»).
- «Спитай» (home top + every team page): src/ask.js answers from /assets/m.json (all matches, compact). It parses clubs (any case, stop-words list), years, tournament, home/away and question type; shows the matches behind every number. Real LLM can be layered on later — it must still take numbers only from this data.
- Archive fixes in build.py: Metalurh Donetsk 1997–2003 rows (archive labels them Stal Kamianske), stray post-1991 «ussr» rows dropped; 1992 podium in PODIUM_1992.
- Scaling plan (owner): all clubs and national teams later — keep code free of Ukraine-only assumptions (colours from crests, search index, ask index are generic).

## Blog sections and covers (Dec 2026)
- Sections (SECTIONS in build.py): /blog/novyny/ (news_articles: our report for every UPL match from NEWS_FROM, grammar-safe headlines «A» — «B» 2:1: <hook>), /blog/analityka/ (previews, round reviews, form_table_articles after every round), /blog/fakty/ («Цифри клубу», this_day_articles «Цей день в історії» daily, derby). Article URLs stay /blog/<slug>/.
- Covers: scripts/covers.py draws a 1200×630 JPEG per article (brand mark, section pill, title, crests, score) into src/covers/ from dist/assets/articles.json; run build → covers → build. Used as og:image, card and article image. Fonts: fonts/ (Inter, OFL). `--all` redraws after a design change.
- Brand: dark #0B0E13, lime #C6F432, ring-and-dot mark, «WhatIf» white + «Spot» lime.

## SEO plan: long tail first (owner, Dec 2026)
We will not rank for «Динамо Київ» or «УПЛ таблиця» soon. We grow on specific, low-competition questions that big sites answer badly, then the authority lifts the main pages.
1. Every page type answers a family of exact questions, with the question in the H1/H2/FAQ and the number in the first sentence:
   - /h2h/<a>-vs-<b>/ — «Динамо Шахтар історія зустрічей», «скільки разів Динамо обіграло Шахтар», «найбільша перемога Зорі над Дніпром» (313 pairs; FAQPage JSON-LD).
   - /blog/novyny/ — «Динамо Чорноморець 0:2 28 листопада», with the hook (first win since …, streak, new leader).
   - /blog/analityka/ — «прев’ю Колос Зоря 16 тур», «таблиця форми УПЛ».
   - /blog/fakty/ — «рекорди Оболоні», «найнезручніший суперник Полісся», «12 грудня в історії українського футболу».
   - /team/<id>/ — «стадіон Кривбаса», «хто тренер Полісся», «коли наступний матч ЛНЗ» (FAQ).
2. Index slowly: H2H_INDEX=30 (76 pairs open, the rest noindex until they prove themselves), INDEX_MIN for teams; every 4–6 weeks look at Search Console impressions and open the next layer.
3. Internal links tie it together: news/previews → h2h → team pages → stories; menu УПЛ / Команди / Новини / Спитай.
4. Next layers (after Ukraine is complete): seasons by club («Динамо сезон 2008/09»), stadiums, coaches, national team, other leagues — same templates, same slow opening.
5. Never: thin pages, renamed URLs, invented numbers.
- Menu (menu() in build.py) has drop-downs like WhatIfStack; «Блог» is shown as «Новини» but URLs stay /blog/…
- Removed from team pages: «Місце в Прем’єр-лізі по сезонах» chart (owner: unclear). places_chart() is unused.

## Players (Dec 2026)
- fetch_upl.players_update(): squads of the 16 current clubs from `/ua/clubs/view/<id>?viewType=list` (A and B lists), then each player's page `/ua/people/view/<id>?season=<year-1990>&tournament=<SEASONS[year]>` — the parameters are REQUIRED: without them upl.ua shows the player's latest season with games (last season or the cup). 4 parallel requests; players with games refreshed daily, the rest weekly. → data/players.json {season, v, players{id: {name, num, pos, born, nat, list, loan, club, h, w, apps, sq, min, g, y, r, games[[date, home, away, gh, ga, minutes, goals, yellow, red]]}}}.
- Pages: /player/<translit-name>-<upl id>/ (permanent), squad block on team pages (#sklad), «Гравці сезону» on the current season page, /players/, players in the header search, top scorer in season leaders. Player pages indexable at ≥10 games.
- upl.ua also has: player stats for every season since 2015/16 (same URL, other season ids), squads since 1996/97, match reports /ua/report/view/<id> (scorers, lineups), and the Ukrainian Cup (tournament id on the player page) — next sources to use.
- The bot rebases before pushing and commits fetched data even if the build check fails (a full player refetch takes ~6 min).

## Simplified site (owner, Dec 2026)
Owner found the site «patched». Product idea in one line: open a page → in 10 seconds understand the main thing about your club or match, in plain words, with numbers you can trust. Prototype: Design canvas 0e8fcde2… page «Спрощена версія».
- Menu: УПЛ · Клуби · Гравці · Новини + «Спитай» + «Мій клуб» chip (localStorage `wis_club`, data from /assets/now.json).
- Home: «Матчі УПЛ» first (Результати / Найближчі, Flashscore-like rows with one line of meaning: result_insight = hook of our news; fixture_insight = streaks, head-to-head dominance, table neighbours), then «Спитай», «Мій клуб» picker, compact table + «Свіже».
- Club page = hero + tabs (Огляд · Матчі · Склад · Історія · Новини; all content in HTML, src/search.js switches tabs, #tab-<key> deep links). Огляд: next match, form, «Головне в цифрах» (club_insights: 6 cards, big number + one sentence), Спитай, short history, main rivalry, latest news.
- Keep new features inside this structure; do not add blocks to the overview without removing one.

## Roadmap (owner, Dec 2026)
1. Finish Ukraine: every page in the simplified style (season, player, h2h), live scores if upl.ua allows, match reports (scorers), player careers since 2015/16, Ukrainian Cup.
2. Young, little-known players = SEO opportunity (queries big sites don't answer). Later: rubric/articles — debuts (first UPL appearance, detectable from players.json), youngest scorers, «молоді таланти» by club, U21 player of the round.
3. Then the «Збірні» (national teams) section.
4. Then another country, reusing the finished templates.
- Season, player and h2h pages follow the same pattern (Dec 2026): `tabbed()` hero + tabs (season: Таблиця · Матчі · Гравці · Шлях сезону · Огляди турів), «Головне в цифрах» via `insight_cards()` (season_insights, player insights, h2h insights). Anchors inside hidden tabs (#rezultaty, #sklad) open their tab (src/search.js).

## Match reports & scenarios (Dec 2026)
- `fetch_upl.py` reads `/ua/report/view/<id>` (ids from calendar result links) → `data/reports.json`: goals with minutes
  (g / pen / og — own goals sit on the side of the player who scored them), cards (y / yr / r), subs, line-ups, people names.
  Older seasons are listed once and read 600 per daily run («todo»); recent three days are re-read.
- build.py: `rep_goals` (skips a report whose goals don't add up to the score), `play_style`/`style_cards` → club block
  «Як «X» виграє»; `goals_html` in match news; goal minutes + career goals on player pages; season scorers and
  «Бомбардири УПЛ з …» only for seasons where every match has a report (`report_seasons`).
- `patterns`/`pattern_cards`/`fixture_pattern`: «Що повторюється найчастіше» — simple scenarios with hit rates, picked
  only when ≥70% and clearly above the league norm. Always worded as past statistics, never as betting advice.

## Match pages (AiScore-like)
- `/match/<home>-vs-<away>-<date>/` for every current-season UPL match (played + fixtures) and every match with a report
  (`match_list`, `match_url`, `match_page`). Tabs: Огляд (timeline: own goals on the benefiting side, subs ↑/↓, cards;
  news/preview, form, match numbers; for fixtures «На що звернути увагу»), Склади, Статистика (match + season before
  kick-off bars), Таблиця, Очні. Indexed only when a report exists. Home rows, `res_row` scores, news and previews link here.

## Season analytics, young players, national teams (Dec 2026)
- Season page «Таблиця» tab = compact two columns: table + home/away leaders | key numbers, league goal minutes, how matches
  end (home/draw/away split, 3+ goals, both scored), comebacks / lost leads. Report-based cards only for `report_seasons()`.
- /players/molodi/ (`young_page`): players under YOUNG_AGE=21 — minutes, scorers, youngest who played, youngest scorers
  (age on the goal day from reports), share of club minutes given to the young.
- «Збірні»: scripts/fetch_intl.py (daily) ← martj42/international_results (CC0) → data/intl.json, TEAMS=['Ukraine'],
  FROM 1992. Names/slugs/flags + tournaments + Ukrainian scorer names in data/intl_names.json (add a country there before
  adding it to TEAMS). Pages: /zbirni/, /zbirni/ukraina/ (Огляд · Матчі · Суперники · Бомбардири), /zbirni/ukraina-vs-<slug>/
  (indexable at ≥3 meetings). Scorer data is partial for some 1990s friendlies — said on the page.
- National teams scaled to the world (Dec 2026): fetch_intl.py keeps every match since 1992 (TEAMS=None; one row per
  line in data/intl.json so git stores only new lines). data/intl_names.json: 206 countries [uk name, slug, flag code,
  confederation], tournaments, Ukrainian scorer names; flags in src/flags (flag-icons, MIT). `cgen()` gives the genitive
  («збірна Бразилії»; overrides in GEN_OVR). Pages: /zbirni/<slug>/ for countries with ≥NT_MIN=40 matches (indexable ≥100),
  /zbirni/<a>-vs-<b>/ for pairs with ≥NT_PAIR=8 meetings (Ukraine first, else alphabetical by slug; every Ukraine pair
  exists; indexable ≥10, Ukraine ≥3). National teams are in the header search. Next: their clubs (owner).
- National team players (Dec 2026): scripts/fetch_nt_players.py (weekly, .github/workflows/players.yml) ← Wikidata SPARQL
  (CC0; teams found via their English Wikipedia article «<X> national football team», ALIAS for exceptions) →
  data/nt_players.json (one team per line). Pages /gravets/<translit>-<qid>/ (`ntp_page`) only for players with a Ukrainian
  label and ≥NTP_MIN=10 caps or a current spell from 2022 (≈6.8k); indexable ≥20 caps. Goals list matched by English
  name to the intl scorers. «Гравці» tab on every national team page. NO PHOTOS — player photos are not ours to publish;
  initials avatar + flag instead. Watch Vercel output size (dist ≈240 MB, ≈10.6k files).
- Player card = club career too: fetch_nt_players.py adds [[club, club qid, country, from, to, apps, goals], …] (all P54
  spells except national/youth/Olympic teams) for players who get a page; build.py `career_card` draws the timeline
  (years · club with country flag · apps/goals · bar on a year axis), totals, current or last club. Next: link these spells
  to our club pages when other leagues are added (match by club qid — store qids on our teams).

## Live scores (Dec 2026)
- upl.ua updates the score in its calendar during the match (checked 13.12.2026: Колос — Зоря 0:1 → 0:2 live); report
  events (scorers, cards) appear only after the match.
- api/live.mjs (Vercel function, CDN-cached 45 s): reads the English calendar for today and yesterday → {matches:[{date,
  home, away, res}]}. build.py `live_json()` writes /assets/live.json (upl.ua English names → our ids, current season id).
- Fixture rows on the home page and the match-page hero carry data-live="date|home|away|HH:MM"; src/search.js polls once a
  minute only from 5 min before to 3 h after kick-off, shows a red LIVE badge + score, «Кін.» after ~115 min, and opens the
  home «Найближчі» pane when something is live.

## Foreign leagues (Dec 2026) — England first
- data/leagues/<code>_teams.json: our ids, Ukrainian names, name aliases (archive / openfootball / football-data.co.uk),
  enwiki title, Wikidata qid, founded. History ← scripts/import_league.py (archive parquet, needs pandas, run once) →
  data/leagues/<code>.json (1992/93–2024/25). Fresh ← scripts/fetch_openfootball.py (daily in fresh.yml): openfootball
  (public domain) results + fixtures from 2025/26, plus football-data.co.uk CSV for results openfootball lacks (its
  volunteers lag weeks behind). Unknown names are printed — add them to aliases.
- build.py league module (`LG`, `lg_*`): /liha/ (index), /liha/anhliia/ (table, fixtures, results, champions),
  /liha/anhliia/<yyyy-yy>/ (computed table: 3 pts, GD, GF; deductions ignored — said on the page), /klub/<id>/ (Огляд ·
  Сезони · Суперники · Матчі · Гравці = national team players whose Wikidata career has the club qid), /klub/<a>-vs-<b>/
  (≥10 meetings, alphabetical). Real club crests since 21.12 (see «Crests» below). Player career rows link to /klub/ by qid.
- To add a league: <code>_teams.json (+ qids via enwiki titles), import_league.py, LEAGUES in fetch_openfootball.py,
  LG_CODES + LG_COUNTRY in build.py.

## Home = a day of football (Flashscore-like, Dec 2026)
- `home_page()`: left — pinned competitions + sections; centre — filters Усі · LIVE · Завершені · Розклад, date picker
  (today ± HOME_DAYS=7; other days come from /assets/days.json = `days_json()`), groups per competition (`day_groups`:
  УПЛ with result/fixture insight, each foreign league with table places, national teams with the tournament), then
  «Таблиці» tabs (УПЛ | Англія); right — «Спитай», «Мій клуб», «Свіже». Our twist vs Flashscore: one line of meaning
  under every match, no odds. Rows keep `.mrow` + data-live so LIVE works; src/search.js `window.wisLive()` re-runs
  after a day switch. New competitions: add a block to `day_groups` and a pinned link.
- Home layout v3 (owner, 13.12): Flashscore-like left list «Закріплені» + «Розділи» (≥900 px), centre matches, right Спитай/Мій клуб/Свіже
  (drops under the centre below 1300 px); on phones the left list becomes chips.
- Big European leagues near-live: api/fd.mjs ← football-data.org free plan (12 competitions, scores a few minutes late,
  10 calls/min), needs Vercel env FOOTBALL_DATA_KEY (owner registers and adds it himself; without it the function returns
  nothing and rows wait for the nightly CSV). CDN cache 60 s → at most 1 call/min whatever the traffic. Rows carry
  data-fd="date|home|away|HH:MM"; src/search.js `wisFd()` polls only from 5 min before to 3 h after kick-off (once for
  older rows). Names matched via live.json `fd` (normalised aliases). Paid €12/month plan = true live, same code.
- Foreign club overview = the UPL template (owner, 13.12), results only (no goal minutes there): hero line from the table
  (`lg_sub`), Наступний матч + streak + «На що звернути увагу» (`lg_matchup`: attack vs defence ranks, home vs away points,
  head-to-head) + most common scenario (`lg_fixture_pattern`), Форма, Де команда зараз (`lg_state_card`), Що повторюється
  найчастіше (`lg_patterns_card`, SCEN vs the league's last two seasons, `lg_base`), Сильні сторони (`lg_metrics`: ranks
  among the league's clubs this season), Коротко про клуб, table. Places chart moved to the «Сезони» tab.
- Google «Додати у вибране» button (`GFAV`, publisher.js) appears only with SITE_INDEX=1 (own domain): footer + under articles.

## England stories + autonomy & cost (owner, 14.12 — Vercel Pro, keep usage low)
- Stories for foreign leagues (from LG_NEWS_FROM = 2026-12-01): `lg_news_articles` (novyna-<h>-<a>-<d>: hooks = first win
  in the pairing / since year, runs, big win, new leader, table jump; h2h since 1992, table around both clubs, form),
  `lg_preview_articles` (prevyu-eng-<season>-tur-<n>, 2 days before the round, numbers as of the day before publication),
  `lg_form_articles` (analityka-forma-eng-…, day after a complete round). Rounds of CSV results are inferred (n-th game of
  the season). Covers: build.py passes `kits` in articles.json, covers.py draws a kit-colour initials disc (never a crest).
  Club pages list «Матеріали про клуб». Telegram picks them up by the same prefixes.
- fresh.yml: backup cron 13:43 UTC runs only when data/last_run.txt is not today («gate» job); upl.ua fetch retried 3×;
  last step scripts/health.py fails the run when UPL data > 2 days or England > 3 days old, or the build is missing →
  GitHub e-mails the owner; Telegram alert when secrets TELEGRAM_BOT_TOKEN + TELEGRAM_ADMIN (owner's chat id) exist.
- Vercel cost: vercel.json `ignoreCommand` skips deploys for commits touching only CLAUDE.md / .github / telegram_posted.json;
  css/js (?v=hash) cached immutable 1 year, kits/flags/logos/fonts/covers 7 days, /assets/*.json 5 min browser + 1 h CDN;
  live polling pauses in background tabs; /api/live and /api/fd are CDN-cached (≤1 upstream call a minute).
- England parity (14.12): season pages = tabs Таблиця (table, home/away, how matches end, facts) · Матчі (by round, next
  round) · Шлях сезону (`lg_path_chart`, also focused on club «Сезони» tab) · Огляди й новини; league page tabs Огляд (+ intro)
  · Таблиця з 1992 (`lg_alltime`) · Сезони; /match/ pages for the current season (`LG_MATCH`, noindex, results-only:
  attention points, form, table before, h2h); h2h pages = Огляд (insight cards, next meeting) · Усі матчі · По сезонах +
  FAQ; club facts (stadium, capacity, coach) ← scripts/fetch_club_facts.py (Wikidata, weekly in players.yml,
  input facts_only) → data/leagues/<code>_facts.json; stories `lg_round_reviews` (apl-<season>-tur-<n>), `lg_fact_articles`
  («Цифри клубу», 1/day from LG_FACTS_FROM), `lg_this_day_articles` (tsei-den-apl-<date>). «Мій клуб»: now.json has foreign
  clubs (url, lg); picker and ☆ on /klub/. «Спитай»: m.json includes foreign leagues (comp index 7 = England; «англ/апл»
  filters), namesakes resolved by who actually met (Арсенал Київ vs London).
- football-data.org free plan (checked 14.12): no goals/scorers, no lineups (match detail has score, venue, referees only).
- Flashscore-like league page (owner, 14.12): tabs Огляд · Результати · Календар · Таблиця · Архів. Таблиця = `lg_table_centre`
  (also on season pages): sub-tabs Таблиця (Загальна / Вдома / В гостях, form squares `fsq`) · Форма · Більше/Менше (Б 1,5/2,5/3,5,
  обидві забили) · HT/FT (led at HT → won, behind → not lost, points «after the 1st half») · Бомбардири. Scoped sub-tabs in
  search.js: [data-sg] box, [data-st] buttons, [data-sp] panes.
- Data for it (fetch_openfootball.py): football-data.co.uk CSV row stats per match → eng_fresh.json `stats`
  {"d|h|a": [HTHG, HTAG, HS, AS, HST, AST, HC, AC, HF, AF, HY, AY, HR, AR, referee]}; past half-time scores once →
  data/leagues/<code>_ht.json (1995/96 →); top scorers ← en.wikipedia season article «Top scorers» (CC BY-SA, credited) +
  Ukrainian labels/flags from Wikidata → <code>_scorers.json.
- Not available free (checked 14.12): lineups, player match stats, market values, transfers fees, injuries (Flashscore buys
  them; transfermarkt-datasets paused since July 2026; football-data.org/OpenFoot free plans exclude lineups & events).
- Club pages Flashscore-like (owner, 14.12): UPL tabs Огляд · Результати (season, grouped by competition) · Календар · Таблиця
  (`upl_table_centre`: official table + home/away, form, over/under, HT/FT from report goal minutes, scorers from players.json)
  · Склад (+ yellow/red) · Історія · Новини. Foreign clubs: Огляд · Результати · Календар · Таблиця (`lg_table_centre` with the
  club highlighted) · Сезони · Суперники · Усі матчі · Гравці. Generic `table_centre(ms, nm, ht, scorers, hl, main_html)`.
- Freshness (14.12): GitHub schedule unreliable (13.12 ran 15 h late, 14.12 morning run never came). Vercel Cron (vercel.json
  `crons`, 04:20 and 21:40 UTC) → api/kick.mjs → workflow_dispatch of fresh.yml; needs Vercel env GH_DISPATCH_TOKEN (owner's
  fine-grained token, Actions read & write on this repo). TODAY is Kyiv date. Home JS switches the picker to the visitor's
  Kyiv day if the page was built on another day (labels Вчора/Сьогодні/Завтра recomputed).
- Security headers (14.12): HSTS, CSP (self + Google Fonts + news.google.com for the favourites button), Permissions-Policy, COOP, nosniff, frame SAMEORIGIN. No secrets in the repo (GitHub secret scanning + push protection on). Keys live only in Vercel env / GitHub secrets.

## Own domain live (14.12.2026): https://whatif-sport.com
- Vercel: whatif-sport.com (Production), www → apex 308; vercel.json redirects whatifsport.vercel.app → domain (except /api/).
  Env SITE_URL=https://whatif-sport.com, SITE_INDEX=1. Vercel Web Analytics script (/_vercel/insights/script.js) only when OPEN.
- Index wave 1 (owner: only filled pages, ≈2 000 URLs): home, about, lists, UPL teams (INDEX_MIN or current), UPL seasons,
  league pages, blog, UPL players ≥10 games, h2h ≥H2H_INDEX, UPL match pages of the CURRENT season with a report,
  foreign club pages ≥5 seasons, foreign pairs ≥30 meetings, national teams ≥100 matches, only Ukraine's national pairs (≥3),
  national players: Ukrainians ≥10 caps or anyone ≥NTP_INDEX=80. Sitemap = only pages without noindex.
  Next waves after 4–6 weeks of Search Console data: older UPL match pages, more national players/pairs, foreign match pages.
- Index wave 1 tightened the same night (owner: «ще менше», only the strongest pages) → ≈480 URLs: home, lists, official UPL
  seasons (2015/16 →), UPL clubs current or ≥500 matches, UPL players ≥12 games this season, UPL h2h ≥50 meetings, all blog
  stories, EPL league + current season + 20 current clubs, /zbirni/ + Ukraine + Ukraine pairs ≥6, Ukraine players ≥25 caps.
  Everything else noindex (match pages, foreign pairs, other national teams/players, old seasons). Titles > 68 chars drop
  « | WhatIfSpot». Open the next layer only after Search Console shows the first pages indexed and getting impressions.
- Google Analytics 4 (15.12): property «WhatIfSpot (whatif-sport.com)», ID G-NLNX6VX4LW in account a419972510 (owner's, next to DIYA TORG). gtag.js + /assets/ga.js (no inline script; CSP allows googletagmanager / google-analytics). Only with SITE_INDEX=1.
- Gemini stories (15.12): scripts/ai_write.py in fresh.yml after the build (secret GEMINI_API_KEY): newest stories' facts from dist/assets/ai_src.json → Gemini flash (model picked from the API list) → JSON {title, lead, paras}; dropped if any number is not in the facts or betting words appear → data/ai_texts.json; build.py ai_texts() swaps title/lead/opening paragraphs (tables stay ours) + AI note. ≤20 per run, 13 s apart (free tier). Originals kept in t0/l0/b0 as facts.
- «Спитай» + Gemini (15.12): api/ask.mjs (Vercel env GEMINI_API_KEY) rephrases free-form questions into our parser's words (clubs, years, home/away, competition, intent); never answers, no numbers; CDN-cached per question for a day; models flash-lite-latest → 3.6-flash → flash-latest. src/ask.js calls it only when its own parser finds no club or the question is longer than 6 words; shows «Зрозумів питання як: …»; 6 s timeout falls back to the local parser.
- Home (15.12, owner): «Спитай» is the signature block on top of the centre column (.ask-hero): headline with the total match count, 3 examples, database strip (UPL clubs since 1936, EPL since 1992, national teams since 1992, «0 вигаданих цифр»). Removed from the right column.
- «Спитай» covers national teams too (15.12): m.json has every international match since 1992 (team id = English name, entries flagged 'nt', tournaments as comps from nt0); «збірн» prefers national teams, «чемпіонат України / ліга Англії» stays a league, club + country without «збірна» drops the country; namesakes switched to the one with matches (Арсенал Київ → London for EPL); league-wide answers for national teams («найсильніша збірна»). m.json ≈1.5 MB (≈350 KB gzip), loaded only on the first question.

## Deploys (since 2026-12-15): built on GitHub, Vercel only hosts; weekly, owner approves
- `.github/workflows/deploy.yml` runs `vercel build` on GitHub (free for a public repo), then `vercel deploy --prebuilt --prod`. Vercel spends no build minutes.
- `vercel.json` → `"git": {"deploymentEnabled": false}`: Vercel never builds on push.
- **Schedule.** Monday 06:23 UTC. The check job compares main with the live `/assets/version.txt` (written by build.py). Changes to CLAUDE.md, telegram_posted.json and .github are ignored.
  - Nothing changed: the run ends with nothing to approve.
  - Something changed: the deploy job waits on environment `production` (required reviewer AlekDu11). The owner clicks «Review deployments → Approve».
- **Manual.** Actions → Deploy → Run workflow. It also needs approval; `force` skips the change check.
- **Bots don't deploy.** The data bot and Claude only commit to main, and that's free. Everything goes live with the next approved deploy. Never add push or workflow_run triggers back without the owner's OK.
- **Secret.** VERCEL_TOKEN is the owner's token, scoped to project whatifsport, expiring 2027-12-16.
- **Upload memory.** NODE_OPTIONS is set to 12 GB because the upload ran out of memory.

## Top-5 leagues (since 2026-12-15): La Liga, Serie A, Bundesliga, Ligue 1 on the EPL template
- **Data.**
  - Archive (1995/96–2024/25): `scripts/import_league.py <games.parquet> esp|ita|ger|fra`, from schochastics/football-data.
  - Fresh seasons: `fetch_openfootball.py`. Each league's openfootball path is set in `LEAGUES`; France lives in openfootball/europe. football-data.co.uk divisions are SP1, I1, D1, F1. `fetch_openfootball.py esp` runs a single league.
- **Kick-off times.** openfootball keeps local time (UK for England, CET elsewhere) and the football-data.co.uk CSV is in UK time; the fetch converts it to CET. Build adds +2 h for eng and +1 h for the rest to get Kyiv time.
- **Clubs.** Configs live in `data/leagues/<code>_teams.json`: uk name, enwiki title, aliases from all three sources, kit. `qid` and `founded` are filled by `fetch_club_facts.py resolve()` on GitHub (Wikipedia + Wikidata; the sandbox gets 429).
- **Names.** `LGM` in build.py holds each league's grammatical cases (nom, gen, loc, acc), `since`, the story slug prefix and `clubs_open`. Always use `lgn(code, case)` / `lgs(code)`; never hardcode «Прем’єр-ліга» or 1992 in lg_* code.
- **Index wave 2 (pending).** New leagues index only the league page, the current season and stories. Club pages stay noindex (`clubs_open: False`) until the next wave. Stories start at `LG_START` (2026-12-12) and «Цей день» at 2026-12-16.
- **Club pages.** Each has «Історія клубу в цифрах» (`lg_club_story`): decades, best/worst season, podiums, rivals, home/away. All numbers are counted from results.

## Scores between weekly deploys (no cost)
- **Source file.** build.py writes `data/recent.json` with final scores of the last 12 days, all leagues; the bot commits it.
- **Browser fill-in.** `wisRecent` in search.js reads it from raw.githubusercontent.com (CSP connect-src allows it). Any `[data-live]`/`[data-fd]` row that should be over but still shows «–» gets its score.
- **Window.** Fixture rows carry data-live/data-fd from TODAY-4 to TODAY+9 (`LIVE_BACK`/`LIVE_AHEAD`), so live scores keep working for the whole week after a deploy.

## «Спитай» v2
- **League naming.** m.json `lg` holds [comp index, regex, label, code] for each foreign league; `lgOf()` in ask.js reads it. `pref` lists the club a single word usually means («Реал» → Real Madrid). Foreign clubs also match by their last word («Дортмунд»).
- **Players, scorers, titles.** `/assets/askp.json` (`ask_extra()`) is lazy-loaded only for these questions. It holds:
  - UPL goals from match reports, 2015/16 onward;
  - national-team caps and goals (Wikidata), merged by name for Ukraine;
  - top 10 scorers per UPL club;
  - current-season Wikipedia scorers abroad;
  - champions (UPL from 1992, foreign leagues since `lgs`).

## Gemini check
- `ai_write.py pair_check`: every score in the AI text must appear in a facts line together with the clubs named in the same clause (either way round). Otherwise the text is rejected.

## Tables between deploys (since 2026-12-16)
- **Data file.** build.py writes `data/tables.json`: all current-season results per league, plus UPL's official table. The bot commits it twice a day.
- **What the browser updates.** Every current-season table is tagged (`live_tag()`: data-tbl="code|all|home|away", data-cols, data-built). `wisTables` in search.js:
  - recounts a table when tables.json has more results than the page was built with;
  - updates the numbers and form;
  - re-orders full tables; zone colours stay with the place, not the club.
- **Club hero line.** Foreign club pages (`data-hero`) recalculate their place and points line the same way.
- **What stays static.** Google reads the static HTML. Everything else (patterns, stories, charts) updates with the weekly deploy.
- **Perf note.** `lg_seasons` is memoised; calling `lg_cur()` inside per-match loops made the build 3× slower.

## 2026-12-16: focus on trust, not live scores
- **Home page.** The «day of football» list (results by date, LIVE filter) is removed until we buy a live-scores API; days.json is no longer built. The day_groups code is kept for later.
- **«Спитай» examples.** The hint buttons in `.ask-hero` work again (the selector was only `.ask-card`).
- **Parser.** Decades («в 2010-ті») are parsed, and a city can stand for its club (`CITY` in ask.js: Києва → Динамо, Донецька → Шахтар, Мадрида → Реал…).
- **Trust (E-E-A-T).**
  - /about/ is rewritten: who we are, what's in the database (live counts), sources, how we count, editorial and AI policy, corrections and contacts. The anchors are linked from the footer.
  - Articles carry `author: Редакція WhatIfSpot` and a publisher logo, plus a visible byline.
  - The home page has Organization and WebSite JSON-LD.
  - The sitemap `<lastmod>` holds only real dates (story dates), never «today» for every URL.

## «Спитай» chat (/spytai/, since 2026-12-16)
- **Who does what.** Gemini talks and decides what to look up; our code counts.
  - `api/chat.mjs` (Vercel env GEMINI_API_KEY): system prompt + one tool `search_stats(query)`; stateless.
  - The browser keeps the conversation and echoes the model turn back verbatim (Gemini 3 thought signatures).
  - `src/chat.js` runs each tool call through `window.wisEngine.query()` (src/ask.js, the same engine as the old box) and sends the plain-text result back as a functionResponse.
- **Honesty check.** The final text is shown only if every number in it appears in the tool results or in the user's own messages. Otherwise the data cards are shown without the AI text.
- **Fallbacks.** Gemini quota or error → «швидкий режим»: the question goes straight to our engine. There is also a 40 AI answers per browser per day limit (localStorage), the future freemium hook.
- **Where it's linked.** Menu «Спитай» → /spytai/ (indexable, FAQPage). The home hero box stays as an instant one-shot box and links to the chat.
- **Monetisation ideas (owner, later).** Freemium limits, a chat widget for media and Telegram channels (B2B), partner keys.

## Filling closed pages (2026-12-17)
- **«Історія протистояння»** (`series_story`, every UPL h2h and foreign /klub/a-vs-b/). It covers:
  - the leader of each decade and the turning point;
  - the longest winning and unbeaten runs (with dates);
  - goals: average, both teams scoring, 3+ goals, 0:0, the highest-scoring game;
  - the home-ground effect.
- **«Як минув сезон»** (`season_story`, every finished UPL season). It covers:
  - the title race: margin, when the champion went top for good;
  - the champion's home/away points and unbeaten run;
  - the season's longest winning and winless runs, home wins and draws;
  - the bottom two.
  The race is counted with 2 points a win until 1994/95.
- **Fullness score** (`page_score`, recorded in `write()`). It counts words of own text, tables, charts and FAQ; menu and footer are excluded.
  - The build log prints per section how many pages are open and how many closed pages reach QUALITY_MIN=14.
  - `/assets/quality.json` lists the 80 best closed pages.
  - Use it to choose the next index wave; waves are still opened by hand, after Search Console data.
- **Freshness fix (17.12).** The Vercel cron called `/api/kick` and got a 308 redirect to `/api/kick/` (trailing slash), so it never fired. Cron paths now end with `/`; this needs a deploy to take effect. The fresh.yml gate and `last_run.txt` now use the Kyiv date, so the late backup run no longer skips a new Kyiv day.

## Quality rules for fact stories (owner 19.12: no «scaled content»)
- **Daily limit.** From `FACTS_V2` (2026-12-16), `facts_v2()` publishes `FACTS_PER_DAY`=2 «Цифри клубу» a day in total: one UPL club and one club abroad, leagues in turn.
- **A hook is required** (`fact_hook`), otherwise no story:
  - home/away: the home win-rate gap is ≥25 points, or the club is better away;
  - rivals: an opponent with ≥10 meetings beaten in ≥65% of them, or lost to in ≥60%;
  - records: a winning run of ≥7, or a win by ≥6;
  - decades: ≥3 decades with a ppm spread of ≥0.6.
- **Variety.** A story never repeats the theme of the last 2 stories or a club of the last 6, and each (club, theme) pair is used once ever. Running out of hooks is fine; add new themes rather than lowering the bar.
- **«Цей день» abroad** runs for one league a day, in turn (UPL's runs daily).
- **Old stories.** The first flow (until 15.12) is kept as published. Its stories without a hook are `noindex` (`all_facts`).

## Stories without a deploy (since 19.12, like WhatIfStack)
- **Bot side.** The bot builds with SITE_URL + SITE_INDEX=1 (fresh.yml env). Then `scripts/live_publish.py` compares the stories with the deployed `/assets/articles.json` and writes:
  - the finished pages of stories that are not deployed yet → `live/blog/<slug>.html`;
  - `live/sitemap-new.xml` (indexable ones only);
  - `live/index.json`.
  Live copies of stories that have since been deployed are removed.
- **Site side.**
  - vercel.json rewrites `/blog/:slug/` to `api/post.mjs` only when no static file exists (filesystem first); the function serves the page from GitHub raw with a 10-min CDN cache and the header `X-Rendered: live`.
  - `/sitemap-new.xml` goes to the same function; robots.txt lists it.
  - `/covers/:f` falls back to GitHub `src/covers`.
  - /blog/ pages show «Нові матеріали» from `live/index.json` (search.js).
- **Code and design still need a deploy.** Live pages are built with the bot's current code, so code sitting on main reaches live stories before it reaches the rest of the site.

## «Живий текст» (owner's skill zhyvyi-tekst, 20.12)
- `scripts/live_text.py` is the skill's checker. It flags clichés (uk/ru/en), «не просто X, а Y», chat leftovers, and long dashes above 1 per 100 words. A match name like «А» — «Б» or А — Б is not counted.
- **Gemini.** ai_write.py has the skill's rules in PROMPT. A Gemini text with any live_text error is dropped, and the page keeps our template text; it is retried next run, 2 tries max.
- **Templates.** Write new template sentences without needless dashes: use a colon, a comma or a verb («має», «лідирує»).
- **Check after changing templates:** strip each `dist/blog/*/index.html` article to text and run `check()`. 0 flagged on 20.12.
- **FAQ split.** `lg_h2h_page` splits «Остання зустріч — …» on « — », so keep that dash.

## Foreign fixture/result lists between deploys (21.12)
- `data/tables.json` → `lg[code]` also carries:
  - `fx`: fixtures from TODAY-3, up to 150, as `[d, tm, h, a]`;
  - `nm`: slug → Ukrainian club name.
- **Lists.** `table[data-lgl="code|fx|res|team|n"]` on league and club pages are rebuilt by `wisLists` (search.js):
  - played fixtures drop out; a pairing counts as played if it has a result on or after the fixture date;
  - new scores join «Останні результати»;
  - built rows (`tr[data-k="d|h|a"]`) are kept as they are, because they link to match pages.
- **«Наступний матч» card** (`[data-lgnext]`) on a foreign club page: once that match is played, it is replaced with a short card showing the next fixture and the last score.

## Release 21.12 (deployed 21.12 13:30 Kyiv, run #7; branch `next` merged into main)
- **Why a branch.** Small badges moved to `/kits/s/`. Bot-built live pages would show broken badges until the site has those files.
- **Badges.** `kit_ab()`:
  - two words → initials (РМ, МЮ);
  - one word → first 3 letters (БАР, ЛІВ, ЮВЕ);
  - overrides live in `KIT_AB` (psg ПСЖ).
  `lg_kit_svg(t, small=True)` has no letters, for badges ≤20 px (`lg_badge` picks it).
- **Index wave 2.** `WAVE2_CLUBS` (8 clubs per league in esp/ita/ger/fra) + H2H_INDEX 50 → 42. Sitemap 608 → 661.
- **Texts.** All indexable pages were checked with live_text (`/tmp/audit.py` pattern: `<main>` text without tables): 0 flagged except /h2h/ (a list of match names). Template dashes were replaced with colons, commas or verbs.
- **Google.** Google News sitemap `live/sitemap-news.xml` (live_publish.py, stories of the last 2 days) → `/sitemap-news.xml` via api/post.mjs. BreadcrumbList JSON-LD in `crumbs()`. articles.json has an ISO `date`.
- **AI.** MCP connector `api/mcp.mjs` at `/mcp/`. Its tools:
  - `search_stats` runs src/ask.js from the site in a DOM stub;
  - `league_table` and `next_matches` read tables.json.
  Also: `/ai/` page (how to connect), `llms.txt`, robots.txt `NOBOT` (training crawlers blocked; search and answer bots allowed; /api/ disallowed), docs/connector-listing.md (the owner submits it to the directories).
- **UPL between deploys.** tables.json `upl` has `fx` and `nm` too. The UPL next-match card has `data-lgnext="upl|…"`. «Наступні матчі» rows (`data-fx`) are hidden once recent.json has their score.
- **UX.**
  - On phones «Спитай» is a lime pill first in the menu row, and a fade marks that the row scrolls.
  - The search placeholders are shortened to «Ваше питання про футбол» / «Ваше питання».

## Crests (owner 21.12: «це пряма основа», real crests, sharp and good-looking)
- **Source.** `scripts/fetch_crests.py` takes the infobox crest of each club's English Wikipedia article. Most famous crests are non-free files, which `prop=pageimages` doesn't return, so the script reads the wikitext and falls back to pageimages. It downloads a 500 px PNG thumbnail (Wikimedia refuses originals to bots) and writes:
  - `src/crests/<id>.png` at 192 px;
  - `src/crests/s/<id>.png` at 48 px;
  - the source file and URL into `data/leagues/crests.json`.
  Crests are the clubs' trademarks: shown only to identify a club next to its name, never altered.
- **Dark crests.** A black crest (mean luminance < .28, e.g. Juventus) gets a thin white outline. `OUTLINE` holds navy crests picked by eye (Luton, Tottenham, Modena). Check a contact sheet on the dark background after a refetch.
- **Where to run it.** Wikimedia rate-limits the sandbox IP, so run the manual «Crests» workflow on GitHub (inputs: branch, force, only=«id id»). The weekly players.yml fetches only missing crests, for newly promoted clubs.
- **Display.**
  - `lg_badge()` uses /crests/ (48 px file up to 24 px on screen); a club without a crest file falls back to the kit shield.
  - search.js draws rows with /crests/s/, and a global img error listener swaps a missing crest for /kits/s/.
  - covers.py puts the crest on a white disc, like UPL logos.
  - now.json and the season-path chart use crests too. vercel.json caches /crests/ for 7 days.

## Phone UX (deployed 21.12)
- **Home.**
  - «Мій клуб» card (`#myclub-box.mc-top`) on top: place, points, gap and the next match with a «через N днів» countdown. It is recounted in the browser from tables.json (`wisStand`, `wisTJ`). now.json holds `code` and `lgloc`.
  - «Матчі» (`home_matches()`, `#home-matches`): tabs Сьогодні · Результати · Завтра, redrawn from tables.json. It keeps the built block while the bot's data has no `nm`.
  - Compact «Спитай» (`.ask-mini`).
- **Club pages on phones (≤900 px).**
  - «Огляд» shows the 3 cards with the lowest CSS order; the rest gets `.ov-more`, opened by the `.ov-btn` button.
  - The tab bar is cloned into a fixed `.ctabs-fix` once the hero has scrolled away.
- **Term tips.** A «?» (`.qtip`) appears next to table headers and sub-tabs listed in TIPS (search.js). Single-letter columns get one tip on «О».
- **«УПЛ на зимовій паузі».** `pause_box()` appears when the next UPL round is more than 14 days away, on the current season page, /league/upl/ and current club pages. `[data-pause]` counts the days and removes itself on the day of the round.

## Google: only strong match news; Bing via IndexNow (owner 21.12, young domain)
- **Match news abroad** (`lg_news_articles`): every match keeps its story for readers. It is indexable only when the best hook weighs ≥7 (first win, new leader…) or ≥5.5 with a `NEWS_BIG` club (wave-2 clubs + England's eight best-known). Otherwise it is `noindex`.
  - UPL news stays indexable.
  - Result: 5–7 stories a day to Google on weekdays, 7–12 at weekends (was 20–25); the sitemap went 661 → 601.
  - Widen this only after Search Console shows the news getting impressions.
- **IndexNow.** The key file `/<INDEXNOW_KEY>.txt` is written by build.py and is live after a deploy. `live_publish.py indexnow()` pings api.indexnow.org with new indexable stories once each (`data/indexnow_sent.json`); this reaches Bing, Yandex, Seznam and others. A failed ping (e.g. before the key file is deployed) is retried next run.
- **Bing Webmaster Tools.** The owner adds the site himself (import from Google Search Console).

## European cups (branch `euro`, 21–22.12, not deployed; all pages noindex, EU_OPEN=False)
- **Live seasons** (2025/26 →): `scripts/fetch_eurocups.py` (daily in fresh.yml) reads the English Wikipedia season
  articles (Football box: date, CET time, clubs as article titles, score, pens, scorers) → data/eurocups.json. UECL
  qualifying is split into two articles «… qualifying (first and second round matches)» / «(third and play-off …)».
- **Past seasons**: `scripts/fetch_euro_wiki_hist.py` (manual workflow «Euro history», resumable, ~100 min a run) →
  data/eurocups_wiki.json: European Cup/UCL 1955–, UEFA Cup/UEL 1971–, UECL 2021–, Cup Winners' Cup 1960–99, Fairs Cup
  1955–71. Results-only backups from GitHub: `scripts/fetch_euro_history.py` (run by hand) → data/eurocups_hist.json
  (engsoccerdata champs.csv for the European Cup/UCL up to 2010/11, openfootball/champions-league CC0 from 2011/12).
  build.py takes Wikipedia when it has ≥90 % of the backup's matches and a final; checked 472 Ukrainian-club matches
  against our archive: all equal (the archive had Milan 3:0 Shakhtar 2004, fixed to 4:0 in build.py).
- **Names/crests**: data/euro_names.json ← Wikidata labels of the club and scorer articles (`fetch_euro_names.py`, daily;
  labels shared by two clubs fall back to Latin, EU_UK_FIX); history names without a Wikipedia title: EU_ALIAS (to our
  league clubs) and EU_HIST_UK. Crests: the «Crests» workflow also covers cup clubs (eu-<slug>, infobox crest only).
- **Pages** (`eu_*` in build.py): /yevrokubky/, /yevrokubky/<liha-chempioniv|liha-yevropy|liha-konferentsii|kubok-kubkiv|
  kubok-yarmarkiv>/[<yyyy-yy>/]. Tabs: Таблиця (league phase, Flashscore-like, zones 1–8 / 9–24) · Групи · Матчі ·
  Плей-оф (ties: legs, aggregate, pens, away goals before 2021, replays) · Кваліфікація · Бомбардири (only matches whose
  goal list adds up) · Архів (winners and finals). Era names: Кубок чемпіонів < 1992/93, Кубок УЄФА < 2009/10.
- **Clubs**: «Єврокубки» tab on UPL and foreign club pages (live seasons). Ukrainian clubs' live cup matches are merged
  into DATA (the archive ends 28.08.2025), opponents get new F ids.
- **Next**: cup tables between deploys (tables.json), opening waves after Search Console data.

## Site doctor (22.12, branch `euro`)
- `scripts/site_doctor.py` checks the built dist/ every Monday in fresh.yml (any day with `--now`): internal links and
  images that 404 (blog/covers count as fine when the live/ fallback or src/covers has them), thin indexable pages
  (<120 words of own text), empty or duplicate titles, empty descriptions → dist/assets/doctor.json. More than 3 broken
  links/images → the run fails and GitHub e-mails the owner. First run 22.12: 16 489 pages, 0 problems apart from
  4 covers of stories that only exist after the euro merge (the bot draws them).
