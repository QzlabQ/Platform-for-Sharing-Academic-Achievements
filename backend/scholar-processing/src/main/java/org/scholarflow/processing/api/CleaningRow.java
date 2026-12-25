package org.scholarflow.processing.api;

import java.util.Objects;
import org.scholarflow.common.api.ObjectReference;

/** 单行原始输入及其可追溯的原件引用。 */
public record CleaningRow(int rowNo, ObjectReference rawRecordRef, RawRecord record) {
    public CleaningRow {
        if (rowNo <= 0) {
            throw new IllegalArgumentException("rowNo must be positive");
        }
        Objects.requireNonNull(rawRecordRef, "rawRecordRef");
        if (rawRecordRef.area() != ObjectReference.Area.SOURCE) {
            throw new IllegalArgumentException("rawRecordRef must use the SOURCE area");
        }
        Objects.requireNonNull(record, "record");
    }
}
