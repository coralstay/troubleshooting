// ---
// title: XmlBeanContainer2009
// description: 2009년 비-스프링 XML(struts-config.xml, datasource.xml)을 파싱해 Form·DAO·JNDI DataSource 빈을 로딩하는 컨테이너
// authors: [coralstay]
// license: AGPL-3.0-only
// status: draft
// created_date: '2026-12-23'
// updated_date: '2026-12-23'
// ---
// [왜] 2009년 7·7 DDoS 당시 외부망 서버는 Spring 없이 XML로 빈과 JNDI DataSource를 등록하는 구조였다.
// [동작] JDK 표준 DOM 파서로 config/datasource.xml과 config/struts-config.xml을 읽어
//   OracleOpenCursorsDatabase, WasJndiConnectionPool2009, FormBean, DAO 빈을 리플렉션으로 생성·연결한다.
// [확인] Ora01000IncidentReproducer의 XML 빈 로딩 및 7·7 DDoS 혼합 부하 장애 재현 시나리오로 확인한다.
// [한계] 실제 Struts ActionServlet 서블릿 수명주기와 JSP 뷰 포워딩은 포함하지 않는다.
package lab.oracle2009;

import java.io.File;
import java.lang.reflect.Constructor;
import java.util.HashMap;
import java.util.Map;
import javax.xml.parsers.DocumentBuilder;
import javax.xml.parsers.DocumentBuilderFactory;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.NodeList;

public final class XmlBeanContainer2009 {
    private final String jndiName;
    private final int maxActiveConnections;
    private final int maxOpenCursors;
    private final OracleOpenCursorsDatabase oracleDatabase;
    private final WasJndiConnectionPool2009 connectionPool;
    private final Map<String, Class<?>> formBeanClasses;
    private final Map<String, Object> daoBeans;
    private final Map<String, String> actionPathToDaoId;
    private final Map<String, String> actionPathToFormName;

    private XmlBeanContainer2009(
            String jndiName,
            int maxActiveConnections,
            int maxOpenCursors,
            OracleOpenCursorsDatabase oracleDatabase,
            WasJndiConnectionPool2009 connectionPool,
            Map<String, Class<?>> formBeanClasses,
            Map<String, Object> daoBeans,
            Map<String, String> actionPathToDaoId,
            Map<String, String> actionPathToFormName) {
        this.jndiName = jndiName;
        this.maxActiveConnections = maxActiveConnections;
        this.maxOpenCursors = maxOpenCursors;
        this.oracleDatabase = oracleDatabase;
        this.connectionPool = connectionPool;
        this.formBeanClasses = formBeanClasses;
        this.daoBeans = daoBeans;
        this.actionPathToDaoId = actionPathToDaoId;
        this.actionPathToFormName = actionPathToFormName;
    }

    public static XmlBeanContainer2009 loadFromXml(File datasourceXml, File strutsConfigXml)
            throws Exception {
        return loadFromXml(datasourceXml, strutsConfigXml, RuntimeProfile.LEGACY_2009_WAS_DBCP);
    }

    public static XmlBeanContainer2009 loadFromXml(
            File datasourceXml,
            File strutsConfigXml,
            RuntimeProfile runtimeProfile) throws Exception {
        DocumentBuilderFactory factory = DocumentBuilderFactory.newInstance();
        factory.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
        DocumentBuilder builder = factory.newDocumentBuilder();

        Document dsDoc = builder.parse(datasourceXml);
        Element resourceEl = (Element) dsDoc.getElementsByTagName("resource").item(0);
        String jndiName = resourceEl.getAttribute("jndi-name");
        int oracleSid = Integer.parseInt(resourceEl.getAttribute("oracle-sid"));
        String oracleUser = resourceEl.getAttribute("oracle-user");
        int maxActive = Integer.parseInt(resourceEl.getAttribute("max-active"));
        int maxOpenCursors = Integer.parseInt(resourceEl.getAttribute("oracle-open-cursors"));

        OracleOpenCursorsDatabase database =
                new OracleOpenCursorsDatabase(oracleSid, oracleUser, maxOpenCursors);
        WasJndiConnectionPool2009 pool =
                new WasJndiConnectionPool2009(database, maxActive, runtimeProfile);

        Document strutsDoc = builder.parse(strutsConfigXml);
        Map<String, Class<?>> formClasses = new HashMap<String, Class<?>>();
        NodeList formNodes = strutsDoc.getElementsByTagName("form-bean");
        for (int index = 0; index < formNodes.getLength(); index++) {
            Element formEl = (Element) formNodes.item(index);
            formClasses.put(formEl.getAttribute("name"), Class.forName(formEl.getAttribute("type")));
        }

        Map<String, Object> daoBeans = new HashMap<String, Object>();
        NodeList daoNodes = strutsDoc.getElementsByTagName("dao-bean");
        for (int index = 0; index < daoNodes.getLength(); index++) {
            Element daoEl = (Element) daoNodes.item(index);
            String daoId = daoEl.getAttribute("id");
            String daoClassName = daoEl.getAttribute("class");
            String dsRef = daoEl.getAttribute("datasource-ref");
            if (!jndiName.equals(dsRef)) {
                throw new IllegalStateException("Unknown JNDI datasource-ref: " + dsRef);
            }
            Class<?> daoClass = Class.forName(daoClassName);
            Constructor<?> constructor = daoClass.getConstructor(WasJndiConnectionPool2009.class);
            daoBeans.put(daoId, constructor.newInstance(pool));
        }

        Map<String, String> pathToDao = new HashMap<String, String>();
        Map<String, String> pathToForm = new HashMap<String, String>();
        NodeList actionNodes = strutsDoc.getElementsByTagName("action");
        for (int index = 0; index < actionNodes.getLength(); index++) {
            Element actionEl = (Element) actionNodes.item(index);
            String path = actionEl.getAttribute("path");
            pathToDao.put(path, actionEl.getAttribute("dao-ref"));
            pathToForm.put(path, actionEl.getAttribute("name"));
        }

        return new XmlBeanContainer2009(
                jndiName,
                maxActive,
                maxOpenCursors,
                database,
                pool,
                formClasses,
                daoBeans,
                pathToDao,
                pathToForm);
    }

    public String getJndiName() {
        return jndiName;
    }

    public int getMaxActiveConnections() {
        return maxActiveConnections;
    }

    public int getMaxOpenCursors() {
        return maxOpenCursors;
    }

    public OracleOpenCursorsDatabase getOracleDatabase() {
        return oracleDatabase;
    }

    public WasJndiConnectionPool2009 getConnectionPool() {
        return connectionPool;
    }

    public NoticeActionForm createFormForAction(String actionPath, String noticeIdParam) throws Exception {
        String formName = actionPathToFormName.get(actionPath);
        if (formName == null) {
            throw new IllegalArgumentException("Unmapped Struts action path: " + actionPath);
        }
        Class<?> formClass = formBeanClasses.get(formName);
        NoticeActionForm form = (NoticeActionForm) formClass.getDeclaredConstructor().newInstance();
        form.setNoticeIdParam(noticeIdParam);
        return form;
    }

    public OracleOra01000FailureDao lookupDaoForAction(String actionPath) {
        String daoId = actionPathToDaoId.get(actionPath);
        if (daoId == null) {
            throw new IllegalArgumentException("No DAO mapped for action path: " + actionPath);
        }
        return (OracleOra01000FailureDao) daoBeans.get(daoId);
    }
}
