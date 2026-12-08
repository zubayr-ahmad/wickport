import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from gateway.accounting import UsageWorker
from gateway.models import InferenceRequest, utcnow
from gateway.repository import recover_interrupted, reserve
from gateway.schemas import ChatRequest, RequestStatus, UsageEvent


def make_request(engine, credentials):
    return reserve(
        engine,
        credentials[2],
        ChatRequest(
            model="test-model",
            messages=[{"role": "user", "content": "hello"}],
        ),
    )


def test_queue_survives_restart(settings, engine, credentials):
    admission = make_request(engine, credentials)
    event = UsageEvent(
        request_id=admission.request_id,
        status=RequestStatus.COMPLETED,
        http_status=200,
        input_tokens=20,
        output_tokens=5,
        finished_at=utcnow(),
        duration_ms=10,
    )
    first = UsageWorker(settings.data_dir, engine, 100)
    first.put(event)
    first.queue.close()
    recover_interrupted(engine)
    second = UsageWorker(settings.data_dir, engine, 100)
    assert second.flush() == 1
    assert second.flush() == 0
    second.queue.close()
    with Session(engine) as session:
        assert session.get(InferenceRequest, admission.request_id).status == "completed"


def test_failed_delivery_remains_available_for_retry(settings, engine, credentials, monkeypatch):
    admission = make_request(engine, credentials)
    worker = UsageWorker(settings.data_dir, engine, 100)
    worker.put(
        UsageEvent(
            request_id=admission.request_id,
            status=RequestStatus.COMPLETED,
            http_status=200,
            input_tokens=20,
            output_tokens=5,
            finished_at=utcnow(),
            duration_ms=10,
        )
    )

    def unavailable(*_args):
        raise OperationalError("database unavailable", None, None)

    with monkeypatch.context() as context:
        context.setattr("gateway.accounting.reconcile", unavailable)
        with pytest.raises(OperationalError):
            worker.flush()
    assert worker.flush() == 1
    worker.queue.close()
