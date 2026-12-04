package br.com.paynorte.payments.dto;

import br.com.paynorte.payments.domain.PixKeyEntry;
import br.com.paynorte.payments.domain.PixKeyType;
import java.util.Arrays;
import java.util.stream.Collectors;

/** Devolve só o necessário para o pagador conferir o destinatário. */
public record PixKeyResponse(PixKeyType type, String ownerName, String institution) {

    public static PixKeyResponse from(PixKeyEntry entry) {
        return new PixKeyResponse(entry.type(), mask(entry.ownerName()), entry.institution());
    }

    /** Mantém o primeiro nome e só a inicial dos demais: "Ana Lima" vira "Ana L***". */
    static String mask(String name) {
        String[] parts = name.strip().split("\\s+");
        if (parts.length == 1) {
            return parts[0];
        }
        return parts[0] + " " + Arrays.stream(parts).skip(1)
                .map(part -> part.substring(0, 1) + "***")
                .collect(Collectors.joining(" "));
    }
}
