package br.com.paynorte.payments.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertTimeoutPreemptively;

import java.time.Duration;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.NullSource;
import org.junit.jupiter.params.provider.ValueSource;

class PixKeyTypeTest {

    @ParameterizedTest
    @CsvSource({
        "00000000000, CPF, DOCUMENT_EVP",
        "12ABC34501DE35, CNPJ, DOCUMENT_EVP",
        "+5500900000001, PHONE, EMAIL_PHONE",
        "6f1c1c52-0b5e-4d0e-9a57-3c1f5f0a0001, EVP, DOCUMENT_EVP",
        "ana.lima@example.com, EMAIL, EMAIL_PHONE"
    })
    void detectsTypeAndPolicy(String key, PixKeyType type, AntiScanPolicy policy) {
        assertThat(PixKeyType.detect(key)).contains(type);
        assertThat(type.policy()).isEqualTo(policy);
    }

    @ParameterizedTest
    @NullSource
    @ValueSource(strings = {"", " ", "123", "a@b", "ana@example.com\n", "' OR 1=1 --", "+00000000000", "ANA@EXAMPLE.COM"})
    void rejectsInvalidFormat(String key) {
        assertThat(PixKeyType.detect(key)).isEmpty();
    }

    @Test
    void rejectsLongInputWithoutCatastrophicBacktracking() {
        assertTimeoutPreemptively(Duration.ofSeconds(1), () -> {
            assertThat(PixKeyType.detect("a".repeat(1_000_000))).isEmpty();
            assertThat(PixKeyType.detect("a@" + "a.".repeat(37) + "!")).isEmpty();
        });
    }
}
