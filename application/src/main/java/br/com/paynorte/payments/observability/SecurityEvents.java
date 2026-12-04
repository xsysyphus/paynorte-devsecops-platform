package br.com.paynorte.payments.observability;

import br.com.paynorte.payments.domain.Customer;
import br.com.paynorte.payments.domain.LookupResult;
import br.com.paynorte.payments.domain.PixKeyType;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import java.util.Arrays;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Eventos de segurança em log estruturado e em métrica.
 *
 * <p>Nunca registra chave Pix, token nem nome. Os rótulos das métricas são conjuntos fechados: nenhum valor do
 * cliente vira rótulo, para não explodir a cardinalidade.
 */
@Component
public class SecurityEvents {

    public enum AuthFailure {
        MISSING, INVALID, FORBIDDEN;

        private String tag() {
            return name().toLowerCase(java.util.Locale.ROOT);
        }
    }

    private static final Logger LOG = LoggerFactory.getLogger("security-events");

    private final Map<String, Counter> lookups;
    private final Map<AuthFailure, Counter> authFailures;
    private final Counter enumeration;

    public SecurityEvents(MeterRegistry registry) {
        this.lookups = Arrays.asList("found", "not_found", "blocked", "invalid").stream()
                .collect(Collectors.toUnmodifiableMap(Function.identity(),
                        outcome -> Counter.builder("pix.key.lookups")
                                .description("Consultas de chave Pix por resultado")
                                .tag("outcome", outcome).register(registry)));
        this.authFailures = Arrays.stream(AuthFailure.values())
                .collect(Collectors.toUnmodifiableMap(Function.identity(),
                        reason -> Counter.builder("security.auth.failures")
                                .description("Falhas de autenticação e autorização")
                                .tag("reason", reason.tag()).register(registry)));
        this.enumeration = Counter.builder("security.suspicious.events")
                .description("Eventos suspeitos detectados pela aplicação")
                .tag("type", "pix_enumeration").register(registry);
    }

    public void pixLookup(Customer customer, PixKeyType type, LookupResult result) {
        String outcome = switch (result) {
            case LookupResult.Found _ -> "found";
            case LookupResult.NotFound _ -> "not_found";
            case LookupResult.Blocked _ -> "blocked";
        };
        lookups.get(outcome).increment();
        LOG.atInfo()
                .addKeyValue("event.action", "pix_key_lookup")
                .addKeyValue("event.outcome", outcome)
                .addKeyValue("customer.id", customer.id())
                .addKeyValue("customer.type", customer.type().name())
                .addKeyValue("pix.key_type", type.name())
                .log("consulta de chave Pix");
        if (result instanceof LookupResult.Blocked) {
            enumeration.increment();
            LOG.atWarn()
                    .addKeyValue("event.action", "pix_enumeration_suspected")
                    .addKeyValue("event.outcome", "blocked")
                    .addKeyValue("customer.id", customer.id())
                    .log("balde antivarredura esgotado");
        }
    }

    public void invalidPixKey(Customer customer) {
        lookups.get("invalid").increment();
        LOG.atInfo()
                .addKeyValue("event.action", "pix_key_lookup")
                .addKeyValue("event.outcome", "invalid")
                .addKeyValue("customer.id", customer.id())
                .log("chave Pix com formato inválido");
    }

    public void authFailure(AuthFailure reason) {
        authFailures.get(reason).increment();
        LOG.atWarn()
                .addKeyValue("event.action", "authentication")
                .addKeyValue("event.outcome", "failure")
                .addKeyValue("event.reason", reason.tag())
                .log("acesso recusado");
    }
}
