# Why PostgreSQL? Async drivers.

A GUI demo of why PostgreSQL is the usual choice for FastAPI. **PostgreSQL has a first-class async driver (asyncpg)**, so one FastAPI process can keep many queries in flight. With a sync driver such as PyMySQL, you either cap concurrency at the threadpool size or freeze the whole app.

## Run it

```bash
cd why_psql
docker compose -f docker-compose.dev.yml up --build
```

Open **http://localhost:8090** and press **Run benchmark**. The first start seeds 100,000 products into each database, which takes a few seconds.

| Service | URL | What it is |
|---|---|---|
| `dashboard` | http://localhost:8090 | GUI and load generator |
| `api` | http://localhost:8010 (`/docs`) | The webapp: FastAPI, 1 uvicorn process, connected to both databases |
| `postgres` | `localhost:5433` (demo/demo, db `shop`) | `postgres:16-alpine` |
| `mysql` | `localhost:3307` (demo/demo, db `shop`) | `mysql:8.4` |

Code is volume-mounted with `--reload`. Stop with `docker compose -f docker-compose.dev.yml down` (add `-v` to drop the seeded data).

## What it does

```
             N concurrent requests              asyncpg   ┌──────────┐
 dashboard ─────────────────────────▶  api  ─────────────▶│ postgres │
 (GUI + load                          (FastAPI)  PyMySQL  ├──────────┤
  generator)                                  ───────────▶│  mysql   │
     │                                                    └──────────┘
     └── /api/ping every 50 ms (is the api still responsive?)
```

Each request does the same work on both databases: a simulated slow query (`pg_sleep` / `SLEEP`, standing in for a heavy query or a far-away DB), then an indexed "top 5 products in a category" lookup. Both databases get a pre-opened pool of 100 connections.

There are three lanes, which run one after another:

| Lane | Endpoint | How it runs |
|---|---|---|
| PostgreSQL · asyncpg | `/api/pg/products` | `async def` + `await`: the event loop serves other requests while Postgres works |
| MySQL · PyMySQL (threadpool) | `/api/mysql/products` | plain `def`: FastAPI runs it in a worker thread (40 by default) |
| MySQL · PyMySQL in `async def` | `/api/mysql-block/products` | the common mistake: a sync call inside `async def` blocks the event loop |

The GUI draws one bar per request (queued vs. running) and a strip with the latency of a separate `/api/ping` health probe.

## Typical result

N = 100 requests, 200 ms query, measured on this stack:

| Lane | Total time | Worst `/api/ping` |
|---|---|---|
| PostgreSQL · asyncpg | **0.33 s** | 37 ms |
| MySQL · PyMySQL (threadpool) | 0.73 s | 8 ms |
| MySQL · PyMySQL in `async def` | 20.7 s | **20.6 s** (the app was frozen) |

- **asyncpg**: all 100 queries are in flight at once, limited only by the connection pool. Total ≈ ⌈N ÷ pool⌉ × query time.
- **Threadpool**: only 40 queries run at a time, so N = 100 takes 3 rounds. Total ≈ ⌈N ÷ 40⌉ × query time, and each waiting query holds an OS thread.
- **Blocking**: queries run one at a time. Total ≈ N × query time, and every other endpoint stalls too.

Push N to 300–500 to widen the gap between asyncpg and the threadpool.

## Fine print

The speedup comes from the **async driver**, not from PostgreSQL's SQL engine. MySQL has async drivers too (`aiomysql`, `asyncmy`). PostgreSQL's async ecosystem is simply the most mature. `asyncpg` is built for asyncio, speaks Postgres's binary protocol, and is among the fastest Python DB drivers. `psycopg` 3 also has native async support. That's why most async Python stacks, including SQLAlchemy's async docs, start with PostgreSQL.
