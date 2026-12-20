---
id: DRAFT-4
title: >-
  Phase 1A 후속 — C 스택 버퍼 오버플로·pthread UB·FD 누수 수정, 공유 C ADT 모듈화 및
  ASan/UBSan/TSan·고급 테스트 7종
status: Draft
assignee: []
created_date: '2026-12-11T15:51:00Z'
updated_date: '2026-12-11T15:51:00Z'
labels:
  - phase1a
  - security
  - c-safety
  - oop
  - advanced-testing
dependencies: []
priority: high
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## 왜 필요한가 (Why — 기존 DRAFT-3과 비중복 신규 감사 결과)
2026-12-12 Phase 1A 읽기 전용 감사(`freeride/references/quality-audits/2026-12-12-workspace-maturity/phase1a/audit-claude-factory-repos.md`)에서 기존 `DRAFT-3`(`.sig` 충돌·대화형 hang·기본 멱등성·오프라인 프레이밍 PBT)에 포함되지 않은 **신규 C 메모리/동시성 P0 4건(스택 버퍼 오버플로·미초기화 `pthread_t` UB·FD 영구 누수·macOS 512KiB 스레드 스택 압박)·P1 4건, 공유 C ADT + Python OOP 구조화 및 Sanitizers/고급 테스트 7종** 과제가 실측 확인되었다. (`dev-toolchain decision-25`에 따라 `claude` 담당 저장소의 코드·설정은 직접 수정하지 않고 후속 draft 1장으로 위임한다.)

### 신규 적대적 엣지케이스 (P0 4건 + P1 4건)
1. **[P0 / EC-TS1] 스택 버퍼 오버플로 (`troubleshooting-1/framing_demo.c:120-126`, CERT C ARR30-C / STR31-C)**: `frame(m[64], s)`가 길이 상한 검증 없이 스택 버퍼에 기록하여 경계 초과 시 스택 손상.
2. **[P0 / EC-TS2] 미초기화 `pthread_t` UB (`framing_demo.c:194-205` 및 `REASSEMBLE_C:137-140,162-163`, CERT C ERR33-C)**: `pthread_create` 실패 시 미초기화 `pthread_t`에 대해 `pthread_join`/`pthread_detach`를 호출하는 C 정의되지 않은 동작(UB).
3. **[P0 / EC-TS3] `connect()` 실패 시 `agent` FD 영구 누수 (`REASSEMBLE_C:134`)**: 실패 경로에서 `close(agent)`가 누락되어 반복 실패 시 `EMFILE` 고갈.
4. **[P0 / EC-TS4] macOS 보조 스레드 512KiB 스택 압박 (`REASSEMBLE_C:93,104`)**: `256 KiB __thread` + `64 KiB` 스택 버퍼 조합이 macOS 기본 보조 스레드 스택(512 KiB)을 위태롭게 압박.
5. **[P1 / EC-TS5] `sun_path[104]` 조용한 절삭 및 `read()` `EINTR` 재시도 누락**: 긴 소켓 경로가 NUL 없이 잘리거나 시그널 인터럽트 시 즉시 실패.
6. **[P1 / EC-TS6] `recv_exact` O(N^2) `bytes +=` 메모리/CPU DoS (`secretive_repro.py`)**: 1바이트씩 분할 수신 시 이차 복사 비용 발생.
7. **[P1 / EC-TS7] `split_client_to_agent`의 `SHUT_RDWR`로 인한 응답 절단**: 클라이언트가 요청 전송 후 half-close(`SHUT_WR`)할 때 `SHUT_RDWR`을 호출해 에이전트 응답 스트림까지 조기 종료.
8. **[P1 / EC-TS8] `wait_for_socket` `os.path.exists` TOCTOU · `time.time()` 벽시계 · 미검증 CLI 인자 · 무제한 `p.wait()` · POSIX 제거 함수 `usleep()` 사용**.

## 어떻게 동작하는가 (How — 공유 C ADT · Python Context Manager · 개명 · 고급 테스트 7종)
- **OOP / 모듈화 (3개 대상, `TLPI` · `전문가를 위한 C` · 파울러 `Extract Class`)**:
  1. `ssh_agent_framer.{h,c}` 공유 C ADT: `framing_demo.c`와 `REASSEMBLE_C` 간 중복 프레이밍 로직을 단일 C 모듈로 통합, 경계 검사(`len > MAX_LEN` 명시 오류), 힙/명시적 컨텍스트 버퍼(스택 압박 제거), `EINTR` 루프, `sun_path` 길이 사전 검증, `pthread_create` 성공 플래그 추적, `nanosleep` 대체.
  2. `FramingRelay` Python Context Manager: `bytearray` + `memoryview` O(N) 수신, 대칭적 `SHUT_WR` half-close, `time.monotonic()` + `connect()` 기반 소켓 준비 대기, 리소스 결정론적 정리.
  3. `SigningExperimentRunner` & `IsolatedStepWorkdir`: 단계별 격리 디렉터리, `timeout` 강제, CLI 인자 검증.
- **가독성 식별자 개명 (10건, `읽기 쉬운 코드` · `PEP 8` · `Code Complete 2`)**: 혼동 위험 변수 `l`(숫자 `1`과 혼동) 등 10건(`audit-claude-factory-repos.md` §3.5 명세) 개명.
- **고급 테스트 7종 + C Sanitizers (시나리오 M-5, S-5, MR-5, D-5, P-5, F-5, C-5)**:
  1. **Mutation (C 경계 변이 / Mull)**: `ssh_agent_framer.c` 경계 연산자(`len > MAX_LEN` → `>=`, `used - off >= 4` → `>`) **100% 킬**.
  2. **Stateful / Model-Based (Hypothesis `RuleBasedStateMachine`)**: `SendBytes(slice)`/`SendValidFrame(0..MAX_LEN)`/`SendOversized`/`HalfClose` 시퀀스 프레이밍 상태 기계 검증.
  3. **Metamorphic (Chen et al. 2018)**: 동일 바이트 스트림의 임의 청크 재분할(1B, 2+2B, 복합 2프레임) 출력 무손실 동치 검증.
  4. **Differential (McKeeman 1998)**: 4-way 차분(직접 연결 vs Python 분할 릴레이 vs C 재조립 프록시 vs 로컬 `ssh-agent -D`).
  5. **Combinatorial Pairwise (t=2, `allpairspy`/stdlib)**: 5인자 `[프레임길이(0/1/4/65535/262144/262145), 청크분할, 지연(0/10ms), 종료방식(정상/SHUT_WR/RST), 동시성]` 2-way 커버링 어레이.
  6. **Fault-Injection / Signal Chaos + Clang Sanitizers**: **`-fsanitize=address,undefined` (ASan/UBSan)** 및 **`-fsanitize=thread` (TSan)** 빌드 게이트 필수 통과, `RLIMIT_NOFILE=32` FD 누수 스트레스, `SIGUSR1` `EINTR` 폭풍, `SIGTERM` 정리 검증.
  7. **Concurrency / TOCTOU**: TSan 하 32-클라이언트 동시 프록시 스트레스 + 지연 `listen()` 소켓 준비 TOCTOU 테스트.

## 무엇으로 확인하는가 (Verify)
- `clang -Wall -Wextra -Werror -fsanitize=address,undefined` 및 `-fsanitize=thread` 빌드·테스트 **0 warning / 0 sanitizer error**.
- `RLIMIT_NOFILE=32` 하 100회 `connect()` 실패 반복 후 FD 수 불변(누수 0).
- Python 3.9/3.14에서 `unittest` 및 `pytest -p no:cacheprovider` + 고급 테스트 7종 100% 통과, `ruff check` 0건, `source-header lint --strict` 0건.

## 어디까지이고 한계는 무엇인가 (Limit & Trade-off)
- 기존 `DRAFT-3`(`.sig` 충돌·대화형 hang·오프라인 기본 PBT)과 중복하지 않으며, C 메모리/동시성 안전성(CERT C/Sanitizers)·공유 ADT·고급 테스트 7종에 집중한다.
- macOS Secure Enclave 하드웨어 실기(Secretive) 의존 테스트는 로컬 `ssh-agent -D` 및 모의 Unix 도메인 소켓으로 대체해 CI/오프라인 재현성을 100% 확보한다.
- 참고 근거: `freeride/references/quality-audits/2026-12-12-workspace-maturity/phase1a/audit-claude-factory-repos.md`.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 EC-TS1~TS4 C 안전성 P0 수정: framing_demo.c 스택 버퍼 오버플로 제거, pthread_create 실패 시 join/detach UB 제거, connect() 실패 시 agent FD close, macOS 보조 스레드 스택 압박 해소(힙/컨텍스트 버퍼)
- [ ] #2 EC-TS5~TS8 수정: sun_path[104] 사전 길이 검증 및 EINTR 재시도 루프, O(N) bytearray/memoryview recv_exact, 대칭 SHUT_WR half-close, connect() 기반 소켓 대기 및 monotonic clock/nanosleep 적용
- [ ] #3 모듈화 3개 대상(ssh_agent_framer.{h,c} 공유 ADT, FramingRelay Context Manager, SigningExperimentRunner/IsolatedStepWorkdir) 및 l 포함 식별자 10건 개명 완료
- [ ] #4 Clang ASan/UBSan/TSan 게이트 0 오류 + 고급 테스트 7종(C 경계 변이 100%, Hypothesis Stateful, Metamorphic 임의 재분할, 4-way Differential, Pairwise 5인자, RLIMIT_NOFILE/SIGUSR1 Fault, 32-client TSan Concurrency) 통과
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [ ] #1 Clang -Wall -Wextra -Werror + ASan/UBSan/TSan 테스트 100% 통과 및 FD 누수 0건
- [ ] #2 Python 전체 테스트(unittest + pytest) 통과, ruff check 0건, source-header lint --strict 0건
- [ ] #3 기존 DRAFT-3과 중복 없이 1커밋 단위로 정리
<!-- DOD:END -->
