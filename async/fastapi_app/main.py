"""FastAPI backend: one process, one event loop, async all the way down.

While one request is waiting on the slow upstream (`await client.get(...)`),
the event loop is free to start/serve every other request. 100 requests that
each wait 1s finish in ~1s total, not 100s.
"""
import os
import platform
import time
from contextlib import asynccontextmanager

import httpx
import requests
from fastapi import FastAPI, Request

UPSTREAM_URL = os.getenv("UPSTREAM_URL", "http://slow-api:8000")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # One shared async HTTP client (connection pool) for the whole app.
    app.state.client = httpx.AsyncClient(
        base_url=UPSTREAM_URL,
        timeout=60,
        limits=httpx.Limits(max_connections=1000, max_keepalive_connections=200),
    )
    yield
    await app.state.client.aclose()


app = FastAPI(title="FastAPI async demo", lifespan=lifespan)


@app.get("/")
async def root():
    return {"app": "fastapi", "try": ["/api/info", "/api/io?delay=1", "/api/cpu?work_ms=100", "/docs"]}


@app.get("/api/info")
async def info():
    return {
        "framework": "FastAPI",
        "server": "uvicorn (ASGI)",
        "processes": 1,
        "slots": None,  # no fixed limit on concurrent requests
        "concurrency": "event loop: unlimited in-flight awaits",
        "pid": os.getpid(),
        "python": platform.python_version(),
    }


@app.get("/api/io")
async def io_bound(request: Request, delay: float = 1.0):
    """The async win: `await` hands control back to the event loop while waiting."""
    started = time.time()
    r = await request.app.state.client.get("/slow", params={"delay": delay})
    r.raise_for_status()
    return {"framework": "fastapi", "pid": os.getpid(), "started": started, "finished": time.time()}


@app.get("/api/io-blocking")
async def io_blocking(delay: float = 1.0):
    """ANTI-PATTERN: a blocking call (`requests`) inside `async def`.

    `requests.get` never yields to the event loop, so the whole server freezes
    for `delay` seconds and requests are served one at a time -- just like a
    single sync worker. Use an async client (httpx/aiohttp), or declare the
    endpoint with plain `def` so FastAPI runs it in a threadpool.
    """
    started = time.time()
    r = requests.get(f"{UPSTREAM_URL}/slow", params={"delay": delay}, timeout=60)
    r.raise_for_status()
    return {"framework": "fastapi-blocking", "pid": os.getpid(), "started": started, "finished": time.time()}


@app.get("/api/cpu")
async def cpu_bound(work_ms: float = 100):
    """CPU-bound work: async does NOT help here (nothing to await, the loop is busy)."""
    started = time.time()
    end = time.perf_counter() + work_ms / 1000
    x = 0
    while time.perf_counter() < end:
        x += 1
    return {"framework": "fastapi", "pid": os.getpid(), "started": started, "finished": time.time(), "loops": x}
