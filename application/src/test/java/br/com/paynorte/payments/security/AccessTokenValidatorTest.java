package br.com.paynorte.payments.security;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Instant;
import java.util.List;
import java.util.function.Consumer;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.security.oauth2.jwt.Jwt;

class AccessTokenValidatorTest {

    private static final Instant NOW = Instant.parse("2026-01-01T00:00:00Z");
    private final AccessTokenValidator validator = new AccessTokenValidator("payments");

    @Test
    void acceptsCompleteToken() {
        assertThat(rejected(builder -> { })).isFalse();
    }

    @Test
    void rejectsTokenWithoutExpirationOrIssueDate() {
        assertThat(rejected(builder -> builder.claims(claims -> claims.remove("exp")))).isTrue();
        assertThat(rejected(builder -> builder.claims(claims -> claims.remove("iat")))).isTrue();
    }

    @Test
    void rejectsLifetimeAboveOneHour() {
        assertThat(rejected(builder -> builder.expiresAt(NOW.plusSeconds(3_601)))).isTrue();
    }

    @Test
    void rejectsMissingOrDifferentAudience() {
        assertThat(rejected(builder -> builder.audience(List.of("outra-api")))).isTrue();
        assertThat(rejected(builder -> builder.claims(claims -> claims.remove("aud")))).isTrue();
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "a b", "cliente\nfalso", "../admin"})
    void rejectsUnsafeSubject(String subject) {
        assertThat(rejected(builder -> builder.subject(subject))).isTrue();
    }

    @Test
    void rejectsMissingSubjectAndUnknownCustomerType() {
        assertThat(rejected(builder -> builder.claims(claims -> claims.remove("sub")))).isTrue();
        assertThat(rejected(builder -> builder.claim("customer_type", "ADMIN"))).isTrue();
        assertThat(rejected(builder -> builder.claims(claims -> claims.remove("customer_type")))).isTrue();
    }

    private boolean rejected(Consumer<Jwt.Builder> change) {
        Jwt.Builder builder = Jwt.withTokenValue("token").header("alg", "RS256")
                .subject("cliente-1").audience(List.of("payments")).claim("customer_type", "PF")
                .issuedAt(NOW).expiresAt(NOW.plusSeconds(3_600));
        change.accept(builder);
        return validator.validate(builder.build()).hasErrors();
    }
}
