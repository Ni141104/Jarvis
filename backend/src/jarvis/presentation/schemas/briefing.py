from pydantic import BaseModel, Field


class BriefingItemSchema(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    summary: str = Field(..., min_length=1, max_length=1000)
    url: str | None = None


class BriefingSectionSchema(BaseModel):
    heading: str = Field(..., min_length=1, max_length=120)
    items: list[BriefingItemSchema] = Field(default_factory=list)


class BriefingPublishRequest(BaseModel):
    edition_date: str = Field(..., min_length=4, max_length=64)
    summary: str = Field(..., min_length=1, max_length=1500)
    sections: list[BriefingSectionSchema] = Field(default_factory=list)


class BriefingPublishResponse(BaseModel):
    saved: bool
    edition_date: str
    channels_notified: list[str]
    channels_failed: list[str]


class BriefingDetailResponse(BaseModel):
    edition_date: str
    summary: str
    sections: list[BriefingSectionSchema]
    markdown: str
    created_at: str


class VoiceTokenRequest(BaseModel):
    room_name: str = Field(default="jarvis-personal", min_length=1, max_length=128)
    participant_name: str = Field(default="nikhil-nothing-3a-lite", min_length=1, max_length=128)


class VoiceTokenResponse(BaseModel):
    livekit_url: str
    room_name: str
    token: str
