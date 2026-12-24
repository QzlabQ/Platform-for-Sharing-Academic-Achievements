package org.scholarflow.common.api;

import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

class ObjectReferenceTest {
    @ParameterizedTest
    @ValueSource(strings = {"a//b", "a/./b", "./name", "key/", "file\nname", "key/."})
    void rejectsAmbiguousLogicalNames(String key) {
        assertThatIllegalArgumentException()
                .isThrownBy(() -> new ObjectReference(ObjectReference.Area.SOURCE, key));
    }

    @Test
    void rejectsAbsoluteAndTraversalKeys() {
        assertThatIllegalArgumentException()
                .isThrownBy(
                        () -> new ObjectReference(ObjectReference.Area.SOURCE, "../proof/file"));
        assertThatIllegalArgumentException()
                .isThrownBy(() -> new ObjectReference(ObjectReference.Area.PROOF, "/private/file"));
    }
}
