// ---
// title: RuntimeProfile
// description: 동일 장애 코드를 2009년 WAS 풀 런타임과 2026년 현대 HikariCP형 풀 런타임으로 교체 실행하기 위한 프로파일 열거형
// authors: [coralstay]
// license: AGPL-3.0-only
// status: draft
// created_date: '2026-12-23'
// updated_date: '2026-12-23'
// ---
// [왜] 저장소를 늘리지 않고 런타임(커넥션 풀 동작 방식)만 갈아 끼워 2009년 장애 중 무엇이 현대 풀에서
//   자동 회수되고, 무엇이 2026년 현대 런타임에서도 여전히 터지는지 동일 코드로 대조해야 한다.
// [동작] LEGACY_2009_WAS_DBCP(풀 반납 시 미닫힘 Statement 미정리)와
//   MODERN_2026_HIKARI_POOL(풀 반납 시 ProxyConnection.closeStatements() 자동 정리 및 누수 경고)을 정의한다.
// [확인] Ora01000IncidentReproducer의 --runtime=2009|2026|compare 실행 및 C20~C27 테스트로 확인한다.
// [한계] 실제 HikariCP 바이트코드나 DBCP 바이너리를 링크하지 않고 커넥션 반납 시 Statement 회수 정책을 모델링한다.
package lab.oracle2009;

public enum RuntimeProfile {
    LEGACY_2009_WAS_DBCP("2009-WAS-DBCP (conn.close 시 미닫힘 Statement 미정리)"),
    MODERN_2026_HIKARI_POOL("2026-HikariCP (conn.close 시 추적 Statement 자동 정리 + leakDetection)");

    private final String description;

    RuntimeProfile(String description) {
        this.description = description;
    }

    public String getDescription() {
        return description;
    }

    public boolean autoClosesTrackedStatementsOnPoolReturn() {
        return this == MODERN_2026_HIKARI_POOL;
    }
}
