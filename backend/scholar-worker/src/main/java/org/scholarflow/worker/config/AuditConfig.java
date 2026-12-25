package org.scholarflow.worker.config;

import org.scholarflow.notification.infrastructure.AuditConfiguration;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Import;

@Configuration(proxyBeanMethods = false)
@Import(AuditConfiguration.class)
class AuditConfig {}
