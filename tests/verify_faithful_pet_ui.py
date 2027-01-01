"""Customer-owned pets: actual save vs edit and store-independent data integrity."""
import os,subprocess
from verify_k2 import ROOT,main,http_client
from unified_login import identity
def scenario(base,sql):
    api=http_client(base,set());cu=identity(api,"customer","customer")
    before=api("listOwnedPets","GET","/customer/pets",**cu)["items"];assert len(before)==1
    subprocess.run(["node",str(ROOT/"tests/verify_miniapp_design_ui.cjs"),base],cwd=ROOT,
        env={**os.environ,"UI_DESIGN_SCENARIO":"pet-safety"},check=True,timeout=140)
    after=api("listOwnedPets","GET","/customer/pets",**cu)["items"];assert len(after)==2
    assert next(p for p in after if p["pet_id"]==before[0]["pet_id"])==before[0]
    new=next(p for p in after if p["pet_id"]!=before[0]["pet_id"])
    assert new["pet_name"]=="森豆" and new["pet_type"]=="cat" and new["pet_breed"]=="短毛"
    assert sql("SELECT COUNT(*) FROM owner_pet WHERE owner_pet_id="+new["pet_id"]+" AND platform_user_id=910001 AND pet_name='森豆'")=="1"
    print("PASS independent customer read and SQL: new personal pet persisted once; first pet and version unchanged.",flush=True)
    subprocess.run(["node",str(ROOT/"tests/verify_miniapp_design_ui.cjs"),base],cwd=ROOT,env={**os.environ,"UI_DESIGN_SCENARIO":"pet-safety","UI_PET_PHASE":"edit"},check=True,timeout=140)
    edited=api("listOwnedPets","GET","/customer/pets",**cu)["items"];assert len(edited)==2
    old=next(p for p in edited if p["pet_id"]==before[0]["pet_id"])
    assert old["pet_name"]=="K1 豆豆 · 复核" and old["pet_sex"]=="公" and old["pet_birth_date"]=="2022-06-15"
    assert int(old["row_version"])==int(before[0]["row_version"])+1 and next(p for p in edited if p["pet_id"]==new["pet_id"])==new
    assert sql("SELECT COUNT(*) FROM owner_pet WHERE owner_pet_id="+old["pet_id"]+" AND platform_user_id=910001 AND pet_name='K1 豆豆 · 复核' AND profile_json->>'$.pet_birth_date'='2022-06-15'")=="1"
    print("PASS separate explicit edit updated only the chosen original, increased only its version once, and preserved the newly created pet.")
if __name__=="__main__":main(scenario,client_probe=None)
