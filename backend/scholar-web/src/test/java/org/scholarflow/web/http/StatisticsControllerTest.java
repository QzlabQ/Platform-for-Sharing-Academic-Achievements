package org.scholarflow.web.http;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.Test;
import org.scholarflow.statistics.api.StatisticsQuery;
import org.scholarflow.statistics.api.StatisticsQuery.AchievementType;
import org.scholarflow.statistics.api.StatisticsQuery.Dimension;
import org.scholarflow.statistics.api.StatisticsQuery.DomainMode;
import org.scholarflow.statistics.api.StatisticsQuery.Metric;
import org.scholarflow.statistics.api.StatisticsResult;
import org.scholarflow.statistics.api.StatisticsResult.Coverage;
import org.scholarflow.statistics.api.StatisticsResult.DimensionValue;
import org.scholarflow.statistics.api.StatisticsResult.Group;
import org.scholarflow.statistics.api.StatisticsService;
import org.springframework.mock.web.MockHttpServletRequest;

class StatisticsControllerTest {
    private static final UUID DOMAIN = UUID.fromString("00000000-0000-4000-8000-000000001001");
    private static final Instant NOW = Instant.parse("2026-12-25T00:00:00Z");

    @Test
    void parsesRepeatedFiltersAndBuildsOpenApiResponse() {
        AtomicReference<StatisticsQuery> captured = new AtomicReference<>();
        StatisticsService service =
                query -> {
                    captured.set(query);
                    return new StatisticsResult(
                            41,
                            NOW,
                            NOW,
                            "按公开成果编号去重",
                            2,
                            2,
                            0,
                            query,
                            List.of(
                                    new Group(
                                            List.of(
                                                    new DimensionValue(
                                                            Dimension.YEAR, "2025", "2025 年")),
                                            null,
                                            Coverage.UNKNOWN,
                                            false)));
                };
        StatisticsController controller = new StatisticsController(service);
        MockHttpServletRequest request = request();

        Map<String, Object> response = controller.statistics(request);

        assertThat(captured.get().metric()).isEqualTo(Metric.SCHOLAR_COUNT);
        assertThat(captured.get().dimensions()).containsExactly(Dimension.YEAR);
        assertThat(captured.get().domainMode()).isEqualTo(DomainMode.TAGS);
        assertThat(captured.get().yearFrom()).isEqualTo(2021);
        assertThat(captured.get().yearTo()).isEqualTo(2025);
        assertThat(captured.get().types()).containsExactly(AchievementType.PAPER);
        assertThat(captured.get().domainIds()).containsExactly(DOMAIN);
        assertThat(response)
                .containsEntry("sample_count", 2)
                .containsEntry("data_version", 41L)
                .containsEntry("total", 2)
                .containsEntry("unassigned_count", 0);
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> groups = (List<Map<String, Object>>) response.get("groups");
        assertThat(groups)
                .singleElement()
                .satisfies(
                        group -> {
                            assertThat(group).containsEntry("count", null);
                            assertThat(group).containsEntry("coverage", "unknown");
                            assertThat(group).containsEntry("low_sample", false);
                        });
    }

    @Test
    void rejectsMissingUnknownAndDuplicateParameters() {
        StatisticsController controller =
                new StatisticsController(
                        query -> {
                            throw new AssertionError("service should not be called");
                        });

        MockHttpServletRequest missingDimensions =
                new MockHttpServletRequest("GET", "/api/v1/statistics");
        assertThatThrownBy(() -> controller.statistics(missingDimensions))
                .isInstanceOf(ApiFailure.class);

        MockHttpServletRequest unknown = new MockHttpServletRequest("GET", "/api/v1/statistics");
        unknown.addParameter("dimensions", "year");
        unknown.addParameter("unexpected", "value");
        assertThatThrownBy(() -> controller.statistics(unknown)).isInstanceOf(ApiFailure.class);

        MockHttpServletRequest duplicate = new MockHttpServletRequest("GET", "/api/v1/statistics");
        duplicate.addParameter("dimensions", "year");
        duplicate.addParameter("dimensions", "year");
        assertThatThrownBy(() -> controller.statistics(duplicate)).isInstanceOf(ApiFailure.class);
    }

    private static MockHttpServletRequest request() {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/v1/statistics");
        request.addParameter("year_from", "2021");
        request.addParameter("year_to", "2025");
        request.addParameter("type", "paper");
        request.addParameter("domain_id", DOMAIN.toString());
        request.addParameter("metric", "scholar_count");
        request.addParameter("dimensions", "year");
        request.addParameter("domain_mode", "tags");
        return request;
    }
}
