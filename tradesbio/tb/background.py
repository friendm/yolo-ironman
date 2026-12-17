"""Run slow, non-essential work (sending a sign-in email) after the response, so the visitor doesn't wait for it.

A daemon thread in the web process: no queue or extra service to run. The trade-off is that a job still
running when the process restarts (a deploy) is lost, and a failure can't be shown to the visitor, so jobs must
be safe to lose and every failure is logged (and reported to Sentry when SENTRY_DSN is set). With
BACKGROUND_TASKS off (the tests) jobs run inline, still with failures logged rather than raised.
"""

from __future__ import annotations

import logging
import threading

from django.conf import settings
from django.db import connections, transaction

log = logging.getLogger(__name__)


def run_in_background(fn, *args, label: str = "background job", **kwargs) -> None:
    def job():
        try:
            fn(*args, **kwargs)
        except Exception:
            log.exception("%s failed", label)

    if not settings.BACKGROUND_TASKS:
        job()
        return

    def in_thread():
        try:
            job()
        finally:
            connections.close_all()  # this thread's own connections; the request's are untouched

    # After the commit, so the thread sees the rows this request saved (the new user and their digest).
    transaction.on_commit(lambda: threading.Thread(target=in_thread, name=label, daemon=True).start())
