"""Service-photo lifecycle assertions, using real bytes and independently checked AV receipts in the scoped release fixture."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from pathlib import Path
import os,sys
import verify_k2 as k



def exercise(base,sql,restart,issue,upload,outside):
    # Same StaffService envelope as the frozen result-edit contract; this is the separate PUT supplement.
    k.OPS['saveStaffServicePhotos']=k.OPS['editServiceResult']
    api=k.http_client(base,set());staff,user=issue()
    at=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=3)).replace(hour=14,minute=20,second=0,microsecond=0)
    ap=api('createAppointment','POST','/customer/stores/910001/appointments',**user,key='photo-book-once',
           body={'appointment_type':'wash','requested_start_at':at.isoformat(),'items':[{'pet_id':'910001','service_item_id':'910001'}]},want=201)
    path='/staff/appointments/'+ap['appointment_id']
    ap=api('confirmAppointment','POST',path+'/confirm',**staff,key='photo-confirm-once',body={'appointment_version':ap['appointment_version']})
    order=api('convertAppointment','POST',path+'/convert',**staff,key='photo-arrive-once',body={'appointment_version':ap['appointment_version']},want=201)
    sid=order['service_record_ids'][0]; record='/staff/service-records/'+sid
    get=lambda:api('getStaffService','GET',record,**staff)
    own=lambda:api('getOwnService','GET','/customer/stores/910001/service-records/'+sid,**user)
    def facts():
        return sql("SELECT CONCAT((SELECT COUNT(*) FROM payment_record),':',(SELECT COUNT(*) FROM outbox_event),':',(SELECT COUNT(*) FROM wallet_ledger),':',(SELECT SUM(order_amount_version) FROM consumption_order))")
    def save(ver,media,key,status=200,err=None,who=staff):
        return api('saveStaffServicePhotos','PUT',record+'/photos',**who,key=key,body={'service_record_version':ver,'media':media},want=status,error=err)
    ids={n:upload(n) for n in range(971001,971006)}
    def photo(asset,side='before',group='skin'):
        return {'comparison_group':group,'media_stage':side,'media_asset_ref':str(ids.get(asset,asset))}
    restart(False)
    initial=get();version=initial['service_record_version']; before=facts()
    assert initial['service_internal_status']=='not_started' and initial['media']==[]
    save(version,[photo(971001)],'off-by-default',404,'NOT_FOUND')
    restart(True)
    save(version,[photo(971001)],'no-customer-access',403,'APP_AUDIENCE_MISMATCH',user)
    save(version,[photo(971001)],'other-store-missing',404,'NOT_FOUND',outside)
    written=save(version,[photo(971001)],'save-first-photo')
    assert save(version,[photo(971001)],'save-first-photo')==written
    assert written['service_internal_status']=='not_started' and written['media']==[photo(971001)] and facts()==before
    assert own()['media']==[] and get()['media']==written['media']
    save(version,[photo(971002)],'save-conflicting-version',409,'VERSION_CONFLICT')
    assert get()['media']==written['media']
    # Unknown second item after a valid new slot must roll the whole transaction back.
    save(written['service_record_version'],[photo(971002,'after'),photo(999999,'before','ears')],'all-or-none',404,'NOT_FOUND')
    assert get()['media']==[photo(971001)] and facts()==before
    ap=api('getStaffAppointment','GET',path,**staff)
    started=api('startService','POST',record+'/start',**staff,key='start-service-once',body={
      'service_record_version':written['service_record_version'],'appointment_version':ap['appointment_version'],
      'pre_service_check_items':{'check_kind':'wash_groom',**{p:{'result':'no_obvious_issue'} for p in ['skin','ears','eyes','mouth','nails','coat']}}})
    assert own()['media']==[photo(971001)]
    before=facts();version=started['service_record_version']
    def concurrent(n):
        try:return save(version,[photo(n,'after')],'concurrent-write-'+str(n))
        except AssertionError as e:
            assert e.args[0][:3]==('saveStaffServicePhotos',409,'VERSION_CONFLICT'),e
    with ThreadPoolExecutor(2) as pool: results=list(pool.map(concurrent,[971002,971003]))
    assert len([r for r in results if r])==1
    current=get();assert len(current['media'])==2 and current['service_internal_status']=='in_progress' and facts()==before
    replaced=save(current['service_record_version'],[photo(971004,'after')],'replace-one-photo')
    assert photo(971001) in replaced['media'] and photo(971004,'after') in replaced['media'] and len(replaced['media'])==2
    assert sql(f"SELECT COUNT(*) FROM private_media_attachment WHERE resource_id={sid} AND detached_at IS NOT NULL")=='1'
    assert facts()==before and own()['media']==get()['media']
    restart(True)
    staff,user=issue();current=get()
    assert current['media']==replaced['media'] and current['service_record_version']==replaced['service_record_version']
    end=api('completeService','POST',record+'/complete',**staff,key='complete-once',body={'service_record_version':current['service_record_version'],
      'post_service_has_new_abnormality':False,'media':current['media']})
    assert end['service_internal_status']=='completed' and end['media']==current['media']
    before=facts();final=save(end['service_record_version'],[photo(971005,'after','ears')],'late-photo',who=staff)
    assert final['service_internal_status']=='completed' and len(final['media'])==3 and own()['media']==get()['media'] and facts()==before
    assert sql(f"SELECT COUNT(*) FROM private_media_attachment WHERE resource_id={sid} AND detached_at IS NULL")=='3'
    reopened=api('reopenService','POST',record+'/reopen',**staff,key='reopen-for-visibility',body={'service_record_version':final['service_record_version']})
    assert reopened['service_internal_status']=='in_progress' and own()['media']==[photo(971001)]
    stopped=api('interruptService','POST',record+'/interrupt',**staff,key='interrupt-for-visibility',body={'service_record_version':reopened['service_record_version']})
    assert stopped['service_internal_status']=='interrupted' and own()['media']==[] and len(get()['media'])==3
    before=facts();save(stopped['service_record_version'],[photo(971001)],'no-terminal-save',409,'STATE_CONFLICT',staff);assert facts()==before
    print('PASS cross-store; reopened hides after; terminal hidden and fenced; default off; staff-only; before start; read-your-write; same-key replay; stale version; batch atomicity; no customer view before start; two concurrent writers; replace history; cold JVM and re-login; complete with existing slots; completed supplement; no photo-side money, amount or message changes')

if __name__=='__main__':
    driver=Path(__file__).resolve().parent/'private_media_release/real_stack.py'
    os.execv(sys.executable,[sys.executable,str(driver),'--check-saves',*sys.argv[1:]])
