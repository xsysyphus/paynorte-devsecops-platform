package br.com.paynorte.payments.config;

import jakarta.validation.constraints.AssertTrue;
import jakarta.validation.constraints.NotBlank;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.core.io.Resource;
import org.springframework.util.StringUtils;
import org.springframework.validation.annotation.Validated;

@Validated
@ConfigurationProperties("paynorte.security.jwt")
public record JwtProperties(
        @NotBlank String issuer,
        @NotBlank String audience,
        String jwkSetUri,
        Resource publicKeyLocation) {

    public boolean usesJwkSet() {
        return StringUtils.hasText(jwkSetUri);
    }

    @AssertTrue(message = "informe exatamente um: jwk-set-uri ou public-key-location")
    public boolean isExactlyOneKeySource() {
        return usesJwkSet() != (publicKeyLocation != null);
    }
}
