import logging

import httpx
import pytest

from assistant.__main__ import configure_logging, main
from assistant.config import MANDATORY_ENV
from assistant.telegram import send_telegram

_HTTP_LOGGERS = ("httpx", "httpcore")


@pytest.fixture(autouse=True)
def _restore_log_levels():
    levels = {name: logging.getLogger(name).level for name in _HTTP_LOGGERS}
    yield
    for name, level in levels.items():
        logging.getLogger(name).setLevel(level)


def test_logging_setup_keeps_the_telegram_token_out_of_the_log(caplog):
    configure_logging()
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200)))

    # INFO is the level the service logs at.
    with caplog.at_level(logging.INFO):
        send_telegram(client, "123:bot-token", "chat", "hello")
        logging.getLogger("assistant").info("still logged")

    assert "still logged" in caplog.text
    assert "bot-token" not in caplog.text


def test_main_sets_up_logging_before_it_reads_the_settings(monkeypatch, capsys):
    for name in MANDATORY_ENV:
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(SystemExit):
        main()

    assert "Missing environment variables" in capsys.readouterr().err
    for name in _HTTP_LOGGERS:
        assert logging.getLogger(name).level == logging.WARNING
