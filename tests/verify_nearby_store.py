"""Local only. Uses project-owned disposable DB/Redis/server and synthetic storefronts. Never production."""
import os,subprocess,sys
from pathlib import Path
from verify_k2 import ROOT, main
from verify_m3_1_b import Shop,STORE
sys.path.insert(0,str(ROOT/'scripts'))
from prepare_store_pin import render
from verify_single_appid import FACTS,VERS
def upgrade(base,sql,restart):
    assert base.startswith('http://127.0.0.1:') and sql(VERS)=='001,002,003,004,005,006'
    facts=sql(FACTS);checks=sql("SELECT CONCAT_WS(':',version,checksum) FROM flyway_schema_history WHERE success ORDER BY installed_rank")
    dump=sql.snapshot().decode()
    restart(overrides={'SPRING_FLYWAY_TARGET':'7'})
    assert sql(VERS)=='001,002,003,004,005,006,007'
    assert sql(FACTS)==facts and sql("SELECT COUNT(*) FROM store_geo_pin")=='0'
    assert sql("SELECT CONCAT_WS(':',version,checksum) FROM flyway_schema_history WHERE success AND installed_rank<=6 ORDER BY installed_rank")==checks
    sql('CREATE DATABASE r66_restore; USE r66_restore;\n'+dump,admin=True)
    assert sql('USE r66_restore;'+FACTS,admin=True)==facts and sql('USE r66_restore;'+VERS,admin=True)=='001,002,003,004,005,006'
    print('PASS populated V006 => V007 with zero fabricated pins, old facts and checksums preserved, separate backup restore',flush=True)
def exercise(base,sql):
    assert base.startswith('http://127.0.0.1:')
    t=Shop(base,sql)
    long='锦江社区长街宠物洗护与寄养服务门店（春熙路南门店）';incoming=t.login('customer','founder')
    sid=t.write('registerOwnerStore','/owner/store','r66-test-shop',{'store_name':long,'store_address':'合成地址 B'},actor=incoming,want=201)['store_id']
    def info(store):return t.get('getPublicStore','/stores/'+store,actor=t.public)
    def pin(store,lat,lng,ref,**kw):
        address=kw.get('address',info(store)['store_address'])
        return sql(render(store,'1',address,ref,lat,lng,kw.get('withdraw',False))).splitlines()[-1]
    def pair(row):return row['store_gcj02_latitude'],row['store_gcj02_longitude']
    assert pair(info(STORE))==(None,None) and pair(info(sid))==(None,None)
    assert pin(STORE,'30.001000','104.001000','fixture-wrong',address='stale')=='0'
    assert pin(STORE,'30.001000','104.001000','fixture-A')=='1' and pair(info(STORE))==(30.001,104.001)
    assert pin(sid,'31.0','104.0','fixture-B')=='1' and pair(info(sid))==(31,104)
    assert pin(sid,None,None,'withdraw-B',withdraw=True)=='1' and pair(info(sid))==(None,None)
    assert pin(sid,'31.0','104.0','recheck-B')=='1'
    def facts():return sql('SELECT '+','.join('(SELECT COUNT(*) FROM '+name+')' for name in ['store_customer','owner_pet','appointment','consumption_order','payment_record','active_staff_membership','store_geo_pin']))
    baseline=facts()
    env={**os.environ,'UI_DESIGN_SCENARIO':'nearby-store','UI_OTHER_NAME':long}
    subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env=env,check=True,timeout=200)
    assert facts()==baseline
    sql("UPDATE store SET store_address='新有效地址' WHERE store_id="+sid);assert pair(info(sid))==(None,None)
    sql("UPDATE store SET store_address='合成地址 B',store_profile_version=2 WHERE store_id="+sid);assert pair(info(sid))==(None,None)
    sql("UPDATE store SET store_status='deactivated' WHERE store_id="+STORE)
    assert STORE not in [s['store_id'] for s in t.get('listPublicStores','/stores',actor=t.public)['items']]
    print('PASS latest reviewed pins, absent, wrong address, withdraw, changed address/version, stopped shop, no business/tenant writes',flush=True)
if __name__=='__main__':
    main(upgrade,None,server_control=True,server_env={'SPRING_FLYWAY_TARGET':'6'})
    main(exercise,None)
