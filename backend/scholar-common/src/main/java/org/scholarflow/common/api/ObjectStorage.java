package org.scholarflow.common.api;

import java.io.IOException;
import java.io.InputStream;

/** 来源原件与认领证明分别装配独立的存储实现。 */
public interface ObjectStorage {
    ObjectReference put(String key, InputStream content, String contentType) throws IOException;

    InputStream open(ObjectReference reference) throws IOException;

    boolean exists(ObjectReference reference) throws IOException;

    void delete(ObjectReference reference) throws IOException;
}
