import logging
from datetime import UTC, datetime, timedelta

from gateway.logging import DailySizeHandler


def test_rotates_with_daily_sequential_names(tmp_path):
    handler = DailySizeHandler(tmp_path, max_bytes=80)
    record = logging.LogRecord("test", logging.INFO, __file__, 1, "x" * 50, (), None)
    handler.emit(record)
    handler.emit(record)
    handler.close()
    day = datetime.now(UTC).date()
    assert sorted(path.name for path in tmp_path.iterdir()) == [f"{day}.1.log", f"{day}.log"]


def test_restart_continues_latest_log(tmp_path):
    day = datetime.now(UTC).date()
    (tmp_path / f"{day}.1.log").write_text("existing\n")
    handler = DailySizeHandler(tmp_path, max_bytes=100)
    handler.emit(logging.LogRecord("test", logging.INFO, __file__, 1, "new", (), None))
    handler.close()
    assert (tmp_path / f"{day}.1.log").read_text() == "existing\nnew\n"


def test_new_day_opens_unnumbered_file(tmp_path, monkeypatch):
    today = datetime.now(UTC)
    handler = DailySizeHandler(tmp_path, max_bytes=100)
    record = logging.LogRecord("test", logging.INFO, __file__, 1, "event", (), None)
    handler.emit(record)

    class NextDay(datetime):
        @classmethod
        def now(cls, tz=None):
            return today + timedelta(days=1)

    monkeypatch.setattr("gateway.logging.datetime", NextDay)
    handler.emit(record)
    handler.close()
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        f"{today.date()}.log",
        f"{(today + timedelta(days=1)).date()}.log",
    ]
