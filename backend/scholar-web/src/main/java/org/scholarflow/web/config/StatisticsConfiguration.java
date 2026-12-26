package org.scholarflow.web.config;

import java.time.Clock;
import javax.sql.DataSource;
import org.scholarflow.statistics.api.StatisticsService;
import org.scholarflow.statistics.application.PublicStatisticsService;
import org.scholarflow.statistics.application.StatisticsRepository;
import org.scholarflow.statistics.infrastructure.JdbcStatisticsRepository;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.transaction.PlatformTransactionManager;

@Configuration(proxyBeanMethods = false)
class StatisticsConfiguration {
    @Bean
    Clock statisticsClock() {
        return Clock.systemUTC();
    }

    @Bean
    StatisticsRepository statisticsRepository(
            DataSource dataSource, PlatformTransactionManager transactionManager) {
        return new JdbcStatisticsRepository(dataSource, transactionManager);
    }

    @Bean
    StatisticsService statisticsService(StatisticsRepository repository, Clock statisticsClock) {
        return new PublicStatisticsService(repository, statisticsClock);
    }
}
