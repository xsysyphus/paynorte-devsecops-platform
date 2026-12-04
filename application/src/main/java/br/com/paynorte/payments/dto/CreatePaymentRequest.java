package br.com.paynorte.payments.dto;

import br.com.paynorte.payments.domain.PixKeyType;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Digits;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import java.math.BigDecimal;

public record CreatePaymentRequest(
        @NotBlank @Size(max = PixKeyType.MAX_LENGTH) String pixKey,
        @NotNull @DecimalMin("0.01") @DecimalMax("100000.00") @Digits(integer = 6, fraction = 2) BigDecimal amount,
        // sem caracteres de controle: evita injeção de linha em logs e extratos
        @Size(max = 140) @Pattern(regexp = "\\P{Cntrl}*") String description) {

    /** A chave Pix é dado pessoal e não pode aparecer em log por acidente. */
    @Override
    public String toString() {
        return "CreatePaymentRequest[pixKey=***, amount=" + amount + "]";
    }
}
