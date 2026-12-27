"""Fresh legitimate employee and separate owner: delayed true receipt, two clicks, two scopes, ordinary customer denied."""
import os,subprocess
from verify_k2 import ROOT,main
from verify_miniapp_design_ui import prepare
def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');prepare(base,sql)
    def business():return [sql('SELECT COUNT(*) FROM '+n) for n in ('consumption_order','service_record','payment_record','staff','active_staff_membership','owner_pet')]
    before=business()
    for actor in ('owner','join'):
        subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'switch-real','UI_APT_PHASE':actor},check=True,timeout=110)
        assert before==business(),'identity navigation must not create business facts or employment'
    print('PASS real slow receipt: no switch before ready, each double-tap consumes one staff switch, one explicit customer return; both previous tokens rejected, separate ordinary customer/cloud cold start cannot open workbench. Unchanged SQL business row counts for both actors.')
if __name__=='__main__':main(scenario,client_probe=None)
