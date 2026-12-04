package br.com.paynorte.payments.repository;

import br.com.paynorte.payments.domain.Payment;
import br.com.paynorte.payments.domain.PaymentStatus;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

@Repository
class JdbcPaymentRepository implements PaymentRepository {

    private static final String SELECT = """
            SELECT id, payer_id, idempotency_key, request_hash, pix_key, amount, description, status, created_at
              FROM payment
            """;

    private final JdbcClient jdbc;

    JdbcPaymentRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    public boolean insertIfAbsent(Payment payment) {
        return jdbc.sql("""
                        INSERT INTO payment (id, payer_id, idempotency_key, request_hash, pix_key, amount,
                                             description, status, created_at)
                        VALUES (:id, :payer, :idempotencyKey, :requestHash, :pixKey, :amount,
                                :description, :status, :createdAt)
                        ON CONFLICT ON CONSTRAINT payment_idempotency DO NOTHING
                        """)
                .param("id", payment.id())
                .param("payer", payment.payerId())
                .param("idempotencyKey", payment.idempotencyKey())
                .param("requestHash", payment.requestHash())
                .param("pixKey", payment.pixKey())
                .param("amount", payment.amount())
                .param("description", payment.description())
                .param("status", payment.status().name())
                .param("createdAt", payment.createdAt().atOffset(ZoneOffset.UTC))
                .update() == 1;
    }

    @Override
    public Optional<Payment> findByIdempotencyKey(String payerId, UUID idempotencyKey) {
        return jdbc.sql(SELECT + " WHERE payer_id = :payer AND idempotency_key = :key")
                .param("payer", payerId)
                .param("key", idempotencyKey)
                .query(JdbcPaymentRepository::map)
                .optional();
    }

    @Override
    public Optional<Payment> findByIdAndPayer(UUID id, String payerId) {
        return jdbc.sql(SELECT + " WHERE id = :id AND payer_id = :payer")
                .param("id", id)
                .param("payer", payerId)
                .query(JdbcPaymentRepository::map)
                .optional();
    }

    @Override
    public List<Payment> findByPayer(String payerId, int limit, long offset) {
        return jdbc.sql(SELECT + " WHERE payer_id = :payer ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :offset")
                .param("payer", payerId)
                .param("limit", limit)
                .param("offset", offset)
                .query(JdbcPaymentRepository::map)
                .list();
    }

    private static Payment map(ResultSet rs, int row) throws SQLException {
        return new Payment(
                rs.getObject("id", UUID.class),
                rs.getString("payer_id"),
                rs.getObject("idempotency_key", UUID.class),
                rs.getString("request_hash"),
                rs.getString("pix_key"),
                rs.getBigDecimal("amount"),
                rs.getString("description"),
                PaymentStatus.valueOf(rs.getString("status")),
                rs.getObject("created_at", OffsetDateTime.class).toInstant());
    }
}
