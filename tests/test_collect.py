import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import collect  # noqa: E402
from match import match_programs, norm  # noqa: E402
from sources import naver_news, tourapi  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "tourapi"
PROGRAMS = [
    {"id": "gongju-starlight-dinner", "name": "공주 별빛만찬", "aliases": ["공주온밤"], "organizer": "공주문화관광재단 (공주온밤)",
     "region": {"sido": "충남", "sigungu": "공주시"}},
    {"id": "seocheon-hansan-night", "name": "한산한 밤", "organizer": "서천문화관광재단 (서천DMO 협의체)",
     "region": {"sido": "충남", "sigungu": "서천군"}},
    {"id": "jinju-olbbam-market", "name": "올빰 토요야시장", "organizer": None, "region": {"sido": "경남", "sigungu": "진주시"}},
]
KW = {
    "tourapi": {"title_keywords": ["야시장", "별빛", "만찬"], "organizer_keywords": ["문화관광재단"],
                "heritage_keywords": ["국가유산 야행", "야행"], "watch_regions": ["공주시", "서천군", "통영시", "진주시"],
                "max_detail_calls": 10},
    "priority_keywords": ["별빛만찬"],
}


class MatchTest(unittest.TestCase):
    def test_norm(self):
        self.assertEqual(norm("2027 제3회 공주 별빛만찬!"), "공주별빛만찬")

    def test_full_name_and_organizer(self):
        r = match_programs("2027 공주 별빛만찬 가을편", PROGRAMS, sponsors=["공주문화관광재단"], sigungu="공주시")
        self.assertEqual(r[0]["id"], "gongju-starlight-dinner")
        self.assertEqual(r[0]["score"], 1.0)
        self.assertIn("주관기관 일치", r[0]["reason"])

    def test_token_match(self):
        r = match_programs("별빛만찬 시즌2", PROGRAMS)
        self.assertEqual((r[0]["id"], r[0]["score"]), ("gongju-starlight-dinner", 0.6))

    def test_organizer_only_with_region(self):
        # 실제 사례: '발코니 뮤직쇼 앤 스트릿 페스타'(부산 중구, 부산광역시 / 부산관광공사)
        busan = {"id": "busan", "name": "별바다부산 나이트 페스타", "organizer": "부산시·부산관광공사",
                 "region": {"sido": "부산", "sigungu": None}}
        r = match_programs("발코니 뮤직쇼 앤 스트릿 페스타", [busan], sponsors=["부산광역시", "부산관광공사"],
                           sido="부산광역시", sigungu="중구")
        self.assertEqual((r[0]["id"], r[0]["score"]), ("busan", 0.5))
        self.assertIn("같은 시도", r[0]["reason"])
        # 지역이 다르면 주관기관만으로는 연결하지 않음
        self.assertEqual(match_programs("어떤 행사", [busan], sponsors=["부산관광공사"], sido="경상남도"), [])

    def test_no_match(self):
        self.assertEqual(match_programs("서울 봄꽃 축제", PROGRAMS), [])


class ParseTest(unittest.TestCase):
    def test_xml_error(self):
        xml = ("<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>SERVICE ERROR</errMsg>"
               "<returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg>"
               "<returnReasonCode>30</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>")
        with self.assertRaises(tourapi.TourApiError) as cm:
            tourapi.parse_body(xml)
        self.assertIn("30", str(cm.exception))

    def test_items_shapes(self):
        empty = {"response": {"body": {"items": "", "totalCount": 0}}}
        single = {"response": {"body": {"items": {"item": {"a": 1}}, "totalCount": 1}}}
        self.assertEqual(tourapi.items_of(empty), ([], 0))
        self.assertEqual(tourapi.items_of(single), ([{"a": 1}], 1))

    def test_helpers(self):
        self.assertEqual(tourapi.ymd("20270619"), "2027-06-19")
        self.assertEqual(tourapi.first_href('<a href="https://x.org/a" target="_blank">링크</a>'), "https://x.org/a")
        self.assertEqual(tourapi.strip_html("1인 50,000원<br>사전예매"), "1인 50,000원 사전예매")


class CollectMockTest(unittest.TestCase):
    def run_collect(self, today):
        cache = {}
        items, stats = collect.collect_tourapi(tourapi.mock_fetcher(FIX), PROGRAMS, KW, today, cache)
        return {i["title"]: i for i in items}, stats, cache

    def test_filtering_and_matching(self):
        items, stats, _ = self.run_collect(dt.date(2026, 12, 1))
        self.assertEqual(stats["events"], 7)
        self.assertNotIn("[목업] 서울 봄꽃 축제", items)        # 키워드·주관 모두 없음
        self.assertNotIn("[목업] 공주 가을 음악회", items)       # 관심 지역이지만 주관 정보 없음
        g = items["[목업] 2027 공주 별빛만찬"]
        self.assertEqual(g["related"][0]["id"], "gongju-starlight-dinner")
        self.assertTrue(g["priority"])
        self.assertEqual(g["url"], "https://example.org/gongju")
        self.assertEqual(g["region"], "충청남도 공주시")
        t = items["[목업] 통영 어시장 축제"]                   # 주관기관으로만 걸림
        self.assertIn("주관: 문화관광재단", t["matched"])
        self.assertEqual(t["url"], "https://example.org/tongyeong")
        self.assertEqual(items["[목업] 서천 한산한 밤 4회차"]["related"][0]["id"], "seocheon-hansan-night")
        self.assertEqual(items["[목업] 진주 논개시장 야시장 페스타"]["matched"], ["제목: 야시장"])
        self.assertTrue(items["[목업] 한산읍성 국가유산 야행"]["heritage"])

    def test_merge_dedup_and_prune(self):
        items, _, _ = self.run_collect(dt.date(2026, 12, 1))
        lst = list(items.values())
        c1, seen, s1 = collect.merge({"items": []}, lst, {}, dt.date(2026, 12, 1))
        self.assertEqual(s1["added"], len(lst))
        c2, seen, s2 = collect.merge(c1, lst, seen, dt.date(2026, 12, 2))
        self.assertEqual((s2["added"], len(c2["items"])), (0, len(lst)))
        # 15일 뒤: 인박스에서는 빠지고, 이미 본 것이므로 다시 올라오지 않음
        c3, seen, s3 = collect.merge(c2, lst, seen, dt.date(2026, 12, 16))
        self.assertEqual((s3["pruned"], len(c3["items"]), s3["added"]), (len(lst), 0, 0))
        # 내용이 바뀌면 '변경'으로 다시 올라옴
        changed = [dict(lst[0], modified="20261220000000")]
        c4, seen, s4 = collect.merge(c3, changed, seen, dt.date(2026, 12, 20))
        self.assertEqual(s4["updated"], 1)
        self.assertTrue(c4["items"][0]["updated"])

    def test_archive_and_history_kind(self):
        archive = {}
        items, st = collect.collect_tourapi(tourapi.mock_fetcher(FIX), PROGRAMS, KW, dt.date(2027, 12, 31), {},
                                            start=dt.date(2027, 1, 1), end=dt.date(2027, 12, 31), archive=archive)
        # 키워드와 상관없이 모든 행사가 보관됨
        self.assertEqual((len(archive), st["archived_new"]), (7, 7))
        self.assertEqual(archive["9000004"]["title"], "[목업] 서울 봄꽃 축제")
        self.assertEqual(archive["9000004"]["region"], "서울특별시 종로구")
        # 이미 끝난 행사는 '과거 기록'
        self.assertTrue(all(i["kind"] == "history" for i in items))
        # 다시 보관하면 first_seen 유지, 새로 들어온 건 0
        _, st2 = collect.collect_tourapi(tourapi.mock_fetcher(FIX), PROGRAMS, KW, dt.date(2028, 1, 1), {},
                                         archive=archive)
        self.assertEqual(st2["archived_new"], 0)
        self.assertEqual(archive["9000004"]["first_seen"], "2027-12-31")

    def test_history_kept_longer(self):
        h = {"id": "tourapi:1", "kind": "history", "title": "a", "related": [], "matched": []}
        n = {"id": "tourapi:2", "kind": "new", "title": "b", "related": [], "matched": []}
        c, seen, _ = collect.merge({"items": []}, [h, n], {}, dt.date(2026, 12, 1))
        c, seen, st = collect.merge(c, [], seen, dt.date(2027, 1, 15))   # 45일 뒤
        self.assertEqual([i["id"] for i in c["items"]], ["tourapi:1"])

    def test_main_writes_files(self):
        with tempfile.TemporaryDirectory() as d:
            rc = collect.main(["--mock", str(FIX.parent), "--data-dir", d, "--today", "2026-12-01"])
            self.assertEqual(rc, 0)
            data = json.loads((Path(d) / "candidates.json").read_text(encoding="utf-8"))
            self.assertEqual(len(data["items"]), 5 + 3)   # TourAPI 5 + 뉴스 3
            self.assertTrue((Path(d) / "seen.json").exists())
            self.assertTrue((Path(d) / "cache" / "tourapi_intro.json").exists())
            arch = json.loads((Path(d) / "archive" / "tourapi_events.json").read_text(encoding="utf-8"))
            self.assertEqual(len(arch), 7)


class NaverMockTest(unittest.TestCase):
    def test_collect(self):
        kw = {"naver": {"queries": ["밤밤 페스타", "별빛만찬"], "program_names": True, "recent_days": 7},
              "tourapi": {"heritage_keywords": ["야행"]}, "priority_keywords": ["별빛만찬", "한산한 밤"]}
        search = naver_news.mock_searcher(ROOT / "tests" / "fixtures" / "naver", norm)
        now = dt.datetime(2026, 12, 1, 7, 0, tzinfo=collect.KST)
        items, st = collect.collect_naver(search, PROGRAMS, kw, now)
        by_title = {i["title"]: i for i in items}
        # 7일보다 오래된 기사 제외, 이름 없는 '한산한 해변' 기사 제외
        self.assertEqual(len(items), 3)
        self.assertEqual(st["dropped_name_mismatch"], 1)
        # <b> 태그·엔티티 정리, URL 표기만 다른 같은 기사는 하나로 + 두 검색어 모두 기록
        g = by_title['[목업] 공주 별빛만찬 2027 참가자 모집 "선착순"']
        self.assertEqual(sorted(g["matched"]), ["검색어: 밤밤 페스타", "검색어: 별빛만찬"])
        self.assertEqual(g["related"][0]["id"], "gongju-starlight-dinner")
        self.assertTrue(g["priority"])
        self.assertEqual(g["published"], "2026-11-29")
        h = by_title["[목업] 서천 '한산한 밤' 4회차 참가자 모집"]
        self.assertEqual(h["related"][0]["id"], "seocheon-hansan-night")

    def test_helpers(self):
        self.assertEqual(naver_news.canonical_url("https://www.Example.com/a/?x=1#f"), "example.com/a?x=1")
        self.assertEqual(naver_news.clean("<b>밤</b> &amp; 낮"), "밤 & 낮")
        self.assertIsNone(naver_news.pub_date("이상한 날짜"))


if __name__ == "__main__":
    unittest.main()
