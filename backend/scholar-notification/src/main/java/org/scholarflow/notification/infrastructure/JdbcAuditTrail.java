package org.scholarflow.notification.infrastructure;

import java.util.Objects;
import java.util.UUID;
import org.scholarflow.common.api.AuditTrail;
import org.scholarflow.common.api.AuditWriteException;
import org.scholarflow.common.api.Operator;
import org.springframework.dao.DataAccessException;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

@Transactional(propagation = Propagation.MANDATORY)
class JdbcAuditTrail implements AuditTrail {
    private final JdbcClient jdbc;

    JdbcAuditTrail(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    public void prepareAchievement(Context context) {
        try {
            // 每次同时覆盖人工和系统身份，避免在同一事务切换身份后沿用旧值。
            jdbc.sql(
                            """
                    SELECT set_config('sf.request_id', :request::text, true),
                           set_config('sf.actor_id', coalesce(:actor::text, ''), true),
                           set_config('sf.system_actor', coalesce(:system::text, ''), true),
                           set_config('sf.reason', :reason, true),
                           set_config('sf.batch_id', coalesce(:batch::text, ''), true)
                    """)
                    .param("request", context.request().requestId())
                    .param("actor", human(context))
                    .param("system", system(context))
                    .param("reason", context.reason())
                    .param("batch", context.batchId())
                    .query((rs, row) -> rs.getString(1))
                    .single();
        } catch (DataAccessException failed) {
            throw new AuditWriteException();
        }
    }

    @Override
    public UUID record(Context context, Action action) {
        return append(context, action, null);
    }

    @Override
    public UUID recordChange(Context context, Action action, Change change) {
        if ("achievement".equals(action.objectType())) {
            throw new IllegalArgumentException(
                    "Use prepareAchievement before the database trigger");
        }
        return append(context, action, Objects.requireNonNull(change));
    }

    private UUID append(Context context, Action action, Change change) {
        try {
            UUID log =
                    jdbc.sql(
                                    """
                    INSERT INTO audit_log(request_id,batch_id,object_type,object_id,operator_id,
                        system_actor,action,before_ref,after_ref,reason,algorithm_version)
                    VALUES (:request,:batch,:type,:id,:actor,:system,:action,
                        CASE WHEN :previous::bigint IS NOT NULL THEN jsonb_build_object('version', :previous::bigint) END,
                        CASE WHEN :next::bigint IS NOT NULL THEN jsonb_build_object('version', :next::bigint) END,
                        :reason,:algorithm)
                    RETURNING id
                    """)
                            .param("request", context.request().requestId())
                            .param("batch", context.batchId())
                            .param("type", action.objectType())
                            .param("id", action.objectId())
                            .param("actor", human(context))
                            .param("system", system(context))
                            .param("action", action.action())
                            .param("previous", change == null ? null : change.fromVersion())
                            .param("next", change == null ? null : change.toVersion())
                            .param("reason", context.reason())
                            .param("algorithm", context.algorithmVersion())
                            .query(UUID.class)
                            .single();
            if (change != null) saveHistory(context, action, change, log);
            return log;
        } catch (DataAccessException failed) {
            throw new AuditWriteException();
        }
    }

    private void saveHistory(Context context, Action action, Change change, UUID log) {
        UUID update =
                jdbc.sql(
                                """
                INSERT INTO update_record(entity_type,entity_id,from_version,to_version,audit_id,batch_id,reason)
                VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id
                """)
                        .params(
                                action.objectType(),
                                action.objectId(),
                                change.fromVersion(),
                                change.toVersion(),
                                log,
                                context.batchId(),
                                context.reason())
                        .query(UUID.class)
                        .single();
        for (UUID source : change.sourceIds()) {
            jdbc.sql("INSERT INTO update_source(update_id,record_id) VALUES (?,?)")
                    .params(update, source)
                    .update();
        }
    }

    private static UUID human(Context context) {
        return context.request().operator().orElseThrow() instanceof Operator.Human actor
                ? actor.id()
                : null;
    }

    private static String system(Context context) {
        return context.request().operator().orElseThrow() instanceof Operator.SystemActor actor
                ? actor.name()
                : null;
    }
}
