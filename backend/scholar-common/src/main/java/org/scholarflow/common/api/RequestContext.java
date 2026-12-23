package org.scholarflow.common.api;

import java.util.Objects;
import java.util.Optional;
import java.util.UUID;

/** Request metadata shared by services without depending on HTTP types. */
public record RequestContext(UUID requestId, int schemaVersion, Optional<Operator> operator) {
    public RequestContext {
        Objects.requireNonNull(requestId, "requestId");
        Objects.requireNonNull(operator, "operator");
        if (schemaVersion < 1) {
            throw new IllegalArgumentException("schemaVersion must be positive");
        }
    }
}
