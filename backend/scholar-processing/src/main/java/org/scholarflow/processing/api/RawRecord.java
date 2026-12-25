package org.scholarflow.processing.api;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.Objects;
import java.util.UUID;

/** 尚未清洗的原始书目内容；原始字段允许缺失或无效，由清洗器逐项判断。 */
public record RawRecord(
        UUID recordId,
        Source source,
        String type,
        String title,
        String year,
        List<Identifier> identifiers,
        List<Author> authors,
        List<Institution> institutions,
        List<Domain> domains,
        long recordVersion) {
    public RawRecord {
        identifiers = copy(identifiers);
        authors = copy(authors);
        institutions = copy(institutions);
        domains = copy(domains);
    }

    private static <T> List<T> copy(List<T> values) {
        if (values == null) {
            return List.of();
        }
        return values.stream().filter(Objects::nonNull).toList();
    }

    public record Source(
            String sourceName,
            String sourceUrl,
            Instant collectedAt,
            String licenseNote,
            String sourceRecordId) {}

    public record Identifier(
            NormalizedRecord.IdentifierKind kind, String issuingScope, String value) {}

    public record Author(String name, String orcid, List<String> institutions) {
        public Author {
            institutions =
                    institutions == null
                            ? List.of()
                            : institutions.stream().filter(Objects::nonNull).toList();
        }
    }

    public record Institution(String name, String countryCode) {}

    public record Domain(String primary, String secondary, String source, BigDecimal confidence) {}
}
