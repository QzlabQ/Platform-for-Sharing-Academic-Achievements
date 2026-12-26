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

    @ParameterizedTest
    @ValueSource(
            strings = {
                "proof/person@example.invalid",
                "proof/person%40example.invalid",
                "source/13800000000.pdf",
                "batch/5d62cbcf-fecb-463a-8afd-123456789012.13800000000",
                "proof/138-0000-0000",
                "proof/私人证明.pdf"
            })
    void rejectsContactDataAndUserFilenames(String key) {
        assertThatIllegalArgumentException()
                .isThrownBy(() -> new ObjectReference(ObjectReference.Area.PROOF, key))
                .withMessageNotContaining(key);
    }

    @Test
    void allowsGeneratedIdentifiersAndDigests() {
        new ObjectReference(
                ObjectReference.Area.SOURCE,
                "batch/00000000-0000-4000-8000-000000000001/" + "1".repeat(64));
        new ObjectReference(
                ObjectReference.Area.SOURCE, "batch/5d62cbcf-fecb-463a-8afd-123456789012.csv");
        new ObjectReference(ObjectReference.Area.SOURCE, "batch/" + "a".repeat(64) + ".jsonl");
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
