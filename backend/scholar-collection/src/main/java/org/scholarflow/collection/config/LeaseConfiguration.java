package org.scholarflow.collection.config;

import org.scholarflow.collection.api.TaskLeases;
import org.scholarflow.collection.infrastructure.JdbcTaskLeases;
import org.scholarflow.common.api.AuditTrail;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.PlatformTransactionManager;

@Configuration(proxyBeanMethods = false)
public class LeaseConfiguration {
    @Bean
    TaskLeases taskLeases(
            JdbcClient jdbc,
            PlatformTransactionManager manager,
            AuditTrail audit,
            @Value("${scholarflow.collection.max-concurrency:2}") int limit) {
        return new JdbcTaskLeases(jdbc, manager, audit, limit);
    }
}
