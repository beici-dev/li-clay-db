"""DOI 与开放获取位置解析：纯函数，便于测试；网络请求留在脚本里。"""
from __future__ import annotations

import re
import urllib.parse

_DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")


def _clean_doi(doi: str) -> str:
    doi = doi.rstrip(".,;:")
    while doi.endswith(")") and doi.count(")") > doi.count("("):
        doi = doi[:-1]
    return doi


def normalize_doi(value: str) -> str:
    """去掉 https://doi.org/、doi: 前缀和标点尾巴。"""
    v = value.strip()
    v = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", v, flags=re.I)
    return _clean_doi(v.strip())


def extract_dois(text: str) -> list[str]:
    """从任意文本（URL、引文、seed 行）里提取去重后的 DOI。"""
    seen: set[str] = set()
    out: list[str] = []
    for m in _DOI_RE.finditer(text):
        doi = _clean_doi(m.group(0))
        if doi and doi not in seen:
            seen.add(doi)
            out.append(doi)
    return out


def openalex_url(doi: str) -> str:
    """OpenAlex works API（无需 key）。"""
    return ("https://api.openalex.org/works/https://doi.org/"
            + urllib.parse.quote(normalize_doi(doi), safe="/"))


def unpaywall_url(doi: str, email: str) -> str:
    """Unpaywall API（必须带邮箱，由调用者提供）。"""
    return ("https://api.unpaywall.org/v2/"
            + urllib.parse.quote(normalize_doi(doi), safe="/")
            + "?email=" + urllib.parse.quote(email))


def dedupe_locations(locations: list[dict]) -> list[dict]:
    """按 PDF/landing URL 去重；任一 URL 已见过即视为同一位置。"""
    seen: set[str] = set()
    out: list[dict] = []
    for loc in locations:
        urls = {u for u in (loc.get("pdf"), loc.get("landing")) if u}
        if not urls or urls & seen:
            continue
        seen |= urls
        out.append(loc)
    return out


def openalex_locations(work: dict) -> list[dict]:
    """从 OpenAlex work JSON 里挑出 OA 的 PDF/落地页位置。"""
    out: list[dict] = []
    for loc in [work.get("best_oa_location"), work.get("primary_location")] + (work.get("locations") or []):
        if not loc or not loc.get("is_oa"):
            continue
        pdf = loc.get("pdf_url") or ""
        landing = loc.get("landing_page_url") or ""
        if not (pdf or landing):
            continue
        out.append({
            "provider": "openalex",
            "source": (loc.get("source") or {}).get("display_name") or "",
            "pdf": pdf,
            "landing": landing,
            "version": loc.get("version") or "",
            "license": loc.get("license") or "",
        })
    return dedupe_locations(out)


def unpaywall_locations(work: dict) -> list[dict]:
    """从 Unpaywall JSON 里挑出 OA 的 PDF/落地页位置。"""
    out: list[dict] = []
    for loc in [work.get("best_oa_location")] + (work.get("oa_locations") or []):
        if not loc:
            continue
        pdf = loc.get("url_for_pdf") or ""
        landing = loc.get("url") or loc.get("url_for_landing_page") or ""
        if not (pdf or landing):
            continue
        out.append({
            "provider": "unpaywall",
            "source": loc.get("host_type") or "",
            "pdf": pdf,
            "landing": landing,
            "version": loc.get("version") or "",
            "license": loc.get("license") or "",
        })
    return dedupe_locations(out)
