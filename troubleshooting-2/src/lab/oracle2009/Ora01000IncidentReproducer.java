// ---
// title: Ora01000IncidentReproducer
// description: 2009년 7·7 DDoS Oracle 10g ORA-01000 장애 코드 7종 재현, V$OPEN_CURSOR 덤프, 원인 증명 실행기
// authors: [coralstay]
// license: AGPL-3.0-only
// status: draft
// created_date: '2026-12-23'
// updated_date: '2026-12-23'
// ---
// [왜] 장애 나는 코드(F1~F7)가 실제 실행 시 어떤 경로로 ORA-01000·풀 고갈·예외 마스킹을 일으키는지
//   V$OPEN_CURSOR 스냅샷과 평상시 대 7·7 DDoS 대조표로 직접 증명해야 한다.
// [동작] 19건의 결정론적 장애 재현·수정 대조 테스트를 실행하고,
//   대표 장애 발생 시점의 V$OPEN_CURSOR 덤프와 원인 진단 대조표를 표준 출력으로 출력한다.
// [확인] python3 scripts/run_lab.py 실행 시 VERIFICATION_SUMMARY: passed=19 failed=0 및 종료 코드 0으로 확인한다.
// [한계] 실제 Oracle 서버 네트워크 통신 없이 단일 JVM 내 계측 드라이버로 동기 재현한다.
package lab.oracle2009;

import java.io.File;
import java.lang.ref.WeakReference;
import java.sql.PreparedStatement;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.List;

public final class Ora01000IncidentReproducer {
    private int passedChecks = 0;
    private int failedChecks = 0;

    public static void main(String[] args) {
        String runtimeMode = parseRuntimeMode(args);
        Ora01000IncidentReproducer reproducer = new Ora01000IncidentReproducer();

        System.out.println("ACTIVE_RUNTIME_MODE=" + runtimeMode);
        if ("2009".equals(runtimeMode)) {
            reproducer.runFailureReproductionChecks();
            reproducer.printSingleRuntimeMatrix(RuntimeProfile.LEGACY_2009_WAS_DBCP);
            reproducer.printIncidentReproductionReport();
        } else if ("2026".equals(runtimeMode)) {
            reproducer.runModernRuntimeSwapChecks();
            reproducer.printSingleRuntimeMatrix(RuntimeProfile.MODERN_2026_HIKARI_POOL);
        } else {
            reproducer.runFailureReproductionChecks();
            reproducer.runModernRuntimeSwapChecks();
            reproducer.printRuntimeSwapComparisonTable();
            reproducer.printIncidentReproductionReport();
        }

        System.out.println();
        System.out.println("VERIFICATION_SUMMARY: passed=" + reproducer.passedChecks
                + " failed=" + reproducer.failedChecks);
        if (reproducer.failedChecks > 0) {
            System.exit(1);
        }
    }

    private static String parseRuntimeMode(String[] args) {
        if (args == null) {
            return "compare";
        }
        for (int index = 0; index < args.length; index++) {
            String arg = args[index];
            if (arg.startsWith("--runtime=")) {
                String value = arg.substring("--runtime=".length()).trim();
                if ("2009".equals(value) || "2026".equals(value) || "compare".equals(value)) {
                    return value;
                }
                throw new IllegalArgumentException("Unsupported --runtime value: " + value);
            }
        }
        return "compare";
    }

    private void runFailureReproductionChecks() {
        System.out.println("=== [1] Oracle 10g ORA-01000 장애 코드(F1~F7) 재현 및 원인 증명 (19건) ===");

        runCheck("C01_F1_TryEndOnly_AbruptCompletionSkipsStmtClose", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                SQLException caught = expectSqlFailure(dao, 1, FaultProfile.queryTimeoutFailure(), null);
                assertTrue(caught.getErrorCode() == OracleOpenCursorsDatabase.ORA_01013_USER_REQUESTED_CANCEL,
                        "expected ORA-01013");
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 1,
                        "JLS 14.1 Abrupt Completion skipped stmt.close() -> 1 cursor stuck in V$OPEN_CURSOR");
                assertTrue(pool.getLeasedConnections() == 0,
                        "pooled connection returned while Oracle server cursor stayed open");
            }
        });

        runCheck("C02_F2_CatchOnly_NormalCompletionLeaksCursorEveryRequest", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                try {
                    String title = dao.failureF2CloseInsideCatchOnly(1L, FaultProfile.healthy());
                    assertTrue("EXTERNAL_PORTAL_NOTICE_20090707".equals(title), "expected healthy title");
                } catch (SQLException unexpected) {
                    throw new AssertionError("unexpected SQLException: " + unexpected);
                }
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 1,
                        "healthy request skipped catch -> cursor leaked");
                assertTrue(oracleDb.getActiveResultSetCount() == 1, "ResultSet also leaked");
            }
        });

        runCheck("C03_F2_CatchOnly_ExceptionMaskingWhenStmtCloseFails", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                SQLException caught = expectSqlFailure(
                        dao, 2, FaultProfile.queryAndStatementCloseFailure(), null);
                assertTrue(caught.getErrorCode() == 5002,
                        "ORA-01013 masked by secondary stmt.close() SQLException 5002");
                assertTrue(caught.getSuppressed().length == 0, "no suppressed exception preserved");
                assertTrue(pool.getLeasedConnections() == 1,
                        "conn.close() skipped after stmt.close() threw -> connection leaked");
            }
        });

        runCheck("C04_F3_TryAndCatchSql_RuntimeExceptionBypassesCatchAndLeaksBoth", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                boolean caughtNpe = false;
                try {
                    dao.failureF3CloseInTryAndCatchSqlOnly(1L, FaultProfile.runtimeFailureDuringRowMapping());
                } catch (NullPointerException expected) {
                    caughtNpe = true;
                } catch (SQLException unexpected) {
                    throw new AssertionError("unexpected SQLException: " + unexpected);
                }
                assertTrue(caughtNpe, "expected NullPointerException during row mapping");
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 1,
                        "JVMS 2.10 Exception Propagation bypassed catch(SQLException) -> cursor leaked");
                assertTrue(pool.getLeasedConnections() == 1, "pooled connection also leaked");
            }
        });

        runCheck("C05_F4_FlatFinally_RsCloseExceptionSkipsStmtAndConnClose", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                SQLException caught = expectSqlFailure(
                        dao, 4, FaultProfile.resultSetCloseFailureOnly(), null);
                assertTrue(caught.getErrorCode() == 5001, "expected rs.close() error 5001");
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 1,
                        "stmt.close() after rs.close() skipped -> cursor leaked");
                assertTrue(pool.getLeasedConnections() == 1,
                        "conn.close() after rs.close() skipped -> connection leaked");
            }
        });

        runCheck("C06_F4_FlatFinally_Jls14_20_2DiscardsPrimaryRuntimeException", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                FaultProfile combined = new FaultProfile(false, true, true, false, false);
                SQLException caught = expectSqlFailure(dao, 4, combined, null);
                assertTrue(caught.getErrorCode() == 5001,
                        "JLS 14.20.2: primary NullPointerException discarded by rs.close() SQLException 5001");
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 1, "stmt.close() skipped");
                assertTrue(pool.getLeasedConnections() == 1, "conn.close() skipped");
            }
        });

        runCheck("C07_F5_ReturnInFinally_SwallowsOracleSqlExceptionCompletely", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                try {
                    String bogus = dao.failureF5ReturnInsideFinally(1L, FaultProfile.queryTimeoutFailure());
                    assertTrue("SILENTLY_SWALLOWED_FAILURE".equals(bogus),
                            "JLS 14.20.2: return in finally discarded ORA-01013");
                } catch (SQLException unexpected) {
                    throw new AssertionError("expected exception to be swallowed by return in finally");
                }
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 0, "cursor closed while hiding error");
            }
        });

        runCheck("C08_F6_CloseResultSetOnly_OracleServerCursorStillLeaksToORA01000", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                int exhaustedAt = -1;
                for (int request = 1; request <= 10; request++) {
                    try {
                        dao.failureF6CloseResultSetOnlyWithoutStatementClose(request, FaultProfile.healthy());
                    } catch (SQLException sqlException) {
                        if (sqlException.getErrorCode()
                                == OracleOpenCursorsDatabase.ORA_01000_MAXIMUM_OPEN_CURSORS_EXCEEDED) {
                            exhaustedAt = request;
                            break;
                        }
                    }
                }
                // Oracle 10g JDBC basic.htm#i1006632: ResultSet만 닫으면 서버 커서가 해제되지 않아 6번째에 ORA-01000
                assertTrue(exhaustedAt == 6, "expected ORA-01000 at request #6, got #" + exhaustedAt);
                assertTrue(oracleDb.getActiveResultSetCount() == 0, "all ResultSets were closed");
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 5,
                        "all 5 Oracle server cursors remained open despite rs.close()");
            }
        });

        runCheck("C09_F7_NormalLoopOverwrite_HitsORA01000AtZeroErrorRate", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                long[] sixIds = new long[] { 1L, 2L, 3L, 4L, 5L, 6L };
                boolean hitOra01000 = false;
                try {
                    dao.failureF7NormalLoopStatementOverwrite(sixIds, FaultProfile.healthy());
                } catch (SQLException sqlException) {
                    hitOra01000 = (sqlException.getErrorCode()
                            == OracleOpenCursorsDatabase.ORA_01000_MAXIMUM_OPEN_CURSORS_EXCEEDED);
                }
                assertTrue(hitOra01000, "expected ORA-01000 inside single healthy loop request");
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 4,
                        "finally closed only iteration #5; cursors #1..#4 permanently leaked");
            }
        });

        runCheck("C10_R1_Java5IsolatedFinally_PreservesPrimaryExceptionAndClosesAll", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                List<String> closeLogs = new ArrayList<String>();
                FaultProfile fault = new FaultProfile(false, true, true, false, false);
                boolean caughtNpe = false;
                try {
                    dao.referenceR1Java5IsolatedFinally(1L, fault, closeLogs);
                } catch (NullPointerException expected) {
                    caughtNpe = true;
                } catch (SQLException unexpected) {
                    throw new AssertionError("unexpected SQLException: " + unexpected);
                }
                assertTrue(caughtNpe, "primary NullPointerException preserved");
                assertTrue(closeLogs.size() == 1, "rs.close() failure recorded in closeLogs");
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 0, "0 leaked Oracle cursors");
                assertTrue(pool.getLeasedConnections() == 0, "0 leaked pooled connections");
            }
        });

        runCheck("C11_R2_Java5SafeLoop_KeepsCursorPeakAtOne", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                long[] tenIds = new long[] { 1L, 2L, 3L, 4L, 5L, 6L, 7L, 8L, 9L, 10L };
                try {
                    int matched = dao.referenceR2Java5SafeLoop(tenIds, FaultProfile.healthy());
                    assertTrue(matched == 10, "expected 10 matched rows");
                } catch (SQLException unexpected) {
                    throw new AssertionError("unexpected SQLException: " + unexpected);
                }
                assertTrue(oracleDb.getPeakStatementCursors() == 1, "peak open cursors stayed at 1");
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 0, "0 leaked cursors");
            }
        });

        runCheck("C12_R3_Java7TryWithResources_PreservesPrimaryAndAttachesSuppressed", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                FaultProfile fault = new FaultProfile(false, true, true, true, false);
                NullPointerException caught = null;
                try {
                    dao.referenceR3Java7TryWithResources(1L, fault);
                } catch (NullPointerException expected) {
                    caught = expected;
                } catch (SQLException unexpected) {
                    throw new AssertionError("unexpected SQLException: " + unexpected);
                }
                assertTrue(caught != null, "primary NullPointerException preserved");
                assertTrue(caught.getSuppressed().length == 2,
                        "JLS 14.20.3: expected 2 suppressed close exceptions");
                assertTrue(pool.getLeasedConnections() == 0, "pooled connection still returned");
            }
        });

        runCheck("C13_Burst_F1_HitsORA01000On6thTimeoutRequest", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                int exhaustedAt = runFailureBurst(dao, 1, 20, FaultProfile.queryTimeoutFailure());
                assertTrue(exhaustedAt == 6, "expected ORA-01000 at request #6, got #" + exhaustedAt);
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 5, "all 5 OPEN_CURSORS slots leaked");
            }
        });

        runCheck("C14_Burst_F2_HitsORA01000On6thHealthyRequest", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                int exhaustedAt = runFailureBurst(dao, 2, 20, FaultProfile.healthy());
                assertTrue(exhaustedAt == 6, "expected ORA-01000 at healthy request #6, got #" + exhaustedAt);
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 5, "all 5 OPEN_CURSORS slots leaked");
            }
        });

        runCheck("C15_Burst_F4_FlatFinally_ExhaustsWasPoolOn4thRsCloseFailure", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                int exhaustedAt = runFailureBurst(dao, 4, 20, FaultProfile.resultSetCloseFailureOnly());
                assertTrue(exhaustedAt == 4, "expected WAS-POOL-EXHAUSTED at request #4, got #" + exhaustedAt);
                assertTrue(pool.getLeasedConnections() == 3, "all 3 pool slots leaked");
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 3, "3 Oracle cursors leaked");
            }
        });

        runCheck("C16_2009XmlBeanContainer_LoadsOracleJndiAndStrutsConfigWithoutSpring", new Runnable() {
            @Override
            public void run() {
                try {
                    XmlBeanContainer2009 container = XmlBeanContainer2009.loadFromXml(
                            new File("config/datasource.xml"),
                            new File("config/struts-config.xml"));
                    assertTrue("jdbc/OracleExternalPortalDS".equals(container.getJndiName()), "expected JNDI");
                    assertTrue(container.getMaxActiveConnections() == 3, "expected max-active=3");
                    assertTrue(container.getMaxOpenCursors() == 5, "expected OPEN_CURSORS=5");
                    NoticeActionForm form = container.createFormForAction("/notice/view.do", "707");
                    OracleOra01000FailureDao dao = container.lookupDaoForAction("/notice/view.do");
                    String title = dao.referenceR1Java5IsolatedFinally(
                            form.parseNoticeId(), FaultProfile.healthy(), new ArrayList<String>());
                    assertTrue("EXTERNAL_PORTAL_NOTICE_20090707".equals(title), "expected title via XML bean");
                } catch (Exception unexpected) {
                    throw new AssertionError("XML container failed: " + unexpected);
                }
            }
        });

        runCheck("C17_NoFinalizerAndNoDeterministicDestructor_GcCannotPreventORA01000", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase oracleDb = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(oracleDb, 3);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool);
                List<WeakReference<PreparedStatement>> refs = new ArrayList<WeakReference<PreparedStatement>>();
                try {
                    for (int request = 1; request <= 5; request++) {
                        refs.add(dao.leakStatementOnAbruptCompletionForGcCheck(
                                request, FaultProfile.queryTimeoutFailure()));
                    }
                } catch (SQLException unexpected) {
                    throw new AssertionError("unexpected SQLException: " + unexpected);
                }
                assertTrue(refs.size() == 5, "tracked 5 statement refs");
                assertTrue(oracleDb.getOpenedCursorsCurrent() == 5,
                        "Oracle JDBC has no finalizers and Java has no RAII destructor -> 5 cursors still open");
                SQLException crash = expectSqlFailure(dao, 1, FaultProfile.healthy(), null);
                assertTrue(crash.getErrorCode()
                        == OracleOpenCursorsDatabase.ORA_01000_MAXIMUM_OPEN_CURSORS_EXCEEDED,
                        "healthy request #6 died with ORA-01000");
            }
        });

        runCheck("C18_2009July7DdosMixedBurst_SurvivesNormal50ThenDiesAtDdosReq11", new Runnable() {
            @Override
            public void run() {
                try {
                    XmlBeanContainer2009 container = XmlBeanContainer2009.loadFromXml(
                            new File("config/datasource.xml"),
                            new File("config/struts-config.xml"));
                    OracleOra01000FailureDao dao = container.lookupDaoForAction("/notice/view.do");

                    // 1단계: 평상시 에러율 0% (50회 정상 요청 -> 전원 성공, 커서 누수 0)
                    for (int request = 1; request <= 50; request++) {
                        NoticeActionForm form = container.createFormForAction(
                                "/notice/view.do", String.valueOf(request));
                        dao.failureF1CloseAtEndOfTryOnly(form.parseNoticeId(), FaultProfile.healthy());
                    }
                    assertTrue(container.getOracleDatabase().getOpenedCursorsCurrent() == 0,
                            "0 cursor leaks during healthy phase");

                    // 2단계: 2009년 7·7 DDoS 구간 (짝수 타임아웃 ORA-01013, 홀수 정상 요청)
                    int ora01000Request = -1;
                    for (int request = 1; request <= 30; request++) {
                        FaultProfile profile = (request % 2 == 0)
                                ? FaultProfile.queryTimeoutFailure()
                                : FaultProfile.healthy();
                        try {
                            NoticeActionForm form = container.createFormForAction(
                                    "/notice/view.do", String.valueOf(request));
                            dao.failureF1CloseAtEndOfTryOnly(form.parseNoticeId(), profile);
                        } catch (SQLException sqlException) {
                            if (sqlException.getErrorCode()
                                    == OracleOpenCursorsDatabase.ORA_01000_MAXIMUM_OPEN_CURSORS_EXCEEDED) {
                                ora01000Request = request;
                                break;
                            }
                        }
                    }
                    assertTrue(ora01000Request == 11,
                            "healthy request #11 must crash with ORA-01000, got #" + ora01000Request);
                    assertTrue(container.getOracleDatabase().getOpenedCursorsCurrent() == 5,
                            "5 leaked cursors visible in V$OPEN_CURSOR");
                } catch (Exception unexpected) {
                    throw new AssertionError("7.7 DDoS mixed burst failed: " + unexpected);
                }
            }
        });

        runCheck("C19_R1AndR3_Survive100DdosRequestsWithZeroCursorLeaks", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase db1 = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool1 = new WasJndiConnectionPool2009(db1, 3);
                OracleOra01000FailureDao dao1 = new OracleOra01000FailureDao(pool1);
                List<String> closeLogs = new ArrayList<String>();
                int healthyOk1 = 0;
                for (int request = 1; request <= 100; request++) {
                    FaultProfile profile = (request % 2 == 0)
                            ? FaultProfile.queryTimeoutFailure()
                            : FaultProfile.healthy();
                    try {
                        dao1.referenceR1Java5IsolatedFinally(request, profile, closeLogs);
                        healthyOk1++;
                    } catch (SQLException sqlException) {
                        assertTrue(sqlException.getErrorCode() == 1013, "only injected ORA-01013 allowed");
                    }
                }
                assertTrue(healthyOk1 == 50, "all 50 healthy requests survived under DDoS");
                assertTrue(db1.getOpenedCursorsCurrent() == 0, "0 leaked Oracle cursors");
                assertTrue(pool1.getLeasedConnections() == 0, "0 leaked pooled connections");

                OracleOpenCursorsDatabase db2 = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool2 = new WasJndiConnectionPool2009(db2, 3);
                OracleOra01000FailureDao dao2 = new OracleOra01000FailureDao(pool2);
                int healthyOk2 = 0;
                for (int request = 1; request <= 100; request++) {
                    FaultProfile profile = (request % 2 == 0)
                            ? FaultProfile.queryTimeoutFailure()
                            : FaultProfile.healthy();
                    try {
                        dao2.referenceR3Java7TryWithResources(request, profile);
                        healthyOk2++;
                    } catch (SQLException sqlException) {
                        assertTrue(sqlException.getErrorCode() == 1013, "only injected ORA-01013 allowed");
                    }
                }
                assertTrue(healthyOk2 == 50, "all 50 healthy requests survived with Java 7 TWR");
                assertTrue(db2.getOpenedCursorsCurrent() == 0, "0 leaked Oracle cursors");
            }
        });
    }

    private void runModernRuntimeSwapChecks() {
        System.out.println();
        System.out.println("=== [1-B] 런타임 교체 검증 (2009 WAS/DBCP -> 2026 HikariCP + 현대 장애 M1~M4, 8건) ===");

        runCheck("C20_RuntimeSwap_F1_TryEndOnly_RescuedBy2026HikariCloseStatements", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase db2026 = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool2026 = new WasJndiConnectionPool2009(
                        db2026, 3, RuntimeProfile.MODERN_2026_HIKARI_POOL);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool2026);
                int exhaustedAt = runFailureBurst(dao, 1, 20, FaultProfile.queryTimeoutFailure());
                assertTrue(exhaustedAt == -1, "2026 HikariCP must auto-close leaked statements on conn.close()");
                assertTrue(db2026.getOpenedCursorsCurrent() == 0, "0 remaining cursors in 2026 runtime");
                assertTrue(pool2026.getAutoClosedStatementsByModernPool() == 20,
                        "expected 20 auto-closed statements, got " + pool2026.getAutoClosedStatementsByModernPool());
            }
        });

        runCheck("C21_RuntimeSwap_F2_CatchOnly_RescuedBy2026HikariOnHealthyTraffic", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase db2026 = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool2026 = new WasJndiConnectionPool2009(
                        db2026, 3, RuntimeProfile.MODERN_2026_HIKARI_POOL);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool2026);
                int exhaustedAt = runFailureBurst(dao, 2, 20, FaultProfile.healthy());
                assertTrue(exhaustedAt == -1, "2026 HikariCP closes unclosed stmt on healthy conn.close()");
                assertTrue(db2026.getOpenedCursorsCurrent() == 0, "0 remaining cursors");
                assertTrue(db2026.getActiveResultSetCount() == 0,
                        "JDBC Statement.close() also closes its active ResultSet");
                assertTrue(pool2026.getAutoClosedStatementsByModernPool() == 20, "20 auto-closed statements");
            }
        });

        runCheck("C22_RuntimeSwap_F6_CloseRsOnly_RescuedBy2026HikariCloseStatements", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase db2026 = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool2026 = new WasJndiConnectionPool2009(
                        db2026, 3, RuntimeProfile.MODERN_2026_HIKARI_POOL);
                OracleOra01000FailureDao dao = new OracleOra01000FailureDao(pool2026);
                for (int request = 1; request <= 20; request++) {
                    try {
                        dao.failureF6CloseResultSetOnlyWithoutStatementClose(request, FaultProfile.healthy());
                    } catch (SQLException unexpected) {
                        throw new AssertionError("2026 HikariCP should rescue F6: " + unexpected);
                    }
                }
                assertTrue(db2026.getOpenedCursorsCurrent() == 0, "0 remaining cursors");
                assertTrue(pool2026.getAutoClosedStatementsByModernPool() == 20, "20 auto-closed statements");
            }
        });

        runCheck("C23_Modern2026_M1_UnclosedStream_ExhaustsEven2026HikariPoolAtReq4", new Runnable() {
            @Override
            public void run() {
                for (RuntimeProfile profile : RuntimeProfile.values()) {
                    OracleOpenCursorsDatabase db = new OracleOpenCursorsDatabase(5);
                    WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(db, 3, profile);
                    Modern2026FailureDao modernDao = new Modern2026FailureDao(pool);
                    int exhaustedAt = -1;
                    for (int request = 1; request <= 10; request++) {
                        try {
                            modernDao.failureM1UnclosedStreamQuery(request, FaultProfile.healthy());
                        } catch (SQLException sqlException) {
                            if (sqlException.getErrorCode()
                                    == WasJndiConnectionPool2009.WAS_POOL_EXHAUSTED_ERROR_CODE) {
                                exhaustedAt = request;
                                break;
                            }
                        }
                    }
                    assertTrue(exhaustedAt == 4,
                            profile + ": M1 unclosed Stream must exhaust pool at req #4, got #" + exhaustedAt);
                    assertTrue(db.getOpenedCursorsCurrent() == 3, profile + ": 3 Oracle cursors leaked");
                    assertTrue(pool.getLeasedConnections() == 3, profile + ": all 3 connections still leased");
                    if (profile == RuntimeProfile.MODERN_2026_HIKARI_POOL) {
                        assertTrue(pool.getLeakDetectionWarnings() >= 1,
                                "HikariCP leakDetection warning must fire");
                    }
                }
            }
        });

        runCheck("C24_Modern2026_M2_LongTxLoop_HitsORA01000EvenOn2026HikariPool", new Runnable() {
            @Override
            public void run() {
                for (RuntimeProfile profile : RuntimeProfile.values()) {
                    OracleOpenCursorsDatabase db = new OracleOpenCursorsDatabase(5);
                    WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(db, 3, profile);
                    Modern2026FailureDao modernDao = new Modern2026FailureDao(pool);
                    long[] sixIds = new long[] { 1L, 2L, 3L, 4L, 5L, 6L };
                    boolean hitOra01000 = false;
                    try {
                        modernDao.failureM2LongTransactionLoopCursorAccumulation(sixIds, FaultProfile.healthy());
                    } catch (SQLException sqlException) {
                        hitOra01000 = (sqlException.getErrorCode()
                                == OracleOpenCursorsDatabase.ORA_01000_MAXIMUM_OPEN_CURSORS_EXCEEDED);
                    }
                    assertTrue(hitOra01000, profile + ": M2 must hit ORA-01000 inside open transaction");
                    if (profile == RuntimeProfile.MODERN_2026_HIKARI_POOL) {
                        // 트랜잭션 종료(try-with-resources conn.close()) 후에는 현대 풀이 사후 정리하지만,
                        // 이미 트랜잭션 자체는 ORA-01000으로 실패한 뒤다.
                        assertTrue(db.getOpenedCursorsCurrent() == 0,
                                "after tx aborted and conn closed, HikariCP cleaned up cursors post-mortem");
                        assertTrue(pool.getAutoClosedStatementsByModernPool() == 5,
                                "5 leaked statements cleaned only after ORA-01000 already aborted tx");
                    } else {
                        assertTrue(db.getOpenedCursorsCurrent() == 5,
                                "2009 pool leaves all 5 leaked cursors permanently open");
                    }
                }
            }
        });

        runCheck("C25_Modern2026_M3_RawJdbcOutsideTwr_LeaksAndExhausts2026HikariPool", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase db = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(
                        db, 3, RuntimeProfile.MODERN_2026_HIKARI_POOL);
                Modern2026FailureDao modernDao = new Modern2026FailureDao(pool);
                int exhaustedAt = -1;
                for (int request = 1; request <= 10; request++) {
                    try {
                        modernDao.failureM3RawJdbcOutsideTryWithResources(
                                request, FaultProfile.runtimeFailureDuringRowMapping());
                    } catch (NullPointerException expectedDuringMapping) {
                        // Exception Propagation skipped conn.close()
                    } catch (SQLException sqlException) {
                        if (sqlException.getErrorCode()
                                == WasJndiConnectionPool2009.WAS_POOL_EXHAUSTED_ERROR_CODE) {
                            exhaustedAt = request;
                            break;
                        }
                    }
                }
                assertTrue(exhaustedAt == 4, "M3 must exhaust 2026 HikariCP at req #4, got #" + exhaustedAt);
                assertTrue(db.getOpenedCursorsCurrent() == 3, "3 Oracle cursors leaked");
                assertTrue(pool.getLeakDetectionWarnings() >= 1, "leakDetection warning triggered");
            }
        });

        runCheck("C26_Modern2026_M4_ManualFinally_MasksNpeAndExhausts2026HikariPool", new Runnable() {
            @Override
            public void run() {
                OracleOpenCursorsDatabase db = new OracleOpenCursorsDatabase(5);
                WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(
                        db, 3, RuntimeProfile.MODERN_2026_HIKARI_POOL);
                Modern2026FailureDao modernDao = new Modern2026FailureDao(pool);
                FaultProfile combined = new FaultProfile(false, true, true, false, false);
                int exhaustedAt = -1;
                int maskedCount = 0;
                for (int request = 1; request <= 10; request++) {
                    try {
                        modernDao.failureM4ManualFinallyExceptionMasking(request, combined);
                    } catch (SQLException sqlException) {
                        if (sqlException.getErrorCode() == 5001) {
                            maskedCount++;
                        } else if (sqlException.getErrorCode()
                                == WasJndiConnectionPool2009.WAS_POOL_EXHAUSTED_ERROR_CODE) {
                            exhaustedAt = request;
                            break;
                        }
                    }
                }
                assertTrue(maskedCount == 3, "primary NPE masked by rs.close() 5001 on 3 requests");
                assertTrue(exhaustedAt == 4, "M4 must exhaust 2026 HikariCP at req #4, got #" + exhaustedAt);
                assertTrue(db.getOpenedCursorsCurrent() == 3, "3 Oracle cursors leaked");
            }
        });

        runCheck("C27_Modern2026_R4_TryWithResourcesStream_Survives50RequestsZeroLeaks", new Runnable() {
            @Override
            public void run() {
                for (RuntimeProfile profile : RuntimeProfile.values()) {
                    OracleOpenCursorsDatabase db = new OracleOpenCursorsDatabase(5);
                    WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(db, 3, profile);
                    Modern2026FailureDao modernDao = new Modern2026FailureDao(pool);
                    for (int request = 1; request <= 50; request++) {
                        try {
                            modernDao.referenceR4SafeTryWithResourcesStream(request, FaultProfile.healthy());
                        } catch (SQLException unexpected) {
                            throw new AssertionError("R4 must survive: " + unexpected);
                        }
                    }
                    assertTrue(db.getOpenedCursorsCurrent() == 0, profile + ": 0 leaked cursors");
                    assertTrue(pool.getLeasedConnections() == 0, profile + ": 0 leased connections");
                }
            }
        });
    }

    private String probePatternUnderRuntime(String code, RuntimeProfile profile) {
        OracleOpenCursorsDatabase db = new OracleOpenCursorsDatabase(5);
        WasJndiConnectionPool2009 pool = new WasJndiConnectionPool2009(db, 3, profile);
        OracleOra01000FailureDao legacyDao = new OracleOra01000FailureDao(pool);
        Modern2026FailureDao modernDao = new Modern2026FailureDao(pool);

        if ("F1".equals(code)) {
            int req = runFailureBurst(legacyDao, 1, 20, FaultProfile.queryTimeoutFailure());
            return req == -1
                    ? "SURVIVED(autoClose=" + pool.getAutoClosedStatementsByModernPool() + ")"
                    : "ORA-01000@req#" + req + "(leak=" + db.getOpenedCursorsCurrent() + ")";
        }
        if ("F2".equals(code)) {
            int req = runFailureBurst(legacyDao, 2, 20, FaultProfile.healthy());
            return req == -1
                    ? "SURVIVED(autoClose=" + pool.getAutoClosedStatementsByModernPool() + ")"
                    : "ORA-01000@req#" + req + "(leak=" + db.getOpenedCursorsCurrent() + ")";
        }
        if ("F6".equals(code)) {
            for (int request = 1; request <= 20; request++) {
                try {
                    legacyDao.failureF6CloseResultSetOnlyWithoutStatementClose(request, FaultProfile.healthy());
                } catch (SQLException ex) {
                    return "ORA-01000@req#" + request + "(leak=" + db.getOpenedCursorsCurrent() + ")";
                }
            }
            return "SURVIVED(autoClose=" + pool.getAutoClosedStatementsByModernPool() + ")";
        }
        if ("M1".equals(code)) {
            for (int request = 1; request <= 10; request++) {
                try {
                    modernDao.failureM1UnclosedStreamQuery(request, FaultProfile.healthy());
                } catch (SQLException ex) {
                    return "POOL-EXHAUSTED@req#" + request + "(cursors=" + db.getOpenedCursorsCurrent() + ")";
                }
            }
            return "SURVIVED";
        }
        if ("M2".equals(code)) {
            try {
                modernDao.failureM2LongTransactionLoopCursorAccumulation(
                        new long[] { 1L, 2L, 3L, 4L, 5L, 6L }, FaultProfile.healthy());
                return "SURVIVED";
            } catch (SQLException ex) {
                return "ORA-01000@tx#1(postLeak=" + db.getOpenedCursorsCurrent()
                        + ",autoClose=" + pool.getAutoClosedStatementsByModernPool() + ")";
            }
        }
        if ("M3".equals(code)) {
            for (int request = 1; request <= 10; request++) {
                try {
                    modernDao.failureM3RawJdbcOutsideTryWithResources(
                            request, FaultProfile.runtimeFailureDuringRowMapping());
                } catch (NullPointerException ignored) {
                    // propagated without closing conn
                } catch (SQLException ex) {
                    return "POOL-EXHAUSTED@req#" + request + "(cursors=" + db.getOpenedCursorsCurrent() + ")";
                }
            }
            return "SURVIVED";
        }
        if ("M4".equals(code)) {
            FaultProfile combined = new FaultProfile(false, true, true, false, false);
            for (int request = 1; request <= 10; request++) {
                try {
                    modernDao.failureM4ManualFinallyExceptionMasking(request, combined);
                } catch (SQLException ex) {
                    if (ex.getErrorCode() == WasJndiConnectionPool2009.WAS_POOL_EXHAUSTED_ERROR_CODE) {
                        return "MASKED+POOL-EXHAUSTED@req#" + request + "(cursors=" + db.getOpenedCursorsCurrent() + ")";
                    }
                }
            }
            return "SURVIVED";
        }
        if ("R4".equals(code)) {
            for (int request = 1; request <= 20; request++) {
                try {
                    modernDao.referenceR4SafeTryWithResourcesStream(request, FaultProfile.healthy());
                } catch (SQLException ex) {
                    return "FAIL:" + ex.getMessage();
                }
            }
            return "SURVIVED(20/20,leak=0)";
        }
        return "UNKNOWN";
    }

    private void printSingleRuntimeMatrix(RuntimeProfile profile) {
        System.out.println();
        System.out.println("=== 런타임 단독 실행 결과: " + profile.getDescription() + " ===");
        String[] codes = new String[] { "F1", "F2", "F6", "M1", "M2", "M3", "M4", "R4" };
        for (int index = 0; index < codes.length; index++) {
            String code = codes[index];
            System.out.println("  - " + code + " : " + probePatternUnderRuntime(code, profile));
        }
    }

    private void printRuntimeSwapComparisonTable() {
        System.out.println();
        System.out.println("=== [2-A] 동일 코드 런타임 교체 대조표 (2009 WAS/DBCP vs 2026 HikariCP, OPEN_CURSORS=5, POOL=3) ===");
        String[][] rows = new String[][] {
            { "F1", "try 끝 stmt.close() (SQL타임아웃)" },
            { "F2", "catch 내부 stmt.close() (정상요청)" },
            { "F6", "rs.close()만 호출 (정상요청)" },
            { "M1", "현대 Stream<T> 미종료 (queryForStream)" },
            { "M2", "현대 긴 @Transactional 루프 커서 누적" },
            { "M3", "현대 TWR 바깥 raw JDBC (NPE 전파)" },
            { "M4", "현대 수동 finally 예외 마스킹 (JLS 14.20.2)" },
            { "R4", "현대 정석 try (Stream<T>) 수정안" }
        };
        for (int index = 0; index < rows.length; index++) {
            String code = rows[index][0];
            String label = rows[index][1];
            String res2009 = probePatternUnderRuntime(code, RuntimeProfile.LEGACY_2009_WAS_DBCP);
            String res2026 = probePatternUnderRuntime(code, RuntimeProfile.MODERN_2026_HIKARI_POOL);
            System.out.println("  - " + code + " (" + label + ")");
            System.out.println("      2009-WAS-DBCP  : " + res2009);
            System.out.println("      2026-HikariCP  : " + res2026);
        }
    }

    private void printIncidentReproductionReport() {
        System.out.println();
        System.out.println("=== [2] 2009년 7·7 DDoS 장애 재현 — F1(try 끝 stmt.close) ORA-01000 발생 순간 V$OPEN_CURSOR 덤프 ===");
        try {
            XmlBeanContainer2009 container = XmlBeanContainer2009.loadFromXml(
                    new File("config/datasource.xml"),
                    new File("config/struts-config.xml"));
            OracleOra01000FailureDao dao = container.lookupDaoForAction("/notice/view.do");
            String crashMessage = "NONE";
            int crashReq = -1;
            for (int request = 1; request <= 30; request++) {
                FaultProfile profile = (request % 2 == 0)
                        ? FaultProfile.queryTimeoutFailure()
                        : FaultProfile.healthy();
                try {
                    NoticeActionForm form = container.createFormForAction(
                            "/notice/view.do", String.valueOf(request));
                    dao.failureF1CloseAtEndOfTryOnly(form.parseNoticeId(), profile);
                } catch (SQLException sqlException) {
                    if (sqlException.getErrorCode()
                            == OracleOpenCursorsDatabase.ORA_01000_MAXIMUM_OPEN_CURSORS_EXCEEDED) {
                        crashReq = request;
                        crashMessage = sqlException.getMessage();
                        break;
                    }
                }
            }
            System.out.println("  장애 발생 요청: #" + crashReq + " (정상 조회 요청이 누적 커서 누수로 실패)");
            System.out.println("  Oracle 오류   : " + crashMessage);
            System.out.println("  WAS 풀 상태   : leasedConnections=" + container.getConnectionPool().getLeasedConnections()
                    + "/" + container.getMaxActiveConnections()
                    + " (커넥션은 정상 반납되었으나 물리 세션 커서가 잔존)");
            System.out.println("  V$OPEN_CURSOR :");
            for (OracleOpenCursorsDatabase.OpenCursorEntry row : container.getOracleDatabase().queryVOpenCursor()) {
                System.out.println("    " + row.formatAsVOpenCursorRow());
            }
        } catch (Exception unexpected) {
            throw new RuntimeException(unexpected);
        }

        System.out.println();
        System.out.println("=== [3] 장애 코드별 원인 요약 (평상시 0% 예외 vs 7·7 DDoS 50% 예외) ===");
        System.out.println("  - F1 (try 끝 close)        : 평상시 50/50 생존(leak=0) -> DDoS 11번째 정상요청 ORA-01000 (JLS 14.1 Abrupt Completion)");
        System.out.println("  - F2 (catch 내부 close)    : 평상시 6번째 정상요청 ORA-01000 (Normal Completion 시 catch 미진입) + close 실패 시 예외 마스킹");
        System.out.println("  - F3 (try+catch SQL)       : RuntimeException 시 catch(SQLException) 우회 -> 4번째 요청 WAS 풀 고갈 (JVMS 2.10)");
        System.out.println("  - F4 (평면 finally)        : rs.close() 실패 시 stmt/conn 연쇄 스킵 -> 4번째 요청 WAS 풀 고갈 + 원본 예외 유실 (JLS 14.20.2)");
        System.out.println("  - F5 (finally 내 return)   : ORA-01013 예외 자체가 삼켜져 정상 응답처럼 오동작 (JLS 14.20.2)");
        System.out.println("  - F6 (rs.close만 호출)     : 평상시 6번째 요청 ORA-01000 (Oracle 10g JDBC: ResultSet만 닫아서는 커서 미해제)");
        System.out.println("  - F7 (루프 stmt 덮어쓰기)   : 평상시 1번째 요청 내부 루프 6회차에서 즉시 ORA-01000 (4개 커서 영구 누수)");
        System.out.println("  - R1 (2009 Java5 독립finally): 평상시·DDoS 100회 모두 생존, 잔존 커서 0, 원본 예외 보존");
        System.out.println("  - R3 (2011 Java7 TWR 대조)  : 평상시·DDoS 100회 모두 생존, 잔존 커서 0, getSuppressed() 2건 보존");
    }

    private int runFailureBurst(
            OracleOra01000FailureDao dao,
            int failureCode,
            int totalRequests,
            FaultProfile faultProfile) {
        for (int request = 1; request <= totalRequests; request++) {
            try {
                if (failureCode == 1) {
                    dao.failureF1CloseAtEndOfTryOnly(request, faultProfile);
                } else if (failureCode == 2) {
                    dao.failureF2CloseInsideCatchOnly(request, faultProfile);
                } else if (failureCode == 4) {
                    dao.failureF4FlatFinallyWithoutGuard(request, faultProfile);
                }
            } catch (SQLException sqlException) {
                if (sqlException.getErrorCode()
                        == OracleOpenCursorsDatabase.ORA_01000_MAXIMUM_OPEN_CURSORS_EXCEEDED
                        || sqlException.getErrorCode()
                                == WasJndiConnectionPool2009.WAS_POOL_EXHAUSTED_ERROR_CODE) {
                    return request;
                }
            }
        }
        return -1;
    }

    private SQLException expectSqlFailure(
            OracleOra01000FailureDao dao,
            int failureCode,
            FaultProfile faultProfile,
            List<String> closeLogs) {
        try {
            if (failureCode == 1) {
                dao.failureF1CloseAtEndOfTryOnly(1L, faultProfile);
            } else if (failureCode == 2) {
                dao.failureF2CloseInsideCatchOnly(1L, faultProfile);
            } else if (failureCode == 4) {
                dao.failureF4FlatFinallyWithoutGuard(1L, faultProfile);
            } else if (failureCode == 10) {
                dao.referenceR1Java5IsolatedFinally(1L, faultProfile, closeLogs);
            }
            throw new AssertionError("Expected SQLException for failureCode=" + failureCode);
        } catch (SQLException expected) {
            return expected;
        }
    }

    private void runCheck(String checkName, Runnable checkBody) {
        try {
            checkBody.run();
            passedChecks++;
            System.out.println("  [PASS] " + checkName);
        } catch (Throwable failure) {
            failedChecks++;
            System.out.println("  [FAIL] " + checkName + " -> " + failure.getMessage());
        }
    }

    private void assertTrue(boolean condition, String message) {
        if (!condition) {
            throw new AssertionError(message);
        }
    }
}
