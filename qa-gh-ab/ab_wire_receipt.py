"""Collect non-sensitive evidence for a preapproved SYNTHETIC two-host recovery drill.
Pair checks compare transfer evidence only: never a recovery approval, never a data/key transfer.
"""
import argparse, datetime as dt, hashlib, json, os, re, stat, sys
from pathlib import Path
LIMIT = 64*1024*1024+64

def hashfile(p):
    before=p.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or not (28<before.st_size<=LIMIT):
        raise ValueError("invalid encrypted file type, links or size")
    if before.st_mode&0o077 or before.st_uid!=os.getuid(): raise ValueError("expected private envelope owned by drill user")
    with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW),"rb") as f:
        opened=os.fstat(f.fileno())
        if (before.st_dev,before.st_ino)!=(opened.st_dev,opened.st_ino): raise ValueError("envelope changed")
        sha=hashlib.file_digest(f,"sha256").hexdigest()
        after=os.fstat(f.fileno())
    if (opened.st_size,opened.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError("envelope changed")
    return before.st_size,sha

def host(a):
    if sys.platform!="linux": raise ValueError("host collector requires Linux")
    if not re.fullmatch("[a-f0-9]{32}",a.run) or not re.fullmatch("[a-f0-9]{32}",a.snapshot):raise ValueError("run/snapshot format")
    if not a.cipher.is_absolute() or a.cipher.resolve(strict=True)!=a.cipher:raise ValueError("use canonical absolute path to synthetic ciphertext")
    size,h=hashfile(a.cipher)
    machine=Path("/etc/machine-id").read_text().strip()
    if not re.fullmatch("[0-9a-f]{32}",machine) or int(machine,16)==0:raise ValueError("missing host identity")
    anon=hashlib.sha256(("newpet-media-ab-host-v1:"+a.run+":"+machine).encode()).hexdigest()
    # Environment labels are advisory; provider-side evidence of different fault domains is separate.
    return dict(schema=1,lane="synthetic-offhost-wire",role=a.role,run=a.run,snapshot=a.snapshot,
                machine_tag=anon,cipher_bytes=size,cipher_sha256=h,utc=dt.datetime.now(dt.timezone.utc).isoformat())

def pair(a,b):
    fields={"schema","lane","role","run","snapshot","machine_tag","cipher_bytes","cipher_sha256","utc"}
    if set(a)!=fields or set(b)!=fields or a["role"]!="A" or b["role"]!="B":raise ValueError("receipt shape/role")
    for v in (a,b):
        if v["schema"]!=1 or v["lane"]!="synthetic-offhost-wire":raise ValueError("wrong receipt scope")
        if not all(isinstance(v[k],str) and re.fullmatch(r"[0-9a-f]{"+str(n)+"}",v[k]) for k,n in (("run",32),("snapshot",32),("machine_tag",64),("cipher_sha256",64))):raise ValueError("malformed digest or ID")
        if type(v["cipher_bytes"]) is not int or not 28<v["cipher_bytes"]<=LIMIT:raise ValueError("size outside drill limit")
        if dt.datetime.fromisoformat(v["utc"]).utcoffset() is None:raise ValueError("timestamp missing offset")
    if a["machine_tag"]==b["machine_tag"]:raise ValueError("same machine identity: not an off-host drill")
    if any(a[k]!=b[k] for k in ("run","snapshot","cipher_bytes","cipher_sha256")):raise ValueError("wrong batch or transfer mismatch")
    return {"wire":"MATCH","machine_tags":"different","restored_database":"NOT_CHECKED","restored_file_bytes":"NOT_CHECKED",
            "independent_fault_domains":"REQUIRES_PROVIDER_EVIDENCE","key_custody":"NOT_CHECKED","production_DR":"NOT_ASSESSED"}

def main():
    p=argparse.ArgumentParser(description=__doc__);sp=p.add_subparsers(dest="mode",required=True)
    h=sp.add_parser("host");h.add_argument("role",choices=("A","B"));h.add_argument("--run",required=True)
    h.add_argument("--snapshot",required=True);h.add_argument("--cipher",type=Path,required=True)
    h=sp.add_parser("pair");h.add_argument("source",type=Path);h.add_argument("target",type=Path)
    a=p.parse_args()
    if a.mode=="host":o=host(a)
    else:
        def read(p):
            if p.stat().st_size>4096: raise ValueError("oversized receipt")
            return json.loads(p.read_text("utf-8"))
        o=pair(read(a.source),read(a.target))
    print(json.dumps(o,sort_keys=True))
if __name__=="__main__":
    try: main()
    except (OSError,ValueError,TypeError) as e:sys.exit("STOP: "+str(e))
