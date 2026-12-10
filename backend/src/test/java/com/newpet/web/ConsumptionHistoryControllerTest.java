package com.newpet.web;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.newpet.auth.Sessions;
import com.newpet.core.*;
import com.newpet.order.ConsumptionHistory;
import java.util.List;
import org.junit.jupiter.api.*;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.*;
import org.springframework.test.web.servlet.*;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

class ConsumptionHistoryControllerTest {
    static final String PATH = "/api/v1/customer/stores/910001/consumption-history";
    final Sessions sessions = mock(Sessions.class);
    final ConsumptionHistory history = mock(ConsumptionHistory.class);
    final Sessions.Actor actor = new Sessions.Actor("15","customer",null,null,null,null,null);
    final MockMvc mvc = MockMvcBuilders.standaloneSetup(new ConsumptionHistoryController(sessions,history))
            .setControllerAdvice(new ProblemAdvice()).addFilters(new RequestIdFilter()).build();
    final ObjectMapper json = new ObjectMapper();

    @BeforeEach void authenticated() {
        when(sessions.require(null,null,"customer",Sessions.Lock.NO_RENEWAL)).thenReturn(actor);
    }
    void checked(MvcResult result,int status,String code) throws Exception {
        var r = result.getResponse();
        assertEquals(status,r.getStatus());
        var body = json.readTree(r.getContentAsString());
        assertEquals("no-store",r.getHeader("Cache-Control"));
        assertNotNull(r.getHeader("X-Request-Id"));
        assertEquals(r.getHeader("X-Request-Id"),body.get("request_id").asText());
        if(code!=null) {
            assertEquals("application/problem+json",r.getContentType());
            assertEquals(code,body.get("code").asText());
            assertFalse(body.has("data"));
        }
    }
    @Test void successfulEmptyPageCarriesScopedHeaders() throws Exception {
        when(history.list(actor,"910001",null,null,20)).thenReturn(Data.map("items",List.of(),"next_cursor",null));
        checked(mvc.perform(get(PATH)).andReturn(),200,null);
        verify(history).list(actor,"910001",null,null,20);
    }
    @Test void paddedDecimalFiveKeepsSameLimit() throws Exception {
        when(history.list(actor,"910001",null,null,5)).thenReturn(Data.map("items",List.of(),"next_cursor",null));
        checked(mvc.perform(get(PATH).param("limit","05")).andReturn(),200,null);
        checked(mvc.perform(get(PATH).param("limit","5")).andReturn(),200,null);
        verify(history,times(2)).list(actor,"910001",null,null,5);
    }
    @ParameterizedTest @ValueSource(strings={"","0","-1","1.5","+1"," 1","51","0x10","NaN","1000000"})
    void badLimitCannotReachData(String value) throws Exception {
        checked(mvc.perform(get(PATH).param("limit",value)).andReturn(),400,"INVALID_REQUEST");
        verifyNoInteractions(history);
    }
    @Test void duplicateAndUnexpectedQueryRejected() throws Exception {
        checked(mvc.perform(get(PATH).param("order_type","product","boarding")).andReturn(),400,"INVALID_REQUEST");
        checked(mvc.perform(get(PATH).param("customer_id","1")).andReturn(),400,"INVALID_REQUEST");
        checked(mvc.perform(get(PATH).param("cursor","")).andReturn(),400,"INVALID_REQUEST");
        verifyNoInteractions(history);
    }
    @ParameterizedTest @CsvSource({"401,AUTH_REQUIRED","403,APP_AUDIENCE_MISMATCH","404,NOT_FOUND",
            "409,CUSTOMER_LINK_REQUIRED","429,TOO_MANY_REQUESTS","503,DEPENDENCY_UNAVAILABLE","500,INTERNAL_ERROR"})
    void everyContractProblemCarriesCorrelatedPrivateHeaders(int status,String code) throws Exception {
        when(history.list(actor,"910001",null,null,20)).thenThrow(new Fault(status,code));
        var result=mvc.perform(get(PATH)).andReturn();
        checked(result,status,code);
        if(status==429) assertNotNull(result.getResponse().getHeader("Retry-After"));
    }
}
