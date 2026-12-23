---
title: troubleshooting-readme
description: 근본 원인 분석 기록(troubleshooting-N.md)과 재현 코드, 조회·검증 명령줄 도구 안내 대문
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-19'
updated_date: '2026-12-19'
---

# troubleshooting

<!-- [왜] 실무에서 마주친 장애의 원인과 재현 증거를 일관된 6절 서식과 검증 가능한 코드로 보존하기 위해 단일 대문 안내가 필요하다. -->
<!-- [동작] 저장소 소개 5단 요약, 기록 구조, 디렉터리 배치, 빠른 시작 명령, 전체 문서 지도, 적용 경계 및 라이선스를 제시한다. -->
<!-- [확인] ~/githubs/bin/troubleshooting verify --strict, unittest, ~/githubs/bin/docsync check . --strict, ~/githubs/bin/source-header lint --strict 통과로 검증한다. -->
<!-- [한계] 본 README는 색인과 실행 진입점만 제공하며 개별 사고의 세부 로그와 C/Python 재현 분석은 각 troubleshooting-N.md에 위임한다. -->

- **소개**: 문제를 만나 원인을 끝까지 따라간 기록 저장소입니다. 사건마다 `troubleshooting-N.md` 분석 문서와 같은 이름의 재현 · 검증 코드 폴더 `troubleshooting-N/`을 두고, `troubleshooting` 명령줄 인터페이스 (Command-Line Interface)로 조회·검색·정합성 검증·신규 생성을 수행합니다.
- **실측 · 특징**: 현재 사고 기록 `2건`(`troubleshooting-1.md` · `troubleshooting-2.md`)과 재현 코드(`troubleshooting-1/` C·Python, `troubleshooting-2/` Java 25·Python `27/27` 검증), 공용 진단 명령어 기준표([`docs/FREQUENT_DIAGNOSTIC_COMMANDS.md`](docs/FREQUENT_DIAGNOSTIC_COMMANDS.md)), 단위 테스트 `2건`(`unittest`)을 보유하며, `troubleshooting verify --strict`와 `docsync check . --strict`로 색인·문서 정합성을 검증합니다.
- **색인 · 설치**: [`~/githubs/bin/troubleshooting`](troubleshooting.py) (`list` · `show` · `search` · `verify` · `new`) · [전체 문서 색인 (`docs/README.md`)](docs/README.md)
- **운영 · 보안 경계**: [보안 · 권한 경계 (`docs/security-boundary.md`)](docs/security-boundary.md) · [전체 문서 색인 (`docs/README.md`)](docs/README.md)
- **검증 · 근거**: [문서일치 검증 리포트 (`docs/docsync/VERIFICATION.md`)](docs/docsync/VERIFICATION.md) · [원시 사실 원장 (`docs/docsync/facts.v1.json`)](docs/docsync/facts.v1.json)

---

## 1. 핵심 구조

모든 사고 기록은 `요약 → 이상 상황 발견 → 데이터 흐름 → 임시 조치와 실험 → 원인과 증거 → 남은 질문` 구조로 작성하며, 루트 명령줄 도구 `troubleshooting.py`가 문서·재현 폴더·`README.md` 색인 정합성을 확인합니다.

| # | 제목 | 날짜 | 재현 코드 |
| :---: | :--- | :---: | :--- |
| 1 | [Secretive SSH agent: short read drops sign requests ("communication with agent failed")](troubleshooting-1.md) | 2026-11-06 | [`troubleshooting-1/`](troubleshooting-1/) (`secretive_repro.py`, `framing_demo.c`) |
| 2 | [Oracle `ORA-01000` cursor leak on Java `Exception Propagation` (`stmt.close()` skipped in 2009 WAS vs 2026 HikariCP)](troubleshooting-2.md) | 2026-12-23 | [`troubleshooting-2/`](troubleshooting-2/) (`run_lab.py`, `src/lab/oracle2009/`, `27/27`) |

## 2. 저장소 구조

```text
troubleshooting/
├── troubleshooting.py          # 조회·검색·검증·생성 명령줄 도구 (~/githubs/bin/troubleshooting 심볼릭 링크 대상)
├── troubleshooting-1.md        # 사고 #1 원인 분석 및 실험 기록 (Secretive SSH agent short read)
├── troubleshooting-1/          # 사고 #1 재현 스크립트(secretive_repro.py) 및 C 데모(framing_demo.c)
├── troubleshooting-2.md        # 사고 #2 원인 분석 및 실험 기록 (2009 Oracle ORA-01000 · Exception Propagation)
├── troubleshooting-2/          # 사고 #2 재현 코드(2009/2026 런타임 교체), 바이트코드 실측, 공식 원전 43건 매니페스트
├── tests/                      # 명령줄 도구 단위 테스트 (test_troubleshooting_cli.py)
├── docs/                       # 문서 색인(README.md), 자주 쓰이는 진단 명령어(FREQUENT_DIAGNOSTIC_COMMANDS.md), 보안 경계, docsync
├── .docsync.json               # docsync v2 선언적 매니페스트 (meta_ops)
└── LICENSE                     # AGPL-3.0-only 라이선스
```

## 3. 빠른 시작

```bash
~/githubs/bin/troubleshooting list --json
~/githubs/bin/troubleshooting show 2
~/githubs/bin/troubleshooting search "ORA-01000" --json
~/githubs/bin/troubleshooting verify --strict
python3 troubleshooting-2/scripts/run_lab.py --runtime=compare
python3 -B -m unittest discover -s tests -p "test_*.py"
```

## 4. 문서 지도

| 구분 | 문서 · 경로 | 설명 |
| :--- | :--- | :--- |
| **전체 색인** | [`docs/README.md`](docs/README.md) | 저장소 내 운영 문서, 사고 기록, 진단 명령어, 도구·테스트 전체 목록 |
| **공용 진단 명령어** | [`docs/FREQUENT_DIAGNOSTIC_COMMANDS.md`](docs/FREQUENT_DIAGNOSTIC_COMMANDS.md) | Java Virtual Machine·데이터베이스·HTTP/TLS·ELF/eBPF·SSH 서명·무결성 자주 쓰이는 명령어 단일 기준표 |
| **보안 · 경계** | [`docs/security-boundary.md`](docs/security-boundary.md) | CLI 파일 원자성, `Secretive` 소켓·키 경계, `docsync` 선언 경계 |
| **사고 기록 #1** | [`troubleshooting-1.md`](troubleshooting-1.md) | `Secretive` SSH 에이전트 `short read` 원인 분석 및 실험 기록 ([`troubleshooting-1/`](troubleshooting-1/)) |
| **사고 기록 #2** | [`troubleshooting-2.md`](troubleshooting-2.md) | 2009년 Oracle `ORA-01000` 커서 누수 · `Exception Propagation` 재현 ([`troubleshooting-2/`](troubleshooting-2/)) |
| **명령줄 도구 구현** | [`troubleshooting.py`](troubleshooting.py) | `list`·`show`·`search`·`verify`·`new` 명령줄 도구 소스 |
| **검증 리포트** | [`docs/docsync/VERIFICATION.md`](docs/docsync/VERIFICATION.md) | `docsync` v2 기준 문서 매트릭스·포맷 검증 결과 |

## 5. 적용 경계 및 라이선스

- **적용 경계**: `troubleshooting.py`는 사고 기록의 목록·검색·색인 정합성·초안 생성만 담당하며, 각 사고의 C/Python 재현 코드 실행은 개별 `troubleshooting-N/` 디렉터리에서 수행합니다.
- **라이선스**: 본 저장소의 코드와 문서는 `AGPL-3.0-only`([`LICENSE`](LICENSE))를 따릅니다. 문서에 인용한 외부 코드(`OpenSSH`, `Secretive`, `man-pages`)는 각 원 저작자의 것이며 본문에 링크로 출처를 밝힙니다.
