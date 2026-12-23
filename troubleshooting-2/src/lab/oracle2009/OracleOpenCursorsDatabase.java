// ---
// title: OracleOpenCursorsDatabase
// description: Oracle 10g OPEN_CURSORS 상한과 V$OPEN_CURSOR·V$SESSTAT 상태를 계측해 ORA-01000을 재현하는 시뮬레이터
// authors: [coralstay]
// license: AGPL-3.0-only
// status: draft
// created_date: '2026-12-23'
// updated_date: '2026-12-23'
// ---
// [왜] Oracle 10g JDBC 공식 문서(basic.htm#i1006632, apxtblsh.htm#i1005250)에 따라 ResultSet만 닫아서는
//   서버 커서가 해제되지 않고 Statement.close()를 호출해야만 해제되며, 상한 초과 시 ORA-01000이 발생한다.
// [동작] 세션별 열린 Statement 커서 목록을 V$OPEN_CURSOR 행 형태로 관리하고 OPEN_CURSORS 초과 시
//   ORA-01000 SQLException을 던지며, opened cursors current 통계와 라이프사이클 이벤트를 기록한다.
// [확인] Ora01000IncidentReproducer의 18건 장애 재현과 V$OPEN_CURSOR 덤프 출력으로 확인한다.
// [한계] 실제 Oracle 서버 PGA/SGA 메모리 할당, SESSION_CACHED_CURSORS, 다중 세션 경합은 모델링하지 않는다.
package lab.oracle2009;

import java.sql.SQLException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public final class OracleOpenCursorsDatabase {
    public static final int ORA_01000_MAXIMUM_OPEN_CURSORS_EXCEEDED = 1000;
    public static final int ORA_01013_USER_REQUESTED_CANCEL = 1013;

    public static final class OpenCursorEntry {
        private final int sessionId;
        private final String userName;
        private final int cursorId;
        private final String sqlText;
        private boolean resultSetClosed;

        public OpenCursorEntry(int sessionId, String userName, int cursorId, String sqlText) {
            this.sessionId = sessionId;
            this.userName = userName;
            this.cursorId = cursorId;
            this.sqlText = sqlText;
            this.resultSetClosed = false;
        }

        public int getSessionId() {
            return sessionId;
        }

        public String getUserName() {
            return userName;
        }

        public int getCursorId() {
            return cursorId;
        }

        public String getSqlText() {
            return sqlText;
        }

        public boolean isResultSetClosed() {
            return resultSetClosed;
        }

        public void markResultSetClosed() {
            this.resultSetClosed = true;
        }

        public String formatAsVOpenCursorRow() {
            String clippedSql = sqlText.length() > 60 ? sqlText.substring(0, 60) : sqlText;
            return "SID=" + sessionId
                    + " | USER_NAME=" + userName
                    + " | CURSOR#" + cursorId
                    + " | RS_CLOSED=" + resultSetClosed
                    + " | SQL_TEXT=\"" + clippedSql + "\"";
        }
    }

    private final int sessionId;
    private final String userName;
    private final int maxOpenCursors;
    private final Map<Integer, OpenCursorEntry> openCursorTable;
    private int activeResultSetCount;
    private int totalOpenedStatementCursors;
    private int peakStatementCursors;
    private final List<String> lifecycleEvents;

    public OracleOpenCursorsDatabase(int maxOpenCursors) {
        this(142, "PORTAL_WEB", maxOpenCursors);
    }

    public OracleOpenCursorsDatabase(int sessionId, String userName, int maxOpenCursors) {
        this.sessionId = sessionId;
        this.userName = userName;
        this.maxOpenCursors = maxOpenCursors;
        this.openCursorTable = new LinkedHashMap<Integer, OpenCursorEntry>();
        this.activeResultSetCount = 0;
        this.totalOpenedStatementCursors = 0;
        this.peakStatementCursors = 0;
        this.lifecycleEvents = new ArrayList<String>();
    }

    public int openStatementCursor(String sqlText) throws SQLException {
        if (openCursorTable.size() >= maxOpenCursors) {
            String message = "ORA-01000: maximum open cursors exceeded (SID=" + sessionId
                    + ", opened cursors current=" + openCursorTable.size()
                    + ", OPEN_CURSORS=" + maxOpenCursors + ")";
            lifecycleEvents.add("ORA-01000:" + message);
            throw new SQLException(message, "72000", ORA_01000_MAXIMUM_OPEN_CURSORS_EXCEEDED);
        }
        totalOpenedStatementCursors++;
        int cursorId = totalOpenedStatementCursors;
        openCursorTable.put(Integer.valueOf(cursorId),
                new OpenCursorEntry(sessionId, userName, cursorId, sqlText));
        if (openCursorTable.size() > peakStatementCursors) {
            peakStatementCursors = openCursorTable.size();
        }
        lifecycleEvents.add("OPEN_STMT#" + cursorId);
        return cursorId;
    }

    public void closeStatementCursor(int cursorId) {
        openCursorTable.remove(Integer.valueOf(cursorId));
        lifecycleEvents.add("CLOSE_STMT#" + cursorId);
    }

    public void recordStatementCloseFailure(int cursorId) {
        lifecycleEvents.add("FAIL_CLOSE_STMT#" + cursorId);
    }

    public void openResultSet(int cursorId) {
        activeResultSetCount++;
        lifecycleEvents.add("OPEN_RS#" + cursorId);
    }

    /**
     * Oracle 10g JDBC 공식 문서(basic.htm#i1006632):
     * "If you close only the result set, then the cursor is not released."
     */
    public void closeResultSetOnly(int cursorId) {
        activeResultSetCount--;
        OpenCursorEntry entry = openCursorTable.get(Integer.valueOf(cursorId));
        if (entry != null) {
            entry.markResultSetClosed();
        }
        lifecycleEvents.add("CLOSE_RS_ONLY#" + cursorId + "(SERVER_CURSOR_STILL_OPEN)");
    }

    public void recordResultSetCloseFailure(int cursorId) {
        lifecycleEvents.add("FAIL_CLOSE_RS#" + cursorId);
    }

    public void recordEvent(String eventName) {
        lifecycleEvents.add(eventName);
    }

    public int getOpenedCursorsCurrent() {
        return openCursorTable.size();
    }

    public int getActiveResultSetCount() {
        return activeResultSetCount;
    }

    public int getPeakStatementCursors() {
        return peakStatementCursors;
    }

    public int getMaxOpenCursors() {
        return maxOpenCursors;
    }

    public List<OpenCursorEntry> queryVOpenCursor() {
        return new ArrayList<OpenCursorEntry>(openCursorTable.values());
    }

    public List<String> getLifecycleEvents() {
        return Collections.unmodifiableList(lifecycleEvents);
    }
}
