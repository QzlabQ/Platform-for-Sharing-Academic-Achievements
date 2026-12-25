package org.scholarflow.worker.config;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import org.springframework.context.annotation.Profile;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/** 仅在调度线程能访问正式库时更新心跳，采集主机不监听 HTTP。 */
@Component
@Profile("demo")
class WorkerHeartbeat {
    private final JdbcClient jdbc;

    WorkerHeartbeat(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    @Scheduled(fixedDelay = 10000)
    void record() throws IOException {
        jdbc.sql("SELECT 1").query(Integer.class).single();
        Files.writeString(
                Path.of(System.getProperty("java.io.tmpdir"), "worker.heartbeat"), "ready");
    }
}
