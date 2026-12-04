package br.com.paynorte.payments.security;

import br.com.paynorte.payments.domain.CustomerType;
import java.time.Duration;
import java.time.Instant;
import java.util.Arrays;
import java.util.regex.Pattern;
import org.springframework.security.oauth2.core.OAuth2Error;
import org.springframework.security.oauth2.core.OAuth2TokenValidator;
import org.springframework.security.oauth2.core.OAuth2TokenValidatorResult;
import org.springframework.security.oauth2.jwt.Jwt;

/** Regras da PayNorte além de assinatura, emissor e prazo, que são validados pelo Spring Security. */
class AccessTokenValidator implements OAuth2TokenValidator<Jwt> {

    static final Duration MAX_LIFETIME = Duration.ofHours(1);
    private static final Pattern SUBJECT = Pattern.compile("[A-Za-z0-9_-]{1,64}");
    private static final OAuth2Error INVALID = new OAuth2Error("invalid_token", "token recusado", null);

    private final String audience;

    AccessTokenValidator(String audience) {
        this.audience = audience;
    }

    @Override
    public OAuth2TokenValidatorResult validate(Jwt token) {
        boolean valid = hasAudience(token) && hasBoundedLifetime(token) && hasCustomer(token);
        return valid ? OAuth2TokenValidatorResult.success() : OAuth2TokenValidatorResult.failure(INVALID);
    }

    private boolean hasAudience(Jwt token) {
        return token.getAudience() != null && token.getAudience().contains(audience);
    }

    /** Sem esta regra, um token sem {@code exp} poderia valer para sempre. */
    private static boolean hasBoundedLifetime(Jwt token) {
        Instant issuedAt = token.getIssuedAt();
        Instant expiresAt = token.getExpiresAt();
        return issuedAt != null && expiresAt != null
                && Duration.between(issuedAt, expiresAt).compareTo(MAX_LIFETIME) <= 0;
    }

    private static boolean hasCustomer(Jwt token) {
        String type = token.getClaimAsString(AuthenticatedCustomer.TYPE_CLAIM);
        return token.getSubject() != null && SUBJECT.matcher(token.getSubject()).matches()
                && Arrays.stream(CustomerType.values()).anyMatch(known -> known.name().equals(type));
    }
}
