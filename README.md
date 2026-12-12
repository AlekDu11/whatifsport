# WhatIfSpot

Ukrainian football history in numbers and charts — every Ukrainian club since 1936: USSR league, Ukrainian Premier League, European cups. Sister project of [WhatIfStack](https://whatifstack.com).

## How it works

```
data/teams.json        Ukrainian clubs: slug, Ukrainian/English name, city, archive identities (merges/renames)
data/names_uk.json     Ukrainian names for frequent foreign opponents and countries
data/matches.json      every match of a Ukrainian club — made by scripts/import_archive.py
scripts/import_archive.py  archive parquet → data/matches.json (needs pandas + pyarrow; run locally or in Actions)
scripts/build.py       static site → dist/ (Python stdlib only); Vercel runs it on deploy
src/style.css          styles
```

Build locally: `python3 scripts/build.py`, then open `dist/`.

Data: [schochastics/football-data](https://github.com/schochastics/football-data), Open Data Commons Attribution License (ODC-By 1.0).
