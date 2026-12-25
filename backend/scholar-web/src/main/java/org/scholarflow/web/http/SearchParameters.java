package org.scholarflow.web.http;

import static org.scholarflow.common.api.ApplicationError.Code.INVALID_INPUT;

import java.util.Arrays;
import java.util.Map;
import java.util.Set;

final class SearchParameters {
    private SearchParameters() {}

    static void validate(Map<String, String[]> params, boolean suggest) {
        Set<String> allowed =
                suggest
                        ? Set.of("q", "entity_type", "limit")
                        : Set.of(
                                "q",
                                "entity_type",
                                "year_from",
                                "year_to",
                                "sort",
                                "type",
                                "domain_id",
                                "institution_id",
                                "author_id",
                                "page",
                                "page_size",
                                "snapshot_token");
        if (!allowed.containsAll(params.keySet()) || (suggest && !params.containsKey("q")))
            throw invalid();
        for (var entry : params.entrySet()) {
            var name = entry.getKey();
            var values = entry.getValue();
            boolean list =
                    Set.of("type", "domain_id", "institution_id", "author_id").contains(name);
            if (values.length == 0
                    || (!list && values.length != 1)
                    || Arrays.stream(values).distinct().count() != values.length) throw invalid();
            for (String value : values) {
                boolean valid =
                        switch (name) {
                            case "q" ->
                                    (!suggest || !value.isEmpty())
                                            && value.codePointCount(0, value.length()) <= 200;
                            case "type" ->
                                    Set.of("paper", "patent", "project", "award").contains(value);
                            case "entity_type" ->
                                    Set.of("achievement", "scholar", "institution").contains(value);
                            case "sort" -> Set.of("relevance", "year_desc").contains(value);
                            case "page" ->
                                    number(value, 1, Integer.MAX_VALUE) == 1
                                            || params.containsKey("snapshot_token");
                            case "page_size", "limit" -> number(value, 1, 100) > 0;
                            case "year_from", "year_to" -> number(value, 1800, 9999) > 0;
                            default -> ApiFilter.uuid(value);
                        };
                if (!valid) throw invalid();
            }
        }
        if (params.containsKey("year_from")
                && params.containsKey("year_to")
                && Integer.parseInt(params.get("year_from")[0])
                        > Integer.parseInt(params.get("year_to")[0])) throw invalid();
    }

    private static int number(String text, int min, int max) {
        try {
            int value = Integer.parseInt(text);
            if (value >= min && value <= max) return value;
        } catch (NumberFormatException ignored) {
            // 只返回固定提示，避免回显查询。
        }
        throw invalid();
    }

    private static ApiFailure invalid() {
        return new ApiFailure(INVALID_INPUT, "检索参数缺失或无效");
    }
}
