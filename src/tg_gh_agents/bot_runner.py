"""Unified Telegram polling router orchestrating NBA, Weather, and Engineering News agents."""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from tg_gh_agents.agents.common import esc
from tg_gh_agents.agents.eng_news_agent import EngineeringNewsAgent
from tg_gh_agents.agents.nba_agent import NBAResultsAgent
from tg_gh_agents.agents.weather_agent import WeatherAgent
from tg_gh_agents.clients.github_client import GitHubClient
from tg_gh_agents.clients.http_utils import request_json
from tg_gh_agents.clients.llm_client import LLMClient
from tg_gh_agents.clients.telegram_client import TelegramClient
from tg_gh_agents.config import AgentConfig

HELP_TEXT = """🤖 <b>매일 데일리 AI 에이전트 3종</b>

<b>1) 🏀 NBA 경기 결과 에이전트</b>
• <code>/nba</code> — 오늘/최근 NBA 경기 결과 &amp; AI 브리핑
• <code>/nba 20261215</code> — 특정 날짜 경기 결과

<b>2) 🌤️ 매일 날씨 에이전트</b>
• <code>/weather</code> — 기본 도시(Seoul) 오늘 날씨 &amp; 옷차림 팁
• <code>/weather 부산</code> — 지정 도시 날씨 확인

<b>3) 🧠 공대생 필수 뉴스 1선 에이전트</b>
• <code>/news</code> — 오늘 공대생에게 가장 중요한 뉴스 1개 요약

<b>⚡ 한 번에 다 받기</b>
• <code>/morning [도시명]</code> — 위 3개 브리핑을 순서대로 모두 받기
"""

QUICK_MENU_MARKUP = {
    "inline_keyboard": [
        [
            {"text": "🏀 NBA 결과", "callback_data": "run|nba"},
            {"text": "🌤️ 오늘 날씨", "callback_data": "run|weather"},
        ],
        [
            {"text": "🧠 공대생 뉴스 1개", "callback_data": "run|news"},
            {"text": "🌅 3개 모두 받기", "callback_data": "run|morning"},
        ],
    ]
}


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text)


class AgentBotRouter:
    """Routes Telegram updates and runs daily briefings across all 3 agents."""

    def __init__(
        self,
        config: AgentConfig,
        github: GitHubClient,
        telegram: TelegramClient,
        llm: LLMClient,
        *,
        requester: Callable[..., Any] = request_json,
        state_dir: str = ".state",
    ) -> None:
        self.config = config
        self.github = github
        self.telegram = telegram
        self.llm = llm
        self.nba = NBAResultsAgent(config, telegram, llm, requester=requester)
        self.weather = WeatherAgent(config, telegram, llm, requester=requester)
        self.eng_news = EngineeringNewsAgent(
            config,
            telegram,
            llm,
            requester=requester,
            state_path=f"{state_dir}/eng_news.json",
        )

    def send_morning_bundle(self, chat_id: str | int, *, city: str | None = None, archive_to_github: bool = False) -> list[str]:
        """Run all 3 daily agents and optionally archive the digest to a GitHub Issue."""
        reports = [
            self.nba.send_report(chat_id),
            self.weather.send_report(chat_id, city=city),
            self.eng_news.send_report(chat_id),
        ]
        if archive_to_github and self.config.github_token and self.config.github_archive_repo:
            self.archive_reports_to_github(reports)
        return reports

    def archive_reports_to_github(self, reports: list[str]) -> dict[str, Any]:
        """Save today's combined 3-agent briefing as a GitHub Issue in GITHUB_ARCHIVE_REPO."""
        tz = timezone(timedelta(hours=self.config.timezone_offset_hours))
        today = datetime.now(tz).strftime("%Y-%m-%d")
        body = "\n\n---\n\n".join(_strip_html(r) for r in reports)
        return self.github.create_issue(
            self.config.github_archive_repo,
            title=f"[Daily Briefing] {today} NBA · 날씨 · 공대생 뉴스",
            body=body,
        )

    def handle_update(self, update: dict[str, Any]) -> str:
        """Process a single Telegram update (command or quick-menu callback)."""
        if "callback_query" in update:
            cq = update["callback_query"]
            query_id = str(cq.get("id", ""))
            chat_id = cq.get("message", {}).get("chat", {}).get("id", self.config.telegram_chat_id)
            data = str(cq.get("data", ""))
            if data == "run|nba":
                self.telegram.answer_callback_query(query_id, "NBA 경기 결과를 가져오는 중...")
                self.nba.send_report(chat_id)
                return "nba"
            if data == "run|weather":
                self.telegram.answer_callback_query(query_id, "오늘 날씨를 조회하는 중...")
                self.weather.send_report(chat_id)
                return "weather"
            if data == "run|news":
                self.telegram.answer_callback_query(query_id, "오늘의 공대생 뉴스를 고르는 중...")
                self.eng_news.send_report(chat_id)
                return "news"
            if data == "run|morning":
                self.telegram.answer_callback_query(query_id, "3개 브리핑을 모두 생성하는 중...")
                self.send_morning_bundle(chat_id)
                return "morning"
            return "unknown_callback"

        message = update.get("message") or update.get("edited_message")
        if not message:
            return "ignored"

        chat_id = message.get("chat", {}).get("id")
        text = (message.get("text") or "").strip()
        if not chat_id or not text:
            return "empty"

        if not text.startswith("/"):
            return "non_command"

        command_token, _, args_text = text.partition(" ")
        command = command_token.split("@", 1)[0].lower()

        try:
            if command in {"/start", "/help"}:
                self.telegram.send_message(chat_id, HELP_TEXT, reply_markup=QUICK_MENU_MARKUP)
                return "help"
            if command == "/nba":
                self.nba.handle_command(chat_id, args_text)
                return "nba"
            if command == "/weather":
                self.weather.handle_command(chat_id, args_text)
                return "weather"
            if command == "/news":
                self.eng_news.handle_command(chat_id)
                return "news"
            if command == "/morning":
                city = args_text.strip() or None
                self.send_morning_bundle(chat_id, city=city)
                return "morning"

            self.telegram.send_message(
                chat_id,
                f"알 수 없는 명령어입니다: <code>{esc(command)}</code>\n/help 로 사용법을 확인하세요.",
            )
            return "unknown_command"
        except Exception as exc:
            self.telegram.send_message(chat_id, f"⚠️ 요청 처리 중 오류가 발생했습니다:\n<code>{esc(exc)}</code>")
            return "error"

    def run_polling(self, *, poll_timeout: int = 20, once: bool = False) -> None:
        """Start long-polling Telegram updates."""
        offset: int | None = None
        me = self.telegram.get_me()
        print(f"Bot connected as @{me.get('username', 'unknown')} (LLM provider: {self.llm.provider})")
        while True:
            updates = self.telegram.get_updates(offset=offset, timeout=poll_timeout)
            for item in updates:
                offset = int(item["update_id"]) + 1
                self.handle_update(item)
            if once:
                break
            time.sleep(0.5)
