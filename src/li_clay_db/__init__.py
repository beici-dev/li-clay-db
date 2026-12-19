"""li-clay-db：文献数据的锂黏土骨架。"""
from .core import (
    EVIDENCE, FIELDS, Record, duplicates, li2o_to_li_ppm, li_ppm_to_li2o,
    load_jsonl, to_csv, validate,
)

__all__ = [
    "Record", "validate", "load_jsonl", "to_csv", "duplicates",
    "li2o_to_li_ppm", "li_ppm_to_li2o", "EVIDENCE", "FIELDS",
]
__version__ = "0.1.0"
