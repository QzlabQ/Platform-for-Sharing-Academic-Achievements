package org.scholarflow.auth.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.Locale;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.junit.jupiter.params.provider.ValueSource;

class LoginNameTest {
    @Test
    void normalizesWhitespaceAndCaseIndependentlyOfDefaultLocale() {
        Locale original = Locale.getDefault();
        try {
            Locale.setDefault(Locale.forLanguageTag("tr-TR"));
            assertThat(LoginName.forCreation(" \tALICE_I\n")).isEqualTo("alice_i");
        } finally {
            Locale.setDefault(original);
        }
        assertThat(LoginName.forCreation("A".repeat(32))).hasSize(32);
        assertThat(LoginName.forCreation("Ab_1")).isEqualTo("ab_1");
    }

    @ParameterizedTest
    @NullAndEmptySource
    @ValueSource(
            strings = {
                "   ",
                "abc",
                "a bcd",
                "abcd-ef",
                "Ａlice",
                "Kelvin",
                "用户账号",
                "abcdefghijklmnopqrstuvwxyz1234567"
            })
    void rejectsInvalidNewNames(String input) {
        assertThatThrownBy(() -> LoginName.forCreation(input))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessage("login_name");
    }

    @Test
    void rejectsNullDuringLookupNormalization() {
        assertThatThrownBy(() -> LoginName.normalize(null))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessage("login_name");
    }
}
