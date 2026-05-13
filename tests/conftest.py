from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def configure_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    creds_dir = tmp_path / "creds"
    creds_dir.mkdir()
    for name in ("fcm_chat.json", "fcm_dpc.json", "gcs_default.json", "pubsub_default.json"):
        (creds_dir / name).write_text("{}", encoding="utf-8")

    monkeypatch.setenv("APP_HOST", "0.0.0.0")
    monkeypatch.setenv("APP_PORT", "8080")
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    monkeypatch.setenv("VALIDATE_GCP_APIS", "false")
    monkeypatch.setenv("CALLER_TOKENS_JSON", '{"mozart":"token-123"}')
    monkeypatch.setenv(
        "PROJECTS_JSON",
        (
            "{"
            f'"fcm_chat":{{"project_id":"qubit-9e416","credential_file":"{creds_dir / "fcm_chat.json"}","capabilities":["fcm"]}},'
            f'"fcm_dpc":{{"project_id":"qubit-dpc","credential_file":"{creds_dir / "fcm_dpc.json"}","capabilities":["fcm"]}},'
            f'"gcs_default":{{"project_id":"qubit-9e416","credential_file":"{creds_dir / "gcs_default.json"}","capabilities":["gcs"]}},'
            f'"pubsub_default":{{"project_id":"qubit-9e416","credential_file":"{creds_dir / "pubsub_default.json"}","capabilities":["pubsub"]}}'
            "}"
        ),
    )
    monkeypatch.setenv(
        "BUCKETS_JSON",
        '{"app_uploads":{"bucket":"bucket-name","project_alias":"gcs_default","allowed_prefixes":["mozart/"],"signed_url_ttl_seconds":0}}',
    )
    monkeypatch.setenv(
        "TOPICS_JSON",
        '{"events":{"project_alias":"pubsub_default","topic":"topic-name"}}',
    )

    from app.config import get_settings

    get_settings.cache_clear()
