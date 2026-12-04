package br.com.paynorte.payments.domain;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

public record Payment(
        UUID id,
        String payerId,
        UUID idempotencyKey,
        String requestHash,
        String pixKey,
        BigDecimal amount,
        String description,
        PaymentStatus status,
        Instant createdAt) {
}
