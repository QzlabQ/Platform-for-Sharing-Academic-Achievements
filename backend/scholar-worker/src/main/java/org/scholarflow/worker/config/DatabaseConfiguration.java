package org.scholarflow.worker.config;

import java.util.List;
import org.springframework.beans.factory.SmartInitializingSingleton;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.env.Environment;
import org.springframework.jdbc.core.simple.JdbcClient;

@Configuration(proxyBeanMethods = false)
class DatabaseConfiguration {
    DatabaseConfiguration(Environment environment) {
        if (!environment.matchesProfiles("test")) {
            for (String variable :
                    List.of(
                            "SF_DB_HOST",
                            "SF_DB_PORT",
                            "SF_DB_NAME",
                            "SF_DB_SCHEMA",
                            "SF_DB_WORKER_USER",
                            "SF_DB_WORKER_PASSWORD",
                            "SF_SEARCH_URL")) {
                // 演示环境先开通网站和数据库，检索集群单独接入。
                if (variable.equals("SF_SEARCH_URL") && environment.matchesProfiles("demo")) {
                    continue;
                }
                if (environment.getProperty(variable, "").isBlank()) {
                    throw new IllegalStateException(variable);
                }
            }
        }
    }

    @Bean
    SmartInitializingSingleton checkDatabaseRole(JdbcClient jdbc) {
        return () -> {
            // 启动时核实当前连接的实际权限，避免误用迁移账号或另一进程的凭据。
            boolean allowed =
                    jdbc.sql(
                                    """
                SELECT NOT rolsuper AND NOT rolcreaterole AND NOT rolcreatedb
                    AND NOT rolbypassrls
                    AND NOT has_database_privilege(current_database(), 'CREATE')
                    AND NOT has_schema_privilege('scholar', 'CREATE')
                    AND has_table_privilege('scholar.index_task', 'UPDATE')
                    AND NOT has_table_privilege('scholar.account_credential', 'SELECT')
                    AND NOT has_table_privilege('scholar.claim_attachment', 'SELECT')
                FROM pg_roles WHERE rolname = current_user
                """)
                            .query(Boolean.class)
                            .single();
            if (!allowed) {
                throw new IllegalStateException("SF_DB_WORKER_USER");
            }
        };
    }
}
