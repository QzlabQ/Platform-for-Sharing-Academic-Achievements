package org.scholarflow.common.api;

import java.util.Objects;
import java.util.UUID;

/** A safe, transport-neutral error that may be returned to a caller. */
public record ApplicationError(Code code, String message, UUID requestId, boolean retryable) {
    public ApplicationError {
        Objects.requireNonNull(code, "code");
        Objects.requireNonNull(message, "message");
        Objects.requireNonNull(requestId, "requestId");
    }

    public enum Code {
        INVALID_ARGUMENT,
        NOT_FOUND,
        FORBIDDEN,
        CONFLICT,
        DEPENDENCY_UNAVAILABLE,
        INTERNAL
    }
}
