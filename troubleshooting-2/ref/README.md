# 2009년 Oracle · Java · Apache 공식 원전 오프라인 보관소 (`ref/official-2009`)

- 수집 일시 (UTC): `2026-12-23T13:41:58.803717+00:00`
- 보관 건수: `43`건 (전원 `HTTP 200`, SHA-256 매니페스트: [MANIFEST.json](./official-2009/MANIFEST.json))
- 구성 계층: Oracle 서버 메모리·커서·동적 뷰(`11`건) · Oracle 10g/11g JDBC(`7`건) · JLS/JVMS 바이트코드·컴파일 명세(`7`건) · Java SE 5/6/7 API(`13`건) · Tomcat 6 JNDI/DBCP/DbUtils/Struts 1.3 DTD(`5`건)
- 로컬 재수집 명령: `python3 troubleshooting-2/scripts/fetch_official_refs.py` *(저작권 보호 대상인 HTML·DTD 원문 사본은 `.gitignore`로 제외하며, 본 저장소는 `MANIFEST.json`과 재수집 스크립트만 추적합니다)*

| 파일명 | 문서 설명 | 크기(Bytes) | SHA-256 (앞 12자리) | 원본 URL |
| :--- | :--- | ---: | :---: | :--- |
| `oracle-9i-r2-ora-01000-e900.html` | Oracle 9i R2 Error Messages — ORA-01000 | 300,304 | `0a89367ebf7b` | https://docs.oracle.com/cd/B10501_01/server.920/a96525/e900.htm |
| `oracle-19c-ora-01000.html` | Oracle 19c Error Messages — ORA-01000 | 527,020 | `9ffdf0e67a1f` | https://docs.oracle.com/en/database/oracle/oracle-database/19/errmg/ORA-00910.html |
| `oracle-10g-r2-concepts-memory.html` | Oracle 10g R2 Concepts — Memory Architecture (PGA/UGA/Private SQL Area) | 71,764 | `df91e3bb54f3` | https://docs.oracle.com/cd/B19306_01/server.102/b14220/memory.htm |
| `oracle-10g-r2-concepts-sql-cursors.html` | Oracle 10g R2 Concepts — SQL, PL/SQL, and Java (Cursors) | 122,139 | `a1f7a7e9ddca` | https://docs.oracle.com/cd/B19306_01/server.102/b14220/sqlplsql.htm |
| `oracle-10g-r2-open-cursors.html` | Oracle 10g R2 Reference — OPEN_CURSORS | 9,368 | `90e43f8faddf` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/initparams138.htm |
| `oracle-10g-r2-session-cached-cursors.html` | Oracle 10g R2 Reference — SESSION_CACHED_CURSORS | 9,357 | `2e77d3bcdcbd` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/initparams189.htm |
| `oracle-10g-r2-v-open-cursor.html` | Oracle 10g R2 Reference — V$OPEN_CURSOR | 9,727 | `5773a1d36985` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2008.htm |
| `oracle-10g-r2-v-session.html` | Oracle 10g R2 Reference — V$SESSION | 69,516 | `37190c3b7af0` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2088.htm |
| `oracle-10g-r2-v-sesstat.html` | Oracle 10g R2 Reference — V$SESSTAT | 8,772 | `051f3c25bfc9` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2098.htm |
| `oracle-10g-r2-v-sql.html` | Oracle 10g R2 Reference — V$SQL | 33,656 | `6c66ea1e43fd` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2113.htm |
| `oracle-10g-r2-v-statname.html` | Oracle 10g R2 Reference — V$STATNAME | 9,819 | `1e207b8ed8d0` | https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2136.htm |
| `oracle-10g-r2-jdbc-basic.html` | Oracle 10g R2 JDBC Guide — Closing ResultSet and Statement Objects | 30,998 | `c3ff54a3887d` | https://docs.oracle.com/cd/B19306_01/java.102/b14355/basic.htm |
| `oracle-10g-r2-jdbc-troubleshooting.html` | Oracle 10g R2 JDBC Guide — Memory Leaks and Running Out of Cursors | 24,585 | `7897d44e8882` | https://docs.oracle.com/cd/B19306_01/java.102/b14355/apxtblsh.htm |
| `oracle-10g-r2-jdbc-stmt-caching.html` | Oracle 10g R2 JDBC Guide — Statement Caching | 31,369 | `2d292029239b` | https://docs.oracle.com/cd/B19306_01/java.102/b14355/stmtcach.htm |
| `oracle-10g-r2-jdbc-concache.html` | Oracle 10g R2 JDBC Guide — Implicit Connection Caching | 57,729 | `83e2b51da38b` | https://docs.oracle.com/cd/B19306_01/java.102/b14355/concache.htm |
| `oracle-10g-r2-jdbc-resltset.html` | Oracle 10g R2 JDBC Guide — Result Set | 78,201 | `4278a865793b` | https://docs.oracle.com/cd/B19306_01/java.102/b14355/resltset.htm |
| `oracle-10g-r2-jdbc-apxtips.html` | Oracle 10g R2 JDBC Guide — Coding Tips | 22,017 | `7853321b711a` | https://docs.oracle.com/cd/B19306_01/java.102/b14355/apxtips.htm |
| `oracle-11g-r1-jdbc-troubleshooting.html` | Oracle 11g R1 JDBC Guide — Troubleshooting | 24,643 | `c8c5b00e51b2` | https://docs.oracle.com/cd/B28359_01/java.111/b31224/apxtblsh.htm |
| `jls-se7-ch11-exceptions.html` | Java Language Specification — Ch.11 Exceptions (§11.3) | 69,202 | `4382d0397310` | https://docs.oracle.com/javase/specs/jls/se7/html/jls-11.html |
| `jls-se7-ch12-execution.html` | Java Language Specification — Ch.12 Execution (§12.6 Finalization) | 123,514 | `fd3a0b30f6e0` | https://docs.oracle.com/javase/specs/jls/se7/html/jls-12.html |
| `jls-se7-ch14-blocks-statements.html` | Java Language Specification — Ch.14 Blocks and Statements (§14.1, §14.20.2, §14.20.3) | 291,423 | `8219d7ac7b6b` | https://docs.oracle.com/javase/specs/jls/se7/html/jls-14.html |
| `jvms-se7-ch2-exceptions.html` | Java Virtual Machine Specification — Ch.2 (§2.10 Exceptions) | 211,194 | `87f2f2ce0f6b` | https://docs.oracle.com/javase/specs/jvms/se7/html/jvms-2.html |
| `jvms-se7-ch3-compiling-finally.html` | Java Virtual Machine Specification — Ch.3 (§3.12 Exceptions, §3.13 Compiling finally) | 120,195 | `c5241315a066` | https://docs.oracle.com/javase/specs/jvms/se7/html/jvms-3.html |
| `jvms-se7-ch4-classfile-exception-table.html` | Java Virtual Machine Specification — Ch.4 (§4.7.3 Code Attribute / exception_table) | 900,055 | `9f2e438dac22` | https://docs.oracle.com/javase/specs/jvms/se7/html/jvms-4.html |
| `jvms-se7-ch6-instructions-athrow-jsr.html` | Java Virtual Machine Specification — Ch.6 (§6.5 athrow, jsr, ret Instructions) | 997,915 | `0e6247e7460d` | https://docs.oracle.com/javase/specs/jvms/se7/html/jvms-6.html |
| `jdk5-javadoc-statement.html` | Java SE 5.0 API — java.sql.Statement | 83,832 | `0774cc0f3758` | https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/Statement.html |
| `jdk5-javadoc-preparedstatement.html` | Java SE 5.0 API — java.sql.PreparedStatement | 78,136 | `3a568af17de9` | https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/PreparedStatement.html |
| `jdk5-javadoc-resultset.html` | Java SE 5.0 API — java.sql.ResultSet | 248,068 | `e44be4302fe9` | https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/ResultSet.html |
| `jdk5-javadoc-connection.html` | Java SE 5.0 API — java.sql.Connection | 88,892 | `9f417d78e6b1` | https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/Connection.html |
| `jdk5-javadoc-sqlexception.html` | Java SE 5.0 API — java.sql.SQLException | 22,669 | `c38a1ec1bf06` | https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/SQLException.html |
| `jdk5-javadoc-datasource.html` | Java SE 5.0 API — javax.sql.DataSource | 20,849 | `d29f45540e2b` | https://docs.oracle.com/javase/1.5.0/docs/api/javax/sql/DataSource.html |
| `jdk5-javadoc-pooledconnection.html` | Java SE 5.0 API — javax.sql.PooledConnection | 17,747 | `ccaa4058c861` | https://docs.oracle.com/javase/1.5.0/docs/api/javax/sql/PooledConnection.html |
| `jdk5-javadoc-initialcontext.html` | Java SE 5.0 API — javax.naming.InitialContext | 105,094 | `903ab3cc4715` | https://docs.oracle.com/javase/1.5.0/docs/api/javax/naming/InitialContext.html |
| `jdk5-javadoc-object.html` | Java SE 5.0 API — java.lang.Object#finalize | 42,451 | `16b32d12537c` | https://docs.oracle.com/javase/1.5.0/docs/api/java/lang/Object.html |
| `jdk5-javadoc-throwable.html` | Java SE 5.0 API — java.lang.Throwable (pre-addSuppressed) | 44,611 | `2c08f7c52a1e` | https://docs.oracle.com/javase/1.5.0/docs/api/java/lang/Throwable.html |
| `jdk6-javadoc-statement.html` | Java SE 6 API — java.sql.Statement | 96,581 | `9b907cbe9da4` | https://docs.oracle.com/javase/6/docs/api/java/sql/Statement.html |
| `jdk7-javadoc-throwable-suppressed.html` | Java SE 7 API — java.lang.Throwable (addSuppressed introduced) | 53,326 | `47831d6df8e1` | https://docs.oracle.com/javase/7/docs/api/java/lang/Throwable.html |
| `jdk7-javadoc-autocloseable.html` | Java SE 7 API — java.lang.AutoCloseable | 27,201 | `90f9fb4d97b0` | https://docs.oracle.com/javase/7/docs/api/java/lang/AutoCloseable.html |
| `apache-tomcat-6-jndi-datasource-howto.html` | Apache Tomcat 6.0 — JNDI Datasource HOW-TO | 54,597 | `3bc5d49f053f` | https://tomcat.apache.org/tomcat-6.0-doc/jndi-datasource-examples-howto.html |
| `apache-commons-dbcp-configuration.html` | Apache Commons DBCP — BasicDataSource Configuration | 31,890 | `5d13c711ea09` | https://commons.apache.org/proper/commons-dbcp/configuration.html |
| `apache-commons-dbutils.html` | Apache Commons DbUtils — DbUtils.closeQuietly | 39,940 | `32f3ca0b9b9a` | https://commons.apache.org/proper/commons-dbutils/apidocs/org/apache/commons/dbutils/DbUtils.html |
| `apache-struts-config-1.3.dtd` | Apache Struts 1.3 — Official struts-config_1_3.dtd XML Schema | 36,395 | `91bde439c296` | https://struts.apache.org/dtds/struts-config_1_3.dtd |
| `apache-struts-releases.html` | Apache Struts — Releases Archive (Struts 1.x) | 94,400 | `bf8837bd8677` | https://struts.apache.org/releases.html |

## 오프라인 보관소 무결성 및 XML 설정 검증 명령어

```bash
# 1. 오프라인 보관 파일 43건의 SHA-256 다이제스트 출력
shasum -a 256 troubleshooting-2/ref/official-2009/*.html troubleshooting-2/ref/official-2009/*.dtd

# 2. MANIFEST.json 기록(43건 바이트 크기 · SHA-256) 전수 대조
python3 -c 'import hashlib,json,pathlib; m=json.loads(pathlib.Path("troubleshooting-2/ref/official-2009/MANIFEST.json").read_text()); assert all(len((d:=pathlib.Path("ref/official-2009",e["file"]).read_bytes()))==e["bytes"] and hashlib.sha256(d).hexdigest()==e["sha256"] for e in m["entries"]); print("MANIFEST_OK:", len(m["entries"]))'

# 3. 2009년 비-스프링 XML 설정 파일 구문 유효성 검증
xmllint --noout troubleshooting-2/config/struts-config.xml troubleshooting-2/config/datasource.xml
```
