package br.com.paynorte.payments.domain;

/** Cliente autenticado. O {@code id} é o {@code sub} do token, opaco e sem dado pessoal. */
public record Customer(String id, CustomerType type) {
}
