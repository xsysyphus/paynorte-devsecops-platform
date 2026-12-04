package br.com.paynorte.payments.observability;

import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.stereotype.Component;

@Component
public class PaymentMetrics {

    private final Counter accepted;
    private final Counter replayed;
    private final Counter rejected;

    public PaymentMetrics(MeterRegistry registry) {
        this.accepted = counter(registry, "accepted");
        this.replayed = counter(registry, "replayed");
        this.rejected = counter(registry, "rejected");
    }

    public void accepted() {
        accepted.increment();
    }

    public void replayed() {
        replayed.increment();
    }

    public void rejected() {
        rejected.increment();
    }

    private static Counter counter(MeterRegistry registry, String outcome) {
        return Counter.builder("payments.requests")
                .description("Pedidos de pagamento por resultado")
                .tag("outcome", outcome)
                .register(registry);
    }
}
