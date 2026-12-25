package org.scholarflow.web.infrastructure;

import java.util.Optional;
import java.util.UUID;
import org.scholarflow.web.application.ReceiptStore;
import org.scholarflow.web.application.WriteReceipts.Conflict;
import org.scholarflow.web.application.WriteReceipts.Request;
import org.scholarflow.web.application.WriteReceipts.Result;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

@Repository
class JdbcReceipts implements ReceiptStore {

    private final JdbcClient jdbc;

    JdbcReceipts(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    // 重复请求不等待其他事务提交。完整主键仍用于读取和写入，锁碰撞只会提示稍后重试。
    @Override
    public boolean tryLock(String businessKey) {
        return jdbc.sql("SELECT pg_try_advisory_xact_lock(hashtextextended(?,0))")
                .param(businessKey)
                .query(Boolean.class)
                .single();
    }

    @Override
    public Optional<Entry> find(String principal, Request request) {
        return jdbc.sql(
                        """
                SELECT request_digest,result_code,result_ref,completed_at FROM request_receipt
                WHERE principal=? AND operation=? AND request_key=?
                """)
                .params(principal, request.operation(), request.key())
                .query(
                        (rs, n) -> {
                            if (rs.getObject("completed_at") == null)
                                throw new Conflict("请求正在办理，请稍后查询");
                            return new Entry(
                                    rs.getString("request_digest"),
                                    new Result(
                                            rs.getInt("result_code"),
                                            UUID.fromString(rs.getString("result_ref"))));
                        })
                .optional();
    }

    @Override
    public void begin(String principal, Request request, String digest) {
        jdbc.sql(
                        """
                INSERT INTO request_receipt(principal,operation,request_key,request_digest,request_id)
                VALUES (?,?,?,?,?)
                """)
                .params(principal, request.operation(), request.key(), digest, request.requestId())
                .update();
    }

    @Override
    public void finish(String principal, Request request, Result result) {
        int changed =
                jdbc.sql(
                                """
                UPDATE request_receipt SET result_code=?,result_ref=?,completed_at=clock_timestamp()
                WHERE principal=? AND operation=? AND request_key=? AND completed_at IS NULL
                """)
                        .params(
                                result.status(),
                                result.reference().toString(),
                                principal,
                                request.operation(),
                                request.key())
                        .update();
        if (changed != 1) throw new IllegalStateException("Incomplete receipt");
    }
}
