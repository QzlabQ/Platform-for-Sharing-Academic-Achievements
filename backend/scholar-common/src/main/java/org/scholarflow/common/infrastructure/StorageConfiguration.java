package org.scholarflow.common.infrastructure;

import com.obs.services.EcsObsCredentialsProvider;
import com.obs.services.ObsClient;
import com.obs.services.ObsConfiguration;
import com.obs.services.model.AuthTypeEnum;
import java.io.IOException;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import org.scholarflow.common.api.ObjectReference.Area;
import org.scholarflow.common.api.ObjectStorage;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.env.Environment;

/** 启动模块显式选择存储区域，不从请求或可修改的角色变量推导权限。 */
public final class StorageConfiguration {
    private StorageConfiguration() {}

    @Configuration(proxyBeanMethods = false)
    public static class Source {
        @Bean
        ObjectStorage sourceStorage(Environment environment) throws IOException {
            return create(environment, Area.SOURCE);
        }
    }

    @Configuration(proxyBeanMethods = false)
    public static class Proof {
        @Bean
        ObjectStorage proofStorage(Environment environment) throws IOException {
            return create(environment, Area.PROOF);
        }
    }

    static ObjectStorage create(Environment env, Area area) throws IOException {
        String type = env.getRequiredProperty("scholarflow.storage.type");
        if (env.matchesProfiles("demo")) {
            if (!type.equals("obs") || env.matchesProfiles("test", "local")) {
                throw new IllegalStateException("SF_STORAGE_TYPE");
            }
            String source = bucket(env, "SF_OBS_SOURCE_BUCKET");
            String selected = source;
            if (area == Area.PROOF) {
                selected = bucket(env, "SF_OBS_PROOF_BUCKET");
                if (source.equals(selected)) {
                    throw new IllegalStateException("SF_OBS_PROOF_BUCKET");
                }
            }
            var config = configuration(env.getProperty("SF_OBS_ENDPOINT", ""));
            requireVersioningDisabled(env);
            return new HuaweiObsStorage(
                    () -> new ObsClient(new EcsObsCredentialsProvider(0), config), area, selected);
        }
        if (!type.equals("local") || !env.matchesProfiles("local", "test")) {
            throw new IllegalStateException("SF_STORAGE_TYPE");
        }
        String value = env.getRequiredProperty("scholarflow.storage.root");
        if (value.isBlank()) {
            throw new IllegalStateException("SF_STORAGE_ROOT");
        }
        Path root = Path.of(value);
        if (!root.isAbsolute()) {
            if (env.matchesProfiles("test")) {
                throw new IllegalStateException("SF_TEST_STORAGE_ROOT");
            }
            Path repo = Path.of("").toAbsolutePath();
            while (repo != null && !Files.isRegularFile(repo.resolve("backend/pom.xml"))) {
                repo = repo.getParent();
            }
            if (repo == null) {
                throw new IllegalStateException("SF_STORAGE_ROOT");
            }
            root = repo.resolve(root).normalize();
        }
        return new LocalObjectStorage(root, area);
    }

    private static String bucket(Environment env, String name) {
        String value = env.getProperty(name, "");
        if (!value.matches("[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]") || value.contains("..")) {
            throw new IllegalStateException(name);
        }
        return value;
    }

    private static void requireVersioningDisabled(Environment env) {
        String configured =
                env.getProperty(
                        "scholarflow.storage.versioning",
                        env.getProperty("SF_OBS_VERSIONING", ""));
        if (!"disabled".equalsIgnoreCase(configured)) {
            throw new IllegalStateException("SF_OBS_VERSIONING");
        }
    }

    private static ObsConfiguration configuration(String endpoint) {
        URI uri;
        try {
            uri = URI.create(endpoint);
        } catch (IllegalArgumentException invalid) {
            throw new IllegalStateException("SF_OBS_ENDPOINT");
        }
        if (!"https".equals(uri.getScheme())
                || uri.getHost() == null
                || uri.getUserInfo() != null
                || uri.getQuery() != null
                || uri.getFragment() != null
                || !(uri.getPath().isEmpty() || uri.getPath().equals("/"))) {
            throw new IllegalStateException("SF_OBS_ENDPOINT");
        }
        ObsConfiguration config = new ObsConfiguration();
        config.setEndPoint(endpoint);
        config.setHttpsOnly(true);
        config.setValidateCertificate(true);
        config.setIsStrictHostnameVerification(true);
        config.setConnectionTimeout(10000);
        config.setSocketTimeout(30000);
        config.setMaxErrorRetry(0);
        config.setAuthTypeNegotiation(false);
        config.setAuthType(AuthTypeEnum.OBS);
        return config;
    }
}
