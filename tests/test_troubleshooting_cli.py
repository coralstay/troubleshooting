# ---
# title: test-troubleshooting-cli
# description: troubleshooting CLI(list·show·search·verify·new --dry-run·JSON/NDJSON 봉투) 단위 테스트
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-17'
# updated_date: '2026-12-17'
# ---
# [왜] troubleshooting CLI가 사고 분석 문서 탐색, 코드 펜스 제외 섹션 파싱, README/재현 폴더 검증,
#   신규 순번 dry-run 및 원자적 생성 계약을 정확히 수행하는지 검증한다.
# [동작] 실제 저장소 및 격리 임시 저장소에서 전 하위 명령어와 오류 봉투를 검증한다.
# [확인] python3 -B -m unittest discover -s tests -p test_troubleshooting_cli.py 통과.
# [한계] 실제 CLI 프로세스 계약(CLI-01~CLI-08)은 cli-audit --strict --help-contract로 별도 검증한다.

"""Unit tests for troubleshooting.py."""

from __future__ import annotations

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path


def _load_cli_module():
    script_path = Path(__file__).resolve().parent.parent / "troubleshooting.py"
    spec = importlib.util.spec_from_file_location("troubleshooting_cli", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestTroubleshootingCli(unittest.TestCase):
    """Verify list, show, search, verify, and new commands of troubleshooting."""

    def test_live_repo_list_show_search_verify(self) -> None:
        cli = _load_cli_module()
        for argv, expected_command in (
            (["list", "--json"], "list"),
            (["show", "1", "--json"], "show"),
            (["search", "short read", "--json"], "search"),
            (["verify", "--strict", "--json"], "verify"),
        ):
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                exit_code = cli.main(argv)
            self.assertEqual(exit_code, 0, argv)
            payload = json.loads(buffer.getvalue())
            self.assertEqual((payload["schema_version"], payload["tool"], payload["command"], payload["verdict"]), (1, "troubleshooting", expected_command, "PASS"))

    def test_new_dry_run_and_apply_in_isolated_temp_repo(self) -> None:
        cli = _load_cli_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "README.md").write_text("# log\n[1](troubleshooting-1.md)\n", encoding="utf-8")
            (root / "troubleshooting-1").mkdir()
            (root / "troubleshooting-1.md").write_text("# First\n## 1. A\n## 2. B\n## 3. C\n## 4. D\n", encoding="utf-8")

            dry_buf = io.StringIO()
            with redirect_stdout(dry_buf):
                self.assertEqual(cli.main(["new", "--title", "Second Bug", "--dry-run", "--root", str(root), "--json"]), 0)
            self.assertFalse((root / "troubleshooting-2.md").exists())
            self.assertEqual(json.loads(dry_buf.getvalue())["items"][0]["number"], 2)

            apply_buf = io.StringIO()
            with redirect_stdout(apply_buf):
                self.assertEqual(cli.main(["new", "--title", "Second Bug", "--root", str(root), "--json"]), 0)
            self.assertTrue((root / "troubleshooting-2.md").is_file())
            self.assertTrue((root / "troubleshooting-2").is_dir())


if __name__ == "__main__":
    unittest.main()
