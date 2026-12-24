package org.scholarflow.web;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.scholarflow.common.testing.RoleDatabase;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.scheduling.annotation.ScheduledAnnotationBeanPostProcessor;

class WebApplicationTest {
    @Test
    void startsHttpOnLoopback(@TempDir Path storage) throws Exception {
        try (RoleDatabase database = new RoleDatabase();
                ConfigurableApplicationContext context =
                        database.start(WebApplication.class, storage, RoleDatabase.Role.WEB)) {
            assertThat(context.isActive()).isTrue();
            assertThat(context.getEnvironment().getProperty("server.address"))
                    .isEqualTo("127.0.0.1");
            assertThat(context.getEnvironment().getProperty("local.server.port", Integer.class))
                    .isPositive();
            RoleDatabase.verifyRole(
                    context,
                    "sf_web_test",
                    "SELECT password_hash FROM account_credential LIMIT 0",
                    "UPDATE collection_task SET checkpoint = NULL WHERE false",
                    "UPDATE index_task SET attempts = 0 WHERE false",
                    "SELECT confirm_batch(null,null,null,null)",
                    "CREATE TABLE forbidden(id int)");
            assertThat(context.getBeansOfType(ScheduledAnnotationBeanPostProcessor.class))
                    .isEmpty();
        }
    }
}
