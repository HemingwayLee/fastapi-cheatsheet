"""Race dashboard: serves the GUI and fires the concurrent load.

The browser can't do the load itself: browsers allow only ~6 open HTTP/1.1
connections per host, which would cap "concurrency" at 6 and hide the
difference. So the browser sends the race config over a WebSocket, and this
service fires all N requests at once (per lane) and streams each result back.
"""
import asyncio
import os
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

FASTAPI_URL = os.getenv("FASTAPI_URL", "http://fastapi-app:8000")
FASTAPI_BLOCKING_URL = os.getenv("FASTAPI_BLOCKING_URL", "http://fastapi-blocking:8000")
DJANGO_URL = os.getenv("DJANGO_URL", "http://django-app:8000")

LANES = {
    "fastapi": {"base": FASTAPI_URL, "io": "/api/io", "cpu": "/api/cpu"},
    "django": {"base": DJANGO_URL, "io": "/api/io", "cpu": "/api/cpu"},
    "fastapi_blocking": {"base": FASTAPI_BLOCKING_URL, "io": "/api/io-blocking", "cpu": "/api/cpu"},
}

MAX_REQUESTS = 300
STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Async race dashboard")


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/info")
async def info():
    """Ask every backend how it is deployed, so the GUI can show it."""

    async def one(client: httpx.AsyncClient, name: str, base: str):
        try:
            r = await client.get(f"{base}/api/info", timeout=3)
            return name, {"up": True, **r.json()}
        except httpx.HTTPError as e:
            return name, {"up": False, "error": str(e) or type(e).__name__}

    async with httpx.AsyncClient() as client:
        results = await asyncio.gather(*(one(client, n, l["base"]) for n, l in LANES.items()))
    return dict(results)


@app.websocket("/ws/race")
async def race(ws: WebSocket):
    await ws.accept()
    cfg = await ws.receive_json()

    n = max(1, min(int(cfg.get("n", 20)), MAX_REQUESTS))
    mode = "cpu" if cfg.get("mode") == "cpu" else "io"
    params = (
        {"work_ms": max(1.0, min(float(cfg.get("work_ms", 100)), 2000))}
        if mode == "cpu"
        else {"delay": max(0.05, min(float(cfg.get("delay", 1)), 10))}
    )
    lanes = [name for name in cfg.get("lanes", []) if name in LANES]

    send_lock = asyncio.Lock()

    async def send(msg: dict):
        async with send_lock:  # many tasks share one socket
            await ws.send_json(msg)

    async def run_lane(name: str):
        lane = LANES[name]
        # One connection per request so all N really are in flight at once.
        limits = httpx.Limits(max_connections=n, max_keepalive_connections=0)
        async with httpx.AsyncClient(base_url=lane["base"], timeout=900, limits=limits) as client:

            async def one(i: int):
                sent = time.time()
                msg = {"type": "req", "lane": name, "i": i, "sent": sent}
                try:
                    r = await client.get(lane[mode], params=params)
                    body = r.json() if r.status_code == 200 else {}
                    msg.update(ok=r.status_code == 200, status=r.status_code,
                               srv_start=body.get("started"), srv_end=body.get("finished"))
                except httpx.HTTPError as e:
                    msg.update(ok=False, error=str(e) or type(e).__name__)
                msg["recv"] = time.time()
                await send(msg)

            lane_t0 = time.time()
            await asyncio.gather(*(one(i) for i in range(n)))
            await send({"type": "lane_done", "lane": name, "elapsed": time.time() - lane_t0})

    await send({"type": "start", "t0": time.time(), "n": n, "mode": mode, "params": params, "lanes": lanes})
    async def run_all():
        await asyncio.gather(*(run_lane(l) for l in lanes))  # all lanes race at once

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
