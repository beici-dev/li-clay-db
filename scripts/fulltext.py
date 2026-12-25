#!/usr/bin/env python3
"""抓取开放获取全文（PDF/HTML），缓存并抽取 Li 数值候选。

只产出候选：每条带行号与原文上下文，人工核验后再写入 seed.jsonl。

用法:
    python3 scripts/fulltext.py https://example.org/paper.pdf
    python3 scripts/fulltext.py 10.31035/cg2022054
    python3 scripts/fulltext.py --resolver scihub-cli 10.31035/cg2022054
    python3 scripts/fulltext.py --out data/fulltext paper.pdf
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from li_clay_db.fulltext import Candidate, extract_li_candidates, extract_text  # noqa: E402
from li_clay_db.oa import extract_dois, normalize_doi, openalex_locations, openalex_url  # noqa: E402
from li_clay_db.resolvers import fetch_with_scihub_cli  # noqa: E402

UA = "li-clay-db/0.1 (+https://github.com/beici-dev/li-clay-db)"


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def _fetch(url: str) -> tuple[bytes, str, str]:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/pdf,text/html;q=0.9,*/*;q=0.8",
    })
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read(), resp.headers.get_content_type(), resp.geturl()


def _resolve_doi(doi: str) -> str:
    """DOI -> OpenAlex 给出的第一个 OA 链接（优先 PDF）。"""
    locations = openalex_locations(_get_json(openalex_url(doi)))
    for loc in locations:
        if loc["pdf"]:
            return loc["pdf"]
    for loc in locations:
        if loc["landing"]:
            return loc["landing"]
    raise RuntimeError(f"{doi}: OpenAlex 没有开放获取全文位置（先用 find_fulltext.py 看看）")


def _slug(source: str) -> str:
    dois = extract_dois(source)
    if dois:
        return re.sub(r"[^A-Za-z0-9._-]+", "_", dois[0])
    if source.startswith(("http://", "https://")):
        parts = urllib.parse.urlsplit(source)
        base = re.sub(r"[^A-Za-z0-9._-]+", "-", (parts.netloc + parts.path).strip("/"))
        digest = hashlib.sha1(source.encode("utf-8")).hexdigest()[:8]
        return f"{base}-{digest}"[-80:]
    return re.sub(r"[^A-Za-z0-9._-]+", "-", Path(source).stem) or "fulltext"


def _fmt_value(c: Candidate) -> str:
    if c.value_max is not None:
        return f"{c.value:g}-{c.value_max:g} {c.unit}"
    return f"{c.value:g} {c.unit}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("targets", nargs="+", help="URL、DOI 或本地文件（PDF/HTML/TXT）")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "fulltext",
                    help="缓存目录（默认 data/fulltext/）")
    ap.add_argument("--no-scan", action="store_true", help="只保存全文，不抽取 Li 候选")
    ap.add_argument("--max", type=int, default=25, help="每个来源最多显示多少条候选")
    ap.add_argument("--resolver", choices=("openalex", "scihub-cli"), default="openalex",
                    help="DOI 的解析方式（默认 openalex；scihub-cli 调用外部 scihub-cli）")
    ap.add_argument("--scihub-cmd", help="scihub-cli 可执行文件或命令（默认取 SCIHUB_CLI 或 scihub-cli）")
    ap.add_argument("--email", help="传给 scihub-cli 的 Unpaywall 邮箱（可选）")
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)

    failed = 0
    for target in args.targets:
        resolver_meta: dict = {}
        try:
            if target.startswith(("http://", "https://")):
                data, ctype, final_url = _fetch(target)
                resolver_name = "direct"
            elif Path(target).exists():
                data = Path(target).read_bytes()
                ctype, final_url = "", str(Path(target).resolve())
                resolver_name = "direct"
            elif args.resolver == "scihub-cli":
                fetched = fetch_with_scihub_cli(
                    normalize_doi(target), cmd=args.scihub_cmd, email=args.email)
                data, ctype, final_url = fetched.data, fetched.content_type, fetched.url
                resolver_name = "scihub-cli"
                resolver_meta = fetched.meta
            else:
                final_url = _resolve_doi(normalize_doi(target))
                data, ctype, final_url = _fetch(final_url)
                resolver_name = "openalex"
        except Exception as e:
            print(f"[失败] {target}: {e}", file=sys.stderr)
            failed += 1
            continue

        try:
            text = extract_text(data, ctype)
        except Exception as e:
            print(f"[失败] {target}: {e}", file=sys.stderr)
            failed += 1
            continue
        if not text.strip():
            print(f"[空] {target}: 没提取到文本（可能是扫描版 PDF）", file=sys.stderr)
            failed += 1
            continue

        slug = _slug(final_url)
        txt_path = args.out / f"{slug}.txt"
        txt_path.write_text(text, encoding="utf-8")
        candidates = [] if args.no_scan else extract_li_candidates(text)
        meta = {
            "target": target,
            "url": final_url,
            "resolver": resolver_name,
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sha256": hashlib.sha256(data).hexdigest(),
            "content_type": ctype,
            "bytes": len(data),
            "text_chars": len(text),
            "candidates": len(candidates),
        }
        meta.update(resolver_meta)
        (args.out / f"{slug}.meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        print(f"[ok] {txt_path}  ({len(text):,} 字符，{len(candidates)} 条 Li 候选)  {final_url}")
        last_context = None
        for c in candidates[:args.max]:
            print(f"  L{c.line_no:<5} {c.kind:<22} {_fmt_value(c)}")
            if c.context != last_context:
                print(f"           {c.context}")
                last_context = c.context
        if len(candidates) > args.max:
            print(f"  ... 还有 {len(candidates) - args.max} 条候选，见 {txt_path}")

    if not args.no_scan:
        print("# 核验后把确认的数字写进 data/seed.jsonl（标 evidence），再运行 validate")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
