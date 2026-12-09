"""A fake slow upstream service (think: payment gateway, 3rd-party API, slow DB query).

It is async itself, so it can hold thousands of requests open at once and never
becomes the bottleneck: any slowness you see in the race comes from the
framework calling it, not from this service.
"""
import asyncio
import time

from fastapi import FastAPI

app = FastAPI(title="Slow upstream API")


@app.get("/slow")
async def slow(delay: float = 1.0):
    started = time.time()
    await asyncio.sleep(delay)
    return {"delay": delay, "started": started, "finished": time.time()}
