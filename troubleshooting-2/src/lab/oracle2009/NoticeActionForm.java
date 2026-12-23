// ---
// title: NoticeActionForm
// description: 2009년 비-스프링 XML 빈(Apache Struts 1.x ActionForm 스타일) 요청 파라미터 보관 객체
// authors: [coralstay]
// license: AGPL-3.0-only
// status: draft
// created_date: '2026-12-23'
// updated_date: '2026-12-23'
// ---
// [왜] 2009년 Struts 1.x XML 빈 구조에서는 요청 문자열 파라미터를 ActionForm으로 받아 DAO에 전달했다.
// [동작] noticeIdParam 문자열을 보관하고 long으로 파싱한다.
// [확인] XmlBeanContainer2009가 config/struts-config.xml에서 Class.forName으로 생성해 검증한다.
// [한계] 실제 HttpServletRequest 바인딩과 ActionErrors 검증은 축약했다.
package lab.oracle2009;

public final class NoticeActionForm {
    private String noticeIdParam;

    public NoticeActionForm() {
        this.noticeIdParam = "1";
    }

    public String getNoticeIdParam() {
        return noticeIdParam;
    }

    public void setNoticeIdParam(String noticeIdParam) {
        this.noticeIdParam = noticeIdParam;
    }

    public long parseNoticeId() {
        return Long.parseLong(noticeIdParam);
    }
}
