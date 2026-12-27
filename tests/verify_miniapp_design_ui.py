"""Real Vue/Spring/MySQL/Redis layout journeys in a disposable local environment.
WeChat identity, native events and browser primitives are test bridges, not device proof.
"""
import os
from verify_k2 import main, http_client
from unified_login import identity

def prepare(base, sql):
    api=http_client(base,set())
    owner=identity(api,"owner","staff")
    c=api("createStoreProductCategory","POST","/staff/product-categories",**owner,key="ui-visual-category",want=201,
          body={"product_category_name":"护理用品","product_category_sort_order":1})
    item=api("createStoreProduct","POST","/staff/products",**owner,key="ui-visual-brush",want=201,
             body={"product_category_id":c["product_category_id"],"product_name":"体验用软毛梳","sale_price":"18.00",
                   "product_enabled":True,"is_recommended":True,"product_description":"独立测试库商品。"})
    lot=api("startStockIntake","POST","/staff/stock-intakes",**owner,key="ui-visual-intake",want=201,body={"stock_intake_method":"manual"})
    api("postStockIntake","POST","/staff/stock-intakes/"+lot["stock_intake_id"]+"/post",**owner,key="ui-visual-intake-post",
        body={"stock_intake_row_version":lot["stock_intake_row_version"],"items":[{"sku_id":item["sku_id"],"stock_intake_quantity":8}]})
    member=identity(api,"join","customer")
    invite=api("createStaffInvitation","POST","/owner/staff-invitations",**owner,key="ui-demo-invite",want=201,body={})
    token=invite["invite_token"]
    api("previewStaffInvitation","POST","/staff-invitations/preview",**member,body={"invite_token":token})
    api("acceptStaffInvitation","POST","/staff-invitations/accept",**member,key="ui-demo-join",
        body={"invite_token":token,"staff_display_name":"体验店员"})
    assert api("listPublicProducts","GET","/stores/910001/products")["items"]
    print("PASS visual seed: shop/catalogue/inventory via real API, separate DB; never user/production data.",flush=True)

if __name__=="__main__":
    # Fresh API, MySQL and Redis for each group; never bypass rate limiting.
    for group in ("core","identity","modules"):
        os.environ["UI_DESIGN_SCENARIO"]=group
        main(prepare,"verify_miniapp_design_ui.cjs")
