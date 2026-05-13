from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, model_validator


class NotificationPayload(BaseModel):
    title: str | None = None
    body: str | None = None
    image: str | None = None


class FcmSendRequest(BaseModel):
    project_alias: str
    token: str | None = None
    topic: str | None = None
    notification: NotificationPayload | None = None
    data: dict[str, str] | None = None

    @model_validator(mode="after")
    def validate_target(self) -> "FcmSendRequest":
        if bool(self.token) == bool(self.topic):
            raise ValueError("Exactly one of token or topic must be provided")
        return self


class FcmSendResponse(BaseModel):
    success: bool
    message_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None


class GcsUploadRequest(BaseModel):
    bucket_alias: str
    object_key: str
    content_type: str = "application/octet-stream"
    metadata: dict[str, str] | None = None
    content_base64: str | None = None
    text_content: str | None = None
    generate_signed_url: bool = False

    @model_validator(mode="after")
    def validate_content(self) -> "GcsUploadRequest":
        if bool(self.content_base64) == bool(self.text_content):
            raise ValueError("Exactly one of content_base64 or text_content must be provided")
        return self


class GcsUploadResponse(BaseModel):
    bucket: str
    object_path: str
    generation: str | None = None
    metageneration: str | None = None
    signed_url: str | None = None


class PubSubPublishRequest(BaseModel):
    topic_alias: str
    data: str = Field(..., description="Base64-encoded message payload")
    attributes: dict[str, str] | None = None


class PubSubPublishResponse(BaseModel):
    message_id: str


class HealthResponse(BaseModel):
    status: str
    project_aliases: list[str]
    bucket_aliases: list[str]
    topic_aliases: list[str]
    api_validation_enabled: bool


class ErrorResponse(BaseModel):
    detail: str | dict[str, Any]

