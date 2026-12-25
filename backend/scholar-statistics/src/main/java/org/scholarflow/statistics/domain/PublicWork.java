package org.scholarflow.statistics.domain;

import java.time.Instant;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import org.scholarflow.statistics.api.StatisticsQuery.AchievementType;

/** 一次公开统计快照中的成果及其已核实、可公开关系。 */
public record PublicWork(
        UUID id,
        AchievementType type,
        Integer year,
        Instant updatedAt,
        Set<UUID> domainIds,
        Optional<UUID> primaryDomainId,
        Set<UUID> institutionIds,
        Set<UUID> confirmedScholarIds) {
    public PublicWork {
        Objects.requireNonNull(id, "id");
        Objects.requireNonNull(type, "type");
        if (year != null && (year < 1800 || year > 9999)) {
            throw new IllegalArgumentException("year is outside the supported range");
        }
        Objects.requireNonNull(updatedAt, "updatedAt");
        domainIds = Set.copyOf(Objects.requireNonNull(domainIds, "domainIds"));
        Objects.requireNonNull(primaryDomainId, "primaryDomainId");
        if (primaryDomainId.isPresent() && !domainIds.contains(primaryDomainId.orElseThrow())) {
            throw new IllegalArgumentException("primaryDomainId must be one of domainIds");
        }
        institutionIds = Set.copyOf(Objects.requireNonNull(institutionIds, "institutionIds"));
        confirmedScholarIds =
                Set.copyOf(Objects.requireNonNull(confirmedScholarIds, "confirmedScholarIds"));
    }
}
