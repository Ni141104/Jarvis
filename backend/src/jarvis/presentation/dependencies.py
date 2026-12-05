from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from jarvis.application.use_cases.deliver_briefing import DeliverBriefingUseCase
from jarvis.application.use_cases.orchestrate_command import OrchestrateCommandUseCase
from jarvis.domain.gateways.protocols import (
    DesktopHandGateway,
    EventBusGateway,
    NotificationGateway,
)
from jarvis.infrastructure.config import Settings, get_settings
from jarvis.infrastructure.desktop.gemini_desktop_hand import MacOsGeminiDesktopHand
from jarvis.infrastructure.desktop.remote_mac_hand import RemoteMacDesktopHand
from jarvis.infrastructure.events.supabase_realtime_bus import SupabaseRealtimeEventBus
from jarvis.infrastructure.notifications.ntfy_gateway import NtfyNotificationGateway
from jarvis.infrastructure.notifications.telegram_gateway import TelegramNotificationGateway
from jarvis.infrastructure.persistence.briefing_store import JsonBriefingStore

_bearer = HTTPBearer(auto_error=False)


def verify_api_token(
    credentials: HTTPAuthorizationCredentials | None = Security(_bearer),
    settings: Settings = Depends(get_settings),
) -> None:
    if not settings.jarvis_api_token:
        return
    if credentials is None or credentials.credentials != settings.jarvis_api_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing JARVIS API token",
        )


def get_briefing_store(settings: Settings = Depends(get_settings)) -> JsonBriefingStore:
    return JsonBriefingStore(settings.jarvis_data_dir)


def get_notification_gateways(
    settings: Settings = Depends(get_settings),
) -> list[NotificationGateway]:
    gateways: list[NotificationGateway] = []
    tg = TelegramNotificationGateway(settings.telegram_bot_token, settings.telegram_chat_id)
    if tg.is_configured:
        gateways.append(tg)
    ntfy = NtfyNotificationGateway(settings.ntfy_server_url, settings.ntfy_topic)
    if ntfy.is_configured:
        gateways.append(ntfy)
    return gateways


def get_deliver_briefing_use_case(
    store: JsonBriefingStore = Depends(get_briefing_store),
    gateways: list[NotificationGateway] = Depends(get_notification_gateways),
) -> DeliverBriefingUseCase:
    return DeliverBriefingUseCase(repository=store, gateways=gateways)


def get_event_bus(settings: Settings = Depends(get_settings)) -> EventBusGateway:
    return SupabaseRealtimeEventBus(
        supabase_url=settings.supabase_url,
        api_key=settings.effective_supabase_key,
        table=settings.supabase_realtime_table,
    )


def get_orchestrator(settings: Settings = Depends(get_settings)) -> OrchestrateCommandUseCase:
    return OrchestrateCommandUseCase(repo_path=str(settings.jarvis_repo_path))


def get_desktop_hand(
    settings: Settings = Depends(get_settings),
    event_bus: EventBusGateway = Depends(get_event_bus),
) -> DesktopHandGateway:
    if settings.effective_is_cloud_mode:
        return RemoteMacDesktopHand(
            event_bus=event_bus,
            mac_tasks_topic=settings.supabase_mac_tasks_topic,
            app_name=settings.gemini_desktop_app_name,
        )
    return MacOsGeminiDesktopHand(
        app_name=settings.gemini_desktop_app_name,
        data_dir=settings.jarvis_data_dir,
        dry_run=settings.gemini_desktop_dry_run,
        use_realtime_bus=event_bus.is_configured,
        realtime_topic=settings.supabase_realtime_topic,
        backend_dir=settings.jarvis_repo_path / "backend",
    )
