package org.scholarflow.processing.api;

import java.util.Objects;
import java.util.Optional;

/** 按比较用机构名称查找已核准的机构和别名。 */
@FunctionalInterface
public interface InstitutionResolver {
    Optional<Identity> resolve(String comparisonName);

    static InstitutionResolver none() {
        return comparisonName -> Optional.empty();
    }

    record Identity(String id, String name, Optional<String> countryCode) {
        public Identity {
            Text.require(id, "id", 200);
            Text.require(name, "name", 300);
            Objects.requireNonNull(countryCode, "countryCode");
            countryCode.ifPresent(value -> Text.require(value, "countryCode", 32));
        }
    }
}
