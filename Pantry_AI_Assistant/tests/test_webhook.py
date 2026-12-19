import hashlib
import hmac
import json

import fakeredis
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.queue import get_queue, get_redis
from tests.payloads import text_message_payload


class FakeQueue:
    def __init__(self):
        self.jobs = []

    def enqueue(self, func, *args, **kwargs):
        self.jobs.append((func, args))


@pytest.fixture
def client_and_queue():
    redis = fakeredis.FakeRedis()
    queue = FakeQueue()
    app.dependency_overrides[get_redis] = lambda: redis
    app.dependency_overrides[get_queue] = lambda: queue
    yield TestClient(app), queue
    app.dependency_overrides.clear()


def post_signed(client, payload, secret="test-app-secret"):
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={"X-Hub-Signature-256": signature, "Content-Type": "application/json"},
    )


def test_verify_handshake(client_and_queue):
    client, _ = client_and_queue
    ok = client.get(
        "/webhooks/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "test-verify-token", "hub.challenge": "12345"},
    )
    assert ok.status_code == 200 and ok.text == "12345"
    bad = client.get(
        "/webhooks/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "12345"},
    )
    assert bad.status_code == 403


def test_bad_signature_is_rejected(client_and_queue):
    client, queue = client_and_queue
    response = post_signed(client, text_message_payload(), secret="wrong")
    assert response.status_code == 403
    assert queue.jobs == []


def test_message_is_queued_once_despite_retries(client_and_queue):
    client, queue = client_and_queue
    assert post_signed(client, text_message_payload()).status_code == 200
    assert post_signed(client, text_message_payload()).status_code == 200  # Meta retry
    assert len(queue.jobs) == 1
    func, (data,) = queue.jobs[0]
    assert func == "app.worker.tasks.process_inbound"
    assert data["message_id"] == "wamid.TEST1"


def test_health(client_and_queue):
    client, _ = client_and_queue
    assert client.get("/health").json() == {"status": "ok"}
