package br.com.paynorte.payments.dto;

import br.com.paynorte.payments.domain.PixKeyType;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/** A chave vem no corpo, e não na URL, para não aparecer em logs de acesso, do ALB ou do WAF. */
public record PixKeyLookupRequest(@NotBlank @Size(max = PixKeyType.MAX_LENGTH) String key) {

    @Override
    public String toString() {
        return "PixKeyLookupRequest[key=***]";
    }
}
