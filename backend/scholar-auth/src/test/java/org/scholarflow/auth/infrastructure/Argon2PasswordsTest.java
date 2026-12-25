package org.scholarflow.auth.infrastructure;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

class Argon2PasswordsTest {
    private final Argon2Passwords passwords = new Argon2Passwords();

    @Test
    void usesArgon2idWithIndependentSaltsAndPreservesPasswordExactly() {
        String plain = " 密码With Spaces 123 ";
        String first = passwords.encode(plain);
        String second = passwords.encode(plain);
        assertThat(first).startsWith("$argon2id$v=19$m=19456,t=2,p=1$").isNotEqualTo(second);
        assertThat(passwords.matches(plain, first)).isTrue();
        assertThat(passwords.matches(plain, second)).isTrue();
        assertThat(passwords.matches(plain.strip(), first)).isFalse();
        assertThat(passwords.matches("incorrect-password", first)).isFalse();
    }

    @Test
    void rejectsMissingAndUnsupportedCredentials() {
        assertThat(passwords.matches(null, passwords.encode("test-password"))).isFalse();
        assertThat(passwords.matches("test-password", null)).isFalse();
        assertThat(passwords.matches("test-password", "$argon2i$invalid")).isFalse();
        assertThat(passwords.matches("test-password", "$argon2id$invalid")).isFalse();
    }
}
