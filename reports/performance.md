# Measured performance

Machine: local macOS run, Python 3.14.4, SQLite permits.db (512 MB, 165,797 properties). Addresses are real exact addresses from the database; each run uses a fresh database connection. No network requests are made during searches.

| addresses | matched | match time (median of 3, s) | save to tracker.db (s) | total (s) | target |
|---|---|---|---|---|---|
| 100 | 100 | 0.009 | 0.002 | 0.011 | < 2 s |
| 1000 | 999 | 0.078 | 0.019 | 0.098 | < 5 s |

## Saved-properties scale (10,000 properties)

* Build results table frame: **0.06 s**
* Build clustered map (10,000 markers with popups) and render HTML: **4.80 s**, 21.8 MB of map HTML
* Map uses MarkerCluster with chunked loading and viewport-based removal of off-screen markers; the saved-properties table paginates at 200 rows.
