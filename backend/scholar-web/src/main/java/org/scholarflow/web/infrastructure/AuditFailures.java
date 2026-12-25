package org.scholarflow.web.infrastructure;

import org.postgresql.util.PSQLException;
import org.springframework.dao.DataIntegrityViolationException;

/** 成果触发器在业务 SQL 执行时记账。仅检查服务端返回的结构化字段，避免读取报错行内容。 */
public final class AuditFailures {
    private AuditFailures() {}

    public static boolean isAuditWrite(DataIntegrityViolationException failure) {
        if (!(failure.getMostSpecificCause() instanceof PSQLException postgres)) return false;
        var error = postgres.getServerErrorMessage();
        if (error == null || !"scholar".equals(error.getSchema())) return false;
        return switch (error.getTable()) {
            case "audit_log", "update_record", "update_source" -> true;
            case null, default -> false;
        };
    }
}
