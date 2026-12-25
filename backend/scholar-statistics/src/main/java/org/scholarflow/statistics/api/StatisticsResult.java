package org.scholarflow.statistics.api;

import java.time.Instant;
import java.util.List;
import java.util.Objects;

/** 公开统计响应中的业务数据；请求编号和结构头由 HTTP 适配层追加。 */
public record StatisticsResult(
        long dataVersion,
        Instant updatedAt,
        Instant calculatedAt,
        String method,
        int sampleCount,
        int total,
        int unassignedCount,
        StatisticsQuery query,
        List<Group> groups) {
    public StatisticsResult {
        if (dataVersion <= 0) {
            throw new IllegalArgumentException("dataVersion must be positive");
        }
        Objects.requireNonNull(updatedAt, "updatedAt");
        Objects.requireNonNull(calculatedAt, "calculatedAt");
        if (method == null || method.isBlank() || method.length() > 1000) {
            throw new IllegalArgumentException("method must contain 1 to 1000 characters");
        }
        if (sampleCount < 0 || total < 0 || unassignedCount < 0) {
            throw new IllegalArgumentException("counts cannot be negative");
        }
        Objects.requireNonNull(query, "query");
        groups = List.copyOf(Objects.requireNonNull(groups, "groups"));
    }

    public record Group(
            List<DimensionValue> values, Long count, Coverage coverage, boolean lowSample) {
        public Group {
            values = List.copyOf(Objects.requireNonNull(values, "values"));
            if (values.isEmpty() || values.size() > 2) {
                throw new IllegalArgumentException("values must contain one or two dimensions");
            }
            Objects.requireNonNull(coverage, "coverage");
            if (coverage == Coverage.UNKNOWN) {
                if (count != null || lowSample) {
                    throw new IllegalArgumentException(
                            "unknown coverage requires a null count and lowSample=false");
                }
            } else if (count == null || count < 0 || lowSample != (count < 5)) {
                throw new IllegalArgumentException("known coverage requires a consistent count");
            }
        }
    }

    public record DimensionValue(StatisticsQuery.Dimension dimension, String key, String label) {
        public DimensionValue {
            Objects.requireNonNull(dimension, "dimension");
            Text.require(key, "key", 200);
            Text.require(label, "label", 200);
        }
    }

    public enum Coverage {
        KNOWN,
        UNKNOWN
    }
}
