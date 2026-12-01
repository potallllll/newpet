package com.newpet.web;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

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

    @RestController
    static class ProbeController {
        @GetMapping("/probe")
        String fail() {
            throw new IllegalStateException("private exception message");
        }

        @PostMapping("/probe")
        Input echo(@RequestBody Input input) {
            return input;
        }
    }

    record Input(String name) {}
}
