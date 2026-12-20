#!/usr/bin/env python3
"""按 DOI 查找开放获取全文位置（OpenAlex；可选 Unpaywall）。

用法:
    python3 scripts/find_fulltext.py 10.31035/cg2022054
    python3 scripts/find_fulltext.py --seed data/seed.jsonl
    python3 scripts/find_fulltext.py --seed data/seed.jsonl --email you@example.com --json
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from li_clay_db.oa import (  # noqa: E402
    dedupe_locations, extract_dois, normalize_doi, openalex_locations,
    openalex_url, unpaywall_locations, unpaywall_url,
)

UA = "li-clay-db/0.1 (+https://github.com/beici-dev/li-clay-db)"


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def _dois_from_seed(path: Path) -> list[str]:
    dois: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            source = json.loads(line).get("source") or ""
        except json.JSONDecodeError:
            continue
        dois += extract_dois(source)
    return dois


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dois", nargs="*", help="DOI（可多个）")
    ap.add_argument("--seed", type=Path, help="从 seed.jsonl 的 source 字段提取 DOI")
    ap.add_argument("--email", help="Unpaywall 要求的邮箱（不提供则只查 OpenAlex）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args(argv)

    raw = [normalize_doi(d) for d in args.dois]
    if args.seed:
        raw += _dois_from_seed(args.seed)
    dois: list[str] = []
    for doi in raw:
        if doi and doi not in dois:
            dois.append(doi)
    if not dois:
        ap.print_help(sys.stderr)
        return 2

    results = []
    for doi in dois:
        entry: dict = {"doi": doi, "locations": [], "errors": []}
        try:
            entry["locations"] += openalex_locations(_get_json(openalex_url(doi)))
        except Exception as e:  # 网络问题或 DOI 不存在
            entry["errors"].append(f"OpenAlex: {e}")
        if args.email:
            try:
                entry["locations"] += unpaywall_locations(_get_json(unpaywall_url(doi, args.email)))
            except Exception as e:
                entry["errors"].append(f"Unpaywall: {e}")
        entry["locations"] = dedupe_locations(entry["locations"])
        results.append(entry)

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for entry in results:
            print(f"{entry['doi']}: {len(entry['locations'])} 个 OA 位置")
            for loc in entry["locations"]:
                meta = ", ".join(x for x in (loc["version"], loc["license"]) if x) or "?"
                print(f"  [{loc['provider']}] {loc['source'] or '?'} ({meta})")
                if loc["pdf"]:
                    print(f"    pdf     {loc['pdf']}")
                if loc["landing"]:
                    print(f"    landing {loc['landing']}")
            for err in entry["errors"]:
                print(f"  ! {err}", file=sys.stderr)
    return 0 if any(e["locations"] for e in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
