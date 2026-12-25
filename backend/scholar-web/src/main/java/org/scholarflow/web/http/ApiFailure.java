package org.scholarflow.web.http;

import static org.scholarflow.common.api.ApplicationError.Code.*;

import java.util.Map;
import org.scholarflow.common.api.ApplicationError;
import org.scholarflow.common.api.ApplicationError.Code;
import org.scholarflow.common.api.RequestContext;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;

/** 只接受可给调用方的提示，不转发依赖的异常文本。 */
public final class ApiFailure extends RuntimeException {
    private final Code code;
    private final int retrySeconds;

    public ApiFailure(Code code, String message) {
        this(code, message, 0);
    }

    public static ApiFailure rateLimited(int seconds) {
        return new ApiFailure(RATE_LIMITED, "请求过于频繁，请稍后再试", seconds);
    }

    private ApiFailure(Code code, String message, int retrySeconds) {
        super(message);
        if (code == RATE_LIMITED && retrySeconds < 1)
            throw new IllegalArgumentException("Retry-After");
        this.code = code;
        this.retrySeconds = retrySeconds;
    }

    ResponseEntity<Map<String, Object>> response(RequestContext context) {
        var error =
                new ApplicationError(
                        code, getMessage(), context.requestId(), context.schemaVersion());
        int status =
                switch (code) {
                    case INVALID_INPUT -> 400;
                    case UNAUTHENTICATED -> 401;
                    case FORBIDDEN, SOURCE_NOT_APPROVED -> 403;
                    case NOT_FOUND -> 404;
                    case CONFLICT -> 409;
                    case PAYLOAD_TOO_LARGE -> 413;
                    case UNSUPPORTED_MEDIA_TYPE -> 415;
                    case INVALID_EVIDENCE -> 422;
                    case RATE_LIMITED -> 429;
                    case INTERNAL_ERROR, AUDIT_WRITE_FAILED -> 500;
                    case SERVICE_UNAVAILABLE -> 503;
                };
        // 文件下载只在成功时返回二进制，错误始终使用 OpenAPI 的 JSON Problem。
        var response = ResponseEntity.status(status).contentType(MediaType.APPLICATION_JSON);
        if (code == UNAUTHENTICATED)
            response.header("WWW-Authenticate", "Session realm=\"ScholarFlow\"");
        if (code == RATE_LIMITED) response.header("Retry-After", Integer.toString(retrySeconds));
        return response.body(
                Map.of(
                        "code",
                        error.code(),
                        "message",
                        error.message(),
                        "request_id",
                        error.requestId(),
                        "schema_version",
                        error.schemaVersion()));
    }
}
