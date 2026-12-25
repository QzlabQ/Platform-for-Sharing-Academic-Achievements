package org.scholarflow.auth.config;

import javax.sql.DataSource;
import org.scholarflow.auth.api.Accounts;
import org.scholarflow.auth.application.AccountService;
import org.scholarflow.auth.infrastructure.Argon2Passwords;
import org.scholarflow.auth.infrastructure.JdbcAccountStore;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

@Configuration(proxyBeanMethods = false)
public class AccountConfiguration {
    @Bean
    Accounts accounts(DataSource dataSource, PlatformTransactionManager transactionManager) {
        return new AccountService(
                new JdbcAccountStore(JdbcClient.create(dataSource)),
                new Argon2Passwords(),
                new TransactionTemplate(transactionManager));
    }
}
