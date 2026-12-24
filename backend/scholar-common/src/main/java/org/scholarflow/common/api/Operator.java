package org.scholarflow.common.api;

import java.util.Objects;
import java.util.UUID;

/** 对应审计记录中互斥的 operator_id 和 system_actor。 */
public sealed interface Operator {
    record Human(UUID id) implements Operator {
        public Human {
            Objects.requireNonNull(id, "id");
        }
    }

    record SystemActor(String name) implements Operator {
        public SystemActor {
            if (name == null || name.isBlank()) {
                throw new IllegalArgumentException("system_actor");
            }
        }
    }
}
