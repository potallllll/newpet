package com.newpet.web;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.newpet.core.Fault;
import java.sql.SQLException;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.dao.TransientDataAccessResourceException;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

@ExtendWith(OutputCaptureExtension.class)
class ProblemAdviceTest {
    private final org.springframework.test.web.servlet.MockMvc mvc = MockMvcBuilders
            .standaloneSetup(new ProbeController())
            .setControllerAdvice(new ProblemAdvice())
            .addFilters(new RequestIdFilter())
            .build();

    @Test
    void unexpectedFailureExposesOnlyContractFieldsAndCorrelatedRequestId() throws Exception {
        mvc.perform(get("/probe"))
                .andExpect(status().isInternalServerError())
                .andExpect(header().string("Content-Type", "application/problem+json"))
                .andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.type").value("about:blank"))
                .andExpect(jsonPath("$.status").value(500))
                .andExpect(jsonPath("$.code").value("INTERNAL_ERROR"))
                .andExpect(jsonPath("$.instance").doesNotExist())
                .andExpect(result -> assertThat(result.getResponse().getContentAsString())
                        .contains(result.getResponse().getHeader("X-Request-ID"))
                        .doesNotContain("private exception message"));
    }

    @Test
    void invalidJsonUsesTheSameFormat() throws Exception {
        mvc.perform(post("/probe").contentType(MediaType.APPLICATION_JSON).content("{"))
                .andExpect(status().isBadRequest())
                .andExpect(header().string("Content-Type", "application/problem+json"))
                .andExpect(jsonPath("$.code").value("INVALID_REQUEST"))
                .andExpect(jsonPath("$.request_id").isString());
    }

    @Test
    void unavailableLogsSqlClassificationWithoutExposingDetails(CapturedOutput output) throws Exception {
        var result = mvc.perform(get("/probe/unavailable"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(header().string("Content-Type", "application/problem+json"))
                .andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.code").value("DEPENDENCY_UNAVAILABLE"))
                .andExpect(jsonPath("$.detail").doesNotExist())
                .andReturn();
        String requestId = result.getResponse().getHeader("X-Request-ID");
        assertThat(result.getResponse().getContentAsString()).contains(requestId)
                .doesNotContain("sql_state", "vendor_code", "exception_type", "private dependency message", "private JDBC message");
        assertThat(output.getAll())
                .contains("request_id=" + requestId + ", status=503, exception_type=TransientDataAccessResourceException, "
                        + "sql_state=40001, vendor_code=1213")
                .doesNotContain("private dependency message", "private JDBC message");
    }

    @Test
    void unavailableRejectsInvalidDriverStateAndHandlesNonSqlFailure(CapturedOutput output) throws Exception {
        mvc.perform(get("/probe/invalid-driver-state")).andExpect(status().isServiceUnavailable());
        mvc.perform(get("/probe/non-sql")).andExpect(status().isServiceUnavailable());
        assertThat(output.getAll())
                .contains("exception_type=DataAccessResourceFailureException, sql_state=none, vendor_code=7",
                        "exception_type=DataAccessResourceFailureException, sql_state=none, vendor_code=none")
                .doesNotContain("private driver state", "private dependency message");
    }

    @Test
    void explicitUnavailableIsCorrelatedWithoutChangingResponse(CapturedOutput output) throws Exception {
        var result = mvc.perform(get("/probe/explicit"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(header().string("Content-Type", "application/problem+json"))
                .andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.title").value("Service Unavailable"))
                .andExpect(jsonPath("$.status").value(503))
                .andExpect(jsonPath("$.code").value("DEPENDENCY_UNAVAILABLE"))
                .andExpect(jsonPath("$.detail").doesNotExist())
                .andReturn();
        String id = result.getResponse().getHeader("X-Request-ID");
        assertThat(result.getResponse().getContentAsString()).contains(id)
                .doesNotContain("sql_state", "vendor_code", "exception_type");
        assertThat(output.getAll()).containsOnlyOnce("Dependency unavailable: request_id=" + id
                + ", status=503, exception_type=Fault, sql_state=none, vendor_code=none");
    }

    @Test
    void explicitPublicDetailIsPreservedOnlyInHttpAndOtherFaultsStayQuiet(CapturedOutput output) throws Exception {
        var result = mvc.perform(get("/probe/explicit-public-detail"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.code").value("DEPENDENCY_UNAVAILABLE"))
                .andExpect(jsonPath("$.detail").value("RECHARGE_RECORDING_NOT_OPEN"))
                .andReturn();
        var bad = mvc.perform(get("/probe/bad")).andExpect(status().isBadRequest()).andReturn();
        assertThat(output.getAll())
                .containsOnlyOnce("Dependency unavailable: request_id=" + result.getResponse().getHeader("X-Request-ID")
                        + ", status=503, exception_type=Fault, sql_state=none, vendor_code=none")
                .doesNotContain("RECHARGE_RECORDING_NOT_OPEN", "Dependency unavailable: request_id="
                        + bad.getResponse().getHeader("X-Request-ID"));
    }

    @RestController
    static class ProbeController {
        @GetMapping("/probe/explicit")
        String explicit() {
            throw Fault.unavailable();
        }

        @GetMapping("/probe/explicit-public-detail")
        String explicitPublicDetail() {
            throw new Fault(503, "DEPENDENCY_UNAVAILABLE", "RECHARGE_RECORDING_NOT_OPEN");
        }

        @GetMapping("/probe/bad")
        String badRequest() {
            throw Fault.bad();
        }

        @GetMapping("/probe")
        String fail() {
            throw new IllegalStateException("private exception message");
        }

        @GetMapping("/probe/unavailable")
        String unavailable() {
            throw new TransientDataAccessResourceException("private dependency message",
                    new IllegalStateException("private dependency message",
                            new SQLException("private JDBC message", "40001", 1213)));
        }

        @GetMapping("/probe/invalid-driver-state")
        String invalidDriverState() {
            throw new DataAccessResourceFailureException("private dependency message",
                    new SQLException("private JDBC message", "private driver state", 7));
        }

        @GetMapping("/probe/non-sql")
        String nonSql() {
            throw new DataAccessResourceFailureException("private dependency message");
        }

        @PostMapping("/probe")
        Input echo(@RequestBody Input input) {
            return input;
        }
    }

    record Input(String name) {}
}
