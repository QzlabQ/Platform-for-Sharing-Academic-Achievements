package org.scholarflow.notification.infrastructure;

import org.scholarflow.notification.api.NotificationRegistry;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.simple.JdbcClient;

@Configuration(proxyBeanMethods = false)
public class NotificationConfiguration {
    @Bean
    NotificationRegistry notificationRegistry(JdbcClient jdbc) {
        return new JdbcNotificationRegistry(jdbc);
    }
}
