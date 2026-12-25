package org.scholarflow.web;

import static org.assertj.core.api.Assertions.*;
import static org.scholarflow.notification.api.NotificationRegistry.Status.*;

import java.nio.file.Path;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.io.TempDir;
import org.scholarflow.common.testing.RoleDatabase;
import org.scholarflow.notification.api.NotificationRegistry;
import org.scholarflow.notification.api.NotificationRegistry.Message;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.IllegalTransactionStateException;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class NotificationRegistryTest {
    private final RoleDatabase database = new RoleDatabase();
    private ConfigurableApplicationContext context;
    private JdbcClient jdbc;
    private NotificationRegistry registry;
    private TransactionTemplate tx;
    private UUID recipient;
    private UUID audit;
    private Message message;

    @BeforeAll
    void start(@TempDir Path root) throws Exception {
        context = database.start(WebApplication.class, root, RoleDatabase.Role.WEB);
        jdbc = context.getBean(JdbcClient.class);
        registry = context.getBean(NotificationRegistry.class);
        tx = new TransactionTemplate(context.getBean(PlatformTransactionManager.class));
    }

    @AfterAll
    void stop() {
        try (database) {
            if (context != null) context.close();
        }
    }

    private UUID account() {
        return jdbc.sql(
                        """
                INSERT INTO user_account(login_name, credential_ref, roles)
                VALUES (?, ?, '{researcher}') RETURNING id
                """)
                .params(UUID.randomUUID().toString(), UUID.randomUUID().toString())
                .query(UUID.class)
                .single();
    }

    @BeforeEach
    void prepare() {
        recipient = account();
        message = new Message(UUID.randomUUID(), APPROVED);
        audit =
                jdbc.sql(
                                """
                INSERT INTO audit_log(request_id,object_type,object_id,operator_id,action,reason)
                VALUES (?, 'claim', ?, ?, 'approve', 'verified') RETURNING id
                """)
                        .params(UUID.randomUUID(), message.targetId(), account())
                        .query(UUID.class)
                        .single();
    }

    private UUID register(UUID user, String... channels) {
        return tx.execute(status -> registry.register(audit, user, message, Set.of(channels)));
    }

    // T-10：采集任务重试耗尽，重复登记只通知同一管理员一次。
    @Test
    void stoppedCollectionTaskNotifiesAdministratorOnce() {
        UUID admin =
                jdbc.sql(
                                """
                INSERT INTO user_account(login_name, credential_ref, roles)
                VALUES (?, ?, '{admin}') RETURNING id
                """)
                        .params(UUID.randomUUID().toString(), UUID.randomUUID().toString())
                        .query(UUID.class)
                        .single();
        UUID task = UUID.randomUUID();
        UUID stop =
                jdbc.sql(
                                """
                INSERT INTO audit_log(request_id, object_type, object_id, system_actor, action, reason)
                VALUES (?, 'task', ?, 'worker', 'stop', 'retries_exhausted') RETURNING id
                """)
                        .params(UUID.randomUUID(), task)
                        .query(UUID.class)
                        .single();
        var stopped = new Message(task, STOPPED);
        UUID event = tx.execute(s -> registry.register(stop, admin, stopped, Set.of("email")));
        UUID replay = tx.execute(s -> registry.register(stop, admin, stopped, Set.of("email")));
        assertThat(replay).isEqualTo(event);
        assertThat(
                        jdbc.sql(
                                        """
                SELECT e.status FROM notification_event e JOIN delivery_attempt d ON d.event_id=e.id
                WHERE e.id=? AND e.recipient_id=? AND e.target_id=? AND d.channel='email'
                  AND d.attempt_no=1 AND d.state='pending'
                """)
                                .params(event, admin, task)
                                .query(String.class)
                                .list())
                .containsExactly("stopped");
    }

    @Test
    void reusesDecisionEventAndPreservesDeliveredChannels() throws Exception {
        UUID id =
                jdbc.sql(
                                """
                INSERT INTO notification_event(audit_id,recipient_id,target_id,status)
                VALUES (?, ?, ?, 'approved') RETURNING id
                """)
                        .params(audit, recipient, message.targetId())
                        .query(UUID.class)
                        .single();
        assertThat(register(recipient, "email")).isEqualTo(id);
        try (var worker = database.openConnection(RoleDatabase.Role.WORKER);
                var statement =
                        worker.prepareStatement(
                                """
                        UPDATE delivery_attempt SET state='sent', attempted_at=now()
                        WHERE event_id=? AND channel='email' AND state='pending' AND attempt_no=1
                        """)) {
            statement.setObject(1, id);
            assertThat(statement.executeUpdate()).isOne();
        }
        assertThat(register(recipient, "email", "sms")).isEqualTo(id);
        assertThat(
                        jdbc.sql(
                                        "SELECT channel||':'||state FROM delivery_attempt WHERE event_id=?")
                                .param(id)
                                .query(String.class)
                                .list())
                .containsExactlyInAnyOrder("email:sent", "sms:pending");
        UUID other = register(account());
        assertThat(other).isNotEqualTo(id);
        assertThat(
                        jdbc.sql("SELECT count(*) FROM delivery_attempt WHERE event_id=?")
                                .param(other)
                                .query(Integer.class)
                                .single())
                .isZero();
        assertThatThrownBy(
                        () ->
                                tx.execute(
                                        status ->
                                                registry.register(
                                                        audit,
                                                        recipient,
                                                        new Message(message.targetId(), REJECTED),
                                                        Set.of("other"))))
                .isInstanceOf(IllegalStateException.class);
    }

    @Test
    void requiresCallerTransactionAndRollsBackWithDecision() {
        assertThatThrownBy(() -> registry.register(audit, recipient, message, Set.of()))
                .isInstanceOf(IllegalTransactionStateException.class);
        assertThatThrownBy(
                        () ->
                                tx.executeWithoutResult(
                                        status -> {
                                            jdbc.sql(
                                                            "UPDATE user_account SET enabled=false WHERE id=?")
                                                    .param(recipient)
                                                    .update();
                                            registry.register(
                                                    audit, recipient, message, Set.of("email"));
                                            jdbc.sql("INSERT INTO audit_log(request_id) VALUES (?)")
                                                    .param(UUID.randomUUID())
                                                    .update();
                                        }))
                .isInstanceOf(DataIntegrityViolationException.class);
        assertThat(
                        jdbc.sql("SELECT enabled FROM user_account WHERE id=?")
                                .param(recipient)
                                .query(Boolean.class)
                                .single())
                .isTrue();
        assertThat(
                        jdbc.sql("SELECT count(*) FROM notification_event WHERE audit_id=?")
                                .param(audit)
                                .query(Integer.class)
                                .single())
                .isZero();
    }

    @Test
    void registrationFailureUndoesPreviousBusinessWrites() {
        assertThatThrownBy(
                        () ->
                                tx.executeWithoutResult(
                                        status -> {
                                            jdbc.sql(
                                                            "UPDATE user_account SET enabled=false WHERE id=?")
                                                    .param(recipient)
                                                    .update();
                                            registry.register(
                                                    audit,
                                                    UUID.randomUUID(),
                                                    message,
                                                    Set.of("email"));
                                        }))
                .isInstanceOf(DataIntegrityViolationException.class);
        assertThat(
                        jdbc.sql("SELECT enabled FROM user_account WHERE id=?")
                                .param(recipient)
                                .query(Boolean.class)
                                .single())
                .isTrue();
        assertThatThrownBy(() -> register(recipient, " "))
                .isInstanceOf(IllegalArgumentException.class);
        assertThat(
                        jdbc.sql("SELECT count(*) FROM notification_event WHERE audit_id=?")
                                .param(audit)
                                .query(Integer.class)
                                .single())
                .isZero();
    }

    @Test
    void concurrentRegistrationsReturnOneEventAndOneFirstAttempt() throws Exception {
        try (var executor = Executors.newVirtualThreadPerTaskExecutor()) {
            var entered = new CountDownLatch(1);
            var release = new CountDownLatch(1);
            var first =
                    executor.submit(
                            () ->
                                    tx.execute(
                                            status -> {
                                                UUID id =
                                                        registry.register(
                                                                audit,
                                                                recipient,
                                                                message,
                                                                Set.of("email"));
                                                entered.countDown();
                                                try {
                                                    assertThat(release.await(10, TimeUnit.SECONDS))
                                                            .isTrue();
                                                } catch (InterruptedException interrupted) {
                                                    throw new AssertionError(interrupted);
                                                }
                                                return id;
                                            }));
            assertThat(entered.await(10, TimeUnit.SECONDS)).isTrue();
            var second = executor.submit(() -> register(recipient, "email"));
            try (var worker = database.openConnection(RoleDatabase.Role.WORKER);
                    var query =
                            worker.prepareStatement(
                                    """
                            SELECT count(*) FROM delivery_attempt d JOIN notification_event e ON e.id=d.event_id
                            WHERE e.audit_id=?
                            """)) {
                query.setObject(1, audit);
                try (var rows = query.executeQuery()) {
                    assertThat(rows.next()).isTrue();
                    assertThat(rows.getInt(1)).isZero();
                }
            } finally {
                release.countDown();
            }
            UUID id = first.get(10, TimeUnit.SECONDS);
            assertThat(second.get(10, TimeUnit.SECONDS)).isEqualTo(id);
            assertThat(
                            jdbc.sql("SELECT count(*) FROM delivery_attempt WHERE event_id=?")
                                    .param(id)
                                    .query(Integer.class)
                                    .single())
                    .isOne();
        }
    }
}
