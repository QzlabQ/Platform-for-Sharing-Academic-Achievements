package org.scholarflow.processing.api;

import java.net.URI;
import java.time.Instant;
import java.util.Objects;
import java.util.Optional;

/** 可供正式清洗保留的来源信息；网址与凭据分开管理。 */
public record SourceMetadata(
        String sourceName,
        URI sourceUrl,
        Instant collectedAt,
        String licenseNote,
        Optional<String> sourceRecordId) {
    public SourceMetadata {
        Text.require(sourceName, "sourceName", 200);
        Objects.requireNonNull(sourceUrl, "sourceUrl");
        if (sourceUrl.getHost() == null
                || !(("http".equalsIgnoreCase(sourceUrl.getScheme()))
                        || "https".equalsIgnoreCase(sourceUrl.getScheme()))) {
            throw new IllegalArgumentException("sourceUrl must be an HTTP or HTTPS address");
        }
        Objects.requireNonNull(collectedAt, "collectedAt");
        Text.require(licenseNote, "licenseNote", 2_000);
        Objects.requireNonNull(sourceRecordId, "sourceRecordId");
        sourceRecordId.ifPresent(value -> Text.require(value, "sourceRecordId", 200));
    }
}
