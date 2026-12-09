"""The webapp: one FastAPI process connected to PostgreSQL AND MySQL.

Every endpoint runs the same work against a `products` table:

    1. a simulated slow query (pg_sleep / SLEEP), standing in for a heavy
       query, a lock wait or a far-away database, then
    2. a real indexed lookup: top 5 products of a random category.

What differs is the DRIVER, and so how the event loop spends the wait:

    /api/pg/products            async def + asyncpg   -> `await`, loop stays free
    /api/mysql/products         def + PyMySQL         -> runs in FastAPI's threadpool
    /api/mysql-block/products   async def + PyMySQL   -> blocks the whole event loop
"""
import os
import platform
import queue
import random
import threading
import time
from contextlib import asynccontextmanager, contextmanager

import anyio.to_thread
import asyncpg
import pymysql
from fastapi import FastAPI, Query, Request

PG_DSN = os.getenv("PG_DSN", "postgresql://demo:demo@localhost:5433/shop")
MYSQL = dict(
    host=os.getenv("MYSQL_HOST", "localhost"),
    port=int(os.getenv("MYSQL_PORT", "3306")),
    user=os.getenv("MYSQL_USER", "demo"),
    password=os.getenv("MYSQL_PASSWORD", "demo"),
    database=os.getenv("MYSQL_DB", "shop"),
    autocommit=True,
)
POOL_SIZE = int(os.getenv("POOL_SIZE", "100"))
SEED_ROWS = int(os.getenv("SEED_ROWS", "100000"))
CATEGORIES = 20

PG_TOP5 = "SELECT id, name, price FROM products WHERE category = $1 ORDER BY price DESC LIMIT 5"
MYSQL_TOP5 = "SELECT id, name, price FROM products WHERE category = %s ORDER BY price DESC LIMIT 5"


# --------------------------------------------------------------------------
# PyMySQL has no pool of its own: a tiny thread-safe one, pre-filled so both
# databases start with the same number of open connections.
# --------------------------------------------------------------------------
class MySQLPool:
    def __init__(self, size: int, **kwargs):
        self._q: queue.Queue = queue.Queue()
        for _ in range(size):
            self._q.put(pymysql.connect(**kwargs))
        self.size = size

    @contextmanager
    def cursor(self):
        conn = self._q.get()  # blocks the calling thread if the pool is empty
        try:
            with conn.cursor() as cur:
                yield cur
        finally:
            self._q.put(conn)

    def close(self):
        while not self._q.empty():
            self._q.get_nowait().close()


# ------------------------------- seeding ----------------------------------
async def seed_pg(pool: asyncpg.Pool) -> int:
    async with pool.acquire() as c:
        await c.execute(
            """CREATE TABLE IF NOT EXISTS products (
                   id       SERIAL PRIMARY KEY,
                   name     TEXT NOT NULL,
                   category INT NOT NULL,
                   price    NUMERIC(10, 2) NOT NULL)"""
        )
        await c.execute("CREATE INDEX IF NOT EXISTS ix_products_cat_price ON products (category, price)")
        n = await c.fetchval("SELECT count(*) FROM products")
        if n == 0:
            await c.execute(
                f"""INSERT INTO products (name, category, price)
                    SELECT 'Product ' || g, g % {CATEGORIES}, round((random() * 1000)::numeric, 2)
                    FROM generate_series(1, $1) AS g""",
                SEED_ROWS,
            )
            n = SEED_ROWS
        return n


def seed_mysql(pool: MySQLPool) -> int:
    with pool.cursor() as cur:
        cur.execute(
            """CREATE TABLE IF NOT EXISTS products (
                   id       INT AUTO_INCREMENT PRIMARY KEY,
                   name     VARCHAR(100) NOT NULL,
                   category INT NOT NULL,
                   price    DECIMAL(10, 2) NOT NULL,
                   INDEX ix_products_cat_price (category, price))"""
        )
        cur.execute("SELECT count(*) FROM products")
        n = cur.fetchone()[0]
        if n == 0:
            cur.execute("SET SESSION cte_max_recursion_depth = %s", (SEED_ROWS + 1,))
            cur.execute(
                f"""INSERT INTO products (name, category, price)
                    WITH RECURSIVE seq (g) AS (SELECT 1 UNION ALL SELECT g + 1 FROM seq WHERE g < %s)
                    SELECT CONCAT('Product ', g), MOD(g, {CATEGORIES}), ROUND(RAND() * 1000, 2) FROM seq""",
                (SEED_ROWS,),
            )
            n = SEED_ROWS
        return n


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pg = await asyncpg.create_pool(PG_DSN, min_size=POOL_SIZE, max_size=POOL_SIZE)
    app.state.mysql = MySQLPool(POOL_SIZE, **MYSQL)  # startup only, blocking is fine here
    app.state.rows = {"pg": await seed_pg(app.state.pg), "mysql": seed_mysql(app.state.mysql)}
    yield
    await app.state.pg.close()
    app.state.mysql.close()


app = FastAPI(title="Why PostgreSQL: async drivers", lifespan=lifespan)


def _rows(records) -> list[dict]:
    return [{"id": r[0], "name": r[1], "price": float(r[2])} for r in records]


@app.get("/")
async def root():
    return {
        "try": [
            "/api/info",
            "/api/pg/products?delay=0.2",
            "/api/mysql/products?delay=0.2",
            "/api/mysql-block/products?delay=0.2",
            "/docs",
        ]
    }


@app.get("/api/info")
async def info(request: Request):
    s = request.app.state
    pg_ver = await s.pg.fetchval("SHOW server_version")
    with s.mysql.cursor() as cur:  # quick, fine to block for a moment
        cur.execute("SELECT VERSION()")
        my_ver = cur.fetchone()[0]
    return {
        "pid": os.getpid(),
        "python": platform.python_version(),
        "processes": 1,
        "pool_size": POOL_SIZE,
        "threadpool": anyio.to_thread.current_default_thread_limiter().total_tokens,
        "pg": {"version": pg_ver, "driver": f"asyncpg {asyncpg.__version__}", "rows": s.rows["pg"]},
        "mysql": {"version": my_ver, "driver": f"PyMySQL {pymysql.__version__}", "rows": s.rows["mysql"]},
    }


@app.get("/api/ping")
async def ping():
    """Answers instantly, unless the event loop is blocked."""
    return {"t": time.time()}


# ----------------------------- the three lanes -----------------------------
@app.get("/api/pg/products")
async def pg_products(request: Request, delay: float = Query(0.2, ge=0, le=5)):
    """async driver: each `await` hands the event loop to other requests."""
    started = time.time()
    async with request.app.state.pg.acquire() as conn:
        await conn.execute("SELECT pg_sleep($1)", delay)
        rows = await conn.fetch(PG_TOP5, random.randrange(CATEGORIES))
    return {"db": "postgres", "started": started, "finished": time.time(), "thread": threading.get_ident(), "rows": _rows(rows)}


@app.get("/api/mysql/products")
def mysql_products(request: Request, delay: float = Query(0.2, ge=0, le=5)):
    """sync driver, done right: plain `def`, so FastAPI runs it in a worker
    thread. Works, but concurrency is capped by the threadpool (40 by default)."""
    started = time.time()
    with request.app.state.mysql.cursor() as cur:
        cur.execute("SELECT SLEEP(%s)", (delay,))
        cur.execute(MYSQL_TOP5, (random.randrange(CATEGORIES),))
        rows = cur.fetchall()
    return {"db": "mysql", "started": started, "finished": time.time(), "thread": threading.get_ident(), "rows": _rows(rows)}


@app.get("/api/mysql-block/products")
async def mysql_block_products(request: Request, delay: float = Query(0.2, ge=0, le=5)):
    """sync driver inside `async def`: there is nothing to await, so the
    event loop is stuck here until MySQL answers. Every other request waits."""
    started = time.time()
    with request.app.state.mysql.cursor() as cur:
        cur.execute("SELECT SLEEP(%s)", (delay,))
        cur.execute(MYSQL_TOP5, (random.randrange(CATEGORIES),))
        rows = cur.fetchall()
    return {"db": "mysql", "started": started, "finished": time.time(), "thread": threading.get_ident(), "rows": _rows(rows)}
