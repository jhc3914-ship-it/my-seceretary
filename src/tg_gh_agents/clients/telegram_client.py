"""Telegram Bot API client built on standard library HTTP."""

from __future__ import annotations

from typing import Any, Callable

from tg_gh_agents.clients.http_utils import request_json


TELEGRAM_MAX_LEN = 4000


def split_message(text: str, max_len: int = TELEGRAM_MAX_LEN) -> list[str]:
    """Split long text into chunks under Telegram's message character limit."""
    if len(text) <= max_len:
        return [text]
    chunks: list[str] = []
    remaining = text
    while remaining:
        if len(remaining) <= max_len:
            chunks.append(remaining)
            break
        cut = remaining.rfind("\n", 0, max_len)
        if cut <= 0:
            cut = max_len
        chunks.append(remaining[:cut])
        remaining = remaining[cut:].lstrip("\n")
    return chunks


class TelegramClient:
    """Lightweight Telegram Bot API wrapper."""

    def __init__(
        self,
        bot_token: str,
        *,
        base_url: str = "https://api.telegram.org",
        requester: Callable[..., Any] = request_json,
    ) -> None:
        self._bot_token = bot_token
        self._base_url = base_url.rstrip("/")
        self._request = requester

    def _endpoint(self, method_name: str) -> str:
        return f"{self._base_url}/bot{self._bot_token}/{method_name}"

    def get_me(self) -> dict[str, Any]:
        """Verify bot credentials and return bot profile."""
        data = self._request("GET", self._endpoint("getMe"))
        return data.get("result", {})

    def get_updates(self, *, offset: int | None = None, timeout: int = 20) -> list[dict[str, Any]]:
        """Long-poll incoming Telegram updates."""
        params: dict[str, Any] = {"timeout": timeout}
        if offset is not None:
            params["offset"] = offset
        data = self._request("GET", self._endpoint("getUpdates"), params=params, timeout=timeout + 10)
        return data.get("result", [])

    def send_message(
        self,
        chat_id: str | int,
        text: str,
        *,
        parse_mode: str | None = "HTML",
        reply_markup: dict[str, Any] | None = None,
        disable_web_page_preview: bool = True,
    ) -> list[dict[str, Any]]:
        """Send a message, automatically chunking if it exceeds Telegram limits."""
        chunks = split_message(text)
        responses: list[dict[str, Any]] = []
        for idx, chunk in enumerate(chunks):
            payload: dict[str, Any] = {
                "chat_id": chat_id,
                "text": chunk,
                "disable_web_page_preview": disable_web_page_preview,
            }
            if parse_mode:
                payload["parse_mode"] = parse_mode
            if reply_markup and idx == len(chunks) - 1:
                payload["reply_markup"] = reply_markup
            res = self._request("POST", self._endpoint("sendMessage"), payload=payload)
            responses.append(res.get("result", {}))
        return responses

    def answer_callback_query(self, callback_query_id: str, text: str | None = None) -> dict[str, Any]:
        """Acknowledge an inline keyboard button press."""
        payload: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text
        res = self._request("POST", self._endpoint("answerCallbackQuery"), payload=payload)
        return res
