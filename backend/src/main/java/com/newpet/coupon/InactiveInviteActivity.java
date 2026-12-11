package com.newpet.coupon;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.core.Fault;

/** Reserved public input shapes can be recognised but never reach an issuer in this candidate. */
final class InactiveInviteActivity {
    private InactiveInviteActivity() {}
    static String ordinaryTemplate(JsonNode body){
        String type=text(body,"invite_code_content_type",32);
        switch(type){
            case "service_activity","product_activity" -> {
                String chosen=type.equals("service_activity")?"service_item_id":"sku_id";
                fields(body,"invite_code_content_type",chosen,"invite_code_activity_description");
                version(body,chosen);
                text(body,"invite_code_activity_description",255);
                throw new Fault(422,"BUSINESS_RULE_VIOLATION");
            }
            case "coupon" -> {
                fields(body,"invite_code_content_type","coupon_template_id","invite_code_note");
                if(body.has("invite_code_note")){
                    var n=body.get("invite_code_note");
                    if(!n.isTextual()||n.textValue().isEmpty()
                            ||n.textValue().codePointCount(0,n.textValue().length())>255)throw Fault.bad();
                }
                return version(body,"coupon_template_id");
            }
            default -> throw Fault.bad();
        }
    }
}
