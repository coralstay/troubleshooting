// ---
// title: WasJndiConnectionPool2009
// description: 런타임 프로파일(2009 WAS/DBCP 대 2026 HikariCP형)을 교체해 커넥션 반납 시 Statement 회수 차이를 재현하는 풀
// authors: [coralstay]
// license: AGPL-3.0-only
// status: draft
// created_date: '2026-12-23'
// updated_date: '2026-12-23'
// ---
// [왜] 2009년 WAS 풀은 conn.close() 시 미닫힘 Statement를 닫지 않아 커서가 누적되지만,
//   2026년 현대 HikariCP형 풀은 ProxyConnection이 열린 Statement를 추적해 conn.close() 시 자동 회수한다.
//   단, conn.close() 자체가 호출되지 않거나 긴 트랜잭션으로 커넥션을 점유 중이면 현대 풀도 커서·풀 고갈을 막지 못한다.
// [동작] RuntimeProfile에 따라 conn.close() 반납 시 trackedStatements 자동 정리 여부와 누수 감지 통계를 계측한다.
// [확인] Ora01000IncidentReproducer의 C01~C27 전체 테스트 및 2009 대 2026 런타임 비교표로 확인한다.
// [한계] 단일 스레드 동기 재현에 집중하며 멀티스레드 풀 대기 타임아웃 경합은 모사하지 않는다.
package lab.oracle2009;

import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.List;

public final class WasJndiConnectionPool2009 {
    public static final int WAS_POOL_EXHAUSTED_ERROR_CODE = 2000;

    private final OracleOpenCursorsDatabase oracleDatabase;
    private final int maxActiveConnections;
    private final RuntimeProfile runtimeProfile;
    private int leasedConnections;
    private int totalLeases;
    private int autoClosedStatementsByModernPool;
    private int leakDetectionWarnings;

    public WasJndiConnectionPool2009(OracleOpenCursorsDatabase oracleDatabase, int maxActiveConnections) {
        this(oracleDatabase, maxActiveConnections, RuntimeProfile.LEGACY_2009_WAS_DBCP);
    }

    public WasJndiConnectionPool2009(
            OracleOpenCursorsDatabase oracleDatabase,
            int maxActiveConnections,
            RuntimeProfile runtimeProfile) {
        this.oracleDatabase = oracleDatabase;
        this.maxActiveConnections = maxActiveConnections;
        this.runtimeProfile = runtimeProfile;
        this.leasedConnections = 0;
        this.totalLeases = 0;
        this.autoClosedStatementsByModernPool = 0;
        this.leakDetectionWarnings = 0;
    }

    public Connection getConnection(final FaultProfile faultProfile) throws SQLException {
        if (leasedConnections >= maxActiveConnections) {
            if (runtimeProfile == RuntimeProfile.MODERN_2026_HIKARI_POOL) {
                leakDetectionWarnings++;
                oracleDatabase.recordEvent("HIKARI_LEAK_DETECTION_WARNING: pool exhausted with active leases="
                        + leasedConnections);
            }
            String message = "WAS-POOL-EXHAUSTED: no idle pooled Oracle connections (runtime="
                    + runtimeProfile.name() + ", leased="
                    + leasedConnections + ", maxActive=" + maxActiveConnections + ")";
            oracleDatabase.recordEvent("REJECT_POOL_LEASE:" + message);
            throw new SQLException(message, "08001", WAS_POOL_EXHAUSTED_ERROR_CODE);
        }
        leasedConnections++;
        totalLeases++;
        final int leaseId = totalLeases;
        final List<PreparedStatement> trackedStatements = new ArrayList<PreparedStatement>();
        oracleDatabase.recordEvent("LEASE_CONN#" + leaseId + "(" + runtimeProfile.name() + ")");

        InvocationHandler connectionHandler = new InvocationHandler() {
            private boolean returnedToPool = false;

            @Override
            public Object invoke(Object proxy, Method method, Object[] args) throws Throwable {
                String methodName = method.getName();
                if ("prepareStatement".equals(methodName)) {
                    String sql = args != null && args.length > 0 ? String.valueOf(args[0]) : "";
                    PreparedStatement stmt = createStatementProxy(sql, faultProfile);
                    trackedStatements.add(stmt);
                    return stmt;
                }
                if ("close".equals(methodName)) {
                    if (!returnedToPool) {
                        if (faultProfile.shouldFailOnConnectionClose()) {
                            oracleDatabase.recordEvent("FAIL_CLOSE_CONN#" + leaseId);
                            throw new SQLException("Secondary failure in conn.close()", "08006", 5003);
                        }
                        if (runtimeProfile.autoClosesTrackedStatementsOnPoolReturn()) {
                            // 현대 HikariCP ProxyConnection.closeStatements() 동작 재현:
                            // 풀 반납 시점에 미닫힘 Statement를 자동 회수한다.
                            for (PreparedStatement tracked : trackedStatements) {
                                if (!tracked.isClosed()) {
                                    try {
                                        tracked.close();
                                        autoClosedStatementsByModernPool++;
                                        oracleDatabase.recordEvent("MODERN_POOL_AUTO_CLOSE_STMT_ON_RETURN#" + leaseId);
                                    } catch (SQLException ignoredOnPoolCleanup) {
                                        // 풀 정리 중 2차 오류는 로깅 후 나머지 정리 계속
                                    }
                                }
                            }
                        }
                        returnedToPool = true;
                        leasedConnections--;
                        oracleDatabase.recordEvent("RETURN_CONN_TO_POOL#" + leaseId);
                    }
                    return null;
                }
                if ("isClosed".equals(methodName)) {
                    return Boolean.valueOf(returnedToPool);
                }
                if ("toString".equals(methodName)) {
                    return "PooledOracleConnection#" + leaseId + "[" + runtimeProfile.name() + "]";
                }
                throw new UnsupportedOperationException("Unsupported Connection method: " + methodName);
            }
        };

        return (Connection) Proxy.newProxyInstance(
                Connection.class.getClassLoader(),
                new Class<?>[] { Connection.class },
                connectionHandler);
    }

    private PreparedStatement createStatementProxy(
            final String sql,
            final FaultProfile faultProfile) throws SQLException {
        final int cursorId = oracleDatabase.openStatementCursor(sql);

        InvocationHandler statementHandler = new InvocationHandler() {
            private boolean closed = false;
            private ResultSet currentResultSet = null;

            @Override
            public Object invoke(Object proxy, Method method, Object[] args) throws Throwable {
                String methodName = method.getName();
                if ("setLong".equals(methodName) || "setInt".equals(methodName) || "setString".equals(methodName)) {
                    return null;
                }
                if ("executeQuery".equals(methodName)) {
                    if (faultProfile.shouldFailOnExecuteQuery()) {
                        oracleDatabase.recordEvent("FAIL_EXEC_QUERY#" + cursorId);
                        throw new SQLException(
                                "ORA-01013: user requested cancel of current operation (DDoS query timeout)",
                                "72000",
                                OracleOpenCursorsDatabase.ORA_01013_USER_REQUESTED_CANCEL);
                    }
                    currentResultSet = createResultSetProxy(cursorId, faultProfile);
                    return currentResultSet;
                }
                if ("close".equals(methodName)) {
                    if (!closed) {
                        if (faultProfile.shouldFailOnStatementClose()) {
                            oracleDatabase.recordStatementCloseFailure(cursorId);
                            throw new SQLException(
                                    "Secondary failure in stmt.close(): broken Oracle TNS channel",
                                    "08006",
                                    5002);
                        }
                        // JDK 5 java.sql.Statement.close() 규격: Statement가 닫히면 현재 ResultSet도 함께 닫힌다.
                        if (currentResultSet != null && !currentResultSet.isClosed()) {
                            try {
                                currentResultSet.close();
                            } catch (SQLException ignored) {
                                // Statement 강제 해제 경로에서는 ResultSet 해제 오류와 무관하게 서버 커서를 닫는다.
                            }
                        }
                        closed = true;
                        oracleDatabase.closeStatementCursor(cursorId);
                    }
                    return null;
                }
                if ("isClosed".equals(methodName)) {
                    return Boolean.valueOf(closed);
                }
                if ("toString".equals(methodName)) {
                    return "OraclePreparedStatement#" + cursorId;
                }
                throw new UnsupportedOperationException("Unsupported PreparedStatement method: " + methodName);
            }
        };

        return (PreparedStatement) Proxy.newProxyInstance(
                PreparedStatement.class.getClassLoader(),
                new Class<?>[] { PreparedStatement.class },
                statementHandler);
    }

    private ResultSet createResultSetProxy(
            final int cursorId,
            final FaultProfile faultProfile) {
        oracleDatabase.openResultSet(cursorId);

        InvocationHandler resultSetHandler = new InvocationHandler() {
            private boolean returnedFirstRow = false;
            private boolean closed = false;

            @Override
            public Object invoke(Object proxy, Method method, Object[] args) throws Throwable {
                String methodName = method.getName();
                if ("next".equals(methodName)) {
                    if (!returnedFirstRow) {
                        returnedFirstRow = true;
                        return Boolean.TRUE;
                    }
                    return Boolean.FALSE;
                }
                if ("getString".equals(methodName)) {
                    if (faultProfile.shouldFailWithRuntimeDuringRowMapping()) {
                        oracleDatabase.recordEvent("FAIL_ROW_MAPPING_NPE#" + cursorId);
                        return null;
                    }
                    return "EXTERNAL_PORTAL_NOTICE_20090707";
                }
                if ("close".equals(methodName)) {
                    if (!closed) {
                        if (faultProfile.shouldFailOnResultSetClose()) {
                            oracleDatabase.recordResultSetCloseFailure(cursorId);
                            throw new SQLException(
                                    "Secondary failure in rs.close(): stream already aborted",
                                    "08006",
                                    5001);
                        }
                        closed = true;
                        oracleDatabase.closeResultSetOnly(cursorId);
                    }
                    return null;
                }
                if ("isClosed".equals(methodName)) {
                    return Boolean.valueOf(closed);
                }
                if ("toString".equals(methodName)) {
                    return "OracleResultSet#" + cursorId;
                }
                throw new UnsupportedOperationException("Unsupported ResultSet method: " + methodName);
            }
        };

        return (ResultSet) Proxy.newProxyInstance(
                ResultSet.class.getClassLoader(),
                new Class<?>[] { ResultSet.class },
                resultSetHandler);
    }

    public RuntimeProfile getRuntimeProfile() {
        return runtimeProfile;
    }

    public int getLeasedConnections() {
        return leasedConnections;
    }

    public int getMaxActiveConnections() {
        return maxActiveConnections;
    }

    public int getAutoClosedStatementsByModernPool() {
        return autoClosedStatementsByModernPool;
    }

    public int getLeakDetectionWarnings() {
        return leakDetectionWarnings;
    }
}
