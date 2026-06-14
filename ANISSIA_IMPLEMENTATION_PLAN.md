# Anissia Korean Subtitle Automation Implementation Plan

## 1. Goal

애니 다운로드 완료 후 영상 제목과 회차를 기준으로 Anissia에서 한국어 자막 글 링크를 찾고, 가능하면 자막 파일까지 자동 다운로드해 미디어 서버가 인식 가능한 이름으로 저장한다.

첫 구현은 다음 명령이 안정적으로 동작하는 것을 목표로 한다.

```bash
anissia-subs match "/media/anime/[SubsPlease] Title - 01 (1080p).mkv"
```

이 명령은 다음 정보를 출력해야 한다.

1. 파싱된 제목과 회차
2. Anissia 검색 후보
3. 선택된 `animeNo`
4. 상세 정보 `subject`와 `originalSubject`
5. 회차에 맞는 자막 제작자
6. 자막 글 `website` URL

## 2. Architecture

다음 계층을 분리한다.

- Anissia API 클라이언트
- 미디어 파일명 파서
- 릴리즈명에서 정식 애니 메타데이터를 찾는 resolver
- 제목과 회차 매칭 엔진
- 블로그별 자막 extractor
- 자막 다운로드 및 적용 계층
- 폴더 watcher
- SQLite 캐시와 처리 이력

릴리즈 파일명은 Anissia 검색어로 바로 사용하기 어렵다. AniList, TMDB, 미디어 서버 메타데이터, 로컬 alias 등으로 제목을 정규화한 뒤 검색 API를 사용한다.

검색 우선순위는 `/anime/autocorrect`, `/anime/list`, `/anime/animeNo` 순이며, 편성표 API와 fuzzy matching은 fallback으로 사용한다.

## 3. Tech Stack

- Python 3.11+
- httpx
- beautifulsoup4
- lxml
- rapidfuzz
- watchdog
- PyYAML
- SQLite
- pytest
- Docker Compose

## 4. Known Anissia APIs

### Schedule API

```text
GET https://api.anissia.net/anime/schedule/{week}
```

- `week`: `0~6` 요일, `7` 기타, `8` 신작
- 응답은 배열 또는 다음 wrapper 구조일 수 있다.

```json
{
  "code": "ok",
  "data": []
}
```

### Caption API

```text
GET https://api.anissia.net/anime/caption/animeNo/{animeNo}
```

주요 응답 필드:

- `episode`
- `updDt`
- `website`
- `name`

### Autocorrect API

```text
GET https://api.anissia.net/anime/autocorrect?q={query}
```

응답 `data`는 `"{animeNo} {subject}"` 형식의 문자열 배열이다.

```text
3421 여친, 빌리겠습니다 5기
```

### List API

```text
GET https://api.anissia.net/anime/list/{page}?q={query}
```

- 검색 결과는 `data.content`에 포함된다.
- Spring Page 구조를 사용한다.
- 주요 필드: `totalElements`, `totalPages`, `last`, `pageable`

### Detail API

```text
GET https://api.anissia.net/anime/animeNo/{animeNo}
```

특정 애니 상세 정보를 반환한다. 회차별 최신 자막은 Caption API로 별도 조회한다.

## 5. Matching Strategy

### Core Insight

다운로드된 파일명은 정식 제목이 아니라 릴리즈 그룹이 붙인 영문 또는 로마자 릴리즈명인 경우가 많다.

```text
[SubsPlease] Kusuriya no Hitorigoto S2 - 14 (1080p).mkv
[Erai-raws] Kono Subarashii Sekai ni Shukufuku wo! 3 - 01 [1080p].mkv
[ASW] Ore dake Level Up na Ken - 07 [1080p HEVC][AAC].mkv
```

Anissia는 주로 한국어 제목과 일본어 원제를 사용하므로 검색 전에 Release Metadata Resolver가 필요하다.

### Metadata Resolver Priority

1. Jellyfin, Plex, Emby NFO, metadata JSON, 폴더명
2. 로컬 alias DB
3. AniList GraphQL
4. TMDB, TVDB, Jellyfin provider metadata
5. Anissia 검색 후보와 cross-score
6. 수동 검토 큐

### Matching Priority

1. 파일명에서 release title, episode, season 추출
2. metadata resolver로 제목 후보 생성
3. alias DB에서 `animeNo` 직접 매칭
4. 제목 후보별 Autocorrect API 호출
5. 제목 후보별 List API 호출
6. Detail API로 `subject`, `originalSubject` 검증
7. Caption API로 회차별 자막 조회
8. 실패 시 Schedule API 전체 캐시와 fuzzy matching
9. 실패 시 수동 검토 큐 기록

## 6. Target User Flow

```text
다운로드 완료 이벤트
  ↓
영상 파일 감지
  ↓
파일명 파싱
  - release_title
  - episode
  - season
  - release_group
  - resolution
  ↓
메타데이터 정규화
  - local alias
  - media server metadata
  - AniList/TMDB title candidates
  - folder title
  ↓
Anissia 검색
  1. autocorrect
  2. list
  3. schedule cache fuzzy fallback
  ↓
animeNo 확정
  ↓
detail 조회로 제목 검증
  ↓
caption 조회 및 episode 일치 항목 선택
  ↓
extractor 선택
  - tistory
  - generic
  ↓
자막 파일 다운로드 및 압축 해제
  ↓
영상 stem 기반 rename
  ↓
미디어 서버 인식 경로에 저장
```

## 7. Directory Structure

```text
anissia-subs/
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   ├── models.py
│   ├── anissia_client.py
│   ├── media_parser.py
│   ├── metadata_resolver.py
│   ├── providers/
│   │   ├── __init__.py
│   │   ├── anilist.py
│   │   ├── local_metadata.py
│   │   └── media_server.py
│   ├── matcher.py
│   ├── alias_store.py
│   ├── subtitle_selector.py
│   ├── downloader.py
│   ├── watcher.py
│   ├── db.py
│   └── extractors/
│       ├── __init__.py
│       ├── base.py
│       ├── tistory.py
│       └── generic.py
├── tests/
│   ├── test_anissia_client.py
│   ├── test_media_parser.py
│   ├── test_metadata_resolver.py
│   ├── test_matcher.py
│   ├── test_alias_store.py
│   └── test_subtitle_selector.py
├── data/
│   └── .gitkeep
├── config.example.yml
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml
└── README.md
```

## 8. Data Models

Create: `app/models.py`

```python
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ParsedMedia:
    """영상 파일명에서 추출한 릴리즈 정보."""

    path: Path
    release_title: str
    episode: str | None
    season: str | None = None
    release_group: str | None = None
    resolution: str | None = None


@dataclass(frozen=True)
class MetadataCandidate:
    """릴리즈명을 정식 애니 제목 후보로 정규화한 결과."""

    title: str
    title_type: str
    source: str
    score: float | None = None
    year: int | None = None
    season: str | None = None
    external_id: str | None = None


@dataclass(frozen=True)
class AnimeCandidate:
    """Anissia 애니 후보."""

    anime_no: int
    subject: str
    original_subject: str | None
    source: str
    score: float | None = None


@dataclass(frozen=True)
class CaptionInfo:
    """Anissia 자막 정보."""

    episode: str
    website: str
    name: str
    updated_at: str


@dataclass(frozen=True)
class SubtitleCandidate:
    """블로그 페이지에서 추출한 자막 파일 후보."""

    url: str
    filename: str | None
    source_page: str
```

## 9. Configuration Draft

Create: `config.example.yml`

```yaml
media:
  watch_dirs:
    - /media/downloads/anime
  video_extensions:
    - .mkv
    - .mp4
    - .avi
  save_subtitle_next_to_video: true
  subtitle_suffix: ko

anissia:
  base_url: https://api.anissia.net
  request_timeout_seconds: 10
  schedule_cache_ttl_seconds: 21600

matching:
  title_threshold: 75
  autocorrect_threshold: 80
  list_threshold: 70
  metadata_threshold: 70
  prefer_exact_episode: true
  allow_decimal_episode: true

metadata:
  providers:
    - local_alias
    - media_server
    - anilist
  anilist_enabled: true
  media_server_metadata_paths:
    - .
  title_types:
    - korean
    - native
    - romaji
    - english
  aliases:
    "Kusuriya no Hitorigoto S2":
      animeNo: null
      titles:
        - 약사의 혼잣말 2기
        - 薬屋のひとりごと 第2期
    "Kanokari S5":
      animeNo: 3421
      titles:
        - 여친, 빌리겠습니다 5기
        - 彼女、お借りします 第5期

subtitle:
  allowed_extensions:
    - .smi
    - .srt
    - .ass
    - .ssa
    - .zip
    - .7z
  preferred_makers: []
  blocked_makers: []

download:
  retries: 3
  user_agent: Mozilla/5.0 AnissiaSubs/0.1
  rate_limit_seconds: 1

database:
  path: ./data/anissia-subs.db
```

## 10. Implementation Tasks

### Task 1: Create Project Skeleton

**Objective:** 기본 Python 프로젝트 구조를 만든다.

**Files:**

- Create: `pyproject.toml`
- Create: `app/__init__.py`
- Create: `app/main.py`
- Create: `tests/`

**Dependencies:**

```toml
[project]
name = "anissia-subs"
version = "0.1.0"
description = "Download Korean anime subtitles via Anissia metadata"
requires-python = ">=3.11"
dependencies = [
  "httpx>=0.27",
  "beautifulsoup4>=4.12",
  "lxml>=5.0",
  "rapidfuzz>=3.9",
  "watchdog>=4.0",
  "pyyaml>=6.0",
]

[project.optional-dependencies]
dev = [
  "pytest>=8.0",
  "pytest-asyncio>=0.23",
]

[project.scripts]
anissia-subs = "app.main:main"
```

**Verification:**

```bash
python -m app.main
```

Expected:

```text
anissia-subs
```

### Task 2: Implement Anissia API Client

**Objective:** Schedule, Caption, Autocorrect, List, Detail API를 한 클라이언트에서 지원한다.

**Files:**

- Create: `app/anissia_client.py`
- Test: `tests/test_anissia_client.py`

**Required methods:**

```python
class AnissiaClient:
    async def get_schedule(self, week: int) -> list[dict]: ...
    async def get_all_schedules(self) -> list[dict]: ...
    async def get_captions(self, anime_no: int) -> list[dict]: ...
    async def autocorrect(self, query: str) -> list[tuple[int, str]]: ...
    async def search_list(self, query: str, page: int = 0) -> dict: ...
    async def search_all_pages(self, query: str) -> list[dict]: ...
    async def get_detail(self, anime_no: int) -> dict: ...
```

Autocorrect parsing:

```python
number, title = raw.split(" ", 1)
```

모든 응답에서 wrapper 구조와 예상하지 못한 payload를 검증한다.

**Verification:**

```bash
pytest tests/test_anissia_client.py -v
```

### Task 3: Implement Media Filename Parser

**Objective:** 애니 릴리즈 파일명에서 제목과 회차를 추출한다.

**Files:**

- Create: `app/media_parser.py`
- Test: `tests/test_media_parser.py`

**Supported patterns:**

```text
[SubsPlease] Title - 01 (1080p).mkv
[Erai-raws] Title - 12 [1080p].mkv
Title - 01.mkv
Title S01E01.mkv
Title 01.mkv
```

`ParsedMedia.release_title`을 일관되게 사용한다. 테스트와 모델 사이에서 `title`과 `release_title` 명칭이 섞이지 않도록 한다.

**Verification:**

```bash
pytest tests/test_media_parser.py -v
```

### Task 4: Implement Release Metadata Resolver

**Objective:** 릴리즈명에서 Anissia 검색에 사용할 정식 제목 후보를 생성한다.

**Files:**

- Create: `app/metadata_resolver.py`
- Create: `app/providers/__init__.py`
- Create: `app/providers/local_metadata.py`
- Create: `app/providers/anilist.py`
- Create: `app/providers/media_server.py`
- Test: `tests/test_metadata_resolver.py`

**Provider order:**

1. Local alias config
2. Local media metadata files
3. AniList GraphQL
4. Filename fallback

Resolver는 단일 정답을 강제하지 않는다. 여러 후보와 `source`, `score`를 반환한다. alias에서 `animeNo`가 확정되면 Anissia 검색을 생략할 수 있다.

**Verification:**

```bash
pytest tests/test_metadata_resolver.py -v
```

### Task 5: Implement Matching Engine

**Objective:** 정규화된 제목을 Anissia 후보와 매칭한다.

**Files:**

- Create: `app/matcher.py`
- Test: `tests/test_matcher.py`

**Matching order:**

1. Alias exact match
2. Autocorrect candidate match
3. List API candidate match
4. Schedule fuzzy match

**Key functions:**

```python
def normalize_title(title: str) -> str: ...
def score_title(query: str, candidate: str) -> float: ...
def pick_best_candidate(
    query: str,
    candidates: list[AnimeCandidate],
    threshold: int,
) -> AnimeCandidate | None: ...
def normalize_episode(value: str) -> str: ...
def find_caption_for_episode(
    episode: str,
    captions: list[dict],
) -> dict | None: ...
```

`str.isdigit()`를 호출해야 하며 bound method 자체를 조건식에 사용하지 않는다.

**Verification:**

```bash
pytest tests/test_matcher.py -v
```

### Task 6: Implement Alias Store

**Objective:** Anissia 제목과 릴리즈 제목 차이를 수동 보정한다.

**Files:**

- Create: `app/alias_store.py`
- Modify: `config.example.yml`
- Test: `tests/test_alias_store.py`

파일 제목이 alias key와 정규화 후 일치하면 API 검색 없이 `animeNo`를 확정한다.

**Verification:**

```bash
pytest tests/test_alias_store.py -v
```

### Task 7: Implement Subtitle Selection Logic

**Objective:** 여러 자막 제작자와 링크 중 하나를 선택한다.

**Files:**

- Create: `app/subtitle_selector.py`
- Test: `tests/test_subtitle_selector.py`

**Rules:**

1. Episode exact match 우선
2. `preferred_makers`에 포함된 제작자 우선
3. `blocked_makers` 제외
4. `website`가 비어 있으면 제외
5. `updDt`가 최신인 항목 우선

**Verification:**

```bash
pytest tests/test_subtitle_selector.py -v
```

### Task 8: Implement Extractor Interface

**Objective:** 블로그별 자막 추출기를 플러그인 방식으로 추가한다.

**Files:**

- Create: `app/extractors/__init__.py`
- Create: `app/extractors/base.py`
- Create: `app/extractors/generic.py`
- Create: `app/extractors/tistory.py`

**Interface:**

```python
class BaseExtractor:
    def can_handle(self, url: str) -> bool:
        raise NotImplementedError

    async def extract(self, url: str) -> list[SubtitleCandidate]:
        raise NotImplementedError
```

Generic extractor는 HTML의 `a[href]` 중 허용된 자막 또는 압축 확장자를 가진 링크를 수집한다.

Tistory extractor는 직접 링크와 첨부파일 형태 링크를 찾고 상대 URL을 원본 페이지 기준 absolute URL로 변환한다.

### Task 9: Implement Downloader

**Objective:** SubtitleCandidate URL에서 파일을 다운로드하고 필요하면 압축을 해제한다.

**Files:**

- Create: `app/downloader.py`

**Behavior:**

1. URL GET
2. `Content-Disposition` filename 확인
3. URL path filename fallback
4. 확장자와 응답 크기 검증
5. `.zip`이면 임시 폴더에 안전하게 해제
6. 자막 파일 하나 선택
7. 영상 stem과 언어 suffix 기반 rename
8. 임시 파일에 쓴 뒤 atomic rename

압축 해제 시 zip-slip 경로를 차단한다. `.7z` 지원은 별도 라이브러리 또는 시스템 의존성을 명시한 뒤 활성화한다.

**Output naming:**

```text
Video:
  [SubsPlease] Anime - 01 (1080p).mkv

Subtitle:
  [SubsPlease] Anime - 01 (1080p).ko.smi
```

### Task 10: Implement CLI Commands

**Objective:** 수동 검증 가능한 CLI를 제공한다.

**Files:**

- Modify: `app/main.py`

**Commands:**

```bash
anissia-subs match "/media/anime/[SubsPlease] Title - 01 (1080p).mkv"
anissia-subs download "/media/anime/[SubsPlease] Title - 01 (1080p).mkv"
anissia-subs refresh-cache
anissia-subs scan /media/anime
anissia-subs search "여친"
```

MVP output:

```text
File: [SubsPlease] Title - 01 (1080p).mkv
Parsed title: Title
Parsed episode: 1

Matched anime:
- animeNo: 3421
- subject: 여친, 빌리겠습니다 5기
- originalSubject: 彼女、お借りします 第5期
- source: autocorrect
- score: 91

Caption:
- episode: 1
- maker: example
- page: https://example.tistory.com/123
```

### Task 11: Implement Watcher

**Objective:** 다운로드 완료 폴더에서 새 영상 파일을 자동 처리한다.

**Files:**

- Create: `app/watcher.py`

**Behavior:**

1. watchdog으로 `watch_dirs` 감시
2. 파일 생성 및 이동 이벤트 감지
3. 영상 확장자 필터링
4. 파일 크기가 일정 시간 안정될 때까지 대기
5. download flow 실행
6. 실패 시 SQLite failure queue 기록
7. 동일 경로의 중복 이벤트와 재처리 방지

### Task 12: Add SQLite Cache and Failure Queue

**Objective:** API 캐시, alias 보정, 성공 및 실패 이력을 저장한다.

**Files:**

- Create: `app/db.py`

**Schema:**

```sql
CREATE TABLE anime_cache (
  anime_no INTEGER PRIMARY KEY,
  subject TEXT NOT NULL,
  original_subject TEXT,
  payload_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE subtitle_failures (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  media_path TEXT NOT NULL,
  parsed_title TEXT,
  parsed_episode TEXT,
  reason TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE subtitle_successes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  media_path TEXT NOT NULL,
  subtitle_path TEXT NOT NULL,
  anime_no INTEGER,
  maker TEXT,
  created_at TEXT NOT NULL
);
```

DB 초기화는 idempotent해야 하며 cache TTL과 재시도 가능한 실패 상태를 지원한다.

### Task 13: Dockerize

**Objective:** 미디어 서버에서 Docker Compose로 실행한다.

**Files:**

- Create: `Dockerfile`
- Create: `docker-compose.yml`

```yaml
services:
  anissia-subs:
    build: .
    container_name: anissia-subs
    restart: unless-stopped
    volumes:
      - ./config.yml:/app/config.yml:ro
      - ./data:/app/data
      - /media/downloads/anime:/media/downloads/anime
    command: ["anissia-subs", "watch", "--config", "/app/config.yml"]
```

컨테이너는 non-root 사용자로 실행하고 media volume의 UID/GID 및 쓰기 권한을 문서화한다.

## 11. Delivery Phases

### v0.1: Link Finder

- 프로젝트 구조와 설정
- 파일명 파싱
- Anissia autocorrect, list, detail, caption API
- alias exact match
- 제목 및 episode 매칭
- 자막 글 링크 출력
- 관련 단위 테스트

### v0.2: Subtitle Downloader

- Tistory extractor
- Generic extractor
- 파일 다운로드
- ZIP 압축 해제
- 영상 stem 기반 rename
- 다운로드 보안 검증

### v0.3: Server Automation

- watchdog 폴더 감시
- SQLite 캐시와 실패 큐
- Docker Compose
- 중복 처리 방지

### v0.4: Quality Improvements

- AniList 및 미디어 서버 metadata provider
- 실패 큐 CLI 또는 Web UI
- 제작자 우선순위
- alias 관리 CLI
- qBittorrent 또는 Sonarr hook
- Telegram 또는 Discord 알림

## 12. Validation Plan

### Unit Tests

```bash
pytest tests/test_anissia_client.py -v
pytest tests/test_media_parser.py -v
pytest tests/test_metadata_resolver.py -v
pytest tests/test_matcher.py -v
pytest tests/test_alias_store.py -v
pytest tests/test_subtitle_selector.py -v
```

### Full Test Suite

```bash
pytest -v
```

### Integration Tests

```bash
anissia-subs search "여친"
anissia-subs match "[SubsPlease] Some Anime - 01 (1080p).mkv"
```

실제 외부 API 테스트는 단위 테스트와 분리하고 명시적 플래그 또는 marker가 있을 때만 실행한다.

### Manual Verification

1. 실제 다운로드 폴더에 영상 파일 하나를 둔다.
2. `anissia-subs match`로 `animeNo`가 맞는지 확인한다.
3. Caption `website`가 맞는지 확인한다.
4. `download` 명령으로 자막 파일이 영상 옆에 생성되는지 확인한다.
5. Jellyfin, Plex 또는 Emby에서 한국어 자막으로 인식되는지 확인한다.

## 13. Risks and Mitigations

| Risk | Cause | Mitigation |
|---|---|---|
| 영어/로마자 제목 검색 실패 | Anissia는 주로 한글/일본어 제목 사용 | alias DB, 로컬 metadata, AniList |
| 잘못된 `animeNo` 매칭 | Fuzzy score 오탐 | threshold, detail 검증, 수동 큐 |
| 자막 링크가 블로그 글임 | Anissia는 파일 직접 링크를 보장하지 않음 | extractor 플러그인 구조 |
| Tistory 첨부 구조 변경 | HTML 및 JS 구조가 다양함 | fixture 기반 테스트와 extractor 보강 |
| 압축 내부 다중 자막 | 여러 확장자와 회차가 포함됨 | episode/title matching 후 선택 |
| 악성 압축 경로 | 외부 ZIP 파일 처리 | zip-slip 차단, 크기 및 개수 제한 |
| 사이트 과부하 또는 차단 | 과도한 자동 요청 | 캐시, rate limit, retry backoff |
| 중복 watcher 이벤트 | 생성 및 이동 이벤트 중복 | 안정화 대기와 처리 idempotency |
| 제작자별 품질 차이 | 다수 제작자 존재 | preferred/blocked maker 설정 |
| 외부 API 장애 | AniList 또는 Anissia 일시 장애 | timeout, retry, cache, failure queue |

## 14. Open Questions

1. 미디어 서버가 Jellyfin, Plex, Emby 중 무엇인가?
2. 완료 이벤트는 qBittorrent hook, Sonarr, 폴더 감시 중 무엇을 사용할 것인가?
3. 자막 저장 위치는 영상 옆인가, 별도 subtitle 폴더인가?
4. 선호 자막 포맷은 `.smi`, `.srt`, `.ass` 중 무엇인가?
5. 자동 다운로드 실패 시 Telegram 또는 Discord 알림이 필요한가?
6. Alias는 `config.yml` 수동 관리로 충분한가, CLI가 필요한가?

## 15. Definition of Done for First Build

`anissia-subs match <video-path>`가 다음 조건을 만족하면 v0.1의 첫 빌드를 완료한 것으로 본다.

- 지원 대상 파일명에서 제목, 회차, 릴리즈 그룹, 해상도를 파싱한다.
- Alias가 있으면 API 검색 없이 `animeNo`를 선택한다.
- Alias가 없으면 Autocorrect와 List API에서 후보를 수집한다.
- Detail API로 선택 후보를 검증한다.
- Caption API에서 정확한 회차의 사용 가능한 링크를 고른다.
- 선택 근거와 점수를 CLI에 출력한다.
- 네트워크 오류, 검색 결과 없음, 회차 없음이 구분된 오류로 출력된다.
- 단위 테스트가 외부 네트워크 없이 통과한다.
