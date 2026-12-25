package org.scholarflow.common.api;

/** 数据库错误详情可能含敏感行内容，向调用方只提供固定错误码。 */
public final class AuditWriteException extends RuntimeException {
    public AuditWriteException() {
        super("AUDIT_WRITE_FAILED");
    }
}
