package org.scholarflow.web;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.nio.file.Path;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.scholarflow.common.testing.RoleDatabase;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

class TransactionIT {
    // T-20：后台连接只能读到和操作记录一起提交的变更。
    @Test
    void auditFailureRollsBackBusinessChange(@TempDir Path storage) throws Exception {
        try (var database = new RoleDatabase();
                var app = database.start(WebApplication.class, storage, RoleDatabase.Role.WEB);
                var worker = database.openConnection(RoleDatabase.Role.WORKER);
                var query = worker.prepareStatement("SELECT name FROM institution WHERE id=?")) {
            var web = app.getBean(JdbcClient.class);
            var tx = new TransactionTemplate(app.getBean(PlatformTransactionManager.class));
            var id = UUID.randomUUID();
            query.setObject(1, id);
            tx.executeWithoutResult(
                    status -> {
                        web.sql("INSERT INTO institution(id,name) VALUES (?,'original')")
                                .param(id)
                                .update();
                        web.sql(
                                        """
                                INSERT INTO audit_log(request_id,object_type,object_id,system_actor,action,reason)
                                VALUES (gen_random_uuid(),'institution',?,'test','create','fixture')
                                """)
                                .param(id)
                                .update();
                    });
            assertThatThrownBy(
                            () ->
                                    tx.executeWithoutResult(
                                            status -> editWithUnknownOperator(web, id)))
                    .isInstanceOf(DataIntegrityViolationException.class);
            try (var rows = query.executeQuery()) {
                assertThat(rows.next()).isTrue();
                assertThat(rows.getString(1)).isEqualTo("original");
            }
            assertThat(
                            web.sql("SELECT action FROM audit_log WHERE object_id=?")
                                    .param(id)
                                    .query(String.class)
                                    .list())
                    .containsExactly("create");
        }
    }

    private static void editWithUnknownOperator(JdbcClient web, UUID id) {
        int changed =
                web.sql("UPDATE institution SET name='changed' WHERE id=?").param(id).update();
        assertThat(changed).isOne();
        // 操作人不存在，触发审计表外键约束。
        web.sql(
                        """
                INSERT INTO audit_log(request_id,object_type,object_id,operator_id,action,reason)
                VALUES (gen_random_uuid(),'institution',?,gen_random_uuid(),'edit','fixture')
                """)
                .param(id)
                .update();
    }
}
