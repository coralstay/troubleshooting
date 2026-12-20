---
id: DRAFT-3
title: troubleshooting-1 재현 코드 멱등성·리소스 누수 수정 및 오프라인 회귀·프레이밍 프로퍼티 테스트 구축
status: Draft
assignee: []
created_date: '2026-12-11T13:38:00Z'
updated_date: '2026-12-11T13:38:00Z'
labels:
  - testing
  - idempotency
  - pbt
  - regression
dependencies: []
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## 배경 (Why)
2026-12-11 읽기 전용 감사 결과, `troubleshooting-1/framing_demo.c`와 `troubleshooting-1/secretive_repro.py` 모두 자동 테스트가 0건이며 다음 멱등성·충돌·리소스 누수 결함이 실측 확인되었다.

1. **`secretive_repro.py:sign_once` `.sig` 파일 충돌·대화형 행(hang) 결함 (`secretive_repro.py:247-260,335-341,357`)**: `sequential()` 4단계(`direct`, `split`, `split + reassemble`, `control`)와 `concurrent_signs()` 2단계(`direct`, `reassemble`)가 모두 같은 `workdir`(`tmp`)와 같은 파일명(`msg0..`, `msg1000..`)을 재사용하며 기존 `.sig`를 지우지 않고 `stdin=subprocess.DEVNULL`도 주지 않는다. 실측 결과 2회차 `ssh-keygen -Y sign` 호출 시 `/tmp/.../msg0.sig already exists. Overwrite (y/n)?` 프롬프트가 발생해 TTY에서는 **무한 대기(hang)**하고, EOF에서는 `.sig`를 갱신하지 않은 채 `rc=0`을 돌려준다.
2. **`framing_demo.c` 고정 소켓 경로 충돌·비정상 종료 잔여물 (`framing_demo.c:40,70,182-208`)**: `/tmp/framing_demo.sock`을 하드코딩해 동시 실행 시 서로의 리스닝 소켓을 `unlink`하며, 중간 종료(`SIGINT`/`SIGTERM`) 시 `/tmp/framing_demo.sock`이 남는다. 또한 `fixed_serve()`가 비스레드안전 `static` 버퍼를 쓰며, 재조립 결과를 기계적으로 검증해 종료 코드에 반영하는 단언이 없다.
3. **`secretive_repro.py` 소켓 FD 누수·상한 누락 (`secretive_repro.py:180-234`)**: `split_client_to_agent`·`copy_agent_to_client`가 `shutdown()`만 호출하고 `.close()`를 빠뜨려 동시 부하에서 FD가 누수되며, `split_client_to_agent:195`에 `MAX_LEN` 상한 검사가 없어 악의적/손상된 길이 헤더로 메모리 고갈이 가능하다. `start_split_relay`는 `agent.connect()` 실패 시 `client`를 닫지 않고 accept 스레드가 영구 중단된다. 내장 `REASSEMBLE_C:162`도 `pthread_create` 실패 시 `client` FD를 누수한다.
4. **오프라인 회귀·프로퍼티 기반 테스트(PBT) 부재**: Secretive/Touch ID 없이도 `framing_demo.c`와 내장 `REASSEMBLE_C` + `split_client_to_agent` + OpenSSH `ssh-agent` 대조군을 자동 검증할 수 있으나 테스트 스위트가 전혀 없다.

## 제안 동작 (How)
- `secretive_repro.py:sign_once`가 단계별 격리 서브디렉터리 또는 고유 파일명(또는 실행 전 `.sig` 삭제 + `stdin=subprocess.DEVNULL`)을 사용해 반복·동시 실행 시 `Overwrite (y/n)?` 충돌이 원천 차단되도록 수정한다.
- `secretive_repro.py`의 릴레이 소켓을 `finally`에서 `.close()`하고, `split_client_to_agent`에 `MAX_LEN`(256 KiB) 상한과 `start_split_relay` 연결 실패 복구, `REASSEMBLE_C`의 `pthread_create` 실패 시 `close(c)` 및 종료 정리 처리를 추가한다.
- `framing_demo.c`가 `socketpair(AF_UNIX, SOCK_STREAM, 0, fds)` 또는 PID/mkdtemp 기반 고유 소켓 경로를 사용해 동시 실행·중단 시에도 `/tmp` 잔여물과 충돌이 없도록 개선하고, `fixed_serve`의 버퍼를 호출별 지역/동적 할당으로 바꾼다.
- `tests/test_troubleshooting_1.py`(오프라인 자동 테스트, Secretive 불필요)를 추가해 ① `framing_demo.c` 및 내장 `REASSEMBLE_C`의 `cc -Wall -Wextra` 무경고 컴파일·실행 회귀 검증, ② OpenSSH `ssh-agent` + 임시 ed25519 키로 `sign_once` 다단계 연속 실행 멱등성 검증, ③ 임의 길이(`0`, `1`, `MAX_LEN`, 랜덤 페이로드) 프레임 시퀀스를 임의 청크(1바이트·헤더 분할·복합 결합·불완전 말미·`MAX_LEN+1` 초과)로 분할해 `REASSEMBLE_C`와 `recv_exact`에 통과시키는 프레이밍 프로퍼티 기반 테스트(`reassemble(split(encode(frames))) == frames`)를 구축한다.

## 적용 경계 및 한계 (Limit)
- 타 에이전트 담당 저장소 규약(`decision-25`)에 따라 `antigravity`가 초안 1장만 작성하고 코드·설정은 수정하지 않음 — 담당 `claude` 에이전트가 검토·승격 후 반영한다.
- 실제 Secretive 앱/Touch ID 하드웨어 서명은 오프라인 자동 테스트 범위에서 제외하고, OpenSSH `ssh-agent` + 모의 에코 서버로 프레이밍·재조립 계약을 100% 검증한다.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 secretive_repro.py의 sign_once가 동일 workdir/다단계·동시 실행에서도 ssh-keygen 'Overwrite (y/n)?' 프롬프트나 행 없이 멱등하게 동작함이 OpenSSH ssh-agent 기반 테스트로 검증된다
- [ ] #2 secretive_repro.py 릴레이의 소켓 close 처리, split_client_to_agent MAX_LEN 상한, REASSEMBLE_C pthread_create 오류 처리 회귀 테스트가 통과한다
- [ ] #3 framing_demo.c가 고정 /tmp/framing_demo.sock 충돌 없이(socketpair 또는 고유 경로) cc -Wall -Wextra 무경고 컴파일 및 동시 2프로세스 실행에서 잔여 파일 없이 성공한다
- [ ] #4 임의 바이너리 프레임 시퀀스와 임의 청크 분할(1바이트·헤더 분할·다중 결합·0바이트·MAX_LEN 경계·MAX_LEN+1 초과)에 대해 REASSEMBLE_C와 recv_exact의 무손실 왕복 불변식을 검증하는 오프라인 프로퍼티 기반 테스트가 통과한다
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [ ] #1 Secretive/Touch ID 없는 오프라인 환경에서 PYTHONDONTWRITEBYTECODE=1 pytest -p no:cacheprovider(또는 python3 -B -m unittest) 전체 테스트 통과 로그를 확인한다
- [ ] #2 실행 전후 /tmp에 잔여 소켓·임시 파일이 남지 않음을 확인한다
<!-- DOD:END -->
