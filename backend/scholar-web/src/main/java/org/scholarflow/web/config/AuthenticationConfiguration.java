package org.scholarflow.web.config;

import org.scholarflow.auth.config.AccountConfiguration;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Import;

@Configuration(proxyBeanMethods = false)
@Import(AccountConfiguration.class)
class AuthenticationConfiguration {}
