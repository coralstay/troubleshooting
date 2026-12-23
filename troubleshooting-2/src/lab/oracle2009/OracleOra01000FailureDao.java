// ---
// title: OracleOra01000FailureDao
// description: 2009년 Oracle 10g + Java 5 환경에서 ORA-01000과 예외 마스킹 장애를 일으키는 7종 결함 코드 및 3종 수정 대조군
// authors: [coralstay]
// license: AGPL-3.0-only
// status: draft
// created_date: '2026-12-23'
// updated_date: '2026-12-23'
// ---
// [왜] 장애를 재현하고 왜 장애인지 증명하려면 F1~F7 결함 코드 각각이 Java 비정상 완료(JLS 14.1),
//   예외 전파(JVMS 2.10), 예외 마스킹(JLS 14.20.2), Oracle JDBC 커서 규칙(basic.htm#i1006632)과
//   어떻게 충돌해 ORA-01000을 일으키는지 실행 가능한 코드로 대조해야 한다.
// [동작] F1~F7 장애 코드로 실제 ORA-01000/풀 고갈/예외 유실을 재현하고,
//   R1~R2(2009년 JDK 5 독립 finally 정석)와 R3(2011년 Java 7 try-with-resources)로 누수 0을 대조한다.
// [확인] Ora01000IncidentReproducer 19건 검증 및 javap -c -p 바이트코드 예외 테이블 추출로 확인한다.
// [한계] F1~F7은 의도적 장애 재현 코드이므로 운영 서비스에 복사해 사용하면 안 된다.
package lab.oracle2009;

import java.lang.ref.WeakReference;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;

public final class OracleOra01000FailureDao {
    private static final String SELECT_NOTICE_SQL =
            "SELECT NOTICE_TITLE FROM TB_EXT_NOTICE WHERE NOTICE_ID = ?";

    private final WasJndiConnectionPool2009 connectionPool;

    public OracleOra01000FailureDao(WasJndiConnectionPool2009 connectionPool) {
        this.connectionPool = connectionPool;
    }

    /**
     * [장애 코드 F1] try 본문 끝에만 stmt.close() 배치.
     * 원인: executeQuery() 예외 시 Abrupt Completion(JLS 14.1)으로 stmt.close()를 건너뛰고 catch로 점프.
     *       WAS 풀에 conn은 반납되지만 Oracle 세션의 커서는 V$OPEN_CURSOR에 남아 ORA-01000 유발.
     */
    public String failureF1CloseAtEndOfTryOnly(long noticeId, FaultProfile faultProfile)
            throws SQLException {
        Connection connection = null;
        PreparedStatement statement = null;
        ResultSet resultSet = null;
        try {
            connection = connectionPool.getConnection(faultProfile);
            statement = connection.prepareStatement(SELECT_NOTICE_SQL);
            statement.setLong(1, noticeId);
            resultSet = statement.executeQuery();
            String title = extractUppercaseTitle(resultSet);
            resultSet.close();
            statement.close();
            connection.close();
            return title;
        } catch (SQLException sqlException) {
            if (connection != null) {
                connection.close();
            }
            throw sqlException;
        }
    }

    /**
     * [장애 코드 F2] catch 블록 안에만 stmt.close() 배치.
     * 원인 1: 정상 완료(Normal Completion) 요청은 catch로 진입하지 않아 매 요청 커서 누수 -> ORA-01000.
     * 원인 2: 예외 시에도 stmt.close()가 2차 예외를 던지면 원본 SQL 예외가 마스킹(Exception Masking)되고 conn.close() 스킵.
     */
    public String failureF2CloseInsideCatchOnly(long noticeId, FaultProfile faultProfile)
            throws SQLException {
        Connection connection = null;
        PreparedStatement statement = null;
        ResultSet resultSet = null;
        try {
            connection = connectionPool.getConnection(faultProfile);
            statement = connection.prepareStatement(SELECT_NOTICE_SQL);
            statement.setLong(1, noticeId);
            resultSet = statement.executeQuery();
            String title = extractUppercaseTitle(resultSet);
            connection.close();
            return title;
        } catch (SQLException sqlException) {
            if (resultSet != null) {
                resultSet.close();
            }
            if (statement != null) {
                statement.close();
            }
            if (connection != null) {
                connection.close();
            }
            throw sqlException;
        }
    }

    /**
     * [장애 코드 F3] try 끝 + catch(SQLException) 양쪽에 stmt.close() 중복 배치.
     * 원인: ResultSet 매핑 중 NullPointerException 등 RuntimeException 발생 시 catch(SQLException)에 매칭되지 않아
     *       Exception Propagation(JVMS 2.10)으로 프레임이 즉시 Pop되며 stmt/conn 모두 누수.
     */
    public String failureF3CloseInTryAndCatchSqlOnly(long noticeId, FaultProfile faultProfile)
            throws SQLException {
        Connection connection = null;
        PreparedStatement statement = null;
        ResultSet resultSet = null;
        try {
            connection = connectionPool.getConnection(faultProfile);
            statement = connection.prepareStatement(SELECT_NOTICE_SQL);
            statement.setLong(1, noticeId);
            resultSet = statement.executeQuery();
            String title = extractUppercaseTitle(resultSet);
            resultSet.close();
            statement.close();
            connection.close();
            return title;
        } catch (SQLException sqlException) {
            if (resultSet != null) {
                resultSet.close();
            }
            if (statement != null) {
                statement.close();
            }
            if (connection != null) {
                connection.close();
            }
            throw sqlException;
        }
    }

    /**
     * [장애 코드 F4] 2009년 최다 실수 — 보호 없는 평면 finally (rs.close(); stmt.close(); conn.close();).
     * 원인: JLS 14.20.2에 따라 finally 내부 rs.close()가 예외로 비정상 완료되면
     *       (1) 뒤쪽 stmt.close()/conn.close()가 연쇄 스킵되어 커서·풀 동시 누수,
     *       (2) try 블록의 원본 예외 이유가 폐기되어 Exception Masking 발생.
     */
    public String failureF4FlatFinallyWithoutGuard(long noticeId, FaultProfile faultProfile)
            throws SQLException {
        Connection connection = null;
        PreparedStatement statement = null;
        ResultSet resultSet = null;
        try {
            connection = connectionPool.getConnection(faultProfile);
            statement = connection.prepareStatement(SELECT_NOTICE_SQL);
            statement.setLong(1, noticeId);
            resultSet = statement.executeQuery();
            return extractUppercaseTitle(resultSet);
        } finally {
            if (resultSet != null) {
                resultSet.close();
            }
            if (statement != null) {
                statement.close();
            }
            if (connection != null) {
                connection.close();
            }
        }
    }

    /**
     * [장애 코드 F5] finally 블록 내부 return 배치.
     * 원인: JLS 14.20.2에 따라 finally의 return 비정상 완료가 try의 SQLException을 완전히 덮어써
     *       DB 장애가 정상 응답처럼 은폐됨.
     */
    @SuppressWarnings("finally")
    public String failureF5ReturnInsideFinally(long noticeId, FaultProfile faultProfile)
            throws SQLException {
        Connection connection = null;
        PreparedStatement statement = null;
        ResultSet resultSet = null;
        String fallbackTitle = "SILENTLY_SWALLOWED_FAILURE";
        try {
            connection = connectionPool.getConnection(faultProfile);
            statement = connection.prepareStatement(SELECT_NOTICE_SQL);
            statement.setLong(1, noticeId);
            resultSet = statement.executeQuery();
            fallbackTitle = extractUppercaseTitle(resultSet);
        } finally {
            closeQuietly(resultSet, null);
            closeQuietly(statement, null);
            closeQuietly(connection, null);
            return fallbackTitle;
        }
    }

    /**
     * [장애 코드 F6] ResultSet만 닫고 Statement.close()를 누락한 코드.
     * 원인: Oracle 10g JDBC 공식 문서(basic.htm#i1006632):
     *       "If you close only the result set, then the cursor is not released."
     *       ResultSet을 닫았어도 Statement.close() 미호출 시 Oracle 서버 커서가 남아 ORA-01000 발생.
     */
    public String failureF6CloseResultSetOnlyWithoutStatementClose(
            long noticeId, FaultProfile faultProfile) throws SQLException {
        Connection connection = null;
        PreparedStatement statement = null;
        ResultSet resultSet = null;
        try {
            connection = connectionPool.getConnection(faultProfile);
            statement = connection.prepareStatement(SELECT_NOTICE_SQL);
            statement.setLong(1, noticeId);
            resultSet = statement.executeQuery();
            return extractUppercaseTitle(resultSet);
        } finally {
            closeQuietly(resultSet, null);
            // 의도적 결함: statement.close() 누락
            closeQuietly(connection, null);
        }
    }

    /**
     * [장애 코드 F7] 정상 경로 루프 내부 PreparedStatement 덮어쓰기 누수.
     * 원인: 예외가 0건이어도 반복마다 이전 Statement를 닫지 않고 변수에 덮어써 N-1개 커서 영구 누수 -> ORA-01000.
     */
    public int failureF7NormalLoopStatementOverwrite(long[] noticeIds, FaultProfile faultProfile)
            throws SQLException {
        Connection connection = null;
        PreparedStatement statement = null;
        ResultSet resultSet = null;
        int matchedCount = 0;
        try {
            connection = connectionPool.getConnection(faultProfile);
            for (int index = 0; index < noticeIds.length; index++) {
                statement = connection.prepareStatement(SELECT_NOTICE_SQL);
                statement.setLong(1, noticeIds[index]);
                resultSet = statement.executeQuery();
                if (resultSet.next()) {
                    matchedCount++;
                }
            }
            return matchedCount;
        } finally {
            closeQuietly(resultSet, null);
            closeQuietly(statement, null);
            closeQuietly(connection, null);
        }
    }

    /**
     * [2009년 JDK 5 정석 수정 R1] finally 내부 자원별 독립 try-catch(closeQuietly) 해제.
     * 근거: Tomcat 6 JNDI HOW-TO / Apache Commons DbUtils.closeQuietly / Oracle 10g JDBC Guide.
     */
    public String referenceR1Java5IsolatedFinally(
            long noticeId,
            FaultProfile faultProfile,
            List<String> closeErrorLogs) throws SQLException {
        Connection connection = null;
        PreparedStatement statement = null;
        ResultSet resultSet = null;
        try {
            connection = connectionPool.getConnection(faultProfile);
            statement = connection.prepareStatement(SELECT_NOTICE_SQL);
            statement.setLong(1, noticeId);
            resultSet = statement.executeQuery();
            return extractUppercaseTitle(resultSet);
        } finally {
            closeQuietly(resultSet, closeErrorLogs);
            closeQuietly(statement, closeErrorLogs);
            closeQuietly(connection, closeErrorLogs);
        }
    }

    /** [2009년 JDK 5 정석 루프 R2] 매 반복 내부 try-finally closeQuietly로 커서 피크 1 고정. */
    public int referenceR2Java5SafeLoop(long[] noticeIds, FaultProfile faultProfile)
            throws SQLException {
        Connection connection = null;
        int matchedCount = 0;
        try {
            connection = connectionPool.getConnection(faultProfile);
            for (int index = 0; index < noticeIds.length; index++) {
                PreparedStatement statement = null;
                ResultSet resultSet = null;
                try {
                    statement = connection.prepareStatement(SELECT_NOTICE_SQL);
                    statement.setLong(1, noticeIds[index]);
                    resultSet = statement.executeQuery();
                    if (resultSet.next()) {
                        matchedCount++;
                    }
                } finally {
                    closeQuietly(resultSet, null);
                    closeQuietly(statement, null);
                }
            }
            return matchedCount;
        } finally {
            closeQuietly(connection, null);
        }
    }

    /** [2011년 Java 7 사후 대조군 R3] try-with-resources (JLS 14.20.3 역순 자동 해제 + addSuppressed). */
    public String referenceR3Java7TryWithResources(long noticeId, FaultProfile faultProfile)
            throws SQLException {
        try (Connection connection = connectionPool.getConnection(faultProfile);
             PreparedStatement statement = connection.prepareStatement(SELECT_NOTICE_SQL)) {
            statement.setLong(1, noticeId);
            try (ResultSet resultSet = statement.executeQuery()) {
                return extractUppercaseTitle(resultSet);
            }
        }
    }

    /** 비결정적 파이널라이제이션(JLS 12.6) 및 Oracle JDBC finalizer 부재 증명용 누수 헬퍼. */
    public WeakReference<PreparedStatement> leakStatementOnAbruptCompletionForGcCheck(
            long noticeId, FaultProfile faultProfile) throws SQLException {
        Connection connection = null;
        PreparedStatement statement = null;
        WeakReference<PreparedStatement> weakRef = null;
        try {
            connection = connectionPool.getConnection(faultProfile);
            statement = connection.prepareStatement(SELECT_NOTICE_SQL);
            weakRef = new WeakReference<PreparedStatement>(statement);
            statement.setLong(1, noticeId);
            ResultSet resultSet = statement.executeQuery();
            resultSet.close();
            statement.close();
            connection.close();
            return weakRef;
        } catch (SQLException sqlException) {
            if (connection != null) {
                connection.close();
            }
            return weakRef;
        }
    }

    private String extractUppercaseTitle(ResultSet resultSet) throws SQLException {
        if (resultSet.next()) {
            String rawTitle = resultSet.getString("NOTICE_TITLE");
            return rawTitle.toUpperCase();
        }
        return "EMPTY";
    }

    private void closeQuietly(ResultSet resultSet, List<String> closeErrorLogs) {
        if (resultSet == null) {
            return;
        }
        try {
            resultSet.close();
        } catch (SQLException closeError) {
            if (closeErrorLogs != null) {
                closeErrorLogs.add("RS_CLOSE_ERROR:" + closeError.getMessage());
            }
        }
    }

    private void closeQuietly(PreparedStatement statement, List<String> closeErrorLogs) {
        if (statement == null) {
            return;
        }
        try {
            statement.close();
        } catch (SQLException closeError) {
            if (closeErrorLogs != null) {
                closeErrorLogs.add("STMT_CLOSE_ERROR:" + closeError.getMessage());
            }
        }
    }

    private void closeQuietly(Connection connection, List<String> closeErrorLogs) {
        if (connection == null) {
            return;
        }
        try {
            connection.close();
        } catch (SQLException closeError) {
            if (closeErrorLogs != null) {
                closeErrorLogs.add("CONN_CLOSE_ERROR:" + closeError.getMessage());
            }
        }
    }
}
