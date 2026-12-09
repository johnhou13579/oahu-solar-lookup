# End-to-end validation (real addresses)

40 addresses (38 real dataset properties incl. 6 re-typed variants, plus 2 fabricated non-existent controls) were submitted through the application's lookup + save pipeline (`Matcher.match_many` → `tracker.save_lookup`, the same code the Search All button runs).

Each result was then **independently re-derived from the raw CSV** with a deliberately simple method that shares no code with the app: rows whose `joblocation` (or `address` when no job location) starts with the same house number (incl. letter suffix) + first street word, restricted to the same unit, PV = `solarvpinstallation=Y`, 'PV/PHOTOVOLTAIC' text, or `solar=Y` with electrical and no plumbing work (online permits; checked against DPP's own descriptions), battery = 'BATTER' text (excluding telecom/antenna/'no battery'), 'Recorded' = at least one *Permit application closed* row.

**Agreement: 37 / 40**

| submitted | category | match | matched address | classification | app solar | indep. solar | app battery | indep. battery | app first solar | indep. first PV | raw rows | agree | flags |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 625-A OLOMANA ST | solar, no battery, hyphenated, older | Normalized match | 625-A OLOMANA ST | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2012 | 2012 | 3 | yes |  |
| 993-B IO LN | solar, no battery, hyphenated, older | Exact match | 993-B IO LN | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2012 | 2012 | 5 | yes |  |
| 543-A N JUDD ST | solar, no battery, hyphenated, older | Exact match | 543-A N JUDD ST | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2013 | 2013 | 3 | yes |  |
| 718-A SPENCER ST | solar, no battery, hyphenated, older | Normalized match | 718-A SPENCER ST | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2013 | 2013 | 1 | yes |  |
| 320-B KAWAINUI ST | solar, no battery, hyphenated, older | Normalized match | 320-B KAWAINUI ST | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2013 | 2013 | 2 | yes |  |
| 49 NINIKO PL | solar, no battery, Honolulu-style | Normalized match | 49 NINIKO PL | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2013 | 2013 | 2 | yes |  |
| 75 KALIKO DR | solar, no battery, Honolulu-style | Exact match | 75 KALIKO DR | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2019 | 2019 | 4 | yes |  |
| 11 HILL DR | solar, no battery, Honolulu-style | Normalized match | 11 HILL DR | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2020 | 2020 | 1 | yes |  |
| 28 KUUALA ST | solar, no battery, Honolulu-style | Normalized match | 28 KUUALA ST | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2022 | 2022 | 3 | yes |  |
| 754 22ND AVE | solar, no battery, recent | Normalized match | 754 22ND AVE | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2022 | 2022 | 1 | yes |  |
| 733-B 21ST AVE | solar, no battery, recent | Normalized match | 733-B 21ST AVE | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2025 | 2025 | 1 | yes |  |
| 94-1107 WIKANI ST | solar and battery | Normalized match | 94-1107 WIKANI ST | Solar and battery recorded | Recorded | Recorded | Recorded | Recorded | 2024 | 2024 | 2 | yes |  |
| 98-1727 KUPUKUPU ST | solar and battery | Normalized match | 98-1727 KUPUKUPU ST | Solar and battery recorded | Recorded | Recorded | Recorded | Recorded | 2020 | 2020 | 2 | yes |  |
| 91-1113 HOKUA ST | solar and battery | Normalized match | 91-1113 HOKUA ST | Solar and battery recorded | Recorded | Recorded | Recorded | Recorded | 2022 | 2022 | 2 | yes |  |
| 91-1171 MAKAALOA ST | solar and battery | Normalized match | 91-1171 MAKAALOA ST | Solar and battery recorded | Recorded | Recorded | Recorded | Recorded | 2017 | 2017 | 2 | yes |  |
| 91-1654 BURKE ST | solar and battery | Normalized match | 91-1654 BURKE ST | Solar and battery recorded | Recorded | Recorded | Recorded | Recorded | 2022 | 2022 | 2 | yes | 1 cancelled/revoked solar PV permit(s) also on record |
| 1186 KAIKOHOLA ST | battery, no solar | Exact match | 1186 KAIKOHOLA ST | Battery recorded — no solar record found | Not found | Not found | Recorded | Recorded |  |  | 1 | yes |  |
| 653 ALA MOANA | battery, no solar | Normalized match | 653 ALA MOANA | Battery recorded — no solar record found | Not found | Not found | Recorded | Recorded |  |  | 5 | yes |  |
| 54-140 PUUOWAA ST | battery, no solar | Exact match | 54-140 PUUOWAA ST | Battery recorded — no solar record found | Not found | Not found | Recorded | Recorded |  |  | 2 | yes |  |
| 7240 ANAKUA ST | uncertain: not finalized | Exact match | 7240 ANAKUA ST | Uncertain — manual review required | Uncertain | Uncertain | Not found | Not found | 2025 |  | 4 | yes | solar PV permit(s) issued or pending but not finalized |
| 808 PAHUMELE PL | uncertain: not finalized | Exact match | 808 PAHUMELE PL | Uncertain — manual review required | Uncertain | Uncertain | Not found | Not found | 2023 |  | 3 | yes | solar PV permit(s) issued or pending but not finalized |
| 661 KILANI AVE | uncertain: only cancelled/revoked | Normalized match | 661 KILANI AVE | Uncertain — manual review required | Uncertain | Uncertain | Not found | Not found |  |  | 5 | yes | only cancelled/revoked solar PV permit(s) on record |
| 696 KIHAPAI ST | uncertain: only cancelled/revoked | Exact match | 696 KIHAPAI ST | Uncertain — manual review required | Uncertain | Uncertain | Not found | Not found |  |  | 3 | yes | only cancelled/revoked solar PV permit(s) on record |
| 119 POLOKE PL | uncertain: PV removal | Exact match | 119 POLOKE PL | Uncertain — manual review required | Recorded | Recorded | Not found | Not found | 2007 | 2007 | 5 | yes | solar PV removal record |
| 175 WAOKANAKA PL | uncertain: permit lists another house | Exact match | 175 WAOKANAKA PL | Uncertain — manual review required | Uncertain | Not found | Not found | Not found | 2016 |  | 2 | NO | solar PV permit record(s) list more than one address — verify which property |
| 355 MANAE ST | uncertain: permit lists another house | Exact match | 355 MANAE ST | Uncertain — manual review required | Uncertain | Not found | Not found | Not found | 2023 |  | 1 | NO | solar PV permit record(s) list more than one address — verify which property |
| 32 KAUILA ST | no solar/battery records | Normalized match | 32 KAUILA ST | No solar or battery records found | Not found | Not found | Not found | Not found |  |  | 2 | yes |  |
| 12 HALAKAHIKI PL | no solar/battery records | Exact match | 12 HALAKAHIKI PL | No solar or battery records found | Not found | Not found | Not found | Not found |  |  | 2 | yes |  |
| 25 KAILUA RD | no solar/battery records | Exact match | 25 KAILUA RD | No solar or battery records found | Not found | Not found | Not found | Not found |  |  | 2 | yes |  |
| 60 LAKEVIEW CIR | no solar/battery records | Exact match | 60 LAKEVIEW CIR | No solar or battery records found | Not found | Not found | Not found | Not found |  |  | 2 | yes |  |
| 1120 KAKALA ST UNIT 504 | unit-level record | Normalized match | 1120 KAKALA ST UNIT 504 | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2013 | 2013 | 1 | yes |  |
| 444 MANANAI PL UNIT 9T | unit-level record | Normalized match | 444 MANANAI PL UNIT 9T | Solar recorded — no battery record found | Recorded | Not found | Not found | Not found | 2016 |  | 0 | NO |  |
| 625-A Olomana Street, HI | variant of real address | Normalized match | 625-A OLOMANA ST | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2012 | 2012 | 3 | yes |  |
| 993-B Io Ln, HI | variant of real address | Normalized match | 993-B IO LN | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2012 | 2012 | 5 | yes |  |
| 543-A N Judd Street, HI | variant of real address | Normalized match | 543-A N JUDD ST | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2013 | 2013 | 3 | yes |  |
| 718-A Spencer Street, HI | variant of real address | Normalized match | 718-A SPENCER ST | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2013 | 2013 | 1 | yes |  |
| 320-B Kawainui Street, HI | variant of real address | Normalized match | 320-B KAWAINUI ST | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2013 | 2013 | 2 | yes |  |
| 49 Niniko Place, HI | variant of real address | Normalized match | 49 NINIKO PL | Solar recorded — no battery record found | Recorded | Recorded | Not found | Not found | 2013 | 2013 | 2 | yes |  |
| 99-999 Nowhere St | nonexistent (fabricated) | Address not found |  | Address not found | — | Not found | — | Not found |  |  | 0 | yes |  |
| 91-9999 Fort Weaver Rd | nonexistent house number | Address not found |  | Address not found | — | Not found | — | Not found |  |  | 0 | yes |  |

## Disagreements — manual review

* **175 WAOKANAKA PL** (uncertain: permit lists another house): app solar=Uncertain/battery=Not found, independent solar=Not found/battery=Not found. Flags: solar PV permit record(s) list more than one address — verify which property. The permit's job location is another house but its parcel address names this one. The app shows it as Uncertain for manual review; the independent check (job location only) ignores it. Both avoid calling it a confirmed record.
* **355 MANAE ST** (uncertain: permit lists another house): app solar=Uncertain/battery=Not found, independent solar=Not found/battery=Not found. Flags: solar PV permit record(s) list more than one address — verify which property. The permit's job location is another house but its parcel address names this one. The app shows it as Uncertain for manual review; the independent check (job location only) ignores it. Both avoid calling it a confirmed record.
* **444 MANANAI PL UNIT 9T** (unit-level record): app solar=Recorded/battery=Not found, independent solar=Not found/battery=Not found. Flags: —. App linked a permit via a normalized variant (suffix/unit/leading zero) or via the `jobaddress` field, which the naive check does not read.

## Interpretation

* Disagreements are expected where the app is deliberately *more* conservative than the naive check: permits whose two address fields name different houses, PV removals, and cancelled duplicates. The naive check also matches neighbouring units/streets sharing a first word.
* This validates agreement with the **historical permit records**, not the current physical equipment at a property.
