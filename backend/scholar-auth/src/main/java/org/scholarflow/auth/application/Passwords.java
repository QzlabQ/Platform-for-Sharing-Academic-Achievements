package org.scholarflow.auth.application;

public interface Passwords {
    String encode(String password);

    boolean matches(String password, String encoded);
}
