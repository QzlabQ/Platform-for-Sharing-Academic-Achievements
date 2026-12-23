package org.scholarflow.worker;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.boot.SpringApplication;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.scheduling.annotation.ScheduledAnnotationBeanPostProcessor;

class WorkerApplicationTest {
    @Test
    void startsWithoutHttpServer() {
        try (ConfigurableApplicationContext context =
                SpringApplication.run(
                        WorkerApplication.class,
                        "--spring.profiles.active=test",
                        "--server.port=0")) {
            assertThat(context.isActive()).isTrue();
            assertThat(context.getEnvironment().getProperty("local.server.port")).isNull();
            assertThat(context.getEnvironment().getProperty("spring.datasource.username"))
                    .isEqualTo("sf_worker_test");
            assertThat(context.getBeansOfType(ScheduledAnnotationBeanPostProcessor.class))
                    .hasSize(1);
        }
    }
}
