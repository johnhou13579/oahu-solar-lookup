# Hosting on Render

The app runs on Render so you can close the laptop and use it from your phone's browser without any extra app.

* **Password**: set `APP_PASSWORD` in Render (Environment). Without it the site would be open to anyone who has
  the link, and it shows homeowner names. Each browser asks once, then remembers for a year.
* **Data**: the permit and building databases are packed in `deploy/data/` (gzipped, split under GitHub's
  100 MB file limit) and unpacked when Render builds the image.
* **Saved properties and lists** live on Render's persistent disk (`/var/data/tracker.db`), so redeploys keep them.
* **Cost**: Starter plan (always on, 512 MB) plus a 1 GB disk, about $7–8/month.

## First deploy

1. Sign in at https://dashboard.render.com with GitHub.
2. **New → Blueprint**, pick the `oahu-solar-lookup` repo, and confirm (it reads `render.yaml`).
3. When asked for `APP_PASSWORD`, type the password you want. Create the service.
4. The first build takes a few minutes. Your link looks like `https://oahu-solar-lookup.onrender.com`.
5. On the iPhone: open the link in Safari, enter the password, then Share → **Add to Home Screen**.

## Updating

* Code changes: commit and push; Render redeploys by itself.
* New permit data: rebuild the local database (`python scripts/ingest.py`), or re-download buildings
  (`python -m oahu_solar.buildings`), then `./scripts/pack_data.sh`, commit and push.
