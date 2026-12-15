"""Agent 2: Daily Weather Reporter & Outfit Advisor."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from tg_gh_agents.agents.common import esc
from tg_gh_agents.clients.http_utils import request_json
from tg_gh_agents.clients.llm_client import LLMClient
from tg_gh_agents.clients.telegram_client import TelegramClient
from tg_gh_agents.config import AgentConfig

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

CITY_ALIASES = {
    "서울": "Seoul",
    "부산": "Busan",
    "인천": "Incheon",
    "대구": "Daegu",
    "대전": "Daejeon",
    "광주": "Gwangju",
    "울산": "Ulsan",
    "수원": "Suwon",
    "성남": "Seongnam",
    "제주": "Jeju",
    "뉴욕": "New York",
    "도쿄": "Tokyo",
    "런던": "London",
}

WMO_CODES: dict[int, tuple[str, str]] = {
    0: ("☀️", "맑음"),
    1: ("🌤️", "대체로 맑음"),
    2: ("⛅", "구름 조금"),
    3: ("☁️", "흐림"),
    45: ("🌫️", "안개"),
    48: ("🌫️", "서리 안개"),
    51: ("🌦️", "약한 이슬비"),
    53: ("🌦️", "이슬비"),
    55: ("🌧️", "강한 이슬비"),
    61: ("🌧️", "약한 비"),
    63: ("🌧️", "비"),
    65: ("⛈️", "강한 비"),
    71: ("🌨️", "약한 눈"),
    73: ("🌨️", "눈"),
    75: ("❄️", "강한 눈"),
    80: ("🌦️", "소나기"),
    81: ("🌧️", "강한 소나기"),
    95: ("⛈️", "뇌우"),
}

WEATHER_SYSTEM_PROMPT = """You are a friendly Korean daily weather & outfit advisor.
Given today's temperature, precipitation probability, wind, and weather condition, write 2-3 concise Korean sentences:
- 오늘 체감 날씨 요약
- 추천 옷차림 및 우산/방한 지참 여부
Keep it practical and friendly for Telegram."""


@dataclass
class WeatherSnapshot:
    """Normalized weather forecast for a city."""

    city_label: str
    date_str: str
    current_temp: float
    feels_like: float
    min_temp: float
    max_temp: float
    precip_prob_max: int
    precip_sum_mm: float
    wind_max_kmh: float
    weather_code: int

    @property
    def condition(self) -> tuple[str, str]:
        return WMO_CODES.get(self.weather_code, ("🌡️", f"기상 코드 {self.weather_code}"))


class WeatherAgent:
    """Fetches daily weather via Open-Meteo and sends outfit advice to Telegram."""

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

    def geocode(self, city: str) -> tuple[str, float, float]:
        """Resolve a city name to display name, latitude, and longitude."""
        query = CITY_ALIASES.get(city.strip(), city.strip())
        data = self._request("GET", GEOCODE_URL, params={"name": query, "count": 1, "language": "ko"})
        results = data.get("results") or []
        if not results and query != city.strip():
            data = self._request("GET", GEOCODE_URL, params={"name": city.strip(), "count": 1})
            results = data.get("results") or []
        if not results:
            raise ValueError(f"도시 '{city}'의 좌표를 찾을 수 없습니다.")
        top = results[0]
        name = top.get("name", query)
        country = top.get("country_code", "")
        label = f"{name} ({country})" if country else name
        return label, float(top["latitude"]), float(top["longitude"])

    def fetch_weather(self, city: str | None = None) -> WeatherSnapshot:
        """Fetch current + today's daily forecast from Open-Meteo."""
        target = (city or self._config.weather_city or "Seoul").strip()
        label, lat, lon = self.geocode(target)
        data = self._request(
            "GET",
            FORECAST_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,apparent_temperature,weather_code",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,wind_speed_10m_max",
                "timezone": "auto",
                "forecast_days": 1,
            },
        )
        current = data.get("current", {})
        daily = data.get("daily", {})
        return WeatherSnapshot(
            city_label=label,
            date_str=str((daily.get("time") or [""])[0]),
            current_temp=float(current.get("temperature_2m", 0.0)),
            feels_like=float(current.get("apparent_temperature", 0.0)),
            min_temp=float((daily.get("temperature_2m_min") or [0.0])[0]),
            max_temp=float((daily.get("temperature_2m_max") or [0.0])[0]),
            precip_prob_max=int((daily.get("precipitation_probability_max") or [0])[0] or 0),
            precip_sum_mm=float((daily.get("precipitation_sum") or [0.0])[0] or 0.0),
            wind_max_kmh=float((daily.get("wind_speed_10m_max") or [0.0])[0] or 0.0),
            weather_code=int(current.get("weather_code", (daily.get("weather_code") or [0])[0])),
        )

    def build_report(self, city: str | None = None) -> str:
        """Format weather snapshot and AI outfit tip for Telegram HTML."""
        snap = self.fetch_weather(city)
        emoji, desc = snap.condition
        advice = self._generate_advice(snap, desc)
        return (
            f"{emoji} <b>오늘의 날씨 — {esc(snap.city_label)}</b> ({esc(snap.date_str)})\n\n"
            f"• <b>상태:</b> {esc(desc)}\n"
            f"• <b>현재 / 체감:</b> {snap.current_temp:.1f}°C / {snap.feels_like:.1f}°C\n"
            f"• <b>최저 / 최고:</b> {snap.min_temp:.1f}°C / {snap.max_temp:.1f}°C\n"
            f"• <b>강수 확률 / 강수량:</b> {snap.precip_prob_max}% ({snap.precip_sum_mm:.1f}mm)\n"
            f"• <b>최대 풍속:</b> {snap.wind_max_kmh:.1f} km/h\n\n"
            f"🧥 <b>AI 옷차림 & 외출 팁</b>\n{esc(advice)}"
        )

    def _generate_advice(self, snap: WeatherSnapshot, desc: str) -> str:
        if self._llm.provider == "heuristic" and not (self._config.gemini_api_key or self._config.openai_api_key):
            return self._heuristic_advice(snap)
        prompt = (
            f"City: {snap.city_label}, Date: {snap.date_str}\n"
            f"Condition: {desc}, Current: {snap.current_temp:.1f}C (Feels {snap.feels_like:.1f}C)\n"
            f"Min/Max: {snap.min_temp:.1f}C / {snap.max_temp:.1f}C\n"
            f"Rain prob: {snap.precip_prob_max}%, Precip: {snap.precip_sum_mm:.1f}mm, Wind: {snap.wind_max_kmh:.1f}km/h"
        )
        try:
            return self._llm.generate_text(WEATHER_SYSTEM_PROMPT, prompt)
        except Exception:
            return self._heuristic_advice(snap)

    @staticmethod
    def _heuristic_advice(snap: WeatherSnapshot) -> str:
        if snap.max_temp <= 5:
            outfit = "기온이 낮아 롱패딩이나 두꺼운 코트, 목도리 등 방한용품을 꼭 챙기세요."
        elif snap.max_temp <= 12:
            outfit = "쌀쌀한 날씨입니다. 자켓·코트와 니트 레이어드를 추천합니다."
        elif snap.max_temp <= 20:
            outfit = "선선한 날씨예요. 가디건이나 가벼운 겉옷을 챙기면 좋습니다."
        elif snap.max_temp <= 26:
            outfit = "활동하기 좋은 기온입니다. 얇은 긴팔이나 반팔에 가벼운 셔츠가 적당합니다."
        else:
            outfit = "더운 날씨입니다. 통풍이 잘되는 반팔 차림과 수분 섭취에 신경 쓰세요."

        umbrella = (
            " 강수 확률이 높으니 우산을 꼭 챙기세요."
            if snap.precip_prob_max >= 40 or snap.precip_sum_mm >= 1.0
            else " 비 소식은 적지만 일교차를 확인하세요."
        )
        return f"{outfit}{umbrella}"

    def send_report(self, chat_id: str | int, *, city: str | None = None) -> str:
        """Fetch weather and send Telegram message."""
        report = self.build_report(city)
        self._telegram.send_message(chat_id, report)
        return report

    def handle_command(self, chat_id: str | int, args_text: str) -> str:
        """Handle '/weather [도시명]' from Telegram."""
        city = args_text.strip() or None
        return self.send_report(chat_id, city=city)
