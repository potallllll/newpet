package com.newpet.coupon;

import static org.junit.jupiter.api.Assertions.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.newpet.core.Fault;
import org.junit.jupiter.api.Test;

class InactiveInviteActivityTest {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static JsonNode body(String value) throws Exception {return JSON.readTree(value);}
    private static Fault rejects(JsonNode input){
        return assertThrows(Fault.class,()->InactiveInviteActivity.ordinaryTemplate(input));
    }
    @Test void wellFormedInactiveKindsReturn422() throws Exception{
        for(String raw:new String[]{
                """
                {"invite_code_content_type":"service_activity","service_item_id":"1","invite_code_activity_description":"试验"}
                """,
                """
                {"invite_code_content_type":"product_activity","sku_id":"1","invite_code_activity_description":"试验"}
                """}){
            Fault result=rejects(body(raw));
            assertEquals(422,result.status);assertEquals("BUSINESS_RULE_VIOLATION",result.code);
        }
    }
    @Test void malformedReservedShapesAlwaysRemain400() throws Exception{
        for(String raw:new String[]{
                """
                {"invite_code_content_type":"service_activity","service_item_id":"18446744073709551616","invite_code_activity_description":"x"}
                """,
                """
                {"invite_code_content_type":"product_activity","sku_id":"1","invite_code_activity_description":" "}
                """,
                """
                {"invite_code_content_type":"product_activity","sku_id":"1","invite_code_activity_description":"x","coupon_template_id":"2"}
                """,
                """
                {"invite_code_content_type":"outside","sku_id":"1","invite_code_activity_description":"x"}
                """}){
            Fault result=rejects(body(raw));
            assertEquals(400,result.status); assertEquals("INVALID_REQUEST",result.code);
        }
    }
    @Test void onlyOrdinaryTemplateReachesTheWriteBoundary() throws Exception {
        assertEquals("16",InactiveInviteActivity.ordinaryTemplate(body("""
                {"invite_code_content_type":"coupon","coupon_template_id":"16","invite_code_note":" "}
                """)));
        assertEquals(400,rejects(body("""
                {"invite_code_content_type":"coupon","coupon_template_id":"16","invite_code_note":null}
                """)).status);
    }
}
