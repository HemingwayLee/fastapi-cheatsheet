"""Django backend: classic WSGI deployment with gunicorn sync workers.

Each worker (x thread) handles exactly ONE request at a time. While a request
waits on the slow upstream, that worker just sits there blocked; every other
request waits in the socket backlog. With 1 worker x 1 thread, 100 requests
that each wait 1s take ~100s.
"""
import os
import platform
import time

import requests
from django.conf import settings
from django.http import JsonResponse

WORKERS = int(os.getenv("GUNICORN_WORKERS", "1"))
THREADS = int(os.getenv("GUNICORN_THREADS", "1"))


def root(request):
    return JsonResponse({"app": "django", "try": ["/api/info", "/api/io?delay=1", "/api/cpu?work_ms=100"]})


def info(request):
    return JsonResponse(
        {
            "framework": "Django",
            "server": "gunicorn (WSGI, sync)",
            "processes": WORKERS,
            "slots": WORKERS * THREADS,
            "concurrency": f"{WORKERS} worker x {THREADS} thread = {WORKERS * THREADS} request(s) at a time",
            "pid": os.getpid(),
            "python": platform.python_version(),
        }
    )


def io_bound(request):
    delay = float(request.GET.get("delay", 1))
    started = time.time()
    r = requests.get(f"{settings.UPSTREAM_URL}/slow", params={"delay": delay}, timeout=60)
    r.raise_for_status()
    return JsonResponse({"framework": "django", "pid": os.getpid(), "started": started, "finished": time.time()})


def cpu_bound(request):
    work_ms = float(request.GET.get("work_ms", 100))
    started = time.time()
    end = time.perf_counter() + work_ms / 1000
    x = 0
    while time.perf_counter() < end:
        x += 1
    return JsonResponse(
        {"framework": "django", "pid": os.getpid(), "started": started, "finished": time.time(), "loops": x}
    )
