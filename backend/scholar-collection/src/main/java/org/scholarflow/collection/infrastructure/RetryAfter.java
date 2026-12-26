package org.scholarflow.collection.infrastructure;

import java.time.Instant;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.Optional;

/** 将 HTTP Retry-After 解析为来源恢复时间。 */
public final class RetryAfter {
    private RetryAfter() {}

    public static Optional<Instant> parse(String value, Instant now) {
        if (value == null || value.isBlank() || value.length() > 128) return Optional.empty();
        String trimmed = value.trim();
        try {
            if (trimmed.matches("[0-9]+")) {
                return Optional.of(now.plusSeconds(Long.parseLong(trimmed)));
            }
            Instant date =
                    ZonedDateTime.parse(trimmed, DateTimeFormatter.RFC_1123_DATE_TIME).toInstant();
            return Optional.of(date.isAfter(now) ? date : now);
        } catch (DateTimeParseException | ArithmeticException | NumberFormatException error) {
            return Optional.empty();
        }
    }
}
