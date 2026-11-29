"""A fixed-window, per-IP limit on POSTs, for forms that create accounts or send email."""

from __future__ import annotations

import functools
import time

from django.conf import settings
from django.core.cache import cache
from django.shortcuts import render

from .net import client_ip


def limit_posts(name: str):
    """Allow settings.RATE_LIMITS[name] = (count, seconds) POSTs per IP, then answer 429 until the window ends."""

    def decorator(view):
        @functools.wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method == "POST":
                count, seconds = settings.RATE_LIMITS[name]
                window = int(time.time() // seconds)
                key = f"ratelimit:{name}:{client_ip(request)}:{window}"
                cache.add(key, 0, timeout=seconds)
                try:
                    hits = cache.incr(key)
                except ValueError:  # expired between add and incr
                    cache.set(key, 1, timeout=seconds)
                    hits = 1
                if hits > count:
                    return render(request, "rate_limited.html", status=429)
            return view(request, *args, **kwargs)

        return wrapper

    return decorator
