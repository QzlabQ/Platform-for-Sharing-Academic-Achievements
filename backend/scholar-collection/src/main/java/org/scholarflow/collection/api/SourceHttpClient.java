package org.scholarflow.collection.api;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.Objects;

/** 限流许可与 HTTP 超时共用的读取入口。来源地址须由读取程序按许可核实。 */
public final class SourceHttpClient {
    public sealed interface Result permits Response, Wait, Stopped {}

    public record Response(HttpResponse<byte[]> value) implements Result {}

    public record Wait(Instant until) implements Result {}

    public record Stopped() implements Result {}

    private final SourceRequests requests;
    private final HttpClient client;

    public SourceHttpClient(SourceRequests requests) {
        this(
                requests,
                HttpClient.newBuilder()
                        .connectTimeout(Duration.ofSeconds(10))
                        .followRedirects(HttpClient.Redirect.NEVER)
                        .build());
    }

    SourceHttpClient(SourceRequests requests, HttpClient client) {
        this.requests = Objects.requireNonNull(requests);
        this.client = Objects.requireNonNull(client);
    }

    public Result get(TaskLeases.Lease lease, URI uri) throws InterruptedException {
        return get(lease, uri, Map.of("Accept", "application/json"));
    }

    public Result get(TaskLeases.Lease lease, URI uri, Map<String, String> headers)
            throws InterruptedException {
        SourceRequests.Decision decision = requests.beforeRequest(lease);
        if (decision instanceof SourceRequests.WaitUntil wait) return new Wait(wait.at());
        if (decision instanceof SourceRequests.Stop) return new Stopped();
        HttpRequest.Builder builder =
                HttpRequest.newBuilder(uri).timeout(Duration.ofSeconds(30)).GET();
        headers.forEach(builder::header);
        HttpRequest request = builder.build();
        try {
            HttpResponse<byte[]> response =
                    client.send(
                            request,
                            info ->
                                    info.statusCode() >= 400
                                            ? HttpResponse.BodySubscribers.replacing(new byte[0])
                                            : HttpResponse.BodySubscribers.ofByteArray());
            String retryAfter = response.headers().firstValue("Retry-After").orElse(null);
            if (response.statusCode() == 429) {
                throw new CollectionFailure(
                        new TaskLeases.Failure(TaskLeases.FailureKind.RATE_LIMITED, retryAfter));
            }
            if (response.statusCode() >= 500 && response.statusCode() <= 599) {
                throw new CollectionFailure(
                        new TaskLeases.Failure(
                                TaskLeases.FailureKind.TEMPORARY_SERVER, retryAfter));
            }
            if (response.statusCode() == 401 || response.statusCode() == 403) {
                throw new CollectionFailure(
                        new TaskLeases.Failure(TaskLeases.FailureKind.AUTHENTICATION, null));
            }
            return new Response(response);
        } catch (IOException error) {
            throw new CollectionFailure(
                    new TaskLeases.Failure(TaskLeases.FailureKind.NETWORK, null));
        }
    }
}
