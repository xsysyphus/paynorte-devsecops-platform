package br.com.paynorte.payments.support;

import com.nimbusds.jose.JOSEException;
import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.JWSHeader;
import com.nimbusds.jose.JWSSigner;
import com.nimbusds.jose.crypto.MACSigner;
import com.nimbusds.jose.crypto.RSASSASigner;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.PlainJWT;
import com.nimbusds.jwt.SignedJWT;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.NoSuchAlgorithmException;
import java.time.Instant;
import java.util.Base64;
import java.util.Date;
import java.util.UUID;
import java.util.function.Consumer;

/** Emite tokens de teste com um par de chaves criado em memória a cada execução. */
public final class Tokens {

    public static final String ISSUER = "https://idp.paynorte.example";
    public static final String AUDIENCE = "paynorte-payments-api";
    public static final String ALL_SCOPES = "payments:read payments:write pix:lookup";

    private static final KeyPair TRUSTED = newKeyPair();
    private static final KeyPair ATTACKER = newKeyPair();

    private Tokens() {
    }

    public static String newCustomerId() {
        return "cliente-" + UUID.randomUUID();
    }

    public static String valid(String subject, String type) {
        return signed(TRUSTED, subject, type, claims -> { });
    }

    public static String customized(Consumer<JWTClaimsSet.Builder> change) {
        return signed(TRUSTED, newCustomerId(), "PF", change);
    }

    public static String signedByAttacker() {
        return signed(ATTACKER, newCustomerId(), "PF", claims -> { });
    }

    public static String unsigned() {
        return new PlainJWT(claims(newCustomerId(), "PF", change -> { })).serialize();
    }

    /** Ataque de confusão de algoritmo: HMAC usando a chave pública como segredo. */
    public static String hmacWithPublicKey() {
        try {
            return sign(JWSAlgorithm.HS256, new MACSigner(publicKeyPem().getBytes(StandardCharsets.UTF_8)),
                    claims(newCustomerId(), "PF", change -> { }));
        } catch (JOSEException e) {
            throw new IllegalStateException(e);
        }
    }

    public static Path writePublicKey() {
        try {
            Path file = Files.createTempFile("jwt-public", ".pem");
            file.toFile().deleteOnExit();
            return Files.writeString(file, publicKeyPem());
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    private static String signed(KeyPair key, String subject, String type, Consumer<JWTClaimsSet.Builder> change) {
        return sign(JWSAlgorithm.RS256, new RSASSASigner(key.getPrivate()), claims(subject, type, change));
    }

    private static String sign(JWSAlgorithm algorithm, JWSSigner signer, JWTClaimsSet claims) {
        try {
            SignedJWT jwt = new SignedJWT(new JWSHeader(algorithm), claims);
            jwt.sign(signer);
            return jwt.serialize();
        } catch (JOSEException e) {
            throw new IllegalStateException(e);
        }
    }

    private static JWTClaimsSet claims(String subject, String type, Consumer<JWTClaimsSet.Builder> change) {
        Instant now = Instant.now();
        JWTClaimsSet.Builder builder = new JWTClaimsSet.Builder().issuer(ISSUER).audience(AUDIENCE).subject(subject)
                .claim("customer_type", type).claim("scope", ALL_SCOPES)
                .issueTime(Date.from(now)).expirationTime(Date.from(now.plusSeconds(600)));
        change.accept(builder);
        return builder.build();
    }

    private static String publicKeyPem() {
        return "-----BEGIN PUBLIC KEY-----\n"
                + Base64.getMimeEncoder(64, new byte[] {'\n'}).encodeToString(TRUSTED.getPublic().getEncoded())
                + "\n-----END PUBLIC KEY-----\n";
    }

    private static KeyPair newKeyPair() {
        try {
            KeyPairGenerator generator = KeyPairGenerator.getInstance("RSA");
            generator.initialize(2048);
            return generator.generateKeyPair();
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
