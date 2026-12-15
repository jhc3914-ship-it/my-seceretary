# Telegram × GitHub 데일리 AI 에이전트 3종

**GitHub Actions(매일 자동 실행)** + **Telegram Bot(알림 수신 및 대화형 조회)** 으로 동작하는 생활/공학 데일리 AI 에이전트 3종입니다.  
외부 패키지 설치 없이 **Python 3.10+ 표준 라이브러리만**으로 동작하며, 무료 공개 데이터 API(ESPN NBA, Open-Meteo, Hacker News)를 사용합니다.

## 3가지 AI 에이전트

1. **🏀 NBA 경기 결과 에이전트 (`NBAResultsAgent`)**
   - ESPN NBA 공개 스코어보드에서 경기 점수, 승패, 최다 득점 선수를 수집해 AI 한줄 브리핑과 함께 전송합니다.
   - 텔레그램 명령어: `/nba` 또는 `/nba 20261215`
   - GitHub Actions: 매일 15:00 KST 자동 실행 (`daily-nba.yml`)

2. **🌤️ 매일 날씨 에이전트 (`WeatherAgent`)**
   - Open-Meteo API로 오늘의 기온(현재/체감/최저/최고), 강수 확률, 풍속을 조회하고 AI 옷차림 & 우산 팁을 제공합니다.
   - 텔레그램 명령어: `/weather` 또는 `/weather 부산`
   - GitHub Actions: 매일 08:00 KST 자동 실행 (`daily-weather.yml`)

3. **🧠 공대생 필수 뉴스 1선 에이전트 (`EngineeringNewsAgent`)**
   - Hacker News 인기 기술 글 중 공학/컴공/AI/시스템/반도체 관련도를 평가해 **딱 1개**를 선정하고, 핵심 요약·중요한 이유·공부 팁을 한국어로 정리합니다.
   - 텔레그램 명령어: `/news` (또는 `/morning`으로 3개 한 번에 받기)
   - GitHub Actions: 매일 08:15 KST 자동 실행 (`daily-eng-news.yml`)

## 빠른 실행 (로컬)

```powershell
# 1. 환경변수 설정
Copy-Item .env.example .env

# 2. 드라이런 (토큰 없이 출력 확인)
python main.py nba --dry-run
python main.py weather --dry-run --city 서울
python main.py news --dry-run

# 3. 텔레그램 대화형 봇 실행
python main.py bot
```

## GitHub Actions 매일 자동 실행 설정

1. 이 프로젝트를 GitHub 저장소에 push합니다.
2. 저장소 **Settings → Secrets and variables → Actions**에 아래 시크릿을 등록합니다.
   - `TELEGRAM_BOT_TOKEN` (필수)
   - `TELEGRAM_CHAT_ID` (필수)
   - `GEMINI_API_KEY` 또는 `OPENAI_API_KEY` (선택 — 미등록 시 내장 휴리스틱 요약 모드로 동작)
   - `WEATHER_CITY` (선택 — 기본값 `Seoul`)
3. **Actions** 탭에서 각 워크플로우를 수동(`Run workflow`)으로 바로 테스트하거나 스케줄에 맞춰 자동 수신할 수 있습니다.

## 테스트 실행

```bash
python -m unittest discover -s tests -v
```
