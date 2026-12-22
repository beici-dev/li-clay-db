"""fulltext 模块：HTML 文本化、PDF 错误路径与 Li 候选抽取。"""
from __future__ import annotations

import unittest
from unittest import mock

from li_clay_db.fulltext import (
    extract_li_candidates, extract_text, html_to_text, normalize, pdf_to_text,
)


class HtmlTest(unittest.TestCase):
    def test_blocks_and_entities(self):
        text = html_to_text(
            "<html><head><style>p{color:red}</style></head><body>"
            "<p>Li2O&nbsp;0.18 wt%</p><script>alert(1)</script><p>Li 2,900 ppm</p>"
            "</body></html>"
        )
        self.assertIn("Li2O 0.18 wt%", text)
        self.assertIn("Li 2,900 ppm", text)
        self.assertNotIn("alert", text)
        self.assertNotIn("color", text)

    def test_table_cells(self):
        text = html_to_text("<table><tr><td>Li2O</td><td>0.18</td></tr></table>")
        self.assertIn("Li2O\t0.18", text)

    def test_entities_decode(self):
        self.assertIn("Li < 100 ppm", html_to_text("<p>Li &lt; 100 ppm</p>"))


class ExtractTextTest(unittest.TestCase):
    def test_html_bytes(self):
        text = extract_text(b"<p>Li 100 ppm</p>", "text/html; charset=utf-8")
        self.assertEqual(text, "Li 100 ppm")

    def test_plain_bytes(self):
        self.assertEqual(extract_text(b"Li 100 ppm", "text/plain"), "Li 100 ppm")

    def test_pdf_without_pdftotext(self):
        with mock.patch("li_clay_db.fulltext.shutil.which", return_value=None):
            with self.assertRaises(RuntimeError):
                pdf_to_text(b"%PDF-1.4")

    def test_unknown_charset_falls_back(self):
        self.assertIn("Li 100 ppm", extract_text(b"Li 100 ppm", "text/plain; charset=not-a-codec"))


class NormalizeTest(unittest.TestCase):
    def test_subscript_and_dashes(self):
        self.assertEqual(normalize("Li₂O 0.10–0.45％"), "Li2O 0.10-0.45%")


class CandidateTest(unittest.TestCase):
    @staticmethod
    def kinds(text):
        return [(c.kind, c.value, c.value_max) for c in extract_li_candidates(text)]

    def test_li2o_percent(self):
        self.assertIn(("li2o_wt", 0.18, None), self.kinds("Li2O 平均品位 0.18 wt%"))

    def test_fullwidth_percent_and_subscript(self):
        self.assertIn(("li2o_wt", 0.1, None), self.kinds("Li₂O 0.10％"))

    def test_range_with_zhi(self):
        self.assertIn(("li_ppm", 100.0, 500.0), self.kinds("Li 100至500 ppm"))

    def test_ppb_unit(self):
        self.assertIn(("li_ppb", 500.0, None), self.kinds("Li 500 ppb"))

    def test_label_digit_is_not_a_value(self):
        self.assertEqual(self.kinds("Li2O"), [])

    def test_li_ppm_with_comma(self):
        kinds = self.kinds("Li 浓度为 2,900 ppm")
        self.assertIn(("li_ppm", 2900.0, None), kinds)
        self.assertNotIn(("li_ppm", 900.0, None), kinds)

    def test_range(self):
        self.assertIn(("li_ppm", 29.8, 6790.0), self.kinds("全岩 Li 范围 29.8–6,790 ppm"))

    def test_number_before_label(self):
        self.assertIn(("li2o_wt", 0.18, None), self.kinds("0.18 wt% Li2O"))

    def test_ambiguous_percent(self):
        self.assertIn(("li_percent_ambiguous", 0.29, None), self.kinds("Li 0.29%"))

    def test_other_oxide_not_attributed(self):
        kinds = self.kinds("Li2O 0.18 wt%，Al2O3 23.1 wt%")
        self.assertNotIn(("li2o_wt", 23.1, None), kinds)

    def test_lithium_word_ignored(self):
        self.assertEqual(self.kinds("Lithium is a light element."), [])

    def test_li_without_unit_ignored(self):
        self.assertEqual(self.kinds("Li 2021"), [])

    def test_unitless_table_value(self):
        self.assertIn(("li2o_unitless", 0.18, None), self.kinds("Li2O\t0.18"))

    def test_semicolon_separates_clauses(self):
        kinds = self.kinds("Li2O = 1.2 wt%; Li = 500 ppm")
        self.assertIn(("li2o_wt", 1.2, None), kinds)
        self.assertIn(("li_ppm", 500.0, None), kinds)

    def test_dedup_same_line(self):
        cands = extract_li_candidates("Li 100 ppm; Li 100 ppm")
        self.assertEqual(len([c for c in cands if c.kind == "li_ppm"]), 1)

    def test_context_and_line_no(self):
        cands = extract_li_candidates("前言\nLi2O 0.18 wt%\n结尾")
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0].line_no, 2)
        self.assertIn("0.18", cands[0].context)


if __name__ == "__main__":
    unittest.main()
