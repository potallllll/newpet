"""TECH-05: exercise whitespace-only and padded reasons with actual charge records and receipts."""
from verify_k2 import main
from verify_m3_1_b import Shop, INVALID, order_id
from verify_m3_2_d_posting import at, LOCAL, WALLET, ROOT

def reasons(base,sql):
    if not __debug__ or not base.startswith("http://127.0.0.1:") or not base.endswith("/api/v1"):
        raise RuntimeError("only use the isolated K2 test fixture")
    assert sql("SELECT COUNT(*) FROM wallet_ledger") == "0"
    assert sql("SELECT COUNT(*) FROM consumption_order") == "0"
    s=Shop(base,sql)
    sku=s.create_sku("trim",9)["sku_id"]
    first=s.counter("waive",sku)
    white="\u00a0\ufeff\u2007\u202f"
    s.waive(first,"blank",why=white,failure=INVALID)
    def adjust(body):
        return s.write("adjustSettlementReceivable",s.settlement(first)+"/receivable","adjust",{
            "order_amount_version":first["order_amount_version"],"final_receivable_amount":"9.00",**body},
            method="PATCH")
    response=adjust({"manual_adjustment_reason":white})
    assert adjust({}) == response
    audit=sql("SELECT COALESCE(HEX(audit_reason),'SQL-NULL') FROM audit_log WHERE action_key='settlement.adjust'")
    assert audit == "SQL-NULL"

    paid=s.counter("paid",sku)
    s.payment(paid,"pay",when=at(-12))
    row=s.staff_order(order_id(paid))
    path=s.settlement(row)+"/refund-requests"
    version=row["order_amount_version"]
    draft=s.write("createRefundRequest",path,"draft",{
        "order_amount_version":version,
        "refund_allocations":[{"refund_method":"cash","refund_method_amount":"1.00"}]},want=201)
    stamp=at()
    def consume(reason,failure):
        return s.write("confirmConsumptionRefund",path+"/"+draft["refund_request_id"]+"/confirm","return",{
            "order_amount_version":version, "refund_request_version":draft["refund_request_version"],
            "refunded_at":stamp, "refund_reason":reason},want=201,failure=failure)
    consume("\u00a0",INVALID)

    recharge=s.write("recordRecharge",ROOT+"/recharges","source",{
        "row_version":None,"recharge_paid_amount":"10.00","payment_method":"cash","occurred_at":at(-320)},want=201)
    wallet=s.get("getStaffWallet",WALLET)
    def credit(reason,failure):
        return s.write("recordRechargeRefund",ROOT+"/recharges/"+recharge["recharge_id"]+"/refunds","credit",{
            "row_version":wallet["row_version"],"returned_principal":"1.00","refund_mode":"standard",
            "wallet_change_reason":reason,"occurred_at":stamp},want=201,failure=failure)
    credit("\ufeff",INVALID)
    assert all(sql("SELECT COUNT(*) FROM "+table)=="0" for table in ("refund_record","wallet_recharge_refund"))
    assert s.get("getStaffWallet",WALLET)==wallet
    assert adjust({"manual_adjustment_reason":None}) == adjust({"manual_adjustment_reason":""}) == adjust({}) == response
    for sample in ("",None,"  \r\n\t","\u2007","\u202f","\u3000","\ufeff","\u00a0",white):
        consume(sample,INVALID)
        credit(sample,INVALID)
    assert all(sql("SELECT COUNT(*) FROM "+table)=="0" for table in ("refund_record","wallet_recharge_refund"))
    assert s.get("getStaffWallet",WALLET)==wallet
    trimmed="人工核对完成"
    assert consume(white+trimmed+white,None)==consume(trimmed,None)
    assert credit(white+trimmed+white,None)==credit(trimmed,None)
    for route in (consume, credit):
        route(trimmed+"修改", (409,"IDEMPOTENCY_CONFLICT"))
    for table in ("refund_record","wallet_recharge_refund"):
        assert sql("SELECT COUNT(*) FROM "+table)=="1"
        assert sql("SELECT HEX(refund_reason) FROM "+table)==trimmed.encode().hex().upper()
    assert s.get("getStaffWallet",WALLET)["principal_balance"]=="9.00"
    print("PASS TECH-05 optional NULL and all-empty required reasons; normalized replay, both ledgers exactly once.")

if __name__=="__main__": main(reasons,None,server_env=LOCAL)
