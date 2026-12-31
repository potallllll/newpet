"""Inject two explicit test callbacks in a disposable sibling of a pinned release fixture. No production source mutation."""
from pathlib import Path
import hashlib,os,sys
p=Path("tests/private_media_release/real_stack.py")
b=p.read_bytes()
if hashlib.sha256(b).hexdigest()!=os.environ["PINNED_SOURCE_FIXTURE_SHA256"]:raise SystemExit("STOP: source fixture changed; independently re-review and pin")
s=b.decode().replace("\r\n","\n")
z='   proxy.shutdown();proxy.server_close()'
if s.count(z)!=1:raise SystemExit("STOP: reviewed source hook anchors changed")
s=s.replace(z,"   import capture_release as ab\n   ab.prepare(client,api,sql,staff,who('910001'),sp,mid,data)\n   ab.export(tag,db,me,sql,dc,out,execsh,rootpw,manifest,args.jar,data)\n"+z)
t=p.with_name('gh_private_media_source_ab.py')
with t.open('x',encoding='utf-8',newline='\n') as f:f.write(s)
print(t.as_posix())
