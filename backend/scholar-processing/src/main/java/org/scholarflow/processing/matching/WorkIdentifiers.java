package org.scholarflow.processing.matching;

import java.util.HashSet;
import java.util.Set;
import org.scholarflow.processing.api.NormalizedRecord;
import org.scholarflow.processing.api.NormalizedRecord.IdentifierKind;
import org.scholarflow.processing.api.RecordMatcher.Conflict;
import org.scholarflow.processing.api.RecordMatcher.StrongEvidence;
import org.scholarflow.processing.cleaning.Normalization;

/** 同一串编号只有在相同成果类型和发号范围中才有意义。 */
record WorkIdentifiers(Set<StrongEvidence> strong, Set<Conflict> conflicts) {
    private record Key(IdentifierKind kind, String scope, String value) {}

    static WorkIdentifiers compare(NormalizedRecord a, NormalizedRecord b) {
        Set<StrongEvidence> matches = new HashSet<>();
        Set<Conflict> conflicts = new HashSet<>();
        Set<Key> left = keys(a, conflicts);
        Set<Key> right = keys(b, conflicts);
        for (Key x : left) {
            for (Key y : right) {
                if (x.kind() != y.kind()) continue;
                if (x.equals(y)) {
                    matches.add(StrongEvidence.valueOf(x.kind().name()));
                } else if (x.kind() != IdentifierKind.SOURCE_RECORD) {
                    if (x.scope().equals(y.scope())) {
                        conflicts.add(Conflict.valueOf(x.kind().name()));
                    } else if (x.value().equals(y.value())) {
                        conflicts.add(Conflict.ISSUING_SCOPE);
                    }
                }
            }
        }
        return new WorkIdentifiers(matches, conflicts);
    }

    private static Set<Key> keys(NormalizedRecord r, Set<Conflict> conflicts) {
        Set<Key> keys = new HashSet<>();
        String source = Normalization.comparison(r.source().sourceName());
        r.source()
                .sourceRecordId()
                .ifPresent(
                        id ->
                                keys.add(
                                        new Key(
                                                IdentifierKind.SOURCE_RECORD,
                                                source,
                                                Normalization.comparison(id))));
        IdentifierKind expected =
                switch (r.type()) {
                    case PAPER -> IdentifierKind.DOI;
                    case PROJECT -> IdentifierKind.PROJECT_APPROVAL;
                    case PATENT -> IdentifierKind.PATENT_APPLICATION;
                    case AWARD -> IdentifierKind.AWARD;
                };
        for (var id : r.identifiers()) {
            if (id.normalizedValue().isEmpty()) continue;
            String value = id.normalizedValue().get();
            if (id.kind() == IdentifierKind.SOURCE_RECORD) {
                keys.add(new Key(id.kind(), source, value));
                continue;
            }
            if (id.kind() != expected) continue;
            if (id.kind() == IdentifierKind.DOI) {
                Normalization.doi(value).ifPresent(doi -> keys.add(new Key(id.kind(), "doi", doi)));
                continue;
            }
            String scope = Normalization.comparison(id.issuingScope());
            if (id.kind() == IdentifierKind.AWARD) {
                scope = awardScope(scope, r.year(), conflicts);
            }
            if (scope.isBlank() || scope.equals("unknown")) continue;
            keys.add(new Key(id.kind(), scope, value));
        }
        return keys;
    }

    /** 目录可在发号范围中附带年度。与成果年度矛盾时保留冲突，避免高分掩盖。 */
    private static String awardScope(String scope, Integer year, Set<Conflict> conflicts) {
        int slash = scope.lastIndexOf('/');
        if (slash >= 0 && scope.substring(slash + 1).matches("[0-9]{4}")) {
            int directoryYear = Integer.parseInt(scope.substring(slash + 1));
            if (year != null && year != directoryYear) {
                conflicts.add(Conflict.ISSUING_SCOPE);
                return "";
            }
            scope = scope.substring(0, slash).strip();
            year = directoryYear;
        }
        if (scope.isBlank() || scope.equals("unknown") || year == null || year < 1800) return "";
        return scope + "/" + year;
    }
}
