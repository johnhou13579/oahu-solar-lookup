# Dataset inspection report

Source: [Building Permits - January 1, 2005 through June 30, 2025](https://data.honolulu.gov/d/4vab-c87q) — City & County of Honolulu DPP, Socrata id `4vab-c87q`.
Downloaded from `https://data.honolulu.gov/api/v3/views/4vab-c87q/export.csv?accessType=DOWNLOAD` on 2026-12-08T22:17:00-10:00 (HTTP 200, text/csv, 321,518,887 bytes, sha256 `073046a17bf7aa7a…`).

Portal description: *"This file is a static view of Building Permit data… This snapshot was created on August 11, 2025. It will be updated in the first quarter of 2027."* Publishing agency: DPP; update frequency: quarterly (file upload).

**Usage terms:** the dataset's metadata lists no license or attribution requirement (`license: null`). It is published on the City's open-data portal (data.honolulu.gov), which is governed by the portal's general terms of use. The app keeps attribution to the City & County of Honolulu DPP and only uses the data locally. Parcel coordinates come from the State of Hawaii Statewide GIS Program's public ArcGIS service ("Oahu Parcels"), which the State distributes as a public service, with HOLIS (C&C Honolulu) as the maintaining agency.

## Row count & schema

* Rows downloaded: **432,021** (portal metadata reports 432,021 non-null `objectid`) — all imported (`permits` table: 432021).
* Columns: **77** — `acceptedvalue`, `addition`, `alteration`, `buildingpermitno`, `buildingpermittype`, `contractor`, `contractorelectrical`, `contractorplumbing`, `curbingtypes`, `demolition`, `electricalwork`, `estimatedvalueofwork`, `externalfilenum`, `fence`, `finalstories`, `floodhazardcomplied`, `floodhazardexempt`, `foundationonly`, `issuedate`, `newbuilding`, `numroomsadd`, `numroomsdel`, `occupancygroupassessed`, `occupancygroupcategory`, `occupancygroupresidential`, `otherwork`, `planmaker`, `plumbingwork`, `pool`, `proposeduse`, `repair`, `retainingwall`, `shellonly`, `sidewalktypes`, `statusdescription`, `tmk`, `totalfloorarea`, `typesofconstructionactual`, `typesofconstructionmin`, `bpfeescollected`, `ownershipassessed`, `structurecode`, `createddate`, `completeddate`, `commercialresidential`, `electricalmeteronly`, `ohana`, `solar`, `solarvpinstallation`, `accessorydwellingunitadu`, `applicant`, `bpfeecalculation`, `cityproject`, `datereviewscompleted`, `externalid`, `isstateespprojectbp`, `isstateespprojectsd`, `jobaddress`, `joblocation`, `locationpermitissued`, `numunitsadd`, `numunitsdel`, `objectid`, `processreviewtype`, `stateproject`, `statusid`, `tmklookup`, `coissued`, `requireaffidavit`, `existingfloorarea`, `finalcoissued`, `relocationfrom`, `relocationto`, `requirerestrictivecovenant`, `newfloorarea`, `electricvehiclecharger`, `address`

## Identifiers & duplicates

| field | non-blank | unique | duplicates |
|---|---|---|---|
| objectid | 432021 | 432021 | 0 |
| buildingpermitno | 373166 | 373166 | 0 |
| externalfilenum | 432021 | 432021 | 0 |
| externalid | 432021 | 432021 | 0 |

`objectid` is unique and used as the primary key. `buildingpermitno` (BP number) is blank for 58,855 applications that never received a permit (mostly cancelled / pending). `externalfilenum` (e.g. `A2024-02-0878`) is the application number shown in DPP systems.

## Missing data

| check | rows |
|---|---|
| blank `address` | 6538 |
| blank `joblocation` | 4441 |
| blank both address fields | 3023 |
| blank `tmk` | 3330 |
| blank `proposeduse` and `otherwork` (no description text) | 20435 |
| permits not linkable to any parseable address | 3457 |

## Address & description fields (what exists, what does not)

* **No free-text 'description of work' column exists in this export.** The only descriptive text fields are `proposeduse` (e.g. *Single Family Dwelling*, *PV & BATTERY*) and `otherwork` (e.g. *Photovoltaic*, *Battery Storage*). Classification therefore combines these two fields with flags.
* Address fields: `address` (DPP-standardised parcel address with community + ZIP, e.g. *91-823 LAWALU PL Ewa Beach 96706*), `joblocation` (applicant-entered job site — often more specific, e.g. an ADU *1106-A*), `jobaddress` (rarely used free text).
* TMK: `tmk` (8-digit zone/section/plat/parcel, comma-separated when several; values starting with `*` are internal ids, not TMKs) and `tmklookup`.
* Contractor: `contractor` (name + address + licence + phone — only the name is kept), `contractorelectrical` (name; used as the PV installer when present).
* Dates: `createddate`, `issuedate`, `completeddate`. No latitude/longitude fields exist.

## Permit statuses

| statusdescription | rows |
|---|---|
| Permit application closed | 336307 |
| Job Cancelled | 46481 |
| Inspection(s) in Progress | 26994 |
| Permit revoked | 9349 |
| Plans review in progress | 6152 |
| Cancelled - No Plans Uploaded | 1957 |
| Start | 1950 |
| Permit approved to issue | 1643 |
| Denied | 678 |
| Working | 184 |
| Partial refund issued | 172 |
| Full refund issued | 68 |
| Printed Building Permit Application | 31 |
| Model review only - no BP issued | 20 |
| Automatic approval route determined | 14 |
| Routing determined | 8 |
| Fees paid | 7 |
| Agency routing determined | 4 |
| One Time review process | 2 |

All 62,325 closed PV permits have both an issue date and a completed date, so *Permit application closed* is treated as completed. *Inspection(s) in Progress* = issued, not finalized.

## Dedicated solar classifications

Two Y/N fields exist: `solarvpinstallation` (photovoltaic) and `solar` (broader).

| solar \ solarvpinstallation | N | Y |
|---|---|---|
| N | 279,987 | 717 |
| Y | 83,800 | 67,517 |

83,800 records have `solar=Y` but `solarvpinstallation=N`; 62% of those also have plumbing work — they are predominantly solar water heaters (required on new Oahu homes since 2010). The `solar` flag alone is therefore **not** treated as PV.

There is **no** battery flag. Battery storage must be extracted from `proposeduse`/`otherwork` text; only ~1,000 records mention batteries at all.

* `createddate`: 1999-09-23 → 2025-06-30 (0 blank)
* `issuedate`: 1999-09-23 → 2025-07-01 (59,137 blank)
* `completeddate`: 2005-01-02 → 2025-07-01 (37,011 blank)

Although titled 2005–2025, `createddate` reaches back to 1999 for applications still open in 2005.

## PV-flagged permits by application year

| year | PV-flag permits |
|---|---|
| 2007 | 7 |
| 2008 | 484 |
| 2009 | 1032 |
| 2010 | 2391 |
| 2011 | 5664 |
| 2012 | 17044 |
| 2013 | 13391 |
| 2014 | 6842 |
| 2015 | 7679 |
| 2016 | 5036 |
| 2017 | 2402 |
| 2018 | 1118 |
| 2019 | 1222 |
| 2020 | 1128 |
| 2021 | 716 |
| 2022 | 568 |
| 2023 | 614 |
| 2024 | 658 |
| 2025 | 238 |
