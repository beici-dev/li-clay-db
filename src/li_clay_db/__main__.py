"""python3 -m li_clay_db validate data/seed.jsonl [--out data/processed/seed.csv]"""
from __future__ import annotations

import sys
from pathlib import Path

from .core import duplicates, load_jsonl, to_csv, validate


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if argv and argv[0] == "validate":
        argv = argv[1:]
    if not argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    path = Path(argv[0])
    records = load_jsonl(path)

    bad = 0
    for r in records:
        errs = validate(r)
        if errs:
            bad += 1
            print(f"  [问题] {r.deposit}: {'; '.join(errs)}")
    dups = duplicates(records)
    if dups:
        print(f"  [重复] {', '.join(sorted(set(dups)))}")

    print(f"{len(records)} 条记录，{bad} 条有问题，{len(set(dups))} 条重复")
    if bad:
        return 1

    if "--out" in argv:
        out = Path(argv[argv.index("--out") + 1])
        to_csv(records, out)
        print(f"已写出 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
