"""Staff boarding R12 regression; genuine temporary MySQL / Redis and actual UI."""
import os,subprocess
from verify_k2 import main,ROOT
from verify_faithful_desk import seed
def scenario(base,sql):
    seed(base,sql)
    subprocess.run(["node",str(ROOT/"tests/verify_faithful_boarding_build.cjs"),base],cwd=ROOT,check=True,timeout=45)
    subprocess.run(["node",str(ROOT/"tests/verify_miniapp_design_ui.cjs"),base],cwd=ROOT,env={**os.environ,"UI_DESIGN_SCENARIO":"boarding-journey"},check=True,timeout=150)
    # Single tenant synthetic DB. Look up each genuine stay from its linked care event.
    assert sql("SELECT COUNT(*) FROM boarding_care_event WHERE boarding_event_visibility='store_internal' AND boarding_event_content='仅本店的云端验收照护'")=="1"
    assert sql("SELECT COUNT(*) FROM consumption_order_item i JOIN boarding_stay b ON i.order_item_id=b.order_item_id JOIN boarding_care_event e ON e.boarding_id=b.boarding_id WHERE e.boarding_event_content='仅本店的云端验收照护' AND i.item_original_unit_price=42.50")=="1"
    assert sql("SELECT COUNT(*) FROM boarding_stay WHERE boarding_status='in_store'")=="2"
    print("PASS SQL: exactly one internal care event for the original pet, corrected line price 42.50, both pets still in store.")
if __name__=="__main__":
    main(scenario,client_probe=None)
