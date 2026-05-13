from __future__ import annotations

import base64
import logging
from functools import lru_cache

from fastapi import HTTPException, status

from app.config import BucketConfig, ProjectConfig, Settings, TopicConfig, get_settings
from app.models import FcmSendRequest, GcsUploadRequest, PubSubPublishRequest

logger = logging.getLogger("gcloud")


def _mask_token(value: str | None) -> str | None:
    if not value:
        return None
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"


@lru_cache(maxsize=8)
def get_firebase_app(project_alias: str):
    import firebase_admin
    from firebase_admin import credentials

    settings = get_settings()
    project = settings.projects[project_alias]
    try:
        return firebase_admin.get_app(project_alias)
    except ValueError:
        cred = credentials.Certificate(project.credential_file)
        return firebase_admin.initialize_app(
            cred,
            {"projectId": project.project_id},
            name=project_alias,
        )


@lru_cache(maxsize=8)
def get_storage_client(project_alias: str):
    from google.cloud import storage

    settings = get_settings()
    project = settings.projects[project_alias]
    return storage.Client.from_service_account_json(
        project.credential_file,
        project=project.project_id,
    )


@lru_cache(maxsize=8)
def get_pubsub_publisher(project_alias: str):
    from google.cloud import pubsub_v1

    settings = get_settings()
    project = settings.projects[project_alias]
    return pubsub_v1.PublisherClient.from_service_account_file(project.credential_file)


def _get_project_alias(settings: Settings, project_alias: str, capability: str) -> ProjectConfig:
    project = settings.projects.get(project_alias)
    if project is None or capability not in project.capabilities:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown or unsupported project alias '{project_alias}'",
        )
    return project


def _get_bucket(settings: Settings, bucket_alias: str) -> BucketConfig:
    bucket = settings.buckets.get(bucket_alias)
    if bucket is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown bucket alias '{bucket_alias}'",
        )
    return bucket


def _get_topic(settings: Settings, topic_alias: str) -> TopicConfig:
    topic = settings.topics.get(topic_alias)
    if topic is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown topic alias '{topic_alias}'",
        )
    return topic


def send_fcm(request: FcmSendRequest) -> dict[str, str | bool | None]:
    from firebase_admin import exceptions as firebase_exceptions
    from firebase_admin import messaging

    settings = get_settings()
    project = _get_project_alias(settings, request.project_alias, "fcm")
    app = get_firebase_app(request.project_alias)

    apns_config = None
    # iOS 13+ expects explicit APNs headers and a sound in aps; notification-only FCM
    # sometimes does not surface alerts reliably without this block.
    if request.notification:
        apns_config = messaging.APNSConfig(
            headers={
                "apns-priority": "10",
                "apns-push-type": "alert",
            },
            payload=messaging.APNSPayload(
                aps=messaging.Aps(sound="default"),
            ),
        )

    message = messaging.Message(
        token=request.token,
        topic=request.topic,
        notification=(
            messaging.Notification(**request.notification.model_dump(exclude_none=True))
            if request.notification
            else None
        ),
        data=request.data,
        apns=apns_config,
    )

    try:
        message_id = messaging.send(message, app=app)
        return {"success": True, "message_id": message_id, "error_code": None, "error_message": None}
    except firebase_exceptions.FirebaseError as exc:
        logger.warning(
            "FCM send failed",
            extra={
                "operation": "fcm_send",
                "project_alias": request.project_alias,
                "success": False,
            },
        )
        return {
            "success": False,
            "message_id": None,
            "error_code": exc.code if hasattr(exc, "code") else "firebase_error",
            "error_message": str(exc),
        }


def upload_to_gcs(request: GcsUploadRequest, caller_stack: str) -> dict[str, str | None]:
    settings = get_settings()
    bucket_config = _get_bucket(settings, request.bucket_alias)
    project = _get_project_alias(settings, bucket_config.project_alias, "gcs")

    if bucket_config.allowed_prefixes and not any(
        request.object_key.startswith(prefix) for prefix in bucket_config.allowed_prefixes
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Object key '{request.object_key}' is outside allowed prefixes for bucket alias '{request.bucket_alias}'",
        )

    storage_client = get_storage_client(bucket_config.project_alias)
    bucket = storage_client.bucket(bucket_config.bucket)
    blob = bucket.blob(request.object_key)

    payload = (
        base64.b64decode(request.content_base64)
        if request.content_base64 is not None
        else request.text_content.encode("utf-8")
    )
    blob.metadata = request.metadata or {}
    blob.metadata.setdefault("caller_stack", caller_stack)
    blob.upload_from_string(payload, content_type=request.content_type)

    signed_url = None
    if request.generate_signed_url:
        if bucket_config.signed_url_ttl_seconds <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Bucket alias '{request.bucket_alias}' is not configured for signed URLs",
            )
        signed_url = blob.generate_signed_url(expiration=bucket_config.signed_url_ttl_seconds)

    return {
        "bucket": bucket.name,
        "object_path": blob.name,
        "generation": str(blob.generation) if blob.generation is not None else None,
        "metageneration": str(blob.metageneration) if blob.metageneration is not None else None,
        "signed_url": signed_url,
    }


def publish_to_pubsub(request: PubSubPublishRequest) -> dict[str, str]:
    settings = get_settings()
    topic_config = _get_topic(settings, request.topic_alias)
    project = _get_project_alias(settings, topic_config.project_alias, "pubsub")
    publisher = get_pubsub_publisher(topic_config.project_alias)
    topic_path = publisher.topic_path(project.project_id, topic_config.topic)
    message_id = publisher.publish(
        topic_path,
        base64.b64decode(request.data),
        **(request.attributes or {}),
    ).result(timeout=30)
    return {"message_id": message_id}


def validate_api_access() -> None:
    settings = get_settings()
    if not settings.validate_gcp_apis:
        return

    import google.auth.transport.requests
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    required_services_by_capability = {
        "fcm": ["firebase.googleapis.com"],
        "gcs": ["storage.googleapis.com"],
        "pubsub": ["pubsub.googleapis.com"],
    }

    for alias, project in settings.projects.items():
        credentials = service_account.Credentials.from_service_account_file(
            project.credential_file,
            scopes=["https://www.googleapis.com/auth/cloud-platform.read-only"],
        )
        credentials.refresh(google.auth.transport.requests.Request())
        serviceusage = build("serviceusage", "v1", credentials=credentials, cache_discovery=False)
        required = {
            service_name
            for capability, services in required_services_by_capability.items()
            if capability in project.capabilities
            for service_name in services
        }
        enabled = set()
        request = serviceusage.services().list(parent=f"projects/{project.project_id}", filter="state:ENABLED")
        while request is not None:
            response = request.execute()
            for item in response.get("services", []):
                name = item.get("config", {}).get("name")
                if name:
                    enabled.add(name)
            request = serviceusage.services().list_next(request, response)
        missing = required - enabled
        if missing:
            raise RuntimeError(f"Project alias '{alias}' is missing enabled APIs: {', '.join(sorted(missing))}")

