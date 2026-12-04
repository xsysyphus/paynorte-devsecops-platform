package br.com.paynorte.payments.repository;

import br.com.paynorte.payments.domain.Payment;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

/** Toda leitura exige o pagador: não existe busca de pagamento sem dono. */
public interface PaymentRepository {

    /** Insere o pagamento. Devolve {@code false} se a chave de idempotência já foi usada pelo pagador. */
    boolean insertIfAbsent(Payment payment);

    Optional<Payment> findByIdempotencyKey(String payerId, UUID idempotencyKey);

    Optional<Payment> findByIdAndPayer(UUID id, String payerId);

    List<Payment> findByPayer(String payerId, int limit, long offset);
}
