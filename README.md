# anissia-subs

애니메이션 영상 파일명을 분석하고 Anissia에서 한국어 자막 게시물을 찾은 뒤, 게시물의 자막 파일을 영상 옆에 내려받는 Python 3.11+ 도구입니다.

## Features

- SubsPlease, Erai-raws, `S01E01` 등 일반적인 파일명 파싱
- 로컬 alias, NFO/JSON, AniList를 이용한 제목 후보 생성
- Anissia Autocorrect, List, Detail, Caption, Schedule API 지원
- 회차, 제작자 선호도, 업데이트 시각 기반 자막 선택
- Tistory, Naver Blog, Blogspot 및 일반 HTML 첨부 링크 추출
- Google Drive 공유 링크와 구형 Tistory CDN 링크 처리
- SMI, SRT, ASS, SSA 다운로드와 안전한 ZIP 해제
- 단일 파일 match/download, 폴더 scan, watch 명령
- SQLite 캐시, 성공 이력, 실패 큐

## Install

```bash
cp config.example.yml config.yml
python3.11 -m venv .venv
. .venv/bin/activate
pip install -e .
```

개발 및 테스트 의존성:

```bash
pip install -e '.[dev]'
pytest
```

실제 Anissia와 자막 사이트를 사용하는 opt-in E2E:

```bash
ANISSIA_LIVE_E2E=1 pytest -m live_e2e -v
```

이 테스트는 Naver, Blogspot, Tistory에서 실제 자막 파일을 임시 폴더로 다운로드합니다.

## Usage

링크만 찾기:

```bash
anissia-subs match "/media/anime/[SubsPlease] Title - 01 (1080p).mkv"
```

자막 파일까지 다운로드:

```bash
anissia-subs download "/media/anime/[SubsPlease] Title - 01 (1080p).mkv"
```

검색, 폴더 스캔, 편성표 캐시 갱신:

```bash
anissia-subs search "여친"
anissia-subs scan /media/anime
anissia-subs refresh-cache
```

감시 모드:

```bash
anissia-subs watch --config ./config.yml
```

모든 명령은 `--config`를 명령 앞에 둘 수 있습니다.

```bash
anissia-subs --config ./config.yml match "/media/anime/example.mkv"
```

## Alias

릴리즈 제목과 Anissia 제목이 크게 다르면 `metadata.aliases`에 직접 `animeNo` 또는 제목 후보를 지정합니다.

```yaml
metadata:
  aliases:
    "Kanokari S5":
      animeNo: 3421
      titles:
        - 여친, 빌리겠습니다 5기
```

## Docker

`docker-compose.yml`의 미디어 경로를 서버 환경에 맞게 수정한 뒤 실행합니다.

```bash
cp config.example.yml config.yml
docker compose up -d --build
```

컨테이너가 미디어 디렉터리에 자막을 저장할 수 있도록 `PUID`, `PGID` 또는 volume 권한을 맞춰야 합니다.

## Operational Notes

- 외부 사이트 구조가 바뀌면 extractor 보강이 필요할 수 있습니다.
- 다운로드 대상 URL은 HTTP/HTTPS만 허용하며 ZIP 내부 경로를 검증합니다.
- `.7z`는 현재 명확한 unsupported 오류를 반환합니다. 기본 자동화 경로는 직접 자막 파일과 ZIP을 지원합니다.
- AniList를 끄려면 `metadata.anilist_enabled: false`로 설정합니다.
