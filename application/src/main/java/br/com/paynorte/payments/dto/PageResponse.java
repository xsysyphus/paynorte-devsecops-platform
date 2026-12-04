package br.com.paynorte.payments.dto;

import java.util.List;

public record PageResponse<T>(List<T> items, int page, int size, boolean hasNext) {

    public PageResponse {
        items = List.copyOf(items);
    }
}
