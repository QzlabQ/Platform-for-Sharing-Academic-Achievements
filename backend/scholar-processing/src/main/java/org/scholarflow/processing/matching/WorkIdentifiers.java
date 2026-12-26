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
        Set<Key> right = keys(b);
        for (Key x : keys(a)) {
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

    private static Set<Key> keys(NormalizedRecord r) {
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
            if (scope.equals("unknown")) continue;
            // 有些目录的发号范围已写成“颁奖机构/年度”，只补充缺少的年度。
            if (id.kind() == IdentifierKind.AWARD) {
                if (scope.matches(".+/[0-9]{4}")) {
                    if (r.year() != null && !scope.endsWith("/" + r.year())) continue;
                } else {
                    if (r.year() == null) continue;
                    scope = scope + "/" + r.year();
                }
            }
            keys.add(new Key(id.kind(), scope, value));
        }
        return keys;
    }
}
