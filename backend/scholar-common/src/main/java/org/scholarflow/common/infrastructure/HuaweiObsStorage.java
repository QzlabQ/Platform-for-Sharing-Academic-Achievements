package org.scholarflow.common.infrastructure;

import com.obs.services.IObsClient;
import com.obs.services.exception.ObsException;
import com.obs.services.model.AccessControlList;
import com.obs.services.model.ObjectMetadata;
import com.obs.services.model.PutObjectRequest;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.AccessDeniedException;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.Files;
import java.nio.file.NoSuchFileException;
import java.nio.file.Path;
import java.util.function.Supplier;
import org.scholarflow.common.api.ObjectReference;
import org.scholarflow.common.api.ObjectReference.Area;
import org.scholarflow.common.api.ObjectStorage;

final class HuaweiObsStorage implements ObjectStorage, AutoCloseable {
    private final Supplier<IObsClient> factory;
    private IObsClient client;
    private final Area area;
    private final String bucket;

    HuaweiObsStorage(Supplier<IObsClient> factory, Area area, String bucket) {
        this.factory = factory;
        this.area = area;
        this.bucket = bucket;
    }

    // SDK 初始化会访问 ECS 元数据。先验证配置和对象区域，实际读写时才获取委托。
    private synchronized IObsClient client() throws IOException {
        if (client == null) {
            try {
                client = factory.get();
            } catch (RuntimeException failure) {
                throw new IOException("OBS client initialization failed");
            }
        }
        return client;
    }

    private String key(ObjectReference reference) throws IOException {
        if (area != reference.area()) {
            throw new AccessDeniedException("Wrong storage area");
        }
        return reference.key();
    }

    @Override
    public ObjectReference put(String key, InputStream content, String contentType)
            throws IOException {
        ObjectReference reference = new ObjectReference(area, key);
        Path staged = Files.createTempFile("sf-upload-", ".part");
        try {
            try (var output = Files.newOutputStream(staged)) {
                content.transferTo(output);
            }
            var request = new PutObjectRequest(bucket, key, staged.toFile());
            var metadata = new ObjectMetadata();
            metadata.setContentType(contentType);
            metadata.setContentLength(Files.size(staged));
            request.setMetadata(metadata);
            request.setAcl(AccessControlList.REST_CANNED_PRIVATE);
            // SSE-OBS 使用 OBS 托管密钥，不能改用 SSE-KMS。
            request.addUserHeaders("x-obs-server-side-encryption", "AES256");
            request.addUserHeaders("x-obs-forbid-overwrite", "true");
            IObsClient sdk = client();
            checkBucketVersioning(sdk);
            try {
                sdk.putObject(request);
            } catch (ObsException error) {
                if (error.getResponseCode() != 409 && error.getResponseCode() != 412) {
                    throw failure(error);
                }
                // 并发上传或上次响应丢失时核对实际对象。禁止删除或覆盖已提交的版本。
                try (InputStream previous = open(reference);
                        InputStream current = Files.newInputStream(staged)) {
                    if (!sameContent(previous, current)) {
                        throw new FileAlreadyExistsException(
                                "Object key already has different content");
                    }
                }
            }
            return reference;
        } finally {
            Files.deleteIfExists(staged);
        }
    }

    private void checkBucketVersioning(IObsClient sdk) throws IOException {
        // 从未开启多版本的桶返回空配置。开启或暂停后 OBS 会忽略禁止覆盖请求头。
        try {
            var config = sdk.getBucketVersioning(bucket);
            if (config == null || config.getVersioningStatus() != null) {
                throw new IOException("OBS bucket versioning must be disabled");
            }
        } catch (ObsException error) {
            // 查询失败时拒绝写入，409 和 412 也不能当作对象已存在处理。
            throw failure(error);
        }
    }

    private static boolean sameContent(InputStream previous, InputStream current)
            throws IOException {
        byte[] left = new byte[8192];
        byte[] right = new byte[8192];
        while (true) {
            int size = previous.readNBytes(left, 0, left.length);
            if (size != current.readNBytes(right, 0, right.length)
                    || !java.util.Arrays.equals(left, 0, size, right, 0, size)) {
                return false;
            }
            if (size < left.length) {
                return true;
            }
        }
    }

    @Override
    public InputStream open(ObjectReference reference) throws IOException {
        String name = key(reference);
        try {
            return client().getObject(bucket, name).getObjectContent();
        } catch (ObsException error) {
            throw failure(error);
        }
    }

    @Override
    public boolean exists(ObjectReference reference) throws IOException {
        String name = key(reference);
        try {
            client().getObjectMetadata(bucket, name);
            return true;
        } catch (ObsException error) {
            if (missing(error)) {
                return false;
            }
            throw failure(error);
        }
    }

    @Override
    public void delete(ObjectReference reference) throws IOException {
        String name = key(reference);
        try {
            client().deleteObject(bucket, name);
        } catch (ObsException error) {
            if (!missing(error)) {
                throw failure(error);
            }
        }
    }

    @Override
    public synchronized void close() throws IOException {
        if (client != null) {
            client.close();
        }
    }

    private static boolean missing(ObsException error) {
        // 代理和桶也可能返回 404。没有明确的对象错误码时保留失败信号。
        return error.getResponseCode() == 404 && "NoSuchKey".equals(error.getErrorCode());
    }

    private static IOException failure(ObsException error) {
        // SDK 异常可能包含签名、路径和响应正文，不向业务日志传递。
        if (missing(error)) {
            return new NoSuchFileException("OBS object not found");
        }
        if (error.getResponseCode() == 403) {
            return new AccessDeniedException("OBS access denied");
        }
        return new IOException("OBS request failed (HTTP " + error.getResponseCode() + ")");
    }
}
