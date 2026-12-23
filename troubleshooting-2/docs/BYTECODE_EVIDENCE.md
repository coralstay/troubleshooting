---
title: troubleshooting-2-bytecode-evidence
description: '2009년 Oracle ORA-01000 장애(F1~F6) 및 현대 Stream 누수(M1·R4) 바이트코드 Exception table 실측과 JVM 진단 명령어'
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-23'
updated_date: '2026-12-23'
---

<!-- [왜] Java에서 stmt.close()와 Stream.close() 누락이 Abrupt Completion과 Exception table 점프로 이어지는 물리적 근거를 javac 산출 바이트코드로 직접 확인해야 한다. -->
<!-- [동작] OpenJDK 25.0.2 javac -g 빌드 결과에 대한 javap -c -p 역어셈블 결과와 바이트코드·런타임 예외 전파·프로세스 진단용 JVM/JDK 명령어를 함께 수록한다. -->
<!-- [확인] python3 troubleshooting-2/scripts/run_lab.py --runtime=compare 실행으로 결정론적 재생성과 27/27 PASS, source-header lint --strict 통과를 확인한다. -->
<!-- [한계] 로컬 OpenJDK 25 javac는 finally를 인라인 복제하므로 JDK 1.4/1.5의 jsr/ret 서브루틴 실물 바이트코드 대조는 미검증이다. -->

# Java Virtual Machine (자바 가상 머신) 바이트코드 `Exception table` 실측 및 JVM 진단 명령어

## 1. 바이트코드 · 예외 전파 · 런타임 확인용 JVM / JDK 명령어

아래 명령어는 로컬 `OpenJDK 25.0.2` 환경에서 `troubleshooting-2/`(`build/classes`)를 대상으로 직접 실행해 동작을 확인했습니다. `scripts/run_lab.py`는 `javac -g -Xlint:all -Werror`로 컴파일하므로 `LineNumberTable`과 `LocalVariableTable`이 `.class` 파일에 기본 포함됩니다. 전 영역 공통 명령어 모음은 [`docs/FREQUENT_DIAGNOSTIC_COMMANDS.md`](../../docs/FREQUENT_DIAGNOSTIC_COMMANDS.md)를 참고합니다.

### 1-1. 정적 바이트코드 · `Exception table` · 상수 풀 · 지역 변수 슬롯 (`javap`, `javac -g`)

| 목적 | 실행 명령어 | 확인 내용 |
| :--- | :--- | :--- |
| 디버그 테이블 포함 컴파일 | `javac -g -Xlint:all -Werror -d build/classes src/lab/oracle2009/*.java` | `LineNumberTable`(줄 번호)과 `LocalVariableTable`(슬롯 <-> 변수명 매핑) 포함 빌드 |
| 바이트코드 + `Exception table` | `javap -c -p -cp build/classes lab.oracle2009.OracleOra01000FailureDao` | `private` 메서드 포함 명령어(`athrow`, `invokeinterface`) 및 예외 점프 테이블 확인 |
| 현대 `Stream` 바이트코드 비교 | `javap -c -p -cp build/classes lab.oracle2009.Modern2026FailureDao` | `M1`의 `Stream.close()` 부재 대 `R4`의 자동 `close()` · `addSuppressed` 비교 |
| 소스 줄 번호 + 변수 슬롯 매핑 | `javap -c -l -p -cp build/classes lab.oracle2009.OracleOra01000FailureDao` | `astore 4`=`connection`, `astore 5`=`statement`, `astore 6`=`resultSet`, 소스 줄 번호 대응 확인 |
| 클래스 파일 전체 상세 | `javap -v -p -cp build/classes lab.oracle2009.OracleOra01000FailureDao` | `major version`(`69`=Java 25, `49`=JDK 5.0), `Constant pool`(`#21`/`#41`/`#46`), `StackMapTable`, `stack`/`locals` 확인 |
| JVM 내부 타입 시그니처 | `javap -s -p -cp build/classes lab.oracle2009.OracleOra01000FailureDao` | 메서드 내부 디스크립터(`(JLlab/oracle2009/FaultProfile;)Ljava/lang/String;`) 확인 |
| 클래스 파일 메타데이터 | `javap -sysinfo -cp build/classes lab.oracle2009.OracleOra01000FailureDao` | `.class` 경로, 바이트 크기, 수정 시각, `SHA-256` 체크섬 확인 |
| 표준 JDK 클래스 시그니처 | `javap -p java.lang.Throwable` | JDK 7에 추가된 `addSuppressed(java.lang.Throwable)` 선언 확인 |

### 1-2. 런타임 예외 전파 · 클래스 로딩 · 바이트코드 검증 · 적시 컴파일 추적 (`java -Xlog`, `-XX`)

| 목적 | 실행 명령어 | 확인 내용 |
| :--- | :--- | :--- |
| 런타임 예외 전파(`BCI` 점프) 실측 | `java -Xlog:exceptions=info -cp build/classes lab.oracle2009.Ora01000IncidentReproducer --runtime=2009` | HotSpot JVM이 `failureF1CloseAtEndOfTryOnly`에서 `bci 41`(`executeQuery`) `ORA-01013` 발생 -> `BCI: 80`(`catch`) 점프(`bci 58`/`65` 건너뜀) -> `bci 96`(`athrow`) 재전파하는 실제 런타임 이벤트 추적 |
| 클래스·동적 프록시 로딩 추적 | `java -Xlog:class+load=info -cp build/classes lab.oracle2009.Ora01000IncidentReproducer --runtime=2009` | `lab.oracle2009.*` 및 `java.lang.reflect.Proxy` 동적 프록시 로딩 순서 확인 |
| 바이트코드 검증기 로그 | `java -Xlog:verification=info -cp build/classes lab.oracle2009.Ora01000IncidentReproducer --runtime=2009` | 클래스 로드 시 `StackMapTable` 기반 바이트코드 타입 검증 통과 여부 확인 |
| Just-In-Time (적시) 컴파일 추적 | `java -XX:+PrintCompilation -cp build/classes lab.oracle2009.Ora01000IncidentReproducer --runtime=compare` | C1/C2 계층 컴파일 대상 메서드와 바이트코드 크기 확인 |
| 통합 JVM 로깅 태그 전체 목록 | `java -Xlog:help` | 현재 JDK의 `Unified JVM Logging`(`exceptions`, `verification`, `class`, `gc`, `safepoint` 등) 사용 가능 태그 조회 |

### 1-3. 모듈 의존성 및 실행 중 JVM 프로세스 진단 (`jdeps`, `jcmd`, `jstack`, `jstat`)

| 목적 | 실행 명령어 | 확인 내용 |
| :--- | :--- | :--- |
| 바이트코드 의존 모듈 확인 | `jdeps -s build/classes` | 외부 JAR 의존성 `0`개 및 표준 JDK 모듈(`java.base`, `java.sql`, `java.xml`) 의존 관계 실측 |
| 실행 중 JVM 프로세스 조회 | `jcmd -l` | 로컬에서 실행 중인 JVM 프로세스 식별자(`PID`)와 메인 클래스 목록 조회 |
| 스레드 덤프(풀 고갈 대기 확인) | `jcmd <PID> Thread.print` (또는 `jstack <PID>`) | 운영 장애 시 커넥션 풀 대기(`WAITING`/`TIMED_WAITING`) 상태 스레드와 호출 스택 확인 |
| 힙 객체 히스토그램(누수 확인) | `jcmd <PID> GC.class_histogram` | 미해제 `PreparedStatement`/`ResultSet` 인스턴스 누적 수량과 메모리 점유 확인 |
| 적용 JVM 플래그 · GC 추이 | `jcmd <PID> VM.flags` / `jstat -gcutil <PID> 1000` | 프로세스 적용 플래그 및 `1000ms` 주기 가비지 컬렉션(`Garbage Collection`) 영역 점유율 확인 |

### 1-4. 바이트코드 핵심 명령어 읽기 기준

- `aload` / `astore`: `LocalVariableTable` 지역 변수 슬롯에서 객체 참조를 피연산자 스택으로 불러오거나 저장합니다.
- `invokeinterface` / `invokevirtual`: 인터페이스 메서드(`PreparedStatement.executeQuery`, `PreparedStatement.close`) 또는 클래스 메서드를 호출합니다.
- `athrow`: 피연산자 스택 최상단의 `Throwable` 참조로 `Abrupt Completion (비정상 완료)`을 일으켜 현재 메서드의 `Exception table`을 탐색합니다(`JVMS §2.10`).
- `areturn`: 객체 참조를 호출자에게 반환하고 현재 프레임을 정상 완료합니다.
- `Exception table (from / to / target / type)`: 바이트코드 오프셋 `[from, to)` 구간에서 `type`(`any`는 `finally` 포괄 핸들러) 예외가 발생하면 `target` 오프셋으로 즉시 점프합니다.

## 2. 2009년 7·7 DDoS 시점 (JDK 1.4.2 / JDK 5.0) 및 2026년 Java 25 바이트코드 참고
- 2009년 당시에는 `try-with-resources`(Java 7, 2011)와 `Throwable.addSuppressed`가 존재하지 않았습니다.
- 2026년 Java 25에서도 `M1`처럼 `Stream<T>`을 `try (...)` 밖에서 소비하면 바이트코드에 `BaseStream.close()` 호출과 `Exception table` 자체가 생성되지 않아 현대 커넥션 풀에서도 커넥션·커서가 그대로 누수됩니다.

## 장애 코드 F1 — `try` 본문 끝에만 `stmt.close()` 배치 (JLS §14.1 Abrupt Completion)

```text
public java.lang.String failureF1CloseAtEndOfTryOnly(long, lab.oracle2009.FaultProfile) throws java.sql.SQLException;
    Code:
         0: aconst_null
         1: astore        4
         3: aconst_null
         4: astore        5
         6: aconst_null
         7: astore        6
         9: aload_0
        10: getfield      #7                  // Field connectionPool:Llab/oracle2009/WasJndiConnectionPool2009;
        13: aload_3
        14: invokevirtual #13                 // Method lab/oracle2009/WasJndiConnectionPool2009.getConnection:(Llab/oracle2009/FaultProfile;)Ljava/sql/Connection;
        17: astore        4
        19: aload         4
        21: ldc           #19                 // String SELECT NOTICE_TITLE FROM TB_EXT_NOTICE WHERE NOTICE_ID = ?
        23: invokeinterface #21,  2           // InterfaceMethod java/sql/Connection.prepareStatement:(Ljava/lang/String;)Ljava/sql/PreparedStatement;
        28: astore        5
        30: aload         5
        32: iconst_1
        33: lload_1
        34: invokeinterface #27,  4           // InterfaceMethod java/sql/PreparedStatement.setLong:(IJ)V
        39: aload         5
        41: invokeinterface #33,  1           // InterfaceMethod java/sql/PreparedStatement.executeQuery:()Ljava/sql/ResultSet;
        46: astore        6
        48: aload_0
        49: aload         6
        51: invokevirtual #37                 // Method extractUppercaseTitle:(Ljava/sql/ResultSet;)Ljava/lang/String;
        54: astore        7
        56: aload         6
        58: invokeinterface #41,  1           // InterfaceMethod java/sql/ResultSet.close:()V
        63: aload         5
        65: invokeinterface #46,  1           // InterfaceMethod java/sql/PreparedStatement.close:()V
        70: aload         4
        72: invokeinterface #47,  1           // InterfaceMethod java/sql/Connection.close:()V
        77: aload         7
        79: areturn
        80: astore        7
        82: aload         4
        84: ifnull        94
        87: aload         4
        89: invokeinterface #47,  1           // InterfaceMethod java/sql/Connection.close:()V
        94: aload         7
        96: athrow
      Exception table:
         from    to  target type
             9    79    80   Class java/sql/SQLException
```

## 장애 코드 F2 — `catch` 블록 안에만 `stmt.close()` 배치 (정상 경로 누수 + 예외 마스킹)

```text
public java.lang.String failureF2CloseInsideCatchOnly(long, lab.oracle2009.FaultProfile) throws java.sql.SQLException;
    Code:
         0: aconst_null
         1: astore        4
         3: aconst_null
         4: astore        5
         6: aconst_null
         7: astore        6
         9: aload_0
        10: getfield      #7                  // Field connectionPool:Llab/oracle2009/WasJndiConnectionPool2009;
        13: aload_3
        14: invokevirtual #13                 // Method lab/oracle2009/WasJndiConnectionPool2009.getConnection:(Llab/oracle2009/FaultProfile;)Ljava/sql/Connection;
        17: astore        4
        19: aload         4
        21: ldc           #19                 // String SELECT NOTICE_TITLE FROM TB_EXT_NOTICE WHERE NOTICE_ID = ?
        23: invokeinterface #21,  2           // InterfaceMethod java/sql/Connection.prepareStatement:(Ljava/lang/String;)Ljava/sql/PreparedStatement;
        28: astore        5
        30: aload         5
        32: iconst_1
        33: lload_1
        34: invokeinterface #27,  4           // InterfaceMethod java/sql/PreparedStatement.setLong:(IJ)V
        39: aload         5
        41: invokeinterface #33,  1           // InterfaceMethod java/sql/PreparedStatement.executeQuery:()Ljava/sql/ResultSet;
        46: astore        6
        48: aload_0
        49: aload         6
        51: invokevirtual #37                 // Method extractUppercaseTitle:(Ljava/sql/ResultSet;)Ljava/lang/String;
        54: astore        7
        56: aload         4
        58: invokeinterface #47,  1           // InterfaceMethod java/sql/Connection.close:()V
        63: aload         7
        65: areturn
        66: astore        7
        68: aload         6
        70: ifnull        80
        73: aload         6
        75: invokeinterface #41,  1           // InterfaceMethod java/sql/ResultSet.close:()V
        80: aload         5
        82: ifnull        92
        85: aload         5
        87: invokeinterface #46,  1           // InterfaceMethod java/sql/PreparedStatement.close:()V
        92: aload         4
        94: ifnull        104
        97: aload         4
        99: invokeinterface #47,  1           // InterfaceMethod java/sql/Connection.close:()V
       104: aload         7
       106: athrow
      Exception table:
         from    to  target type
             9    65    66   Class java/sql/SQLException
```

## 장애 코드 F4 — 2009년 평면 `finally` (`rs.close(); stmt.close(); conn.close();`, JLS §14.20.2)

```text
public java.lang.String failureF4FlatFinallyWithoutGuard(long, lab.oracle2009.FaultProfile) throws java.sql.SQLException;
    Code:
         0: aconst_null
         1: astore        4
         3: aconst_null
         4: astore        5
         6: aconst_null
         7: astore        6
         9: aload_0
        10: getfield      #7                  // Field connectionPool:Llab/oracle2009/WasJndiConnectionPool2009;
        13: aload_3
        14: invokevirtual #13                 // Method lab/oracle2009/WasJndiConnectionPool2009.getConnection:(Llab/oracle2009/FaultProfile;)Ljava/sql/Connection;
        17: astore        4
        19: aload         4
        21: ldc           #19                 // String SELECT NOTICE_TITLE FROM TB_EXT_NOTICE WHERE NOTICE_ID = ?
        23: invokeinterface #21,  2           // InterfaceMethod java/sql/Connection.prepareStatement:(Ljava/lang/String;)Ljava/sql/PreparedStatement;
        28: astore        5
        30: aload         5
        32: iconst_1
        33: lload_1
        34: invokeinterface #27,  4           // InterfaceMethod java/sql/PreparedStatement.setLong:(IJ)V
        39: aload         5
        41: invokeinterface #33,  1           // InterfaceMethod java/sql/PreparedStatement.executeQuery:()Ljava/sql/ResultSet;
        46: astore        6
        48: aload_0
        49: aload         6
        51: invokevirtual #37                 // Method extractUppercaseTitle:(Ljava/sql/ResultSet;)Ljava/lang/String;
        54: astore        7
        56: aload         6
        58: ifnull        68
        61: aload         6
        63: invokeinterface #41,  1           // InterfaceMethod java/sql/ResultSet.close:()V
        68: aload         5
        70: ifnull        80
        73: aload         5
        75: invokeinterface #46,  1           // InterfaceMethod java/sql/PreparedStatement.close:()V
        80: aload         4
        82: ifnull        92
        85: aload         4
        87: invokeinterface #47,  1           // InterfaceMethod java/sql/Connection.close:()V
        92: aload         7
        94: areturn
        95: astore        8
        97: aload         6
        99: ifnull        109
       102: aload         6
       104: invokeinterface #41,  1           // InterfaceMethod java/sql/ResultSet.close:()V
       109: aload         5
       111: ifnull        121
       114: aload         5
       116: invokeinterface #46,  1           // InterfaceMethod java/sql/PreparedStatement.close:()V
       121: aload         4
       123: ifnull        133
       126: aload         4
       128: invokeinterface #47,  1           // InterfaceMethod java/sql/Connection.close:()V
       133: aload         8
       135: athrow
      Exception table:
         from    to  target type
             9    56    95   any
            95    97    95   any
```

## 장애 코드 F6 — `rs.close()`만 호출하고 `stmt.close()` 누락 (Oracle 10g JDBC `basic.htm#i1006632`)

```text
public java.lang.String failureF6CloseResultSetOnlyWithoutStatementClose(long, lab.oracle2009.FaultProfile) throws java.sql.SQLException;
    Code:
         0: aconst_null
         1: astore        4
         3: aconst_null
         4: astore        5
         6: aconst_null
         7: astore        6
         9: aload_0
        10: getfield      #7                  // Field connectionPool:Llab/oracle2009/WasJndiConnectionPool2009;
        13: aload_3
        14: invokevirtual #13                 // Method lab/oracle2009/WasJndiConnectionPool2009.getConnection:(Llab/oracle2009/FaultProfile;)Ljava/sql/Connection;
        17: astore        4
        19: aload         4
        21: ldc           #19                 // String SELECT NOTICE_TITLE FROM TB_EXT_NOTICE WHERE NOTICE_ID = ?
        23: invokeinterface #21,  2           // InterfaceMethod java/sql/Connection.prepareStatement:(Ljava/lang/String;)Ljava/sql/PreparedStatement;
        28: astore        5
        30: aload         5
        32: iconst_1
        33: lload_1
        34: invokeinterface #27,  4           // InterfaceMethod java/sql/PreparedStatement.setLong:(IJ)V
        39: aload         5
        41: invokeinterface #33,  1           // InterfaceMethod java/sql/PreparedStatement.executeQuery:()Ljava/sql/ResultSet;
        46: astore        6
        48: aload_0
        49: aload         6
        51: invokevirtual #37                 // Method extractUppercaseTitle:(Ljava/sql/ResultSet;)Ljava/lang/String;
        54: astore        7
        56: aload_0
        57: aload         6
        59: aconst_null
        60: invokevirtual #52                 // Method closeQuietly:(Ljava/sql/ResultSet;Ljava/util/List;)V
        63: aload_0
        64: aload         4
        66: aconst_null
        67: invokevirtual #59                 // Method closeQuietly:(Ljava/sql/Connection;Ljava/util/List;)V
        70: aload         7
        72: areturn
        73: astore        8
        75: aload_0
        76: aload         6
        78: aconst_null
        79: invokevirtual #52                 // Method closeQuietly:(Ljava/sql/ResultSet;Ljava/util/List;)V
        82: aload_0
        83: aload         4
        85: aconst_null
        86: invokevirtual #59                 // Method closeQuietly:(Ljava/sql/Connection;Ljava/util/List;)V
        89: aload         8
        91: athrow
      Exception table:
         from    to  target type
             9    56    73   any
            73    75    73   any
```

## 수정 코드 R1 — 2009년 Java 5 정석 (`finally` 내부 자원별 독립 `closeQuietly`)

```text
public java.lang.String referenceR1Java5IsolatedFinally(long, lab.oracle2009.FaultProfile, java.util.List<java.lang.String>) throws java.sql.SQLException;
    Code:
         0: aconst_null
         1: astore        5
         3: aconst_null
         4: astore        6
         6: aconst_null
         7: astore        7
         9: aload_0
        10: getfield      #7                  // Field connectionPool:Llab/oracle2009/WasJndiConnectionPool2009;
        13: aload_3
        14: invokevirtual #13                 // Method lab/oracle2009/WasJndiConnectionPool2009.getConnection:(Llab/oracle2009/FaultProfile;)Ljava/sql/Connection;
        17: astore        5
        19: aload         5
        21: ldc           #19                 // String SELECT NOTICE_TITLE FROM TB_EXT_NOTICE WHERE NOTICE_ID = ?
        23: invokeinterface #21,  2           // InterfaceMethod java/sql/Connection.prepareStatement:(Ljava/lang/String;)Ljava/sql/PreparedStatement;
        28: astore        6
        30: aload         6
        32: iconst_1
        33: lload_1
        34: invokeinterface #27,  4           // InterfaceMethod java/sql/PreparedStatement.setLong:(IJ)V
        39: aload         6
        41: invokeinterface #33,  1           // InterfaceMethod java/sql/PreparedStatement.executeQuery:()Ljava/sql/ResultSet;
        46: astore        7
        48: aload_0
        49: aload         7
        51: invokevirtual #37                 // Method extractUppercaseTitle:(Ljava/sql/ResultSet;)Ljava/lang/String;
        54: astore        8
        56: aload_0
        57: aload         7
        59: aload         4
        61: invokevirtual #52                 // Method closeQuietly:(Ljava/sql/ResultSet;Ljava/util/List;)V
        64: aload_0
        65: aload         6
        67: aload         4
        69: invokevirtual #56                 // Method closeQuietly:(Ljava/sql/PreparedStatement;Ljava/util/List;)V
        72: aload_0
        73: aload         5
        75: aload         4
        77: invokevirtual #59                 // Method closeQuietly:(Ljava/sql/Connection;Ljava/util/List;)V
        80: aload         8
        82: areturn
        83: astore        9
        85: aload_0
        86: aload         7
        88: aload         4
        90: invokevirtual #52                 // Method closeQuietly:(Ljava/sql/ResultSet;Ljava/util/List;)V
        93: aload_0
        94: aload         6
        96: aload         4
        98: invokevirtual #56                 // Method closeQuietly:(Ljava/sql/PreparedStatement;Ljava/util/List;)V
       101: aload_0
       102: aload         5
       104: aload         4
       106: invokevirtual #59                 // Method closeQuietly:(Ljava/sql/Connection;Ljava/util/List;)V
       109: aload         9
       111: athrow
      Exception table:
         from    to  target type
             9    56    83   any
            83    85    83   any
```

## 사후 대조군 R3 — 2011년 Java 7 `try-with-resources` (`JLS §14.20.3`, `addSuppressed`)

```text
public java.lang.String referenceR3Java7TryWithResources(long, lab.oracle2009.FaultProfile) throws java.sql.SQLException;
    Code:
         0: aload_0
         1: getfield      #7                  // Field connectionPool:Llab/oracle2009/WasJndiConnectionPool2009;
         4: aload_3
         5: invokevirtual #13                 // Method lab/oracle2009/WasJndiConnectionPool2009.getConnection:(Llab/oracle2009/FaultProfile;)Ljava/sql/Connection;
         8: astore        4
        10: aload         4
        12: ldc           #19                 // String SELECT NOTICE_TITLE FROM TB_EXT_NOTICE WHERE NOTICE_ID = ?
        14: invokeinterface #21,  2           // InterfaceMethod java/sql/Connection.prepareStatement:(Ljava/lang/String;)Ljava/sql/PreparedStatement;
        19: astore        5
        21: aload         5
        23: iconst_1
        24: lload_1
        25: invokeinterface #27,  4           // InterfaceMethod java/sql/PreparedStatement.setLong:(IJ)V
        30: aload         5
        32: invokeinterface #33,  1           // InterfaceMethod java/sql/PreparedStatement.executeQuery:()Ljava/sql/ResultSet;
        37: astore        6
        39: aload_0
        40: aload         6
        42: invokevirtual #37                 // Method extractUppercaseTitle:(Ljava/sql/ResultSet;)Ljava/lang/String;
        45: astore        7
        47: aload         6
        49: ifnull        59
        52: aload         6
        54: invokeinterface #41,  1           // InterfaceMethod java/sql/ResultSet.close:()V
        59: aload         5
        61: ifnull        71
        64: aload         5
        66: invokeinterface #46,  1           // InterfaceMethod java/sql/PreparedStatement.close:()V
        71: aload         4
        73: ifnull        83
        76: aload         4
        78: invokeinterface #47,  1           // InterfaceMethod java/sql/Connection.close:()V
        83: aload         7
        85: areturn
        86: astore        7
        88: aload         6
        90: ifnull        112
        93: aload         6
        95: invokeinterface #41,  1           // InterfaceMethod java/sql/ResultSet.close:()V
       100: goto          112
       103: astore        8
       105: aload         7
       107: aload         8
       109: invokevirtual #68                 // Method java/lang/Throwable.addSuppressed:(Ljava/lang/Throwable;)V
       112: aload         7
       114: athrow
       115: astore        6
       117: aload         5
       119: ifnull        141
       122: aload         5
       124: invokeinterface #46,  1           // InterfaceMethod java/sql/PreparedStatement.close:()V
       129: goto          141
       132: astore        7
       134: aload         6
       136: aload         7
       138: invokevirtual #68                 // Method java/lang/Throwable.addSuppressed:(Ljava/lang/Throwable;)V
       141: aload         6
       143: athrow
       144: astore        5
       146: aload         4
       148: ifnull        170
       151: aload         4
       153: invokeinterface #47,  1           // InterfaceMethod java/sql/Connection.close:()V
       158: goto          170
       161: astore        6
       163: aload         5
       165: aload         6
       167: invokevirtual #68                 // Method java/lang/Throwable.addSuppressed:(Ljava/lang/Throwable;)V
       170: aload         5
       172: athrow
      Exception table:
         from    to  target type
            39    47    86   Class java/lang/Throwable
            93   100   103   Class java/lang/Throwable
            21    59   115   Class java/lang/Throwable
            86   115   115   Class java/lang/Throwable
           122   129   132   Class java/lang/Throwable
            10    71   144   Class java/lang/Throwable
            86   144   144   Class java/lang/Throwable
           151   158   161   Class java/lang/Throwable
```

## 현대 장애 M1 — `Stream<T>`을 `try-with-resources` 없이 소비 (`Stream.close()` 바이트코드 부재)

```text
public java.util.Optional<java.lang.String> failureM1UnclosedStreamQuery(long, lab.oracle2009.FaultProfile) throws java.sql.SQLException;
    Code:
         0: aload_0
         1: lload_1
         2: aload_3
         3: invokevirtual #66                 // Method openNoticeTitleStream:(JLlab/oracle2009/FaultProfile;)Ljava/util/stream/Stream;
         6: astore        4
         8: aload         4
        10: invokeinterface #70,  1           // InterfaceMethod java/util/stream/Stream.findFirst:()Ljava/util/Optional;
        15: areturn
```

## 현대 정석 R4 — `try (Stream<T>)` 적용 (`Stream.close()` 자동 호출 + `addSuppressed`)

```text
public java.util.Optional<java.lang.String> referenceR4SafeTryWithResourcesStream(long, lab.oracle2009.FaultProfile) throws java.sql.SQLException;
    Code:
         0: aload_0
         1: lload_1
         2: aload_3
         3: invokevirtual #66                 // Method openNoticeTitleStream:(JLlab/oracle2009/FaultProfile;)Ljava/util/stream/Stream;
         6: astore        4
         8: aload         4
        10: invokeinterface #70,  1           // InterfaceMethod java/util/stream/Stream.findFirst:()Ljava/util/Optional;
        15: astore        5
        17: aload         4
        19: ifnull        29
        22: aload         4
        24: invokeinterface #91,  1           // InterfaceMethod java/util/stream/Stream.close:()V
        29: aload         5
        31: areturn
        32: astore        5
        34: aload         4
        36: ifnull        58
        39: aload         4
        41: invokeinterface #91,  1           // InterfaceMethod java/util/stream/Stream.close:()V
        46: goto          58
        49: astore        6
        51: aload         5
        53: aload         6
        55: invokevirtual #79                 // Method java/lang/Throwable.addSuppressed:(Ljava/lang/Throwable;)V
        58: aload         5
        60: athrow
      Exception table:
         from    to  target type
             8    17    32   Class java/lang/Throwable
            39    46    49   Class java/lang/Throwable
```
