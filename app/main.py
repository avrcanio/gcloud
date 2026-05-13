from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from app.auth import authenticate
from app.config import ConfigError, get_settings
from app.logging_setup import configure_logging
from app.models import (
    ErrorResponse,
    FcmSendRequest,
    FcmSendResponse,
    GcsUploadRequest,
    GcsUploadResponse,
    HealthResponse,
    PubSubPublishRequest,
    PubSubPublishResponse,
)
from app.services import publish_to_pubsub, send_fcm, upload_to_gcs, validate_api_access


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    validate_api_access()
    yield


app = FastAPI(title="gcloud internal api", version="0.1.0", lifespan=lifespan)
logger = logging.getLogger("gcloud")


@app.exception_handler(ConfigError)
async def handle_config_error(_: Request, exc: ConfigError) -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": str(exc)})


@app.get("/healthz", response_model=HealthResponse)
def healthz() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        project_aliases=sorted(settings.projects.keys()),
        bucket_aliases=sorted(settings.buckets.keys()),
        topic_aliases=sorted(settings.topics.keys()),
        api_validation_enabled=settings.validate_gcp_apis,
    )


@app.post(
    "/fcm/send",
    response_model=FcmSendResponse,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 400: {"model": ErrorResponse}},
)
def fcm_send(
    payload: FcmSendRequest,
    caller_stack: str = Depends(authenticate),
    x_correlation_id: str | None = Header(default=None),
) -> FcmSendResponse:
    correlation_id = x_correlation_id or str(uuid.uuid4())
    result = send_fcm(payload)
    logger.info(
        "Processed FCM send",
        extra={
            "caller_stack": caller_stack,
            "operation": "fcm_send",
            "project_alias": payload.project_alias,
            "correlation_id": correlation_id,
            "success": result["success"],
        },
    )
    return FcmSendResponse(**result)


@app.post(
    "/gcs/upload",
    response_model=GcsUploadResponse,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 400: {"model": ErrorResponse}},
)
def gcs_upload(
    payload: GcsUploadRequest,
    caller_stack: str = Depends(authenticate),
    x_correlation_id: str | None = Header(default=None),
) -> GcsUploadResponse:
    correlation_id = x_correlation_id or str(uuid.uuid4())
    result = upload_to_gcs(payload, caller_stack=caller_stack)
    logger.info(
        "Processed GCS upload",
        extra={
            "caller_stack": caller_stack,
            "operation": "gcs_upload",
            "project_alias": get_settings().buckets[payload.bucket_alias].project_alias,
            "correlation_id": correlation_id,
            "success": True,
        },
    )
    return GcsUploadResponse(**result)


@app.post(
    "/pubsub/publish",
    response_model=PubSubPublishResponse,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 400: {"model": ErrorResponse}},
)
def pubsub_publish(
    payload: PubSubPublishRequest,
    caller_stack: str = Depends(authenticate),
    x_correlation_id: str | None = Header(default=None),
) -> PubSubPublishResponse:
    correlation_id = x_correlation_id or str(uuid.uuid4())
    result = publish_to_pubsub(payload)
    logger.info(
        "Processed Pub/Sub publish",
        extra={
            "caller_stack": caller_stack,
            "operation": "pubsub_publish",
            "project_alias": get_settings().topics[payload.topic_alias].project_alias,
            "correlation_id": correlation_id,
            "success": True,
        },
    )
    return PubSubPublishResponse(**result)

