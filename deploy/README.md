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

3. Deploy. Your link looks like `https://oahu-solar-lookup.streamlit.app`.
4. On the iPhone: open the link in Safari, enter the password, then Share → **Add to Home Screen**.

## Updating

* Code changes: commit and push; the app updates by itself.
* New permit data: rebuild the local database (`python scripts/ingest.py`) or re-download buildings
  (`python -m oahu_solar.buildings`), then `./scripts/pack_data.sh`, commit and push.
