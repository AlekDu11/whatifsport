# WhatIfSpot — project brief for Claude

Owner: AlekDu11 (also owns WhatIfStack — github.com/AlekDu11/whatif-invest). Claude acts as product + engineering + data + SEO.

## What it is
Ukrainian football history in numbers: a page for every Ukrainian club with charts, records, opponents and seasons, and later an AI field where people ask questions in plain words. AI never invents numbers: question → query to our data → exact numbers → plain-language explanation + the list of matches behind it.

## Scope (owner 2026-12-12)
Start with UKRAINE ONLY (≈335 indexable pages at full size), make every page right, then grow. No historical betting odds. Own domain, separate from whatifstack.com.

## Architecture (same pattern as WhatIfStack)
- data/matches.json from scripts/import_archive.py (archive: schochastics/football-data, ODC-By — credit it in the footer and /about/).
- scripts/build.py — static site into dist/, Python stdlib only; Vercel runs it (vercel.json).
- Fresh UPL matches after the archive: scripts/fetch_upl.py reads the official calendar on upl.ua (free; season ids in SEASONS — add the new season's id every summer from the season switcher) → data/fresh.json, run daily by .github/workflows/fresh.yml (first run with backfill=true). build.py merges archive + fresh and recomputes everything.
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
