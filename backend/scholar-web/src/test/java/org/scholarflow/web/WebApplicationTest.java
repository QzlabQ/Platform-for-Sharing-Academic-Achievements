package org.scholarflow.web;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.boot.SpringApplication;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.scheduling.annotation.ScheduledAnnotationBeanPostProcessor;

class WebApplicationTest {
    @Test
    void startsHttpOnLoopback() {
        try (ConfigurableApplicationContext context =
                SpringApplication.run(
                        WebApplication.class, "--spring.profiles.active=test", "--server.port=0")) {
            assertThat(context.isActive()).isTrue();
            assertThat(context.getEnvironment().getProperty("server.address"))
                    .isEqualTo("127.0.0.1");
            assertThat(context.getEnvironment().getProperty("local.server.port", Integer.class))
                    .isPositive();
            assertThat(context.getEnvironment().getProperty("spring.datasource.username"))
                    .isEqualTo("sf_web_test");
            assertThat(context.getBeansOfType(ScheduledAnnotationBeanPostProcessor.class))
                    .isEmpty();
        }
    }
}
