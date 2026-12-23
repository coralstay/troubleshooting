---
title: troubleshooting-docs-index
description: troubleshooting 저장소의 문서 구조, 사고 분석 기록, 명령줄 도구 및 검증 산출물 전체 색인
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-19'
updated_date: '2026-12-19'
---

# troubleshooting 문서 색인

<!-- [왜] 사고 분석 기록(troubleshooting-N.md), 재현 코드 디렉터리, 명령줄 도구, 보안 경계, 문서일치 검증 산출물이 루트와 docs/에 나뉘어 있어 한눈에 찾는 색인이 필요하다. -->
<!-- [동작] 루트 문서, 운영·보안 문서, 사고 분석 기록 목록, 자동 생성 산출물 경로를 역할별 표로 정리해 안내한다. -->
<!-- [확인] ~/githubs/bin/docsync check . --strict 및 ~/githubs/bin/troubleshooting verify --strict 실행으로 링크 실존과 색인 정합성을 검증한다. -->
<!-- [한계] 개별 사고의 상세 실험 절차와 원인은 각 troubleshooting-N.md 본문에서 직접 다룬다. -->

## 1. 운영 · 규격 문서

| 문서 | 경로 | 역할 |
| :--- | :--- | :--- |
| **저장소 대문** | [`README.md`](../README.md) | 저장소 요약, 사고 목록, 빠른 시작, 전체 문서 지도 |
| **공용 진단 명령어** | [`docs/FREQUENT_DIAGNOSTIC_COMMANDS.md`](FREQUENT_DIAGNOSTIC_COMMANDS.md) | Java Virtual Machine·데이터베이스·HTTP/TLS·ELF/eBPF·SSH 서명·무결성·거버넌스 자주 쓰이는 명령어 단일 기준표 |
| **보안 · 권한 경계** | [`docs/security-boundary.md`](security-boundary.md) | 명령줄 도구 파일 쓰기, 로컬 유닉스 소켓, `Secretive` 키 접근 경계 |
| **문서일치 검증 리포트** | [`docs/docsync/VERIFICATION.md`](docsync/VERIFICATION.md) | `docsync` v2 기준 문서 매트릭스·포맷 검증 요약 |
| **사실 원장 · 증거 매니페스트** | [`docs/docsync/facts.v1.json`](docsync/facts.v1.json) | `docsync sync`가 생성하는 결정론적 상태 원장 (`evidence.v1.json` 동반) |

## 2. 사고 분석 기록 (`troubleshooting-N`)

문서 구조는 `요약 → 이상 상황 발견 → 데이터 흐름 → 임시 조치와 실험 → 원인과 증거 → 남은 질문` 순서를 따른다.

| 번호 | 제목 | 날짜 | 재현 코드 |
| :---: | :--- | :---: | :--- |
| 1 | [`troubleshooting-1.md`](../troubleshooting-1.md) — Secretive SSH agent: short read drops sign requests | 2026-11-06 | [`troubleshooting-1/`](../troubleshooting-1/) (`secretive_repro.py`, `framing_demo.c`) |
| 2 | [`troubleshooting-2.md`](../troubleshooting-2.md) — Oracle `ORA-01000` cursor leak on Java `Exception Propagation` | 2026-12-23 | [`troubleshooting-2/`](../troubleshooting-2/) (`run_lab.py`, `src/lab/oracle2009/`, `docs/BYTECODE_EVIDENCE.md`, `docs/OFFICIAL_REFERENCES_2009.md`) |

## 3. 도구 · 테스트

- **명령줄 인터페이스 (Command-Line Interface)**: [`troubleshooting.py`](../troubleshooting.py) (`~/githubs/bin/troubleshooting` 심볼릭 링크 대상) — `list`, `show`, `search`, `verify`, `new` 하위 명령 제공
- **단위 테스트**: [`tests/test_troubleshooting_cli.py`](../tests/test_troubleshooting_cli.py) — 실시간 저장소 검증과 격리 임시 디렉터리 `new --dry-run`/적용 검증
