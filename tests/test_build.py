import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build  # noqa: E402

D = dt.date


def prog(*editions, **kw):
    base = {"id": "t", "name": "테스트", "category": "meal", "region": {"sido": "충남"},
            "editions": list(editions)}
    base.update(kw)
    return base


class NthWeekdayTest(unittest.TestCase):
    def test_second_saturday(self):
        # 2026-09-12 = 9월 둘째 토요일 → 2027-09-11
        self.assertEqual(build.same_nth_weekday(D(2026, 9, 12), 2027), D(2027, 9, 11))

    def test_fifth_falls_back_to_last(self):
        # 2026-05-30 = 5월 다섯째 토요일, 2027년 5월엔 토요일이 다섯 번 → 2027-05-29
        self.assertEqual(build.same_nth_weekday(D(2026, 5, 30), 2027), D(2027, 5, 29))
        # 2026-08-29 = 8월 다섯째 토요일, 2027년 8월 토요일은 4번 → 마지막 토요일 2027-08-28
        self.assertEqual(build.same_nth_weekday(D(2026, 8, 29), 2027), D(2027, 8, 28))

    def test_month_edges_keep_date(self):
        self.assertEqual(build.shift_date(D(2026, 9, 1), 2027), D(2027, 9, 1))
        self.assertEqual(build.shift_date(D(2026, 12, 31), 2027), D(2027, 12, 31))

    def test_short_event_on_first_uses_weekday(self):
        # 밤밤 페스타 강릉 2026-08-01(첫째 토) 하루짜리 → 2027-08-07(첫째 토)
        p = prog({"year": 2026, "sessions": [{"start": D(2026, 8, 1)}]})
        self.assertEqual(build.predict(p, D(2026, 12, 1))["sessions"][0]["start"], D(2027, 8, 7))
        # 워케이션 9/1~12/12 같은 시즌은 9/1 유지
        p = prog({"year": 2026, "sessions": [{"start": D(2026, 9, 1), "end": D(2026, 9, 30)}]})
        self.assertEqual(build.predict(p, D(2026, 12, 1))["sessions"][0]["start"], D(2027, 9, 1))


class PredictTest(unittest.TestCase):
    def test_one_year_is_medium(self):
        p = prog({"year": 2026, "sessions": [{"start": D(2026, 9, 11), "end": D(2026, 9, 12)}]})
        r = build.predict(p, D(2026, 12, 1))
        self.assertEqual(r["year"], 2027)
        self.assertEqual(r["confidence"], "보통")
        self.assertEqual(r["sessions"][0]["start"], D(2027, 9, 10))
        self.assertEqual(r["sessions"][0]["end"], D(2027, 9, 11))
        self.assertIn("2026-09-11 개최 기준", r["basis"])

    def test_two_similar_years_is_high(self):
        p = prog({"year": 2025, "sessions": [{"start": D(2025, 6, 28)}]},
                 {"year": 2026, "sessions": [{"start": D(2026, 7, 18)}]})
        r = build.predict(p, D(2026, 12, 1))
        self.assertEqual(r["confidence"], "높음")

    def test_two_far_years_is_medium(self):
        p = prog({"year": 2025, "sessions": [{"start": D(2025, 3, 1)}]},
                 {"year": 2026, "sessions": [{"start": D(2026, 9, 12)}]})
        self.assertEqual(build.predict(p, D(2026, 12, 1))["confidence"], "보통")

    def test_approx_only_is_low_and_month_range(self):
        p = prog({"year": 2026, "sessions": [{"approx": "2026-10"}]})
        r = build.predict(p, D(2026, 12, 1))
        self.assertEqual(r["confidence"], "낮음")
        self.assertEqual(r["sessions"][0]["start"], D(2027, 10, 1))
        self.assertEqual(r["sessions"][0]["end"], D(2027, 10, 31))

    def test_no_prediction_when_upcoming_exists(self):
        p = prog({"year": 2026, "sessions": [{"start": D(2026, 7, 25), "end": D(2026, 12, 31)}]})
        self.assertIsNone(build.predict(p, D(2026, 12, 1)))

    def test_rolls_forward_when_stale(self):
        p = prog({"year": 2025, "sessions": [{"start": D(2025, 6, 13), "end": D(2025, 6, 15)}]})
        r = build.predict(p, D(2026, 12, 1))
        self.assertEqual(r["year"], 2027)
        self.assertIn("2026년 실적 없음", r["basis"])

    def test_open_end_blocks_prediction(self):
        p = prog({"year": 2026, "sessions": [{"start": D(2026, 7, 3), "open_end": True}]})
        self.assertIsNone(build.predict(p, D(2026, 12, 1)))

    def test_end_approx(self):
        # 6/5(첫째 금) 시작, 11월까지 → 2027-06-04 ~ 2027-11-30
        p = prog({"year": 2026, "sessions": [{"start": D(2026, 6, 5), "end_approx": "2026-11"}]})
        r = build.predict(p, D(2026, 12, 1))
        s = r["sessions"][0]
        self.assertEqual((s["start"], s["end"], s["end_exact"]), (D(2027, 6, 4), D(2027, 11, 30), False))

    def test_mixed_exact_and_approx_sessions(self):
        # 1차 6/20 확정 + 2차 10월 예정 → 2027 예상에 둘 다
        p = prog({"year": 2026, "sessions": [{"start": D(2026, 6, 20)}, {"approx": "2026-10"}]})
        r = build.predict(p, D(2026, 12, 1))
        self.assertEqual(r["confidence"], "보통")
        self.assertEqual(r["sessions"][0]["start"], D(2027, 6, 19))
        self.assertEqual((r["sessions"][1]["start"], r["sessions"][1]["start_exact"]), (D(2027, 10, 1), False))

    def test_permanent(self):
        self.assertIsNone(build.predict(prog(permanent=True), D(2026, 12, 1)))

    def test_canceled_edition_ignored(self):
        p = prog({"year": 2025, "sessions": [{"start": D(2025, 9, 13)}]},
                 {"year": 2026, "canceled": True, "sessions": [{"start": D(2026, 9, 12)}]})
        r = build.predict(p, D(2026, 12, 1))
        self.assertEqual(r["year"], 2027)


class ValidateTest(unittest.TestCase):
    def test_ok(self):
        p = prog({"year": 2026, "sessions": [{"start": D(2026, 9, 11)}]}, price=100000)
        self.assertEqual(build.validate([p]), [])

    def test_errors(self):
        p = prog({"year": 2026, "sessions": [{"start": D(2025, 9, 11), "end": D(2025, 9, 1)}]},
                 price="10만원", sponsr="오타")
        errs = "\n".join(build.validate([p]))
        self.assertIn("sponsr", errs)
        self.assertIn("price", errs)
        self.assertIn("end 가 start 보다", errs)
        self.assertIn("연도", errs)

    def test_session_needs_start_or_approx(self):
        p = prog({"year": 2026, "sessions": [{"place": "어딘가"}]})
        self.assertTrue(any("approx" in e for e in build.validate([p])))


class DistanceAndIcsTest(unittest.TestCase):
    def test_haversine(self):
        # 서울시청(37.5663, 126.9779) – 부산시청(35.1798, 129.0750) 직선거리 약 325km
        km = build.haversine_km((37.5663, 126.9779), (35.1798, 129.0750))
        self.assertTrue(320 < km < 330, km)

    def test_fold_keeps_utf8(self):
        line = "SUMMARY:" + "밤" * 60
        for part in build._fold(line):
            self.assertLessEqual(len(part.encode("utf-8")), 75)
        self.assertEqual("".join(x[1:] if i else x for i, x in enumerate(build._fold(line))), line)


if __name__ == "__main__":
    unittest.main()
