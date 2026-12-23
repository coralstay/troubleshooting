---
title: troubleshooting-2-official-references-2009
description: '2009년 7·7 DDoS 시점 Oracle 9i/10g/11g/19c·JLS/JVMS·JDK 5/6/7·Tomcat 6·DBCP·DbUtils·Struts 1.3 공식 원전 43건 색인 및 검증 명령어'
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-23'
updated_date: '2026-12-23'
---

<!-- [왜] 2009년 Oracle ORA-01000 장애와 Java Exception Propagation의 인과 사슬을 구술이 아닌 1차 공식 명세·Javadoc·Oracle 가이드 원문 43건으로 고정해야 한다. -->
<!-- [동작] Oracle 서버·JDBC, JLS/JVMS, Java SE 5/6/7 API, Apache WAS/DBCP/Struts 43건의 HTTP 200 검증 URL, Oracle DBA 진단 SQL, javap/rg/curl 직접 확인 명령어를 제공한다. -->
<!-- [확인] 2026-12-23 기준 43건 URL HTTP 200 응답 및 핵심 조항 원문 일치와 MANIFEST.json SHA-256 기록, javap -p 로컬 대조로 검증했다. -->
<!-- [한계] 저작권 보호 대상인 Oracle·Apache HTML 원문 사본은 공개 Git 이력에서 제외하며 로컬 재수집(fetch_official_refs.py)이 필요하다. -->

# 2009년 7·7 DDoS 시점 Oracle · Java · WAS 공식 문서 원전 색인 (`43`건)

이 문서에 수록된 모든 외부 URL은 `2026-12-23` 기준 `HTTP 200` 응답 및 해당 원문 조항 실존 여부를 직접 확인한 1차 공식 문서이며, 전체 **43건**의 URL·바이트 크기·`SHA-256` 매니페스트가 [ref/README.md](../ref/README.md) (`ref/official-2009/MANIFEST.json`)에 고정되어 있으며, 저작권 보호를 위해 HTML·DTD 원문 사본은 공개 저장소에 포함하지 않고 `python3 troubleshooting-2/scripts/fetch_official_refs.py`로 로컬 재수집합니다.

---

## 1. Oracle Database (`9i R2` · `10g R2` · `11g R1` · `19c`) — 메모리·커서·`ORA-01000`·동적 뷰 (`11`건)

| 구분 | 문서 및 절 | 검증된 공식 URL | 장애와의 직접 연결 근거 |
| :--- | :--- | :--- | :--- |
| 오류 코드 | Oracle 9i R2 Error Messages (`A96525`) — `ORA-01000` | https://docs.oracle.com/cd/B10501_01/server.920/a96525/e900.htm | `ORA-01000 maximum open cursors exceeded` 원문 정의 *(참고: 10g R2 `b14219/e900.htm`·11g R2 `e17766/e900.htm` 웹판에는 편집 누락으로 `ORA-01000`이 빠져 있음)* |
| 오류 코드(현행) | Oracle 19c Error Messages — `ORA-01000` | https://docs.oracle.com/en/database/oracle/oracle-database/19/errmg/ORA-00910.html | `ORA-01000: maximum open cursors exceeded` 현행 원문 확인 |
| 메모리 아키텍처 | Oracle 10g R2 Concepts (`B14220`) — `Memory Architecture` | https://docs.oracle.com/cd/B19306_01/server.102/b14220/memory.htm | PGA / UGA / Private SQL Area 구조 — 커서 누수가 서버 메모리 점유율 상승으로 이어지는 원리 |
| 커서 생명주기 | Oracle 10g R2 Concepts (`B14220`) — `SQL, PL/SQL, and Java` | https://docs.oracle.com/cd/B19306_01/server.102/b14220/sqlplsql.htm | SQL 커서와 Private SQL Area의 오픈·파싱·해제 생명주기 |
| 초기화 파라미터 | Oracle 10g R2 Reference (`B14237`) — `OPEN_CURSORS` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/initparams138.htm | 단일 세션 동시 최대 커서 수 상한(기본값 `50`) |
| 커서 캐시 파라미터 | Oracle 10g R2 Reference (`B14237`) — `SESSION_CACHED_CURSORS` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/initparams189.htm | `OPEN_CURSORS`와 구분되는 세션 캐시 커서 상한 |
| 동적 성능 뷰 | Oracle 10g R2 Reference (`B14237`) — `V$OPEN_CURSOR` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2008.htm | 세션별 열린 커서(`SID`, `USER_NAME`, `SQL_ID`, `SQL_TEXT`) 진단 뷰 |
| 동적 성능 뷰 | Oracle 10g R2 Reference (`B14237`) — `V$SESSION` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2088.htm | 누수 발생 WAS 호스트·프로그램·세션 `SID`/`SERIAL#` 조인 뷰 |
| 동적 성능 뷰 | Oracle 10g R2 Reference (`B14237`) — `V$SESSTAT` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2098.htm | `opened cursors current` 세션별 수치 집계 뷰 |
| 동적 성능 뷰 | Oracle 10g R2 Reference (`B14237`) — `V$SQL` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2113.htm | `SQL_ID` 기준으로 누수된 쿼리 전문 확인 |
| 동적 성능 뷰 | Oracle 10g R2 Reference (`B14237`) — `V$STATNAME` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2136.htm | `V$SESSTAT.STATISTIC#`를 `'opened cursors current'` 이름으로 매핑 |

### Oracle 현장 DBA 진단 SQL (10g R2 기준)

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

---

## 2. Oracle 10g R2 · 11g R1 JDBC Developer's Guide (`7`건)

| 문서 및 절 | 검증된 공식 URL | 핵심 원문 근거 |
| :--- | :--- | :--- |
| `Closing the ResultSet and Statement Objects` (`10g R2`) | https://docs.oracle.com/cd/B19306_01/java.102/b14355/basic.htm#i1006632 | *"The drivers do not have finalizer methods... If you close only the result set, then the cursor is not released... Typically, you should put close statements in a finally clause."* |
| `Memory Leaks and Running Out of Cursors` (`10g R2`) | https://docs.oracle.com/cd/B19306_01/java.102/b14355/apxtblsh.htm#i1005250 | *"Oracle JDBC drivers do not have finalizer methods. They perform cleanup routines by using the close method of the ResultSet and Statement classes."* |
| `Statement Caching` (`10g R2`) | https://docs.oracle.com/cd/B19306_01/java.102/b14355/stmtcach.htm#i1069942 | 문장 캐시 활성화 시 암묵적·명시적 Statement 수명 관리 |
| `Implicit Connection Caching` (`10g R2`) | https://docs.oracle.com/cd/B19306_01/java.102/b14355/concache.htm | Oracle 커넥션 캐시 환경의 물리 커넥션 재사용 구조 |
| `Result Set` (`10g R2`) | https://docs.oracle.com/cd/B19306_01/java.102/b14355/resltset.htm | ResultSet 라이프사이클과 페치 버퍼 메모리 소비 |
| `Coding Tips` (`10g R2`) | https://docs.oracle.com/cd/B19306_01/java.102/b14355/apxtips.htm | 실전 Oracle JDBC 자원 해제 및 성능 코딩 지침 |
| `Troubleshooting` (`11g R1`) | https://docs.oracle.com/cd/B28359_01/java.111/b31224/apxtblsh.htm | 11g R1에서도 동일하게 finalizer 부재 및 `Statement.close()` 의무 명시 |

---

## 3. Java Language Specification & Java Virtual Machine Specification (`7`건)

| 명세 조항 | 검증된 공식 URL | 장애와의 직접 연결 근거 |
| :--- | :--- | :--- |
| JLS `§11.3` Run-Time Handling of an Exception | https://docs.oracle.com/javase/specs/jls/se7/html/jls-11.html#jls-11.3 | 예외 전파(Exception Propagation) 및 동적 제어 이전 규칙 |
| JLS `§12.6` Finalization of Class Instances | https://docs.oracle.com/javase/specs/jls/se7/html/jls-12.html#jls-12.6 | GC 파이널라이제이션 시점 미보장 |
| JLS `§14.1` Normal and Abrupt Completion of Statements | https://docs.oracle.com/javase/specs/jls/se7/html/jls-14.html#jls-14.1 | 비정상 완료(Abrupt Completion) 시 남은 문장(`stmt.close()`) 스킵 규칙 |
| JLS `§14.20.2` Execution of `try-finally` and `try-catch-finally` | https://docs.oracle.com/javase/specs/jls/se7/html/jls-14.html#jls-14.20.2 | `finally` 비정상 완료 시 `try` 원본 예외 폐기(Exception Masking) |
| JLS `§14.20.3` `try-with-resources` (Java 7, 2011) | https://docs.oracle.com/javase/specs/jls/se7/html/jls-14.html#jls-14.20.3 | 2009년 7·7 이후 2년 뒤 도입된 자동 역순 해제 및 `addSuppressed()` 표준 |
| JVMS `§2.10` Exceptions | https://docs.oracle.com/javase/specs/jvms/se7/html/jvms-2.html#jvms-2.10 | `exception_table` 검색, 매칭 실패 시 프레임 Pop 및 호출자 재던짐 |
| JVMS `§3.12` · `§3.13` Compiling `finally` | https://docs.oracle.com/javase/specs/jvms/se7/html/jvms-3.html#jvms-3.13 | `try-catch-finally`의 공식 바이트코드 컴파일 구조 |
| JVMS `§4.7.3` The `Code` Attribute (`exception_table`) | https://docs.oracle.com/javase/specs/jvms/se7/html/jvms-4.html#jvms-4.7.3 | `start_pc`, `end_pc`, `handler_pc`, `catch_type` 클래스 파일 바이너리 규격 |
| JVMS `§6.5` `athrow` · `jsr` · `ret` Instructions | https://docs.oracle.com/javase/specs/jvms/se7/html/jvms-6.html | 예외 던지기(`athrow`) 및 구형 JDK 1.4/1.5 `finally` 서브루틴(`jsr`/`ret`) 명령어 정의 |

---

## 4. Java SE 5.0 (`1.5.0`) · Java SE 6 · Java SE 7 공식 API Javadoc (`13`건)

| API 클래스 | 버전 | 검증된 공식 URL | 핵심 내용 |
| :--- | :---: | :--- | :--- |
| `java.sql.Statement` | SE 5.0 | https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/Statement.html | `close()` 즉시 호출 권고 |
| `java.sql.PreparedStatement` | SE 5.0 | https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/PreparedStatement.html | 파라미터 바인딩 프리컴파일 문장 인터페이스 |
| `java.sql.ResultSet` | SE 5.0 | https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/ResultSet.html | `ResultSet.close()` 자원 해제 명세 |
| `java.sql.Connection` | SE 5.0 | https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/Connection.html | `Connection.close()` 및 문장 생성 API |
| `java.sql.SQLException` | SE 5.0 | https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/SQLException.html | `getErrorCode()` 벤더 코드(`1000`, `1013`) |
| `javax.sql.DataSource` | SE 5.0 | https://docs.oracle.com/javase/1.5.0/docs/api/javax/sql/DataSource.html | JNDI 커넥션 풀 진입 인터페이스 |
| `javax.sql.PooledConnection` | SE 5.0 | https://docs.oracle.com/javase/1.5.0/docs/api/javax/sql/PooledConnection.html | 논리 `Connection.close()`가 물리 DB 세션을 닫지 않고 풀로 반납함을 명시한 Java 표준 스펙 |
| `javax.naming.InitialContext` | SE 5.0 | https://docs.oracle.com/javase/1.5.0/docs/api/javax/naming/InitialContext.html | 2009년 WAS XML JNDI `DataSource` 룩업 표준 API |
| `java.lang.Object` | SE 5.0 | https://docs.oracle.com/javase/1.5.0/docs/api/java/lang/Object.html | `finalize()` 실행 시점 미보장 |
| `java.lang.Throwable` | SE 5.0 | https://docs.oracle.com/javase/1.5.0/docs/api/java/lang/Throwable.html | 2009년 당시 `addSuppressed()` 메서드가 부재했음을 원문으로 증명 |
| `java.sql.Statement` | SE 6 | https://docs.oracle.com/javase/6/docs/api/java/sql/Statement.html | JDBC 4.0 `isClosed()` 추가 시점 API |
| `java.lang.Throwable` | SE 7 | https://docs.oracle.com/javase/7/docs/api/java/lang/Throwable.html | 2011년 Java 7에서 `addSuppressed()`/`getSuppressed()` 최초 도입 대조 |
| `java.lang.AutoCloseable` | SE 7 | https://docs.oracle.com/javase/7/docs/api/java/lang/AutoCloseable.html | 2011년 Java 7 `try-with-resources` 대상 인터페이스 대조 |

---

## 5. 2009년 WAS JNDI 풀 · Commons DBCP · Commons DbUtils · Struts 1.3 XML DTD (`5`건)

| 구성 요소 | 문서명 | 검증된 공식 URL | 핵심 내용 |
| :--- | :--- | :--- | :--- |
| WAS JNDI 풀 | Apache Tomcat 6.0 — JNDI Datasource HOW-TO | https://tomcat.apache.org/tomcat-6.0-doc/jndi-datasource-examples-howto.html#Random_Connection_Closed_Exceptions | 커넥션 풀 반납 시 물리 세션 유지 명시 및 Java 5/6 `finally` 독립 해제 정석 코드 |
| 풀 설정 정본 | Apache Commons DBCP — `BasicDataSource` Configuration | https://commons.apache.org/proper/commons-dbcp/configuration.html | 2009년 실무 풀 누수 완화 옵션(`maxActive`, `removeAbandoned`, `poolPreparedStatements`, `maxOpenPreparedStatements`) |
| 레거시 해제 유틸 | Apache Commons DbUtils — `DbUtils.closeQuietly` | https://commons.apache.org/proper/commons-dbutils/apidocs/org/apache/commons/dbutils/DbUtils.html | `finally` 내 2차 `SQLException` 연쇄 스킵·마스킹 방지 표준 유틸리티 |
| XML 빈 스키마 | Apache Struts 1.3 Official DTD (`struts-config_1_3.dtd`) | https://struts.apache.org/dtds/struts-config_1_3.dtd | 2009년 비-스프링 `<form-beans>`·`<action-mappings>` 공식 XML DTD 원문 |
| 프레임워크 아카이브 | Apache Struts Releases Archive | https://struts.apache.org/releases.html | Struts 1.x 계보 및 지원 종료 기록 |

---

## 6. 오프라인 원전 · Java API 시그니처 · URL 직접 검증 명령어

```bash
# 1. 로컬 JDK에서 본 문서 4절의 JDBC·예외 표준 API 시그니처(close, isClosed, addSuppressed) 대조
javap -p java.sql.Statement java.sql.PreparedStatement java.sql.ResultSet javax.sql.PooledConnection java.lang.Throwable

# 2. 오프라인 원전 43건에서 핵심 장애 인과 조항 원문 직접 검색
rg -n "finalizer|cursor is not released|ORA-01000|returns it to the pool|addSuppressed" ref/official-2009/

# 3. 공식 원전 URL HTTP 200 생존 여부 단건 확인 (네트워크 필요)
curl -sI -o /dev/null -w "%{http_code}\n" https://docs.oracle.com/cd/B19306_01/java.102/b14355/basic.htm
```

*(워크스페이스 공통 자주 쓰이는 진단 명령어 모음은 [`docs/FREQUENT_DIAGNOSTIC_COMMANDS.md`](../../docs/FREQUENT_DIAGNOSTIC_COMMANDS.md)에 통합 정리되어 있습니다.)*
