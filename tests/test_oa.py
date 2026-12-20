"""DOI 解析与开放获取位置整理。"""
from __future__ import annotations

import unittest

from li_clay_db.oa import (
    extract_dois, normalize_doi, openalex_locations, openalex_url,
    unpaywall_locations, unpaywall_url,
)


class DoiTest(unittest.TestCase):
    def test_normalize_prefixes(self):
        for raw in ("https://doi.org/10.31035/cg2022054",
                    "http://dx.doi.org/10.31035/cg2022054",
                    "doi:10.31035/cg2022054",
                    " 10.31035/cg2022054 "):
            self.assertEqual(normalize_doi(raw), "10.31035/cg2022054")

    def test_extract_from_url(self):
        self.assertEqual(
            extract_dois("https://essopenarchive.org/doi/pdf/10.1002/essoar.10500817.1"),
            ["10.1002/essoar.10500817.1"],
        )

    def test_extract_trailing_punctuation(self):
        self.assertEqual(extract_dois("见 10.1016/j.gexplo.2020.106552."),
                         ["10.1016/j.gexplo.2020.106552"])

    def test_extract_keeps_balanced_parenthesis(self):
        self.assertEqual(extract_dois("10.1016/S0016-7037(00)00123-4)"),
                         ["10.1016/S0016-7037(00)00123-4"])

    def test_extract_dedup(self):
        self.assertEqual(extract_dois("10.1000/a 10.1000/a"), ["10.1000/a"])


class UrlTest(unittest.TestCase):
    def test_openalex_url_keeps_slash(self):
        self.assertEqual(openalex_url("10.31035/cg2022054"),
                         "https://api.openalex.org/works/https://doi.org/10.31035/cg2022054")

    def test_unpaywall_url_encodes_email(self):
        self.assertIn("email=a%2Bb%40example.com",
                      unpaywall_url("10.31035/cg2022054", "a+b@example.com"))


class OpenAlexTest(unittest.TestCase):
    WORK = {
        "open_access": {"is_oa": True, "oa_status": "gold"},
        "best_oa_location": {
            "is_oa": True, "pdf_url": "https://a.example/x.pdf",
            "landing_page_url": "https://a.example/x", "version": "publishedVersion",
            "license": "cc-by", "source": {"display_name": "Journal A"},
        },
        "locations": [
            {"is_oa": True, "pdf_url": "https://a.example/x.pdf",
             "landing_page_url": "https://a.example/x", "source": {"display_name": "Journal A"}},
            {"is_oa": False, "pdf_url": "https://paywall.example/y.pdf",
             "landing_page_url": "https://paywall.example/y"},
            {"is_oa": True, "landing_page_url": "https://repo.example/z",
             "source": {"display_name": "Repository"}},
        ],
    }

    def test_only_oa_and_deduped(self):
        locs = openalex_locations(self.WORK)
        self.assertEqual([loc["pdf"] or loc["landing"] for loc in locs],
                         ["https://a.example/x.pdf", "https://repo.example/z"])
        self.assertEqual(locs[0]["source"], "Journal A")


class UnpaywallTest(unittest.TestCase):
    WORK = {
        "best_oa_location": {"url_for_pdf": "https://r.example/p.pdf",
                             "url": "https://r.example/p", "host_type": "repository",
                             "version": "acceptedVersion", "license": "cc-by-nc"},
        "oa_locations": [
            {"url_for_pdf": None, "url": "https://r.example/p", "host_type": "repository"},
            {"url_for_pdf": "https://j.example/q.pdf", "url": "https://j.example/q",
             "host_type": "publisher"},
        ],
    }

    def test_locations(self):
        locs = unpaywall_locations(self.WORK)
        self.assertEqual(len(locs), 2)
        self.assertEqual(locs[0]["pdf"], "https://r.example/p.pdf")
        self.assertEqual(locs[1]["source"], "publisher")


if __name__ == "__main__":
    unittest.main()
