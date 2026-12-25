"""可选的外部解析器适配：把外部命令行工具的结果交回 `scripts/fulltext.py`。

核心库保持零第三方依赖：这里只用标准库把 `scihub-cli` 当作子进程调用，
并在返回前校验它产出的确实是 PDF。临时工作目录不会进入仓库缓存。
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

DEFAULT_SCIHUB_CMD = "scihub-cli"
PDF_MAGIC = b"%PDF-"
_NAME_RE = re.compile(r"^\[(\d{4})\]\s*-\s*(.+?)\.pdf$")


@dataclass(frozen=True)
class FetchedFile:
    data: bytes
    content_type: str
    url: str
    meta: dict


def scihub_cmd_from_env(override: str | None = None) -> list[str]:
    """解析 scihub-cli 命令：显式参数 > SCIHUB_CLI 环境变量 > 默认值。"""
    raw = override or os.environ.get("SCIHUB_CLI") or DEFAULT_SCIHUB_CMD
    parts = shlex.split(raw)
    if not parts:
        raise ValueError("scihub-cli 命令为空；请用 --scihub-cmd 或 SCIHUB_CLI 指定")
    return parts


def _tail(text: str | None, limit: int = 300) -> str:
    value = (text or "").strip()
    return value[-limit:]


def _load_report(workdir: Path) -> dict | None:
    path = workdir / "download-report.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _report_pdf_item(report: dict, workdir: Path) -> dict | None:
    """从 download-report.json 里选一条成功的 PDF 记录。"""
    for item in report.get("results") or []:
        if not isinstance(item, dict) or not item.get("success"):
            continue
        raw = item.get("file_path")
        if not raw:
            continue
        path = Path(raw)
        candidates = [path] if path.is_absolute() else [workdir / path, path]
        if any(p.is_file() and p.suffix.lower() == ".pdf" for p in candidates):
            return item
    return None


def _report_error(report: dict | None) -> str:
    if not report:
        return ""
    errors = []
    for item in report.get("download_failures") or report.get("results") or []:
        if not isinstance(item, dict) or item.get("success"):
            continue
        message = item.get("error") or "unknown error"
        errors.append(str(message))
    return _tail("; ".join(errors))


def _find_pdf(workdir: Path) -> Path | None:
    pdfs = [p for p in workdir.rglob("*.pdf") if p.is_file()]
    if not pdfs:
        return None
    # 单 DOI 调用只应产出一个文件；多个时优先最大的，避开空壳或摘要页。
    return max(pdfs, key=lambda p: (p.stat().st_size, p.name))


def _parse_pdf_name(name: str) -> tuple[str, int | None]:
    m = _NAME_RE.match(name)
    if not m:
        return "", None
    return m.group(2).strip(), int(m.group(1))


def fetch_with_scihub_cli(
    doi: str,
    *,
    cmd: str | list[str] | None = None,
    email: str | None = None,
    timeout: int = 600,
    workdir: Path | str | None = None,
    extra_args: list[str] | None = None,
) -> FetchedFile:
    """调用 scihub-cli 取单个 DOI 的 PDF。

    返回 PDF 字节与解析来源元数据；临时工作目录默认自动清理。
    """
    parts = shlex.split(cmd) if isinstance(cmd, str) else (list(cmd) if cmd else scihub_cmd_from_env())
    if not parts:
        raise ValueError("scihub-cli 命令为空")
    exe = shutil.which(parts[0])
    if exe is None:
        raise RuntimeError(
            f"未找到 scihub-cli（{parts[0]}）；请先安装：pip install scihub-cli 或 uv tool install scihub-cli"
        )
    argv = [exe, *parts[1:]]

    tmp = None if workdir is not None else tempfile.TemporaryDirectory(prefix="li-clay-scihub-")
    work = Path(workdir) if workdir is not None else Path(tmp.name)
    try:
        work.mkdir(parents=True, exist_ok=True)
        input_file = work / "input.txt"
        input_file.write_text(doi.strip() + "\n", encoding="utf-8")

        run_args = argv + [str(input_file), "-o", str(work)]
        if email:
            run_args += ["--email", email]
        if extra_args:
            run_args += list(extra_args)

        try:
            proc = subprocess.run(run_args, capture_output=True, text=True, timeout=timeout,
                                  check=False)
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(f"scihub-cli 超时（{timeout}s）：{doi}") from e
        except OSError as e:
            raise RuntimeError(f"scihub-cli 执行失败：{e}") from e

        report = _load_report(work)
        report_item = _report_pdf_item(report, work) if report else None
        if report_item:
            path = Path(report_item["file_path"])
            pdf_path = path if path.is_absolute() else (work / path if (work / path).is_file() else path)
        else:
            pdf_path = _find_pdf(work)

        if pdf_path is None or not pdf_path.is_file():
            detail = (_report_error(report) or _tail(proc.stderr) or _tail(proc.stdout)
                      or f"exit {proc.returncode}")
            raise RuntimeError(f"scihub-cli 未产出 PDF：{doi}（{detail}）")

        data = pdf_path.read_bytes()
        if not data.startswith(PDF_MAGIC):
            raise RuntimeError(f"scihub-cli 下载结果不是 PDF：{doi}（{pdf_path.name}）")

        meta = {"resolver": "scihub-cli", "source": "scihub-cli", "title": "", "year": ""}
        if report_item:
            meta["source"] = report_item.get("source") or meta["source"]
            meta["title"] = report_item.get("title") or ""
            meta["year"] = report_item.get("year") or ""
        else:
            meta["title"], year = _parse_pdf_name(pdf_path.name)
            meta["year"] = year or ""
        url = (report_item or {}).get("download_url") or f"scihub-cli://{doi}"
        return FetchedFile(data=data, content_type="application/pdf", url=url, meta=meta)
    finally:
        if tmp is not None:
            tmp.cleanup()
