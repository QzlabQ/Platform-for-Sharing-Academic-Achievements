package org.scholarflow.common.api;

import java.util.Objects;

/** 存储引用不包含访问凭据。 */
public record ObjectReference(Area area, String key) {
    public ObjectReference {
        Objects.requireNonNull(area, "area");
        Objects.requireNonNull(key, "key");
        if (key.isBlank()
                || key.startsWith("/")
                || key.contains("..")
                || key.contains("\\")
                || key.contains(":")) {
            throw new IllegalArgumentException("key must be a non-empty relative identifier");
        }
    }

    public enum Area {
        SOURCE,
        PROOF
    }
}
