package br.com.paynorte.payments.dto;

import static org.assertj.core.api.Assertions.assertThat;

import java.math.BigDecimal;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class PixKeyResponseTest {

    @ParameterizedTest
    @CsvSource({"Ana Lima, Ana L***", "Ana Maria Lima, Ana M*** L***", "Ana, Ana"})
    void masksOwnerName(String name, String expected) {
        assertThat(PixKeyResponse.mask(name)).isEqualTo(expected);
    }

    @Test
    void requestsNeverPrintThePixKey() {
        assertThat(new PixKeyLookupRequest("ana@example.com").toString()).doesNotContain("ana@");
        assertThat(new CreatePaymentRequest("ana@example.com", BigDecimal.ONE, "segredo").toString())
                .doesNotContain("ana@").doesNotContain("segredo");
    }
}
