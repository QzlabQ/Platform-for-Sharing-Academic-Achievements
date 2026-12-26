package org.scholarflow.common.api;

import java.util.Objects;
import java.util.regex.Pattern;

/** 存储引用不包含访问凭据。 */
public record ObjectReference(Area area, String key) {
    // 只用系统生成的编号、摘要和分类标识。禁止原始文件名、邮件地址和电话号码。
    private static final Pattern SEGMENT = Pattern.compile("[A-Za-z0-9_-][A-Za-z0-9._-]*");
    private static final Pattern PHONE =
            Pattern.compile("(?<![0-9])(?:[0-9][._-]?){10,15}(?![0-9])");
    private static final Pattern IDENTIFIER =
            Pattern.compile(
                    "(?i)(?:[0-9a-f]{64}|[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})"
                            + "(?:\\.(?:csv|jsonl?|xml|pdf|png|jpe?g|txt|gz))?");

    private static boolean invalidSegment(String segment) {
        if (!SEGMENT.matcher(segment).matches()) return true;
        return !IDENTIFIER.matcher(segment).matches() && PHONE.matcher(segment).find();
    }

    public ObjectReference {
        Objects.requireNonNull(area, "area");
        Objects.requireNonNull(key, "key");
        if (key.contains("..")
                || java.util.Arrays.stream(key.split("/", -1))
                        .anyMatch(ObjectReference::invalidSegment)) {
            throw new IllegalArgumentException("key must be a non-empty relative identifier");
        }
    }

    public enum Area {
        SOURCE,
        PROOF
    }
}
