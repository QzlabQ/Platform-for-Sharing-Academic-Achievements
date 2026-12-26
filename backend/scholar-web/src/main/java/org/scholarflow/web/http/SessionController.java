package org.scholarflow.web.http;

import static org.scholarflow.common.api.ApplicationError.Code.UNAUTHENTICATED;

import jakarta.servlet.http.Cookie;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import java.time.Clock;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;
import org.scholarflow.auth.api.Account;
import org.scholarflow.auth.api.AuthenticatedSession;
import org.scholarflow.auth.api.SessionGrant;
import org.scholarflow.auth.api.Sessions;
import org.scholarflow.web.security.CsrfTokens;
import org.scholarflow.web.security.LoginAttempts;
import org.springframework.http.ResponseCookie;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class SessionController {
    private final Sessions sessions;
    private final CsrfTokens csrfTokens;
    private final Clock clock;
    private final LoginAttempts attempts;

    public SessionController(Sessions sessions, CsrfTokens csrfTokens, Clock clock) {
        this.sessions = sessions;
        this.csrfTokens = csrfTokens;
        this.clock = clock;
        this.attempts = new LoginAttempts(clock);
    }

    @GetMapping("/api/v1/sessions/csrf")
    Map<String, String> csrf(HttpServletRequest request, HttpServletResponse response) {
        String session = cookie(request, CsrfTokens.SESSION_COOKIE);
        if (request.getAttribute(AuthenticatedSession.class.getName()) != null) {
            return Map.of("csrf_token", csrfTokens.issue(CsrfTokens.sessionBinding(session)));
        }
        String guest = cookie(request, CsrfTokens.GUEST_COOKIE);
        if (!CsrfTokens.validGuestToken(guest)) {
            guest = CsrfTokens.newGuestToken();
            response.addHeader(
                    "Set-Cookie", cookie(CsrfTokens.GUEST_COOKIE, guest, Duration.ofDays(30)));
        }
        return Map.of("csrf_token", csrfTokens.issue(CsrfTokens.guestBinding(guest)));
    }

    @PostMapping("/api/v1/registrations")
    ResponseEntity<Map<String, Object>> register(
            @RequestBody @jakarta.validation.Valid Registration input,
            HttpServletResponse response) {
        SessionGrant grant =
                sessions.register(
                        input.loginName(),
                        input.password(),
                        Boolean.TRUE.equals(input.rememberMe()),
                        input.displayName(),
                        input.email(),
                        input.institutionName());
        setSession(response, grant);
        clearGuest(response);
        return ResponseEntity.status(201)
                .header("Location", "/api/v1/sessions/current")
                .body(sessionBody(grant));
    }

    @PostMapping("/api/v1/sessions")
    ResponseEntity<Map<String, Object>> login(
            @RequestBody @jakarta.validation.Valid Credentials input,
            HttpServletResponse response) {
        SessionGrant grant;
        try {
            grant =
                    attempts.login(
                            input.loginName(),
                            () ->
                                    sessions.login(
                                            input.loginName(),
                                            input.password(),
                                            Boolean.TRUE.equals(input.rememberMe())));
        } catch (LoginAttempts.Limited limited) {
            throw ApiFailure.rateLimited(limited.seconds());
        }
        setSession(response, grant);
        clearGuest(response);
        return ResponseEntity.status(201)
                .header("Location", "/api/v1/sessions/current")
                .body(sessionBody(grant));
    }

    @GetMapping("/api/v1/sessions/current")
    Map<String, Object> current(HttpServletRequest request) {
        return sessionBody(requireSession(request));
    }

    @DeleteMapping("/api/v1/sessions/current")
    ResponseEntity<Void> logout(HttpServletRequest request, HttpServletResponse response) {
        requireSession(request);
        String token = cookie(request, CsrfTokens.SESSION_COOKIE);
        sessions.logout(token);
        response.addHeader("Set-Cookie", cookie(CsrfTokens.SESSION_COOKIE, "", Duration.ZERO));
        return ResponseEntity.noContent().build();
    }

    @DeleteMapping("/api/v1/sessions")
    ResponseEntity<Void> logoutAll(HttpServletRequest request, HttpServletResponse response) {
        AuthenticatedSession current = requireSession(request);
        sessions.logoutAll(current.account().id());
        response.addHeader("Set-Cookie", cookie(CsrfTokens.SESSION_COOKIE, "", Duration.ZERO));
        return ResponseEntity.noContent().build();
    }

    private AuthenticatedSession requireSession(HttpServletRequest request) {
        Object value = request.getAttribute(AuthenticatedSession.class.getName());
        if (value instanceof AuthenticatedSession session) return session;
        throw new ApiFailure(UNAUTHENTICATED, "需要登录");
    }

    private void setSession(HttpServletResponse response, SessionGrant grant) {
        Duration remaining = Duration.between(clock.instant(), grant.expiresAt());
        long seconds = remaining.getSeconds() + (remaining.getNano() == 0 ? 0 : 1);
        Duration maxAge = Duration.ofSeconds(Math.max(0, seconds));
        response.addHeader("Set-Cookie", cookie(CsrfTokens.SESSION_COOKIE, grant.token(), maxAge));
    }

    private static void clearGuest(HttpServletResponse response) {
        response.addHeader("Set-Cookie", cookie(CsrfTokens.GUEST_COOKIE, "", Duration.ZERO));
    }

    private static String cookie(HttpServletRequest request, String name) {
        Cookie[] cookies = request.getCookies();
        if (cookies == null) return null;
        for (Cookie cookie : cookies) if (name.equals(cookie.getName())) return cookie.getValue();
        return null;
    }

    private static String cookie(String name, String value, Duration maxAge) {
        return ResponseCookie.from(name, value)
                .httpOnly(true)
                .secure(true)
                .sameSite("Lax")
                .path("/")
                .maxAge(maxAge.isNegative() ? Duration.ZERO : maxAge)
                .build()
                .toString();
    }

    private static Map<String, Object> sessionBody(SessionGrant grant) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("account", accountBody(grant.account()));
        body.put("expires_at", grant.expiresAt());
        return body;
    }

    private static Map<String, Object> sessionBody(AuthenticatedSession session) {
        Map<String, Object> body = new LinkedHashMap<>();
        var account = new LinkedHashMap<>(accountBody(session.account()));
        if (session.managedPortalId() != null)
            account.put("managed_portal_id", session.managedPortalId());
        body.put("account", account);
        body.put("expires_at", session.expiresAt());
        return body;
    }

    private static Map<String, Object> accountBody(Account account) {
        return Map.of(
                "account_id", account.id(),
                "login_name", account.loginName(),
                "roles", account.roles().stream().map(Enum::name).sorted().toList());
    }

    record Credentials(
            @NotBlank @Size(max = 128) String loginName,
            @NotBlank @Size(max = 1024) String password,
            Boolean rememberMe) {}

    record Registration(
            @NotBlank @Size(min = 4, max = 32) @Pattern(regexp = "[A-Za-z0-9_]+") String loginName,
            @NotBlank @Size(min = 12, max = 128) String password,
            @Size(min = 1, max = 80) @Pattern(regexp = ".*\\S.*") String displayName,
            @Email @Size(max = 254) String email,
            @Size(min = 1, max = 200) @Pattern(regexp = ".*\\S.*") String institutionName,
            Boolean rememberMe) {
        Registration {
            if (loginName != null) loginName = loginName.strip();
        }
    }
}
