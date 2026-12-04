package br.com.paynorte.payments.domain;

import java.time.Duration;
import java.time.Instant;

/**
 * Balde de fichas imutável, com saldo em milésimos de ficha.
 *
 * <p>Há permissão enquanto existir ao menos uma ficha. O custo só é conhecido depois da consulta,
 * então um débito maior que o saldo zera o balde.
 */
public record TokenBucket(long milliTokens, Instant updatedAt) {

    private static final long MILLI = 1_000L;
    private static final long MILLIS_PER_MINUTE = 60_000L;

    public static TokenBucket full(int capacity, Instant now) {
        return new TokenBucket(capacity * MILLI, now);
    }

    /** Repõe fichas pelo tempo decorrido. Relógio que anda para trás não gera nem retira fichas. */
    public TokenBucket refill(int capacity, int refillPerMinute, Instant now) {
        long elapsedMillis = Duration.between(updatedAt, now).toMillis();
        if (elapsedMillis <= 0) {
            return this;
        }
        long max = capacity * MILLI;
        long millisToFill = Math.ceilDiv((max - milliTokens) * MILLIS_PER_MINUTE, refillPerMinute * MILLI);
        if (elapsedMillis >= millisToFill) {
            return new TokenBucket(Math.max(max, 0), now);
        }
        long gained = elapsedMillis * refillPerMinute * MILLI / MILLIS_PER_MINUTE;
        if (gained == 0) {
            // mantém o instante anterior para não perder frações em chamadas muito próximas
            return this;
        }
        return new TokenBucket(milliTokens + gained, now);
    }

    public boolean allows() {
        return milliTokens >= MILLI;
    }

    public TokenBucket debit(int tokens) {
        return new TokenBucket(Math.max(0, milliTokens - tokens * MILLI), updatedAt);
    }

    public TokenBucket credit(int tokens, int capacity) {
        return new TokenBucket(Math.min(capacity * MILLI, milliTokens + tokens * MILLI), updatedAt);
    }

    /** Tempo até voltar a existir uma ficha inteira. */
    public Duration timeUntilAllowed(int refillPerMinute) {
        long missing = Math.max(0, MILLI - milliTokens);
        return Duration.ofMillis(Math.ceilDiv(missing * MILLIS_PER_MINUTE, refillPerMinute * MILLI));
    }
}
