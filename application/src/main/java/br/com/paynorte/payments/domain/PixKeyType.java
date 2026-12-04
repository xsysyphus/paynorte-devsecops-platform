package br.com.paynorte.payments.domain;

import java.util.Arrays;
import java.util.Optional;
import java.util.regex.Pattern;

/** Formatos de chave Pix aceitos. A conferência é só de formato; a existência é do diretório. */
public enum PixKeyType {
    CPF("[0-9]{11}", AntiScanPolicy.DOCUMENT_EVP),
    CNPJ("[0-9A-Z]{12}[0-9]{2}", AntiScanPolicy.DOCUMENT_EVP),
    PHONE("\\+[1-9][0-9]{9,13}", AntiScanPolicy.EMAIL_PHONE),
    EVP("[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", AntiScanPolicy.DOCUMENT_EVP),
    // quantificadores possessivos: sem retrocesso, logo sem ReDoS
    EMAIL("[a-z0-9.!#$&'*+/=?^_`{|}~-]{1,64}+@[a-z0-9-]{1,63}+(?:\\.[a-z0-9-]{1,63}+)++", AntiScanPolicy.EMAIL_PHONE);

    public static final int MAX_LENGTH = 77;

    private final Pattern pattern;
    private final AntiScanPolicy policy;

    PixKeyType(String regex, AntiScanPolicy policy) {
        this.pattern = Pattern.compile(regex);
        this.policy = policy;
    }

    public AntiScanPolicy policy() {
        return policy;
    }

    public static Optional<PixKeyType> detect(String key) {
        if (key == null || key.length() > MAX_LENGTH) {
            return Optional.empty();
        }
        return Arrays.stream(values()).filter(type -> type.pattern.matcher(key).matches()).findFirst();
    }
}
