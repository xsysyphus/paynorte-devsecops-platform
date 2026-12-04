package br.com.paynorte.payments.repository;

import br.com.paynorte.payments.domain.AntiScanPolicy;
import br.com.paynorte.payments.domain.TokenBucket;
import java.time.Instant;
import java.util.Optional;

/** Estado antivarredura compartilhado entre réplicas. Use sempre dentro de uma transação. */
public interface AntiScanRepository {

    /** Cria o balde se preciso e bloqueia a linha até o fim da transação. */
    TokenBucket lock(String subject, AntiScanPolicy policy, TokenBucket initial);

    void save(String subject, AntiScanPolicy policy, TokenBucket bucket);

    void recordLookup(String subject, String key, AntiScanPolicy policy, Instant now);

    /** Indica se há consulta encontrada, recente e ainda não usada em pagamento. */
    boolean hasPendingLookup(String subject, String key, Instant since);

    /** Marca uma consulta ainda não creditada, feita depois de {@code since}, e devolve sua política. */
    Optional<AntiScanPolicy> claimCredit(String subject, String key, Instant since, Instant now);
}
