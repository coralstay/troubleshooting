# Oracle `ORA-01000` cursor leak on Java `Exception Propagation` (`stmt.close()` skipped in 2009 WAS vs 2026 HikariCP)

> 사건 배경: 2009년 7·7 Distributed Denial of Service (분산 서비스 거부, DDoS) 대응과 신규 배포가 겹친 공군 전산실 외부망 Web Application Server (웹 애플리케이션 서버, 비-Spring XML 빈 등록 · JDK 1.4.2/5.0 · Oracle Database) 장애의 근본 원인을 언어 명세 · Java Virtual Machine (자바 가상 머신) 바이트코드 · 교체 가능 커넥션 풀 런타임(`2009-WAS-DBCP` 대 `2026-HikariCP`) 모델로 재현한 기록입니다.
> 재현 코드 · 공식 원전 색인 · 바이트코드 실측: [`troubleshooting-2/`](troubleshooting-2/) · 공용 진단 명령어: [`docs/FREQUENT_DIAGNOSTIC_COMMANDS.md`](docs/FREQUENT_DIAGNOSTIC_COMMANDS.md)

**요약:** `try` 본문 끝이나 `catch` 내부에만 `PreparedStatement.close()`를 두고 커넥션 풀을 사용할 때, 쿼리 타임아웃(`ORA-01013`) 같은 예외가 발생하면 Java의 `Abrupt Completion (비정상 완료 · JLS §14.1)`과 `Exception Propagation (예외 전파 · JLS §11.3 / JVMS §2.10)`이 남은 `stmt.close()` 호출을 건너뜁니다. Oracle Java Database Connectivity (자바 데이터베이스 연결) 드라이버에는 finalizer가 없고, 커넥션 풀 반납(`Connection.close()`)은 물리 Oracle 세션을 닫지 않으므로, 열린 커서가 `OPEN_CURSORS` 상한을 초과해 `ORA-01000: maximum open cursors exceeded` 장애로 이어집니다.

---

## 1. 이상 상황 발견

- 2009년 7·7 DDoS 트래픽 폭증과 신규 배포가 겹친 외부망 서버에서 요청 실패가 누적되다 결국 모든 SQL 실행이 `ORA-01000: maximum open cursors exceeded` 오류로 마비되었습니다.
- 당시 스택은 Spring 도입 이전의 XML 빈 등록 방식(Apache Struts 1.x 스타일, [`config/struts-config.xml`](troubleshooting-2/config/struts-config.xml))과 Java SE 5.0(2011년 Java 7 `try-with-resources` 및 `Throwable.addSuppressed` 도입 2년 전), Oracle Database, Java Naming and Directory Interface (자바 네이밍 및 디렉터리 인터페이스, JNDI) 커넥션 풀 조합이었습니다.
- 흔히 이 현상을 C++식 "예외 처리 언와인딩"으로 구술하지만, Java 언어·가상 머신 공식 용어는 **`Abrupt Completion (비정상 완료)`** · **`Exception Propagation (예외 전파)`** · **`Exception Masking (예외 마스킹)`** 입니다. C++의 `Stack Unwinding (스택 되감기)`은 스코프를 빠져나갈 때 RAII 소멸자를 자동 실행해 자원을 해제하지만, Java 프레임 팝에는 자동 소멸자가 없어 `stmt.close()`가 건너뛰어질 때 커서가 그대로 잔류합니다.

---

## 2. 데이터 흐름

```mermaid
sequenceDiagram
    participant C as Caller / Struts Action
    participant D as DAO (F1: try 끝 stmt.close)
    participant P as 2009 WAS JNDI Pool
    participant O as Oracle Session (OPEN_CURSORS=5)
    C->>D: request #1..#5 (DDoS timeout)
    D->>P: getConnection()
    D->>O: prepareStatement() -> cursor open
    D->>O: executeQuery()
    O-->>D: SQLException (ORA-01013)
    Note over D: JLS §14.1 Abrupt Completion<br/>bci 41 -> Exception table target BCI 80<br/>bci 58(rs.close), bci 65(stmt.close) 스킵
    D->>P: catch: conn.close() (물리 세션 유지, 풀 반납)
    D-->>C: bci 96 athrow (Exception Propagation)
    Note over O: 미닫힘 커서 5개 누적 (finalizer 부재)
    C->>D: request #6 (정상 요청)
    D->>O: prepareStatement()
    O-->>D: ORA-01000: maximum open cursors exceeded
```

---

## 3. 임시 조치와 실험 (`2009-WAS-DBCP` 대 `2026-HikariCP` 런타임 교체)

외부 JAR 의존성 `0`개(표준 OpenJDK `javac`/`java`/`javap` + Python 3 표준 라이브러리)로 동일한 장애 코드를 `--runtime=2009|2026|compare` 옵션만으로 비교 재현합니다.

```bash
# 2009년 WAS/DBCP 런타임과 2026년 현대 HikariCP 런타임 나란히 비교 실행 (27/27 검증)
python3 troubleshooting-2/scripts/run_lab.py --runtime=compare

# 2009년 WAS/DBCP 런타임 단독 실행 (19/19 검증)
python3 troubleshooting-2/scripts/run_lab.py --runtime=2009

# 2026년 현대 HikariCP 정책 런타임 단독 실행 (8/8 검증)
python3 troubleshooting-2/scripts/run_lab.py --runtime=2026

# HotSpot JVM 런타임 예외 전파(bci 41 -> BCI 80 -> bci 96) 직접 추적
java -Xlog:exceptions=info -cp troubleshooting-2/build/classes \
  lab.oracle2009.Ora01000IncidentReproducer --runtime=2009 | grep -A 2 'failureF1CloseAtEndOfTryOnly'
```

### 런타임 교체 실측 비교 (`OPEN_CURSORS=5`, `POOL=3`)

| 코드 | 장애 나는 구현 | `2009-WAS-DBCP` 런타임 | `2026-HikariCP` 런타임 | 원인 요약 |
| :---: | :--- | :--- | :--- | :--- |
| **`F1`** | `try` 끝에만 `stmt.close()` (SQL 타임아웃) | `ORA-01000` (`#6` / DDoS `#11`) | `SURVIVED` (`autoClose=20`) | `catch`에서 `conn.close()` 도달 -> 현대 풀 `ProxyConnection.closeStatements()`가 사후 회수 |
| **`F2`** | `catch` 안에만 `stmt.close()` (정상 요청) | `ORA-01000` (`#6`) | `SURVIVED` (`autoClose=20`) | 정상 경로에서 `conn.close()` 도달 -> 현대 풀이 사후 회수 |
| **`F6`** | `rs.close()`만 호출, `stmt.close()` 누락 | `ORA-01000` (`#6`) | `SURVIVED` (`autoClose=20`) | `finally`의 `conn.close()` 시점에 현대 풀이 사후 회수 |
| **`M1`** | 현대 `Stream<T>` 미종료 (`queryForStream`) | `POOL-EXHAUSTED` (`#4`) | `POOL-EXHAUSTED` (`#4`, `leakDetection`) | `Stream.close()` 미호출로 `conn.close()` 자체가 실행되지 않음 |
| **`M2`** | 현대 긴 `@Transactional` 루프 커서 누적 | `ORA-01000` (요청 `#1`) | `ORA-01000` (요청 `#1`) | 트랜잭션 진행 중 `conn.close()` 미도달 -> 현대 풀도 `ORA-01000` 차단 불가 |
| **`M3`** | 현대 `try-with-resources` 바깥 raw JDBC (`NPE`) | `POOL-EXHAUSTED` (`#4`) | `POOL-EXHAUSTED` (`#4`, `leakDetection`) | `Exception Propagation`이 `conn.close()`를 건너뜀 |
| **`M4`** | 현대 수동 `finally` 예외 마스킹 (`JLS §14.20.2`) | 원본 `NPE` 유실 + `POOL-EXHAUSTED` | 원본 `NPE` 유실 + `POOL-EXHAUSTED` | `rs.close()` 2차 예외가 원본 예외 폐기 및 뒤쪽 `conn.close()` 스킵 |
| **`R1`~`R4`** | 수정안 (`closeQuietly`, `try-with-resources`, `try (Stream)`) | `SURVIVED` (`leak=0`) | `SURVIVED` (`leak=0`) | 런타임·풀 버전과 무관하게 결정론적 해제 보장 |

*(추가로 `F3` 비검사 예외 `catch` 우회, `F4` 평면 `finally`, `F5` `finally` 내 `return`, `F7` 루프 변수 덮어쓰기도 `27`건 스위트에 포함되어 있습니다.)*

---

## 4. 원인과 증거

1. **Java 비정상 완료 및 예외 전파 (`JLS §14.1` · `§11.3` · `JVMS §2.10`)**:
   - [`troubleshooting-2/docs/BYTECODE_EVIDENCE.md`](troubleshooting-2/docs/BYTECODE_EVIDENCE.md)의 `javap -c -p` 실측에서 `F1`의 `Exception table`은 `from=9, to=79, target=80 (SQLException)`이며, `java -Xlog:exceptions=info` 실행 시 HotSpot JVM이 `bci 41`(`executeQuery`)에서 `BCI: 80`으로 점프해 `bci 58(rs.close())`과 `bci 65(stmt.close())`를 건너뛰는 동작이 직접 확인됩니다.
   - `M1`은 바이트코드에 `Stream.close()` 호출과 `Exception table` 자체가 생성되지 않으며, `R3`·`R4`(`try-with-resources`)만 컴파일러가 `Throwable.addSuppressed()`와 역순 `close()` 바이트코드를 생성합니다.
2. **Oracle JDBC finalizer 부재 및 `Statement.close()` 의무 (`Oracle 10g R2 JDBC Guide`)**:
   - *"The drivers do not have finalizer methods."* (`apxtblsh.htm#i1005250`)
   - *"If you close only the result set, then the cursor is not released."* (`basic.htm#i1006632`)
3. **커넥션 풀 반납 시 물리 세션 유지 (`JDK 5 javax.sql.PooledConnection` · `Tomcat 6 JNDI HOW-TO`)**:
   - 풀 반납은 물리 Oracle 세션을 닫지 않으므로 미닫힘 커서가 세션에 누적됩니다.
4. **2009년 공식 원전 `43`건 색인 및 매니페스트**:
   - 전체 43건 URL·조항·Oracle DBA 진단 SQL: [`troubleshooting-2/docs/OFFICIAL_REFERENCES_2009.md`](troubleshooting-2/docs/OFFICIAL_REFERENCES_2009.md)
   - `SHA-256` 매니페스트 및 로컬 재수집 안내: [`troubleshooting-2/ref/README.md`](troubleshooting-2/ref/README.md) · [`MANIFEST.json`](troubleshooting-2/ref/official-2009/MANIFEST.json)

---

## 5. 남은 질문 및 미검증 경계

본 기록은 외부 JAR `0`개 원칙 아래 **언어 명세 · 바이트코드 · 커넥션 풀 정책 모델링**까지를 검증 범위로 한정합니다.

- **실제 Oracle Database 및 `ojdbc` 바이너리 연동**: 실제 Oracle 인스턴스의 `PGA (Program Global Area)`/`SGA (System Global Area)` 메모리 할당, `SESSION_CACHED_CURSORS` 캐시 전이, 네트워크 지연은 **미검증**.
- **실제 서드파티 라이브러리 바이너리 연동**: `Apache Commons DBCP`, `Apache Tomcat JNDI`, `HikariCP`, `Spring Boot` (`JdbcTemplate` · `@Transactional` 프록시) 실물 JAR 통합 실행은 **미검증**.
- **멀티스레드 동시성 및 운영 부하**: 다중 스레드 Web Application Server (웹 애플리케이션 서버) 스레드 풀 경합, 커넥션 대기, `Garbage Collection (가비지 컬렉션)` 정지 시간 상호작용은 **미검증**.
- **JDK 1.4.2 / JDK 5.0 실물 컴파일러 바이트코드**: 로컬 `OpenJDK 25.0.2`는 `finally` 인라인 복제 바이트코드(`JVMS SE 7 §3.13`)를 생성하며, JDK 6 이전의 `jsr`/`ret` 서브루틴 바이트코드 실물 대조는 **미검증**.
- **2009년 실제 운영 소스 원본 대조**: 당시 운영 코드 원본은 열람 불가하므로 비-Spring XML 빈 등록, `Statement.close()` 누락, `ORA-01000` 발생 경위를 기반으로 재구성한 모델이며 실물 원본 일치 여부는 **미검증**.
