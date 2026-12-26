package org.scholarflow.worker.jobs;

import java.io.DataInputStream;
import org.scholarflow.collection.infrastructure.JdbcTaskLeases;
import org.scholarflow.common.api.AuditTrail;
import org.scholarflow.notification.infrastructure.AuditConfiguration;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

/** 第二个 JVM 使用独立的连接和事务，只从父进程的管道接收隔离库配置。 */
public final class LeaseContender {
    public static void main(String[] args) throws Exception {
        var in = new DataInputStream(System.in);
        var db = new DriverManagerDataSource(in.readUTF(), in.readUTF(), in.readUTF());
        db.setSchema("scholar");
        try (var connection = db.getConnection()) {
            if (!connection.getCatalog().equals("scholarflow_test")) {
                throw new IllegalStateException("Expected test database");
            }
        }
        try (var app = new AnnotationConfigApplicationContext()) {
            var jdbc = JdbcClient.create(db);
            app.registerBean(JdbcClient.class, () -> jdbc);
            app.register(AuditConfiguration.class);
            app.refresh();
            var leases =
                    new JdbcTaskLeases(
                            jdbc,
                            new DataSourceTransactionManager(db),
                            app.getBean(AuditTrail.class),
                            2);
            System.out.println("READY");
            if (in.readBoolean()) {
                System.out.println(leases.claim().isPresent() ? "CLAIMED" : "EMPTY");
            }
        }
    }
}
