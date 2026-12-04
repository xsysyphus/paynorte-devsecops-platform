package br.com.paynorte.payments.service;

import br.com.paynorte.payments.config.AntiScanProperties;
import br.com.paynorte.payments.domain.AntiScanPolicy;
import br.com.paynorte.payments.domain.Customer;
import br.com.paynorte.payments.domain.LookupResult;
import br.com.paynorte.payments.domain.PixKeyEntry;
import br.com.paynorte.payments.domain.PixKeyType;
import br.com.paynorte.payments.domain.TokenBucket;
import br.com.paynorte.payments.exception.InvalidPixKeyException;
import br.com.paynorte.payments.observability.SecurityEvents;
import br.com.paynorte.payments.repository.AntiScanRepository;
import br.com.paynorte.payments.repository.PixKeyDirectory;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.Optional;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Consulta de chave Pix com controle antivarredura por identidade.
 *
 * <p>Segue a regra de contagem do DICT: chave inexistente custa muito mais que chave encontrada, e o pagamento
 * devolve fichas. A linha do balde fica bloqueada durante a consulta, então chamadas paralelas do mesmo
 * cliente são processadas em fila, mesmo em réplicas diferentes.
 */
@Service
public class PixLookupService {

    /** Prazo para uma consulta virar pagamento e devolver ficha. */
    static final Duration LOOKUP_VALIDITY = Duration.ofMinutes(15);

    private final AntiScanRepository antiScan;
    private final PixKeyDirectory directory;
    private final AntiScanProperties properties;
    private final SecurityEvents events;
    private final TransactionTemplate transaction;
    private final Clock clock;

    public PixLookupService(AntiScanRepository antiScan, PixKeyDirectory directory, AntiScanProperties properties,
            SecurityEvents events, TransactionTemplate transaction, Clock clock) {
        this.antiScan = antiScan;
        this.directory = directory;
        this.properties = properties;
        this.events = events;
        this.transaction = transaction;
        this.clock = clock;
    }

    public LookupResult lookup(Customer customer, String key) {
        Optional<PixKeyType> detected = PixKeyType.detect(key);
        if (detected.isEmpty()) {
            events.invalidPixKey(customer);
            throw new InvalidPixKeyException();
        }
        PixKeyType type = detected.get();
        LookupResult result = transaction.execute(status -> debitAndFind(customer, key, type.policy()));
        // evento e métrica só depois do commit: refletem o que foi de fato gravado
        events.pixLookup(customer, type, result);
        return result;
    }

    boolean hasPendingLookup(Customer customer, String key) {
        return Boolean.TRUE.equals(transaction.execute(status ->
                antiScan.hasPendingLookup(customer.id(), key, clock.instant().minus(LOOKUP_VALIDITY))));
    }

    /** Devolve fichas pelo pagamento, no máximo uma vez por consulta encontrada. */
    void creditForPayment(Customer customer, String key) {
        transaction.executeWithoutResult(status -> {
            Instant now = clock.instant();
            antiScan.claimCredit(customer.id(), key, now.minus(LOOKUP_VALIDITY), now)
                    .ifPresent(policy -> credit(customer, policy, now));
        });
    }

    private LookupResult debitAndFind(Customer customer, String key, AntiScanPolicy policy) {
        Instant now = clock.instant();
        AntiScanProperties.Limits limits = properties.limitsFor(customer.type());
        TokenBucket bucket = lockRefilled(customer, policy, limits, now);
        if (!bucket.allows()) {
            return new LookupResult.Blocked(bucket.timeUntilAllowed(limits.refillPerMinute()));
        }
        Optional<PixKeyEntry> entry = directory.find(key);
        int cost = entry.isPresent() ? properties.hitCost() : properties.missCost();
        antiScan.save(customer.id(), policy, bucket.debit(cost));
        if (entry.isEmpty()) {
            return new LookupResult.NotFound();
        }
        antiScan.recordLookup(customer.id(), key, policy, now);
        return new LookupResult.Found(entry.get());
    }

    private void credit(Customer customer, AntiScanPolicy policy, Instant now) {
        AntiScanProperties.Limits limits = properties.limitsFor(customer.type());
        TokenBucket bucket = lockRefilled(customer, policy, limits, now);
        antiScan.save(customer.id(), policy, bucket.credit(limits.paymentCredit(), limits.capacity()));
    }

    private TokenBucket lockRefilled(Customer customer, AntiScanPolicy policy, AntiScanProperties.Limits limits,
            Instant now) {
        return antiScan.lock(customer.id(), policy, TokenBucket.full(limits.capacity(), now))
                .refill(limits.capacity(), limits.refillPerMinute(), now);
    }
}
