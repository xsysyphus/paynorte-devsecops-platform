package br.com.paynorte.payments;

import static org.assertj.core.api.Assertions.assertThat;

import br.com.paynorte.payments.support.ApiIntegrationTest;
import br.com.paynorte.payments.support.Tokens;
import java.net.http.HttpResponse;
import java.time.Instant;
import java.util.Date;
import java.util.UUID;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import org.junit.jupiter.params.provider.ValueSource;

class SecurityIT extends ApiIntegrationTest {

    static Stream<Arguments> forgedTokens() {
        Instant now = Instant.now();
        return Stream.of(
                Arguments.of("texto qualquer", "abc.def.ghi"),
                Arguments.of("alg none", Tokens.unsigned()),
                Arguments.of("HMAC com a chave pública", Tokens.hmacWithPublicKey()),
                Arguments.of("chave do atacante", Tokens.signedByAttacker()),
                Arguments.of("emissor errado", Tokens.customized(c -> c.issuer("https://malicioso.example"))),
                Arguments.of("audiência errada", Tokens.customized(c -> c.audience("outra-api"))),
                Arguments.of("expirado", Tokens.customized(c -> c
                        .issueTime(Date.from(now.minusSeconds(1200))).expirationTime(Date.from(now.minusSeconds(600))))),
                Arguments.of("ainda não válido", Tokens.customized(c -> c
                        .notBeforeTime(Date.from(now.plusSeconds(600))))),
                Arguments.of("sem expiração", Tokens.customized(c -> c.expirationTime(null))),
                Arguments.of("vida longa demais", Tokens.customized(c -> c
                        .expirationTime(Date.from(now.plusSeconds(86_400))))),
                Arguments.of("tipo de cliente inventado", Tokens.customized(c -> c.claim("customer_type", "ADMIN"))));
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("forgedTokens")
    void rejectsForgedTokenWithoutExplainingWhy(String name, String token) {
        HttpResponse<String> response = get(PAYMENTS, token);
        assertThat(response.statusCode()).isEqualTo(401);
        assertThat(response.headers().firstValue("WWW-Authenticate")).contains("Bearer error=\"invalid_token\"");
        assertThat(response.body()).isEqualTo(
                "{\"title\":\"Unauthorized\",\"status\":401,\"detail\":\"Autenticação necessária.\"}");
    }

    @Test
    void requiresTokenAndTheRightScope() {
        assertThat(get(PAYMENTS, null).statusCode()).isEqualTo(401);
        String readOnly = Tokens.customized(c -> c.claim("scope", "payments:read"));
        assertThat(get(PAYMENTS, readOnly).statusCode()).isEqualTo(200);
        assertThat(pay(readOnly, UUID.randomUUID(), KNOWN_KEY, "1.00").statusCode()).isEqualTo(403);
        assertThat(lookup(readOnly, KNOWN_KEY).statusCode()).isEqualTo(403);
    }

    @ParameterizedTest
    @ValueSource(strings = {"/", "/api/v1/admin", "/api/v1/payments/1/2", "/error", "/actuator", "/actuator/health",
        "/actuator/prometheus", "/actuator/env", "/v3/api-docs", "/swagger-ui.html"})
    void deniesEverythingElseOnThePublicPort(String path) {
        assertThat(get(path, null).statusCode()).isEqualTo(401);
        assertThat(get(path, Tokens.valid(Tokens.newCustomerId(), "PF")).statusCode()).isEqualTo(403);
    }

    @Test
    void sendsSecurityHeadersAndNoCookie() {
        HttpResponse<String> response = get(PAYMENTS, Tokens.valid(Tokens.newCustomerId(), "PF"));
        assertThat(response.headers().firstValue("X-Content-Type-Options")).contains("nosniff");
        assertThat(response.headers().firstValue("Cache-Control").orElseThrow()).contains("no-store");
        assertThat(response.headers().firstValue("Content-Security-Policy").orElseThrow()).contains("default-src 'none'");
        assertThat(response.headers().firstValue("Set-Cookie")).isEmpty();
        assertThat(response.headers().firstValue("Server")).isEmpty();
    }

    @Test
    void keepsSafeCorrelationIdAndReplacesUnsafeOne() {
        assertThat(correlation("pedido-12345")).isEqualTo("pedido-12345");
        assertThat(correlation("curto")).isNotEqualTo("curto").hasSize(36);
        assertThat(correlation("{\"injetado\":true}")).doesNotContain("injetado");
    }

    @Test
    void managementPortExposesOnlyHealthAndMetrics() {
        assertThat(management("/actuator/health/liveness").body()).isEqualTo("{\"status\":\"UP\"}");
        assertThat(management("/actuator/health/readiness").body()).isEqualTo("{\"status\":\"UP\"}");
        assertThat(management("/actuator/health").body()).doesNotContain("PostgreSQL").doesNotContain("components");
        for (String endpoint : new String[] {"env", "beans", "configprops", "heapdump", "threaddump", "loggers",
            "mappings", "shutdown", "flyway", "metrics", "info"}) {
            assertThat(management("/actuator/" + endpoint).statusCode()).as(endpoint).isGreaterThanOrEqualTo(400);
        }
    }

    /** Nomes usados pelos alertas e painéis: mudar um deles sem querer deixaria o alerta mudo. */
    @Test
    void publishesTheMetricsUsedByAlerts() {
        get(PAYMENTS, null);
        get(PAYMENTS, Tokens.valid(Tokens.newCustomerId(), "PF"));
        String metrics = management("/actuator/prometheus").body();
        assertThat(metrics).contains(
                "pix_key_lookups_total{application=\"payments-api\",outcome=\"not_found\"}",
                "security_auth_failures_total{application=\"payments-api\",reason=\"missing\"}",
                "security_suspicious_events_total{application=\"payments-api\",type=\"pix_enumeration\"}",
                "payments_requests_total{application=\"payments-api\",outcome=\"accepted\"}",
                "http_server_requests_seconds_bucket{",
                "jvm_memory_max_bytes{", "jvm_memory_used_bytes{", "jvm_threads_live_threads{",
                "hikaricp_connections_active{", "hikaricp_connections_max{", "hikaricp_connections_pending{");
    }

    private String correlation(String value) {
        return send(request("local.server.port", PAYMENTS, null).header("X-Correlation-Id", value).GET())
                .headers().firstValue("X-Correlation-Id").orElseThrow();
    }
}
