package br.com.paynorte.payments.support;

import io.zonky.test.db.postgres.embedded.EmbeddedPostgres;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpRequest.BodyPublishers;
import java.net.http.HttpResponse;
import java.net.http.HttpResponse.BodyHandlers;
import java.time.Duration;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.core.env.Environment;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

/** Sobe a aplicação inteira com HTTP, PostgreSQL e verificação de assinatura reais. */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT, properties = "management.server.port=0")
@ActiveProfiles("lab")
public abstract class ApiIntegrationTest {

    protected static final String KNOWN_KEY = "ana.lima@example.com";
    protected static final String PAYMENTS = "/api/v1/payments";
    protected static final String LOOKUP = "/api/v1/pix/keys/lookup";

    private static final EmbeddedPostgres POSTGRES = startPostgres();
    private static final HttpClient HTTP = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1)
            .connectTimeout(Duration.ofSeconds(5)).build();

    @Autowired
    private Environment environment;

    @Autowired
    protected JdbcClient jdbc;

    @DynamicPropertySource
    static void properties(DynamicPropertyRegistry registry) {
        registry.add("DB_URL", () -> POSTGRES.getJdbcUrl("postgres", "postgres"));
        registry.add("DB_USERNAME", () -> "postgres");
        registry.add("DB_PASSWORD", () -> "postgres");
        registry.add("JWT_ISSUER", () -> Tokens.ISSUER);
        registry.add("JWT_PUBLIC_KEY_LOCATION", () -> Tokens.writePublicKey().toUri().toString());
    }

    protected HttpResponse<String> get(String path, String token) {
        return send(request("local.server.port", path, token).GET());
    }

    protected HttpResponse<String> management(String path) {
        return send(request("local.management.port", path, null).GET());
    }

    protected HttpResponse<String> post(String path, String token, String body, String... headers) {
        HttpRequest.Builder request = request("local.server.port", path, token)
                .header("Content-Type", "application/json").POST(BodyPublishers.ofString(body));
        return send(headers.length == 0 ? request : request.headers(headers));
    }

    protected HttpResponse<String> lookup(String token, String key) {
        return post(LOOKUP, token, "{\"key\":\"" + key + "\"}");
    }

    protected HttpResponse<String> pay(String token, UUID idempotencyKey, String key, String amount) {
        return post(PAYMENTS, token, "{\"pixKey\":\"" + key + "\",\"amount\":" + amount + "}",
                "Idempotency-Key", idempotencyKey.toString());
    }

    protected HttpRequest.Builder request(String portProperty, String path, String token) {
        HttpRequest.Builder request = HttpRequest.newBuilder(
                        URI.create("http://localhost:" + environment.getRequiredProperty(portProperty) + path))
                .timeout(Duration.ofSeconds(20));
        return token == null ? request : request.header("Authorization", "Bearer " + token);
    }

    protected static HttpResponse<String> send(HttpRequest.Builder request) {
        try {
            return HTTP.send(request.build(), BodyHandlers.ofString());
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException(e);
        }
    }

    private static EmbeddedPostgres startPostgres() {
        try {
            return EmbeddedPostgres.start();
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }
}
