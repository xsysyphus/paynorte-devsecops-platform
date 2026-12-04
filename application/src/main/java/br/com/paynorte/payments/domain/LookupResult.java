package br.com.paynorte.payments.domain;

import java.time.Duration;

/**
 * Resultado da consulta de chave. É um valor, e não uma exceção, porque o débito das fichas
 * precisa ser confirmado também quando a chave não existe.
 */
public sealed interface LookupResult {

    record Found(PixKeyEntry entry) implements LookupResult {
    }

    record NotFound() implements LookupResult {
    }

    record Blocked(Duration retryAfter) implements LookupResult {
    }
}
