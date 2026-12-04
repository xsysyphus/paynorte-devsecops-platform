package br.com.paynorte.payments.config;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.core.io.Resource;

class JwtPropertiesTest {

    private static final Resource KEY = new ByteArrayResource(new byte[0]);

    @Test
    void requiresExactlyOneKeySource() {
        assertThat(properties("https://idp.example/jwks", null).isExactlyOneKeySource()).isTrue();
        assertThat(properties("", KEY).isExactlyOneKeySource()).isTrue();
        assertThat(properties("", null).isExactlyOneKeySource()).isFalse();
        assertThat(properties("https://idp.example/jwks", KEY).isExactlyOneKeySource()).isFalse();
    }

    private static JwtProperties properties(String jwks, Resource key) {
        return new JwtProperties("https://idp.example", "payments", jwks, key);
    }
}
