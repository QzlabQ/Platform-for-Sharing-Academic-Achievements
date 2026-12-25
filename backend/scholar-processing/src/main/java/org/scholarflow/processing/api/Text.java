package org.scholarflow.processing.api;

import java.util.Objects;

final class Text {
    private Text() {}

    static void require(String value, String field, int maximumCodePoints) {
        Objects.requireNonNull(value, field);
        int length = value.codePointCount(0, value.length());
        if (value.isBlank() || length > maximumCodePoints) {
            throw new IllegalArgumentException(
                    field + " must contain 1 to " + maximumCodePoints + " code points");
        }
    }

    static void requireNonBlank(String value, String field) {
        Objects.requireNonNull(value, field);
        if (value.isBlank()) {
            throw new IllegalArgumentException(field + " must not be blank");
        }
    }
}
