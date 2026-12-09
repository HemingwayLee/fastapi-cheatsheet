"""Dashboard: serves the GUI and fires the concurrent load at the api.

The browser can't generate the load itself: it allows only ~6 open HTTP/1.1
connections per host, which would cap concurrency at 6. So the browser sends
the race config over a WebSocket, and this service fires all N requests at
once and streams every result back.

Lanes run ONE AFTER ANOTHER, not side by side: they share one api process,
and the "blocking" lane freezes that process's event loop, which would slow
down any lane running at the same time.

While a lane runs, a probe calls /api/ping every 50 ms. Its latency shows
whether the api can still serve anybody else.
"""
import asyncio
import os
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

API_URL = os.getenv("API_URL", "http://api:8000")
LANES = {
    "pg": "/api/pg/products",
    "mysql": "/api/mysql/products",
    "mysql_block": "/api/mysql-block/products",
}
MAX_REQUESTS = 500
PING_EVERY = 0.05
STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Why PostgreSQL dashboard")


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/info")
async def info():
    try:
        async with httpx.AsyncClient(base_url=API_URL, timeout=5) as c:
            r = await c.get("/api/info")
            r.raise_for_status()
            return {"up": True, **r.json()}
    except httpx.HTTPError as e:
        return {"up": False, "error": str(e) or type(e).__name__}


@app.get("/api/sample/{lane}")
async def sample(lane: str):
    """One request, so the GUI can show what the api returns."""
    async with httpx.AsyncClient(base_url=API_URL, timeout=10) as c:
        r = await c.get(LANES.get(lane, LANES["pg"]), params={"delay": 0})
        return r.json()


@app.websocket("/ws/race")
async def race(ws: WebSocket):
    await ws.accept()
    cfg = await ws.receive_json()
    n = max(1, min(int(cfg.get("n", 50)), MAX_REQUESTS))
    delay = max(0.0, min(float(cfg.get("delay", 0.2)), 2.0))
    lanes = [name for name in cfg.get("lanes", []) if name in LANES]

    send_lock = asyncio.Lock()

    async def send(msg: dict):
        async with send_lock:  # many tasks share one socket
            await ws.send_json(msg)

    async def pinger(name: str, stop: asyncio.Event):
        async with httpx.AsyncClient(base_url=API_URL, timeout=120) as client:
            while not stop.is_set():
                t = time.time()
                try:
                    await client.get("/api/ping")
                    ok = True
                except httpx.HTTPError:
                    ok = False
                await send({"type": "ping", "lane": name, "t": t, "rtt": time.time() - t, "ok": ok})
                await asyncio.sleep(PING_EVERY)

    async def run_lane(name: str):
        # One connection per request, so all N really are in flight at once.
        limits = httpx.Limits(max_connections=n, max_keepalive_connections=0)
        async with httpx.AsyncClient(base_url=API_URL, timeout=900, limits=limits) as client:

            async def one(i: int):
                sent = time.time()
                msg = {"type": "req", "lane": name, "i": i, "sent": sent}
                try:
                    r = await client.get(LANES[name], params={"delay": delay})
                    body = r.json() if r.status_code == 200 else {}
                    msg.update(ok=r.status_code == 200, status=r.status_code,
                               srv_start=body.get("started"), srv_end=body.get("finished"))
                except httpx.HTTPError as e:
                    msg.update(ok=False, error=str(e) or type(e).__name__)
                msg["recv"] = time.time()
                await send(msg)

            stop = asyncio.Event()
            await send({"type": "lane_start", "lane": name})
            ping_task = asyncio.create_task(pinger(name, stop))
            await asyncio.sleep(0.25)  # baseline pings before the load hits
            t0 = time.time()
            await send({"type": "load_start", "lane": name, "t0": t0})
            await asyncio.gather(*(one(i) for i in range(n)))
            elapsed = time.time() - t0
            await asyncio.sleep(0.25)  # and a few after it
            stop.set()
            await ping_task
            await send({"type": "lane_done", "lane": name, "elapsed": elapsed})

    async def run_all():
        await send({"type": "start", "n": n, "delay": delay, "lanes": lanes})
        for name in lanes:
            await run_lane(name)

    race_task = asyncio.create_task(run_all())

    async def wait_for_disconnect():
        try:
            while True:
                await ws.receive_text()  # any message (or a disconnect) means stop
        except WebSocketDisconnect:
            pass

    stop_task = asyncio.create_task(wait_for_disconnect())
    done, _ = await asyncio.wait({race_task, stop_task}, return_when=asyncio.FIRST_COMPLETED)

    if race_task in done:
        stop_task.cancel()
        try:
            await send({"type": "done"})
            await ws.close()
        except (WebSocketDisconnect, RuntimeError):
            pass
    else:  # user pressed Stop / closed the tab
        race_task.cancel()
