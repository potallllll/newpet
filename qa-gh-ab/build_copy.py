"""Reproduce the already-audited ZIP bytes in an isolated build copy; no change to Git checkout/SQL files."""
from pathlib import Path
import argparse,hashlib,os,shutil
p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('new',type=Path);a=p.parse_args()
src=a.source.resolve(strict=True);out=a.new.absolute()
if out.exists() or out.parent.resolve(strict=True)!=out.parent or src in out.parents:raise SystemExit('need empty separate build copy')
out.mkdir(mode=0o700)
shutil.copytree(src/'backend',out/'backend',symlinks=False,ignore=shutil.ignore_patterns('target','.git'))
f='infra/wechat/development-appids.json';(out/f).parent.mkdir(parents=True);shutil.copyfile(src/f,out/f)
pins={
 'backend/src/main/resources/application.yml':('ed9420be2083135aff99f8467071d461d6d434c15541d74f6e02470837b4d17f','895a38eeac286af23adad9053ea97b5bfa81891d3244e000f1d88bca92a3688b'),
 'infra/wechat/development-appids.json':('f8750ac2cbc5d1095d5380bf8627046ab8f97b80c2ff5bd724aec410bf8ca273','4ba666c901994c9e1dd58e3f7c871507b0c66a8a31b7c51ef4da33673fdbd792'),
 'backend/pom.xml':('fcdfa0da0294ac139bf7c52b0658e0a4471ccc08726d6d0d834b9154644c1267','beab7c8d9a6bee661d54c9e117bedee15202fe53ea8e57f2716c72a0cb00b3dd')}
for n,(hf,hc) in pins.items():
 f=out/n;lf=f.read_bytes().replace(b'\r\n',b'\n');crlf=lf.replace(b'\n',b'\r\n')
 if hashlib.sha256(lf).hexdigest()!=hf or hashlib.sha256(crlf).hexdigest()!=hc:raise SystemExit('reviewed non-SQL resource changed: '+n)
 f.write_bytes(crlf)
print('PASS isolated byte-identical packaging profile for 3 approved non-SQL text resources; no source edit')
