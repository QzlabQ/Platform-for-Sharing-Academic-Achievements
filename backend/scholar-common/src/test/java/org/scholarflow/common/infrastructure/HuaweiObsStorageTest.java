package org.scholarflow.common.infrastructure;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import com.obs.services.IObsClient;
import com.obs.services.ObsClient;
import com.obs.services.ObsConfiguration;
import com.obs.services.exception.ObsException;
import com.obs.services.model.AccessControlList;
import com.obs.services.model.AuthTypeEnum;
import com.obs.services.model.ObjectMetadata;
import com.obs.services.model.ObsObject;
import com.obs.services.model.PutObjectRequest;
import com.sun.net.httpserver.HttpServer;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.InetSocketAddress;
import java.net.SocketTimeoutException;
import java.nio.file.AccessDeniedException;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.Files;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.Test;
import org.scholarflow.common.api.ObjectReference;
import org.scholarflow.common.api.ObjectReference.Area;
import org.springframework.mock.env.MockEnvironment;

class HuaweiObsStorageTest {
    private final IObsClient client = mock(IObsClient.class);
    private final HuaweiObsStorage storage =
            new HuaweiObsStorage(() -> client, Area.SOURCE, "sources");
    private final ObjectReference reference = new ObjectReference(Area.SOURCE, "batch/1");

    private static ObsException failure(int status) {
        var error = new ObsException("private response");
        error.setResponseCode(status);
        return error;
    }

    private static ObsObject stored() {
        var obj = new ObsObject();
        obj.setObjectContent(new ByteArrayInputStream(new byte[] {1, 2, 3}));
        return obj;
    }

    private static ObsClient loopbackClient(HttpServer server) {
        var config = new ObsConfiguration();
        config.setEndPoint("http://127.0.0.1:" + server.getAddress().getPort());
        config.setPathStyle(true);
        config.setHttpsOnly(false);
        config.setAuthTypeNegotiation(false);
        config.setAuthType(AuthTypeEnum.OBS);
        config.setMaxErrorRetry(0);
        return new ObsClient(UUID.randomUUID().toString(), UUID.randomUUID().toString(), config);
    }

    @Test
    void ambiguousGateway404CannotConfirmAbsenceOrDeletion() throws IOException {
        var server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext(
                "/sources/batch/1",
                exchange -> {
                    try (exchange) {
                        if ("GET".equals(exchange.getRequestMethod())) {
                            exchange.sendResponseHeaders(200, 3);
                            exchange.getResponseBody().write(new byte[] {1, 2, 3});
                        } else {
                            exchange.sendResponseHeaders(404, -1);
                        }
                    }
                });
        server.start();
        try (var adapter =
                new HuaweiObsStorage(() -> loopbackClient(server), Area.SOURCE, "sources")) {
            org.junit.jupiter.api.Assertions.assertAll(
                    () ->
                            assertThatThrownBy(() -> adapter.exists(reference))
                                    .isInstanceOf(IOException.class)
                                    .isNotInstanceOf(java.nio.file.NoSuchFileException.class)
                                    .hasMessageNotContaining(reference.key()),
                    () ->
                            assertThatThrownBy(() -> adapter.delete(reference))
                                    .isInstanceOf(IOException.class)
                                    .isNotInstanceOf(java.nio.file.NoSuchFileException.class)
                                    .hasMessageNotContaining(reference.key()),
                    () -> {
                        try (var content = adapter.open(reference)) {
                            assertThat(content.readAllBytes()).containsExactly(1, 2, 3);
                        }
                    });
        } finally {
            server.stop(0);
        }
    }

    private static ObsException missingKey() {
        var error = failure(404);
        error.setErrorCode("NoSuchKey");
        return error;
    }

    @Test
    void onlyExplicitMissingKeyCountsAsAbsent() throws IOException {
        var bucket = failure(404);
        bucket.setErrorCode("NoSuchBucket");
        when(client.getObjectMetadata("sources", reference.key()))
                .thenThrow(bucket)
                .thenThrow(missingKey());
        assertThatThrownBy(() -> storage.exists(reference))
                .isInstanceOf(IOException.class)
                .isNotInstanceOf(java.nio.file.NoSuchFileException.class);
        assertThat(storage.exists(reference)).isFalse();
        doThrow(bucket).doThrow(missingKey()).when(client).deleteObject("sources", reference.key());
        assertThatThrownBy(() -> storage.delete(reference)).isInstanceOf(IOException.class);
        storage.delete(reference);
    }

    @Test
    void sdkSendsProtectionHeadersAndBytesToLoopback() throws IOException {
        var server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        var received = new AtomicReference<byte[]>();
        var encryption = new AtomicReference<String>();
        var noOverwrite = new AtomicReference<String>();
        server.createContext(
                "/sources/batch/1",
                exchange -> {
                    try (exchange) {
                        var headers = exchange.getRequestHeaders();
                        encryption.set(headers.getFirst("x-obs-server-side-encryption"));
                        noOverwrite.set(headers.getFirst("x-obs-forbid-overwrite"));
                        received.set(exchange.getRequestBody().readAllBytes());
                        exchange.sendResponseHeaders(200, -1);
                    }
                });
        server.start();
        try {
            var sdk = loopbackClient(server);
            try (var adapter = new HuaweiObsStorage(() -> sdk, Area.SOURCE, "sources")) {
                adapter.put(reference.key(), stored().getObjectContent(), "text/csv");
            }
            assertThat(received.get()).containsExactly(1, 2, 3);
            assertThat(encryption.get()).isEqualTo("AES256");
            assertThat(noOverwrite.get()).isEqualTo("true");
        } finally {
            server.stop(0);
        }
    }

    @Test
    void sendsPrivateEncryptedObjectsAndClosesClient() throws IOException {
        when(client.putObject(any(PutObjectRequest.class)))
                .thenAnswer(
                        call -> {
                            PutObjectRequest request = call.getArgument(0);
                            assertThat(request.getBucketName()).isEqualTo("sources");
                            assertThat(request.getObjectKey()).isEqualTo(reference.key());
                            assertThat(request.getMetadata().getContentType())
                                    .isEqualTo("text/csv");
                            assertThat(request.getMetadata().getContentLength()).isEqualTo(3);
                            assertThat(request.getAcl())
                                    .isSameAs(AccessControlList.REST_CANNED_PRIVATE);
                            assertThat(request.getSseKmsHeader()).isNull();
                            assertThat(request.getUserHeaders())
                                    .containsEntry("x-obs-server-side-encryption", "AES256");
                            assertThat(request.getUserHeaders())
                                    .containsEntry("x-obs-forbid-overwrite", "true");
                            assertThat(Files.readAllBytes(request.getFile().toPath()))
                                    .containsExactly(1, 2, 3);
                            return null;
                        });
        when(client.getObjectMetadata("sources", reference.key()))
                .thenReturn(new ObjectMetadata())
                .thenThrow(missingKey());
        when(client.getObject("sources", reference.key())).thenReturn(stored());
        try (storage) {
            assertThat(storage.put(reference.key(), stored().getObjectContent(), "text/csv"))
                    .isEqualTo(reference);
            assertThat(storage.exists(reference)).isTrue();
            try (var content = storage.open(reference)) {
                assertThat(content.readAllBytes()).containsExactly(1, 2, 3);
            }
            storage.delete(reference);
            verify(client).deleteObject("sources", reference.key());
            assertThat(storage.exists(reference)).isFalse();
        }
        verify(client).close();
    }

    @Test
    void initializationCanRetryWithoutExposingCredentials() throws IOException {
        var attempts = new java.util.concurrent.atomic.AtomicInteger();
        try (var lazy =
                new HuaweiObsStorage(
                        () -> {
                            if (attempts.getAndIncrement() == 0) {
                                throw new IllegalStateException("private");
                            }
                            return client;
                        },
                        Area.SOURCE,
                        "sources")) {
            assertThatThrownBy(() -> lazy.open(new ObjectReference(Area.PROOF, "key")))
                    .isInstanceOf(AccessDeniedException.class);
            assertThat(attempts.get()).isZero();
            assertThatThrownBy(() -> lazy.exists(reference))
                    .isInstanceOf(IOException.class)
                    .hasMessageNotContaining("private")
                    .hasNoCause();
            assertThat(lazy.exists(reference)).isTrue();
            assertThat(lazy.exists(reference)).isTrue();
            assertThat(attempts.get()).isEqualTo(2);
        }
        verify(client).close();
    }

    @Test
    void crossAreaAccessNeverCallsClient() {
        var proof = new ObjectReference(Area.PROOF, reference.key());
        assertThatThrownBy(() -> storage.exists(proof)).isInstanceOf(AccessDeniedException.class);
        assertThatThrownBy(() -> storage.open(proof)).isInstanceOf(AccessDeniedException.class);
        assertThatThrownBy(() -> storage.delete(proof)).isInstanceOf(AccessDeniedException.class);
        verifyNoInteractions(client);
    }

    @Test
    void checksDuplicateContentBeforeReuse() throws IOException {
        when(client.putObject(any(PutObjectRequest.class))).thenThrow(failure(409));
        when(client.getObject("sources", reference.key())).thenAnswer(call -> stored());
        assertThat(storage.put(reference.key(), stored().getObjectContent(), "text/csv"))
                .isEqualTo(reference);
        assertThatThrownBy(
                        () ->
                                storage.put(
                                        reference.key(), InputStream.nullInputStream(), "text/csv"))
                .isInstanceOf(FileAlreadyExistsException.class);
        verify(client, never()).deleteObject("sources", reference.key());
    }

    @Test
    void timeoutDoesNotDeleteUnconfirmedUploadAndErrorsStayRedacted() {
        when(client.putObject(any(PutObjectRequest.class)))
                .thenThrow(new ObsException("private response", new SocketTimeoutException()));
        assertThatThrownBy(
                        () ->
                                storage.put(
                                        reference.key(), InputStream.nullInputStream(), "text/csv"))
                .isInstanceOf(IOException.class)
                .hasMessageNotContaining("private")
                .hasNoCause();
        verify(client, never()).deleteObject("sources", reference.key());
        when(client.deleteObject("sources", reference.key())).thenThrow(failure(503));
        assertThatThrownBy(() -> storage.delete(reference))
                .isInstanceOf(IOException.class)
                .hasMessageContaining("503");
        when(client.getObjectMetadata("sources", reference.key())).thenThrow(failure(403));
        assertThatThrownBy(() -> storage.exists(reference))
                .isInstanceOf(AccessDeniedException.class);
    }

    @Test
    void rejectsSharedBucketAndPlaintextEndpointBeforeClientCreation() {
        MockEnvironment env =
                new MockEnvironment()
                        .withProperty("scholarflow.storage.type", "obs")
                        .withProperty("SF_OBS_SOURCE_BUCKET", "sources")
                        .withProperty("SF_OBS_PROOF_BUCKET", "sources")
                        .withProperty("SF_OBS_VERSIONING", "disabled")
                        .withProperty("SF_OBS_ENDPOINT", "http://example.invalid");
        env.setActiveProfiles("demo");
        assertThatThrownBy(() -> StorageConfiguration.create(env, Area.PROOF))
                .hasMessage("SF_OBS_PROOF_BUCKET");
        assertThatThrownBy(() -> StorageConfiguration.create(env, Area.SOURCE))
                .hasMessage("SF_OBS_ENDPOINT");
    }

    @Test
    void rejectsObsVersioningUnlessExplicitlyDisabled() {
        var env =
                new MockEnvironment()
                        .withProperty("scholarflow.storage.type", "obs")
                        .withProperty("SF_OBS_SOURCE_BUCKET", "sources")
                        .withProperty("SF_OBS_PROOF_BUCKET", "proofs")
                        .withProperty("SF_OBS_ENDPOINT", "https://obs.example.invalid")
                        .withProperty("SF_OBS_VERSIONING", "enabled");
        env.setActiveProfiles("demo");
        assertThatThrownBy(() -> StorageConfiguration.create(env, Area.SOURCE))
                .hasMessage("SF_OBS_VERSIONING");
    }
}
