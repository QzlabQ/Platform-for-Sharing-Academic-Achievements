package org.scholarflow.common.storage;

import java.util.Objects;

/** Opaque reference to an object in a restricted storage area. */
public record ObjectReference(Area area, String key) {
    public ObjectReference {
        Objects.requireNonNull(area, "area");
        Objects.requireNonNull(key, "key");
        if (key.isBlank() || key.startsWith("/") || key.contains("..")) {
            throw new IllegalArgumentException("key must be a non-empty relative identifier");
        }
    }

    public enum Area {
        SOURCE,
        PROOF
    }
}
