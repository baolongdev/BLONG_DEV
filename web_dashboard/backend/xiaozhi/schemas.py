from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field


class ProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    device_id: str
    client_id: Optional[UUID] = None
    websocket_url: str
    protocol_version: int = Field(default=1, ge=1, le=1)
    token: Optional[str] = None
    auto_reconnect: bool = True
    mode: str = Field(default="manual", pattern="^(manual|ota)$")
    ota_url: Optional[str] = None
    virtual_model: Optional[str] = Field(default="xiaozhi-virtual-device", max_length=120)
    app_version: Optional[str] = Field(default="1.0.0", max_length=64)
    mcp_enabled: bool = False
    mcp_tools: list[str] = Field(default_factory=list, max_length=9)


class ProfilePatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    device_id: Optional[str] = None
    websocket_url: Optional[str] = None
    protocol_version: Optional[int] = Field(default=None, ge=1, le=1)
    token: Optional[str] = None
    auto_reconnect: Optional[bool] = None
    mode: Optional[str] = Field(default=None, pattern="^(manual|ota)$")
    ota_url: Optional[str] = None
    virtual_model: Optional[str] = Field(default=None, max_length=120)
    app_version: Optional[str] = Field(default=None, max_length=64)
    mcp_enabled: Optional[bool] = None
    mcp_tools: Optional[list[str]] = Field(default=None, max_length=9)


class ProfileView(BaseModel):
    id: UUID
    name: str
    device_id: str
    client_id: UUID
    websocket_url: str
    protocol_version: int
    token_configured: bool
    auto_reconnect: bool
    created_at: str
    updated_at: str
    mode: str = "manual"
    ota_url: Optional[str] = None
    virtual_model: Optional[str] = None
    app_version: Optional[str] = None
    activation_status: str = "NOT_CONFIGURED"
    activation_code: Optional[str] = None
    activation_message: Optional[str] = None
    activation_timeout_ms: Optional[int] = None
    firmware_version: Optional[str] = None
    last_provision_error: Optional[str] = None


class StatusView(BaseModel):
    profile_id: UUID
    state: str
    session_id: Optional[str] = None
    server_audio_params: Optional[dict] = None
    connected_at: Optional[str] = None
    last_error: Optional[str] = None
    reconnect_count: int = 0
