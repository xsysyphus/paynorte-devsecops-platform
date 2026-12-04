package br.com.paynorte.payments.service;

import br.com.paynorte.payments.domain.Customer;
import br.com.paynorte.payments.domain.LookupResult;
import br.com.paynorte.payments.domain.Payment;
import br.com.paynorte.payments.domain.PaymentStatus;
import br.com.paynorte.payments.dto.CreatePaymentRequest;
import br.com.paynorte.payments.dto.PageResponse;
import br.com.paynorte.payments.dto.PaymentResponse;
import br.com.paynorte.payments.exception.IdempotencyConflictException;
import br.com.paynorte.payments.exception.LookupBlockedException;
import br.com.paynorte.payments.exception.PaymentNotFoundException;
import br.com.paynorte.payments.exception.UnknownPixKeyException;
import br.com.paynorte.payments.observability.PaymentMetrics;
import br.com.paynorte.payments.repository.PaymentRepository;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Clock;
import java.time.temporal.ChronoUnit;
import java.util.HexFormat;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.stereotype.Service;

/** Pagamentos simulados. Nenhum dinheiro é movimentado. */
@Service
public class PaymentService {

    /** {@code replayed} indica que a resposta é de uma requisição anterior com a mesma chave. */
    public record Creation(PaymentResponse payment, boolean replayed) {
    }

    private final PaymentRepository payments;
    private final PixLookupService lookups;
    private final PaymentMetrics metrics;
    private final Clock clock;

    public PaymentService(PaymentRepository payments, PixLookupService lookups, PaymentMetrics metrics, Clock clock) {
        this.payments = payments;
        this.lookups = lookups;
        this.metrics = metrics;
        this.clock = clock;
    }

    /**
     * Cria um pagamento idempotente.
     *
     * <p>Não há uma transação única de propósito: o débito de fichas precisa ser confirmado mesmo que o pagamento
     * seja recusado. A unicidade fica na restrição do banco, que também resolve requisições simultâneas.
     */
    public Creation create(Customer customer, UUID idempotencyKey, CreatePaymentRequest request) {
        String hash = fingerprint(request);
        Optional<Payment> previous = payments.findByIdempotencyKey(customer.id(), idempotencyKey);
        if (previous.isPresent()) {
            return replay(previous.get(), hash);
        }
        requireKnownKey(customer, request.pixKey());

        Payment payment = new Payment(UUID.randomUUID(), customer.id(), idempotencyKey, hash, request.pixKey(),
                request.amount().setScale(2, RoundingMode.UNNECESSARY), request.description(), PaymentStatus.ACCEPTED,
                // precisão do PostgreSQL: a resposta da criação fica igual à da consulta
                clock.instant().truncatedTo(ChronoUnit.MICROS));
        if (!payments.insertIfAbsent(payment)) {
            return replay(payments.findByIdempotencyKey(customer.id(), idempotencyKey).orElseThrow(), hash);
        }
        lookups.creditForPayment(customer, request.pixKey());
        metrics.accepted();
        return new Creation(PaymentResponse.from(payment), false);
    }

    /** Pagamento inexistente e pagamento de outro cliente têm a mesma resposta. */
    public PaymentResponse get(Customer customer, UUID id) {
        return payments.findByIdAndPayer(id, customer.id())
                .map(PaymentResponse::from)
                .orElseThrow(PaymentNotFoundException::new);
    }

    public PageResponse<PaymentResponse> list(Customer customer, int page, int size) {
        // busca um item a mais para saber se há próxima página, sem COUNT
        List<Payment> found = payments.findByPayer(customer.id(), size + 1, (long) page * size);
        List<PaymentResponse> items = found.stream().limit(size).map(PaymentResponse::from).toList();
        return new PageResponse<>(items, page, size, found.size() > size);
    }

    /** Sem consulta recente, o pagamento consome o mesmo balde: ele não pode servir para testar chaves. */
    private void requireKnownKey(Customer customer, String key) {
        if (lookups.hasPendingLookup(customer, key)) {
            return;
        }
        switch (lookups.lookup(customer, key)) {
            case LookupResult.Found _ -> { }
            case LookupResult.NotFound _ -> {
                metrics.rejected();
                throw new UnknownPixKeyException();
            }
            case LookupResult.Blocked blocked -> {
                metrics.rejected();
                throw new LookupBlockedException(blocked.retryAfter());
            }
        }
    }

    private Creation replay(Payment previous, String hash) {
        if (!MessageDigest.isEqual(previous.requestHash().getBytes(StandardCharsets.US_ASCII),
                hash.getBytes(StandardCharsets.US_ASCII))) {
            metrics.rejected();
            throw new IdempotencyConflictException();
        }
        metrics.replayed();
        return new Creation(PaymentResponse.from(previous), true);
    }

    private static String fingerprint(CreatePaymentRequest request) {
        // o tamanho antes de cada campo impede que combinações diferentes gerem o mesmo texto
        String amount = request.amount().stripTrailingZeros().toPlainString();
        String description = request.description() == null ? "-1:" : field(request.description());
        String canonical = field(request.pixKey()) + field(amount) + description;
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(canonical.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 é obrigatório em toda JVM", e);
        }
    }

    private static String field(String value) {
        return value.length() + ":" + value;
    }
}
