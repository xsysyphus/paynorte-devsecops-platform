package br.com.paynorte.payments;

import static org.assertj.core.api.Assertions.assertThat;

import br.com.paynorte.payments.support.ApiIntegrationTest;
import br.com.paynorte.payments.support.Tokens;
import java.net.http.HttpResponse;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.stream.IntStream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;

@ExtendWith(OutputCaptureExtension.class)
class PixLookupIT extends ApiIntegrationTest {

    @Test
    void returnsOnlyMinimalMaskedData() {
        HttpResponse<String> response = lookup(Tokens.valid(Tokens.newCustomerId(), "PF"), KNOWN_KEY);
        assertThat(response.statusCode()).isEqualTo(200);
        assertThat(response.body()).contains("Ana L***").doesNotContain("Lima").doesNotContain(KNOWN_KEY);
    }

    @Test
    void blocksEnumerationAfterFiveUnknownKeysAndOnlyForThatCustomer() {
        String attacker = Tokens.valid(Tokens.newCustomerId(), "PF");
        for (int i = 0; i < 5; i++) {
            assertThat(lookup(attacker, unknownEmail()).statusCode()).isEqualTo(404);
        }
        HttpResponse<String> blocked = lookup(attacker, KNOWN_KEY);
        assertThat(blocked.statusCode()).isEqualTo(429);
        assertThat(blocked.headers().firstValueAsLong("Retry-After").orElseThrow()).isBetween(1L, 30L);
        assertThat(blocked.body()).doesNotContain("Ana");

        assertThat(lookup(Tokens.valid(Tokens.newCustomerId(), "PF"), KNOWN_KEY).statusCode()).isEqualTo(200);
    }

    @Test
    void parallelRequestsCannotExceedTheBudget() throws Exception {
        String attacker = Tokens.valid(Tokens.newCustomerId(), "PF");
        List<Integer> statuses = inParallel(40, () -> lookup(attacker, unknownEmail()).statusCode());
        assertThat(statuses).containsOnly(404, 429);
        assertThat(statuses).filteredOn(status -> status == 404).hasSize(5);
    }

    @Test
    void paymentEndpointCannotBeUsedToProbeKeys() {
        String attacker = Tokens.valid(Tokens.newCustomerId(), "PF");
        for (int i = 0; i < 5; i++) {
            assertThat(pay(attacker, UUID.randomUUID(), unknownEmail(), "0.01").statusCode()).isEqualTo(422);
        }
        assertThat(pay(attacker, UUID.randomUUID(), KNOWN_KEY, "0.01").statusCode()).isEqualTo(429);
        assertThat(lookup(attacker, KNOWN_KEY).statusCode()).isEqualTo(429);
    }

    @Test
    void keyFamiliesHaveIndependentBucketsAndBusinessHasMoreRoom() {
        String individual = Tokens.valid(Tokens.newCustomerId(), "PF");
        IntStream.range(0, 5).forEach(i -> lookup(individual, unknownEmail()));
        assertThat(lookup(individual, UUID.randomUUID().toString()).statusCode()).isEqualTo(404);

        String business = Tokens.valid(Tokens.newCustomerId(), "PJ");
        IntStream.range(0, 10).forEach(i ->
                assertThat(lookup(business, unknownEmail()).statusCode()).isEqualTo(404));
    }

    @Test
    void eachLookupGivesCreditOnlyOnce() {
        String customer = Tokens.newCustomerId();
        String token = Tokens.valid(customer, "PF");
        lookup(token, unknownEmail());
        long afterMiss = milliTokens(customer);

        assertThat(lookup(token, KNOWN_KEY).statusCode()).isEqualTo(200);
        UUID idempotencyKey = UUID.randomUUID();
        for (int i = 0; i < 5; i++) {
            assertThat(pay(token, idempotencyKey, KNOWN_KEY, "1.00").statusCode()).isIn(200, 201);
        }

        // a consulta custou 1 e o pagamento devolveu 1; as repetições não devolvem mais nada
        assertThat(milliTokens(customer) - afterMiss).isBetween(0L, 900L);
        assertThat(jdbc.sql("SELECT count(*) FROM pix_lookup WHERE subject = ? AND credited_at IS NOT NULL")
                .param(customer).query(Long.class).single()).isEqualTo(1);
    }

    @Test
    void rejectsInvalidFormat() {
        HttpResponse<String> response = lookup(Tokens.valid(Tokens.newCustomerId(), "PF"), "' OR 1=1 --");
        assertThat(response.statusCode()).isEqualTo(400);
        assertThat(response.body()).doesNotContain("OR 1=1");
    }

    @Test
    void logsAreStructuredAndNeverContainThePixKey(CapturedOutput output) {
        String customer = Tokens.newCustomerId();
        String token = Tokens.valid(customer, "PF");
        String secretKey = "alvo-" + UUID.randomUUID().toString().substring(0, 8) + "@example.com";
        for (int i = 0; i < 6; i++) {
            lookup(token, secretKey);
        }
        pay(token, UUID.randomUUID(), secretKey, "1.00");

        List<String> events = output.getOut().lines().filter(line -> line.contains(customer)).toList();
        assertThat(events).isNotEmpty().allMatch(line -> line.startsWith("{") && line.endsWith("}"));
        assertThat(events).anyMatch(line -> line.contains("pix_enumeration_suspected"));
        assertThat(output.getAll()).doesNotContain(secretKey).doesNotContain(token);
    }

    static <T> List<T> inParallel(int calls, Callable<T> action) throws Exception {
        try (ExecutorService executor = Executors.newVirtualThreadPerTaskExecutor()) {
            List<Future<T>> futures = executor.invokeAll(IntStream.range(0, calls).mapToObj(i -> action).toList());
            List<T> results = new java.util.ArrayList<>();
            for (Future<T> future : futures) {
                results.add(future.get());
            }
            return results;
        }
    }

    private static String unknownEmail() {
        return UUID.randomUUID() + "@example.org";
    }

    private long milliTokens(String customer) {
        return jdbc.sql("SELECT milli_tokens FROM antiscan_bucket WHERE subject = ? AND policy = 'EMAIL_PHONE'")
                .param(customer).query(Long.class).single();
    }
}
