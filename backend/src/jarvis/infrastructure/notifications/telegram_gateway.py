import httpx


class TelegramNotificationGateway:
    name = "telegram"

    def __init__(self, bot_token: str, chat_id: str) -> None:
        self._bot_token = bot_token.strip()
        self._chat_id = chat_id.strip()

    @property
    def is_configured(self) -> bool:
        return bool(self._bot_token and self._chat_id)

    async def send_message(self, title: str, body: str, url: str | None = None) -> bool:
        if not self.is_configured:
            return False

        text = f"*{title}*\n\n{body}"
        if url:
            text += f"\n\n{url}"

        if len(text) > 4000:
            text = text[:3990] + "\n..."

        endpoint = f"https://api.telegram.org/bot{self._bot_token}/sendMessage"
        payload = {
            "chat_id": self._chat_id,
            "text": text,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True,
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(endpoint, json=payload)
                return resp.is_success
        except httpx.HTTPError:
            return False
