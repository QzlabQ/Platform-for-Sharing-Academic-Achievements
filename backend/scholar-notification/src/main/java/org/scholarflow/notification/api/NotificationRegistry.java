package org.scholarflow.notification.api;

import java.util.Objects;
import java.util.Set;
import java.util.UUID;

/** 调用方先完成授权和业务决定，再在同一事务内登记通知。 */
public interface NotificationRegistry {
    enum Status {
        SUBMITTED,
        VERIFYING,
        REVIEWING,
        APPROVED,
        REJECTED,
        WITHDRAWN,
        PROCESSING,
        ACCEPTED,
        STOPPED
    }

    /** 渠道消息只含目标编号和状态，不接受正文、联系方式或凭据。 */
    record Message(UUID targetId, Status status) {
        public Message {
            Objects.requireNonNull(targetId);
            Objects.requireNonNull(status);
        }
    }

    /** 返回站内事件编号。空渠道集合只登记站内消息。 */
    UUID register(UUID auditId, UUID recipientId, Message message, Set<String> channels);
}
