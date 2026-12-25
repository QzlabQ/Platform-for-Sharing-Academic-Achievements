package org.scholarflow.web.http;

import static org.scholarflow.common.api.ApplicationError.Code.INVALID_INPUT;

import jakarta.servlet.http.HttpServletRequest;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.scholarflow.statistics.api.StatisticsQuery;
import org.scholarflow.statistics.api.StatisticsQuery.AchievementType;
import org.scholarflow.statistics.api.StatisticsQuery.Dimension;
import org.scholarflow.statistics.api.StatisticsQuery.DomainMode;
import org.scholarflow.statistics.api.StatisticsQuery.Metric;
import org.scholarflow.statistics.api.StatisticsResult;
import org.scholarflow.statistics.api.StatisticsService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
final class StatisticsController {
    private static final Set<String> PARAMETERS =
            Set.of(
                    "year_from",
                    "year_to",
                    "type",
                    "domain_id",
                    "institution_id",
                    "author_id",
                    "metric",
                    "dimensions",
                    "domain_mode");
    private final StatisticsService service;

    StatisticsController(StatisticsService service) {
        this.service = service;
    }

    @GetMapping("/api/v1/statistics")
    Map<String, Object> statistics(HttpServletRequest request) {
        StatisticsQuery query = query(request);
        return response(service.statistics(query));
    }

    private static StatisticsQuery query(HttpServletRequest request) {
        if (!PARAMETERS.containsAll(request.getParameterMap().keySet())) {
            throw invalid();
        }
        try {
            return new StatisticsQuery(
                    metric(single(request, "metric")),
                    values(request, "dimensions", StatisticsController::dimension),
                    mode(single(request, "domain_mode")),
                    integer(single(request, "year_from")),
                    integer(single(request, "year_to")),
                    new LinkedHashSet<>(values(request, "type", StatisticsController::type)),
                    new LinkedHashSet<>(values(request, "domain_id", StatisticsController::uuid)),
                    new LinkedHashSet<>(
                            values(request, "institution_id", StatisticsController::uuid)),
                    new LinkedHashSet<>(values(request, "author_id", StatisticsController::uuid)));
        } catch (IllegalArgumentException error) {
            throw invalid();
        }
    }

    private static String single(HttpServletRequest request, String name) {
        String[] values = request.getParameterValues(name);
        if (values == null) {
            return null;
        }
        if (values.length != 1 || values[0].isBlank()) {
            throw invalid();
        }
        return values[0].trim();
    }

    private static Integer integer(String value) {
        return value == null ? null : Integer.valueOf(value);
    }

    private static Metric metric(String value) {
        if (value == null) {
            return Metric.ACHIEVEMENT_COUNT;
        }
        return switch (value) {
            case "achievement_count" -> Metric.ACHIEVEMENT_COUNT;
            case "scholar_count" -> Metric.SCHOLAR_COUNT;
            default -> throw invalid();
        };
    }

    private static DomainMode mode(String value) {
        if (value == null) {
            return DomainMode.PRIMARY;
        }
        return switch (value) {
            case "primary" -> DomainMode.PRIMARY;
            case "tags" -> DomainMode.TAGS;
            default -> throw invalid();
        };
    }

    private static Dimension dimension(String value) {
        return switch (value) {
            case "year" -> Dimension.YEAR;
            case "type" -> Dimension.TYPE;
            case "domain" -> Dimension.DOMAIN;
            case "institution" -> Dimension.INSTITUTION;
            default -> throw invalid();
        };
    }

    private static AchievementType type(String value) {
        return switch (value) {
            case "paper" -> AchievementType.PAPER;
            case "patent" -> AchievementType.PATENT;
            case "project" -> AchievementType.PROJECT;
            case "award" -> AchievementType.AWARD;
            default -> throw invalid();
        };
    }

    private static UUID uuid(String value) {
        UUID id = UUID.fromString(value);
        if (!id.toString().equalsIgnoreCase(value)) {
            throw invalid();
        }
        return id;
    }

    private static <T> List<T> values(
            HttpServletRequest request,
            String name,
            java.util.function.Function<String, T> parser) {
        String[] raw = request.getParameterValues(name);
        if (raw == null || raw.length == 0) {
            if (name.equals("dimensions")) {
                throw invalid();
            }
            return List.of();
        }
        List<T> parsed = new ArrayList<>();
        for (String value : raw) {
            if (value == null || value.isBlank()) {
                throw invalid();
            }
            parsed.add(parser.apply(value.trim()));
        }
        if (new LinkedHashSet<>(parsed).size() != parsed.size()) {
            throw invalid();
        }
        return List.copyOf(parsed);
    }

    private static Map<String, Object> response(StatisticsResult result) {
        Map<String, Object> response = new LinkedHashMap<>();
        response.put("sample_count", result.sampleCount());
        response.put("data_version", result.dataVersion());
        response.put("updated_at", result.updatedAt());
        response.put("calculated_at", result.calculatedAt());
        response.put("method", result.method());
        response.put("query", query(result.query()));
        response.put("groups", result.groups().stream().map(StatisticsController::group).toList());
        response.put("total", result.total());
        response.put("unassigned_count", result.unassignedCount());
        return response;
    }

    private static Map<String, Object> query(StatisticsQuery query) {
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("metric", query.metric().name().toLowerCase(Locale.ROOT));
        result.put(
                "dimensions",
                query.dimensions().stream()
                        .map(dimension -> dimension.name().toLowerCase(Locale.ROOT))
                        .toList());
        if (query.yearFrom() != null) {
            result.put("year_from", query.yearFrom());
        }
        if (query.yearTo() != null) {
            result.put("year_to", query.yearTo());
        }
        if (!query.types().isEmpty()) {
            result.put(
                    "type",
                    query.types().stream()
                            .map(type -> type.name().toLowerCase(Locale.ROOT))
                            .sorted()
                            .toList());
        }
        if (!query.domainIds().isEmpty()) {
            result.put(
                    "domain_id", query.domainIds().stream().map(UUID::toString).sorted().toList());
        }
        if (!query.institutionIds().isEmpty()) {
            result.put(
                    "institution_id",
                    query.institutionIds().stream().map(UUID::toString).sorted().toList());
        }
        if (!query.authorIds().isEmpty()) {
            result.put(
                    "author_id", query.authorIds().stream().map(UUID::toString).sorted().toList());
        }
        result.put("domain_mode", query.domainMode().name().toLowerCase(Locale.ROOT));
        return result;
    }

    private static Map<String, Object> group(StatisticsResult.Group group) {
        Map<String, Object> result = new LinkedHashMap<>();
        result.put(
                "values",
                group.values().stream()
                        .map(
                                value ->
                                        Map.of(
                                                "dimension",
                                                value.dimension().name().toLowerCase(Locale.ROOT),
                                                "key",
                                                value.key(),
                                                "label",
                                                value.label()))
                        .toList());
        result.put("count", group.count());
        result.put("coverage", group.coverage().name().toLowerCase(Locale.ROOT));
        result.put("low_sample", group.lowSample());
        return result;
    }

    private static ApiFailure invalid() {
        return new ApiFailure(INVALID_INPUT, "请求参数或正文无效");
    }
}
