package org.scholarflow.web.http;

import static org.scholarflow.common.api.ApplicationError.Code.*;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import org.scholarflow.common.api.RequestContext;
import org.scholarflow.web.infrastructure.SearchHealthIndicator;
import org.springframework.core.annotation.Order;
import org.springframework.http.InvalidMediaTypeException;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;
import tools.jackson.databind.ObjectMapper;

@Component
@Order(0)
final class ApiFilter extends OncePerRequestFilter {
    private static final String ID = "X-Request-Id";
    private static final String VERSION = "X-Schema-Version";
    private final ObjectMapper mapper;
    private final SearchHealthIndicator search;

    ApiFilter(ObjectMapper mapper, SearchHealthIndicator search) {
        this.mapper = mapper;
        this.search = search;
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return !request.getRequestURI().startsWith("/api/v1/");
    }

    static boolean uuid(String value) {
        if (value == null || value.length() != 36) return false;
        try {
            return UUID.fromString(value).toString().equalsIgnoreCase(value);
        } catch (IllegalArgumentException invalid) {
            return false;
        }
    }

    @Override
    protected void doFilterInternal(
            HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String supplied = request.getHeader(ID);
        boolean validId = uuid(supplied) && single(request, ID);
        UUID id = validId ? UUID.fromString(supplied) : UUID.randomUUID();
        var context = new RequestContext(id, "1.0", Optional.empty());
        request.setAttribute(RequestContext.class.getName(), context);
        response.setHeader(ID, id.toString());
        response.setHeader(VERSION, context.schemaVersion());
        response.setHeader("Cache-Control", "no-store");
        try {
            if ((supplied != null && !validId)
                    || !single(request, VERSION)
                    || (request.getHeader(VERSION) != null
                            && !context.schemaVersion().equals(request.getHeader(VERSION)))) {
                throw new ApiFailure(INVALID_INPUT, "请求编号或结构版本无效");
            }
            validate(request);
        } catch (ApiFailure failure) {
            var result = failure.response(context);
            response.setStatus(result.getStatusCode().value());
            result.getHeaders()
                    .forEach((name, values) -> response.setHeader(name, values.getFirst()));
            response.setContentType(MediaType.APPLICATION_JSON_VALUE);
            mapper.writeValue(response.getOutputStream(), result.getBody());
            return;
        }
        chain.doFilter(request, response);
    }

    private static boolean single(HttpServletRequest request, String name) {
        return Collections.list(request.getHeaders(name)).size() <= 1;
    }

    private void validate(HttpServletRequest request) {
        String path = request.getRequestURI();
        String method = request.getMethod();
        if (method.equals("GET")
                && Set.of("/api/v1/search", "/api/v1/suggestions").contains(path)) {
            SearchParameters.validate(request.getParameterMap(), path.endsWith("/suggestions"));
            if (!search.available()) throw new ApiFailure(SERVICE_UNAVAILABLE, "检索服务暂不可用");
        }
        if (!Set.of("POST", "PUT", "PATCH", "DELETE").contains(method)) return;
        // 入口只检查来源和头部格式，令牌与会话的绑定须由认证服务核实。
        String csrf = request.getHeader("X-CSRF-Token");
        if (!sameOrigin(request)
                || !single(request, "X-CSRF-Token")
                || csrf == null
                || csrf.length() < 32
                || csrf.length() > 256
                || csrf.isBlank()) {
            throw new ApiFailure(FORBIDDEN, "请求来源或防伪校验失败");
        }
        if (method.equals("DELETE")) return;
        boolean upload = path.matches("/api/v1/(claims/[^/]+/attachments|sources/[^/]+/imports)");
        if (!validType(request, upload)) throw new ApiFailure(UNSUPPORTED_MEDIA_TYPE, "请求正文类型无效");
        if (!(method.equals("POST") && path.equals("/api/v1/sessions"))
                && (!single(request, "Idempotency-Key")
                        || !uuid(request.getHeader("Idempotency-Key")))) {
            throw new ApiFailure(INVALID_INPUT, "缺少有效的请求去重键");
        }
    }

    private static boolean validType(HttpServletRequest request, boolean upload) {
        if (request.getContentType() == null || !single(request, "Content-Type")) return false;
        try {
            MediaType type = MediaType.parseMediaType(request.getContentType());
            if (upload) return MediaType.MULTIPART_FORM_DATA.equalsTypeAndSubtype(type);
            return MediaType.APPLICATION_JSON.equalsTypeAndSubtype(type)
                    && (type.getCharset() == null
                            || StandardCharsets.UTF_8.equals(type.getCharset()));
        } catch (InvalidMediaTypeException invalid) {
            return false;
        }
    }

    private static boolean sameOrigin(HttpServletRequest request) {
        String origin = request.getHeader("Origin");
        String value = origin != null ? origin : request.getHeader("Referer");
        if (value == null || !single(request, origin != null ? "Origin" : "Referer")) return false;
        try {
            URI source = URI.create(value);
            return "https".equalsIgnoreCase(source.getScheme())
                    && request.isSecure()
                    && source.getHost() != null
                    && source.getUserInfo() == null
                    && source.getFragment() == null
                    && (origin == null || (source.getPath().isEmpty() && source.getQuery() == null))
                    && request.getServerName().equalsIgnoreCase(source.getHost())
                    && request.getServerPort() == (source.getPort() < 0 ? 443 : source.getPort());
        } catch (IllegalArgumentException invalid) {
            return false;
        }
    }
}
