package com.newpet.web;

import com.fasterxml.jackson.annotation.JsonProperty;
import jakarta.servlet.http.HttpServletRequest;
import java.sql.SQLException;
import java.util.regex.Pattern;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.context.request.ServletWebRequest;
import org.springframework.web.context.request.WebRequest;
import org.springframework.web.servlet.mvc.method.annotation.ResponseEntityExceptionHandler;

@RestControllerAdvice
public final class ProblemAdvice extends ResponseEntityExceptionHandler {
    private static final Logger LOG = LoggerFactory.getLogger(ProblemAdvice.class);
    private static final Pattern SQL_STATE = Pattern.compile("[0-9A-Z]{5}");

    @Override
    protected ResponseEntity<Object> handleExceptionInternal(
            Exception exception, Object body, HttpHeaders headers, HttpStatusCode status, WebRequest request) {
        var servletRequest = ((ServletWebRequest) request).getRequest();
        logServerFailure(exception, status, servletRequest);
        return super.handleExceptionInternal(
                exception, problem(status, servletRequest), responseHeaders(headers), status, request);
    }

    @ExceptionHandler(com.newpet.core.Fault.class)
    public ResponseEntity<ApiProblem> handleBusiness(com.newpet.core.Fault fault, HttpServletRequest request) {
        var status = HttpStatus.valueOf(fault.status);
        if (status == HttpStatus.SERVICE_UNAVAILABLE) {
            // Fault detail may be public in the original response but never belongs in the diagnostic.
            logDependencyFailure(fault, request);
        }
        var headers = responseHeaders(HttpHeaders.EMPTY);
        if (fault.status == 429) headers.set("Retry-After", "60");
        return new ResponseEntity<>(
                new ApiProblem(
                        "about:blank",
                        status.getReasonPhrase(),
                        fault.status,
                        fault.code,
                        RequestIdFilter.requestId(request),
                        fault.detail),
                headers,
                status);
    }

    @ExceptionHandler({org.springframework.dao.TransientDataAccessException.class,
            org.springframework.dao.DataAccessResourceFailureException.class,
            org.springframework.transaction.CannotCreateTransactionException.class})
    public ResponseEntity<ApiProblem> handleUnavailable(Exception exception, HttpServletRequest request) {
        logDependencyFailure(exception, request);
        return new ResponseEntity<>(problem(HttpStatus.SERVICE_UNAVAILABLE, request),
                responseHeaders(HttpHeaders.EMPTY), HttpStatus.SERVICE_UNAVAILABLE);
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<ApiProblem> handleUnexpected(Exception exception, HttpServletRequest request) {
        var status = HttpStatus.INTERNAL_SERVER_ERROR;
        logServerFailure(exception, status, request);
        return new ResponseEntity<>(problem(status, request), responseHeaders(HttpHeaders.EMPTY), status);
    }

    private static ApiProblem problem(HttpStatusCode status, HttpServletRequest request) {
        String code = switch (status.value()) {
            case 401 -> "AUTH_REQUIRED";
            case 403 -> "ACTION_FORBIDDEN";
            case 404 -> "NOT_FOUND";
            case 409 -> "STATE_CONFLICT";
            case 422 -> "BUSINESS_RULE_VIOLATION";
            case 429 -> "TOO_MANY_REQUESTS";
            case 503 -> "DEPENDENCY_UNAVAILABLE";
            default -> status.is5xxServerError() ? "INTERNAL_ERROR" : "INVALID_REQUEST";
        };
        HttpStatus knownStatus = HttpStatus.resolve(status.value());
        String title = knownStatus == null ? "Request failed" : knownStatus.getReasonPhrase();
        return new ApiProblem(
                "about:blank",
                title,
                status.value(),
                code,
                RequestIdFilter.requestId(request),
                null);
    }

    private record ApiProblem(
            String type,
            String title,
            int status,
            String code,
            @JsonProperty("request_id") String requestId,
            @com.fasterxml.jackson.annotation.JsonInclude(
                            com.fasterxml.jackson.annotation.JsonInclude.Include.NON_NULL)
                    String detail) {}

    private static HttpHeaders responseHeaders(HttpHeaders original) {
        var headers = new HttpHeaders();
        headers.addAll(original);
        headers.setContentType(MediaType.APPLICATION_PROBLEM_JSON);
        headers.setCacheControl("no-store");
        return headers;
    }

    private static void logDependencyFailure(Exception exception, HttpServletRequest request) {
        String state = "none";
        String vendorCode = "none";
        Throwable cause = exception;
        for (int depth = 0; cause != null && depth < 12; depth++, cause = cause.getCause()) {
            if (cause instanceof SQLException sql) {
                String value = sql.getSQLState();
                if (value != null && SQL_STATE.matcher(value).matches()) state = value;
                vendorCode = Integer.toString(sql.getErrorCode());
                break;
            }
        }
        // SQLException messages may include SQL, values, and connection details. Log classification only.
        LOG.warn("Dependency unavailable: request_id={}, status=503, exception_type={}, sql_state={}, vendor_code={}",
                RequestIdFilter.requestId(request), exception.getClass().getSimpleName(), state, vendorCode);
    }

    private static void logServerFailure(Exception exception, HttpStatusCode status, HttpServletRequest request) {
        if (status.is5xxServerError()) {
            LOG.error("Request failed: request_id={}, status={}, exception_type={}",
                    RequestIdFilter.requestId(request), status.value(), exception.getClass().getSimpleName());
        }
    }
}
