package org.scholarflow.statistics.api;

/** 公开统计用例的模块入口。 */
public interface StatisticsService {
    StatisticsResult statistics(StatisticsQuery query);
}
