---
title: troubleshooting-security-boundary
description: troubleshooting 명령줄 도구, 재현 스크립트, docsync 매니페스트의 파일·소켓·키 접근 경계 명세
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-19'
updated_date: '2026-12-19'
---

# 보안 · 권한 경계 (`troubleshooting`)

<!-- [왜] 사고 재현 스크립트와 기록 관리 명령줄 도구가 로컬 파일시스템, 유닉스 도메인 소켓, SSH 에이전트와 상호작용하므로 권한 경계와 허용 범위를 명시해야 한다. -->
<!-- [동작] troubleshooting.py 파일 처리 경계, troubleshooting-1 재현 코드의 소켓·키 경계, .docsync.json 선언형 검증 경계를 계층별로 정리한다. -->
<!-- [확인] tests/test_troubleshooting_cli.py, ~/githubs/bin/troubleshooting verify --strict, ~/githubs/bin/docsync check . --strict 통과로 기본 경계를 확인한다. -->
<!-- [한계] secretive_repro.py의 실제 서명 재현은 macOS와 Secretive 알림 전용 키가 있는 로컬 환경에서만 동작하며 자동 지속적 통합(Continuous Integration)에서는 실행하지 않는다. -->

## 1. 명령줄 인터페이스 (`troubleshooting.py`) 경계

- **대상 경로 격리**: `--root` 인자로 지정한 디렉터리(`기본값: 저장소 루트`) 내부의 `troubleshooting-N.md`와 `troubleshooting-N/`만 탐색한다.
- **숨김 · 백업 파일 제외**: 재현 디렉터리 목록 수집 시 `.`으로 시작하는 항목과 `*.bak` 백업 파일은 제외한다.
- **원자적 생성 및 미리보기**: `new` 하위 명령은 `--dry-run` 시 디스크 쓰기를 수행하지 않으며, 실제 생성 시 `.md.tmp` 임시 파일을 작성한 뒤 `os.replace`로 원자적으로 교체한다.
- **파이프 종료 처리**: 하류 파이프 조기 종료(`BrokenPipeError`) 시 표준 출력을 `/dev/null`로 전환해 종료 코드 `141`을 반환한다.

## 2. 재현 코드 (`troubleshooting-1/`) 실행 경계

- **로컬 에이전트 소켓 전용**: `secretive_repro.py`는 `$SSH_AUTH_SOCK`를 통해 로컬 `Secretive` 에이전트 및 `ssh-keygen`, `git commit -S`, `cc`와 통신하며 외부 네트워크 전송을 수행하지 않는다.
- **개인 키 비접근 및 알림 전용 전제**: `Secure Enclave` 기반 개인 키를 직접 읽지 않고 `SSH` 에이전트 서명 요청만 전달하며, 반복 실행 시 인증 프롬프트를 피하기 위해 알림 전용(`notify-only`) 키 사용을 전제로 한다.
- **임시 소켓 및 길이 상한**: `framing_demo.c`는 로컬 `/tmp/framing_demo.sock`(`AF_UNIX SOCK_STREAM`)만 사용하며, `fixed_serve()`에서 프레임 길이 상한을 검사한다.

## 3. 문서일치 (`.docsync.json`) 선언 경계

- **선언형 스키마 v2 전용**: 셸 명령이나 임의 정규식 추출기(`live_code`, `claim_lint`)를 두지 않고 `project_type`, `documents`, `readme_format` 선언 키만 허용한다.
- **안전 입출력**: `docsync` 실행 시 심볼릭 링크(`O_NOFOLLOW`), `*.bak`, `.legacy` 경로와 비밀 키 패턴 유출을 차단한다.
