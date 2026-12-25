package org.scholarflow.statistics.infrastructure;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.scholarflow.statistics.api.StatisticsQuery;
import org.scholarflow.statistics.api.StatisticsQuery.AchievementType;
import org.scholarflow.statistics.api.StatisticsQuery.Dimension;
import org.scholarflow.statistics.api.StatisticsQuery.DomainMode;
import org.scholarflow.statistics.api.StatisticsQuery.Metric;

class JdbcStatisticsRepositoryTest {
    @Test
    void coverageScopeIsStableAndChangesWithAnyFilterOrDimensionOrder() {
        UUID domain = UUID.fromString("00000000-0000-4000-8000-000000001001");
        StatisticsQuery base =
                new StatisticsQuery(
                        Metric.ACHIEVEMENT_COUNT,
                        List.of(Dimension.TYPE, Dimension.YEAR),
                        DomainMode.PRIMARY,
                        2020,
                        2025,
                        Set.of(AchievementType.PAPER),
                        Set.of(domain),
                        Set.of(),
                        Set.of());

        String digest = JdbcStatisticsRepository.scopeDigest(base);

        assertThat(digest).hasSize(64).matches("[0-9a-f]{64}");
        assertThat(JdbcStatisticsRepository.scopeDigest(base)).isEqualTo(digest);
        assertThat(
                        JdbcStatisticsRepository.scopeDigest(
                                new StatisticsQuery(
                                        Metric.ACHIEVEMENT_COUNT,
                                        List.of(Dimension.YEAR, Dimension.TYPE),
                                        DomainMode.PRIMARY,
                                        2020,
                                        2025,
                                        Set.of(AchievementType.PAPER),
                                        Set.of(domain),
                                        Set.of(),
                                        Set.of())))
                .isNotEqualTo(digest);
        assertThat(
                        JdbcStatisticsRepository.scopeDigest(
                                new StatisticsQuery(
                                        Metric.SCHOLAR_COUNT,
                                        List.of(Dimension.TYPE, Dimension.YEAR),
                                        DomainMode.PRIMARY,
                                        2020,
                                        2025,
                                        Set.of(AchievementType.PAPER),
                                        Set.of(domain),
                                        Set.of(),
                                        Set.of())))
                .isNotEqualTo(digest);
    }
}
