"""Desktop automation hands (local macOS AppleScript + cloud-to-Mac Supabase relay)."""

from jarvis.infrastructure.desktop.gemini_desktop_hand import MacOsGeminiDesktopHand
from jarvis.infrastructure.desktop.remote_mac_hand import RemoteMacDesktopHand

__all__ = ["MacOsGeminiDesktopHand", "RemoteMacDesktopHand"]
