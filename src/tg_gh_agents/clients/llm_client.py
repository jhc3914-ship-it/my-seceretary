"""Unified LLM client supporting Gemini, OpenAI-compatible APIs, and offline fallback."""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from tg_gh_agents.clients.http_utils import request_json
from tg_gh_agents.config import AgentConfig


def _strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else cleaned


class LLMClient:
    """Provider-agnostic text & JSON generation client."""

    def __init__(
        self,
        config: AgentConfig,
        *,
        requester: Callable[..., Any] = request_json,
        heuristic_handler: Callable[[str, str], str] | None = None,
    ) -> None:
        self._config = config
        self._request = requester
        self._heuristic_handler = heuristic_handler

    @property
    def provider(self) -> str:
        return self._config.llm_provider

    def generate_text(self, system_prompt: str, user_prompt: str, *, temperature: float = 0.3) -> str:
        """Generate a text response using the configured LLM provider."""
        provider = self._config.llm_provider
        if provider == "gemini" and self._config.gemini_api_key:
            return self._call_gemini(system_prompt, user_prompt, temperature=temperature)
        if provider == "openai" and self._config.openai_api_key:
            return self._call_openai(system_prompt, user_prompt, temperature=temperature)
        if self._heuristic_handler is not None:
            return self._heuristic_handler(system_prompt, user_prompt)
        return self._default_heuristic(system_prompt, user_prompt)

    def generate_json(self, system_prompt: str, user_prompt: str, *, temperature: float = 0.2) -> dict[str, Any]:
        """Generate and parse a JSON object response from the LLM."""
        raw = self.generate_text(
            f"{system_prompt}\nRespond ONLY with a valid JSON object.",
            user_prompt,
            temperature=temperature,
        )
        cleaned = _strip_code_fences(raw)
        return json.loads(cleaned)

    def _call_gemini(self, system_prompt: str, user_prompt: str, *, temperature: float) -> str:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._config.gemini_model}:generateContent?key={self._config.gemini_api_key}"
        )
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": temperature},
        }
        data = self._request("POST", url, payload=payload, timeout=60.0)
        candidates = data.get("candidates", [])
        if not candidates:
            raise RuntimeError(f"Gemini returned no candidates: {data}")
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(part.get("text", "") for part in parts).strip()

    def _call_openai(self, system_prompt: str, user_prompt: str, *, temperature: float) -> str:
        url = f"{self._config.openai_base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self._config.openai_api_key}"}
        payload = {
            "model": self._config.openai_model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        data = self._request("POST", url, headers=headers, payload=payload, timeout=60.0)
        choices = data.get("choices", [])
        if not choices:
            raise RuntimeError(f"OpenAI-compatible endpoint returned no choices: {data}")
        return choices[0].get("message", {}).get("content", "").strip()

    @staticmethod
    def _default_heuristic(system_prompt: str, user_prompt: str) -> str:
        """Deterministic offline fallback when no external LLM key is configured."""
        return (
            "[Heuristic Mode - no LLM API key configured]\n"
            f"Summary based on input ({len(user_prompt)} chars):\n"
            f"{user_prompt[:500]}"
        )
