package org.scholarflow.worker.config;

import org.scholarflow.common.infrastructure.StorageConfiguration;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Import;

@Configuration(proxyBeanMethods = false)
@Import(StorageConfiguration.Source.class)
class StorageConfig {}
