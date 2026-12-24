package org.scholarflow.worker;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.scholarflow.common.testing.RoleDatabase;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.scheduling.annotation.ScheduledAnnotationBeanPostProcessor;

class WorkerApplicationTest {
    @Test
    void startsWithoutHttpServer(@TempDir Path storage) throws Exception {
        try (RoleDatabase database = new RoleDatabase();
                ConfigurableApplicationContext context =
                        database.start(
                                WorkerApplication.class, storage, RoleDatabase.Role.WORKER)) {
            assertThat(context.isActive()).isTrue();
            assertThat(context.getEnvironment().getProperty("local.server.port")).isNull();
            RoleDatabase.verifyRole(
                    context,
                    "sf_worker_test",
                    "UPDATE index_task SET attempts = 0 WHERE false",
                    "SELECT * FROM account_credential LIMIT 0",
                    "SELECT * FROM claim_attachment LIMIT 0",
                    "SELECT * FROM access_session LIMIT 0",
                    "SELECT decide_claim(null,null,null,null,null,null)",
                    "CREATE TABLE forbidden(id int)");
            assertThat(context.getBeansOfType(ScheduledAnnotationBeanPostProcessor.class))
                    .hasSize(1);
        }
    }
}
