package org.scholarflow.processing.api;

import java.math.BigDecimal;
import java.util.Collections;
import java.util.EnumMap;
import java.util.EnumSet;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;

/** 保存候选双方、各项特征分数、证据等级与人工决定。 */
public record MatchCandidate(
        UUID candidateId,
        EntityType entityType,
        UUID leftId,
        UUID rightId,
        Map<Feature, BigDecimal> featureScores,
        Optional<BigDecimal> score,
        EvidenceLevel evidenceLevel,
        String evidenceRef,
        String algorithmVersion,
        Decision decision) {
    private static final Set<Feature> ACHIEVEMENT_FEATURES =
            EnumSet.of(
                    Feature.TITLE,
                    Feature.YEAR,
                    Feature.AUTHORS,
                    Feature.VENUE_OR_INSTITUTION,
                    Feature.SOURCE_CONSISTENCY);
    private static final Set<Feature> SCHOLAR_FEATURES =
            EnumSet.of(
                    Feature.NAME,
                    Feature.INSTITUTION,
                    Feature.ORCID,
                    Feature.COAUTHOR,
                    Feature.DOMAIN);

    public MatchCandidate {
        Objects.requireNonNull(candidateId, "candidateId");
        Objects.requireNonNull(entityType, "entityType");
        Objects.requireNonNull(leftId, "leftId");
        Objects.requireNonNull(rightId, "rightId");
        if (leftId.equals(rightId)) {
            throw new IllegalArgumentException("leftId and rightId must differ");
        }
        Objects.requireNonNull(featureScores, "featureScores");
        EnumMap<Feature, BigDecimal> copied = new EnumMap<>(Feature.class);
        copied.putAll(featureScores);
        if (copied.size() != featureScores.size() || copied.isEmpty()) {
            throw new IllegalArgumentException("featureScores must be non-empty and unique");
        }
        copied.forEach(
                (feature, value) ->
                        Decimal.range(value, feature.value(), BigDecimal.ZERO, BigDecimal.ONE));
        if (entityType == EntityType.ACHIEVEMENT && !copied.keySet().equals(ACHIEVEMENT_FEATURES)) {
            throw new IllegalArgumentException("achievement candidates require all work features");
        }
        if ((entityType == EntityType.SCHOLAR || entityType == EntityType.CONTRIBUTION_SCHOLAR)
                && !copied.keySet().equals(SCHOLAR_FEATURES)) {
            throw new IllegalArgumentException("scholar candidates require all scholar features");
        }
        featureScores = Collections.unmodifiableMap(copied);
        Objects.requireNonNull(score, "score");
        score.ifPresent(value -> Decimal.range(value, "score", BigDecimal.ZERO, BigDecimal.ONE));
        Objects.requireNonNull(evidenceLevel, "evidenceLevel");
        Text.require(evidenceRef, "evidenceRef", 2_000);
        Text.require(algorithmVersion, "algorithmVersion", 200);
        Objects.requireNonNull(decision, "decision");
    }

    public enum EntityType {
        ACHIEVEMENT("achievement"),
        SCHOLAR("scholar"),
        INSTITUTION("institution"),
        CONTRIBUTION_SCHOLAR("contribution_scholar");

        private final String value;

        EntityType(String value) {
            this.value = value;
        }

        public String value() {
            return value;
        }
    }

    public enum Feature {
        TITLE("title"),
        YEAR("year"),
        AUTHORS("authors"),
        VENUE_OR_INSTITUTION("venue_or_institution"),
        SOURCE_CONSISTENCY("source_consistency"),
        NAME("name"),
        INSTITUTION("institution"),
        ORCID("orcid"),
        COAUTHOR("coauthor"),
        DOMAIN("domain");

        private final String value;

        Feature(String value) {
            this.value = value;
        }

        public String value() {
            return value;
        }
    }

    public enum EvidenceLevel {
        HIGH("high"),
        REVIEW("review"),
        CONFLICT("conflict"),
        INDEPENDENT("independent"),
        LOW_CONFIDENCE("low_confidence");

        private final String value;

        EvidenceLevel(String value) {
            this.value = value;
        }

        public String value() {
            return value;
        }
    }

    public enum Decision {
        PENDING("pending"),
        ACCEPTED("accepted"),
        REJECTED("rejected");

        private final String value;

        Decision(String value) {
            this.value = value;
        }

        public String value() {
            return value;
        }
    }
}
