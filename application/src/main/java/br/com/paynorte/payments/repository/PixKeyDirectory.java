package br.com.paynorte.payments.repository;

import br.com.paynorte.payments.domain.PixKeyEntry;
import java.util.Optional;

/** Diretório de chaves. Em produção, a implementação consulta o DICT. */
public interface PixKeyDirectory {

    Optional<PixKeyEntry> find(String key);
}
