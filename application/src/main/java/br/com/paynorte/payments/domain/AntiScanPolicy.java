package br.com.paynorte.payments.domain;

/** Baldes independentes por família de chave, como ENTRIES_READ_USER_ANTISCAN e _V2 no DICT. */
public enum AntiScanPolicy {
    EMAIL_PHONE,
    DOCUMENT_EVP
}
