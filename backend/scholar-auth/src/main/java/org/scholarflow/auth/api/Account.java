package org.scholarflow.auth.api;

import java.util.Set;
import java.util.UUID;

/** 供认证调用方使用的账号资料；门户授权由会话层另外核实。 */
public record Account(
        UUID id,
        String loginName,
        String displayName,
        Set<Role> roles,
        boolean enabled,
        long version) {
    public Account {
        roles = Set.copyOf(roles);
    }

    public enum Role {
        researcher,
        reviewer,
        collector,
        admin
    }
}
