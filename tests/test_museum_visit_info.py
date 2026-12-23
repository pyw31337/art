import json
import unittest
from pathlib import Path

from scripts.enrich.museum_visit_info import parse_price


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "museums_visit.json"
EXPECTED = {
    "nga": 0.0,
    "si_saam": 0.0,
    "si_npg": 0.0,
    "si_cooper": 18.0,
    "si_hirshhorn": 0.0,
    "si_nmaahc": 0.0,
    "si_nmah": 0.0,
    "si_african": 0.0,
}


class MuseumVisitInfoTests(unittest.TestCase):
    def test_free_admission_requires_explicit_page_text(self):
        self.assertEqual(parse_price("nga", "Admission is always free."), 0.0)
        self.assertEqual(parse_price("nga", "Free timed-entry passes are available."), 0.0)
        self.assertIsNone(parse_price("nga", "Opening hours and visitor information."))
        self.assertEqual(
            parse_price(
                "louvre_paris",
                "Standard admission €14. Free admission on the first Sunday.",
            ),
            14.0,
        )

    def test_cooper_hewitt_fee_is_parsed_instead_of_forced_free(self):
        self.assertEqual(parse_price("si_cooper", "Adults $18 Seniors $12"), 18.0)
        page = ("Admission Buy Online/Buy at Door Adults $18 Seniors (62 & above) $12 Visitors with Disabilities $6 "
                "Students (with ID) $6 18 & under Free Guest of Cooper Hewitt Member $9 tickets")
        self.assertEqual(parse_price("si_cooper", page), 18.0)
        self.assertIsNone(parse_price("si_cooper", "Opening hours and visitor information."))

    def test_first_adult_price_wins_over_later_tables(self):
        page = "General Adult $32 Seniors (65+) $26 Children Free Chicago Adult $20 Seniors $14 Fast Pass Adult $40"
        self.assertEqual(parse_price("aic", page), 32.0)

    def test_eight_venues_have_officially_sourced_admission_values(self):
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
        self.assertEqual(set(EXPECTED), set(data) & set(EXPECTED))
        for venue, expected_amount in EXPECTED.items():
            with self.subTest(venue=venue):
                record = data[venue]
                self.assertEqual(record["admission_amount"], expected_amount)
                self.assertEqual(record["admission_currency"], "USD")
                self.assertEqual(record["visit_source"], record["visit"])
                self.assertTrue(record["visit"].startswith("https://"))
                # 확인 날짜는 수집할 때마다 바뀐다 — 형식과 하한만 본다
                self.assertRegex(record["visit_checked_at"], r"^\d{4}-\d{2}-\d{2}$")
                self.assertGreaterEqual(record["visit_checked_at"], "2026-12-18")


if __name__ == "__main__":
    unittest.main()
