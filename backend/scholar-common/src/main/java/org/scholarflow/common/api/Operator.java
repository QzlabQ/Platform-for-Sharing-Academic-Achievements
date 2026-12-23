package org.scholarflow.common.api;

import java.util.Objects;
import java.util.UUID;

/** Identifies the human or system principal responsible for an operation. */
public record Operator(UUID id, Kind kind) {
    public Operator {
        Objects.requireNonNull(id, "id");
        Objects.requireNonNull(kind, "kind");
    }

    public enum Kind {
        HUMAN,
        SYSTEM
    }
}
