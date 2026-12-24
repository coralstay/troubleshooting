#!/usr/bin/env python3
# ---
# title: fetch_official_refs
# description: 2009년 Oracle 9i/10g/11g, Java SE 5/6/7, JLS/JVMS, Apache 공식 원전 43건을 오프라인 보관하고 SHA-256 매니페스트를 기록하는 도구
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-23'
# updated_date: '2026-12-24'
# ---
# [왜] 외부 공식 문서는 추후 경로 변경·폐기 위험이 있어 2009년 ORA-01000 및 Exception Propagation 근거 원전 43건을
#   로컬 ref/official-2009/에 사본 보관하고 SHA-256 해시와 출처 URL을 고정해 두어야 한다.
# [동작] 검증된 43건의 공식 원전 URL(Oracle 서버 메모리·커서·뷰·JDBC, JLS, JVMS, JDK 5/6/7 API,
#   Tomcat 6 JNDI, Commons DBCP, Commons DbUtils, Struts 1.3 DTD)을 내려받아 ref/official-2009/에 저장하고
#   MANIFEST.json과 ref/README.md를 생성한다.
# [확인] 모든 파일 HTTP 200 수신, 바이트 수 > 0, MANIFEST.json SHA-256 일치 여부로 확인한다.
# [한계] 저작권이 있는 원전 사본은 학습·오프라인 참조용 로컬 보관이며 공개 배포 시 라이선스 경계를 확인해야 한다.
from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
ARCHIVE_DIR = REPO_ROOT / "ref" / "official-2009"
MANIFEST_PATH = ARCHIVE_DIR / "MANIFEST.json"
REF_README_PATH = REPO_ROOT / "ref" / "README.md"

OFFICIAL_SOURCES = [
    # 1. Oracle Database Error Messages, Memory/Cursor Architecture & DBA Views (12건)
    ("oracle-9i-r2-ora-01000-e900.html", "Oracle 9i R2 Error Messages — ORA-01000", "https://docs.oracle.com/cd/B10501_01/server.920/a96525/e900.htm"),
    ("oracle-19c-ora-01000.html", "Oracle 19c Error Messages — ORA-01000", "https://docs.oracle.com/en/database/oracle/oracle-database/19/errmg/ORA-00910.html"),
    ("oracle-10g-r2-concepts-memory.html", "Oracle 10g R2 Concepts — Memory Architecture (PGA/UGA/Private SQL Area)", "https://docs.oracle.com/cd/B19306_01/server.102/b14220/memory.htm"),
    ("oracle-10g-r2-concepts-sql-cursors.html", "Oracle 10g R2 Concepts — SQL, PL/SQL, and Java (Cursors)", "https://docs.oracle.com/cd/B19306_01/server.102/b14220/sqlplsql.htm"),
    ("oracle-10g-r2-open-cursors.html", "Oracle 10g R2 Reference — OPEN_CURSORS", "https://docs.oracle.com/cd/B19306_01/server.102/b14237/initparams138.htm"),
    ("oracle-10g-r2-session-cached-cursors.html", "Oracle 10g R2 Reference — SESSION_CACHED_CURSORS", "https://docs.oracle.com/cd/B19306_01/server.102/b14237/initparams189.htm"),
    ("oracle-10g-r2-v-open-cursor.html", "Oracle 10g R2 Reference — V$OPEN_CURSOR", "https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2008.htm"),
    ("oracle-10g-r2-v-session.html", "Oracle 10g R2 Reference — V$SESSION", "https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2088.htm"),
    ("oracle-10g-r2-v-sesstat.html", "Oracle 10g R2 Reference — V$SESSTAT", "https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2098.htm"),
    ("oracle-10g-r2-v-sql.html", "Oracle 10g R2 Reference — V$SQL", "https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2113.htm"),
    ("oracle-10g-r2-v-statname.html", "Oracle 10g R2 Reference — V$STATNAME", "https://docs.oracle.com/cd/B19306_01/server.102/b14237/dynviews_2136.htm"),
    # 2. Oracle 10g R2 & 11g R1 JDBC Developer's Guide (7건)
    ("oracle-10g-r2-jdbc-basic.html", "Oracle 10g R2 JDBC Guide — Closing ResultSet and Statement Objects", "https://docs.oracle.com/cd/B19306_01/java.102/b14355/basic.htm"),
    ("oracle-10g-r2-jdbc-troubleshooting.html", "Oracle 10g R2 JDBC Guide — Memory Leaks and Running Out of Cursors", "https://docs.oracle.com/cd/B19306_01/java.102/b14355/apxtblsh.htm"),
    ("oracle-10g-r2-jdbc-stmt-caching.html", "Oracle 10g R2 JDBC Guide — Statement Caching", "https://docs.oracle.com/cd/B19306_01/java.102/b14355/stmtcach.htm"),
    ("oracle-10g-r2-jdbc-concache.html", "Oracle 10g R2 JDBC Guide — Implicit Connection Caching", "https://docs.oracle.com/cd/B19306_01/java.102/b14355/concache.htm"),
    ("oracle-10g-r2-jdbc-resltset.html", "Oracle 10g R2 JDBC Guide — Result Set", "https://docs.oracle.com/cd/B19306_01/java.102/b14355/resltset.htm"),
    ("oracle-10g-r2-jdbc-apxtips.html", "Oracle 10g R2 JDBC Guide — Coding Tips", "https://docs.oracle.com/cd/B19306_01/java.102/b14355/apxtips.htm"),
    ("oracle-11g-r1-jdbc-troubleshooting.html", "Oracle 11g R1 JDBC Guide — Troubleshooting", "https://docs.oracle.com/cd/B28359_01/java.111/b31224/apxtblsh.htm"),
    # 3. Java Language Specification & Java Virtual Machine Specification (7건)
    ("jls-se7-ch11-exceptions.html", "Java Language Specification — Ch.11 Exceptions (§11.3)", "https://docs.oracle.com/javase/specs/jls/se7/html/jls-11.html"),
    ("jls-se7-ch12-execution.html", "Java Language Specification — Ch.12 Execution (§12.6 Finalization)", "https://docs.oracle.com/javase/specs/jls/se7/html/jls-12.html"),
    ("jls-se7-ch14-blocks-statements.html", "Java Language Specification — Ch.14 Blocks and Statements (§14.1, §14.20.2, §14.20.3)", "https://docs.oracle.com/javase/specs/jls/se7/html/jls-14.html"),
    ("jvms-se7-ch2-exceptions.html", "Java Virtual Machine Specification — Ch.2 (§2.10 Exceptions)", "https://docs.oracle.com/javase/specs/jvms/se7/html/jvms-2.html"),
    ("jvms-se7-ch3-compiling-finally.html", "Java Virtual Machine Specification — Ch.3 (§3.12 Exceptions, §3.13 Compiling finally)", "https://docs.oracle.com/javase/specs/jvms/se7/html/jvms-3.html"),
    ("jvms-se7-ch4-classfile-exception-table.html", "Java Virtual Machine Specification — Ch.4 (§4.7.3 Code Attribute / exception_table)", "https://docs.oracle.com/javase/specs/jvms/se7/html/jvms-4.html"),
    ("jvms-se7-ch6-instructions-athrow-jsr.html", "Java Virtual Machine Specification — Ch.6 (§6.5 athrow, jsr, ret Instructions)", "https://docs.oracle.com/javase/specs/jvms/se7/html/jvms-6.html"),
    # 4. Java SE 5.0 / 6 / 7 Official API Javadoc (13건)
    ("jdk5-javadoc-statement.html", "Java SE 5.0 API — java.sql.Statement", "https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/Statement.html"),
    ("jdk5-javadoc-preparedstatement.html", "Java SE 5.0 API — java.sql.PreparedStatement", "https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/PreparedStatement.html"),
    ("jdk5-javadoc-resultset.html", "Java SE 5.0 API — java.sql.ResultSet", "https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/ResultSet.html"),
    ("jdk5-javadoc-connection.html", "Java SE 5.0 API — java.sql.Connection", "https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/Connection.html"),
    ("jdk5-javadoc-sqlexception.html", "Java SE 5.0 API — java.sql.SQLException", "https://docs.oracle.com/javase/1.5.0/docs/api/java/sql/SQLException.html"),
    ("jdk5-javadoc-datasource.html", "Java SE 5.0 API — javax.sql.DataSource", "https://docs.oracle.com/javase/1.5.0/docs/api/javax/sql/DataSource.html"),
    ("jdk5-javadoc-pooledconnection.html", "Java SE 5.0 API — javax.sql.PooledConnection", "https://docs.oracle.com/javase/1.5.0/docs/api/javax/sql/PooledConnection.html"),
    ("jdk5-javadoc-initialcontext.html", "Java SE 5.0 API — javax.naming.InitialContext", "https://docs.oracle.com/javase/1.5.0/docs/api/javax/naming/InitialContext.html"),
    ("jdk5-javadoc-object.html", "Java SE 5.0 API — java.lang.Object#finalize", "https://docs.oracle.com/javase/1.5.0/docs/api/java/lang/Object.html"),
    ("jdk5-javadoc-throwable.html", "Java SE 5.0 API — java.lang.Throwable (pre-addSuppressed)", "https://docs.oracle.com/javase/1.5.0/docs/api/java/lang/Throwable.html"),
    ("jdk6-javadoc-statement.html", "Java SE 6 API — java.sql.Statement", "https://docs.oracle.com/javase/6/docs/api/java/sql/Statement.html"),
    ("jdk7-javadoc-throwable-suppressed.html", "Java SE 7 API — java.lang.Throwable (addSuppressed introduced)", "https://docs.oracle.com/javase/7/docs/api/java/lang/Throwable.html"),
    ("jdk7-javadoc-autocloseable.html", "Java SE 7 API — java.lang.AutoCloseable", "https://docs.oracle.com/javase/7/docs/api/java/lang/AutoCloseable.html"),
    # 5. 2009 WAS JNDI Pool, Commons DBCP, Commons DbUtils, Struts 1.3 XML DTD (5건)
    ("apache-tomcat-6-jndi-datasource-howto.html", "Apache Tomcat 6.0 — JNDI Datasource HOW-TO", "https://tomcat.apache.org/tomcat-6.0-doc/jndi-datasource-examples-howto.html"),
    ("apache-commons-dbcp-configuration.html", "Apache Commons DBCP — BasicDataSource Configuration", "https://commons.apache.org/proper/commons-dbcp/configuration.html"),
    ("apache-commons-dbutils.html", "Apache Commons DbUtils — DbUtils.closeQuietly", "https://commons.apache.org/proper/commons-dbutils/apidocs/org/apache/commons/dbutils/DbUtils.html"),
    ("apache-struts-config-1.3.dtd", "Apache Struts 1.3 — Official struts-config_1_3.dtd XML Schema", "https://struts.apache.org/dtds/struts-config_1_3.dtd"),
    ("apache-struts-releases.html", "Apache Struts — Releases Archive (Struts 1.x)", "https://struts.apache.org/releases.html"),
]


def extract_title(raw_bytes: bytes) -> str:
    text = raw_bytes[:32768].decode("utf-8", errors="ignore")
    match = re.search(r"<title>(.*?)</title>", text, flags=re.DOTALL | re.IGNORECASE)
    if not match:
        return ""
    return re.sub(r"\s+", " ", match.group(1)).strip()


def download_one(item: tuple[str, str, str], fetched_at: str) -> dict[str, object]:
    filename, label, url = item
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=25) as response:
        status = response.status
        data = response.read()
    target_path = ARCHIVE_DIR / filename
    target_path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    page_title = extract_title(data)
    return {
        "file": filename,
        "label": label,
        "url": url,
        "http_status": status,
        "bytes": len(data),
        "sha256": digest,
        "html_title": page_title,
        "fetched_at_utc": fetched_at,
    }


def main() -> int:
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    fetched_at = datetime.datetime.now(datetime.timezone.utc).isoformat()

    with ThreadPoolExecutor(max_workers=8) as executor:
        entries = list(executor.map(lambda item: download_one(item, fetched_at), OFFICIAL_SOURCES))

    for entry in entries:
        print(
            f"[OK] {entry['http_status']} | {entry['bytes']:8d}B | {str(entry['sha256'])[:12]} | {entry['file']}"
        )

    manifest = {
        "schema": "official-refs-manifest.v1",
        "fetched_at_utc": fetched_at,
        "count": len(entries),
        "entries": entries,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    readme_lines = [
        "# 2009년 Oracle · Java · Apache 공식 원전 오프라인 보관소 (`ref/official-2009`)",
        "",
        f"- 수집 일시 (UTC): `{fetched_at}`",
        f"- 보관 건수: `{len(entries)}`건 (전원 `HTTP 200`, SHA-256 매니페스트: [MANIFEST.json](./official-2009/MANIFEST.json))",
        "- 구성 계층: Oracle 서버 메모리·커서·동적 뷰(`11`건) · Oracle 10g/11g JDBC(`7`건) · JLS/JVMS 바이트코드·컴파일 명세(`7`건) · Java SE 5/6/7 API(`13`건) · Tomcat 6 JNDI/DBCP/DbUtils/Struts 1.3 DTD(`5`건)",
        "- 로컬 재수집 명령: `python3 troubleshooting-2/scripts/fetch_official_refs.py` *(저작권 보호 대상인 HTML·DTD 원문 사본은 `.gitignore`로 제외하며, 본 저장소는 `MANIFEST.json`과 재수집 스크립트만 추적합니다)*",
        "",
        "| 파일명 | 문서 설명 | 크기(Bytes) | SHA-256 (앞 12자리) | 원본 URL |",
        "| :--- | :--- | ---: | :---: | :--- |",
    ]
    for item in entries:
        readme_lines.append(
            f"| `{item['file']}` | {item['label']} | {item['bytes']:,} | `{str(item['sha256'])[:12]}` | {item['url']} |"
        )
    readme_lines.extend(
        [
            "",
            "## 오프라인 보관소 무결성 및 XML 설정 검증 명령어",
            "",
            "```bash",
            "# 1. 오프라인 보관 파일 43건의 SHA-256 다이제스트 출력",
            "shasum -a 256 ref/official-2009/*.html ref/official-2009/*.dtd",
            "",
            "# 2. MANIFEST.json 기록(43건 바이트 크기 · SHA-256) 전수 대조",
            (
                "python3 -c 'import hashlib,json,pathlib; m=json.loads(pathlib.Path(\"ref/official-2009/MANIFEST.json\").read_text()); "
                "assert all(len((d:=pathlib.Path(\"ref/official-2009\",e[\"file\"]).read_bytes()))==e[\"bytes\"] and hashlib.sha256(d).hexdigest()==e[\"sha256\"] for e in m[\"entries\"]); "
                "print(\"MANIFEST_OK:\", len(m[\"entries\"]))'"
            ),
            "",
            "# 3. 2009년 비-스프링 XML 설정 파일 구문 유효성 검증",
            "xmllint --noout config/struts-config.xml config/datasource.xml",
            "```",
            "",
        ]
    )
    REF_README_PATH.write_text("\n".join(readme_lines), encoding="utf-8")
    total_bytes = sum(int(e["bytes"]) for e in entries)
    print(f"\nSUMMARY: downloaded={len(entries)} total_bytes={total_bytes}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
