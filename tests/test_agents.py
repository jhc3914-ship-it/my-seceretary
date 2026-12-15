"""Unit tests for the 3 daily agents: NBA, Weather, and Engineering News."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from tg_gh_agents.bot_runner import AgentBotRouter  # noqa: E402
from tg_gh_agents.clients.github_client import GitHubClient  # noqa: E402
from tg_gh_agents.clients.llm_client import LLMClient  # noqa: E402
from tg_gh_agents.clients.telegram_client import TelegramClient, split_message  # noqa: E402
from tg_gh_agents.config import AgentConfig  # noqa: E402


class FakeTransport:
    """In-memory fake HTTP transport serving ESPN, Open-Meteo, HN, Gemini, GitHub, and Telegram."""

    def __init__(self) -> None:
        self.sent_telegram: list[dict[str, Any]] = []
        self.answered_callbacks: list[dict[str, Any]] = []
        self.created_issues: list[dict[str, Any]] = []
        self.nba_calls = 0

    def __call__(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        payload: Any = None,
        timeout: float = 30.0,
    ) -> Any:
        if "api.telegram.org" in url:
            if url.endswith("/sendMessage"):
                self.sent_telegram.append(payload)
                return {"ok": True, "result": {"message_id": len(self.sent_telegram)}}
            if url.endswith("/answerCallbackQuery"):
                self.answered_callbacks.append(payload)
                return {"ok": True, "result": True}

        if "espn.com" in url:
            self.nba_calls += 1
            return {
                "events": [
                    {
                        "id": "401",
                        "competitions": [
                            {
                                "status": {"type": {"state": "post", "shortDetail": "Final"}},
                                "competitors": [
                                    {
                                        "homeAway": "away",
                                        "score": "114",
                                        "team": {"displayName": "Boston Celtics", "abbreviation": "BOS"},
                                        "leaders": [
                                            {
                                                "name": "points",
                                                "leaders": [
                                                    {
                                                        "value": 34.0,
                                                        "displayValue": "34 PTS",
                                                        "athlete": {"shortName": "J. Tatum"},
                                                    }
                                                ],
                                            }
                                        ],
                                    },
                                    {
                                        "homeAway": "home",
                                        "score": "110",
                                        "team": {"displayName": "Los Angeles Lakers", "abbreviation": "LAL"},
                                        "leaders": [
                                            {
                                                "name": "points",
                                                "leaders": [
                                                    {
                                                        "value": 29.0,
                                                        "displayValue": "29 PTS",
                                                        "athlete": {"shortName": "L. James"},
                                                    }
                                                ],
                                            }
                                        ],
                                    },
                                ],
                            }
                        ],
                    }
                ]
            }

        if "geocoding-api.open-meteo.com" in url:
            city = (params or {}).get("name", "Seoul")
            return {"results": [{"name": city, "country_code": "KR", "latitude": 37.5665, "longitude": 126.978}]}

        if "api.open-meteo.com" in url:
            return {
                "current": {"temperature_2m": 3.5, "apparent_temperature": 0.2, "weather_code": 2},
                "daily": {
                    "time": ["2026-12-15"],
                    "weather_code": [2],
                    "temperature_2m_min": [-2.0],
                    "temperature_2m_max": [6.5],
                    "precipitation_probability_max": [15],
                    "precipitation_sum": [0.0],
                    "wind_speed_10m_max": [14.2],
                },
            }

        if "hacker-news.firebaseio.com" in url:
            if url.endswith("/topstories.json"):
                return [101, 102, 103]
            if url.endswith("/101.json"):
                return {
                    "id": 101,
                    "type": "story",
                    "title": "Celebrity coffee shop review",
                    "url": "https://example.com/coffee",
                    "score": 80,
                    "descendants": 10,
                }
            if url.endswith("/102.json"):
                return {
                    "id": 102,
                    "type": "story",
                    "title": "Open-source RISC-V AI accelerator compiler benchmark",
                    "url": "https://example.com/riscv-ai",
                    "score": 420,
                    "descendants": 95,
                }
            if url.endswith("/103.json"):
                return {
                    "id": 103,
                    "type": "story",
                    "title": "Linux kernel memory allocator improvements",
                    "url": "https://example.com/linux-mm",
                    "score": 310,
                    "descendants": 64,
                }

        if "generativelanguage.googleapis.com" in url:
            prompt_text = payload["contents"][0]["parts"][0]["text"]
            if "Candidate stories:" in prompt_text:
                content = json.dumps(
                    {
                        "selected_id": 102,
                        "headline_ko": "오픈소스 RISC-V AI 가속기 컴파일러 벤치마크 공개",
                        "summary_ko": "새로운 오픈소스 RISC-V AI 컴파일러가 공개되었습니다.",
                        "why_important_ko": "컴퓨터 구조와 AI 컴파일러 최적화 흐름을 함께 이해할 수 있습니다.",
                        "study_tip_ko": "LLVM/MLIR 기반 컴파일러 파이프라인 구조를 살펴보세요.",
                    },
                    ensure_ascii=False,
                )
            elif "Games:" in prompt_text:
                content = "보스턴이 제이슨 테이텀의 34득점에 힘입어 레이커스를 4점 차로 꺾었습니다."
            else:
                content = "영하권 출근길이므로 두꺼운 패딩과 목도리를 챙기세요."
            return {"candidates": [{"content": {"parts": [{"text": content}]}}]}

        if "api.github.com" in url and url.endswith("/issues") and method == "POST":
            self.created_issues.append(payload)
            return {"number": 1, "html_url": "https://github.com/acme/daily-logs/issues/1"}

        raise AssertionError(f"Unexpected HTTP call: {method} {url}")


class DailyAgentsTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.transport = FakeTransport()
        self.config = AgentConfig(
            telegram_bot_token="123:fake",
            telegram_chat_id="555",
            github_token="ghp_fake",
            github_archive_repo="acme/daily-logs",
            weather_city="Seoul",
            timezone_offset_hours=9,
            llm_provider="gemini",
            gemini_api_key="gem_fake",
            gemini_model="gemini-2.5-flash",
            openai_api_key="",
            openai_base_url="https://api.openai.com/v1",
            openai_model="gpt-4o-mini",
        )
        self.github = GitHubClient(self.config.github_token, requester=self.transport)
        self.telegram = TelegramClient(self.config.telegram_bot_token, requester=self.transport)
        self.llm = LLMClient(self.config, requester=self.transport)
        self.router = AgentBotRouter(
            self.config,
            self.github,
            self.telegram,
            self.llm,
            requester=self.transport,
            state_dir=self.tmpdir.name,
        )

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_nba_command_and_ai_summary(self) -> None:
        status = self.router.handle_update(
            {"update_id": 1, "message": {"chat": {"id": 555}, "text": "/nba"}}
        )
        self.assertEqual(status, "nba")
        text = self.transport.sent_telegram[-1]["text"]
        self.assertIn("BOS 114", text)
        self.assertIn("J. Tatum (BOS) 34 PTS", text)
        self.assertIn("제이슨 테이텀", text)

    def test_weather_command_with_korean_city(self) -> None:
        status = self.router.handle_update(
            {"update_id": 2, "message": {"chat": {"id": 555}, "text": "/weather 서울"}}
        )
        self.assertEqual(status, "weather")
        text = self.transport.sent_telegram[-1]["text"]
        self.assertIn("오늘의 날씨", text)
        self.assertIn("Seoul (KR)", text)
        self.assertIn("-2.0°C / 6.5°C", text)

    def test_engineering_news_picks_one_and_avoids_repeat(self) -> None:
        status = self.router.handle_update(
            {"update_id": 3, "message": {"chat": {"id": 555}, "text": "/news"}}
        )
        self.assertEqual(status, "news")
        text = self.transport.sent_telegram[-1]["text"]
        self.assertIn("오늘의 공대생 필수 뉴스 (1선)", text)
        self.assertIn("RISC-V", text)

        # Next fetch should deprioritize already-sent story 102 in candidate ranking
        candidates = self.router.eng_news.fetch_candidates(limit=10)
        self.assertEqual(candidates[0].story_id, 103)

    def test_morning_bundle_and_github_archive(self) -> None:
        reports = self.router.send_morning_bundle(555, city="부산", archive_to_github=True)
        self.assertEqual(len(reports), 3)
        self.assertEqual(len(self.transport.sent_telegram), 3)
        self.assertEqual(len(self.transport.created_issues), 1)
        self.assertIn("[Daily Briefing]", self.transport.created_issues[0]["title"])

    def test_help_and_quick_menu_callbacks(self) -> None:
        help_status = self.router.handle_update(
            {"update_id": 4, "message": {"chat": {"id": 555}, "text": "/start"}}
        )
        self.assertEqual(help_status, "help")
        self.assertIn("inline_keyboard", self.transport.sent_telegram[-1]["reply_markup"])

        cb_status = self.router.handle_update(
            {
                "update_id": 5,
                "callback_query": {"id": "cb1", "data": "run|morning", "message": {"chat": {"id": 555}}},
            }
        )
        self.assertEqual(cb_status, "morning")
        self.assertEqual(len(self.transport.sent_telegram), 4)  # 1 help + 3 morning reports

    def test_offline_heuristic_mode(self) -> None:
        offline_cfg = AgentConfig(
            telegram_bot_token="",
            telegram_chat_id="",
            github_token="",
            github_archive_repo="",
            weather_city="Seoul",
            timezone_offset_hours=9,
            llm_provider="heuristic",
            gemini_api_key="",
            gemini_model="gemini-2.5-flash",
            openai_api_key="",
            openai_base_url="https://api.openai.com/v1",
            openai_model="gpt-4o-mini",
        )
        offline_router = AgentBotRouter(
            offline_cfg,
            self.github,
            self.telegram,
            LLMClient(offline_cfg),
            requester=self.transport,
            state_dir=self.tmpdir.name,
        )
        self.assertIn("4점 차 접전", offline_router.nba.build_report())
        self.assertIn("코트", offline_router.weather.build_report())
        self.assertIn("RISC-V", offline_router.eng_news.build_report(mark_seen=False))

    def test_telegram_message_splitting(self) -> None:
        long_text = "\n".join(["line " + ("x" * 90) for _ in range(60)])
        chunks = split_message(long_text, max_len=1000)
        self.assertGreater(len(chunks), 4)
        self.assertTrue(all(len(c) <= 1000 for c in chunks))


if __name__ == "__main__":
    unittest.main()
