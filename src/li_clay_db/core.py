"""li-clay-db：碳酸盐黏土型锂矿的文献数据核心。

原则：每一行都有来源，派生值有标记，单位显式换算。
"""
from __future__ import annotations

import csv
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

M_LI = 6.941
M_O = 15.999
M_LI2O = 2 * M_LI + M_O
LI_IN_LI2O = 2 * M_LI / M_LI2O  # 0.4645

EVIDENCE = ("abstract", "table", "figure", "report", "unverified")


def li2o_to_li_ppm(li2o_wt: float) -> float:
    """Li2O wt% -> Li ppm（元素）。"""
    return li2o_wt * LI_IN_LI2O * 1e4


def li_ppm_to_li2o(li_ppm: float) -> float:
    """Li ppm（元素）-> Li2O wt%。"""
    return li_ppm / 1e4 / LI_IN_LI2O


@dataclass
class Record:
    deposit: str
    region: str = ""
    country: str = ""
    material: str = "clay"
    li_ppm: float | None = None
    li_ppm_max: float | None = None
    li2o_wt: float | None = None
    method: str = ""
    evidence: str = "abstract"
    source: str = ""
    notes: str = ""

    def li_ppm_derived(self) -> float | None:
        """优先用实测 Li ppm，否则从 Li2O 换算。"""
        if self.li_ppm is not None:
            return self.li_ppm
        if self.li2o_wt is not None:
            return li2o_to_li_ppm(self.li2o_wt)
        return None


def validate(record: Record) -> list[str]:
    errors: list[str] = []
    if not record.deposit:
        errors.append("缺少 deposit")
    if not record.source:
        errors.append("缺少 source（DOI 或 URL）")
    if record.evidence not in EVIDENCE:
        errors.append(f"evidence 必须是 {EVIDENCE}")
    if record.li_ppm is None and record.li2o_wt is None:
        errors.append("至少要有一个 Li 值")
    for name in ("li_ppm", "li_ppm_max", "li2o_wt"):
        v = getattr(record, name)
        if v is not None and (not math.isfinite(v) or v <= 0):
            errors.append(f"{name} 必须为正的有限数")
    if (record.li_ppm is not None and record.li_ppm_max is not None
            and record.li_ppm_max < record.li_ppm):
        errors.append("li_ppm_max 小于 li_ppm")
    return errors


def load_jsonl(path: str | Path) -> list[Record]:
    records = []
    for i, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            records.append(Record(**json.loads(line)))
        except (json.JSONDecodeError, TypeError) as e:
            raise ValueError(f"第 {i} 行：{e}") from e
    return records


FIELDS = ["deposit", "region", "country", "material", "li_ppm", "li_ppm_max",
          "li2o_wt", "li_ppm_derived", "method", "evidence", "source", "notes"]


def to_csv(records: list[Record], path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in records:
            row = asdict(r)
            row["li_ppm_derived"] = r.li_ppm_derived()
            w.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in FIELDS})
    return p


def duplicates(records: list[Record]) -> list[str]:
    """同一矿床 + 同一来源 + 同一主值，视为重复。"""
    seen: dict[tuple, int] = {}
    out = []
    for r in records:
        key = (r.deposit, r.source, r.li_ppm, r.li2o_wt)
        seen[key] = seen.get(key, 0) + 1
        if seen[key] == 2:
            out.append(r.deposit)
    return out
