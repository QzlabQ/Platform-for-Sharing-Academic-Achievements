package org.scholarflow.auth.api;

/** 调用方将登录名冲突转换为接口约定的 409。 */
public final class LoginNameTakenException extends RuntimeException {
    public LoginNameTakenException() {
        super("Login name is already in use");
    }
}
