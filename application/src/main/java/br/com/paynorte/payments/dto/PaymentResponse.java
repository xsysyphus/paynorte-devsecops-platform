package br.com.paynorte.payments.dto;

import br.com.paynorte.payments.domain.Payment;
import br.com.paynorte.payments.domain.PaymentStatus;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

public record PaymentResponse(
        UUID id, String pixKey, BigDecimal amount, String description, PaymentStatus status, Instant createdAt) {

    public static PaymentResponse from(Payment payment) {
        return new PaymentResponse(payment.id(), payment.pixKey(), payment.amount(), payment.description(),
                payment.status(), payment.createdAt());
    }
}
