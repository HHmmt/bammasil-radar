# 외부 API 확인 기록

추측으로 구현하지 않기 위해, 공식 문서에서 **직접 확인한 내용만** 적는다. 확인 못 한 것은 TODO로 남긴다.

## TourAPI — 한국관광공사_국문 관광정보 서비스_GW (KorService2)

- 확인일: 2026-12-01
- 출처
  - 공공데이터포털: https://www.data.go.kr/data/15101578/openapi.do (수정일 2026-02-26)
  - 한국관광콘텐츠랩 OpenAPI 활용방법(국문 관광정보 서비스): https://conlab.visitkorea.or.kr/TAP/#/useKoreaGuide
    (옛 주소 api.visitkorea.or.kr 은 이 주소로 넘어감. 이 페이지가 '국문관광정보 상세 매뉴얼'의 온라인판)
- 서비스 URL: `https://apis.data.go.kr/B551011/KorService2` · REST(GET) · XML/JSON · 서비스 버전 4.0 · 데이터 갱신 일 1회
- 공통 필수 파라미터: `serviceKey`(공공데이터포털 인증키), `MobileOS`(IOS/AND/WEB/ETC), `MobileApp`(서비스명). JSON 응답은 `_type=json`.
- 지역코드(`areaCode`, `sigunguCode`)와 서비스분류(`cat1~3`)는 "미사용항목(삭제예정)" → **법정동 코드(`lDongRegnCd`, `lDongSignguCd`)와 분류체계(`lclsSystm1~3`)를 쓴다.**

### 행사 정보 조회 — `searchFestival2`

`https://apis.data.go.kr/B551011/KorService2/searchFestival2`

| 파라미터 | 필수 | 설명 |
|---|---|---|
| numOfRows | 옵션 | 한 페이지 결과 수 (최댓값은 문서에 없음 → TODO) |
| pageNo | 옵션 | 페이지 번호 |
| MobileOS, MobileApp, serviceKey | 필수 | 공통 |
| _type | 옵션 | `json` |
| arrange | 옵션 | A=제목순, C=수정일순, D=생성일순 (대표이미지 있는 것 우선: O/Q/R) |
| eventStartDate | **필수** | 행사 시작일 YYYYMMDD |
| eventEndDate | 옵션 | 행사 종료일 YYYYMMDD |
| modifiedtime | 옵션 | 콘텐츠 수정일 YYYYMMDD |
| lDongRegnCd | 옵션 | 법정동 시도 코드 |
| lDongSignguCd | 옵션 | 법정동 시군구 코드 (lDongRegnCd 필수) |
| lclsSystm1/2/3 | 옵션 | 분류체계 (상위 단계 필수) |

> 활용가이드 표에는 `eventStarDate`(오타)로 적힌 줄이 있지만, 공공데이터포털 명세와 가이드의 호출 예제는 모두 `eventStartDate` / `eventEndDate` 이므로 이것을 쓴다.

응답 `response.header.resultCode`("0000" 정상), `response.body.items.item[]`, `numOfRows`, `pageNo`, `totalCount`.
item 필드: `contentid`, `contenttypeid`(15), `title`, `addr1`, `addr2`, `zipcode`, `tel`, `eventstartdate`, `eventenddate`(YYYYMMDD), `createdtime`, `modifiedtime`(YYYYMMDDhhmmss), `firstimage`, `firstimage2`, `cpyrhtDivCd`, `mapx`(경도), `mapy`(위도), `mlevel`, `lDongRegnCd`, `lDongSignguCd`, `lclsSystm1~3`, `progresstype`, `festivaltype`.
**목록 응답에는 주최·주관 정보가 없다** → 주관기관 매칭은 소개 정보 조회로 한다.

예제(가이드): `.../searchFestival2?serviceKey=인증키&numOfRows=10&pageNo=1&MobileOS=ETC&MobileApp=AppTest&_type=json&arrange=C&eventStartDate=20260101&eventEndDate=20261231`

### 소개 정보 조회 — `detailIntro2`

파라미터: 공통 + `contentId`(필수), `contentTypeId`(필수, 행사=15).
contentTypeId=15 응답 필드: `sponsor1`(주최자정보), `sponsor1tel`, `sponsor2`(주관사정보), `sponsor2tel`, `eventplace`, `eventhomepage`, `bookingplace`(예매처), `usetimefestival`(이용요금), `playtime`(공연시간), `agelimit`(관람가능연령), `program`, `subevent`, `placeinfo`, `spendtimefestival`, `discountinfofestival`, `festivalgrade`, `eventstartdate`, `eventenddate`.

### 법정동 코드 조회 — `ldongCode2`

파라미터: 공통 + `lDongRegnCd`(옵션; 없으면 시도 목록), `lDongListYn`(옵션; N=코드조회, Y=전체목록).
응답: N일 때 `code`, `name` / Y일 때 `lDongRegn`(시도 코드), `lDongRegnNm`, `lDongSignguCd`, `lDongSignguNm`.

### 오류

- 공공데이터포털 단 오류는 **XML로만** 온다: `<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg/><returnAuthMsg/><returnReasonCode/>` (예: 30 SERVICE_KEY_IS_NOT_REGISTERED_ERROR, 22 요청 제한 초과).
- 제공기관 코드: 00 정상, 03 데이터 없음, 10 잘못된 파라미터, 11 필수 파라미터 없음 등.

### 실제 호출로 확인한 것 (2026-12-01)

- 기간 조건은 **기간이 겹치는 행사**다: 2026-09-01~09-30 조회 결과에 2022-11-01에 시작해 2026-12-31에 끝나는 행사가 포함됨. `eventEndDate`를 빼도 결과 수가 같았다(시작 20261201 기준 61건).
- 미래 행사는 개최가 가까워져야 등록된다: 2026-12-01~2027-12-01 조회는 61건(대부분 12~1월), 2026년 한 해 조회는 868건. → 12개월 전에 미리 알 수 있는 정보원은 아니고, **공지 직후 등록을 잡아내는 용도**로 맞다.
- **지난 행사는 지워진다**: 2025년 행사를 조회하면 16건만 남아 있었다(2026년은 868건). → `collect.py`가 매일 받은 행사 전체를 `data/archive/tourapi_events.json`에 보관해 이력이 쌓이게 했고, 2026년 868건은 `--backfill 2026`으로 미리 보관했다.
- `numOfRows=1000` 요청에 61건 전부가 한 번에 왔다(최댓값 자체는 여전히 문서에 없음 → 100으로 페이지를 넘기는 현재 방식 유지).
- 0건이면 `body.items`가 빈 문자열 `""` (방어 코드로 처리됨).
- `ldongCode2 lDongListYn=Y` 응답의 시도 코드 필드는 **`lDongRegnCd`** (가이드 표의 `lDongRegn`과 다름). 시도명에 `전남광주통합특별시`가 있다(여수시가 여기 속함).
- `detailIntro2` 필드는 가이드와 같음(`sponsor1`, `sponsor2`, `eventhomepage`, `usetimefestival` 등).

### TODO

- [ ] 일일 트래픽 한도 (공공데이터포털 마이페이지의 개발계정 상세에서 확인). 현재 하루 호출: 목록 1~2 + 법정동 1 + 상세 최대 80.

## 네이버 검색 API — 뉴스

- 확인일: 2026-12-01
- 출처: 네이버 공식 가이드 저장소 https://github.com/naver/naver-openapi-guide/blob/master/ko/service-apis/search/news/news.md
  (developers.naver.com 문서 페이지는 이 환경의 브라우저·가져오기 도구에서 열리지 않아, 네이버가 운영하는 같은 내용의 GitHub 가이드로 확인함)
- 요청: `GET https://openapi.naver.com/v1/search/news.json` (XML은 `.xml`)
- 헤더: `X-Naver-Client-Id`, `X-Naver-Client-Secret`
- 파라미터

| 이름 | 필수 | 기본 | 범위 |
|---|---|---|---|
| query | Y | — | UTF-8 인코딩 |
| display | N | 10 | 1~100 |
| start | N | 1 | 1~1000 |
| sort | N | sim | `sim`(정확도순) / `date`(날짜순, 내림차순) |

- 응답: `lastBuildDate`, `total`, `start`, `display`, `items[]` = `title`, `originallink`(원문 URL), `link`(네이버 뉴스 URL, 없으면 원문 URL), `description`, `pubDate`(예: `Mon, 26 Sep 2016 07:50:00 +0900`)
- `title`·`description` 안의 검색어는 `<b>` 태그로 감싸져 온다 → 제거해서 저장. HTML 엔티티는 문서에 언급이 없지만 안전하게 해제한다.
- 오류: SE01(400, 잘못된 쿼리) · SE02(display 범위) · SE03(start 범위) · SE04(sort 값) · SE06(인코딩) · SE05(404, API 주소) · SE99(500). 403 = 애플리케이션에 '검색' API 권한 없음.
- 호출 한도: 검색 API 하루 25,000회 (클라이언트 아이디별 합산). 이 프로젝트는 하루 약 24회(검색어 6 + 프로그램 이름 18) 사용.
- 구현: `sort=date`, `display=100`으로 받다가 7일보다 오래된 기사가 나오면 멈춘다. URL은 `originallink` 우선, 스킴·www·끝 슬래시·#를 무시하고 비교해 중복 제거.

### TODO (실제 키로 확인)

- [ ] HTML 엔티티(`&quot;` 등)가 실제로 오는지
- [ ] 프로그램 이름 검색(예: '한산한 밤')에서 이름 불일치로 버려지는 비율 — 너무 많이 버리면 기준 완화
