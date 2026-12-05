import httpx


class NtfyNotificationGateway:
    name = "ntfy"

    def __init__(self, server_url: str, topic: str) -> None:
        self._server_url = server_url.rstrip("/")
        self._topic = topic.strip()

    @property
    def is_configured(self) -> bool:
        return bool(self._server_url and self._topic)

    async def send_message(self, title: str, body: str, url: str | None = None) -> bool:
        if not self.is_configured:
            return False

        endpoint = f"{self._server_url}/{self._topic}"
        headers = {
            "Title": title,
            "Markdown": "yes",
        }
        if url:
            headers["Click"] = url

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(endpoint, content=body.encode("utf-8"), headers=headers)
                return resp.is_success
        except httpx.HTTPError:
            return False
