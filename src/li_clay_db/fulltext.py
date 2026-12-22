"""全文文本化与 Li 数值候选抽取。

原则：只产出候选，不自动入库；每条候选带行号和原文上下文，人工核验后才写进 seed.jsonl。
PDF 解析依赖 poppler 的 pdftotext。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from html.parser import HTMLParser


# ---------- HTML -> 纯文本 ----------

class _TextExtractor(HTMLParser):
    """忽略脚本/样式，块级元素换行，表格单元用制表符分隔。"""

    SKIP = {"script", "style", "noscript", "svg", "head"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
             "table", "section", "article", "pre", "blockquote", "ul", "ol", "dl", "dt", "dd"}
    CELL = {"td", "th"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in self.SKIP:
            self._skip_depth += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag in self.CELL:
            self.parts.append("\t")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    """HTML -> 保留段落与表格结构的纯文本。"""
    parser = _TextExtractor()
    parser.feed(markup)
    parser.close()
    lines: list[str] = []
    for line in "".join(parser.parts).splitlines():
        line = re.sub(r"[ \u00a0]+", " ", line)
        line = re.sub(r"\t+", "\t", line).strip()
        if line or (lines and lines[-1]):
            lines.append(line)
    return "\n".join(lines).strip()


# ---------- PDF/HTML -> 纯文本 ----------

def pdf_to_text(data: bytes) -> str:
    """PDF 字节 -> 文本；依赖 pdftotext（poppler-utils）。"""
    exe = shutil.which("pdftotext")
    if exe is None:
        raise RuntimeError("解析 PDF 需要 poppler 的 pdftotext；请先安装，或改用 HTML/文本来源")
    with tempfile.NamedTemporaryFile(suffix=".pdf") as fh:
        fh.write(data)
        fh.flush()
        try:
            proc = subprocess.run([exe, "-layout", "-enc", "UTF-8", fh.name, "-"],
                                  capture_output=True, timeout=120)
        except (subprocess.TimeoutExpired, OSError) as e:
            raise RuntimeError(f"pdftotext 执行失败：{e}") from e
    if proc.returncode != 0:
        msg = proc.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"pdftotext 失败：{msg or proc.returncode}")
    return proc.stdout.decode("utf-8", "replace")


def extract_text(data: bytes, content_type: str = "") -> str:
    """按内容与 Content-Type 判断 PDF/HTML/纯文本，统一转成文本。"""
    ct = (content_type or "").lower()
    if data[:5] == b"%PDF-" or "pdf" in ct:
        return pdf_to_text(data)
    charset = "utf-8"
    m = re.search(r"charset=([\w-]+)", ct)
    if m:
        charset = m.group(1)
    try:
        text = data.decode(charset, "replace")
    except LookupError:
        text = data.decode("utf-8", "replace")
    if "html" in ct or re.search(r"<(?:!doctype|html|head|body|p|div)\b", text[:2000], re.I):
        return html_to_text(text)
    return text


# ---------- Li 数值候选 ----------

_TRANSLATE = str.maketrans({
    "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4",
    "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9",
    "％": "%", "～": "~", "－": "-", "−": "-", "–": "-", "—": "-", "\u00a0": " ",
})


def normalize(text: str) -> str:
    """统一下标、全角符号与各类连字符，便于匹配（仅用于匹配，不用于展示）。"""
    return text.translate(_TRANSLATE)


_NUM = r"\d[\d,]*(?:\.\d+)?"
_RANGE_SEP = r"\s*(?:-|~|to\b|至)\s*"
_PCT = r"(?:wt\.?\s*%|%)"
_PPM = r"(?:ppm|mg/kg|[μµu]g/g|g/t|(?:[×x]\s*)?10\s*\^?\s*-\s*6)"
_PPB = r"(?:ppb|[μµu]g/kg|ng/g)"
_VALUE_RE = re.compile(
    rf"(?<![\d.,])(?:(?P<lo>{_NUM}){_RANGE_SEP})?(?P<hi>{_NUM})\s*(?P<unit>{_PCT}|{_PPM}|{_PPB})"
)
_BARE_RE = re.compile(rf"(?<![\d.,])(?P<num>{_NUM})(?![\d.])")
_LI_RE = re.compile(r"\bLi2O\b|\bLi\b")
_OXIDE_LABELS = re.compile(r"\b(?:SiO2|TiO2|Al2O3|Fe2O3|FeO|MgO|CaO|Na2O|K2O|MnO|P2O5|LOI)\b")
_CLAUSE_BOUNDARY = re.compile(r"[;；。]|\band\b|\t")

_PPM_UNITS = {"ppm", "mg/kg", "μg/g", "µg/g", "ug/g", "g/t"}
_PPB_UNITS = {"ppb", "μg/kg", "µg/kg", "ug/kg", "ng/g"}


@dataclass(frozen=True)
class Candidate:
    """一个待人工核验的 Li 数值。"""

    line_no: int
    kind: str            # li_ppm / li2o_wt / li_percent_ambiguous / ...
    value: float
    value_max: float | None
    unit: str
    context: str

    @property
    def is_range(self) -> bool:
        return self.value_max is not None


def _unit_category(unit: str) -> str:
    u = re.sub(r"\s+", "", unit).lower().replace("^", "")
    if "%" in u:
        return "percent"
    if u in _PPM_UNITS or u.endswith("10-6"):
        return "ppm"
    if u in _PPB_UNITS:
        return "ppb"
    return "other"


def _kind(label: str, category: str) -> str:
    if label == "Li2O":
        return {"percent": "li2o_wt", "ppm": "li2o_ppm", "ppb": "li2o_ppb"}.get(category, "li2o_other")
    return {"percent": "li_percent_ambiguous", "ppm": "li_ppm", "ppb": "li_ppb"}.get(category, "li_other")


def _to_float(value: str) -> float:
    return float(value.replace(",", ""))


def _distance(a0: int, a1: int, b0: int, b1: int) -> int:
    if a1 <= b0:
        return b0 - a1
    if b1 <= a0:
        return a0 - b1
    return 0


def _nearest(tokens: list[tuple[int, int, str]], start: int, end: int, line: str):
    """按距离找最近的 Li/Li2O 标签；跨分句（; 。 and 制表符）的标签降权。"""
    best = None
    best_d = None
    for t0, t1, label in tokens:
        d = _distance(t0, t1, start, end)
        if d and _CLAUSE_BOUNDARY.search(_between(line, (t0, t1), (start, end))):
            d += 1000
        if best_d is None or d < best_d:
            best, best_d = (t0, t1, label), d
    return best


def _between(line: str, token: tuple[int, int], value: tuple[int, int]) -> str:
    t0, t1 = token
    v0, v1 = value
    if t1 <= v0:
        return line[t1:v0]
    if v1 <= t0:
        return line[v1:t0]
    return ""


def _clip(line: str, start: int, end: int, width: int) -> str:
    if len(line) <= width:
        return line.strip()
    span = max(1, end - start)
    left = max(0, start - (width - span) // 2)
    right = min(len(line), left + width)
    left = max(0, right - width)
    snippet = line[left:right].strip()
    return ("…" if left else "") + snippet + ("…" if right < len(line) else "")


def extract_li_candidates(text: str, max_context: int = 200,
                          max_distance: int = 80) -> list[Candidate]:
    """从全文中抽取 Li/Li2O 相关的数值候选（不做单位换算，不生成记录）。

    候选只是提示：带单位、离 Li 标签足够近、且中间没有别的氧化物标签才会入选。
    """
    out: dict[tuple, Candidate] = {}
    for line_no, raw in enumerate(text.splitlines(), 1):
        line = normalize(raw)
        tokens = [(m.start(), m.end(), m.group()) for m in _LI_RE.finditer(line)]
        if not tokens:
            continue
        taken: list[tuple[int, int]] = []
        for m in _VALUE_RE.finditer(line):
            start = m.start("lo") if m.group("lo") else m.start("hi")
            end = m.end()
            token = _nearest(tokens, start, end, line)
            if token is None:
                continue
            t0, t1, label = token
            if _distance(t0, t1, start, end) > max_distance:
                continue
            if _OXIDE_LABELS.search(_between(line, (t0, t1), (start, end))):
                continue
            lo, hi = m.group("lo"), m.group("hi")
            unit_raw = m.group("unit")
            cand = Candidate(
                line_no=line_no,
                kind=_kind(label, _unit_category(unit_raw)),
                value=_to_float(lo if lo else hi),
                value_max=_to_float(hi) if lo else None,
                unit=re.sub(r"\s+", "", unit_raw),
                context=_clip(raw, start, end, max_context),
            )
            out.setdefault((cand.line_no, cand.kind, cand.value, cand.value_max), cand)
            taken.append((start, end))
        for m in _BARE_RE.finditer(line):
            start, end = m.start(), m.end()
            if any(s < end and start < e for s, e in taken):
                continue
            token = _nearest(tokens, start, end, line)
            if token is None:
                continue
            t0, t1, label = token
            if not (end <= t0 or start >= t1):
                continue  # 数字就在 Li/Li2O 标签内部（例如 Li2O 的 2）
            if label != "Li2O" or _distance(t0, t1, start, end) > 10:
                continue
            if _OXIDE_LABELS.search(_between(line, (t0, t1), (start, end))):
                continue
            cand = Candidate(
                line_no=line_no,
                kind="li2o_unitless",
                value=_to_float(m.group("num")),
                value_max=None,
                unit="unitless",
                context=_clip(raw, start, end, max_context),
            )
            out.setdefault((cand.line_no, cand.kind, cand.value, cand.value_max), cand)
    return sorted(out.values(), key=lambda c: (c.line_no, c.kind, c.value))
