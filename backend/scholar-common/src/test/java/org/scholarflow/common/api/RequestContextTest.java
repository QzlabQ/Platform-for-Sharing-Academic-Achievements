package org.scholarflow.common.api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;

import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.Test;

class RequestContextTest {
    @Test
    void carriesRequestVersionAndOperatorWithoutHttpTypes() {
        UUID requestId = UUID.randomUUID();
        Operator operator = new Operator(UUID.randomUUID(), Operator.Kind.HUMAN);

        RequestContext context = new RequestContext(requestId, 1, Optional.of(operator));

        assertThat(context.requestId()).isEqualTo(requestId);
        assertThat(context.schemaVersion()).isEqualTo(1);
        assertThat(context.operator()).contains(operator);
    }

    @Test
    void allowsAnonymousContextButRejectsInvalidSchemaVersion() {
        assertThat(new RequestContext(UUID.randomUUID(), 1, Optional.empty()).operator()).isEmpty();
        assertThatIllegalArgumentException()
                .isThrownBy(() -> new RequestContext(UUID.randomUUID(), 0, Optional.empty()));
    }
}
