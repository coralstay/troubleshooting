#!/usr/bin/env python3
# ---
# title: run_lab
# description: 2009년 WAS 풀과 2026년 현대 HikariCP 런타임을 교체하며 Oracle ORA-01000 장애 코드(F1~F7, M1~M4)를 재현하는 실행기
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-23'
# updated_date: '2026-12-24'
# ---
# [왜] 저장소를 분리하지 않고 --runtime=2009|2026|compare 인자만으로 동일 장애 코드가
#   2009년 WAS 풀과 2026년 현대 HikariCP 풀에서 어떻게 다르게 터지는지 단일 명령으로 비교·재현해야 한다.
# [동작] src/lab/oracle2009/*.java를 -g -Xlint:all -Werror로 컴파일하고
#   Ora01000IncidentReproducer --runtime=<mode>를 실행한 뒤 javap -c -p 실측과 JVM 진단 명령어 레퍼런스로 docs/BYTECODE_EVIDENCE.md를 생성한다.
# [확인] python3 scripts/run_lab.py (--runtime=2009, --runtime=2026, --runtime=compare) 실행 시 종료 코드 0, 27/27 PASS, javap/Xlog/jdeps/jcmd 검증 완료.
# [한계] 로컬 OpenJDK 25 javac 바이트코드를 출력하므로 JDK 1.4/1.5의 jsr/ret 대신 인라이닝된 finally 바이트코드를 보여준다.
from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
BUILD_CLASSES_DIR = REPO_ROOT / "build" / "classes"
DOCS_DIR = REPO_ROOT / "docs"
BYTECODE_DOC_PATH = DOCS_DIR / "BYTECODE_EVIDENCE.md"

LEGACY_TARGET_METHODS = [
    ("장애 코드 F1 — `try` 본문 끝에만 `stmt.close()` 배치 (JLS §14.1 Abrupt Completion)", "failureF1CloseAtEndOfTryOnly"),
    ("장애 코드 F2 — `catch` 블록 안에만 `stmt.close()` 배치 (정상 경로 누수 + 예외 마스킹)", "failureF2CloseInsideCatchOnly"),
    ("장애 코드 F4 — 2009년 평면 `finally` (`rs.close(); stmt.close(); conn.close();`, JLS §14.20.2)", "failureF4FlatFinallyWithoutGuard"),
    ("장애 코드 F6 — `rs.close()`만 호출하고 `stmt.close()` 누락 (Oracle 10g JDBC `basic.htm#i1006632`)", "failureF6CloseResultSetOnlyWithoutStatementClose"),
    ("수정 코드 R1 — 2009년 Java 5 정석 (`finally` 내부 자원별 독립 `closeQuietly`)", "referenceR1Java5IsolatedFinally"),
    ("사후 대조군 R3 — 2011년 Java 7 `try-with-resources` (`JLS §14.20.3`, `addSuppressed`)", "referenceR3Java7TryWithResources"),
]

MODERN_TARGET_METHODS = [
    ("현대 장애 M1 — `Stream<T>`을 `try-with-resources` 없이 소비 (`Stream.close()` 바이트코드 부재)", "failureM1UnclosedStreamQuery"),
    ("현대 정석 R4 — `try (Stream<T>)` 적용 (`Stream.close()` 자동 호출 + `addSuppressed`)", "referenceR4SafeTryWithResourcesStream"),
]


def run_command(command: list[str]) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        if result.stdout:
            sys.stdout.write(result.stdout)
        if result.stderr:
            sys.stderr.write(result.stderr)
        raise SystemExit(result.returncode)
    return result


def extract_method_block(disassembly: str, method_name: str) -> str:
    pattern = re.compile(
        rf"(public [^\n]+ {re.escape(method_name)}\([^\n]*\n.*?)(?=\n  (?:public|private|protected)\s|\n\}})",
        flags=re.DOTALL,
    )
    match = pattern.search(disassembly)
    if not match:
        raise RuntimeError(f"Method block not found in javap output: {method_name}")
    return match.group(1).strip()


def write_bytecode_evidence(legacy_disasm: str, modern_disasm: str) -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        "---",
        "title: troubleshooting-2-bytecode-evidence",
        "description: '2009년 Oracle ORA-01000 장애(F1~F6) 및 현대 Stream 누수(M1·R4) 바이트코드 Exception table 실측과 JVM 진단 명령어'",
        "authors: [coralstay, ai-antigravity]",
        "license: AGPL-3.0-only",
        "status: draft",
        "created_date: '2026-12-23'",
        "updated_date: '2026-12-23'",
        "---",
        "",
        "<!-- [왜] Java에서 stmt.close()와 Stream.close() 누락이 Abrupt Completion과 Exception table 점프로 이어지는 물리적 근거를 javac 산출 바이트코드로 직접 확인해야 한다. -->",
        "<!-- [동작] OpenJDK 25.0.2 javac -g 빌드 결과에 대한 javap -c -p 역어셈블 결과와 바이트코드·런타임 예외 전파·프로세스 진단용 JVM/JDK 명령어를 함께 수록한다. -->",
        "<!-- [확인] python3 troubleshooting-2/scripts/run_lab.py --runtime=compare 실행으로 결정론적 재생성과 27/27 PASS, source-header lint --strict 통과를 확인한다. -->",
        "<!-- [한계] 로컬 OpenJDK 25 javac는 finally를 인라인 복제하므로 JDK 1.4/1.5의 jsr/ret 서브루틴 실물 바이트코드 대조는 미검증이다. -->",
        "",
        "# Java Virtual Machine (자바 가상 머신) 바이트코드 `Exception table` 실측 및 JVM 진단 명령어",
        "",
        "## 1. 바이트코드 · 예외 전파 · 런타임 확인용 JVM / JDK 명령어",
        "",
        "아래 명령어는 로컬 `OpenJDK 25.0.2` 환경에서 `troubleshooting-2/`(`build/classes`)를 대상으로 직접 실행해 동작을 확인했습니다. `scripts/run_lab.py`는 `javac -g -Xlint:all -Werror`로 컴파일하므로 `LineNumberTable`과 `LocalVariableTable`이 `.class` 파일에 기본 포함됩니다. 전 영역 공통 명령어 모음은 [`docs/FREQUENT_DIAGNOSTIC_COMMANDS.md`](../../docs/FREQUENT_DIAGNOSTIC_COMMANDS.md)를 참고합니다.",
        "",
        "### 1-1. 정적 바이트코드 · `Exception table` · 상수 풀 · 지역 변수 슬롯 (`javap`, `javac -g`)",
        "",
        "| 목적 | 실행 명령어 | 확인 내용 |",
        "| :--- | :--- | :--- |",
        "| 디버그 테이블 포함 컴파일 | `javac -g -Xlint:all -Werror -d build/classes src/lab/oracle2009/*.java` | `LineNumberTable`(줄 번호)과 `LocalVariableTable`(슬롯 <-> 변수명 매핑) 포함 빌드 |",
        "| 바이트코드 + `Exception table` | `javap -c -p -cp build/classes lab.oracle2009.OracleOra01000FailureDao` | `private` 메서드 포함 명령어(`athrow`, `invokeinterface`) 및 예외 점프 테이블 확인 |",
        "| 현대 `Stream` 바이트코드 비교 | `javap -c -p -cp build/classes lab.oracle2009.Modern2026FailureDao` | `M1`의 `Stream.close()` 부재 대 `R4`의 자동 `close()` · `addSuppressed` 비교 |",
        "| 소스 줄 번호 + 변수 슬롯 매핑 | `javap -c -l -p -cp build/classes lab.oracle2009.OracleOra01000FailureDao` | `astore 4`=`connection`, `astore 5`=`statement`, `astore 6`=`resultSet`, 소스 줄 번호 대응 확인 |",
        "| 클래스 파일 전체 상세 | `javap -v -p -cp build/classes lab.oracle2009.OracleOra01000FailureDao` | `major version`(`69`=Java 25, `49`=JDK 5.0), `Constant pool`(`#21`/`#41`/`#46`), `StackMapTable`, `stack`/`locals` 확인 |",
        "| JVM 내부 타입 시그니처 | `javap -s -p -cp build/classes lab.oracle2009.OracleOra01000FailureDao` | 메서드 내부 디스크립터(`(JLlab/oracle2009/FaultProfile;)Ljava/lang/String;`) 확인 |",
        "| 클래스 파일 메타데이터 | `javap -sysinfo -cp build/classes lab.oracle2009.OracleOra01000FailureDao` | `.class` 경로, 바이트 크기, 수정 시각, `SHA-256` 체크섬 확인 |",
        "| 표준 JDK 클래스 시그니처 | `javap -p java.lang.Throwable` | JDK 7에 추가된 `addSuppressed(java.lang.Throwable)` 선언 확인 |",
        "",
        "### 1-2. 런타임 예외 전파 · 클래스 로딩 · 바이트코드 검증 · 적시 컴파일 추적 (`java -Xlog`, `-XX`)",
        "",
        "| 목적 | 실행 명령어 | 확인 내용 |",
        "| :--- | :--- | :--- |",
        "| 런타임 예외 전파(`BCI` 점프) 실측 | `java -Xlog:exceptions=info -cp build/classes lab.oracle2009.Ora01000IncidentReproducer --runtime=2009` | HotSpot JVM이 `failureF1CloseAtEndOfTryOnly`에서 `bci 41`(`executeQuery`) `ORA-01013` 발생 -> `BCI: 80`(`catch`) 점프(`bci 58`/`65` 건너뜀) -> `bci 96`(`athrow`) 재전파하는 실제 런타임 이벤트 추적 |",
        "| 클래스·동적 프록시 로딩 추적 | `java -Xlog:class+load=info -cp build/classes lab.oracle2009.Ora01000IncidentReproducer --runtime=2009` | `lab.oracle2009.*` 및 `java.lang.reflect.Proxy` 동적 프록시 로딩 순서 확인 |",
        "| 바이트코드 검증기 로그 | `java -Xlog:verification=info -cp build/classes lab.oracle2009.Ora01000IncidentReproducer --runtime=2009` | 클래스 로드 시 `StackMapTable` 기반 바이트코드 타입 검증 통과 여부 확인 |",
        "| Just-In-Time (적시) 컴파일 추적 | `java -XX:+PrintCompilation -cp build/classes lab.oracle2009.Ora01000IncidentReproducer --runtime=compare` | C1/C2 계층 컴파일 대상 메서드와 바이트코드 크기 확인 |",
        "| 통합 JVM 로깅 태그 전체 목록 | `java -Xlog:help` | 현재 JDK의 `Unified JVM Logging`(`exceptions`, `verification`, `class`, `gc`, `safepoint` 등) 사용 가능 태그 조회 |",
        "",
        "### 1-3. 모듈 의존성 및 실행 중 JVM 프로세스 진단 (`jdeps`, `jcmd`, `jstack`, `jstat`)",
        "",
        "| 목적 | 실행 명령어 | 확인 내용 |",
        "| :--- | :--- | :--- |",
        "| 바이트코드 의존 모듈 확인 | `jdeps -s build/classes` | 외부 JAR 의존성 `0`개 및 표준 JDK 모듈(`java.base`, `java.sql`, `java.xml`) 의존 관계 실측 |",
        "| 실행 중 JVM 프로세스 조회 | `jcmd -l` | 로컬에서 실행 중인 JVM 프로세스 식별자(`PID`)와 메인 클래스 목록 조회 |",
        "| 스레드 덤프(풀 고갈 대기 확인) | `jcmd <PID> Thread.print` (또는 `jstack <PID>`) | 운영 장애 시 커넥션 풀 대기(`WAITING`/`TIMED_WAITING`) 상태 스레드와 호출 스택 확인 |",
        "| 힙 객체 히스토그램(누수 확인) | `jcmd <PID> GC.class_histogram` | 미해제 `PreparedStatement`/`ResultSet` 인스턴스 누적 수량과 메모리 점유 확인 |",
        "| 적용 JVM 플래그 · GC 추이 | `jcmd <PID> VM.flags` / `jstat -gcutil <PID> 1000` | 프로세스 적용 플래그 및 `1000ms` 주기 가비지 컬렉션(`Garbage Collection`) 영역 점유율 확인 |",
        "",
        "### 1-4. 바이트코드 핵심 명령어 읽기 기준",
        "",
        "- `aload` / `astore`: `LocalVariableTable` 지역 변수 슬롯에서 객체 참조를 피연산자 스택으로 불러오거나 저장합니다.",
        "- `invokeinterface` / `invokevirtual`: 인터페이스 메서드(`PreparedStatement.executeQuery`, `PreparedStatement.close`) 또는 클래스 메서드를 호출합니다.",
        "- `athrow`: 피연산자 스택 최상단의 `Throwable` 참조로 `Abrupt Completion (비정상 완료)`을 일으켜 현재 메서드의 `Exception table`을 탐색합니다(`JVMS §2.10`).",
        "- `areturn`: 객체 참조를 호출자에게 반환하고 현재 프레임을 정상 완료합니다.",
        "- `Exception table (from / to / target / type)`: 바이트코드 오프셋 `[from, to)` 구간에서 `type`(`any`는 `finally` 포괄 핸들러) 예외가 발생하면 `target` 오프셋으로 즉시 점프합니다.",
        "",
        "## 2. 2009년 7·7 DDoS 시점 (JDK 1.4.2 / JDK 5.0) 및 2026년 Java 25 바이트코드 참고",
        "- 2009년 당시에는 `try-with-resources`(Java 7, 2011)와 `Throwable.addSuppressed`가 존재하지 않았습니다.",
        "- 2026년 Java 25에서도 `M1`처럼 `Stream<T>`을 `try (...)` 밖에서 소비하면 바이트코드에 `BaseStream.close()` 호출과 `Exception table` 자체가 생성되지 않아 현대 커넥션 풀에서도 커넥션·커서가 그대로 누수됩니다.",
        "",
    ]
    for title, method_name in LEGACY_TARGET_METHODS:
        block = extract_method_block(legacy_disasm, method_name)
        lines.append(f"## {title}")
        lines.append("")
        lines.append("```text")
        lines.append(block)
        lines.append("```")
        lines.append("")

    for title, method_name in MODERN_TARGET_METHODS:
        block = extract_method_block(modern_disasm, method_name)
        lines.append(f"## {title}")
        lines.append("")
        lines.append("```text")
        lines.append(block)
        lines.append("```")
        lines.append("")

    BYTECODE_DOC_PATH.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run Oracle ORA-01000 failure reproducer under pluggable 2009 / 2026 runtimes."
    )
    parser.add_argument(
        "--runtime",
        choices=["2009", "2026", "compare"],
        default="compare",
        help="Runtime pool profile to run (default: compare both 2009 WAS/DBCP and 2026 HikariCP).",
    )
    args = parser.parse_args()

    java_files = sorted(str(path) for path in SRC_DIR.rglob("*.java"))
    BUILD_CLASSES_DIR.mkdir(parents=True, exist_ok=True)

    run_command(["javac", "-g", "-Xlint:all", "-Werror", "-d", str(BUILD_CLASSES_DIR), *java_files])
    print(f"[compile] PASS: {len(java_files)} java files compiled with -g -Xlint:all -Werror")

    repro_result = run_command(
        [
            "java",
            "-cp",
            str(BUILD_CLASSES_DIR),
            "lab.oracle2009.Ora01000IncidentReproducer",
            f"--runtime={args.runtime}",
        ]
    )
    sys.stdout.write(repro_result.stdout)

    legacy_javap = run_command(
        ["javap", "-c", "-p", "-cp", str(BUILD_CLASSES_DIR), "lab.oracle2009.OracleOra01000FailureDao"]
    )
    modern_javap = run_command(
        ["javap", "-c", "-p", "-cp", str(BUILD_CLASSES_DIR), "lab.oracle2009.Modern2026FailureDao"]
    )
    write_bytecode_evidence(legacy_javap.stdout, modern_javap.stdout)
    print(f"[bytecode] WROTE: {BYTECODE_DOC_PATH.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
