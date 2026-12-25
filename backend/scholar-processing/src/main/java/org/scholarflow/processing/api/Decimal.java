package org.scholarflow.processing.api;

import java.math.BigDecimal;
import java.util.Objects;

final class Decimal {
    private Decimal() {}

    static void range(BigDecimal value, String field, BigDecimal minimum, BigDecimal maximum) {
        Objects.requireNonNull(value, field);
        if (value.compareTo(minimum) < 0 || value.compareTo(maximum) > 0) {
            throw new IllegalArgumentException(field + " must be between 0 and 1");
        }
    }
}
