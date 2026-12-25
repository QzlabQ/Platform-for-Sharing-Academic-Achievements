package org.scholarflow.processing.api;

import java.util.HashSet;
import java.util.List;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import org.scholarflow.common.api.ObjectReference;

/** 采集模块交给处理模块的一批原件位置，原始内容只通过来源引用传递。 */
public record ProcessingBatch(UUID taskId, UUID batchId, String ruleVersion, List<Row> rows) {
    public ProcessingBatch {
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
        for (Row row : rows) {
            if (row.rowNo() <= previous || !rowNumbers.add(row.rowNo())) {
                throw new IllegalArgumentException("rows must have distinct ascending row numbers");
            }
            previous = row.rowNo();
        }
    }

    public record Row(int rowNo, ObjectReference rawRecordRef, SourceMetadata source) {
        public Row {
            if (rowNo <= 0) {
                throw new IllegalArgumentException("rowNo must be positive");
            }
            Objects.requireNonNull(rawRecordRef, "rawRecordRef");
            if (rawRecordRef.area() != ObjectReference.Area.SOURCE) {
                throw new IllegalArgumentException("rawRecordRef must use the SOURCE area");
            }
            Objects.requireNonNull(source, "source");
        }
    }
}
