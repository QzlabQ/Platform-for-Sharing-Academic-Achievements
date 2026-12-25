package org.scholarflow.auth.domain;

import java.util.Locale;

public final class LoginName {
    private LoginName() {}

    public static String normalize(String value) {
        if (value == null) {
            throw new IllegalArgumentException("login_name");
        }
        return value.strip().toLowerCase(Locale.ROOT);
    }

    public static String forCreation(String value) {
        if (value == null || !value.strip().matches("[A-Za-z0-9_]{4,32}")) {
            throw new IllegalArgumentException("login_name");
        }
        return normalize(value);
    }
}
