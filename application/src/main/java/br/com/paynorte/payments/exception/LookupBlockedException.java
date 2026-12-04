package br.com.paynorte.payments.exception;

import java.time.Duration;

/** O balde antivarredura do cliente está sem fichas. */
public class LookupBlockedException extends RuntimeException {

    private static final long serialVersionUID = 1L;

    private final Duration retryAfter;

    public LookupBlockedException(Duration retryAfter) {
        this.retryAfter = retryAfter;
    }

    /** Segundos para o cabeçalho Retry-After, sempre ao menos 1. */
    public long retryAfterSeconds() {
        return Math.max(1, Math.ceilDiv(retryAfter.toMillis(), 1_000L));
    }
}
