package br.com.paynorte.payments.security;

import br.com.paynorte.payments.domain.Customer;
import br.com.paynorte.payments.domain.CustomerType;
import org.springframework.security.oauth2.jwt.Jwt;

/** Converte o token já validado em cliente. A identidade nunca vem do corpo nem da URL. */
public final class AuthenticatedCustomer {

    static final String TYPE_CLAIM = "customer_type";

    private AuthenticatedCustomer() {
    }

    public static Customer from(Jwt jwt) {
        return new Customer(jwt.getSubject(), CustomerType.valueOf(jwt.getClaimAsString(TYPE_CLAIM)));
    }
}
