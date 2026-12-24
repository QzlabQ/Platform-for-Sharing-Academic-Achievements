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
        Operator operator = new Operator.Human(UUID.randomUUID());

        RequestContext context = new RequestContext(requestId, "1.0", Optional.of(operator));

        assertThat(context.requestId()).isEqualTo(requestId);
        assertThat(context.schemaVersion()).isEqualTo("1.0");
        assertThat(context.operator()).contains(operator);
    }

    @Test
    void allowsAnonymousContextButRejectsInvalidSchemaVersion() {
        assertThat(new RequestContext(UUID.randomUUID(), "1.0", Optional.empty()).operator())
                .isEmpty();
        assertThatIllegalArgumentException()
                .isThrownBy(() -> new RequestContext(UUID.randomUUID(), "2.0", Optional.empty()));
    }

    @Test
    void supportsBackgroundIdentityAndRejectsUnsafeProblemMetadata() {
        var context =
                new RequestContext(
                        UUID.randomUUID(),
                        "1.0",
                        Optional.of(new Operator.SystemActor("collector")));
        assertThat(context.operator()).contains(new Operator.SystemActor("collector"));
        assertThatIllegalArgumentException().isThrownBy(() -> new Operator.SystemActor(" "));
        assertThatIllegalArgumentException()
                .isThrownBy(
                        () ->
                                new ApplicationError(
                                        ApplicationError.Code.INVALID_INPUT,
                                        "x".repeat(201),
                                        context.requestId(),
                                        context.schemaVersion()));
    }
}
