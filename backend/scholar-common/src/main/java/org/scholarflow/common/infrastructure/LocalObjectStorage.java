package org.scholarflow.common.infrastructure;

import static java.nio.file.LinkOption.NOFOLLOW_LINKS;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.AccessDeniedException;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.Files;
import java.nio.file.NoSuchFileException;
import java.nio.file.Path;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import org.scholarflow.common.api.ObjectReference;
import org.scholarflow.common.api.ObjectReference.Area;
import org.scholarflow.common.api.ObjectStorage;

final class LocalObjectStorage implements ObjectStorage {
    private final Area area;
    private final Path directory;

    LocalObjectStorage(Path root, Area area) throws IOException {
        this.area = area;
        directory =
                Files.createDirectories(root)
                        .toRealPath()
                        .resolve(area == Area.SOURCE ? "source" : "proof");
        Files.createDirectories(directory);
        checkDirectory();
    }

    private void checkDirectory() throws IOException {
        if (!Files.isDirectory(directory, NOFOLLOW_LINKS)) {
            throw new AccessDeniedException("Invalid storage directory");
        }
    }

    private Path path(ObjectReference reference) throws IOException {
        if (reference.area() != area) {
            throw new AccessDeniedException("Wrong storage area");
        }
        checkDirectory();
        // 逻辑键不参与文件系统路径拼接，避免目录穿越、大小写折叠和临时文件别名。
        byte[] digest;
        try {
            digest =
                    MessageDigest.getInstance("SHA-256")
                            .digest(reference.key().getBytes(StandardCharsets.UTF_8));
        } catch (NoSuchAlgorithmException impossible) {
            throw new IllegalStateException(impossible);
        }
        Path target = directory.resolve(HexFormat.of().formatHex(digest));
        if (Files.isSymbolicLink(target)) {
            throw new AccessDeniedException("Invalid storage object");
        }
        return target;
    }

    @Override
    public ObjectReference put(String key, InputStream content, String contentType)
            throws IOException {
        ObjectReference reference = new ObjectReference(area, key);
        Path target = path(reference);
        Path staged = Files.createTempFile(directory, ".upload-", ".part");
        try {
            try (var output = Files.newOutputStream(staged, NOFOLLOW_LINKS)) {
                content.transferTo(output);
            }
            // 同一文件系统内只发布完整文件。并发创建不能覆盖先提交的版本。
            try {
                Files.createLink(target, staged);
            } catch (FileAlreadyExistsException conflict) {
                if (Files.mismatch(staged, path(reference)) != -1) {
                    throw new FileAlreadyExistsException(
                            "Object key already has different content");
                }
            }
            return reference;
        } finally {
            Files.deleteIfExists(staged);
        }
    }

    @Override
    public InputStream open(ObjectReference reference) throws IOException {
        return Files.newInputStream(path(reference), NOFOLLOW_LINKS);
    }

    @Override
    public boolean exists(ObjectReference reference) throws IOException {
        return regularFileExists(path(reference));
    }

    private boolean regularFileExists(Path target) throws IOException {
        try {
            if (!Files.readAttributes(target, BasicFileAttributes.class, NOFOLLOW_LINKS)
                    .isRegularFile()) {
                throw new AccessDeniedException("Invalid stored object");
            }
            return true;
        } catch (NoSuchFileException missing) {
            return false;
        }
    }

    @Override
    public void delete(ObjectReference reference) throws IOException {
        Path target = path(reference);
        if (regularFileExists(target)) {
            Files.deleteIfExists(target);
        }
    }
}
