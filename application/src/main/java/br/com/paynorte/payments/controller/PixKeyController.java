package br.com.paynorte.payments.controller;

import br.com.paynorte.payments.domain.LookupResult;
import br.com.paynorte.payments.dto.PixKeyLookupRequest;
import br.com.paynorte.payments.dto.PixKeyResponse;
import br.com.paynorte.payments.exception.LookupBlockedException;
import br.com.paynorte.payments.security.AuthenticatedCustomer;
import br.com.paynorte.payments.service.PixLookupService;
import jakarta.validation.Valid;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/pix/keys")
class PixKeyController {

    private final PixLookupService service;

    PixKeyController(PixLookupService service) {
        this.service = service;
    }

    @PostMapping("/lookup")
    ResponseEntity<PixKeyResponse> lookup(@AuthenticationPrincipal Jwt jwt,
            @Valid @RequestBody PixKeyLookupRequest request) {
        return switch (service.lookup(AuthenticatedCustomer.from(jwt), request.key())) {
            case LookupResult.Found found -> ResponseEntity.ok(PixKeyResponse.from(found.entry()));
            case LookupResult.NotFound _ -> ResponseEntity.notFound().build();
            case LookupResult.Blocked blocked -> throw new LookupBlockedException(blocked.retryAfter());
        };
    }
}
