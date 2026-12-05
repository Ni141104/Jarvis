from pydantic import BaseModel, Field


class EventPublishRequest(BaseModel):
    topic: str = Field(default="responses", min_length=1, max_length=120)
    source: str = Field(default="gemini_desktop", min_length=1, max_length=120)
    spoken_summary: str = Field(..., min_length=1, max_length=1000)
    full_body: str = Field(default="", max_length=20000)
    correlation_id: str | None = Field(default=None, max_length=120)
    notify_phone: bool = Field(
        default=True,
        description="Also fan out to configured Telegram/ntfy phone channels.",
    )


class EventPublishResponse(BaseModel):
    event_id: str
    topic: str
    vault: str
    published_to_supabase: bool
    channels_notified: list[str]
    channels_failed: list[str]


class ClientConfigResponse(BaseModel):
    """Safe public runtime configuration for the Nothing Intelligence client UI (zero secrets)."""

    app_name: str = "Nothing Intelligence"
    execution_mode: str
    has_livekit: bool
    has_supabase_realtime: bool
    supabase_url: str
    supabase_publishable_key: str
    supabase_realtime_table: str
    responses_topic: str
    mac_tasks_topic: str
    mac_status_topic: str
    requires_api_token: bool


class TaskDispatchRequest(BaseModel):
    instruction: str = Field(..., min_length=1, max_length=4000)
    new_chat: bool = Field(default=False)
    confirmed: bool = Field(default=False)


class TaskDispatchResponse(BaseModel):
    route: str
    dispatched: bool
    requires_confirmation: bool
    message: str
    target: str
