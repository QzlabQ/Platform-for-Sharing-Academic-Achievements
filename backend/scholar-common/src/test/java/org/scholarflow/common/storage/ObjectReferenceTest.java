package org.scholarflow.common.storage;

import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;

import org.junit.jupiter.api.Test;

class ObjectReferenceTest {
    @Test
    void rejectsAbsoluteAndTraversalKeys() {
        assertThatIllegalArgumentException()
                .isThrownBy(
                        () -> new ObjectReference(ObjectReference.Area.SOURCE, "../proof/file"));
        assertThatIllegalArgumentException()
                .isThrownBy(() -> new ObjectReference(ObjectReference.Area.PROOF, "/private/file"));
    }
}
