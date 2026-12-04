package br.com.paynorte.payments.config;

import br.com.paynorte.payments.domain.CustomerType;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.PositiveOrZero;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.validation.annotation.Validated;

@Validated
@ConfigurationProperties("paynorte.antiscan")
public record AntiScanProperties(
        @Positive int hitCost,
        @Positive int missCost,
        @NotNull @Valid Limits individual,
        @NotNull @Valid Limits business) {

    public record Limits(
            @Positive int capacity,
            @Positive int refillPerMinute,
            @PositiveOrZero int paymentCredit) {
    }

    public Limits limitsFor(CustomerType type) {
        return type == CustomerType.PJ ? business : individual;
    }
}
