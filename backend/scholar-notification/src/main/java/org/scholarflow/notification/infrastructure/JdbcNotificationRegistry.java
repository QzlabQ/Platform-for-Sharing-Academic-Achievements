package org.scholarflow.notification.infrastructure;

import java.util.Locale;
import java.util.Objects;
import java.util.Set;
import java.util.TreeSet;
import java.util.UUID;
import org.scholarflow.notification.api.NotificationRegistry;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

class JdbcNotificationRegistry implements NotificationRegistry {
    private final JdbcClient jdbc;

    JdbcNotificationRegistry(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    @Transactional(propagation = Propagation.MANDATORY)
    public UUID register(UUID auditId, UUID recipientId, Message message, Set<String> channels) {
        Objects.requireNonNull(auditId);
        Objects.requireNonNull(recipientId);
        var ordered = new TreeSet<>(channels);
        for (String channel : ordered) {
            if (channel.isBlank() || channel.codePointCount(0, channel.length()) > 200) {
                throw new IllegalArgumentException("Invalid notification channel");
            }
        }

        String status = message.status().name().toLowerCase(Locale.ROOT);
        UUID event =
                jdbc.sql(
                                """
                INSERT INTO notification_event(audit_id, recipient_id, target_id, status)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (audit_id, recipient_id, target_id) DO NOTHING
                RETURNING id
                """)
                        .params(auditId, recipientId, message.targetId(), status)
                        .query(UUID.class)
                        .optional()
                        .orElseGet(
                                () ->
                                        existingEvent(
                                                auditId, recipientId, message.targetId(), status));

        for (String channel : ordered) {
            jdbc.sql(
                            """
                    INSERT INTO delivery_attempt(event_id, channel, attempt_no, state)
                    VALUES (?, ?, 1, 'pending')
                    ON CONFLICT (event_id, channel, attempt_no) DO NOTHING
                    """)
                    .params(event, channel)
                    .update();
        }
        return event;
    }

    // decide_claim 已写入站内事件。并发插入等待完成后用新语句读取已提交的事件。
    private UUID existingEvent(UUID auditId, UUID recipientId, UUID targetId, String status) {
        return jdbc.sql(
                        """
                SELECT id FROM notification_event
                WHERE audit_id=? AND recipient_id=? AND target_id=? AND status=?
                """)
                .params(auditId, recipientId, targetId, status)
                .query(UUID.class)
                .optional()
                .orElseThrow(() -> new IllegalStateException("Notification status conflict"));
    }
}
