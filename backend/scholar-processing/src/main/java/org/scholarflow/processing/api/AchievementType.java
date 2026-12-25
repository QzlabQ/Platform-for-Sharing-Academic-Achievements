package org.scholarflow.processing.api;

/** 处理模块接收的四种成果类型。 */
public enum AchievementType {
    PAPER("paper"),
    PATENT("patent"),
    PROJECT("project"),
    AWARD("award");

    private final String value;

    AchievementType(String value) {
        this.value = value;
    }

    public String value() {
        return value;
    }
}
