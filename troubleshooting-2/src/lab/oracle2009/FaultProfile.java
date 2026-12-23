// ---
// title: FaultProfile
// description: 2009년 Oracle JDBC 실행 및 자원 해제 경로에 결정론적 예외 조건을 주입하는 불변 설정 객체
// authors: [coralstay]
// license: AGPL-3.0-only
// status: draft
// created_date: '2026-12-23'
// updated_date: '2026-12-23'
// ---
// [왜] Java의 비정상 완료(Abrupt Completion)와 예외 마스킹(Exception Masking)으로 인한 ORA-01000 장애는
//   executeQuery 예외, 결과 매핑 RuntimeException, rs.close()/stmt.close() 2차 예외를 조합해야 재현할 수 있다.
// [동작] 각 JDBC 호출 지점의 예외 주입 여부를 boolean 플래그로 보관한다.
// [확인] Ora01000IncidentReproducer의 18건 장애 재현 및 대조 검증 테스트로 확인한다.
// [한계] 실제 TCP 소켓 타임아웃 지연이나 Oracle RAC 페일오버는 모사하지 않고 동기 예외만 주입한다.
package lab.oracle2009;

public final class FaultProfile {
    private final boolean failOnExecuteQuery;
    private final boolean failWithRuntimeDuringRowMapping;
    private final boolean failOnResultSetClose;
    private final boolean failOnStatementClose;
    private final boolean failOnConnectionClose;

    public FaultProfile(
            boolean failOnExecuteQuery,
            boolean failWithRuntimeDuringRowMapping,
            boolean failOnResultSetClose,
            boolean failOnStatementClose,
            boolean failOnConnectionClose) {
        this.failOnExecuteQuery = failOnExecuteQuery;
        this.failWithRuntimeDuringRowMapping = failWithRuntimeDuringRowMapping;
        this.failOnResultSetClose = failOnResultSetClose;
        this.failOnStatementClose = failOnStatementClose;
        this.failOnConnectionClose = failOnConnectionClose;
    }

    public static FaultProfile healthy() {
        return new FaultProfile(false, false, false, false, false);
    }

    public static FaultProfile queryTimeoutFailure() {
        return new FaultProfile(true, false, false, false, false);
    }

    public static FaultProfile runtimeFailureDuringRowMapping() {
        return new FaultProfile(false, true, false, false, false);
    }

    public static FaultProfile queryAndStatementCloseFailure() {
        return new FaultProfile(true, false, false, true, false);
    }

    public static FaultProfile resultSetCloseFailureOnly() {
        return new FaultProfile(false, false, true, false, false);
    }

    public boolean shouldFailOnExecuteQuery() {
        return failOnExecuteQuery;
    }

    public boolean shouldFailWithRuntimeDuringRowMapping() {
        return failWithRuntimeDuringRowMapping;
    }

    public boolean shouldFailOnResultSetClose() {
        return failOnResultSetClose;
    }

    public boolean shouldFailOnStatementClose() {
        return failOnStatementClose;
    }

    public boolean shouldFailOnConnectionClose() {
        return failOnConnectionClose;
    }
}
