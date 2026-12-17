import logging

from django.conf import settings


def test_info_and_warnings_go_to_stdout_and_errors_to_stderr():
    """Railway shows every stderr line as an error, so routine progress must not go there."""
    handlers = settings.LOGGING["handlers"]
    below_error = settings.LOGGING["filters"]["below_error"]["callback"]
    assert handlers["stdout"]["stream"] == "ext://sys.stdout"
    assert below_error(logging.makeLogRecord({"levelno": logging.INFO}))
    assert below_error(logging.makeLogRecord({"levelno": logging.WARNING}))
    assert not below_error(logging.makeLogRecord({"levelno": logging.ERROR}))
    assert handlers["stderr"]["level"] == "ERROR" and "stream" not in handlers["stderr"]  # stderr by default
