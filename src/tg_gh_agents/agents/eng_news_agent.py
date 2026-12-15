"""Agent 3: Daily Top-1 Engineering Student News Curator."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from tg_gh_agents.agents.common import JsonStateStore, esc
from tg_gh_agents.clients.http_utils import request_json
from tg_gh_agents.clients.llm_client import LLMClient
from tg_gh_agents.clients.telegram_client import TelegramClient
from tg_gh_agents.config import AgentConfig

HN_TOP_STORIES_URL = "https://hacker-news.firebaseio.com/v0/topstories.json"
HN_ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{item_id}.json"

ENGINEERING_KEYWORDS = {
    "ai": 3,
    "llm": 3,
    "model": 2,
    "gpu": 3,
    "cuda": 3,
    "chip": 3,
    "semiconductor": 3,
    "rust": 2,
    "python": 2,
    "c++": 2,
    "linux": 3,
    "kernel": 3,
    "compiler": 3,
    "database": 2,
    "postgres": 2,
    "distributed": 3,
    "algorithm": 3,
    "security": 2,
    "open source": 2,
    "open-source": 2,
    "github": 2,
    "robotics": 3,
    "quantum": 2,
    "network": 2,
    "memory": 2,
    "benchmark": 2,
}

NEWS_SYSTEM_PROMPT = """You are a senior engineering mentor curating ONE daily must-read tech/engineering news item for a Korean university engineering student (공대생).
From the candidate stories, select the SINGLE most valuable story for an engineering student (AI, systems, hardware, software engineering, CS fundamentals, or major tech shift).
Return a JSON object with keys:
- "selected_id": integer ID of the chosen story from the candidates
- "headline_ko": natural Korean translation/headline (max 70 chars)
- "summary_ko": 2-3 sentence Korean explanation of what happened
- "why_important_ko": 2 sentences explaining why this matters specifically to an engineering student (진로/기술 트렌드/기초 CS 관점)
- "study_tip_ko": 1 concrete actionable tip (키워드, 토이 프로젝트 아이디어, 또는 논문/문서 읽기 제안)
"""


@dataclass
class NewsCandidate:
    """Normalized Hacker News story candidate."""

    story_id: int
    title: str
    url: str
    score: int
    comments: int
    relevance_score: float


@dataclass
class SelectedEngineeringNews:
    """The single selected daily engineering news item."""

    story_id: int
    original_title: str
    headline_ko: str
    url: str
    hn_url: str
    score: int
    comments: int
    summary_ko: str
    why_important_ko: str
    study_tip_ko: str


class EngineeringNewsAgent:
    """Picks 1 high-impact daily engineering news item and explains why it matters."""

    def __init__(
        self,
        config: AgentConfig,
        telegram: TelegramClient,
        llm: LLMClient,
        *,
        requester: Callable[..., Any] = request_json,
        state_path: str = ".state/eng_news.json",
    ) -> None:
        self._config = config
        self._telegram = telegram
        self._llm = llm
        self._request = requester
        self._state = JsonStateStore(state_path)

    def fetch_candidates(self, *, limit: int = 18) -> list[NewsCandidate]:
        """Fetch top stories from Hacker News and score engineering relevance."""
        ids = self._request("GET", HN_TOP_STORIES_URL) or []
        state = self._state.load()
        seen_ids = set(state.get("sent_story_ids", []))

        candidates: list[NewsCandidate] = []
        fallback_seen: list[NewsCandidate] = []
        for story_id in ids[: limit + 15]:
            if len(candidates) >= limit:
                break
            item = self._request("GET", HN_ITEM_URL.format(item_id=story_id))
            if not item or item.get("type") != "story" or not item.get("title"):
                continue
            title = str(item["title"])
            url = str(item.get("url") or f"https://news.ycombinator.com/item?id={story_id}")
            score = int(item.get("score", 0) or 0)
            comments = int(item.get("descendants", 0) or 0)
            lowered = title.lower()
            kw_bonus = sum(weight for kw, weight in ENGINEERING_KEYWORDS.items() if kw in lowered)
            rel = (kw_bonus * 35) + min(score, 600) * 0.4 + min(comments, 300) * 0.3
            cand = NewsCandidate(
                story_id=int(story_id),
                title=title,
                url=url,
                score=score,
                comments=comments,
                relevance_score=rel,
            )
            if int(story_id) in seen_ids:
                fallback_seen.append(cand)
            else:
                candidates.append(cand)

        pool = candidates if candidates else fallback_seen
        pool.sort(key=lambda c: c.relevance_score, reverse=True)
        return pool

    def pick_one_news(self, *, mark_seen: bool = True) -> SelectedEngineeringNews:
        """Select and summarize the single most important news story for engineering students."""
        candidates = self.fetch_candidates(limit=15)
        if not candidates:
            raise RuntimeError("뉴스 후보를 가져오지 못했습니다.")

        top_pool = candidates[:10]
        if self._llm.provider == "heuristic" and not (self._config.gemini_api_key or self._config.openai_api_key):
            selected = self._heuristic_pick(top_pool[0])
        else:
            lines = [
                f"- id={c.story_id} | score={c.score} | comments={c.comments} | title={c.title} | url={c.url}"
                for c in top_pool
            ]
            try:
                data = self._llm.generate_json(NEWS_SYSTEM_PROMPT, "Candidate stories:\n" + "\n".join(lines))
                chosen_id = int(data.get("selected_id", top_pool[0].story_id))
                chosen = next((c for c in top_pool if c.story_id == chosen_id), top_pool[0])
                selected = SelectedEngineeringNews(
                    story_id=chosen.story_id,
                    original_title=chosen.title,
                    headline_ko=str(data.get("headline_ko", chosen.title)).strip(),
                    url=chosen.url,
                    hn_url=f"https://news.ycombinator.com/item?id={chosen.story_id}",
                    score=chosen.score,
                    comments=chosen.comments,
                    summary_ko=str(data.get("summary_ko", "")).strip() or chosen.title,
                    why_important_ko=str(data.get("why_important_ko", "")).strip()
                    or "최신 공학/소프트웨어 생태계 변화를 파악하는 데 도움이 되는 이슈입니다.",
                    study_tip_ko=str(data.get("study_tip_ko", "")).strip()
                    or "원문 아키텍처와 핵심 기술 키워드를 정리해 보세요.",
                )
            except Exception:
                selected = self._heuristic_pick(top_pool[0])

        if mark_seen:
            state = self._state.load()
            sent = list(state.get("sent_story_ids", []))
            if selected.story_id not in sent:
                sent.append(selected.story_id)
            state["sent_story_ids"] = sent[-100:]
            self._state.save(state)
        return selected

    @staticmethod
    def _heuristic_pick(chosen: NewsCandidate) -> SelectedEngineeringNews:
        return SelectedEngineeringNews(
            story_id=chosen.story_id,
            original_title=chosen.title,
            headline_ko=chosen.title,
            url=chosen.url,
            hn_url=f"https://news.ycombinator.com/item?id={chosen.story_id}",
            score=chosen.score,
            comments=chosen.comments,
            summary_ko=f"Hacker News에서 높은 관심(추천 {chosen.score}, 댓글 {chosen.comments})을 받은 기술/공학 소식입니다.",
            why_important_ko="현업 엔지니어들이 주목하는 최신 기술 이슈로, 전공 수업 외 실무 트렌드 감각을 키우는 데 유익합니다.",
            study_tip_ko="원문 링크의 핵심 용어를 정리하고, 관련 오픈소스나 논문 레퍼런스를 함께 살펴보세요.",
        )

    def build_report(self, *, mark_seen: bool = True) -> str:
        """Build Telegram HTML message for today's single engineering news pick."""
        item = self.pick_one_news(mark_seen=mark_seen)
        return (
            f"🧠 <b>오늘의 공대생 필수 뉴스 (1선)</b>\n\n"
            f"📰 <b>{esc(item.headline_ko)}</b>\n"
            f"<i>원제: {esc(item.original_title)}</i>\n"
            f"🔥 HN 추천 {item.score} · 댓글 {item.comments}\n\n"
            f"<b>1) 핵심 요약</b>\n{esc(item.summary_ko)}\n\n"
            f"<b>2) 공대생에게 왜 중요할까?</b>\n{esc(item.why_important_ko)}\n\n"
            f"<b>3) 오늘의 적용/공부 팁</b>\n{esc(item.study_tip_ko)}\n\n"
            f"🔗 <a href=\"{esc(item.url)}\">원문 보기</a> | <a href=\"{esc(item.hn_url)}\">개발자 토론 보기</a>"
        )

    def send_report(self, chat_id: str | int, *, mark_seen: bool = True) -> str:
        """Pick 1 engineering news story and send to Telegram."""
        report = self.build_report(mark_seen=mark_seen)
        self._telegram.send_message(chat_id, report)
        return report

    def handle_command(self, chat_id: str | int) -> str:
        """Handle '/news' from Telegram."""
        return self.send_report(chat_id)
