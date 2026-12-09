"""Disposable C2 proof setup, never a registration endpoint or provider."""
from datetime import datetime, timezone
import json


def iso(when):
    """Java Instant's canonical millisecond representation, including zero fraction."""
    when = when.astimezone(timezone.utc)
    return when.isoformat(timespec='milliseconds').replace('.000+00:00','Z').replace('+00:00','Z')


def timestamp(when):
    return when.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]


def literal(value):
    # Use UTF-8 SQL HEX literals; fixture names cannot become query fragments.
    return "CONVERT(X'"+str(value).encode('utf-8').hex()+"' USING utf8mb4)"


def document(**fields):
    return literal(json.dumps(fields, ensure_ascii=False))


def fact(sql, *, store, order, settlement, staff, ref, locked, verified, sequence=1,
         predecessor=None, state='verified', cause='recorded_receivable_too_low'):
    store,order,settlement,staff,sequence=map(int,(store,order,settlement,staff,sequence))
    previous='NULL' if predecessor is None else str(int(predecessor))
    previous_version='NULL' if predecessor is None else str(sequence-1)
    canonical=document(order_id=str(order),settlement_id=str(settlement),source_version=str(sequence),
                       cause_code=cause,locked_amount=locked,verified_receivable_amount=verified)
    return sql(f"""
        START TRANSACTION;
        INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,new_state,
               related_request_id,audit_created_at)
        VALUES({store},'system',{staff},'c2.local_receivable_verified','order_settlement',
               '{settlement}',{canonical},'c2-isolated-fixture',UTC_TIMESTAMP(3));
        INSERT INTO settlement_receivable_fact(store_id,order_id,settlement_id,verified_fact_ref,
               fact_version,supersedes_fact_id,predecessor_version,source_kind,source_audit_id,source_version,
               source_snapshot_digest,verified_receivable_amount,cause_code,fact_status,verified_by_staff_id)
        SELECT {store},{order},{settlement},{literal(ref)},{sequence},{previous},{previous_version},
               'local_reconciled_order',a.audit_log_id,{sequence},
               UNHEX(SHA2(CAST(a.new_state AS CHAR CHARACTER SET utf8mb4),256)),
               {literal(verified)},{literal(cause)},{literal(state)},{staff}
        FROM audit_log a WHERE a.audit_log_id=LAST_INSERT_ID();
        SELECT LAST_INSERT_ID();
        COMMIT;
        """)


def voucher(sql, *, store, order, settlement, staff, code, amount, when, method='cash', binding=True,
            receipt_role='verified_unbooked_supplement', initial_id=None):
    store,order,settlement,staff=map(int,(store,order,settlement,staff))
    digest=literal('newpet:c2:synthetic-receipt:'+code)
    if initial_id is None:
        initial_id=sql(f"SELECT payment_record_id FROM payment_record WHERE store_id={store} AND order_id={order} "
                       f"AND settlement_id={settlement} AND record_kind='initial_settlement'")
    assert initial_id=="" or str(initial_id).isdigit()
    source=dict(order_id=str(order),settlement_id=str(settlement),receipt_ref=code,
                payment_method=method,verified_amount=amount,occurred_at=iso(when),
                initial_payment_record_id=str(initial_id))
    if receipt_role is not None:
        source["receipt_role"]=receipt_role
    canonical=document(**source)
    audit=(f"""INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,new_state,
                    related_request_id,audit_created_at) VALUES({store},'system',{staff},
                    'c2.local_receipt_verified','external_collection_evidence',@receipt,{canonical},
                    'c2-isolated-fixture',UTC_TIMESTAMP(3));""" if binding else '')
    return sql(f"""
        START TRANSACTION;
        INSERT INTO external_collection_evidence(store_id,payment_method,reference_digest,verified_amount,occurred_at)
        VALUES ({store},{literal(method)},UNHEX(SHA2({digest},256)),{literal(amount)},{literal(timestamp(when))});
        SET @receipt=LAST_INSERT_ID();
        {audit}
        SELECT @receipt;
        COMMIT;
        """)
