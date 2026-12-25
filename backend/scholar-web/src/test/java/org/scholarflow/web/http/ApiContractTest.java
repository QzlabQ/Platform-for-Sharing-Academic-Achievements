package org.scholarflow.web.http;

import static org.scholarflow.common.api.ApplicationError.Code.NOT_FOUND;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import jakarta.servlet.http.Cookie;
import java.nio.file.Path;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.scholarflow.common.testing.RoleDatabase;
import org.scholarflow.web.WebApplication;
import org.scholarflow.web.security.CsrfTokens;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.MockMultipartHttpServletRequestBuilder;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.context.WebApplicationContext;
import org.springframework.web.multipart.MultipartFile;

/** 使用网站实际的消息转换器、内容协商和异常处理配置。 */
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class ApiContractTest {
    private final RoleDatabase database = new RoleDatabase();
    private ConfigurableApplicationContext context;
    private MockMvc mvc;

    @TestConfiguration(proxyBeanMethods = false)
    @Import(WebApplication.class)
    @RestController
    static class Fixture {
        record Login(String loginName, String password, Boolean rememberMe) {}

        @PostMapping("/api/v1/test-sessions")
        Map<String, Boolean> login(@RequestBody Login login) {
            return Map.of("remember_me", Boolean.TRUE.equals(login.rememberMe()));
        }

        @PostMapping("/api/v1/claims/{id}/attachments")
        Map<String, Long> upload(@RequestPart("file") MultipartFile file) {
            return Map.of("size", file.getSize());
        }

        @GetMapping(
                value = "/api/v1/claims/{id}/attachments/{file}",
                produces = MediaType.APPLICATION_PDF_VALUE)
        byte[] download() {
            throw new ApiFailure(NOT_FOUND, "证明不存在或不可见");
        }
    }

    @BeforeAll
    void start(@TempDir Path storage) throws Exception {
        context = database.start(Fixture.class, storage, RoleDatabase.Role.WEB);
        mvc =
                MockMvcBuilders.webAppContextSetup((WebApplicationContext) context)
                        .addFilters(context.getBean(ApiFilter.class))
                        .build();
    }

    @AfterAll
    void stop() {
        try (database) {
            if (context != null) context.close();
        }
    }

    private MockMultipartHttpServletRequestBuilder upload() {
        return multipart("https://localhost:443/api/v1/claims/{id}/attachments", UUID.randomUUID())
                .secure(true)
                .header("Origin", "https://localhost")
                .cookie(guestCookie())
                .header("X-CSRF-Token", csrf())
                .header("Idempotency-Key", UUID.randomUUID().toString());
    }

    @Test
    void requiresFilePart() throws Exception {
        mvc.perform(upload().file("file", new byte[] {1}))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.size").value(1));
        mvc.perform(upload().file("other", new byte[] {1}))
                .andExpect(status().isBadRequest())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.code").value("INVALID_INPUT"));
    }

    @Test
    void pdfDownloadFailureStillReturnsJson() throws Exception {
        String id = UUID.randomUUID().toString();
        mvc.perform(
                        get(
                                        "/api/v1/claims/{id}/attachments/{file}",
                                        UUID.randomUUID(),
                                        UUID.randomUUID())
                                .accept(MediaType.APPLICATION_PDF)
                                .header("X-Request-Id", id))
                .andExpect(status().isNotFound())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.code").value("NOT_FOUND"))
                .andExpect(jsonPath("$.request_id").value(id))
                .andExpect(jsonPath("$.schema_version").value("1.0"));
    }

    private ResultActions login(String fields) throws Exception {
        return mvc.perform(
                post("https://localhost:443/api/v1/test-sessions")
                        .secure(true)
                        .header("Origin", "https://localhost")
                        .cookie(guestCookie())
                        .header("X-CSRF-Token", csrf())
                        .header("Idempotency-Key", UUID.randomUUID().toString())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"password\":\"sample\"," + fields + "}"));
    }

    private Cookie guestCookie() {
        return new Cookie(CsrfTokens.GUEST_COOKIE, "a".repeat(43));
    }

    private String csrf() {
        return context.getBean(CsrfTokens.class).issue(CsrfTokens.guestBinding("a".repeat(43)));
    }

    @ParameterizedTest
    @ValueSource(
            strings = {
                "\"login_name\":\"sample\",\"remember_me\":1",
                "\"login_name\":\"sample\",\"remember_me\":\"true\"",
                "\"login_name\":\"sample\",\"remember_me\":0",
                "\"login_name\":\"sample\",\"remember_me\":\"\"",
                "\"login_name\":123",
                "\"login_name\":false",
                "\"login_name\":1.5"
            })
    void rejectsImplicitConversions(String fields) throws Exception {
        login(fields)
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("INVALID_INPUT"));
    }

    @Test
    void acceptsBooleanOrOmittedRememberMe() throws Exception {
        login("\"login_name\":\"123\",\"remember_me\":true")
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.remember_me").value(true));
        login("\"login_name\":\"sample\",\"remember_me\":false")
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.remember_me").value(false));
        login("\"login_name\":\"sample\"")
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.remember_me").value(false));
    }

    @Test
    void rejectsCsrfTokenThatIsNotBoundToGuestContext() throws Exception {
        mvc.perform(
                        post("https://localhost:443/api/v1/test-sessions")
                                .secure(true)
                                .header("Origin", "https://localhost")
                                .cookie(guestCookie())
                                .header("X-CSRF-Token", "b".repeat(43))
                                .header("Idempotency-Key", UUID.randomUUID().toString())
                                .contentType(MediaType.APPLICATION_JSON)
                                .content("{\"login_name\":\"sample\",\"password\":\"sample\"}"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value("FORBIDDEN"));
    }
}
