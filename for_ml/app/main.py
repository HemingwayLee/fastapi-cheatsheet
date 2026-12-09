"""Postgres-for-ML playground: one tab per extension, every example is SQL.

On start-up the app
  1. runs sql/*.sql in order (extensions, tables, seed data, PL/Python functions),
  2. regenerates the TimescaleDB sensor data so it always ends "now",
  3. fills recipe embeddings by calling embed() (PL/Python -> embedder service).

POST /api/run executes the (editable) SQL of an example. Named parameters such
as :q or :lon are bound server-side as $1, $2, ... never pasted into the SQL.
This is a local dev playground: it runs whatever SQL you send it.
"""
import asyncio
import datetime as dt
import decimal
import json
import logging
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from examples import TABS

PG_DSN = os.getenv("PG_DSN", "postgresql://demo:demo@localhost:5435/mldemo")
EMBEDDER_URL = os.getenv("EMBEDDER_URL", "http://localhost:8001")
HERE = Path(__file__).parent
MAX_ROWS = 20000

log = logging.getLogger("uvicorn.error")
state: dict = {"setup": "starting", "embeddings": "pending", "error": None}


# ------------------------------------------------------------------ setup ---
async def init_conn(conn: asyncpg.Connection) -> None:
    for typ in ("json", "jsonb"):
        await conn.set_type_codec(typ, encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


async def seed_readings(conn: asyncpg.Connection) -> None:
    """14 days x 3 sensors x 1/minute, ending now. Regenerated when stale (>1h)."""
    latest = await conn.fetchval("SELECT max(time) FROM readings")
    if latest and latest > dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1):
        return
    log.info("seeding sensor readings ...")
    await conn.execute("TRUNCATE readings")
    await conn.execute(
        """
        INSERT INTO readings (time, sensor_id, temperature, humidity)
        SELECT t, s.id,
               -- daily cycle (warmest mid-afternoon) + noise + rare spikes (anomalies)
               p.base + p.amp * sin(2 * pi() * (extract(epoch FROM t) / 86400 - 0.375))
                      + (random() - 0.5) * p.noise
                      + CASE WHEN random() < 0.0007 THEN (6 + random() * 6) * sign(random() - 0.3) ELSE 0 END,
               greatest(5, least(100, p.hum - 1.5 * p.amp * sin(2 * pi() * (extract(epoch FROM t) / 86400 - 0.375))
                                      + (random() - 0.5) * 4))
        FROM sensors s
        JOIN (VALUES (1, 24.0, 6.0, 0.8, 70.0),     -- greenhouse: big swings
                     (2, 21.5, 1.0, 0.4, 45.0),     -- office: HVAC keeps it flat
                     (3, 13.0, 3.5, 0.6, 60.0))     -- warehouse: cool
             AS p(id, base, amp, noise, hum) ON p.id = s.id
        CROSS JOIN generate_series(date_trunc('minute', now()) - interval '14 days',
                                   date_trunc('minute', now()), interval '1 minute') AS t
        -- a 2-hour outage on the greenhouse sensor, 2 days ago (for the gap-filling example)
        WHERE NOT (s.id = 1 AND t BETWEEN date_trunc('minute', now()) - interval '2 days 3 hours'
                                       AND date_trunc('minute', now()) - interval '2 days 1 hour')
        """
    )


async def post_seed_timescale(conn: asyncpg.Connection) -> None:
    # CALL refresh_continuous_aggregate can't run inside a transaction block,
    # so it gets its own round trip (asyncpg runs a plain execute() outside one).
    await conn.execute("CALL refresh_continuous_aggregate('readings_hourly', NULL, NULL)")
    await conn.execute(
        "SELECT compress_chunk(c, if_not_compressed => true) "
        "FROM show_chunks('readings', older_than => interval '3 days') c"
    )


async def fill_embeddings(pool: asyncpg.Pool) -> None:
    """Wait for the embedder, then embed every recipe that has no vector yet."""
    state["embeddings"] = "waiting for embedder (first start downloads the model)"
    async with httpx.AsyncClient(timeout=5) as client:
        while True:
            try:
                (await client.get(f"{EMBEDDER_URL}/health")).raise_for_status()
                break
            except httpx.HTTPError:
                await asyncio.sleep(2)
    state["embeddings"] = "embedding recipes"
    # The interesting part: the UPDATE calls a PL/Python function, which calls
    # the embedding model. No application code touches the vectors.
    await pool.execute(
        "UPDATE recipes SET embedding = embed(name || ': ' || description, 'passage') "
        "WHERE embedding IS NULL"
    )
    state["embeddings"] = "ready"


async def setup(pool: asyncpg.Pool) -> None:
    try:
        async with pool.acquire() as conn:
            for f in sorted((HERE / "sql").glob("*.sql")):
                log.info("running %s", f.name)
                await conn.execute(f.read_text())
            await seed_readings(conn)
            await post_seed_timescale(conn)
            if not await conn.fetchval("SELECT count(*) FROM ml.models"):
                log.info("training a baseline model ...")
                await conn.execute("SELECT ml.train('house_prices', 'houses', 'price', 'linear')")
        state["setup"] = "ready"
        await fill_embeddings(pool)
    except Exception as e:  # surface it in the UI instead of dying silently
        log.exception("setup failed")
        state["setup"] = "failed"
        state["error"] = f"{type(e).__name__}: {e}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pool = await asyncpg.create_pool(
        PG_DSN, min_size=1, max_size=10, init=init_conn,
        server_settings={"statement_timeout": "60s", "application_name": "for_ml"},
    )
    task = asyncio.create_task(setup(app.state.pool))
    yield
    task.cancel()
    await app.state.pool.close()


app = FastAPI(title="Postgres for ML", lifespan=lifespan)


# --------------------------------------------------------------- run SQL ---
class RunRequest(BaseModel):
    sql: str
    params: dict[str, str | int | float | bool | None] = {}


# :name, but not the second half of a ::cast, and not inside 'string literals'
# or $$ function bodies $$ (those alternatives match first and are left alone)
PARAM_RE = re.compile(r"'(?:[^']|'')*'|\$([A-Za-z_]\w*)?\$.*?\$\1\$|(?<![:\w]):([A-Za-z_]\w*)", re.S)


def bind(sql: str, params: dict) -> tuple[str, list]:
    order: list[str] = []

    def sub(m: re.Match) -> str:
        name = m.group(2)
        if name is None or name not in params:
            return m.group(0)
        if name not in order:
            order.append(name)
        return f"${order.index(name) + 1}"

    return PARAM_RE.sub(sub, sql), [params[n] for n in order]


def jsonable(v):
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, dt.timedelta):
        return str(v)
    if isinstance(v, (bytes, bytearray, memoryview)):
        return f"<{len(v)} bytes>"
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if isinstance(v, asyncpg.Record):
        return {k: jsonable(x) for k, x in v.items()}
    if v is None or isinstance(v, (str, int, float, bool, dict)):
        return v
    return str(v)  # e.g. pgvector / geometry values arrive as text


def split_statements(sql: str) -> list[str]:
    """Split a script on top-level semicolons (aware of quotes, comments, $$ bodies)."""
    out, buf, i, n = [], [], 0, len(sql)
    while i < n:
        c = sql[i]
        if c in "'\"":                                     # 'string' or "identifier"
            j = i + 1
            while j < n and not (sql[j] == c and sql[j + 1:j + 2] != c):
                j += 2 if sql[j] == c else 1
            buf.append(sql[i:j + 1]); i = j + 1; continue
        if sql.startswith("--", i):                         # -- line comment
            j = sql.find("\n", i); j = n if j < 0 else j
            buf.append(sql[i:j]); i = j; continue
        if sql.startswith("/*", i):                         # /* block comment */
            j = sql.find("*/", i + 2); j = n if j < 0 else j + 2
            buf.append(sql[i:j]); i = j; continue
        m = re.match(r"\$([A-Za-z_]\w*)?\$", sql[i:]) if c == "$" else None
        if m:                                               # $tag$ ... $tag$
            j = sql.find(m.group(0), i + len(m.group(0)))
            j = n if j < 0 else j + len(m.group(0))
            buf.append(sql[i:j]); i = j; continue
        if c == ";":
            out.append("".join(buf)); buf = []; i += 1; continue
        buf.append(c); i += 1
    out.append("".join(buf))
    return [s for s in out if _code_only(s)]


def _code_only(stmt: str) -> str:
    return re.sub(r"--[^\n]*|/\*.*?\*/", "", stmt, flags=re.S).strip()


@app.post("/api/run")
async def run(req: RunRequest):
    statements = split_statements(req.sql)
    if not statements:
        raise HTTPException(400, detail="nothing to run")
    t0 = time.perf_counter()
    async with app.state.pool.acquire() as conn:
        try:
            # one transaction: SET LOCAL / CREATE FUNCTION ... then SELECT works,
            # and an error in any statement rolls the whole script back
            async with conn.transaction():
                for stmt_sql in statements:
                    sql, args = bind(stmt_sql, req.params)
                    stmt = await conn.prepare(sql)
                    columns = [a.name for a in stmt.get_attributes()]
                    records = await stmt.fetch(*args)
                    if not columns:  # DDL / SET / INSERT without RETURNING
                        columns, records = ["status"], [(stmt.get_statusmsg(),)]
        except (asyncpg.PostgresError, asyncpg.InterfaceError, asyncpg.DataError) as e:
            raise HTTPException(400, detail=_pg_error(e))
    rows = [[jsonable(v) for v in r] for r in records[:MAX_ROWS]]
    return {"columns": columns, "rows": rows, "ms": _ms(t0), "truncated": len(records) > MAX_ROWS}


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 1)


def _pg_error(e: Exception) -> str:
    msg = str(e)
    for attr in ("detail", "hint"):
        extra = getattr(e, attr, None)
        if extra and extra not in msg:
            msg += f"\n{attr.upper()}: {extra}"
    return msg


# ------------------------------------------------------------ the rest -----
@app.get("/api/examples")
def examples():
    return TABS


@app.get("/api/status")
async def status():
    exts = []
    try:
        exts = [dict(r) for r in await app.state.pool.fetch(
            "SELECT extname AS name, extversion AS version FROM pg_extension "
            "WHERE extname <> 'plpgsql' ORDER BY extname")]
        server = await app.state.pool.fetchval("SHOW server_version")
    except Exception as e:  # noqa: BLE001
        server = f"unavailable: {e}"
    return {**state, "server": server, "extensions": exts}


app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(HERE / "static" / "index.html")
