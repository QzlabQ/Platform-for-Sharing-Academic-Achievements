package org.scholarflow.web.infrastructure;

import java.net.URI;
import java.net.http.HttpClient;
import java.time.Duration;
import java.util.Set;
import org.springframework.boot.health.contributor.Health;
import org.springframework.boot.health.contributor.HealthIndicator;
import org.springframework.boot.health.contributor.Status;
import org.springframework.core.env.Environment;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import tools.jackson.databind.JsonNode;

/** 只用网站查询权限核对三个别名，避免申请集群管理权限。 */
@Component
public final class SearchHealthIndicator implements HealthIndicator {
    private static final Health DEGRADED = Health.status("DEGRADED").build();
    private final RestClient client;
    private Health last;
    private long checkedAt;

    public SearchHealthIndicator(Environment env) {
        String url = env.getProperty("scholarflow.search.url", "");
        if (url.isBlank()) {
            client = null;
            return;
        }
        URI uri = URI.create(url);
        if (uri.getHost() == null
                || uri.getUserInfo() != null
                || uri.getQuery() != null
                || uri.getFragment() != null
                || !("https".equals(uri.getScheme())
                        || (!env.matchesProfiles("demo")
                                && "http".equals(uri.getScheme())
                                && Set.of("127.0.0.1", "localhost").contains(uri.getHost())))) {
            throw new IllegalStateException("SF_SEARCH_URL");
        }
        var factory =
                new JdkClientHttpRequestFactory(
                        HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(1)).build());
        factory.setReadTimeout(Duration.ofSeconds(2));
        var builder = RestClient.builder().requestFactory(factory).baseUrl(url);
        String username = env.getProperty("scholarflow.search.username", "");
        if (!username.isBlank()) {
            builder.defaultHeaders(
                    headers ->
                            headers.setBasicAuth(
                                    username,
                                    env.getRequiredProperty("scholarflow.search.password")));
        }
        client = builder.build();
    }

    public boolean available() {
        return health().getStatus().equals(Status.UP);
    }

    @Override
    public synchronized Health health() {
        if (client == null) return DEGRADED;
        // 合并短时间内的探测。真实查询仍须单独处理请求期间发生的中断。
        if (last == null || System.nanoTime() - checkedAt >= Duration.ofSeconds(2).toNanos()) {
            last = probe();
            checkedAt = System.nanoTime();
        }
        return last;
    }

    private Health probe() {
        try {
            var response =
                    client.get()
                            .uri(
                                    "/sf-achievement,sf-scholar,sf-institution/_search?size=0&track_total_hits=false&allow_partial_search_results=false&filter_path=timed_out,_shards.failed,_shards.successful")
                            .retrieve()
                            .toEntity(JsonNode.class);
            var body = response.getBody();
            if (!response.getStatusCode().is2xxSuccessful()
                    || body == null
                    || body.path("timed_out").asBoolean(true)
                    || body.at("/_shards/failed").asInt(-1) != 0
                    || body.at("/_shards/successful").asInt(0) < 1) {
                return DEGRADED;
            }
            return Health.up().build();
        } catch (RestClientException unavailable) {
            return DEGRADED;
        }
    }
}
