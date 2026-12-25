package org.scholarflow.common.api;

import java.util.Objects;
import java.util.Set;
import java.util.UUID;

/** 仅由已授权的业务服务使用。理由用业务代码和可选的受限依据编号表示，不接收证明正文。 */
public interface AuditTrail {
    record Context(
            RequestContext request,
            String reasonCode,
            UUID evidenceId,
            UUID batchId,
            String algorithmVersion) {
        public Context {
            Operator actor =
                    request.operator().orElseThrow(() -> new IllegalArgumentException("operator"));
            if (actor instanceof Operator.SystemActor system) requireCode(system.name());
            requireCode(reasonCode);
            if (algorithmVersion != null) requireCode(algorithmVersion);
        }

        public String reason() {
            return evidenceId == null ? reasonCode : reasonCode + ":" + evidenceId;
        }
    }

    record Action(String objectType, UUID objectId, String action) {
        public Action {
            requireCode(objectType);
            Objects.requireNonNull(objectId);
            requireCode(action);
        }
    }

    record Change(Long fromVersion, long toVersion, Set<UUID> sourceIds) {
        public Change {
            if (toVersion < 1
                    || (fromVersion == null
                            ? toVersion != 1
                            : fromVersion < 1 || fromVersion != toVersion - 1)) {
                throw new IllegalArgumentException("version");
            }
            sourceIds = Set.copyOf(sourceIds);
        }
    }

    /** 仅为数据库自动记账的成果写入设置本事务的上下文。 */
    void prepareAchievement(Context context);

    /** 单独记录不推进正式版本的业务动作，返回操作记录编号。 */
    UUID record(Context context, Action action);

    /** 同时追加操作记录、版本历史与原件依据，返回操作记录编号。 */
    UUID recordChange(Context context, Action action, Change change);

    private static void requireCode(String code) {
        if (code == null
                || !code.matches("[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,199}")
                || code.replaceAll("[_.-]", "").matches(".*[0-9]{7,}.*")) {
            throw new IllegalArgumentException("audit code");
        }
    }
}
