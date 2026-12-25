package org.scholarflow.auth.api;

import java.util.Optional;
import java.util.UUID;

/** 内部认证入口，HTTP 层仍须检查会话、防伪、限流与操作权限。 */
public interface Accounts {
    Optional<Account> findById(UUID id);

    Optional<Account> findByLoginName(String loginName);

    boolean isLoginNameTaken(String loginName);

    /** 保存科研人员账号与凭据，可参与调用方的注册事务。 */
    Account createResearcher(String loginName, String password);

    /** 使用科研人员角色创建账号；可选资料由后续个人资料流程继续修改。 */
    default Account createResearcher(
            String loginName,
            String password,
            String displayName,
            String email,
            String institutionName) {
        return createResearcher(loginName, password);
    }

    /** 不存在、停用及密码错误均返回空结果。 */
    Optional<Account> verify(String loginName, String password);
}
