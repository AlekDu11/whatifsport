# WhatIfSpot connector: listing text (owner submits to the Claude Connectors Directory and the ChatGPT apps directory)

- **Name:** WhatIfSpot
- **URL:** https://whatif-sport.com/mcp/ (Streamable HTTP, stateless, no auth)
- **Short description:** Ukrainian football statistics counted from real matches: head-to-heads, records, tables, fixtures.
- **Long description:** WhatIfSpot answers football questions with numbers from its own database:
  - every match of Ukrainian clubs since 1936;
  - the English Premier League since 1992/93, and La Liga, Serie A, Bundesliga and Ligue 1 since 1995/96;
  - national teams since 1992.
  Every answer comes with the matches it rests on and a link to whatif-sport.com. Read-only; no sign-in; no user data stored; no predictions or betting advice.
- **Tools:**
  - `search_stats(query)`: head-to-heads, records, streaks, opponents, players, titles. Queries are in Ukrainian.
  - `league_table(league)`: the current table.
  - `next_matches(league, club?)`: fixtures and latest results.
- **Privacy:** https://whatif-sport.com/about/#redaktsiia. The server receives only the query text and keeps nothing.
- **Test prompts:**
  1. «Скільки разів Динамо Київ обігрувало Шахтар з 2015 року?» → search_stats «Динамо Київ Шахтар Донецьк з 2015».
  2. «Покажи таблицю УПЛ» → league_table upl.
  3. «Коли наступний матч Арсеналу?» → next_matches eng, club «Арсенал».
  4. «Найбільші перемоги Карпат» → search_stats «найбільші перемоги Карпати Львів».
