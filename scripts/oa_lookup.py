#!/usr/bin/env python3
"""按 DOI 查开放获取全文位置（OpenAlex，无需 key）。

用法:
    python3 scripts/oa_lookup.py 10.31035/cg2022054 [更多 DOI...]
"""
from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request


def lookup(doi: str) -> dict:
    url = ("https://api.openalex.org/works/https://doi.org/"
           + urllib.parse.quote(doi, safe="/"))
    with urllib.request.urlopen(url, timeout=30) as r:
        work = json.load(r)
    oa = work.get("open_access") or {}
    locations = []
    for loc in work.get("locations") or []:
        if loc.get("is_oa") and (loc.get("pdf_url") or loc.get("landing_page_url")):
            locations.append({
                "pdf": loc.get("pdf_url"),
                "landing": loc.get("landing_page_url"),
                "source": (loc.get("source") or {}).get("display_name"),
            })
    return {"doi": doi, "is_oa": oa.get("is_oa"), "status": oa.get("oa_status"),
            "locations": locations}


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    for doi in argv:
        try:
            info = lookup(doi)
        except Exception as e:  # 网络问题或 DOI 不存在
            print(f"{doi}: 查询失败（{e}）")
            continue
        print(f"{doi}: OA={info['is_oa']} ({info['status']})")
        for loc in info["locations"][:5]:
            print(f"  - {loc['source'] or '?'}: pdf={loc['pdf']} landing={loc['landing']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
