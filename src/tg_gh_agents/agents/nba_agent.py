"""Agent 1: Daily NBA Game Results Reporter."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from tg_gh_agents.agents.common import esc
from tg_gh_agents.clients.http_utils import request_json
from tg_gh_agents.clients.llm_client import LLMClient
from tg_gh_agents.clients.telegram_client import TelegramClient
from tg_gh_agents.config import AgentConfig

ESPN_NBA_SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"

NBA_SYSTEM_PROMPT = """You are an enthusiastic NBA basketball analyst writing a daily morning briefing in Korean.
Given today's NBA game scores and top performers, write a concise 3-5 line Korean summary highlighting:
- 가장 치열했거나 주목할 만한 경기
- 눈에 띄는 선수 활약(득점/트리플더블 등)
Keep it crisp, accurate to the provided stats, and easy to read on Telegram."""


@dataclass
class NBAGameSummary:
    """Normalized NBA game scoreboard entry."""

    game_id: str
    away_team: str
    away_abbr: str
    away_score: str
    home_team: str
    home_abbr: str
    home_score: str
    state: str  # "pre", "in", "post"
    status_detail: str
    top_performer: str


class NBAResultsAgent:
    """Fetches NBA scoreboard results and sends an AI recap to Telegram."""

    def __init__(
        self,
        config: AgentConfig,
        telegram: TelegramClient,
        llm: LLMClient,
        *,
        requester: Callable[..., Any] = request_json,
    ) -> None:
        self._config = config
        self._telegram = telegram
        self._llm = llm
        self._request = requester

    def _local_today(self) -> datetime:
        tz = timezone(timedelta(hours=self._config.timezone_offset_hours))
        return datetime.now(tz)

    def fetch_scoreboard(self, date_yyyymmdd: str | None = None) -> tuple[str, list[NBAGameSummary]]:
        """Fetch NBA games from ESPN public scoreboard API."""
        params = {"dates": date_yyyymmdd} if date_yyyymmdd else None
        data = self._request("GET", ESPN_NBA_SCOREBOARD_URL, params=params)
        games = self._parse_games(data)

        # If no explicit date was requested and no completed games exist yet today,
        # also fall back to yesterday's US/local slate so morning users still see finals.
        if not date_yyyymmdd and not any(g.state == "post" for g in games):
            yesterday = (self._local_today() - timedelta(days=1)).strftime("%Y%m%d")
            y_data = self._request("GET", ESPN_NBA_SCOREBOARD_URL, params={"dates": yesterday})
            y_games = self._parse_games(y_data)
            if y_games:
                return yesterday, y_games

        label_date = date_yyyymmdd or self._local_today().strftime("%Y-%m-%d")
        return label_date, games

    @staticmethod
    def _parse_games(payload: dict[str, Any]) -> list[NBAGameSummary]:
        results: list[NBAGameSummary] = []
        for event in payload.get("events", []):
            competitions = event.get("competitions", [])
            if not competitions:
                continue
            comp = competitions[0]
            competitors = comp.get("competitors", [])
            home = next((c for c in competitors if c.get("homeAway") == "home"), None)
            away = next((c for c in competitors if c.get("homeAway") == "away"), None)
            if not home or not away:
                continue

            status = comp.get("status", {}).get("type", {})
            state = str(status.get("state", "pre"))
            detail = str(status.get("shortDetail", status.get("description", "")))

            top_perf = NBAResultsAgent._extract_top_performer(competitors)
            results.append(
                NBAGameSummary(
                    game_id=str(event.get("id", "")),
                    away_team=away.get("team", {}).get("displayName", "Away"),
                    away_abbr=away.get("team", {}).get("abbreviation", "AWY"),
                    away_score=str(away.get("score", "0")),
                    home_team=home.get("team", {}).get("displayName", "Home"),
                    home_abbr=home.get("team", {}).get("abbreviation", "HME"),
                    home_score=str(home.get("score", "0")),
                    state=state,
                    status_detail=detail,
                    top_performer=top_perf,
                )
            )
        return results

    @staticmethod
    def _extract_top_performer(competitors: list[dict[str, Any]]) -> str:
        best_line = ""
        best_pts = -1.0
        for comp in competitors:
            for leader_group in comp.get("leaders", []):
                if leader_group.get("name") == "points":
                    top = (leader_group.get("leaders") or [{}])[0]
                    athlete = top.get("athlete", {}).get("shortName", "")
                    val = float(top.get("value", 0) or 0)
                    disp = top.get("displayValue", "")
                    if athlete and val > best_pts:
                        best_pts = val
                        team_abbr = comp.get("team", {}).get("abbreviation", "")
                        best_line = f"{athlete} ({team_abbr}) {disp}"
        return best_line

    def build_report(self, date_yyyymmdd: str | None = None) -> str:
        """Build the Telegram HTML NBA briefing message."""
        label_date, games = self.fetch_scoreboard(date_yyyymmdd)
        if not games:
            return f"🏀 <b>NBA 데일리 경기 결과 ({esc(label_date)})</b>\n\n예정되거나 종료된 경기가 없습니다."

        lines = [f"🏀 <b>NBA 데일리 경기 결과 ({esc(label_date)})</b>\n"]
        plain_rows: list[str] = []
        for g in games:
            if g.state == "pre":
                row = f"• {g.away_abbr} vs {g.home_abbr} ({g.status_detail})"
                lines.append(f"🕒 <b>{esc(g.away_abbr)}</b> vs <b>{esc(g.home_abbr)}</b> — {esc(g.status_detail)}")
            else:
                a_score = int(g.away_score) if g.away_score.isdigit() else 0
                h_score = int(g.home_score) if g.home_score.isdigit() else 0
                away_txt = f"<b>{esc(g.away_abbr)} {esc(g.away_score)}</b>" if a_score > h_score else f"{esc(g.away_abbr)} {esc(g.away_score)}"
                home_txt = f"<b>{esc(g.home_abbr)} {esc(g.home_score)}</b>" if h_score > a_score else f"{esc(g.home_abbr)} {esc(g.home_score)}"
                badge = "✅" if g.state == "post" else "🔴 LIVE"
                perf = f" | ⭐ {esc(g.top_performer)}" if g.top_performer else ""
                lines.append(f"{badge} {away_txt} : {home_txt} <i>({esc(g.status_detail)})</i>{perf}")
                row = f"- {g.away_abbr} {g.away_score} : {g.home_score} {g.home_abbr} ({g.status_detail}) {g.top_performer}"
            plain_rows.append(row)

        ai_note = self._summarize_games(label_date, games, plain_rows)
        lines.append(f"\n🤖 <b>AI 한줄 브리핑</b>\n{esc(ai_note)}")
        return "\n".join(lines)

    def _summarize_games(self, label_date: str, games: list[NBAGameSummary], plain_rows: list[str]) -> str:
        if self._llm.provider == "heuristic" and not (self._config.gemini_api_key or self._config.openai_api_key):
            return self._heuristic_summary(games)
        prompt = f"Date: {label_date}\nGames:\n" + "\n".join(plain_rows)
        try:
            return self._llm.generate_text(NBA_SYSTEM_PROMPT, prompt)
        except Exception:
            return self._heuristic_summary(games)

    @staticmethod
    def _heuristic_summary(games: list[NBAGameSummary]) -> str:
        finished = [g for g in games if g.state == "post"]
        if not finished:
            return f"현재 예정/진행 중인 경기 {len(games)}건이 있습니다."
        closest = min(
            finished,
            key=lambda g: abs(int(g.away_score or 0) - int(g.home_score or 0)),
        )
        diff = abs(int(closest.away_score or 0) - int(closest.home_score or 0))
        top_players = [g.top_performer for g in finished if g.top_performer][:2]
        top_txt = f" 주요 활약: {', '.join(top_players)}." if top_players else ""
        return (
            f"종료된 {len(finished)}경기 중 {closest.away_abbr} vs {closest.home_abbr}전이 "
            f"{diff}점 차 접전이었습니다.{top_txt}"
        )

    def send_report(self, chat_id: str | int, *, date_yyyymmdd: str | None = None) -> str:
        """Fetch NBA results and send them to Telegram."""
        report = self.build_report(date_yyyymmdd)
        self._telegram.send_message(chat_id, report)
        return report

    def handle_command(self, chat_id: str | int, args_text: str) -> str:
        """Handle '/nba [YYYYMMDD]' from Telegram."""
        token = args_text.strip().split()[0] if args_text.strip() else ""
        date_arg = token.replace("-", "") if token else None
        if date_arg and (len(date_arg) != 8 or not date_arg.isdigit()):
            self._telegram.send_message(chat_id, "사용법: <code>/nba</code> 또는 <code>/nba 20261215</code>")
            return "invalid_date"
        return self.send_report(chat_id, date_yyyymmdd=date_arg)
