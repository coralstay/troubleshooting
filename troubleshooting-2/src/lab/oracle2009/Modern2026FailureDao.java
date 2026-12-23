// ---
// title: Modern2026FailureDao
// description: 2026년 현대 Java 17~25·Spring·HikariCP 런타임에서도 여전히 커서·풀 고갈과 예외 마스킹을 일으키는 4대 장애 코드(M1~M4)
// authors: [coralstay]
// license: AGPL-3.0-only
// status: draft
// created_date: '2026-12-23'
// updated_date: '2026-12-23'
// ---
// [왜] 런타임을 2026년 현대 HikariCP형 풀과 Java 25로 교체하면 F1/F2/F6는 풀 반납 시 자동 회수되지만,
//   Stream 미종료(M1), 긴 트랜잭션 내부 루프(M2), try-with-resources 바깥 raw JDBC(M3), 수동 finally 마스킹(M4)은
//   현대 환경에서도 그대로 장애가 재현됨을 코드로 증명해야 한다.
// [동작] M1~M4 장애 코드와 try-with-resources 기반 안전 Stream 수정안 R4를 구현한다.
// [확인] Ora01000IncidentReproducer의 C23~C27 테스트 및 2009 대 2026 런타임 비교표에서 검증한다.
// [한계] Spring Data / JdbcTemplate.queryForStream()의 실제 내부 Spliterator 대신 표준 Stream.onClose()로 동일 자원 바인딩을 재현한다.
package lab.oracle2009;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.Optional;
import java.util.stream.Stream;

public final class Modern2026FailureDao {
    private static final String STREAM_QUERY_SQL =
            "SELECT NOTICE_TITLE FROM TB_EXT_NOTICE WHERE NOTICE_ID = ?";

    private final WasJndiConnectionPool2009 connectionPool;

    public Modern2026FailureDao(WasJndiConnectionPool2009 connectionPool) {
        this.connectionPool = connectionPool;
    }

    /**
     * Spring JdbcTemplate.queryForStream() / Spring Data Stream<T>과 동일한 자원 바인딩 구조:
     * 반환된 Stream.close()가 호출되어야만 onClose 콜백이 rs -> stmt -> conn을 닫는다.
     */
    public Stream<String> openNoticeTitleStream(long noticeId, FaultProfile faultProfile)
            throws SQLException {
        final Connection connection = connectionPool.getConnection(faultProfile);
        final PreparedStatement statement = connection.prepareStatement(STREAM_QUERY_SQL);
        statement.setLong(1, noticeId);
        final ResultSet resultSet = statement.executeQuery();
        String rowTitle = resultSet.next() ? resultSet.getString("NOTICE_TITLE") : "EMPTY";
        return Stream.of(rowTitle).onClose(new Runnable() {
            @Override
            public void run() {
                closeQuietly(resultSet);
                closeQuietly(statement);
                closeQuietly(connection);
            }
        });
    }

    /**
     * [현대 장애 M1] Stream<T>을 try-with-resources 없이 소비 (Spring queryForStream / Stream<T> 대표 실수).
     * 원인: Stream.findFirst()만 호출하고 Stream.close()를 호출하지 않으면 onClose가 실행되지 않아
     *       conn.close() 자체가 안 불리므로 2026년 HikariCP 풀에서도 커넥션 풀과 Oracle 커서가 동시에 고갈됨.
     */
    public Optional<String> failureM1UnclosedStreamQuery(long noticeId, FaultProfile faultProfile)
            throws SQLException {
        Stream<String> unclosedStream = openNoticeTitleStream(noticeId, faultProfile);
        return unclosedStream.findFirst();
    }

    /**
     * [현대 장애 M2] 긴 @Transactional 내부에서 하나의 커넥션을 점유한 채 루프로 커서 누적.
     * 원인: HikariCP의 ProxyConnection.closeStatements()는 conn.close()(트랜잭션 종료) 시점에만 동작하므로,
     *       트랜잭션 진행 중 루프 안에서 stmt.close() 없이 반복하면 2026년 현대 풀에서도 ORA-01000 즉시 발생.
     */
    public int failureM2LongTransactionLoopCursorAccumulation(
            long[] noticeIds, FaultProfile faultProfile) throws SQLException {
        try (Connection txConnection = connectionPool.getConnection(faultProfile)) {
            int matchedCount = 0;
            for (int index = 0; index < noticeIds.length; index++) {
                // 트랜잭션 커넥션은 살아 있으므로 HikariCP가 아직 closeStatements()를 호출할 수 없음
                PreparedStatement statement = txConnection.prepareStatement(STREAM_QUERY_SQL);
                statement.setLong(1, noticeIds[index]);
                ResultSet resultSet = statement.executeQuery();
                if (resultSet.next()) {
                    matchedCount++;
                }
            }
            return matchedCount;
        }
    }

    /**
     * [현대 장애 M3] try-with-resources 괄호 바깥에서 연 raw JDBC 자원 + RuntimeException 전파.
     * 원인: try (...)를 빠뜨리면 Java 25에서도 소멸자가 없으므로 Exception Propagation 시 conn.close()가
     *       호출되지 않아 2026년 HikariCP에서도 커넥션 풀과 커서가 그대로 누수되고 leakDetection 경고가 발생함.
     */
    public String failureM3RawJdbcOutsideTryWithResources(long noticeId, FaultProfile faultProfile)
            throws SQLException {
        Connection connection = connectionPool.getConnection(faultProfile);
        PreparedStatement statement = connection.prepareStatement(STREAM_QUERY_SQL);
        statement.setLong(1, noticeId);
        ResultSet resultSet = statement.executeQuery();
        String rawTitle = resultSet.next() ? resultSet.getString("NOTICE_TITLE") : "EMPTY";
        // NullPointerException 발생 시 아래 3줄 전부 스킵 -> conn.close() 미호출
        String upper = rawTitle.toUpperCase();
        resultSet.close();
        statement.close();
        connection.close();
        return upper;
    }

    /**
     * [현대 장애 M4] Java 25 수동 finally 내부 보호 없는 close()로 인한 JLS 14.20.2 예외 마스킹 및 풀 고갈.
     * 원인: try-with-resources 대신 수동 finally를 쓰면 rs.close() 2차 예외가 원본 NullPointerException을
     *       폐기하고 뒤쪽 conn.close()까지 건너뛰어 2026년 HikariCP에서도 풀 고갈 + 원인 은폐가 동일 발생.
     */
    public String failureM4ManualFinallyExceptionMasking(long noticeId, FaultProfile faultProfile)
            throws SQLException {
        Connection connection = null;
        PreparedStatement statement = null;
        ResultSet resultSet = null;
        try {
            connection = connectionPool.getConnection(faultProfile);
            statement = connection.prepareStatement(STREAM_QUERY_SQL);
            statement.setLong(1, noticeId);
            resultSet = statement.executeQuery();
            String rawTitle = resultSet.next() ? resultSet.getString("NOTICE_TITLE") : "EMPTY";
            return rawTitle.toUpperCase();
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

    /** [현대 정석 수정 R4] Stream<T>을 try-with-resources로 감싸 결정론적 onClose 실행 보장. */
    public Optional<String> referenceR4SafeTryWithResourcesStream(
            long noticeId, FaultProfile faultProfile) throws SQLException {
        try (Stream<String> managedStream = openNoticeTitleStream(noticeId, faultProfile)) {
            return managedStream.findFirst();
        }
    }

    private void closeQuietly(AutoCloseable resource) {
        if (resource == null) {
            return;
        }
        try {
            resource.close();
        } catch (Exception ignored) {
            // Stream.onClose cleanup path
        }
    }
}
