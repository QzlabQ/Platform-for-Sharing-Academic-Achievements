package org.scholarflow.statistics.api;

import java.util.HashSet;
import java.util.List;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;

/** 已校验的公开统计条件；集合内多个值取并集，不同条件之间取交集。 */
public record StatisticsQuery(
        Metric metric,
        List<Dimension> dimensions,
        DomainMode domainMode,
        Integer yearFrom,
        Integer yearTo,
        Set<AchievementType> types,
        Set<UUID> domainIds,
        Set<UUID> institutionIds,
        Set<UUID> authorIds) {
    public StatisticsQuery {
        metric = metric == null ? Metric.ACHIEVEMENT_COUNT : metric;
        Objects.requireNonNull(dimensions, "dimensions");
        dimensions = List.copyOf(dimensions);
        if (dimensions.isEmpty()
                || dimensions.size() > 2
                || new HashSet<>(dimensions).size() != dimensions.size()) {
            throw new IllegalArgumentException(
                    "dimensions must contain one or two distinct values");
        }
        domainMode = domainMode == null ? DomainMode.PRIMARY : domainMode;
        if (yearFrom != null && (yearFrom < 1800 || yearFrom > 9999)) {
            throw new IllegalArgumentException("yearFrom is outside the supported range");
        }
        if (yearTo != null && (yearTo < 1800 || yearTo > 9999)) {
            throw new IllegalArgumentException("yearTo is outside the supported range");
        }
        if (yearFrom != null && yearTo != null && yearFrom > yearTo) {
            throw new IllegalArgumentException("yearFrom cannot be later than yearTo");
        }
        types = types == null ? Set.of() : Set.copyOf(types);
        domainIds = domainIds == null ? Set.of() : Set.copyOf(domainIds);
        institutionIds = institutionIds == null ? Set.of() : Set.copyOf(institutionIds);
        authorIds = authorIds == null ? Set.of() : Set.copyOf(authorIds);
    }

    public static StatisticsQuery of(Metric metric, List<Dimension> dimensions) {
        return new StatisticsQuery(
                metric,
                dimensions,
                DomainMode.PRIMARY,
                null,
                null,
                Set.of(),
                Set.of(),
                Set.of(),
                Set.of());
    }

    public enum Metric {
        ACHIEVEMENT_COUNT,
        SCHOLAR_COUNT
    }

    public enum Dimension {
        YEAR,
        TYPE,
        DOMAIN,
        INSTITUTION
    }

    public enum DomainMode {
        PRIMARY,
        TAGS
    }

    public enum AchievementType {
        PAPER,
        PATENT,
        PROJECT,
        AWARD
    }
}
