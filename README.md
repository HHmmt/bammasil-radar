# 🌙 밤마실 레이더

전국의 야간관광·미식·숙박 체류형 관광 프로그램의 **예년 개최 시기**를 보고 미리 계획하고, 모집 공지를 놓치지 않기 위한 개인용 정적 웹사이트입니다.

- 요구사항: [docs/SPEC.md](docs/SPEC.md)
- 서버·DB 없음: `data/*.yaml` → `scripts/build.py` → `site/` (GitHub Pages)

```
data/programs.yaml    검수한 프로그램 데이터 (직접 편집)
data/watchlist.yaml   ★ 목록 → 구독 캘린더(calendar.ics)에 들어감
data/places.yaml      거리 계산용 좌표 (OSM)
data/config.yaml      사이트 주소·저장소 이름
data/keywords.yaml    자동 수집 키워드·관심 지역
data/candidates.json  자동 수집 후보 (봇이 매일 커밋, 14일 보관)
data/seen.json        이미 본 후보 기록 (같은 후보가 다시 올라오지 않게)
data/archive/         TourAPI 행사 전체 보관 (TourAPI는 지난 행사를 지우므로 여기에 이력을 쌓음)
scripts/build.py      검증 + 예상 시기·거리 계산 + JSON/ICS 생성
scripts/collect.py    자동 수집 (TourAPI 행사 + 네이버 뉴스)
site/                 화면 (HTML + 바닐라 JS, 빌드 도구 없음)
tests/                예상 시기·검증 단위 테스트
```

## 로컬 실행 (Windows PowerShell)

처음 한 번:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

> 이 PC처럼 pypi.org 접속이 막혀 있으면 PyYAML 공식 저장소(github.com/yaml/pyyaml)의 소스 압축에서 `lib/yaml` 폴더를 `.venv\Lib\site-packages\yaml`로 복사해도 됩니다(순수 파이썬으로 동작).

빌드와 미리보기:

```powershell
.\.venv\Scripts\python.exe scripts\build.py
```

```powershell
python -m http.server 8767 --directory site
```

브라우저에서 http://localhost:8767 을 엽니다. 날짜를 바꿔 보고 싶으면 `http://localhost:8767/?today=2027-06-01` 처럼 붙입니다.

테스트:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

자동 수집을 키 없이 목업으로 돌려 보기(결과는 지정한 임시 폴더에만 씀):

```powershell
.\.venv\Scripts\python.exe scripts\collect.py --mock tests\fixtures --data-dir "$env:TEMP\bmr-mock"
```

키를 `.env`에 넣은 뒤 실제로 한 번 돌려 보기(파일은 쓰지 않음):

```powershell
.\.venv\Scripts\python.exe scripts\collect.py --dry-run
```

## 데이터 추가법

`data/programs.yaml`에 항목을 하나 붙입니다. GitHub 웹에서 파일을 열고 연필(✏️) 아이콘으로 편집해 커밋하면 몇 분 뒤 사이트에 반영됩니다. 형식이 틀리면 Actions가 실패하고, 어느 줄이 문제인지 로그에 한국어로 나옵니다.

```yaml
- id: sample-night-dinner          # 영문 소문자·하이픈, 다른 항목과 겹치면 안 됨
  name: 예시 야간 만찬
  organizer: ○○문화관광재단
  sponsor: 문체부·관광공사          # 문체부·관광공사 | 국가유산청 | 지자체 | 기타 | null
  category: meal                   # night_city | meal | stay | support | night_etc | heritage_night
  region: {sido: 충남, sigungu: 공주시, lat: null, lng: null}
  tags: [미식, 야간]
  includes: {meal: true, lodging: false}
  kid_friendly: null               # true / false / null(모름)
  age_limit: null
  price: 50000                     # 원 단위 정수. 무료 0, 모르면 null
  price_note: null
  capacity: 회차당 40명
  booking: {method: 선착순, platform: null, url: null}   # 선착순|추첨|추첨+선착순|현장|신청|자유 참여
  channels: {homepage: null, instagram: null, phone: null}
  editions:
    - year: 2026
      sessions:
        - {start: 2026-09-18, end: 2026-09-19, place: 미르섬, note: 1차}
        - {approx: 2026-11, note: 2차 예정}           # 날짜를 모르면 approx: "YYYY-MM"
      booking: {notice_date: 2026-09-01, opens: 2026-09-03, closes: null, sold_out: false, sold_out_days: 2}
      sources:
        - https://example.com/news/123                 # 근거 URL
        - 사용자 제공 (2026-12-01)                      # 직접 알게 된 사실
  tips: 공지 당일 오전에 매진.
  notes: null
  last_verified: 2026-12-01
```

**새 회차 추가**: 해당 프로그램의 `editions:` 아래에 `- year: 2027 ...` 블록을 하나 더 붙입니다. 확정 회차가 생기면 화면은 예상값 대신 확정값을 보여줍니다.

자주 쓰는 세션 표기:

| 상황 | 쓰는 법 |
|---|---|
| 하루 | `{start: 2026-09-12}` |
| 기간 | `{start: 2026-10-03, end: 2026-10-18}` |
| 매주 금·토 | `{start: 2026-06-05, end_approx: 2026-11, weekdays: [금, 토]}` |
| 달만 앎 | `{approx: 2026-10}` |
| 종료일 미정(상설 전환) | `{start: 2026-07-03, open_end: true}` |
| 취소된 해 | 그 edition에 `canceled: true` |
| 상설 시설 | 프로그램에 `permanent: true`, `editions: []` |

### 상태와 예상 시기

- 상태: **진행중**(오늘이 기간 안) → **마감**(`sold_out` 또는 `closes` 지남) → **모집중**(`opens` 지남) → **공지됨**(확정 회차 있음) → **예상**(확정 회차 없음, 예상값 있음) → **종료**. 종료일을 모르는 진행중은 `진행중?`로 표시됩니다.
- 예상 시기: 직전 연도 개최일과 **같은 달·같은 n번째 요일**(예: 2026-09-12 = 9월 둘째 토요일 → 2027-09-11). 2주 이상 이어지는 시즌의 1일·말일 시작은 날짜를 그대로 씁니다.
- 신뢰도: **높음** 2년 이상 비슷한 시기(±21일) / **보통** 1년 실적 / **낮음** 달만 아는 실적. 직전 해 실적이 없으면 한 단계 낮춥니다.

## ★ 관심과 캘린더 구독

1. 사이트에서 ☆를 누르면 이 브라우저(localStorage)에 저장됩니다.
2. **관심** 탭 → "YAML 복사" → `data/watchlist.yaml`에 덮어쓰고 커밋합니다.
3. 같은 탭의 "휴대폰 캘린더에 구독"으로 `calendar.ics`를 구독합니다. 확정·예상 일정이 종일 일정으로 들어가고, 30일·7일 전 알림이 붙습니다. 구독 캘린더의 알림은 앱에 따라 무시될 수 있습니다(구글 캘린더는 무시함).

## 배포 (GitHub Pages)

1. GitHub에서 새 저장소를 만듭니다(예: `bammasil-radar`, Public).
2. 이 폴더를 푸시합니다. Git이 없으면 [Git for Windows](https://git-scm.com/download/win) 또는 GitHub Desktop을 설치하세요.
3. 저장소 **Settings → Pages → Build and deployment → Source: GitHub Actions**를 고릅니다.
4. **Actions** 탭에서 "빌드·배포"가 성공하면 `https://<아이디>.github.io/bammasil-radar/`에 사이트가 열립니다.
5. `data/config.yaml`의 `site_url`, `repo`를 실제 값으로 바꿔 커밋합니다(캘린더 링크와 'GitHub에서 편집' 버튼용).

> 사이트를 비공개로 하고 싶어지면 Cloudflare Pages + Cloudflare Access(무료 50명)로 옮길 수 있습니다. 이때 캘린더 앱은 로그인을 못 하므로 `calendar.ics` 경로만 Access 예외로 둬야 합니다.

## Actions 실행 시각 바꾸기

매일 아침 **`.github/workflows/collect.yml`(매일 수집)** 이 수집 → 후보 커밋 → 빌드·배포까지 한 번에 합니다. 시각은 이 파일의 `cron`에서 바꿉니다. `cron`은 **UTC** 기준이라 KST에서 9시간을 빼서 적습니다.

| 원하는 KST | cron |
|---|---|
| 매일 07:00 (기본) | `"0 22 * * *"` (전날 22:00 UTC) |
| 매일 06:00 | `"0 21 * * *"` |
| 매일 12:30 | `"30 3 * * *"` |

`deploy.yml`(빌드·배포)은 `main`에 push할 때마다 따로 돕니다(예: GitHub 웹에서 programs.yaml을 고쳤을 때).

GitHub 예약 실행은 몇 분~수십 분 늦을 수 있고, 공개 저장소에 60일간 활동이 없으면 예약 실행이 자동으로 멈춥니다(매일 수집이 후보를 커밋하면 활동으로 잡힘). 바로 돌리려면 Actions → 매일 수집 → **Run workflow**를 누릅니다.

## 자동 수집이 하는 일

- **TourAPI 행사 정보 조회**(`searchFestival2`): 오늘부터 12개월 사이 행사를 가져와서
  - 제목에 `keywords.yaml`의 키워드나 프로그램 이름·별칭이 들어간 것,
  - 또는 관심 지역(`watch_regions`) 행사 중 주최·주관(`detailIntro2`)에 문화관광재단 등이 있는 것만 후보로 넣습니다.
  - 지역은 법정동 코드(`ldongCode2`)로 이름을 붙입니다. 주최·주관 조회는 하루 `max_detail_calls`(기본 80)번까지만 하고, 결과는 `data/cache/`에 저장해 다음 날 다시 묻지 않습니다.
- **행사 전체 보관**: TourAPI는 지난 행사를 지웁니다(2025년 행사는 16건만 남아 있었음). 그래서 매일 받은 행사를 키워드와 상관없이 모두 `data/archive/tourapi_events.json`에 남깁니다. 해마다 이력이 쌓여 예상 시기의 근거가 됩니다.
- **과거 개최 기록 가져오기**: 아직 TourAPI에 남아 있는 한 해 행사를 통째로 보관하고, 키워드나 기존 프로그램과 맞는 것을 인박스의 '📜 과거 개최 기록'으로 올립니다(120일 보관). 2026년은 이미 실행했습니다. 내년 말에 2027년도 한 번 실행해 두면 좋습니다.
  ```powershell
  .\.venv\Scripts\python.exe scripts\collect.py --backfill 2027
  ```
  과거 기록을 ② 새 프로그램으로 등록하면 그 해 날짜가 실적이 되어 다음 해 예상 시기가 바로 계산됩니다.
- **네이버 뉴스 검색**: `keywords.yaml`의 `naver.queries`와 모든 프로그램 이름으로 최근 7일 기사를 날짜순으로 가져옵니다. 같은 기사(URL)는 하나로 합치고 걸린 검색어를 모두 기록합니다. 프로그램 이름으로 찾은 기사는 그 이름이 제목·요약에 실제로 있는 것만 남깁니다.
- 인스타그램 등 SNS는 수집하지 않습니다(링크만 programs.yaml에 저장).
- 후보마다 어떤 키워드에 걸렸는지(`matched`), 어느 프로그램과 관련 있어 보이는지(`related`: 이름·주관기관·지역 점수)를 기록합니다.
- 같은 후보는 다시 올라오지 않고, 내용(날짜·제목·수정일)이 바뀌면 '변경'으로 다시 올라옵니다. 인박스 후보는 14일 뒤 정리됩니다.
- 명세 확인 기록과 남은 TODO: [docs/API_NOTES.md](docs/API_NOTES.md)

## 새 소식 인박스 사용법

사이트 아래쪽 **📥 새 소식** 탭(숫자 = 검토할 후보 수)에서 후보마다 셋 중 하나를 고릅니다.

1. **① 새 회차로 연결**: 관련 프로그램을 고르면 `editions:` 아래에 붙일 YAML이 나옵니다. 해당 프로그램의 `editions:` 목록 끝에 붙여 넣습니다.
2. **② 새 프로그램**: `programs.yaml` 맨 끝에 붙일 YAML 전체가 나옵니다. id·이름·유형은 다듬어 주세요.
3. **③ 무시**: 이 브라우저에 기억합니다("무시한 것도 보기"로 되돌릴 수 있음).

- 'YAML 복사' 뒤 **GitHub에서 편집**(config.yaml에 `repo`를 적었을 때)을 눌러 붙여 넣고 커밋하면 몇 분 뒤 반영됩니다. 붙여 넣은 YAML의 `sources`에 후보 URL(또는 `TourAPI contentid=…`)이 들어 있어서, 반영되면 그 후보는 인박스에서 자동으로 사라집니다.
- 뉴스 후보는 날짜를 모르므로 `start: 날짜확인필요`로 나옵니다. **기사에서 날짜를 확인해 고쳐야** 하며, 그대로 커밋하면 빌드가 실패하고 Actions 로그에 어느 줄인지 나옵니다.
- 자동으로 채운 값(요금·주최 등)은 원문을 보고 꼭 확인하세요. 화면의 `[목업]` 후보는 테스트용 가짜 데이터입니다.

> GitHub Issue로 후보마다 승인하는 방식도 검토했지만, 뉴스 후보가 하루 수십 건일 수 있어 알림이 많아지고 봇이 programs.yaml을 직접 고치게 되므로, 사람이 검수한 내용만 programs.yaml에 남는 이 방식을 택했습니다.

## API 키 발급·등록

키는 **GitHub Secrets**와 로컬 `.env`에만 둡니다. `.env`는 `.gitignore`에 들어 있어 커밋되지 않습니다(`.env.example`을 복사해서 쓰세요).

| 이름 | 어디서 | 발급 방법 |
|---|---|---|
| `TOURAPI_SERVICE_KEY` | 공공데이터포털 [한국관광공사_국문 관광정보 서비스_GW](https://www.data.go.kr/data/15101578/openapi.do) | 로그인 → 이 페이지에서 **활용신청** → 마이페이지 → 데이터활용 → 개발계정에서 **일반 인증키(Decoding)** 복사 |
| `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` | 네이버 개발자센터 developers.naver.com | Application → 애플리케이션 등록 → 이용약관 동의 → (처음 한 번) 휴대폰 인증 → 이름 입력, 사용 API에 **검색** 추가(비로그인 오픈 API 서비스 환경 항목이 나오면 안내대로 입력) → 등록하기 → 내 애플리케이션 → 개요 탭의 Client ID / Client Secret(보기) |

GitHub 등록: 저장소 **Settings → Secrets and variables → Actions → New repository secret**에 위 이름 그대로 추가합니다.

> 키가 없는 소스는 건너뛰고 나머지만 수집합니다(실패로 처리하지 않음). 네이버에서 403이 나오면 애플리케이션의 API 설정에 '검색'이 들어 있는지 확인하세요.
