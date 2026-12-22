"""li-clay-db 的行为测试。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from li_clay_db import (
    Record, duplicates, li2o_to_li_ppm, li_ppm_to_li2o, load_jsonl, to_csv, validate,
)


class ConversionTest(unittest.TestCase):
    def test_round_trip(self):
        self.assertAlmostEqual(li_ppm_to_li2o(li2o_to_li_ppm(0.18)), 0.18, places=10)

    def test_known(self):
        # 0.10 wt% Li2O ≈ 464.6 ppm Li
        self.assertAlmostEqual(li2o_to_li_ppm(0.10), 464.5, delta=0.2)


class ValidateTest(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(validate(Record(deposit="X", li_ppm=100, source="u")), [])

    def test_missing_source(self):
        self.assertTrue(validate(Record(deposit="X", li_ppm=100)))

    def test_missing_li(self):
        self.assertTrue(validate(Record(deposit="X", source="u")))

    def test_bad_evidence(self):
        self.assertTrue(validate(Record(deposit="X", li_ppm=1, source="u", evidence="rumour")))

    def test_range_order(self):
        self.assertTrue(validate(Record(deposit="X", li_ppm=10, li_ppm_max=5, source="u")))

    def test_negative(self):
        self.assertTrue(validate(Record(deposit="X", li_ppm=-1, source="u")))

    def test_non_finite(self):
        self.assertTrue(validate(Record(deposit="X", li_ppm=float("nan"), source="u")))
        self.assertTrue(validate(Record(deposit="X", li_ppm=float("inf"), source="u")))


class DerivedTest(unittest.TestCase):
    def test_from_li2o(self):
        self.assertAlmostEqual(Record(deposit="X", li2o_wt=0.10).li_ppm_derived(), 464.5, delta=0.2)

    def test_measured_preferred(self):
        self.assertEqual(Record(deposit="X", li_ppm=100, li2o_wt=1.0).li_ppm_derived(), 100)


class IOTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_jsonl_and_csv(self):
        p = self.tmp / "x.jsonl"
        p.write_text('# 注释\n{"deposit": "A", "li_ppm": 10, "source": "u"}\n'
                     '{"deposit": "B", "li2o_wt": 0.5, "source": "u"}\n', encoding="utf-8")
        recs = load_jsonl(p)
        self.assertEqual(len(recs), 2)
        out = to_csv(recs, self.tmp / "out.csv")
        text = out.read_text(encoding="utf-8")
        self.assertIn("li_ppm_derived", text.splitlines()[0])
        self.assertIn("2322.8", text)

    def test_bad_line(self):
        p = self.tmp / "x.jsonl"
        p.write_text('{"deposit": "A", "nope": 1}\n', encoding="utf-8")
        with self.assertRaises(ValueError):
            load_jsonl(p)

    def test_duplicates(self):
        r1 = Record(deposit="A", li_ppm=10, source="u")
        r2 = Record(deposit="A", li_ppm=10, source="u")
        self.assertEqual(duplicates([r1, r2]), ["A"])


class CliTest(unittest.TestCase):
    def test_validate_seed(self):
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[1]
        r = subprocess.run([sys.executable, "-m", "li_clay_db", "validate",
                            str(root / "data" / "seed.jsonl")],
                           capture_output=True, text=True,
                           env={"PYTHONPATH": str(root / "src")}, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("条记录", r.stdout)


if __name__ == "__main__":
    unittest.main()
