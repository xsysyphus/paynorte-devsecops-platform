package br.com.paynorte.payments.repository;

import br.com.paynorte.payments.domain.PixKeyEntry;
import br.com.paynorte.payments.domain.PixKeyType;
import java.util.Optional;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

@Repository
class JdbcPixKeyDirectory implements PixKeyDirectory {

    private final JdbcClient jdbc;

    JdbcPixKeyDirectory(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    public Optional<PixKeyEntry> find(String key) {
        return jdbc.sql("SELECT key_value, key_type, owner_name, institution FROM pix_key WHERE key_value = :key")
                .param("key", key)
                .query((rs, row) -> new PixKeyEntry(
                        rs.getString("key_value"),
                        PixKeyType.valueOf(rs.getString("key_type")),
                        rs.getString("owner_name"),
                        rs.getString("institution")))
                .optional();
    }
}
