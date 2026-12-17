import threading

import pytest

from config.background import run_in_background


def test_inline_when_background_tasks_are_off(settings, caplog):
    settings.BACKGROUND_TASKS = False
    seen = []
    run_in_background(seen.append, 1, label="job")
    run_in_background(lambda: 1 / 0, label="broken job")  # logged, not raised
    assert seen == [1]
    assert "broken job failed" in caplog.text


@pytest.mark.django_db(transaction=True)
def test_runs_in_a_thread_after_the_commit(settings):
    settings.BACKGROUND_TASKS = True
    done = threading.Event()
    where = []

    def job():
        where.append(threading.current_thread() is not threading.main_thread())
        done.set()

    run_in_background(job, label="job")
    assert done.wait(5) and where == [True]
