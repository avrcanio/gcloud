from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client() -> TestClient:
    from app.main import app

    return TestClient(app)


def test_healthz(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["project_aliases"] == ["fcm_chat", "fcm_dpc", "gcs_default", "pubsub_default"]


def test_missing_token_rejected(client: TestClient) -> None:
    response = client.post("/pubsub/publish", json={"topic_alias": "events", "data": "aGVsbG8="})
    assert response.status_code == 401


def test_unknown_bucket_alias_rejected(client: TestClient) -> None:
    response = client.post(
        "/gcs/upload",
        headers={"Authorization": "Bearer token-123"},
        json={
            "bucket_alias": "missing",
            "object_key": "mozart/test.txt",
            "text_content": "hello",
            "content_type": "text/plain",
        },
    )
    assert response.status_code == 400


def test_prefix_validation_happens_before_gcs_call(client: TestClient) -> None:
    response = client.post(
        "/gcs/upload",
        headers={"Authorization": "Bearer token-123"},
        json={
            "bucket_alias": "app_uploads",
            "object_key": "qubit/test.txt",
            "text_content": "hello",
            "content_type": "text/plain",
        },
    )
    assert response.status_code == 403
