from unittest.mock import Mock

import portalocker
import pytest
from fastapi.testclient import TestClient

from gateway.main import create_app


def test_startup_failure_releases_resources(settings, engine, monkeypatch):
    create_usage_worker = Mock(side_effect=RuntimeError("usage queue initialization failed"))
    dispose_database = Mock(wraps=engine.dispose)
    monkeypatch.setattr(engine, "dispose", dispose_database)
    monkeypatch.setattr("gateway.main.create_database", lambda _settings: engine)
    monkeypatch.setattr("gateway.main.UsageWorker", create_usage_worker)

    with pytest.raises(RuntimeError, match="usage queue initialization failed"):
        with TestClient(create_app(settings)):
            pytest.fail("startup should fail before accepting requests")

    dispose_database.assert_called_once()
    with portalocker.Lock(str(settings.data_dir / "gateway.lock"), timeout=0):
        assert settings.data_dir.is_dir()
