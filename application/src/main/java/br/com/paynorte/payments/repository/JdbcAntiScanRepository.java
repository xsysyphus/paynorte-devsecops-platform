package br.com.paynorte.payments.repository;

import br.com.paynorte.payments.domain.AntiScanPolicy;
import br.com.paynorte.payments.domain.TokenBucket;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.Optional;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

@Repository
@Transactional(propagation = Propagation.MANDATORY)
class JdbcAntiScanRepository implements AntiScanRepository {

    private final JdbcClient jdbc;

    JdbcAntiScanRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    public TokenBucket lock(String subject, AntiScanPolicy policy, TokenBucket initial) {
        jdbc.sql("""
                        INSERT INTO antiscan_bucket (subject, policy, milli_tokens, updated_at)
                        VALUES (:subject, :policy, :tokens, :updatedAt)
                        ON CONFLICT (subject, policy) DO NOTHING
                        """)
                .param("subject", subject)
                .param("policy", policy.name())
                .param("tokens", initial.milliTokens())
                .param("updatedAt", utc(initial.updatedAt()))
                .update();
        return jdbc.sql("""
                        SELECT milli_tokens, updated_at
                          FROM antiscan_bucket
                         WHERE subject = :subject AND policy = :policy
                           FOR UPDATE
                        """)
                .param("subject", subject)
                .param("policy", policy.name())
                .query((rs, row) -> new TokenBucket(
                        rs.getLong("milli_tokens"),
                        rs.getObject("updated_at", OffsetDateTime.class).toInstant()))
                .single();
    }

    @Override
    public void save(String subject, AntiScanPolicy policy, TokenBucket bucket) {
        jdbc.sql("""
                        UPDATE antiscan_bucket
                           SET milli_tokens = :tokens, updated_at = :updatedAt
                         WHERE subject = :subject AND policy = :policy
                        """)
                .param("tokens", bucket.milliTokens())
                .param("updatedAt", utc(bucket.updatedAt()))
                .param("subject", subject)
                .param("policy", policy.name())
                .update();
    }

    @Override
    public void recordLookup(String subject, String key, AntiScanPolicy policy, Instant now) {
        jdbc.sql("""
                        INSERT INTO pix_lookup (subject, key_value, policy, created_at)
                        VALUES (:subject, :key, :policy, :now)
                        """)
                .param("subject", subject)
                .param("key", key)
                .param("policy", policy.name())
                .param("now", utc(now))
                .update();
    }

    @Override
    public boolean hasPendingLookup(String subject, String key, Instant since) {
        return jdbc.sql("""
                        SELECT EXISTS (SELECT 1
                                         FROM pix_lookup
                                        WHERE subject = :subject AND key_value = :key
                                          AND credited_at IS NULL AND created_at >= :since)
                        """)
                .param("subject", subject)
                .param("key", key)
                .param("since", utc(since))
                .query(Boolean.class)
                .single();
    }

    @Override
    public Optional<AntiScanPolicy> claimCredit(String subject, String key, Instant since, Instant now) {
        return jdbc.sql("""
                        UPDATE pix_lookup
                           SET credited_at = :now
                         WHERE id = (SELECT id
                                       FROM pix_lookup
                                      WHERE subject = :subject AND key_value = :key
                                        AND credited_at IS NULL AND created_at >= :since
                                      ORDER BY created_at
                                      LIMIT 1
                                        FOR UPDATE SKIP LOCKED)
                        RETURNING policy
                        """)
                .param("now", utc(now))
                .param("subject", subject)
                .param("key", key)
                .param("since", utc(since))
                .query((rs, row) -> AntiScanPolicy.valueOf(rs.getString("policy")))
                .optional();
    }

    private static OffsetDateTime utc(Instant instant) {
        return instant.atOffset(ZoneOffset.UTC);
    }
}
