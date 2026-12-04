CREATE TABLE payment (
    id              uuid PRIMARY KEY,
    payer_id        varchar(64)    NOT NULL,
    idempotency_key uuid           NOT NULL,
    request_hash    char(64)       NOT NULL,
    pix_key         varchar(77)    NOT NULL,
    amount          numeric(15, 2) NOT NULL CHECK (amount > 0),
    description     varchar(140),
    status          varchar(16)    NOT NULL CHECK (status IN ('ACCEPTED', 'SETTLED', 'REJECTED')),
    created_at      timestamptz    NOT NULL,
    CONSTRAINT payment_idempotency UNIQUE (payer_id, idempotency_key)
);

CREATE INDEX payment_payer_recent ON payment (payer_id, created_at DESC, id DESC);

-- Representa o diretório de chaves. Em produção, a consulta vai ao DICT.
CREATE TABLE pix_key (
    key_value   varchar(77) PRIMARY KEY,
    key_type    varchar(8)   NOT NULL CHECK (key_type IN ('EMAIL', 'PHONE', 'CPF', 'CNPJ', 'EVP')),
    owner_name  varchar(120) NOT NULL,
    institution varchar(80)  NOT NULL
);

-- Saldo em milésimos de ficha: a reposição fracionada não perde precisão.
CREATE TABLE antiscan_bucket (
    subject      varchar(64) NOT NULL,
    policy       varchar(16) NOT NULL CHECK (policy IN ('EMAIL_PHONE', 'DOCUMENT_EVP')),
    milli_tokens bigint      NOT NULL CHECK (milli_tokens >= 0),
    updated_at   timestamptz NOT NULL,
    PRIMARY KEY (subject, policy)
);

-- Cada consulta encontrada pode devolver ficha uma única vez, quando vira pagamento.
CREATE TABLE pix_lookup (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subject     varchar(64) NOT NULL,
    key_value   varchar(77) NOT NULL,
    policy      varchar(16) NOT NULL,
    created_at  timestamptz NOT NULL,
    credited_at timestamptz
);

CREATE INDEX pix_lookup_pending_credit ON pix_lookup (subject, key_value, created_at) WHERE credited_at IS NULL;
