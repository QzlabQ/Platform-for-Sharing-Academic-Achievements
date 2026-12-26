package org.scholarflow.collection.api;

import java.util.function.BooleanSupplier;

/** 由采集流程实现。每次访问和开始批次前检查执行权，全部批次与同步完成后才正常返回。 */
@FunctionalInterface
public interface CollectionRunner {
    void run(TaskLeases.Lease lease, BooleanSupplier active) throws InterruptedException;
}
