"""CLI entrypoint for running the Telegram bot or scheduled GitHub Actions tasks."""

from __future__ import annotations

import argparse
import sys

from tg_gh_agents.bot_runner import AgentBotRouter
from tg_gh_agents.clients.github_client import GitHubClient
from tg_gh_agents.clients.llm_client import LLMClient
from tg_gh_agents.clients.telegram_client import TelegramClient
from tg_gh_agents.config import AgentConfig


def build_router(config: AgentConfig) -> AgentBotRouter:
    """Instantiate API clients and the unified 3-agent router."""
    github = GitHubClient(config.github_token)
    telegram = TelegramClient(config.telegram_bot_token)
    llm = LLMClient(config)
    return AgentBotRouter(config, github, telegram, llm)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Daily NBA, Weather & Engineering News AI Agents CLI")
    parser.add_argument("--env", default=".env", help="Path to .env file")
    sub = parser.add_subparsers(dest="mode", required=True)

    bot_cmd = sub.add_parser("bot", help="Run interactive Telegram bot for all 3 agents")
    bot_cmd.add_argument("--once", action="store_true", help="Poll once and exit")

    nba_cmd = sub.add_parser("nba", help="Agent 1: Send daily NBA game results")
    nba_cmd.add_argument("--date", default="", help="Optional date in YYYYMMDD format")
    nba_cmd.add_argument("--dry-run", action="store_true", help="Print report without sending to Telegram")

    weather_cmd = sub.add_parser("weather", help="Agent 2: Send daily weather & outfit report")
    weather_cmd.add_argument("--city", default="", help="City name (defaults to WEATHER_CITY / Seoul)")
    weather_cmd.add_argument("--dry-run", action="store_true", help="Print report without sending to Telegram")

    news_cmd = sub.add_parser("news", help="Agent 3: Send 1 important engineering news item")
    news_cmd.add_argument("--dry-run", action="store_true", help="Print report without sending to Telegram")

    morning_cmd = sub.add_parser("morning", help="Run all 3 daily agents together")
    morning_cmd.add_argument("--city", default="", help="City name for weather")
    morning_cmd.add_argument("--archive", action="store_true", help="Also archive summary as a GitHub Issue")
    morning_cmd.add_argument("--dry-run", action="store_true", help="Print all 3 reports without sending")

    args = parser.parse_args(argv)
    config = AgentConfig.from_env(args.env)
    router = build_router(config)

    if args.mode == "bot":
        config.require_telegram()
        router.run_polling(once=args.once)
        return 0

    if args.mode == "nba":
        date_arg = args.date.strip().replace("-", "") or None
        if args.dry_run:
            print(router.nba.build_report(date_arg))
            return 0
        config.require_telegram()
        if not config.telegram_chat_id:
            raise ValueError("TELEGRAM_CHAT_ID is required.")
        router.nba.send_report(config.telegram_chat_id, date_yyyymmdd=date_arg)
        return 0

    if args.mode == "weather":
        city = args.city.strip() or None
        if args.dry_run:
            print(router.weather.build_report(city))
            return 0
        config.require_telegram()
        if not config.telegram_chat_id:
            raise ValueError("TELEGRAM_CHAT_ID is required.")
        router.weather.send_report(config.telegram_chat_id, city=city)
        return 0

    if args.mode == "news":
        if args.dry_run:
            print(router.eng_news.build_report(mark_seen=False))
            return 0
        config.require_telegram()
        if not config.telegram_chat_id:
            raise ValueError("TELEGRAM_CHAT_ID is required.")
        router.eng_news.send_report(config.telegram_chat_id)
        return 0

    if args.mode == "morning":
        city = args.city.strip() or None
        if args.dry_run:
            print(router.nba.build_report())
            print("\n" + "=" * 40 + "\n")
            print(router.weather.build_report(city))
            print("\n" + "=" * 40 + "\n")
            print(router.eng_news.build_report(mark_seen=False))
            return 0
        config.require_telegram()
        if not config.telegram_chat_id:
            raise ValueError("TELEGRAM_CHAT_ID is required.")
        router.send_morning_bundle(config.telegram_chat_id, city=city, archive_to_github=args.archive)
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
