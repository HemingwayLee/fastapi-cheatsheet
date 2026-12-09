# Postgres for ML: one server, five extensions

PostgreSQL was built to be extended with new data types, functions and index methods. This demo runs one `postgres:16-alpine` server with:

| Tab | Extension | What it adds | Examples |
|---|---|---|---|
| **pgvector** | `vector` 0.8 | `vector(n)` type, `<->` `<=>` `<#>` distance operators, HNSW / IVFFlat indexes | semantic search, keyword search for comparison, hybrid search with SQL filters, "more like this", HNSW `EXPLAIN` on 50k vectors |
| **PostGIS** | `postgis` 3.6 | `geometry` / `geography` types, spatial functions, GiST indexes | radius search, k-nearest (`<->`), point-in-polygon + spatial join, build & measure a route, buffers |
| **TimescaleDB** | `timescaledb` 2.32 | hypertables, `time_bucket`, gap filling, continuous aggregates, columnar compression | downsampling, hourly rollup, `locf` / `interpolate` over an outage, chunks, compression ratio, `first` / `last` |
| **In-DB ML** | PL/Python + scikit-learn | PostgresML-style `ml.train()` / `ml.predict()` | train 3 algorithms, model registry, predict in a `SELECT`, predict from JSON, find under-priced rows, feature importance |
| **PL/Python** | `plpython3u` | database functions written in Python (NumPy, SciPy, scikit-learn) | statistics, anomaly detection, k-means on PostGIS points, PCA of pgvector embeddings, TF-IDF, write your own |

Each tab has an intro and a list of examples. Every example is plain, editable SQL with a chart or map next to the result table.

## Run it

```bash
cd for_ml
docker compose -f docker-compose.dev.yml up --build
```

Open **http://localhost:8095**.

The **first build takes about 5 minutes**: pgvector, PostGIS and TimescaleDB are compiled from source against the image. Later builds are cached. On first start the embedder downloads its model (~130 MB) and the app seeds the data. The status chips at the top of the page show when it's ready.

| Service | URL | What it is |
|---|---|---|
| `app` | http://localhost:8095 (`/docs`) | FastAPI + the single-page UI |
| `db` | `localhost:5435` (demo/demo, db `mldemo`) | `postgres:16-alpine` + extensions, built from `db/Dockerfile` |
| `embedder` | http://localhost:8001 (`/docs`) | text-embedding service (fastembed, `BAAI/bge-small-en-v1.5`, 384 dims) |

`app/` is volume-mounted with `--reload`, so edits to `examples.py`, `sql/*.sql` or `static/index.html` show up on refresh. SQL files re-run on every reload and are idempotent. Stop with `docker compose -f docker-compose.dev.yml down` (add `-v` to drop the data and the downloaded model).

All ports bind to `127.0.0.1` only. The app runs **any SQL it is sent**, as a superuser. It is a local playground, not something to expose.

## How it fits together

```
 browser ──POST /api/run {sql, params}──▶  app (FastAPI, asyncpg)
                                              │  :name params bound as $1, $2 …
                                              ▼
                                   ┌──────────────────────────────┐
                                   │ postgres:16-alpine            │
                                   │  vector · postgis · timescaledb│
                                   │  plpython3u (+NumPy, sklearn) │
                                   │                              │
                                   │  embed(text) ── PL/Python ───┼──HTTP──▶ embedder
                                   └──────────────────────────────┘          (fastembed)
```

- **`embed(text)` runs inside Postgres.** It is a PL/Python function that calls the embedder over HTTP, so semantic search is a single statement: `ORDER BY embedding <=> embed('something spicy')`. The recipe embeddings themselves are filled by `UPDATE recipes SET embedding = embed(...)`, with no Python on the app side.
- **Scripts run in one transaction.** The editor accepts several statements (e.g. `SET LOCAL …; EXPLAIN …` or `CREATE FUNCTION …; SELECT …`). The result of the last one is shown, and an error rolls the whole script back.
- **Sensor data always ends "now".** On start-up the app regenerates the TimescaleDB readings if they are more than an hour old, refreshes the continuous aggregate and compresses chunks older than 3 days.

## Layout

```
for_ml/
├── docker-compose.dev.yml
├── db/Dockerfile           postgres:16-alpine + compiled extensions + Python libs
├── embedder/main.py        POST /embed {texts, kind: query|passage}
└── app/
    ├── main.py             setup, /api/run, /api/status, /api/examples
    ├── examples.py         every tab and example (SQL, params, chart spec)
    ├── sql/                run in order on start-up
    │   ├── 01_extensions.sql
    │   ├── 10_pgvector.sql     recipes + embed() + 50k random vectors
    │   ├── 20_postgis.sql      places + neighbourhoods (NYC, approximate)
    │   ├── 30_timescale.sql    hypertable, compression, continuous aggregate
    │   ├── 40_ml.sql           houses + ml.train / ml.predict / ml.feature_importance
    │   └── 50_plpython.sql     py.describe / anomalies / kmeans / pca2 / top_terms
    └── static/index.html   the UI (vanilla JS, SVG charts, Leaflet map)
```

To add an example, add a dict to the tab's `examples` list in `app/examples.py`. It needs `sql`, `params`, and an optional `viz` (`bars`, `line`, `scatter` or `map`).

## Fine print

- **PostgresML and MADlib aren't installed.** PostgresML ships its own Ubuntu-based image (Rust, Python and GPU libraries) and doesn't build on Alpine. MADlib doesn't support PostgreSQL 16. The In-DB ML tab builds the same pattern (train inside the database, store the model in a table, predict inside a `SELECT`) in ~100 lines of PL/Python + scikit-learn, in `app/sql/40_ml.sql`. The intro on that tab shows the PostgresML equivalent.
- **Why compile from source?** Alpine's `postgis` / `timescaledb` packages target Alpine's own `postgresql` package in `/usr`, not the official image's build in `/usr/local`. The `db` image is about 1 GB, mostly SciPy and scikit-learn.
- **`plpython3u` is untrusted.** Functions get full OS access as the `postgres` user, so only superusers can create them. In production, treat them like deploying code to the database server, and mind the CPU and memory they use inside a backend process.
- **TimescaleDB** is built with its Timescale License features (compression, continuous aggregates, gap filling). They are free to self-host but aren't Apache-2.0.
- **The data is made up.** The cafés are fictional, the neighbourhood outlines are rough, and the houses and sensor readings are synthetic. The map uses OpenStreetMap tiles and Leaflet from a CDN, so it needs internet.
- **Small model, small catalogue.** Semantic search uses a small 384-dim model over 56 recipes. It is good at "a hot soup for when I have a cold" and still reads "a lot of heat" as temperature, which is a useful reminder to evaluate the model, not only the database.
