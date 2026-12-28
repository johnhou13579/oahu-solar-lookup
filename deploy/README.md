# Hosting for free on Streamlit Community Cloud

Runs the app online so you can close the laptop and use it from the phone's browser, no extra app, $0.

* **Password**: set `APP_PASSWORD` in the app's **Settings → Secrets**. Without it, anyone with the link could
  open it, and it shows homeowner names. Each browser asks once, then remembers for a year.
* **Data**: the permit and building databases are packed in `deploy/data/` (gzipped, split under GitHub's
  100 MB file limit). The app unpacks them itself on first start (`oahu_solar/unpack.py`).
* **Sleep**: the free app sleeps after about 12 hours with no visits; opening it then takes a minute to wake.
* **Saved properties and lists** are reset when the app restarts (free hosting has no permanent disk).
  Sunrun Homes, the map and battery checks don't depend on them.

## First deploy

1. Go to https://share.streamlit.io and sign in with GitHub.
2. **Create app → Deploy a public app from GitHub**: repository `oahu-solar-lookup`, branch `main`,
   main file `app.py`. Under **Advanced settings** pick Python 3.12 and paste into Secrets:

       APP_PASSWORD = "your password here"
       BATCHDATA_API_KEY = "your BatchData server-side token"   # optional: 📞 Find phone on Not home homes

3. Deploy. Your link looks like `https://oahu-solar-lookup.streamlit.app`.
4. On the iPhone: open the link in Safari, enter the password, then Share → **Add to Home Screen**.

## Updating

* Code changes: commit and push; the app updates by itself.
* New permit data: rebuild the local database (`python scripts/ingest.py`) or re-download buildings
  (`python -m oahu_solar.buildings`), then `./scripts/pack_data.sh`, commit and push.

## Share between phone and laptop (optional, free)

Create a free Supabase project, then in its **SQL Editor** run:

```sql
create table if not exists saved_homes (key text primary key, data jsonb not null,
  status text not null default 'nobat', updated_at timestamptz default now());
create table if not exists dpp_lookups (tmk text primary key, permits jsonb not null, url text,
  owners jsonb, checked_at timestamptz not null default now());
alter table saved_homes enable row level security;
alter table dpp_lookups enable row level security;
create policy "app" on saved_homes for all to anon using (true) with check (true);
create policy "app" on dpp_lookups for all to anon using (true) with check (true);
```

Add `SUPABASE_URL` (Project URL) and `SUPABASE_KEY` (the anon / publishable key, never the secret one) to the
app's Secrets. Knocked marks and the battery-check results are then shared between devices.

## Walnut report index

The Walnut address form reads `deploy/data/walnut_reports.json.gz`: every row of the City of Walnut's monthly building
reports (March 2016 to October 2026), plus live county records. The reports have a permit type but no description, so
they date PV and never show a battery. Hand-typed addresses are matched to county parcels; the original spelling is
kept. To rebuild after adding newer Excel reports to the folder:

```sh
.venv/bin/pip install -r scripts/requirements-permit-reports.txt
.venv/bin/python -m oahu_solar.walnut_reports "/path/to/Build Reports Mar 2016 to Oct 2026"
.venv/bin/python -m pytest tests/test_walnut_reports.py
```

## Buena Park report index

The Buena Park address form reads `deploy/data/buena_park.json.gz`. This is a snapshot of the city's monthly
issued-permit PDFs, not a live or complete property history. The UI shows the build date and report pages that
could not be indexed. Payment dates are never used as issue dates. Only permit/address/scope/date fields are
shipped; owner names and contact fields are omitted.

To refresh the index locally:

```sh
.venv/bin/pip install -r scripts/requirements-permit-reports.txt
.venv/bin/python scripts/build_buena_park.py
.venv/bin/python -m pytest tests/test_buena_park.py
```

Review the generated coverage and a few source-linked matches before committing the index. PDF dependencies
are build-time only; Streamlit reads the gzip JSON with the Python standard library.
