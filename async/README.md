# Async race: FastAPI vs Django

A side-by-side GUI demo of the main reason FastAPI is fast. With `async`/`await`, **one process can wait on many slow I/O calls at the same time**. A classic sync Django deployment waits on them one by one.

## Run it

```bash
cd async
docker compose -f docker-compose.dev.yml up --build
```

Open **http://localhost:8080** and press **Start race**.

| Service | URL | What it is |
|---|---|---|
| `dashboard` | http://localhost:8080 | GUI and load generator |
| `fastapi-app` | http://localhost:8001 (`/docs`) | Webapp 1: FastAPI, uvicorn, 1 process |
| `django-app` | http://localhost:8002 | Webapp 2: Django, gunicorn sync, 1 worker × 1 thread |
| `slow-api` | http://localhost:8003/slow?delay=1 | Fake slow third-party API |
| `fastapi-blocking` | http://localhost:8004 | Same FastAPI code, used for the "blocking mistake" lane |

All code is volume-mounted with auto-reload, so edits take effect right away.

Stop the stack with `docker compose -f docker-compose.dev.yml down`.

## What the race does

```
             N concurrent requests                    each one calls
 dashboard ─────────────────────────▶  fastapi-app ─────────────────▶ slow-api
 (browser    ─────────────────────────▶  django-app  ─────────────────▶ (sleeps `delay` s)
  GUI)
```

1. You pick **N** (concurrent requests) and the **upstream delay**.
2. The dashboard fires all N requests at each backend **at the same moment**.
3. Each backend handles a request by calling `slow-api`, which takes `delay` seconds, and then replies.
4. The GUI draws one bar per request, live. The faded part of a bar is time **queued** (waiting for the server to pick it up). The solid part is time **being served**.

Typical result (N = 20, delay = 1 s, measured on this stack):

| Lane | Total time | Why |
|---|---|---|
| FastAPI (`async def` + `httpx`) | **~1.0 s** | all 20 waits overlap on one event loop |
| Django (sync view, gunicorn 1×1) | **~20 s** | one request at a time; the other 19 sit in the queue |
| FastAPI with `requests` inside `async def` | **~20 s** | the blocking call freezes the event loop |

### Why the dashboard sends the load, not the browser

Browsers open only about 6 HTTP/1.1 connections per host. If the browser sent the requests itself, every backend would see at most 6 at once, which would hide the difference. So the browser sends the race settings over a WebSocket. The `dashboard` service then fires the requests with `httpx` and streams each result back.

## The three lessons in the GUI

1. **I/O-bound work: async wins.** `await client.get(...)` gives control back to the event loop, which keeps accepting and serving other requests. A sync worker is stuck until the call returns.
2. **Blocking calls inside `async def` lose that win.** Enable the *FastAPI (blocking mistake)* lane. A sync call such as `requests.get`, `time.sleep` or a sync DB driver inside `async def` blocks the whole loop. Fix it with an async client, or declare the route with plain `def` so FastAPI runs it in a threadpool.
3. **CPU-bound work: async doesn't help.** Switch to *CPU-bound*. With nothing to `await`, every lane takes about N × work. For CPU-heavy work, scale with processes or workers.

## Is this fair to Django?

It is fair as an *equal-resources* comparison: both backends run in one process. It reflects how Django is usually deployed: sync views on gunicorn's default sync worker.

Django can catch up in two ways, and you can try both here:

- **More workers or threads.** Set `GUNICORN_WORKERS` / `GUNICORN_THREADS` on `django-app` in the compose file. The GUI's expected time is about `ceil(N / (workers × threads)) × delay`. Each worker is a full process, though, so 100 concurrent waits need about 100 threads or processes and the memory that goes with them. The event loop needs one.
- **Async views on ASGI.** Since 3.1, Django supports `async def` views when served by uvicorn or daphne. Much of Django is still sync, though, and needs `sync_to_async` wrappers. That includes most of the ORM's internals, middleware and third-party apps. FastAPI is async from the ground up.

## Gotchas

- **Stop** closes the dashboard's connections, but requests already queued in gunicorn's backlog still run. Wait for Django to drain them before the next race, or the next race will look slower than it should.
- The `fastapi-blocking` lane runs in its own container on purpose. If it shared a process with `fastapi-app`, its blocked event loop would freeze the good lane too.

## Files

```
async/
├── docker-compose.dev.yml
├── slow_api/main.py         # fake upstream: await asyncio.sleep(delay)
├── fastapi_app/main.py      # /api/io (async+httpx), /api/io-blocking (anti-pattern), /api/cpu
├── django_app/
│   ├── config/              # settings (no DB), urls, wsgi
│   └── bench/views.py       # /api/io (requests), /api/cpu
└── dashboard/
    ├── main.py              # WebSocket race runner (httpx, asyncio.gather)
    └── static/index.html    # GUI: controls, live timelines, verdict
```
