package org.scholarflow.processing.api;

import java.util.HashSet;
import java.util.List;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;

/** 携带原始字段的清洗批次；原始行在清洗前可能缺少标题或有效出处，因此与已校验的 ProcessingBatch 分开。 */
public record CleaningBatch(UUID taskId, UUID batchId, String ruleVersion, List<CleaningRow> rows) {
    public CleaningBatch {
        Objects.requireNonNull(taskId, "taskId");
        Objects.requireNonNull(batchId, "batchId");
        Text.require(ruleVersion, "ruleVersion", 200);
        Objects.requireNonNull(rows, "rows");
        rows = List.copyOf(rows);
        if (rows.isEmpty() || rows.size() > 100) {
            throw new IllegalArgumentException("rows must contain between 1 and 100 entries");
        }
        Set<Integer> rowNumbers = new HashSet<>();
        int previous = 0;
        for (CleaningRow row : rows) {
            if (row.rowNo() <= previous || !rowNumbers.add(row.rowNo())) {
                throw new IllegalArgumentException("rows must have distinct ascending row numbers");
            }
            previous = row.rowNo();
        }
    }
}
