"""Desktop automation hands (Antigravity CLI + local macOS AppleScript + cloud-to-Mac relay)."""

from jarvis.infrastructure.desktop.antigravity_cli_hand import AntigravityCliHand
from jarvis.infrastructure.desktop.gemini_desktop_hand import MacOsGeminiDesktopHand
from jarvis.infrastructure.desktop.remote_mac_hand import RemoteMacDesktopHand

__all__ = ["AntigravityCliHand", "MacOsGeminiDesktopHand", "RemoteMacDesktopHand"]
