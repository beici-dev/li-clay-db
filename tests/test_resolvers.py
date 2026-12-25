"""scihub-cli 适配器与 fulltext 脚本的 --resolver 行为。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from li_clay_db.resolvers import fetch_with_scihub_cli, scihub_cmd_from_env

ROOT = Path(__file__).resolve().parents[1]

FAKE_SCRIPT = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

input_file = Path(sys.argv[1])
out = Path(sys.argv[sys.argv.index("-o") + 1])
out.mkdir(parents=True, exist_ok=True)
doi = input_file.read_text(encoding="utf-8").strip()
mode = os.environ.get("FAKE_MODE", "success")

if mode == "fail":
    sys.stderr.write("boom: all sources failed\n")
    sys.exit(1)
if mode == "nopdf":
    sys.exit(0)
if mode == "html":
    (out / "paper.pdf").write_text("<html>captcha</html>", encoding="utf-8")
    sys.exit(0)
if mode == "report":
    good = out / "good.pdf"
    (out / "bad.pdf").write_bytes(b"")
    good.write_bytes(b"%PDF-1.4\n% good copy\n")
    (out / "download-report.json").write_text(json.dumps({
        "results": [
            {"identifier": doi, "success": False, "error": "mirror blocked"},
            {"identifier": doi, "success": True, "file_path": str(good),
             "source": "openalex", "download_url": "https://example.org/good.pdf",
             "title": "Report Title", "year": 2022},
        ]
    }), encoding="utf-8")
    sys.exit(0)

(out / "[2022] - Fake Paper.pdf").write_bytes(b"%PDF-1.4\n% fake\nLi 100 ppm\n")
sys.exit(0)
'''


def _write_fake(directory: Path) -> Path:
    path = directory / "fake-scihub-cli"
    path.write_text(FAKE_SCRIPT, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _load_fulltext_script():
    spec = importlib.util.spec_from_file_location("fulltext_script", ROOT / "scripts" / "fulltext.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class CmdEnvTest(unittest.TestCase):
    def test_default_and_env(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(scihub_cmd_from_env(), ["scihub-cli"])
        with mock.patch.dict(os.environ, {"SCIHUB_CLI": "uvx scihub-cli"}, clear=True):
            self.assertEqual(scihub_cmd_from_env(), ["uvx", "scihub-cli"])
        with mock.patch.dict(os.environ, {"SCIHUB_CLI": "uvx scihub-cli"}, clear=True):
            self.assertEqual(scihub_cmd_from_env("scihub-cli"), ["scihub-cli"])

    def test_blank_command_rejected(self):
        with self.assertRaises(ValueError):
            scihub_cmd_from_env("   ")


class AdapterTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.fake = _write_fake(self.tmp)

    def tearDown(self):
        self._tmp.cleanup()

    def fetch(self, mode="success", **kwargs):
        with mock.patch.dict(os.environ, {"FAKE_MODE": mode}):
            return fetch_with_scihub_cli("10.1234/abc", cmd=[str(self.fake)], **kwargs)

    def test_success_without_report_parses_filename(self):
        result = self.fetch()
        self.assertTrue(result.data.startswith(b"%PDF-"))
        self.assertEqual(result.content_type, "application/pdf")
        self.assertEqual(result.url, "scihub-cli://10.1234/abc")
        self.assertEqual(result.meta["resolver"], "scihub-cli")
        self.assertEqual(result.meta["source"], "scihub-cli")
        self.assertEqual(result.meta["title"], "Fake Paper")
        self.assertEqual(result.meta["year"], 2022)

    def test_report_selects_successful_entry(self):
        result = self.fetch("report")
        self.assertEqual(result.data, b"%PDF-1.4\n% good copy\n")
        self.assertEqual(result.url, "https://example.org/good.pdf")
        self.assertEqual(result.meta["source"], "openalex")
        self.assertEqual(result.meta["title"], "Report Title")
        self.assertEqual(result.meta["year"], 2022)

    def test_missing_executable_has_install_hint(self):
        with self.assertRaises(RuntimeError) as cm:
            fetch_with_scihub_cli("10.1234/abc", cmd=["no-such-scihub-cli-xyz"])
        self.assertIn("pip install scihub-cli", str(cm.exception))

    def test_nonzero_exit_reports_stderr(self):
        with self.assertRaises(RuntimeError) as cm:
            self.fetch("fail")
        self.assertIn("未产出 PDF", str(cm.exception))
        self.assertIn("boom", str(cm.exception))

    def test_no_pdf_raises(self):
        with self.assertRaises(RuntimeError) as cm:
            self.fetch("nopdf")
        self.assertIn("未产出 PDF", str(cm.exception))

    def test_html_result_rejected(self):
        with self.assertRaises(RuntimeError) as cm:
            self.fetch("html")
        self.assertIn("不是 PDF", str(cm.exception))

    def test_kept_workdir_contains_input(self):
        work = self.tmp / "work"
        self.fetch("success", workdir=work)
        self.assertIn("10.1234/abc", (work / "input.txt").read_text(encoding="utf-8"))
        self.assertTrue(list(work.glob("*.pdf")))


class ScriptResolverTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.fake = _write_fake(self.tmp)

    def tearDown(self):
        self._tmp.cleanup()

    def test_scihub_cli_resolver_writes_meta_and_candidates(self):
        script = _load_fulltext_script()
        out = self.tmp / "cache"
        stdout = io.StringIO()
        with mock.patch("li_clay_db.fulltext.pdf_to_text", return_value="Li2O 0.18 wt%\n"):
            with contextlib.redirect_stdout(stdout):
                code = script.main([
                    "--resolver", "scihub-cli", "--scihub-cmd", str(self.fake),
                    "--out", str(out), "10.1234/abc",
                ])
        self.assertEqual(code, 0)
        self.assertIn("[ok]", stdout.getvalue())
        metas = list(out.glob("*.meta.json"))
        self.assertEqual(len(metas), 1)
        meta = json.loads(metas[0].read_text(encoding="utf-8"))
        self.assertEqual(meta["resolver"], "scihub-cli")
        self.assertEqual(meta["source"], "scihub-cli")
        self.assertEqual(meta["title"], "Fake Paper")
        self.assertEqual(meta["year"], 2022)
        self.assertEqual(meta["candidates"], 1)
        self.assertTrue((out / "10.1234_abc.txt").is_file())

    def test_failed_scihub_cli_returns_nonzero(self):
        script = _load_fulltext_script()
        out = self.tmp / "cache"
        stderr = io.StringIO()
        stdout = io.StringIO()
        with mock.patch.dict(os.environ, {"FAKE_MODE": "fail"}):
            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(stdout):
                code = script.main([
                    "--resolver", "scihub-cli", "--scihub-cmd", str(self.fake),
                    "--out", str(out), "10.1234/abc",
                ])
        self.assertEqual(code, 1)
        self.assertIn("[失败]", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
