package org.scholarflow.common.api;

import java.util.Objects;
import java.util.UUID;

/** 通用错误码与 OpenAPI 的 Problem 定义保持一致。 */
public record ApplicationError(Code code, String message, UUID requestId, String schemaVersion) {
    public ApplicationError {
        Objects.requireNonNull(code, "code");
        Objects.requireNonNull(message, "message");
        Objects.requireNonNull(requestId, "requestId");
        if (!"1.0".equals(schemaVersion)
                || message.isEmpty()
                || message.codePointCount(0, message.length()) > 200) {
            throw new IllegalArgumentException("invalid problem metadata");
        }
    }

    public enum Code {
        INVALID_INPUT,
        UNAUTHENTICATED,
        FORBIDDEN,
        NOT_FOUND,
        CONFLICT,
        PAYLOAD_TOO_LARGE,
        UNSUPPORTED_MEDIA_TYPE,
        INVALID_EVIDENCE,
        RATE_LIMITED,
        INTERNAL_ERROR,
        SERVICE_UNAVAILABLE,
        SOURCE_NOT_APPROVED,
        AUDIT_WRITE_FAILED
    }
}
