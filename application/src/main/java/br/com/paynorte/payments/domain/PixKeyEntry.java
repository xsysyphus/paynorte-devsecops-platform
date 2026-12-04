package br.com.paynorte.payments.domain;

public record PixKeyEntry(String key, PixKeyType type, String ownerName, String institution) {
}
