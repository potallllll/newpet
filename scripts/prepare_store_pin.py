"""Render an append-only, reviewed STORE pin SQL statement. No network, no built-in accounts or examples."""
import argparse
import re
from decimal import Decimal, InvalidOperation

def text_expr(v, limit):
    if not isinstance(v,str) or not v.strip() or len(v)>limit or any(ord(c)<32 for c in v):raise ValueError("invalid text")
    return "CONVERT(0x"+v.encode("utf-8").hex()+" USING utf8mb4)"
def uint(v):
    if not re.fullmatch("[1-9][0-9]{0,19}",str(v)) or int(v)>2**64-1:raise ValueError("invalid positive identifier/version")
    return str(v)
def coord(v, maximum):
    if not isinstance(v,str) or not re.fullmatch(r"-?(?:0|[1-9][0-9]{0,2})(?:\.[0-9]{1,6})?",v):raise ValueError("require GCJ-02 decimal with at most six fractional digits")
    if abs(Decimal(v))>maximum:raise ValueError("coordinate out of range")
    return v
def render(store,version,address,reference,lat=None,lng=None,withdraw=False):
    sid=uint(store);version=uint(version);addr=text_expr(address,255);ref=text_expr(reference,128)
    if withdraw:
        if lat is not None or lng is not None:raise ValueError("withdraw cannot carry coordinates")
        y=x="NULL"
    else:
        y=coord(lat,90);x=coord(lng,180)
        if not Decimal(y) and not Decimal(x):raise ValueError("empty origin")
    return f"""START TRANSACTION;
INSERT INTO store_geo_pin(store_id,verified_profile_version,verified_address,store_gcj02_latitude,store_gcj02_longitude,verification_reference,recorded_by,recorded_at)
SELECT store_id,store_profile_version,store_address,{y},{x},{ref},CURRENT_USER(),UTC_TIMESTAMP(3)
FROM store WHERE store_id={sid} AND store_profile_version={version}
  AND BINARY store_address=BINARY {addr} AND store_status='active';
SELECT ROW_COUNT() AS recorded_rows;
COMMIT;"""
if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--store",required=True);a.add_argument("--version",required=True);a.add_argument("--address",required=True)
    a.add_argument("--reference",required=True,help="approved, non-sensitive verification/correction reference")
    a.add_argument("--lat");a.add_argument("--lng");a.add_argument("--withdraw",action="store_true")
    try:print(render(**vars(a.parse_args())))
    except (ValueError,InvalidOperation) as exc:a.error(str(exc))
