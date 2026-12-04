package br.com.paynorte.payments;

import static org.assertj.core.api.Assertions.assertThat;

import br.com.paynorte.payments.support.ApiIntegrationTest;
import br.com.paynorte.payments.support.Tokens;
import java.net.http.HttpRequest.BodyPublishers;
import java.net.http.HttpResponse;
import java.io.ByteArrayInputStream;
import java.util.HashSet;
import java.util.List;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

class PaymentApiIT extends ApiIntegrationTest {

    private static final Pattern ID = Pattern.compile("\"id\":\"([0-9a-f-]{36})\"");

    @Test
    void createsAndReadsTheSamePayment() {
        String token = Tokens.valid(Tokens.newCustomerId(), "PF");
        HttpResponse<String> created = pay(token, UUID.randomUUID(), KNOWN_KEY, "10.5");
        assertThat(created.statusCode()).isEqualTo(201);
        assertThat(created.body()).contains("\"amount\":10.50").contains("ACCEPTED");

        HttpResponse<String> read = get(created.headers().firstValue("Location").orElseThrow(), token);
        assertThat(read.statusCode()).isEqualTo(200);
        assertThat(read.body()).isEqualTo(created.body());
    }

    @Test
    void replaysSameRequestAndRejectsDifferentContent() {
        String token = Tokens.valid(Tokens.newCustomerId(), "PF");
        UUID key = UUID.randomUUID();
        HttpResponse<String> first = pay(token, key, KNOWN_KEY, "10.00");
        HttpResponse<String> replay = pay(token, key, KNOWN_KEY, "10");
        assertThat(replay.statusCode()).isEqualTo(200);
        assertThat(replay.headers().firstValue("Idempotent-Replayed")).contains("true");
        assertThat(replay.body()).isEqualTo(first.body());

        assertThat(pay(token, key, KNOWN_KEY, "99.00").statusCode()).isEqualTo(409);
    }

    @Test
    void parallelRetriesCreateASinglePayment() throws Exception {
        String customer = Tokens.newCustomerId();
        String token = Tokens.valid(customer, "PF");
        UUID key = UUID.randomUUID();
        List<HttpResponse<String>> responses =
                PixLookupIT.inParallel(20, () -> pay(token, key, KNOWN_KEY, "7.00"));

        assertThat(responses).filteredOn(response -> response.statusCode() == 201).hasSize(1);
        assertThat(responses).allMatch(response -> response.statusCode() == 201 || response.statusCode() == 200);
        assertThat(new HashSet<>(responses.stream().map(PaymentApiIT::id).toList())).hasSize(1);
        assertThat(jdbc.sql("SELECT count(*) FROM payment WHERE payer_id = ?").param(customer)
                .query(Long.class).single()).isEqualTo(1);
    }

    @Test
    void anotherCustomerGetsTheSameAnswerAsForAMissingPayment() {
        String owner = Tokens.valid(Tokens.newCustomerId(), "PF");
        String other = Tokens.valid(Tokens.newCustomerId(), "PF");
        String id = id(pay(owner, UUID.randomUUID(), KNOWN_KEY, "3.00"));

        HttpResponse<String> foreign = get(PAYMENTS + "/" + id, other);
        HttpResponse<String> missing = get(PAYMENTS + "/" + UUID.randomUUID(), other);
        assertThat(foreign.statusCode()).isEqualTo(404);
        assertThat(foreign.body().replace(id, "")).isEqualTo(
                missing.body().replaceAll("[0-9a-f]{8}-[0-9a-f-]{27}", ""));
        assertThat(get(PAYMENTS, other).body()).doesNotContain(id);
    }

    @Test
    void idempotencyKeyIsScopedToTheCustomer() {
        UUID key = UUID.randomUUID();
        String first = id(pay(Tokens.valid(Tokens.newCustomerId(), "PF"), key, KNOWN_KEY, "3.00"));
        HttpResponse<String> second = pay(Tokens.valid(Tokens.newCustomerId(), "PF"), key, KNOWN_KEY, "3.00");
        assertThat(second.statusCode()).isEqualTo(201);
        assertThat(id(second)).isNotEqualTo(first);
    }

    @Test
    void listsWithPaginationLimits() {
        String token = Tokens.valid(Tokens.newCustomerId(), "PJ");
        for (int i = 1; i <= 3; i++) {
            pay(token, UUID.randomUUID(), KNOWN_KEY, i + ".00");
        }
        assertThat(get(PAYMENTS + "?size=2", token).body()).contains("\"hasNext\":true");
        assertThat(get(PAYMENTS + "?size=2&page=1", token).body()).contains("\"hasNext\":false");
        assertThat(get(PAYMENTS + "?size=101", token).statusCode()).isEqualTo(400);
        assertThat(get(PAYMENTS + "?page=-1", token).statusCode()).isEqualTo(400);
        assertThat(get(PAYMENTS + "/nao-e-uuid", token).statusCode()).isEqualTo(400);
    }

    @ParameterizedTest
    @ValueSource(strings = {
        "{\"pixKey\":\"ana.lima@example.com\",\"amount\":0}",
        "{\"pixKey\":\"ana.lima@example.com\",\"amount\":-5}",
        "{\"pixKey\":\"ana.lima@example.com\",\"amount\":1.001}",
        "{\"pixKey\":\"ana.lima@example.com\",\"amount\":100000.01}",
        "{\"pixKey\":\"ana.lima@example.com\",\"amount\":1e999999999}",
        "{\"pixKey\":\"ana.lima@example.com\",\"amount\":1,\"payerId\":\"outro\"}",
        "{\"pixKey\":\"ana.lima@example.com\",\"amount\":1,\"description\":\"linha\\nfalsa\"}",
        "{\"pixKey\":\"\",\"amount\":1}",
        "{\"amount\":1}",
        "{invalido"
    })
    void rejectsInvalidBodies(String body) {
        HttpResponse<String> response = post(PAYMENTS, Tokens.valid(Tokens.newCustomerId(), "PF"), body,
                "Idempotency-Key", UUID.randomUUID().toString());
        assertThat(response.statusCode()).isEqualTo(400);
        assertThat(response.headers().firstValue("Content-Type").orElseThrow()).contains("problem+json");
        assertThat(response.body()).doesNotContain("ana.lima").doesNotContain("br.com.paynorte")
                .doesNotContain("Exception").doesNotContain("outro");
    }

    @Test
    void requiresIdempotencyKey() {
        String token = Tokens.valid(Tokens.newCustomerId(), "PF");
        String body = "{\"pixKey\":\"" + KNOWN_KEY + "\",\"amount\":1}";
        assertThat(post(PAYMENTS, token, body).statusCode()).isEqualTo(400);
        assertThat(post(PAYMENTS, token, body, "Idempotency-Key", "1").statusCode()).isEqualTo(400);
    }

    @Test
    void rejectsLargeAndUndeclaredBodies() {
        String token = Tokens.valid(Tokens.newCustomerId(), "PF");
        assertThat(post(PAYMENTS, token, "x".repeat(16_385)).statusCode()).isEqualTo(413);
        HttpResponse<String> chunked = send(request("local.server.port", PAYMENTS, token)
                .header("Content-Type", "application/json")
                .POST(BodyPublishers.ofInputStream(() -> new ByteArrayInputStream("{}".getBytes()))));
        assertThat(chunked.statusCode()).isEqualTo(411);
    }

    private static String id(HttpResponse<String> response) {
        Matcher matcher = ID.matcher(response.body());
        assertThat(matcher.find()).as("resposta com id: %s", response.statusCode()).isTrue();
        return matcher.group(1);
    }
}
