package br.com.paynorte.payments.exception;

import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.ProblemDetail;
import org.springframework.http.ResponseEntity;
import org.springframework.validation.FieldError;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.context.request.WebRequest;
import org.springframework.web.servlet.mvc.method.annotation.ResponseEntityExceptionHandler;

/** Erros no formato RFC 9457, sem detalhe interno e sem repetir o valor recebido. */
@RestControllerAdvice
class ApiExceptionHandler extends ResponseEntityExceptionHandler {

    private static final Logger LOG = LoggerFactory.getLogger(ApiExceptionHandler.class);

    @ExceptionHandler(InvalidPixKeyException.class)
    ProblemDetail invalidKey() {
        return ProblemDetail.forStatusAndDetail(HttpStatus.BAD_REQUEST, "Formato de chave Pix inválido.");
    }

    @ExceptionHandler(UnknownPixKeyException.class)
    ProblemDetail unknownKey() {
        return ProblemDetail.forStatusAndDetail(HttpStatus.UNPROCESSABLE_CONTENT,
                "Não foi possível pagar com a chave informada.");
    }

    @ExceptionHandler(PaymentNotFoundException.class)
    ProblemDetail paymentNotFound() {
        return ProblemDetail.forStatusAndDetail(HttpStatus.NOT_FOUND, "Pagamento não encontrado.");
    }

    @ExceptionHandler(IdempotencyConflictException.class)
    ProblemDetail idempotencyConflict() {
        return ProblemDetail.forStatusAndDetail(HttpStatus.CONFLICT,
                "A chave de idempotência já foi usada com outro conteúdo.");
    }

    @ExceptionHandler(LookupBlockedException.class)
    ResponseEntity<ProblemDetail> blocked(LookupBlockedException exception) {
        return ResponseEntity.status(HttpStatus.TOO_MANY_REQUESTS)
                .header(HttpHeaders.RETRY_AFTER, Long.toString(exception.retryAfterSeconds()))
                .body(ProblemDetail.forStatusAndDetail(HttpStatus.TOO_MANY_REQUESTS,
                        "Limite de consultas atingido. Tente mais tarde."));
    }

    @ExceptionHandler(Exception.class)
    ProblemDetail unexpected(Exception exception) {
        LOG.error("erro não tratado", exception);
        return ProblemDetail.forStatusAndDetail(HttpStatus.INTERNAL_SERVER_ERROR,
                "Erro interno. Informe o X-Correlation-Id ao suporte.");
    }

    @Override
    protected ResponseEntity<Object> handleMethodArgumentNotValid(MethodArgumentNotValidException exception,
            HttpHeaders headers, HttpStatusCode status, WebRequest request) {
        List<String> fields = exception.getBindingResult().getFieldErrors().stream()
                .map(FieldError::getField).distinct().sorted().toList();
        ProblemDetail problem = ProblemDetail.forStatusAndDetail(status, "Há campos inválidos.");
        problem.setProperty("fields", fields);
        return handleExceptionInternal(exception, problem, headers, status, request);
    }
}
