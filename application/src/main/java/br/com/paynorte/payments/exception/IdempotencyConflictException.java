package br.com.paynorte.payments.exception;

/** Chave de idempotência já usada com outro conteúdo. */
public class IdempotencyConflictException extends RuntimeException {

    private static final long serialVersionUID = 1L;
}
