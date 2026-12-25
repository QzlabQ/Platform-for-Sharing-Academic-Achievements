package org.scholarflow.auth.infrastructure;

import org.scholarflow.auth.application.Passwords;
import org.springframework.security.crypto.argon2.Argon2PasswordEncoder;

public final class Argon2Passwords implements Passwords {
    // 参数与独立随机盐一起写入编码值，读取时由库按编码参数验证。
    private final Argon2PasswordEncoder encoder = new Argon2PasswordEncoder(16, 32, 1, 19456, 2);

    @Override
    public String encode(String password) {
        return encoder.encode(password);
    }

    @Override
    public boolean matches(String password, String encoded) {
        if (password == null || encoded == null || !encoded.startsWith("$argon2id$")) {
            return false;
        }
        try {
            return encoder.matches(password, encoded);
        } catch (IllegalArgumentException exception) {
            return false;
        }
    }
}
