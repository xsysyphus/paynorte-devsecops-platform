package br.com.paynorte.payments.controller;

import br.com.paynorte.payments.dto.CreatePaymentRequest;
import br.com.paynorte.payments.dto.PageResponse;
import br.com.paynorte.payments.dto.PaymentResponse;
import br.com.paynorte.payments.security.AuthenticatedCustomer;
import br.com.paynorte.payments.service.PaymentService;
import br.com.paynorte.payments.service.PaymentService.Creation;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import java.net.URI;
import java.util.UUID;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/payments")
class PaymentController {

    private final PaymentService service;

    PaymentController(PaymentService service) {
        this.service = service;
    }

    @PostMapping
    ResponseEntity<PaymentResponse> create(@AuthenticationPrincipal Jwt jwt,
            @RequestHeader("Idempotency-Key") UUID idempotencyKey,
            @Valid @RequestBody CreatePaymentRequest request) {
        Creation creation = service.create(AuthenticatedCustomer.from(jwt), idempotencyKey, request);
        if (creation.replayed()) {
            return ResponseEntity.ok().header("Idempotent-Replayed", "true").body(creation.payment());
        }
        return ResponseEntity.created(URI.create("/api/v1/payments/" + creation.payment().id()))
                .body(creation.payment());
    }

    @GetMapping("/{id}")
    PaymentResponse get(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID id) {
        return service.get(AuthenticatedCustomer.from(jwt), id);
    }

    @GetMapping
    PageResponse<PaymentResponse> list(@AuthenticationPrincipal Jwt jwt,
            @RequestParam(defaultValue = "0") @Min(0) @Max(1000) int page,
            @RequestParam(defaultValue = "20") @Min(1) @Max(100) int size) {
        return service.list(AuthenticatedCustomer.from(jwt), page, size);
    }
}
