package org.scholarflow.common.storage;

import java.io.IOException;
import java.io.InputStream;

/** Storage contract implemented separately for source objects and proof objects. */
public interface ObjectStorage {
    ObjectReference put(String key, InputStream content, String contentType) throws IOException;

    InputStream open(ObjectReference reference) throws IOException;

    void delete(ObjectReference reference) throws IOException;
}
