#!/usr/bin/env python3
# ---
# title: troubleshooting
# description: 근본 원인 분석 기록(troubleshooting-N.md 및 재현 디렉터리) 조회·검색·검증·스캐폴딩 CLI
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-17'
# updated_date: '2026-12-17'
# ---
# [왜] troubleshooting 저장소는 사고 원인 분석 문서(troubleshooting-N.md)와 재현 폴더(troubleshooting-N/)를
#   규칙적으로 쌓아가지만 목록 조회·키워드 검색·README 색인 정합성 검증·신규 문서 스캐폴딩 CLI가 없었다.
#   참고 표준: POSIX.1-2024 §12.2, clig.dev, RFC 8259, JSON Schema 2020-12, AE-01~AE-09.
# [동작] 입력: list·show·search·verify·new 하위 명령어 및 --format text|json|ndjson·--json·--dry-run 옵션 →
#   처리: troubleshooting-N.md 메타·섹션 파싱, README 색인·재현 폴더 대조, 신규 번호 계획/원자 생성 →
#   출력: 사람용 평문 또는 RFC 8259 6키 JSON/NDJSON 봉투(종료 코드 0/1/2/130/141).
# [확인] tests/test_troubleshooting_cli.py, cli-audit --strict --help-contract --pipe-probe "list --json",
#   arch-fitness.py --strict, ruff check, source-header lint --strict 통과.
# [한계] 재현 코드(C/Python) 자체 실행은 각 troubleshooting-N/ 디렉터리 테스트가 담당하며 본 CLI는 기록·정합성을 다룬다.

"""Incident log lookup, search, verification, and scaffolding CLI for troubleshooting."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CLI_VERSION = "1.0.0"
SCHEMA_VERSION = 1
DEFAULT_REPO_ROOT = Path(__file__).resolve().parent
_DOC_NAME_PATTERN = re.compile(r"^troubleshooting-(\d+)\.md$")

_HELP_TEXT = """troubleshooting — 근본 원인 분석 기록(troubleshooting-N.md) 조회·검색·검증·생성 도구

Usage:
  troubleshooting <command> [options] [arguments...]

Examples:
  troubleshooting list --json
  troubleshooting search "short read" --format ndjson | jq -r '.path'
  troubleshooting verify --strict --json
  troubleshooting new --title "Example Incident" --dry-run --json

Commands:
  list          등록된 troubleshooting-N.md 사고 분석 기록 목록 조회
  show          특정 번호(N) 기록의 제목·섹션 목차·재현 파일 상세 조회
  search        전체 사고 분석 문서 본문에서 키워드 검색
  verify        문서 섹션·재현 폴더·README 색인 정합성 검증
  new           다음 순번(N+1) 사고 분석 문서 및 재현 폴더 생성(--dry-run 미리보기 지원)

Options:
  -h, --help                 표준 6절 도움말을 출력하고 종료
  -V, --version              도구 이름과 버전(SemVer)을 한 줄로 출력
  --format text|json|ndjson  출력 형식 지정 (기본값: text)
  --json                     RFC 8259 JSON 파이프 봉투 출력 (--format json 단축)
  --dry-run                  new 실행 시 디스크 쓰기 없이 예정 경로만 미리보기
  --root PATH                대상 troubleshooting 저장소 경로
  --strict                   verify 시 경고(WARN)도 실패(종료 코드 1)로 판정

Exit Codes:
  0    정상 완료 또는 검증 통과
  1    조회 대상 없음 또는 정합성 위반 검출
  2    알 수 없는 옵션 또는 인자 오류
  130  사용자 인터럽트(SIGINT)
  141  하류 파이프 조기 종료(SIGPIPE)

Environment:
  NO_COLOR   비어 있지 않은 값 설정 시 ANSI 제어문자 출력 금지
"""


def _extract_headings_skipping_fences(markdown_text: str) -> tuple[str, list[str]]:
    title = ""
    headings: list[str] = []
    in_fence = False
    for raw_line in markdown_text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if stripped.startswith("# ") and not title:
            title = stripped[2:].strip()
        elif stripped.startswith("## "):
            headings.append(stripped[3:].strip())
    return title, headings


def _discover_incidents(repo_root: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for entry in sorted(repo_root.iterdir()):
        match = _DOC_NAME_PATTERN.match(entry.name)
        if not match or not entry.is_file():
            continue
        number = int(match.group(1))
        try:
            text = entry.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        title, headings = _extract_headings_skipping_fences(text)
        repro_dir = repo_root / f"troubleshooting-{number}"
        repro_files: list[str] = []
        if repro_dir.is_dir():
            try:
                repro_files = sorted(child.name for child in repro_dir.iterdir() if not child.name.startswith(".") and not child.name.endswith(".bak"))
            except OSError:
                repro_files = []
        records.append({
            "id": f"troubleshooting-{number}",
            "number": number,
            "title": title or f"troubleshooting-{number}",
            "path": str(entry.resolve()),
            "relative_path": entry.name,
            "has_repro_dir": repro_dir.is_dir(),
            "repro_files": repro_files,
            "section_count": len(headings),
            "sections": headings,
        })
    records.sort(key=lambda item: item["number"])
    return records


def _emit_envelope(command: str, verdict: str, summary: dict[str, Any], items: list[dict[str, Any]], output_format: str) -> None:
    if output_format == "ndjson":
        for item in items:
            record = {"schema_version": SCHEMA_VERSION, "tool": "troubleshooting", "command": command, "verdict": verdict, **item}
            print(json.dumps(record, ensure_ascii=False), flush=True)
        return
    payload = {
        "schema_version": SCHEMA_VERSION,
        "tool": "troubleshooting",
        "command": command,
        "verdict": verdict,
        "summary": summary,
        "items": items,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _emit_error(command: str, code: str, message: str, target: str | None, fix: str, output_format: str) -> None:
    error_object = {"code": code, "message": message, "target": target, "fix": fix}
    if output_format == "ndjson":
        record = {
            "schema_version": SCHEMA_VERSION,
            "tool": "troubleshooting",
            "command": command,
            "verdict": "FAIL",
            "error": error_object,
        }
        print(json.dumps(record, ensure_ascii=False), flush=True)
        print(f"troubleshooting: error: {message}", file=sys.stderr)
        return
    if output_format == "json":
        payload = {
            "schema_version": SCHEMA_VERSION,
            "tool": "troubleshooting",
            "command": command,
            "verdict": "FAIL",
            "summary": {"error": message},
            "items": [],
            "error": error_object,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    print(f"troubleshooting: error: {message}", file=sys.stderr)


def _run_list(repo_root: Path, output_format: str) -> int:
    records = _discover_incidents(repo_root)
    slim = [{key: value for key, value in item.items() if key != "sections"} for item in records]
    if output_format in ("json", "ndjson"):
        _emit_envelope("list", "PASS", {"count": len(slim)}, slim, output_format)
        return 0
    for item in slim:
        repro_flag = "repro:yes" if item["has_repro_dir"] else "repro:no"
        print(f"#{item['number']:<3} {item['relative_path']:<22} {repro_flag:<10} {item['title']}")
    print(f"\nTotal: {len(slim)} incident(s)")
    return 0


def _run_show(repo_root: Path, identifier: str, output_format: str) -> int:
    records = _discover_incidents(repo_root)
    normalized = identifier.removeprefix("troubleshooting-").removesuffix(".md")
    matches = [item for item in records if str(item["number"]) == normalized or item["id"] == identifier]
    if not matches:
        _emit_error("show", "NOT_FOUND", f"Incident not found: {identifier}", identifier, "Run `troubleshooting list` to inspect available incident IDs.", output_format)
        return 1
    chosen = matches[0]
    if output_format in ("json", "ndjson"):
        _emit_envelope("show", "PASS", {"id": chosen["id"], "sections": chosen["section_count"]}, [chosen], output_format)
        return 0
    print(f"{chosen['id']} — {chosen['title']}")
    print(f"  Path       : {chosen['path']}")
    print(f"  Repro Dir  : {'present' if chosen['has_repro_dir'] else 'missing'} ({', '.join(chosen['repro_files']) or 'none'})")
    print("  Sections:")
    for section in chosen["sections"]:
        print(f"    - {section}")
    return 0


def _run_search(repo_root: Path, query: str, output_format: str) -> int:
    needle = query.strip().lower()
    if not needle:
        _emit_error("search", "EMPTY_QUERY", "search query cannot be empty", None, "Provide a non-empty search keyword.", output_format)
        return 2
    hits: list[dict[str, Any]] = []
    for item in _discover_incidents(repo_root):
        try:
            lines = Path(item["path"]).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        matched = [(index, line.strip()) for index, line in enumerate(lines, start=1) if needle in line.lower()]
        if matched:
            hits.append({
                "id": item["id"],
                "number": item["number"],
                "title": item["title"],
                "path": item["path"],
                "match_count": len(matched),
                "sample_line": matched[0][0],
                "sample_text": matched[0][1][:140],
            })
    if output_format in ("json", "ndjson"):
        _emit_envelope("search", "PASS", {"query": query, "matches": len(hits)}, hits, output_format)
        return 0
    if not hits:
        print(f"No matches for: {query}")
        return 0
    for hit in hits:
        print(f"{hit['id']}.md:{hit['sample_line']} ({hit['match_count']} hit(s)) — {hit['sample_text']}")
    return 0


def _collect_incident_findings(repo_root: Path, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    readme_path = repo_root / "README.md"
    findings: list[dict[str, Any]] = []
    readme_text = ""
    if not readme_path.is_file():
        findings.append({"code": "MISSING_README", "severity": "FAIL", "path": str(readme_path), "message": "README.md is missing"})
    else:
        try:
            readme_text = readme_path.read_text(encoding="utf-8", errors="replace")
        except OSError as read_error:
            findings.append({"code": "UNREADABLE_README", "severity": "FAIL", "path": str(readme_path), "message": f"Cannot read README.md: {read_error}"})
    for item in records:
        if not item["has_repro_dir"]:
            findings.append({"code": "MISSING_REPRO_DIR", "severity": "WARN", "path": item["path"], "message": f"Repro directory {item['id']}/ is missing"})
        if item["section_count"] < 4:
            findings.append({"code": "INSUFFICIENT_SECTIONS", "severity": "WARN", "path": item["path"], "message": f"Expected >=4 incident sections, found {item['section_count']}"})
        if readme_text and item["relative_path"] not in readme_text:
            findings.append({"code": "UNINDEXED_INCIDENT", "severity": "FAIL", "path": str(readme_path), "message": f"{item['relative_path']} is not indexed in README.md"})
    return findings


def _render_verify_output(verdict: str, summary: dict[str, Any], findings: list[dict[str, Any]], output_format: str) -> None:
    if output_format in ("json", "ndjson"):
        _emit_envelope("verify", verdict, summary, findings, output_format)
        return
    print(f"Verification: {verdict} (incidents={summary['incidents']}, errors={summary['errors']}, warnings={summary['warnings']})")
    for finding in findings:
        print(f"  [{finding['severity']}] {finding['code']} {finding['path']}: {finding['message']}")


def _run_verify(repo_root: Path, strict: bool, output_format: str) -> int:
    records = _discover_incidents(repo_root)
    findings = _collect_incident_findings(repo_root, records)
    fail_count = sum(1 for finding in findings if finding["severity"] == "FAIL")
    warn_count = sum(1 for finding in findings if finding["severity"] == "WARN")
    verdict = "FAIL" if fail_count else ("WARN" if warn_count else "PASS")
    summary = {"incidents": len(records), "errors": fail_count, "warnings": warn_count}
    _render_verify_output(verdict, summary, findings, output_format)
    return 1 if (verdict == "FAIL" or (strict and verdict == "WARN")) else 0


def _run_new(repo_root: Path, title: str, dry_run: bool, output_format: str) -> int:
    clean_title = title.strip()
    if not clean_title:
        _emit_error("new", "EMPTY_TITLE", "--title cannot be empty", None, "Provide a non-empty incident title via --title.", output_format)
        return 2
    records = _discover_incidents(repo_root)
    next_number = (records[-1]["number"] + 1) if records else 1
    doc_path = repo_root / f"troubleshooting-{next_number}.md"
    repro_dir = repo_root / f"troubleshooting-{next_number}"
    skeleton = (
        f"# {clean_title}\n\n"
        f"> 작성일: {datetime.now(timezone.utc).date().isoformat()}\n\n"
        "## 1. 이상 상황 발견\n\n"
        "## 2. 데이터 흐름\n\n"
        "## 3. 임시 조치와 실험\n\n"
        "## 4. 원인과 증거\n\n"
        "## 5. 남은 질문\n"
    )
    if not dry_run:
        repro_dir.mkdir(parents=True, exist_ok=True)
        temp_path = doc_path.with_suffix(".md.tmp")
        temp_path.write_text(skeleton, encoding="utf-8")
        os.replace(temp_path, doc_path)
    item = {
        "id": f"troubleshooting-{next_number}",
        "number": next_number,
        "title": clean_title,
        "path": str(doc_path.resolve()),
        "repro_dir": str(repro_dir.resolve()),
        "dry_run": dry_run,
    }
    if output_format in ("json", "ndjson"):
        _emit_envelope("new", "PASS", {"number": next_number, "dry_run": dry_run}, [item], output_format)
        return 0
    action = "Planned (dry-run)" if dry_run else "Created"
    print(f"{action}: {doc_path} and {repro_dir}/")
    return 0


def _add_shared_options(parser: argparse.ArgumentParser, *, suppress_defaults: bool = False) -> None:
    format_default = argparse.SUPPRESS if suppress_defaults else "text"
    bool_default = argparse.SUPPRESS if suppress_defaults else False
    root_default = argparse.SUPPRESS if suppress_defaults else None
    parser.add_argument("--format", choices=("text", "json", "ndjson"), default=format_default, dest="output_format")
    parser.add_argument("--json", action="store_true", default=bool_default, dest="json_flag")
    parser.add_argument("--root", type=Path, default=root_default)


def build_parser() -> argparse.ArgumentParser:
    """Build POSIX/AE-01/CLI-08 compliant argument parser for troubleshooting."""
    parser_kwargs: dict[str, Any] = {"color": False} if sys.version_info >= (3, 14) else {}
    parser = argparse.ArgumentParser(prog="troubleshooting", add_help=False, **parser_kwargs)
    parser.add_argument("-h", "--help", action="store_true", dest="show_help")
    parser.add_argument("-V", "--version", action="version", version=f"troubleshooting {CLI_VERSION}")
    _add_shared_options(parser, suppress_defaults=False)
    subparsers = parser.add_subparsers(dest="subcommand")

    list_parser = subparsers.add_parser("list", **parser_kwargs)
    _add_shared_options(list_parser, suppress_defaults=True)

    show_parser = subparsers.add_parser("show", **parser_kwargs)
    show_parser.add_argument("target")
    _add_shared_options(show_parser, suppress_defaults=True)

    search_parser = subparsers.add_parser("search", **parser_kwargs)
    search_parser.add_argument("query")
    _add_shared_options(search_parser, suppress_defaults=True)

    verify_parser = subparsers.add_parser("verify", **parser_kwargs)
    verify_parser.add_argument("--strict", action="store_true")
    _add_shared_options(verify_parser, suppress_defaults=True)

    new_parser = subparsers.add_parser("new", **parser_kwargs)
    new_parser.add_argument("--title", required=True)
    new_parser.add_argument("--dry-run", action="store_true")
    _add_shared_options(new_parser, suppress_defaults=True)
    return parser


def _dispatch_command(parsed: argparse.Namespace, repo_root: Path, output_format: str) -> int:
    if parsed.subcommand == "list":
        return _run_list(repo_root, output_format)
    if parsed.subcommand == "show":
        return _run_show(repo_root, parsed.target, output_format)
    if parsed.subcommand == "search":
        return _run_search(repo_root, parsed.query, output_format)
    if parsed.subcommand == "verify":
        return _run_verify(repo_root, parsed.strict, output_format)
    return _run_new(repo_root, parsed.title, parsed.dry_run, output_format)


def _silence_broken_pipe_stdout() -> None:
    try:
        devnull_fd = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(devnull_fd, sys.stdout.fileno())
        finally:
            os.close(devnull_fd)
    except (OSError, ValueError, AttributeError):
        pass


def main(argv: Sequence[str] | None = None) -> int:
    """Execute troubleshooting CLI with clean SIGPIPE(141)/SIGINT(130) handling."""
    parser = build_parser()
    try:
        parsed = parser.parse_args(argv)
        if parsed.show_help:
            print(_HELP_TEXT.rstrip())
            sys.stdout.flush()
            return 0
        if not parsed.subcommand:
            parser.error("Provide a subcommand: list, show, search, verify, or new (try --help)")
        output_format = "json" if parsed.json_flag else parsed.output_format
        repo_root = (parsed.root or DEFAULT_REPO_ROOT).expanduser().resolve()
        if not repo_root.is_dir():
            _emit_error(
                parsed.subcommand,
                "NOT_FOUND",
                f"Repository root directory not found: {repo_root}",
                str(repo_root),
                "Pass an existing directory to --root or omit --root to use the default repository.",
                output_format,
            )
            sys.stdout.flush()
            return 2
        exit_code = _dispatch_command(parsed, repo_root, output_format)
        sys.stdout.flush()
        return exit_code
    except SystemExit as exit_signal:
        try:
            sys.stdout.flush()
        except BrokenPipeError:
            _silence_broken_pipe_stdout()
            return 141
        return exit_signal.code if isinstance(exit_signal.code, int) else 2
    except BrokenPipeError:
        _silence_broken_pipe_stdout()
        return 141
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
