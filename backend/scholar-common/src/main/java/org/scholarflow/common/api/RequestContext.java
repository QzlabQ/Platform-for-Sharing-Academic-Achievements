package org.scholarflow.common.api;

import java.util.Objects;
import java.util.Optional;
import java.util.UUID;

/** 请求版本与 OpenAPI 的 X-Schema-Version 一致。 */
public record RequestContext(UUID requestId, String schemaVersion, Optional<Operator> operator) {
    public RequestContext {
        Objects.requireNonNull(requestId, "requestId");
        Objects.requireNonNull(operator, "operator");
        if (!"1.0".equals(schemaVersion)) {
            throw new IllegalArgumentException("unsupported schemaVersion");
        }
    }
}
