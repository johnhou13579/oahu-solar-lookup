# Oahu Solar Lookup

A local tool for checking whether Oahu addresses have **historical solar PV and battery permits**, then
tracking and mapping those properties while you canvass. It runs entirely on your own machine:
Python, Streamlit and SQLite, with no accounts, cloud services or paid APIs.

> Historical Honolulu permit records through June 30, 2025. Newer installations, unpermitted work, and
> equipment changes may not be reflected.

## Quick start

```bash
cd BatteryFinder
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/ingest.py          # first run: downloads ~430k permits + Oahu parcels, builds data/permits.db (~1–2 min)
streamlit run app.py              # open http://localhost:8501
```

Requires Python 3.10 or newer (developed on 3.14). The first ingest downloads about 300 MB of public data, and the database takes about 500 MB.
After that, searching makes **no network requests**.

## Data sources

| Data | Source | Used for |
|---|---|---|
| Building permits 2005 – 6/30/2025 (432,021 rows) | City & County of Honolulu DPP, open-data dataset `4vab-c87q` (static snapshot) | permits, solar/battery classification |
| Oahu TMK parcel polygons | State of Hawaii Statewide GIS Program, `ParcelsZoning/MapServer/11` | map coordinates (parcel centroids) |
| Battery permits, all years to today (new City permit system) | honolulu.my.site.com public permit search (`python -m oahu_solar.portal`) | Sunrun Homes: 🔋 when TMK **and** house number match (or the lot's only home), else "no battery permit found" — no per-lot check needed |
| Map tiles | OpenStreetMap / Esri World Imagery | map background only |

From the permit records only the **contractor business name** is stored. Applicant, owner and planmaker
names are not imported. The one exception is shown, not stored: Quick Check and Sunrun Homes show a checked
home's **current owners of record** from the City property page's Owners tab (👤). If the solar-era permit was
filed under a different name, a small note says so ("2016 permit under … — sold since?"). Names are kept only
in the app's one-day memory cache, never in a database.

## What the app does

* **Quick Check** (the default page, built for phones): paste one or more addresses and tap **Check**.
  For each address the app finds the parcel's TMK, then reads that parcel's permit list from the City's
  DPP website and shows each **description, with battery words highlighted**. You don't have to split
  house numbers the way DPP's own search needs. This catches batteries the open dataset misses: its
  description field is often blank, so for example "New Solar Photovoltaic Installation with Battery
  Storage" on 87-890 Hakeakea St appears only on DPP. Quick Check is the only page that goes online
  (about 3 small requests per address, cached for a day, at most 25 addresses per check). The name at the
  start of a description is shown once as 👤 on the card instead of inside the text, and nothing from DPP is
  stored. Each card also shows the
  **installer** (the permit contractor, from the local data). Installers in `YOUR_BRANDS`
  (`oahu_solar/config.py`, default Sunrun + Vivint) get a ⭐. Each address is checked as soon as you
  leave the box, so the routine is: copy in Terros → switch → paste on a new line → switch back.
  The newest result shows on top.

  When DPP's site can't be read, the card is built from data shipped with the app instead (open-data permits plus
  the battery permits pulled from the City's new permit system) and says so, with the dates that data runs through.
* **Sunrun Homes**: every Oahu home whose solar permit was installed by Sunrun or Vivint (about 11,000,
  from the permit contractor field; brands set in `YOUR_BRANDS`). Search a street, neighborhood, town or
  ZIP to get the homes in house-number order. **Check batteries** reads each home's City permit
  descriptions (25 per page) and marks it 🔋 battery mentioned / ☀️ solar, no battery wording / ⚪.
  For condo units and lots with several houses, only that home's own permits count. List and map views
  are included, with a "show my location" button and directions. Each home has a pitch line
  ("Vivint 2013 · 22 panels · 13 yrs old · no battery on record"), a **Copy address** button for looking
  it up in Terros, and a **Walking route** order: pick the home you're at, and the rest are ordered by
  the shortest straight-line walk, drawn on the map. **🗺 Map**, the one the page opens in, is one map of Oahu with
  every Sunrun/Vivint home already on it (🟢 no battery, 🔴 battery, grey not settled; teal knocked, orange not home,
  brown not interested). It opens where you are (blue "You" dot that follows you; back where you left it if that was
  in the last 20 minutes), you drag and zoom it anywhere, the color chips filter it, and the list under it shows the
  homes on screen, nearest to the middle first (40 at most; zoom in to narrow it). Red homes show their battery permit from the
  City's new permit system (number, date, status; every battery permit and its work under Permit details). 📍 goes back to you; the search box
  finds an address. **Area** searches a street, neighborhood or ZIP. Results show as a map with a scrolling list (stacked on a phone, list on the left on a
  desktop): tap a home to find its dot, tap a dot to find the home. One color key (🟢 no battery — knock,
  🔴 has battery, grey not checked, dark grey couldn't read, 🟣 no solar found) colors the dots and the list, and tapping a color hides
  or shows it. **Check next 25 unchecked** keeps your zoom and scroll. Each no-battery home has **✓ Knocked** (teal),
  **🚪 Not home** (orange — come back) and **✋ Not interested** (brown); tapping the same one again takes it back.
  Every tap is kept with its time, and **📅 Visits** shows them day by day (Hawaii time) on a map, plus a
  "come back" list of the homes nobody answered. ⬇ CSV downloads the homes shown. Check results are saved too
  (`data/checks.db`, a separate file a permit rebuild never touches), so an area checked once shows its colors
  next time without asking the City again; **🔄 Re-check** reads the City's site afresh. With `SUPABASE_URL` and
  `SUPABASE_KEY` set (tables `saved_homes` and `dpp_lookups`, see `deploy/README.md`), Knocked marks and the
  check results are shared between devices; without them each device keeps its own. Every home can have **💬 notes** (kept and shared the same way as Knocked marks). Homes marked
  🚪 Not home get **📞 Find phone**: the owner's numbers from BatchData's skip trace (about 7¢ a home;
  `BATCHDATA_API_KEY` in the environment, Streamlit secrets or `.env`). Only numbers that are connected and not on
  the Do Not Call list are shown, none for a known phone-law litigator, and each home is looked up once ever (kept in
  `saved_homes`, or `data/phones.json` without sync). Every home shows 📋 Copy, 🏛 City permits and
  🧭 Directions without opening it. Map dots mark the center of each lot (the City's address points
  are also lot centers), so Directions use the street address instead. Homes whose permit names a
  subcontractor instead of Sunrun/Vivint are not listed.
* **Bulk Lookup**: paste addresses or upload a CSV. Input is limited to 5,000 addresses per search, and
  1,000 addresses take well under a second. Duplicate addresses are detected. Every address gets a
  match level: Exact, Normalized, Possible or Ambiguous (you choose the right candidate), or Not found.
  A permit is never assigned to a different house number.
* **Classification**: each property is classified from its permit records as one of: *Solar recorded,
  no battery record found* · *Solar and battery recorded* · *Battery recorded, no solar record found* ·
  *No solar or battery records found* · *Uncertain, manual review required*. Cancelled, revoked,
  unfinished and removal permits, and permits that name two addresses, send a property to *Uncertain*.
  Every property shows the reasons and the underlying permit records, with a link to DPP.
* **Battery retrofit candidates**: a filter for properties with solar recorded and no battery record,
  with solar age buckets and a minimum age setting.
* **Tracker** (`data/tracker.db`): every search is saved automatically. You can set a canvassing status
  (11 values), notes, tags and manual equipment notes; organise properties into lists; reopen past
  searches from history; recheck properties against the permit data; remove properties; and export.
* **Map**: Table, Map and Split views. Each marker is coloured by classification and outlined by canvass
  status. The map has popups with Google/Apple Maps directions, clustering, street and satellite
  layers, a "locate me" button, and rectangle/polygon selection for bulk actions. If a location is
  wrong, you can correct it by hand.
* **Exports**: all results, filtered results, solar with no battery record, and unmatched/ambiguous
  addresses.

## Commands

```bash
python scripts/ingest.py                  # build permits.db (downloads only if the CSV is missing)
python scripts/ingest.py --refresh        # re-download, validate, then swap in the new database
python scripts/ingest.py --skip-download  # rebuild from the CSV already in data/raw/
python scripts/download_parcels.py        # (re)download the parcel centroids only
python -m oahu_solar.portal               # pull battery permits (all years) from the City's new permit system (~15 min)
python scripts/validate.py                # regenerate reports/ (dataset, classification, end-to-end, performance)
pytest                                    # 183 tests; uses a small fixture of real permit rows, no network
```

A refresh builds into `data/permits.building.db` and only replaces `data/permits.db` after the new file
validates. The previous database is kept in `data/backups/permits.previous.db`. **Refreshing never
touches `tracker.db`.** Your statuses, notes and lists are kept, and you can update saved properties
against the new data with **Recheck**.

## Backups

On the **Data & Backup** page you can create a backup, download `tracker.db`, or restore from a backup
file. A restore checks the file first and saves a safety copy of the current tracker. Backups are
stored in `data/backups/`.

## Files

```
app.py                      Streamlit entry point (pages: Lookup, Saved, Lists, History, Data & Backup)
oahu_solar/
  config.py                 paths (override with OAHU_SOLAR_DATA_DIR / _PERMITS_DB / _TRACKER_DB), labels, URLs
  sources/honolulu.py       download + validate + read the DPP dataset (add other counties as new PermitSource classes)
  normalize.py              Hawaii address parsing (hyphenated numbers, ʻokina, units, buildings, clerk notes), TMK helpers
  classify.py               deterministic PV / battery / removal rules and property-level summary
  ingest.py                 builds permits.db: linking permits to properties, parcel coordinates
  parcels.py                official parcel centroid download
  lookup.py                 matching hierarchy (TMK, exact, normalized, alternates, fuzzy suggestions)
  tracker.py                tracker.db schema + migrations, lists, history, backup/restore
  geocode.py                optional, click-to-run OpenStreetMap lookup for unmapped saved properties (max 50, 1/s)
  ui/                       Streamlit pages, table, map
scripts/                    ingest, parcels, validation, test-fixture builder
tests/                      pytest suite + fixtures/permits_sample.csv (729 real rows)
reports/                    dataset inspection, classification validation, end-to-end validation, performance
samples/                    sample_addresses.txt / .csv (real Oahu addresses for trying the app)
```

## Troubleshooting

* **"Permit database not found"**: run `python scripts/ingest.py` first.
* **Download fails**: the script tries a second URL. You can also download the CSV yourself from the
  Honolulu open-data portal (dataset `4vab-c87q`) and run `python scripts/ingest.py --csv path/to/file.csv`.
* **Parcel download fails**: the app still works. Properties without coordinates are listed as
  *Pending geocoding* and stay off the map until the parcels are downloaded
  (`python scripts/download_parcels.py`, then re-run ingest).
* **Use it outside (phone on cell data)**: install Tailscale (https://tailscale.com/download) on the Mac and the
  phone and sign in with the same account. Then double-click `start_outside.command`: it starts the app, keeps the
  Mac awake and prints a private `https://….ts.net` link that only your devices can open (HTTPS also makes GPS
  and Copy work on the phone). Keep the Mac plugged in, lid open, and that window open.
* **Port in use**: run `streamlit run app.py --server.port 8502`.
* **A property shows "Address not found"** but you know it exists: try the TMK, or a simpler form of the
  address (house number and street). Not every property has a permit in 2005–2025.

## Known limitations

* The data is a static snapshot that ends 6/30/2025.
* About 30,000 online PV permits (2017 onward) have a blank description and `solarvpinstallation=N` in
  the open data. The importer counts them as PV when `solar=Y` with electrical work and no plumbing. A
  spot-check of 30 against DPP's website found every one was PV.
* Battery storage is only detected from free-text permit descriptions, and those are often blank.
  Only about 1,000 permits mention a battery, against about 70,000 PV permits. *No battery record
  found* does **not** mean there is no battery.
* A closed permit is treated as completed. Permit records show permitted work, not the equipment that
  is on the roof today.
* Applicants type addresses as free text. Import-time cleanup handles lot numbers, model names, clerk
  notes and building/unit forms, but about 0.8% of property addresses remain irregular.
* Map locations are parcel centroids. On shared parcels such as condos they are marked *Approximate*,
  and properties with no usable TMK are left off the map.

## Arcadia, CA (separate section)

The **🌴 Arcadia, CA** page lists every home with a residential solar permit in the City of Arcadia's monthly permit
reports (2019 – today), green when no battery permit is on record and red when one is, with the installer named
(⭐ Sunrun / Vivint). Filter by street and installer; the map's search box finds any address. Built by
`python -m oahu_solar.arcadia` (downloads the city's PDFs, places homes with LA County's parcel and building maps
and, for a few, the US Census geocoder); `scripts/pack_data.sh` ships the result as `deploy/data/arcadia.sqlite`.
The home card shows the owner named on the latest permit (it may have changed since). The same ✓ Knocked / 🚪 Not
home / ✋ Not interested buttons work here, and **📅 Visits** (next to No battery / All solar) shows them day by day
in California time, plus the "come back" list. "No battery permit on record" is not proof there is no battery.
