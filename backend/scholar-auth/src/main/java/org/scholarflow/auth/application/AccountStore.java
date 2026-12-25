package org.scholarflow.auth.application;

import java.util.Optional;
import java.util.UUID;
import org.scholarflow.auth.api.Account;

public interface AccountStore {
    Optional<Account> findById(UUID id);

    Optional<Account> findByLoginName(String normalizedName);

    Account insertResearcher(UUID id, String normalizedName, String credentialRef, String hash);

    default Account insertResearcher(
            UUID id,
            String normalizedName,
            String credentialRef,
            String hash,
            String displayName,
            String email,
            String institutionName) {
        return insertResearcher(id, normalizedName, credentialRef, hash);
    }

    Optional<StoredCredential> findCredential(String normalizedName);

    record StoredCredential(Account account, String passwordHash) {
        @Override
        public String toString() {
            return "StoredCredential[redacted]";
        }
    }
}
