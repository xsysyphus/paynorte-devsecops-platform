package br.com.paynorte.payments.domain;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Duration;
import java.time.Instant;
import org.junit.jupiter.api.Test;

class TokenBucketTest {

    private static final Instant T0 = Instant.parse("2026-01-01T00:00:00Z");

    @Test
    void blocksAfterFiveMissesOnIndividualBucket() {
        TokenBucket bucket = TokenBucket.full(100, T0);
        for (int miss = 0; miss < 5; miss++) {
            assertThat(bucket.allows()).isTrue();
            bucket = bucket.debit(20);
        }
        assertThat(bucket.allows()).isFalse();
        assertThat(bucket.timeUntilAllowed(2)).isEqualTo(Duration.ofSeconds(30));
    }

    @Test
    void refillsOverTimeAndNeverAboveCapacity() {
        TokenBucket empty = new TokenBucket(0, T0);
        assertThat(empty.refill(100, 2, T0.plusSeconds(30)).milliTokens()).isEqualTo(1_000);
        assertThat(empty.refill(100, 2, T0.plus(Duration.ofDays(365_000))).milliTokens()).isEqualTo(100_000);
    }

    @Test
    void keepsFractionsWhenCalledVeryOften() {
        TokenBucket bucket = new TokenBucket(0, T0);
        for (int millis = 1; millis <= 60_000; millis++) {
            bucket = bucket.refill(100, 2, T0.plusMillis(millis));
        }
        assertThat(bucket.milliTokens()).isEqualTo(2_000);
    }

    @Test
    void ignoresClockGoingBackwards() {
        TokenBucket bucket = new TokenBucket(5_000, T0);
        assertThat(bucket.refill(100, 2, T0.minusSeconds(3_600))).isEqualTo(bucket);
    }

    @Test
    void shrinksToNewCapacityWhenLimitIsReduced() {
        TokenBucket bucket = new TokenBucket(1_000_000, T0);
        assertThat(bucket.refill(100, 2, T0.plusSeconds(1)).milliTokens()).isEqualTo(100_000);
    }

    @Test
    void debitStopsAtZeroAndCreditStopsAtCapacity() {
        assertThat(new TokenBucket(5_000, T0).debit(20).milliTokens()).isZero();
        assertThat(new TokenBucket(99_500, T0).credit(2, 100).milliTokens()).isEqualTo(100_000);
        assertThat(TokenBucket.full(1, T0).timeUntilAllowed(2)).isEqualTo(Duration.ZERO);
    }
}
