from __future__ import annotations

import json
import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Any


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ProjectConfig:
    project_id: str
    credential_file: str
    capabilities: tuple[str, ...]


@dataclass(frozen=True)
class BucketConfig:
    bucket: str
    project_alias: str
    allowed_prefixes: tuple[str, ...]
    signed_url_ttl_seconds: int = 0


@dataclass(frozen=True)
class TopicConfig:
    project_alias: str
    topic: str


@dataclass(frozen=True)
class Settings:
    app_host: str
    app_port: int
    log_level: str
    validate_gcp_apis: bool
    caller_tokens: dict[str, str]
    projects: dict[str, ProjectConfig]
    buckets: dict[str, BucketConfig]
    topics: dict[str, TopicConfig]


def _parse_json_env(name: str) -> Any:
    raw = os.getenv(name, "").strip()
    if not raw:
        raise ConfigError(f"Missing required environment variable: {name}")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in {name}: {exc.msg}") from exc


def _parse_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _require_capability(project_alias: str, capabilities: tuple[str, ...], capability: str) -> None:
    if capability not in capabilities:
        raise ConfigError(
            f"Project alias '{project_alias}' is missing required capability '{capability}'"
        )


def load_settings() -> Settings:
    caller_tokens_raw = _parse_json_env("CALLER_TOKENS_JSON")
    projects_raw = _parse_json_env("PROJECTS_JSON")
    buckets_raw = _parse_json_env("BUCKETS_JSON")
    topics_raw = _parse_json_env("TOPICS_JSON")

    if not isinstance(caller_tokens_raw, dict) or not caller_tokens_raw:
        raise ConfigError("CALLER_TOKENS_JSON must be a non-empty object")
    if not isinstance(projects_raw, dict) or not projects_raw:
        raise ConfigError("PROJECTS_JSON must be a non-empty object")

    projects: dict[str, ProjectConfig] = {}
    for alias, value in projects_raw.items():
        if not isinstance(value, dict):
            raise ConfigError(f"Project alias '{alias}' must map to an object")
        project_id = str(value.get("project_id", "")).strip()
        credential_file = str(value.get("credential_file", "")).strip()
        capabilities_raw = value.get("capabilities", [])
        if not project_id or not credential_file:
            raise ConfigError(f"Project alias '{alias}' must include project_id and credential_file")
        if not isinstance(capabilities_raw, list) or not capabilities_raw:
            raise ConfigError(f"Project alias '{alias}' must declare at least one capability")
        projects[alias] = ProjectConfig(
            project_id=project_id,
            credential_file=credential_file,
            capabilities=tuple(str(item) for item in capabilities_raw),
        )

    buckets: dict[str, BucketConfig] = {}
    for alias, value in buckets_raw.items():
        if not isinstance(value, dict):
            raise ConfigError(f"Bucket alias '{alias}' must map to an object")
        project_alias = str(value.get("project_alias", "")).strip()
        if project_alias not in projects:
            raise ConfigError(f"Bucket alias '{alias}' references unknown project alias '{project_alias}'")
        _require_capability(project_alias, projects[project_alias].capabilities, "gcs")
        allowed_prefixes_raw = value.get("allowed_prefixes", [])
        if not isinstance(allowed_prefixes_raw, list):
            raise ConfigError(f"Bucket alias '{alias}' allowed_prefixes must be a list")
        buckets[alias] = BucketConfig(
            bucket=str(value.get("bucket", "")).strip(),
            project_alias=project_alias,
            allowed_prefixes=tuple(str(item) for item in allowed_prefixes_raw),
            signed_url_ttl_seconds=int(value.get("signed_url_ttl_seconds", 0)),
        )
        if not buckets[alias].bucket:
            raise ConfigError(f"Bucket alias '{alias}' must define bucket")

    topics: dict[str, TopicConfig] = {}
    for alias, value in topics_raw.items():
        if not isinstance(value, dict):
            raise ConfigError(f"Topic alias '{alias}' must map to an object")
        project_alias = str(value.get("project_alias", "")).strip()
        if project_alias not in projects:
            raise ConfigError(f"Topic alias '{alias}' references unknown project alias '{project_alias}'")
        _require_capability(project_alias, projects[project_alias].capabilities, "pubsub")
        topic = str(value.get("topic", "")).strip()
        if not topic:
            raise ConfigError(f"Topic alias '{alias}' must define topic")
        topics[alias] = TopicConfig(project_alias=project_alias, topic=topic)

    for alias, project in projects.items():
        if not os.path.isfile(project.credential_file):
            raise ConfigError(
                f"Credential file for project alias '{alias}' not found at {project.credential_file}"
            )

    return Settings(
        app_host=os.getenv("APP_HOST", "0.0.0.0"),
        app_port=int(os.getenv("APP_PORT", "8080")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        validate_gcp_apis=_parse_bool("VALIDATE_GCP_APIS", default=False),
        caller_tokens={str(key): str(value) for key, value in caller_tokens_raw.items()},
        projects=projects,
        buckets=buckets,
        topics=topics,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()

