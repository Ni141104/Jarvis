import asyncio

from fastapi import APIRouter, Depends, HTTPException, status
from livekit import api as livekit_api

from jarvis.application.use_cases.deliver_briefing import DeliverBriefingUseCase
from jarvis.application.use_cases.orchestrate_command import OrchestrateCommandUseCase
from jarvis.domain.entities.briefing import BriefingItem, BriefingSection, DailyBriefing
from jarvis.domain.entities.events import KairosEvent
from jarvis.domain.gateways.protocols import (
    DesktopHandGateway,
    EventBusGateway,
    NotificationGateway,
)
from jarvis.domain.value_objects.orchestration import ExecutionRoute
from jarvis.domain.value_objects.vault import VaultScope
from jarvis.infrastructure.config import Settings, get_settings
from jarvis.infrastructure.persistence.briefing_store import JsonBriefingStore
from jarvis.presentation.dependencies import (
    get_briefing_store,
    get_deliver_briefing_use_case,
    get_desktop_hand,
    get_event_bus,
    get_notification_gateways,
    get_orchestrator,
    verify_api_token,
)
from jarvis.presentation.schemas.briefing import (
    BriefingDetailResponse,
    BriefingItemSchema,
    BriefingPublishRequest,
    BriefingPublishResponse,
    BriefingSectionSchema,
    VoiceTokenRequest,
    VoiceTokenResponse,
)
from jarvis.presentation.schemas.events import (
    ClientConfigResponse,
    EventPublishRequest,
    EventPublishResponse,
    TaskDispatchRequest,
    TaskDispatchResponse,
)

router = APIRouter(prefix="/api/v1", tags=["jarvis-v1"])


@router.get("/health")
async def healthcheck() -> dict[str, str]:
    return {"status": "ok", "service": "jarvis-backend"}


@router.get("/client-config", response_model=ClientConfigResponse)
async def get_client_config(
    settings: Settings = Depends(get_settings),
) -> ClientConfigResponse:
    """Return safe public config for Nothing Intelligence (never includes secret keys)."""
    return ClientConfigResponse(
        execution_mode="cloud" if settings.effective_is_cloud_mode else "local_mac",
        has_livekit=bool(
            settings.livekit_url and settings.livekit_api_key and settings.livekit_api_secret
        ),
        has_supabase_realtime=bool(settings.supabase_url and settings.supabase_publishable_key),
        supabase_url=settings.supabase_url.strip().rstrip("/"),
        supabase_publishable_key=settings.supabase_publishable_key.strip(),
        supabase_realtime_table=settings.supabase_realtime_table,
        responses_topic=settings.supabase_realtime_topic,
        mac_tasks_topic=settings.supabase_mac_tasks_topic,
        mac_status_topic=settings.supabase_mac_status_topic,
        requires_api_token=bool(settings.jarvis_api_token),
    )


@router.post(
    "/tasks/dispatch",
    response_model=TaskDispatchResponse,
    dependencies=[Depends(verify_api_token)],
)
async def dispatch_task(
    payload: TaskDispatchRequest,
    orchestrator: OrchestrateCommandUseCase = Depends(get_orchestrator),
    desktop_hand: DesktopHandGateway = Depends(get_desktop_hand),
    settings: Settings = Depends(get_settings),
) -> TaskDispatchResponse:
    """Dispatch a command from Nothing Intelligence through the Kairos Orchestrator."""
    decision = orchestrator.decide(payload.instruction, vault=VaultScope.PERSONAL)

    if decision.requires_confirmation and not payload.confirmed:
        return TaskDispatchResponse(
            route=decision.route.value,
            dispatched=False,
            requires_confirmation=True,
            message="This command includes a sensitive action (like git push or delete). Confirm to proceed.",
            target="confirmation_gate",
        )

    if decision.route == ExecutionRoute.GEMINI_DESKTOP:
        dispatch = await desktop_hand.dispatch_prompt(
            decision.refined_prompt,
            new_chat=payload.new_chat or decision.open_new_chat,
            auto_submit=settings.gemini_desktop_auto_submit,
            expect_reply_file=True,
            vault=VaultScope.PERSONAL,
        )
        return TaskDispatchResponse(
            route=decision.route.value,
            dispatched=dispatch.dispatched,
            requires_confirmation=False,
            message=dispatch.message,
            target=dispatch.app_name,
        )

    return TaskDispatchResponse(
        route=decision.route.value,
        dispatched=True,
        requires_confirmation=False,
        message=f"Routed to {decision.route.value}: {decision.reason}",
        target=decision.route.value,
    )


@router.post(
    "/briefings",
    response_model=BriefingPublishResponse,
    dependencies=[Depends(verify_api_token)],
)
async def publish_briefing(
    payload: BriefingPublishRequest,
    use_case: DeliverBriefingUseCase = Depends(get_deliver_briefing_use_case),
) -> BriefingPublishResponse:
    sections = tuple(
        BriefingSection(
            heading=sec.heading,
            items=tuple(
                BriefingItem(title=item.title, summary=item.summary, url=item.url)
                for item in sec.items
            ),
        )
        for sec in payload.sections
    )
    briefing = DailyBriefing(
        edition_date=payload.edition_date,
        summary=payload.summary,
        sections=sections,
    )
    result = await use_case.execute(briefing)
    return BriefingPublishResponse(
        saved=result.saved,
        edition_date=briefing.edition_date,
        channels_notified=result.channels_notified,
        channels_failed=result.channels_failed,
    )


@router.get(
    "/briefings/latest",
    response_model=BriefingDetailResponse,
    dependencies=[Depends(verify_api_token)],
)
async def get_latest_briefing(
    store: JsonBriefingStore = Depends(get_briefing_store),
) -> BriefingDetailResponse:
    briefing = await store.get_latest()
    if briefing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No morning briefing has been published yet.",
        )
    return BriefingDetailResponse(
        edition_date=briefing.edition_date,
        summary=briefing.summary,
        sections=[
            BriefingSectionSchema(
                heading=sec.heading,
                items=[
                    BriefingItemSchema(title=i.title, summary=i.summary, url=i.url)
                    for i in sec.items
                ],
            )
            for sec in briefing.sections
        ],
        markdown=briefing.to_markdown(),
        created_at=briefing.created_at,
    )


@router.post(
    "/events/publish",
    response_model=EventPublishResponse,
    dependencies=[Depends(verify_api_token)],
)
async def publish_event(
    payload: EventPublishRequest,
    event_bus: EventBusGateway = Depends(get_event_bus),
    gateways: list[NotificationGateway] = Depends(get_notification_gateways),
) -> EventPublishResponse:
    if not event_bus.is_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Realtime is not configured. Set SUPABASE_URL and SUPABASE_SECRET_KEY in backend/.env.",
        )

    event = KairosEvent(
        topic=payload.topic,
        source=payload.source,
        spoken_summary=payload.spoken_summary,
        full_body=payload.full_body,
        correlation_id=payload.correlation_id,
        vault=VaultScope.PERSONAL,
    )
    published = await event_bus.publish(event)

    notified: list[str] = []
    failed: list[str] = []
    if payload.notify_phone and gateways:
        title = f"Kairos ({published.topic})"
        body = published.full_body or published.spoken_summary
        results = await asyncio.gather(
            *(gw.send_message(title=title, body=body) for gw in gateways),
            return_exceptions=True,
        )
        for gw, res in zip(gateways, results, strict=True):
            if res is True:
                notified.append(gw.name)
            else:
                failed.append(gw.name)

    return EventPublishResponse(
        event_id=published.id,
        topic=published.topic,
        vault=published.vault.value,
        published_to_supabase=True,
        channels_notified=notified,
        channels_failed=failed,
    )


@router.post(
    "/voice/token",
    response_model=VoiceTokenResponse,
    dependencies=[Depends(verify_api_token)],
)
async def create_voice_token(
    payload: VoiceTokenRequest,
    settings: Settings = Depends(get_settings),
) -> VoiceTokenResponse:
    if not (settings.livekit_url and settings.livekit_api_key and settings.livekit_api_secret):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LiveKit credentials are not configured in .env",
        )

    token = (
        livekit_api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(payload.participant_name)
        .with_name(payload.participant_name)
        .with_grants(
            livekit_api.VideoGrants(
                room_join=True,
                room=payload.room_name,
            )
        )
        .with_room_config(
            livekit_api.RoomConfiguration(
                agents=[livekit_api.RoomAgentDispatch(agent_name="jarvis-voice")]
            )
        )
        .to_jwt()
    )
    return VoiceTokenResponse(
        livekit_url=settings.livekit_url,
        room_name=payload.room_name,
        token=token,
    )
