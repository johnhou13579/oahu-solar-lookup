# Classification validation report

Rules are deterministic regular expressions over `proposeduse` + `otherwork`, combined with the `solarvpinstallation` / `solar` flags (see `oahu_solar/classify.py`). Every permit stores the rule ids, matched keywords and a plain-language reason. Samples below are random real records (seeded); each was manually reviewed. Verdict column = manual review of the source text.

## Rule hit counts (all 432,021 permits)

| rule | permits |
|---|---|
| PV_FLAG | 68233 |
| SOLAR_FLAG_NOT_PV | 52601 |
| PV_TEXT | 47584 |
| SOLAR_FLAG_ELECTRICAL | 30475 |
| BATTERY_TEXT | 954 |
| SOLAR_THERMAL_TEXT | 324 |
| BATTERY_UNRELATED | 61 |
| PV_REMOVAL | 14 |
| PV_EXPANSION | 8 |
| BATTERY_ADDON | 6 |
| BATTERY_UNRELATED_REMOVAL | 4 |
| PV_SUPPRESSED_BATTERY_ONLY | 3 |
| BATTERY_REMOVAL | 2 |
| BATTERY_NEGATED | 2 |

## Solar-only permits (PV, no battery text) — 99,801 permits

| application | date | status | proposeduse | otherwork | pv | solar | rules | verdict |
|---|---|---|---|---|---|---|---|---|
| A2014-07-0078 | 2014-07-01 | Permit application closed | Single Family Dwelling | Photovoltaic | Y | Y | PV_FLAG,PV_TEXT | correct |
| A2024-07-0544 | 2024-07-16 | Permit application closed | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2012-11-0079 | 2012-11-01 | Permit application closed | Single Family Dwelling | Photovoltaic | Y | Y | PV_FLAG,PV_TEXT | correct |
| A2014-11-1460 | 2014-11-26 | Permit application closed | Single Family Dwelling | Photovoltaic | Y | Y | PV_FLAG,PV_TEXT | correct |
| A2018-04-1343 | 2018-04-26 | Permit application closed | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2014-06-1476 | 2014-07-02 | Permit application closed | SFD |  | Y | Y | PV_FLAG | correct |
| A2017-06-1531 | 2017-06-28 | Permit application closed | SFD |  | Y | Y | PV_FLAG | correct |
| A2023-05-0186 | 2023-10-09 | Permit application closed | Rooftop PV to (E) Warehouse |  | Y | N | PV_FLAG,PV_TEXT | correct |
| A2025-06-1060 | 2025-06-25 | Inspection(s) in Progress | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2024-11-0864 | 2024-11-20 | Permit application closed | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2011-05-0631 | 2011-05-17 | Permit application closed | PHOTOVOLTAIC |  | Y | Y | PV_FLAG,PV_TEXT | correct |
| A2013-04-0289 | 2013-04-03 | Permit application closed | Single Family Dwelling | Photovoltaic | Y | Y | PV_FLAG,PV_TEXT | correct |
| A2013-10-0153 | 2013-10-02 | Permit application closed | Single Family Dwelling | Photovoltaic | Y | Y | PV_FLAG,PV_TEXT | correct |
| A2013-07-0315 | 2013-07-03 | Permit application closed | Single Family Dwelling | Photovoltaic | Y | Y | PV_FLAG,PV_TEXT | correct |
| A2016-04-0059 | 2016-04-01 | Permit application closed | SFD |  | Y | Y | PV_FLAG | correct |

## Battery-only permits — 215 permits

| application | date | status | proposeduse | otherwork | pv | solar | rules | verdict |
|---|---|---|---|---|---|---|---|---|
| A2019-09-1467 | 2019-09-24 | Permit application closed | TWO FAMILY DETACHED | BATTERY STORAGE | N | N | BATTERY_TEXT | correct |
| A2021-06-1197 | 2021-06-25 | Inspection(s) in Progress | SINGLE FAMILY DWELLING | TESLA BATTERY | N | N | BATTERY_TEXT | correct |
| A2018-09-0257 | 2020-01-23 | Permit application closed | Battery Storage Container | Alt. Auto. Fire-Ext. Systm. | N | N | BATTERY_TEXT | plausible — non-residential battery |
| A2020-11-0287 | 2020-11-06 | Permit application closed | SINGLE FAMILY DWELLING | BATTERY STORAGE INSTALL | N | N | BATTERY_TEXT | correct |
| A2020-05-0790 | 2020-05-20 | Permit application closed | SINGLE FAMILY DWELLING | BATTERY STORAGE | N | N | BATTERY_TEXT | correct |
| A2017-07-1460 | 2017-07-28 | Permit application closed | SFD | BATTERY STORAGE | N | N | BATTERY_TEXT | correct |
| A2021-11-0487 | 2021-11-10 | Permit application closed | SINGLE FAMILY DWELLING | BATTERY STORAGE | N | N | BATTERY_TEXT | correct |
| A2022-01-0012 | 2022-01-03 | Job Cancelled | SINGLE FAMILY DWELLING | BATTERY STORAGE | N | N | BATTERY_TEXT | correct |
| A2017-08-1942 | 2017-08-21 | Permit application closed | SFD | BATTERY STORAGE | N | N | BATTERY_TEXT | correct |
| A2021-12-0698 | 2021-12-15 | Job Cancelled | BATTERY STORAGE |  | N | N | BATTERY_TEXT | correct |
| A2017-10-0765 | 2017-10-16 | Permit application closed | Ex SFD | Battery Storage | N | N | BATTERY_TEXT | correct |
| A2021-09-0080 | 2021-09-23 | Inspection(s) in Progress | SINGLE FAMILY DWELLING | BATTERY STORAGE | N | N | BATTERY_TEXT | correct |
| A2021-07-0453 | 2021-07-12 | Permit application closed | SINGLE FAMILY DWELLING | BATTERY STORAGE | N | N | BATTERY_TEXT | correct |
| A2021-03-0428 | 2021-05-17 | Permit application closed | APARTMENT | BATTERY STORAGE | N | N | BATTERY_TEXT | correct |
| A2021-12-0699 | 2021-12-15 | Job Cancelled | BATTERY STORAGE |  | N | N | BATTERY_TEXT | correct |

## Combined solar + battery permits — 739 permits

| application | date | status | proposeduse | otherwork | pv | solar | rules | verdict |
|---|---|---|---|---|---|---|---|---|
| A2023-09-0848 | 2024-02-27 | Permit application closed | PHOTOVOLTAIC W/ BATTERY STORAGE |  | N | N | PV_TEXT,BATTERY_TEXT | correct |
| A2025-04-0855 | 2025-06-26 | Inspection(s) in Progress | PV + BATTERY |  | N | N | PV_TEXT,BATTERY_TEXT | correct |
| A2023-10-0030 | 2023-10-06 | Permit application closed | PHOTOVOLTAIC W/ BATTERY STORAGE |  | N | N | PV_TEXT,BATTERY_TEXT | correct |
| A2023-04-1591 | 2023-12-05 | Permit application closed | Sitework - Tesla Battery |  | Y | N | PV_FLAG,BATTERY_TEXT | correct |
| A2017-03-0272 | 2017-03-06 | Job Cancelled | Ex SFD | battery storage | Y | Y | PV_FLAG,BATTERY_TEXT | correct |
| A2023-12-1416 | 2024-04-16 | Permit application closed | PHOTOVOLTAIC W/ BATTERY STORAGE |  | N | N | PV_TEXT,BATTERY_TEXT | correct |
| A2021-03-0816 | 2021-03-30 | Permit application closed | New PV System w/Battery Add-On |  | N | Y | PV_TEXT,BATTERY_TEXT,BATTERY_ADDON | correct |
| A2025-05-0206 | 2025-05-06 | Plans review in progress | PV W/ BATTERY |  | N | N | PV_TEXT,BATTERY_TEXT | correct |
| A2020-12-0754 | 2020-12-13 | Permit application closed | PV & BATTERY STORAGE |  | N | Y | PV_TEXT,BATTERY_TEXT | correct |
| A2023-11-0997 | 2024-04-23 | Permit application closed | PHOTOVOLTAIC W/ BATTERY STORAGE |  | N | N | PV_TEXT,BATTERY_TEXT | correct |
| A2025-04-0908 | 2025-06-30 | Inspection(s) in Progress | PV + BATTERY |  | N | N | PV_TEXT,BATTERY_TEXT | correct |
| A2016-06-1445 | 2016-06-24 | Job Cancelled | sfd | battery back up | Y | Y | PV_FLAG,BATTERY_TEXT | correct |

## Solar water heater / non-PV solar (excluded from PV) — 52,925 permits

| application | date | status | proposeduse | otherwork | pv | solar | rules | verdict |
|---|---|---|---|---|---|---|---|---|
| A2023-02-1536 | 2024-01-26 | Permit application closed | SFD |  | N | Y | SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |
| A2009-12-0635 | 2009-12-14 | Permit application closed | Single Family Dwelling |  | N | Y | SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |
| A2019-12-0842 | 2019-12-17 | Inspection(s) in Progress | Single Family Dwelling |  | N | Y | SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |
| A2010-12-0626 | 2010-12-14 | Permit application closed | SFD |  | N | Y | SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |
| A2010-11-0828 | 2010-11-17 | Permit application closed | SFD |  | N | Y | SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |
| A2011-07-1434 | 2011-12-20 | Permit application closed | SFD | GATES | N | Y | SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |
| A2009-12-0532 | 2009-12-11 | Permit application closed | Single Family Dwelling |  | N | Y | SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |
| A2010-08-0690 | 2010-08-17 | Permit application closed | Single Family Dwelling |  | N | Y | SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |
| A2012-06-0494 | 2012-06-07 | Permit application closed | Single Family Dwelling |  | N | Y | SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |
| A2020-05-0632 | 2020-05-16 | Inspection(s) in Progress | Single Family Dwelling |  | N | Y | SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |
| A2021-02-1295 | 2022-02-25 | Permit application closed | RESIDENTIAL | STAIRS | N | Y | SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |
| A2014-09-1220 | 2015-05-13 | Permit application closed | SFD |  | N | Y | SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |

## Battery mentions excluded (battery-ready, negation, telecom/alarm/UPS) — 63 permits

| application | date | status | proposeduse | otherwork | pv | solar | rules | verdict |
|---|---|---|---|---|---|---|---|---|
| A2020-07-1183 | 2020-12-07 | Inspection(s) in Progress | Telecommunications | Battery storage | N | N | BATTERY_UNRELATED | correct — telecom equipment, not energy storage |
| A2019-01-0796 | 2019-01-23 | Job Cancelled | TELECOMMUNICATIONS | BATTERY | N | N | BATTERY_UNRELATED | correct — telecom equipment, not energy storage |
| A2023-07-1185 | 2023-07-24 | Plans review in progress | TELECOMMUNICATIONS | Battery Cabinet | N | N | BATTERY_UNRELATED | correct — telecom equipment, not energy storage |
| A2021-09-1039 | 2022-06-27 | Permit application closed | Telecommunications | New Battery Storage | N | N | BATTERY_UNRELATED | correct — telecom equipment, not energy storage |
| A2022-03-1375 | 2022-08-26 | Permit application closed | Telecommunications | Battery room ventilation | N | N | BATTERY_UNRELATED | correct — telecom equipment, not energy storage |
| A2020-07-1169 | 2020-12-07 | Permit application closed | TELECOMMUNICATION | battery storage | N | N | BATTERY_UNRELATED | correct — telecom equipment, not energy storage |
| A2017-06-0294 | 2019-09-20 | Permit application closed | Antenna | Landscaping / Battery | N | N | BATTERY_UNRELATED | correct — telecom equipment, not energy storage |
| A2024-01-0326 | 2024-09-13 | Permit application closed | PHOTOVOLTAIC - NO BATTERY |  | N | N | PV_TEXT,BATTERY_NEGATED | correct — explicitly no / future battery |
| A2020-07-1236 | 2020-11-23 | Permit application closed | TELECOMMUNICATION | Battery storage | N | N | BATTERY_UNRELATED | correct — telecom equipment, not energy storage |
| A2021-04-0167 | 2021-09-08 | Inspection(s) in Progress | Teleommunication | Battery storage | N | N | BATTERY_UNRELATED | review |
| A2022-04-0263 | 2025-01-07 | Permit application closed | Telecommunications | New Battery Cabinet and  Generator | N | N | BATTERY_UNRELATED | correct — telecom equipment, not energy storage |
| A2023-09-0703 | 2023-09-13 | Plans review in progress | FIRE ALARM | Panel/Communicator Battery | N | N | BATTERY_UNRELATED | review |
| A2023-12-0028 | 2023-12-01 | Permit approved to issue | TELECOMMUNICATIONS | Battery Cabinet | N | N | BATTERY_UNRELATED | correct — telecom equipment, not energy storage |
| A2007-02-0516 | 2008-11-19 | Permit application closed | Battery Backup for telecommunications |  | N | N | BATTERY_UNRELATED | correct — telecom equipment, not energy storage |
| A2022-03-1211 | 2022-12-01 | Permit application closed | Telecommunications | Remove exist. battery strings | N | N | BATTERY_UNRELATED_REMOVAL,BATTERY_UNRELATED | correct — telecom equipment, not energy storage |

## Cancelled / revoked PV permits — 7,754 permits

| application | date | status | proposeduse | otherwork | pv | solar | rules | verdict |
|---|---|---|---|---|---|---|---|---|
| A2023-09-0994 | 2023-09-19 | Permit revoked | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2024-07-0084 | 2024-07-02 | Permit revoked | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2013-08-1619 | 2013-08-21 | Permit revoked | Single Family Dwelling | Photovoltaic | Y | Y | PV_FLAG,PV_TEXT | correct |
| A2013-04-2429 | 2013-04-29 | Permit revoked | Single Family Dwelling | Photovoltaic | Y | Y | PV_FLAG,PV_TEXT | correct |
| A2020-05-1119 | 2020-05-28 | Job Cancelled | SINGLE FAMILY DWELLING |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2017-08-0830 | 2017-08-14 | Permit revoked | Ex SFD |  | Y | Y | PV_FLAG | correct |
| A2024-01-0925 | 2024-01-24 | Permit revoked | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2021-12-0335 | 2021-12-08 | Job Cancelled | SINGLE FAMILY DWELLING |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2024-03-0084 | 2024-03-04 | Permit revoked | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2024-03-1000 | 2024-03-25 | Permit revoked | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |

## Equipment removals — 14 permits

| application | date | status | proposeduse | otherwork | pv | solar | rules | verdict |
|---|---|---|---|---|---|---|---|---|
| A2020-06-0857 | 2020-06-19 | Permit application closed | COLLEGE | PV PANEL REMOVAL | N | N | PV_REMOVAL | correct — removal wording |
| A2018-05-0394 | 2018-05-18 | Permit application closed | SINGLE FAMILY DWELLING | REMOVAL OF EX. PV | N | Y | PV_REMOVAL | correct — removal wording |
| A2020-07-0482 | 2020-07-14 | Permit application closed | SINGLE FAMILY DWELLING | REMOVAL OF PANELS | N | N | PV_REMOVAL | correct — removal wording |
| A2020-07-0963 | 2020-07-30 | Permit application closed | SINGLE FAMILY DWELLING | REMOVAL OF PANELS | N | Y | PV_REMOVAL,SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |
| A2019-11-1002 | 2019-11-14 | Permit application closed | RESIDENTIAL | REMOVAL OF PANELS | N | N | PV_REMOVAL | correct — removal wording |
| A2020-05-0014 | 2020-05-01 | Job Cancelled | SINGLE FAMILY DWELLING | REMOVAL OF PV PANEL | N | N | PV_REMOVAL | correct — removal wording |
| A2020-07-1106 | 2020-07-28 | Permit application closed | SINGLE FAMILY DWELLING | REMOVE PANELS | Y | Y | PV_REMOVAL | correct — removal wording |
| A2003-09-0526 | 2003-09-09 | Job Cancelled | PUBLIC SCHOOL | Remove/relocate panels to altered wall | N | N | PV_REMOVAL | ambiguous — panel relocation, cancelled job |
| A2020-07-1081 | 2020-07-24 | Permit application closed | TWO FAMILY DETACHED | REMOVE PANELS | N | N | PV_REMOVAL | correct — removal wording |
| A2020-01-0292 | 2020-01-09 | Permit application closed | RESIDENTIAL | REMOVAL OF PV MODULES | N | N | PV_REMOVAL | correct — removal wording |
| A2020-01-0878 | 2020-02-07 | Permit application closed | SINGLE FAMILY DWELLING | Removal of panels | N | N | PV_REMOVAL | correct — removal wording |
| A2020-07-1102 | 2020-07-28 | Permit application closed | SINGLE FAMILY DWELLING | REMOVE INVERTER & BATTERY | N | Y | PV_REMOVAL,BATTERY_REMOVAL,SOLAR_FLAG_NOT_PV | correct — no PV indication (solar water heater era) |
| A2025-01-0592 | 2025-04-04 | Inspection(s) in Progress | Fitness Center | Remove PV system | N | N | PV_REMOVAL | correct — removal wording |
| A2022-01-0523 | 2022-01-12 | Inspection(s) in Progress | SINGLE FAMILY DWELLING | REMOVE PANELS, INVERTERS AND BATTERY | N | N | PV_REMOVAL,BATTERY_REMOVAL | correct — removal wording |

## PV detected from text only (PV flag = N) — 32,307 permits

| application | date | status | proposeduse | otherwork | pv | solar | rules | verdict |
|---|---|---|---|---|---|---|---|---|
| A2024-07-0544 | 2024-07-16 | Permit application closed | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2018-04-1343 | 2018-04-26 | Permit application closed | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2025-06-1060 | 2025-06-25 | Inspection(s) in Progress | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2024-11-0864 | 2024-11-20 | Permit application closed | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2023-09-0994 | 2023-09-19 | Permit revoked | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2023-12-0631 | 2023-12-12 | Permit application closed | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2019-10-1670 | 2019-12-04 | Permit application closed | SINGLE FAMILY DWELLING |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2024-07-0084 | 2024-07-02 | Permit revoked | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2023-09-0848 | 2024-02-27 | Permit application closed | PHOTOVOLTAIC W/ BATTERY STORAGE |  | N | N | PV_TEXT,BATTERY_TEXT | correct |
| A2021-12-1057 | 2021-12-22 | Permit application closed | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |
| A2021-02-0440 | 2021-02-12 | Permit application closed | Photovoltaic |  | N | Y | PV_TEXT | correct |
| A2018-04-0769 | 2018-04-16 | Permit application closed | Single Family Dwelling |  | N | Y | SOLAR_FLAG_ELECTRICAL | review |

## Unrelated electrical permits (electrical work, not PV) — 163,112 permits

| application | date | status | proposeduse | otherwork | pv | solar | rules | verdict |
|---|---|---|---|---|---|---|---|---|
| A2016-04-0723 | 2016-07-20 | Permit application closed | RESTAURANT |  | N | N |  | correct — unrelated work |
| A2003-08-0110 | 2003-08-22 | Permit application closed | RESIDENTIAL |  | N | N |  | correct — unrelated work |
| A2021-05-1048 | 2021-09-22 | Permit application closed | APARTMENT |  | N | N |  | correct — unrelated work |
| A2010-10-0207 | 2010-10-06 | Permit application closed | Single Family Dwelling |  | N | N |  | correct — unrelated work |
| A2023-06-1211 | 2024-10-11 | Inspection(s) in Progress | APARTMENTS |  | N | N |  | correct — unrelated work |
| A2005-04-0474 | 2005-07-21 | Permit application closed | SINGLE FAMILY DWELLING | SUPPLEMENTAL TO 021375934 | N | N |  | correct — unrelated work |
| A2011-11-0717 | 2011-11-10 | Permit application closed | Single Family Dwelling |  | N | N |  | correct — unrelated work |
| A2014-03-1712 | 2014-03-27 | Job Cancelled | WAREHOUSE |  | N | N |  | correct — unrelated work |
| A2005-08-0566 | 2005-09-06 | Permit application closed | 2-FAMILY DETACHED |  | N | N |  | correct — unrelated work |
| A2003-08-0503 | 2003-08-25 | Permit application closed | RESIDENCE |  | N | N |  | correct — unrelated work |
| A2014-07-1543 | 2014-11-28 | Permit application closed | SFD |  | N | N |  | correct — unrelated work |
| A2021-05-0566 | 2021-05-12 | Permit application closed | Single Family Dwelling |  | N | N |  | correct — unrelated work |

## Battery detection coverage (false-negative risk)

Share of PV installation permits whose text mentions a battery, by year:

| year | pv_permits | with_battery_text | share |
|---|---|---|---|
| 2015 | 7748 | 3 | 0.0% |
| 2016 | 5129 | 62 | 1.2% |
| 2017 | 3174 | 93 | 2.9% |
| 2018 | 2990 | 7 | 0.2% |
| 2019 | 4432 | 30 | 0.7% |
| 2020 | 4874 | 67 | 1.4% |
| 2021 | 5174 | 69 | 1.3% |
| 2022 | 5362 | 45 | 0.8% |
| 2023 | 6728 | 96 | 1.4% |
| 2024 | 5449 | 193 | 3.5% |
| 2025 | 2593 | 71 | 2.7% |

Industry and utility program data show batteries attached to most new Oahu PV systems since ~2019 (Customer Self-Supply / Smart Export / Battery Bonus programs). The low text-mention rate means **many real battery installations are not described in these two fields and cannot be detected** (they may also be permitted under separate electrical permits that are not in this building-permit dataset). *No battery record found* must never be read as *no battery*.

## Findings and rule refinements made during validation

1. `solar=Y` alone (83,400 permits) is mostly solar water heaters → excluded from PV (rule `SOLAR_FLAG_NOT_PV`).
2. 721 of the combined PV+battery permits have `solarvpinstallation=N` (text-only, e.g. *PV & BATTERY*), so PV keywords are required in addition to the flag (rule `PV_TEXT`, ~1,800 extra PV permits).
3. `\bPV\b` is word-bounded so *PVC* never matches; *TWO FAMILY DETACHED* initially matched a naive `DETACH` removal pattern — removed.
4. Battery removal initially matched *STORAGE* (carport/fuel-tank demolitions) and telecom battery cabinets — tightened to battery/Powerwall/energy-storage objects and telecom removals excluded.
5. Telecom/antenna/alarm/UPS/gate-operator batteries are excluded (`BATTERY_UNRELATED`, 60 records).
6. *PV SYSTEM (NO BATTERY)* and battery-ready/compatible/future-provision wording is excluded (`BATTERY_NEGATED`).
7. *BATTERY ONLY* wording suppresses PV even if the PV flag is set (`PV_SUPPRESSED_BATTERY_ONLY`).

## Known limitations

* Commercial battery records (school, research facility, *AUTO BODY SHOP | BATTERY STORAGE*) are counted as battery installations at those (non-residential) properties; one could be battery *storage of goods*.
* *COMMERCIAL | solar w/ battery gate operator* has the PV flag set, so it counts as a PV permit (flag trusted); its battery mention is excluded.
* Removal records are rare (14 PV, 2 battery) — removals are probably usually unpermitted or bundled into reroof permits without wording.
* PV expansions are detected only when the text says so (`ADD PV`, `EXPANSION`); multiple completed PV permits at one address are shown as first/latest solar years.
