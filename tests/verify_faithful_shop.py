"""Isolated product UI regression: no real store or payment; SQL and separate GET verify persistence."""
import os,subprocess
from verify_k2 import ROOT,main
from verify_miniapp_design_ui import prepare

def scenario(base,sql):
    assert base.startswith("http://127.0.0.1:")
    prepare(base,sql)
    predicate="store_id=910001 AND customer_id=910001 AND order_type='product'"
    assert sql("SELECT COUNT(*) FROM consumption_order WHERE "+predicate)=="0"
    subprocess.run(["node",str(ROOT/"tests/verify_miniapp_design_ui.cjs"),base],cwd=ROOT,
        env={**os.environ,"UI_DESIGN_SCENARIO":"catalog-checkout"},check=True,timeout=150)
    assert sql("SELECT COUNT(*) FROM consumption_order WHERE "+predicate+" AND order_status='requested'")=="1"
    saved=sql("""SELECT CONCAT(i.requested_quantity,'|',COALESCE(CAST(i.confirmed_quantity AS CHAR),'null'),'|',i.item_original_unit_price)
      FROM consumption_order_item i JOIN consumption_order o ON o.store_id=i.store_id AND o.order_id=i.order_id
      WHERE o.store_id=910001 AND o.customer_id=910001 AND o.order_type='product'""")
    assert saved=="1|null|18.00",saved
    print("PASS SQL exactly one store/customer product request, 1 requested, no invented confirmed quantity, ¥18.00 original unit price.",flush=True)

if __name__=="__main__": main(scenario,client_probe=None)
