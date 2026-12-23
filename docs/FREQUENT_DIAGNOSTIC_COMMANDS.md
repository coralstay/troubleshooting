---
title: frequent-diagnostic-commands
description: Java Virtual Machine·데이터베이스·HTTP/TLS·네이티브 ELF/eBPF·SSH 서명·무결성·워크스페이스 거버넌스 전반에서 자주 쓰이는 진단 및 실측 검증 명령어 단일 기준표
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-23'
updated_date: '2026-12-23'
---

<!-- [왜] 바이트코드·런타임 예외 전파·데이터베이스 커서/잠금·HTTP 계약·ELF/eBPF 바이너리·SSH 서명·해시 무결성 확인 명령어가 여러 저장소에 흩어져 있어, 장애 분석과 실측 검증 시 단일 저장소(troubleshooting)에서 즉시 꺼내 쓸 수 있는 기준표가 필요하다. -->
<!-- [동작] 7개 진단 영역별 자주 쓰이는 명령어와 확인 포인트를 표·코드 블록으로 정리하고, 로컬 macOS/OpenJDK 25 실측 확인 명령과 Linux·실서버 타깃 전용 명령의 실행 경계를 구분해 명시한다. -->
<!-- [확인] 로컬 OpenJDK 25.0.2(javac/javap/java/jdeps/jcmd/jstat), macOS 기본 도구(xmllint/shasum/objdump/nm/curl/git), ~/githubs/bin 도구(rg/docsync/source-header/dev-toolchain/troubleshooting) 동작을 확인했으며, docsync check --strict . 및 source-header lint --strict . 통과로 정합성을 검증한다. -->
<!-- [한계] readelf·llvm-dwarfdump·bpftool·/proc/<pid>/maps 및 실운영 Oracle/PostgreSQL SQL은 Linux 또는 실서버 타깃 환경 기준이며 로컬 macOS 호스트에서는 미검증이다. -->

# 자주 쓰이는 진단 · 검증 명령어 모음 (`Frequent Diagnostic Commands`)

장애 분석·근본 원인 재현·코드 실측 시 여러 저장소에서 공통으로 자주 사용하는 명령어를 `troubleshooting` 저장소 한곳에 모은 단일 기준표입니다.

---

## 1. Java / Java Virtual Machine (자바 가상 머신) 정적 바이트코드 · 클래스 파일 (`javac`, `javap`, `jdeps`)

| 목적 | 명령어 | 확인 내용 |
| :--- | :--- | :--- |
| 디버그 테이블 포함 컴파일 | `javac -g -Xlint:all -Werror -d build/classes <소스>.java` | `LineNumberTable`(줄 번호)과 `LocalVariableTable`(지역 변수 슬롯 <-> 변수명) 포함 컴파일 |
| 바이트코드 + `Exception table` | `javap -c -p -cp build/classes <FQCN>` | `private` 메서드 포함 명령어(`athrow`, `invokeinterface`)와 `from`/`to`/`target`/`type` 예외 점프 테이블 확인 |
| 소스 줄 번호 + 변수 슬롯 매핑 | `javap -c -l -p -cp build/classes <FQCN>` | `astore 4`/`5`/`6` 슬롯이 어느 자바 변수·소스 줄 번호에 대응하는지 확인(`javac -g` 빌드 필요) |
| 클래스 파일 전체 상세 | `javap -v -p -cp build/classes <FQCN>` | `major version`(`69`=Java 25, `49`=JDK 5.0), `Constant pool`, `StackMapTable`, `stack`/`locals` 확인 |
| JVM 내부 타입 디스크립터 | `javap -s -p -cp build/classes <FQCN>` | 메서드 내부 시그니처(`(JL...;)Ljava/lang/String;`) 확인 |
| `.class` 경로 · 크기 · `SHA-256` | `javap -sysinfo -cp build/classes <FQCN>` | 로드 대상 클래스 파일의 실제 경로, 바이트 크기, 수정 시각, 체크섬 확인 |
| 표준 JDK API 시그니처 확인 | `javap -p java.lang.Throwable java.sql.Statement javax.sql.PooledConnection` | 로컬 JDK의 표준 인터페이스·메서드 선언(`addSuppressed`, `isClosed`, `close`) 직접 대조 |
| 모듈 · 외부 의존성 점검 | `jdeps -s build/classes` | 컴파일 결과물이 의존하는 JDK 모듈(`java.base`, `java.sql`, `java.xml`) 및 외부 JAR 확인 |

---

## 2. Java Virtual Machine (자바 가상 머신) 런타임 예외 전파 · 플래그 · 스레드 · 힙 (`java -Xlog`, `-XX`, `jcmd`, `jstack`, `jstat`)

| 목적 | 명령어 | 확인 내용 |
| :--- | :--- | :--- |
| 런타임 예외 전파(`BCI` 점프) 추적 | `java -Xlog:exceptions=info -cp build/classes <MainClass>` | HotSpot JVM에서 예외 발생 `bci`, 매칭된 핸들러 `BCI`, `athrow` 전파 이벤트 실시간 추적 |
| 클래스 · 동적 프록시 로딩 추적 | `java -Xlog:class+load=info -cp build/classes <MainClass>` | 클래스 및 `java.lang.reflect.Proxy` 동적 프록시 로딩 순서·출처 확인 |
| 바이트코드 검증기 로그 | `java -Xlog:verification=info -cp build/classes <MainClass>` | 클래스 로드 시 `StackMapTable` 기반 타입 검증 통과 여부 확인 |
| Just-In-Time (적시) 컴파일 추적 | `java -XX:+PrintCompilation -cp build/classes <MainClass>` | C1/C2 계층 컴파일 대상 메서드 및 바이트코드 크기 확인 |
| 최종 적용 JVM 플래그 확인 | `java -XX:+PrintFlagsFinal -version \| grep -E "UseCompactObjectHeaders\|UseG1GC\|AOTCache\\b"` | Java 25 압축 객체 헤더, G1GC, Ahead-of-Time Cache 등 실제 적용 값 확인 |
| 통합 로깅 태그 목록 조회 | `java -Xlog:help` | `Unified JVM Logging`(`exceptions`, `verification`, `class`, `gc`, `safepoint` 등) 지원 태그 전체 조회 |
| 실행 중 JVM 프로세스 목록 | `jcmd -l` | 로컬 실행 중인 JVM 프로세스 식별자(`PID`)와 메인 클래스 확인 |
| 플랫폼 스레드 덤프 | `jcmd <PID> Thread.print` (또는 `jstack <PID>`) | 커넥션 풀 대기(`WAITING`/`TIMED_WAITING`), 데드락, 블로킹 호출 스택 확인 |
| 가상 스레드 포함 JSON 덤프 | `jcmd <PID> Thread.dump_to_file -format=json /tmp/threads.json` | Java 21+ 가상 스레드(`VirtualThread`) 계층 구조와 마운트 상태 확인 |
| 힙 클래스 히스토그램 | `jcmd <PID> GC.class_histogram` | 미해제 `PreparedStatement`/`ResultSet` 등 객체 인스턴스 수·메모리 점유 진단 |
| JVM 플래그 · 가비지 컬렉션 추이 | `jcmd <PID> VM.flags` / `jstat -gcutil <PID> 1000` | 실행 중 프로세스 플래그 및 `1000ms` 주기 가비지 컬렉션 영역 점유율 확인 |

---

## 3. 데이터베이스 진단 (`Oracle Database` · `PostgreSQL 18`)

### 3-1. Oracle Database (커서 상한 · `ORA-01000` 추적, 실서버 타깃)

```sql
SHOW PARAMETER open_cursors;

SELECT s.sid, s.serial#, s.username, s.machine, s.program, st.value AS opened_cursors_current
FROM v$sesstat st, v$statname sn, v$session s
WHERE st.statistic# = sn.statistic#
  AND sn.name = 'opened cursors current'
  AND st.sid = s.sid
ORDER BY st.value DESC;

SELECT oc.sid, oc.user_name, oc.sql_id, oc.sql_text
FROM v$open_cursor oc
WHERE oc.sid = &target_sid;
```

### 3-2. PostgreSQL 18 (연결 포화 · 잠금 대기 · 실행 계획, `psql` 실서버/컨테이너 타깃)

```sql
-- 1. 활성 연결 및 상태별 세션 분포(커넥션 풀 포화 진단)
SELECT state, wait_event_type, wait_event, count(*)
FROM pg_stat_activity
GROUP BY state, wait_event_type, wait_event
ORDER BY count(*) DESC;

-- 2. 블로킹 중인 잠금(FOR UPDATE / FOR NO KEY UPDATE 대기 트리)
SELECT pid, usename, state, wait_event_type, wait_event,
       now() - query_start AS elapsed, left(query, 120) AS query_head
FROM pg_stat_activity
WHERE wait_event_type = 'Lock' OR state = 'idle in transaction'
ORDER BY elapsed DESC;

-- 3. 파티션 프루닝·인덱스·버퍼 실측 실행 계획
EXPLAIN (ANALYZE, BUFFERS) <SQL>;
```

---

## 4. HTTP · TLS · REST API · 관측성 지표 검증 (`curl`)

| 목적 | 명령어 | 확인 내용 |
| :--- | :--- | :--- |
| 프로토콜 · 보안 헤더 · `Alt-Svc` 확인 | `curl -sSI --http2 <URL>` | `HTTP/2` 협상, `Strict-Transport-Security`, `Cache-Control`, `Alt-Svc`(`HTTP/3` 광고) 확인 |
| 조건부 요청(`ETag` -> `304`) 검증 | `curl -sSi -H "Authorization: Bearer $TOKEN" -H 'If-None-Match: "<ETAG>"' <URL>/api/v1/rules` | `RFC 9110` 조건부 재검증 `304 Not Modified` 및 `Cache-Control: private, no-cache` 확인 |
| 키셋 `Link` 헤더(`RFC 8288`) 확인 | `curl -sSi -H "Authorization: Bearer $TOKEN" "<URL>/api/v1/reports/ledgers?limit=20" \| grep -iE "^(HTTP/\|link:\|cache-control:)"` | `Link: <...>; rel="next"` 및 `Cache-Control: no-store, private` 확인 |
| 표준 오류(`RFC 9457`) 응답 확인 | `curl -sSi <URL>/api/v1/nonexistent \| head -n 25` | `Content-Type: application/problem+json` 및 `type`/`title`/`status`/`detail` 구조 확인 |
| `Micrometer` / `Prometheus` 지표 확인 | `curl -s http://localhost:8080/actuator/prometheus \| grep -E "^(hikaricp_connections\|jvm_threads_live\|resilience4j_circuitbreaker_state)"` | 커넥션 풀 활성·대기 수, JVM 스레드 수, 회로 차단기 상태 실시간 확인 |

---

## 5. 네이티브 ELF · DWARF · AArch64 · Extended Berkeley Packet Filter (확장 버클리 패킷 필터)

> 참고: `objdump`와 `nm`은 로컬 macOS(`/usr/bin/`)에서 동작하며, `readelf` · `llvm-dwarfdump` · `bpftool` · `/proc/<pid>/maps`는 **Linux 타깃(예: Rocky Linux 9.8)** 명령어입니다.

| 목적 | 명령어 | 대상 환경 · 확인 내용 |
| :--- | :--- | :--- |
| 함수 기계어 · raw 인코딩 역어셈블 | `objdump -d <binary>` *(Linux: `objdump -d --show-raw-insn <binary>`)* | 함수 에필로그(`RET`/`RETAA`/`B` tail-call) 오프셋 및 32비트 명령어 워드 확인 |
| 심볼 테이블 조회 | `nm -C <binary>` | 디맹글링된 C/C++ 함수 심볼과 주소 확인 |
| ELF 정적·동적 심볼 테이블 | `readelf -sW <binary>` | `.symtab` / `.dynsym`의 `st_value` · `st_size` 확인 *(Linux 타깃)* |
| ELF 섹션 헤더 (`.eh_frame` 유무) | `readelf -SW <binary>` | 스트립 바이너리에서 `.eh_frame` / `.eh_frame_hdr` 잔존 확인 *(Linux 타깃)* |
| `.eh_frame` CIE / FDE 함수 경계 복원 | `readelf --debug-dump=frames-interp <binary>` | `pc_begin`..`pc_range` FDE 범위 및 스택 언와인드 CFI 규칙 확인 *(Linux 타깃)* |
| DWARF 소스 줄 번호 테이블 | `llvm-dwarfdump --debug-line <binary>` | 가상 주소 오프셋 <-> 소스 파일·줄 번호 매핑 확인 *(Linux 타깃)* |
| 프로세스 가상 메모리 맵(PIE/ASLR) | `cat /proc/<PID>/maps` | 실행 세그먼트 `vma_start` 및 `file_off` 역매핑 기준 확인 *(Linux 타깃)* |
| 커널 적재 eBPF 바이트코드 덤프 | `sudo bpftool prog dump xlated id <PROG_ID> linum` | 검증기 통과 후 커널 내 변환된 BPF 명령어 및 소스 줄 매핑 확인 *(Linux 타깃)* |
| 커널 BTF 타입 정보 조회 | `bpftool btf dump file /sys/kernel/btf/vmlinux format c \| grep -A 20 "struct sk_buff {"` | CO-RE 재배치 대상 커널 구조체 필드 레이아웃 실측 *(Linux 타깃)* |

---

## 6. Secure Shell (보안 셸) 서명 · XML · 해시 무결성 · 원문 검색 (`GIT_TRACE`, `ssh-keygen`, `shasum`, `xmllint`, `rg`)

| 목적 | 명령어 | 확인 내용 |
| :--- | :--- | :--- |
| Git SSH 서명 호출 추적 | `GIT_TRACE=1 git commit -S -m "<msg>"` | `git`이 호출하는 실제 `ssh-keygen -Y sign` 인자·임시 버퍼 경로 추적 |
| SSH 에이전트 등록 키 목록 확인 | `ssh-add -L` | 현재 `SSH_AUTH_SOCK` 에이전트가 노출하는 공개키 목록 확인 |
| 단독 파일 SSH 서명 테스트 | `ssh-keygen -Y sign -n git -f <key.pub> <file>` | `git`을 거치지 않고 `ssh-keygen` -> 에이전트 통신만 분리 재현 |
| macOS 에이전트 실시간 로그 추적 | `log stream --predicate 'process == "SecretAgent"' --level debug` | `Secretive` 에이전트 프레임 수신·세션 종료 로그 실시간 관찰 |
| 파일 `SHA-256` 무결성 확인 | `shasum -a 256 <file_or_glob>` | 오프라인 원전·매니페스트(`MANIFEST.json`) 바이트 무결성 검증 |
| XML 문법 유효성 확인 | `xmllint --noout <file>.xml` | `struts-config.xml` · `datasource.xml` 등 XML 구문 오류 0건 확인 |
| 오프라인 원전·코드 고속 검색 | `rg -n --glob '!**/*.bak' "<패턴>" <경로>` | 백업(`*.bak`) 제외 조건으로 원문 조항·심볼 고속 검색 |

---

## 7. `~/githubs/bin` 워크스페이스 검증 · 거버넌스 명령어

| 목적 | 명령어 | 확인 내용 |
| :--- | :--- | :--- |
| 장애 기록 조회 · 검색 · 검증 | `~/githubs/bin/troubleshooting list` / `show <N>` / `search "<키워드>"` / `verify --strict` | `troubleshooting-N.md` 목록·섹션·재현 폴더·`README.md` 색인 정합성 점검 |
| 저장소 담당 에이전트 확인 | `dev-toolchain workspace owner <경로>` | `workspace/repos.tsv` 기준 저장소 담당(`antigravity` / `claude` / `unknown`) 확인 |
| 공용 도구 60종 감사 | `cli-catalog verify --strict && dev-toolchain workspace tools audit` | `~/githubs/bin` 심볼릭 링크·카탈로그·README 정합성 검증 |
| 문서 매트릭스 · 포맷 검증 | `docsync check --strict .` | 프로젝트 유형별 필수 문서·5단 대문·상대 링크·사실 원장 정합성 검증 |
| YAML 헤더 · 4절 주석 린트 | `source-header lint --strict .` | 파일 머리 YAML 및 `[왜][동작][확인][한계]` 4절 규격 검증 |
| 비밀 유출 · 워크플로 정적 검사 | `gitleaks detect --no-git` / `actionlint` | 시크릿 유출 및 GitHub Actions YAML·내장 셸 결함 차단 |

---

## 8. 본 저장소 사고 기록 및 관련 문서 연결

- **사고 기록 #1**: [`troubleshooting-1.md`](../troubleshooting-1.md) — Secretive SSH agent `short read` 서명 드롭 분석 및 C/Python 재현
- **사고 기록 #2**: [`troubleshooting-2.md`](../troubleshooting-2.md) — 2009년 Oracle `ORA-01000` 커서 누수 · `Exception Propagation` 및 `2009`/`2026` 런타임 비교 재현
  - 바이트코드 `Exception table` 실측: [`troubleshooting-2/docs/BYTECODE_EVIDENCE.md`](../troubleshooting-2/docs/BYTECODE_EVIDENCE.md)
  - 2009년 공식 원전 `43`건 색인: [`troubleshooting-2/docs/OFFICIAL_REFERENCES_2009.md`](../troubleshooting-2/docs/OFFICIAL_REFERENCES_2009.md)
  - 오프라인 원전 재수집·무결성 안내: [`troubleshooting-2/ref/README.md`](../troubleshooting-2/ref/README.md)
