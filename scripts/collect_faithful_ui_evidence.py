"""Index actual captured artifacts, never infer a pass from page mappings or absent images."""
import argparse,csv,hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CANONICAL={'R8':{'CU01','CU02','CU14','CU19','CU20','CU24','CU28','CU29','CU35','CU36','ST01','ST03','ST04','ST05','ST14','ST26','ST88','ST89'},
           'R10':{'CU30','CU31','CU32','CU33','CU34'}}
WEB_IDS={'CU36':'CU-pets','CU28':'CU-orders','CU20':'CU-service-detail'}
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('evidence',type=Path);ap.add_argument('--output',type=Path,default=ROOT/'docs/execution/complete-ui/faithful-visual-ledger.csv');args=ap.parse_args();root=args.evidence.resolve()
    with (ROOT/'docs/execution/complete-ui/sample-crosswalk.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    assert len(rows)==185 and len({r['样本ID'] for r in rows})==185
    fields=['样本ID','端','原稿页面／状态','原分类','对应操作','正式依据','原稿三宽采集','真实微信回执阶段','原生逻辑宽度','原生截图相对路径','原生截图 SHA256','浏览器真实 Vue 三宽','未完成或范围说明']
    records=[]
    for r in rows:
        sid=r['样本ID'];state=r['旧分类'];mobile=r['端'] in ('c','s')
        refs='320/375/430' if mobile and all((root/'reference'/str(n)/(sid+'.png')).is_file() for n in (320,375,430)) else '独立平台／非移动' if not mobile else '证据缺失'
        stage=next((k for k,ids in CANONICAL.items() if sid in ids and (root/('native-'+k)/'390'/(sid+'.png')).is_file()),'')
        file=root/('native-'+stage)/'390'/(sid+'.png') if stage else None
        label=WEB_IDS.get(sid,sid);sizes=[]
        for n in (320,375,430):
            if any((root/d/(label+'-'+str(n)+'.png')).is_file() for d in ('responsive-R8','shop-responsive-R10')):sizes.append(str(n))
        note='微信开发者工具390实跑、非独立真机及非三原生机型签收。' if stage else '不开放评审提案；不要以演示入口验收。' if state=='提案' else '门禁状态，不等于实际可用功能。' if state=='门禁' else '平台独立运行，本轮没有该页新的手机原生视觉回执。' if not mobile else '已做原稿与代码映射，尚无该状态当前批次的独立原生视觉回执。'
        if sid=='CU19':note+='实际无图；完整有图发布链缺私有媒体能力，另有独立合成帧组件测试。'
        if sid=='ST88':note+='操作日志未开放；只读资料与邀请复用现有授权入口。'
        values=[sid,r['端'],r['旧样本'],state,r['现 operationId'],r['原依据'],refs,stage,'390' if stage else '',file.relative_to(root).as_posix() if file else '',hashlib.sha256(file.read_bytes()).hexdigest() if file else '',','.join(sizes),note]
        records.append(dict(zip(fields,values)))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('w',encoding='utf-8-sig',newline='') as f:
        out=csv.DictWriter(f,fields,lineterminator='\n');out.writeheader();out.writerows(records)
    print(json.dumps({'catalogRows':len(records),'nativeCapturedDistinct':sum(bool(x['真实微信回执阶段']) for x in records),'mobileSourceAtAllRequestedWidths':sum(x['原稿三宽采集']=='320/375/430' for x in records),'nativeWidthsVerified':[390] if any(x['真实微信回执阶段'] for x in records) else []},ensure_ascii=False))
if __name__=='__main__':main()
