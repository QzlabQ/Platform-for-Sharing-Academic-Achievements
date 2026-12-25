package org.scholarflow.processing.api;

import java.util.List;

/** 对一批原始书目记录执行清洗，返回逐行处理结果。 */
public interface RecordCleaner {
    List<ProcessingResult> clean(CleaningBatch batch);
}
