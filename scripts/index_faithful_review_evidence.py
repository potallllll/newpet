"""Package only a completed, same-checkout CI run as an offline engineering evidence index.
Source reference and executed UI are deliberately different columns. No rights, source, or target inferred from filenames alone.
Usage: python scripts/index_faithful_review_evidence.py ./immutable-R20 ./reference ./out --checkout ./immutable-checkout --log ./run.log --sha FULL_SHA
"""
import argparse,csv,hashlib,html,json,re,shutil,struct,subprocess
from collections import Counter,defaultdict
from pathlib import Path

# Canonical, reviewed suite-to-sample mapping. New screens must be reviewed here; a random screenshot cannot inflate coverage.
SUITES={
 'asset_history_ui':('CU45 ST21 ST22 ST24 ST25','03c §4.1、4.2、8：本店充值原单、已赠权益、实收日期与录入日','有效店员、本人顾客，另有同店老板准备启用模板','两笔丢失真实201的充值/赠券原请求恢复无重复；21笔原充值、21模板与本人流水真实游标，分开收款/录入日期、客观余额23.60、历史撤回仅1张，不改原账。','PASS real member asset histories:'),
 'boarding_snack_paths_ui':('CU27 CU29','03j、03e：加餐先生成本人原购买需求','本人在住顾客','非加餐SKU不得混入；原生选择宿主、取舍数量、独立备注与丢真实201仅一次加餐需求，无喂食/收款/库存预占。','PASS true original controls:'),
 'customer_hub_paths_ui':('CU29','03、03b、03c、03j：本人原单与在住、门店公开页面','本人顾客','首页消息/营业时间/推荐真实入口，钱包刷新、20+2原单分页、原寄养和本批收款回读；人/店/单及库存无写。','PASS true original controls:'),
 'shop_estimates_ui':('CU30 CU31 CU32 CU33 CU34','03e、03d：本店商品需求不付款，门店确认后才有正式应收','本人顾客、本店经办','真实0.10×3+0.20×2参考合计0.70；更改数量或备注、取消/二次核实不产生交易。明确提交一次，两行原申请及最终备注，正式应收未确认、预占/付款0；实际缺货显示待核对不能提第二单','PASS exact cart preview only'),
 'hours_temp_ui':('ST32 ST91 ST94','04 §3/4：门店营业与项目、临时顾客及逐宠开单，03a 原预约不随营业调整自动变化','老板、有效员工、门店临时顾客和另一位已绑定顾客','真实改每周营业、增加并移除临休，原预约不取消、新单422/201；店内护理项目不向顾客开放；临时客新建猫、六项检查及已成功201丢回执后只一原单，零收款','PASS actual weekly replacement'),
 'booking_paths_ui':('CU14 CU15 CU17 ST28','03a、04 预约与改期；03j寄养意向非入住；既有幂等恢复','同店顾客与实名测试店员、两只本人宠物','寄养申请真实201和已有详情200先后丢失，只有1个原预约。四次双方修改建议各自查原版本/原宠物/离店日，明确撤回或保留原预约，独立拒绝留原因；另查22条本人预约，不开服务原单','PASS original boarding appointment lost real creation'),
 'owner_filters_ui':('ST86 ST98 ST99 ST100','04 §3.0.10/.15、03c §8、M3.2-B/E1；模板条款及业绩按归属独立读','门店老板、两位不同的普通员工、实名测试顾客','准确0.8750折扣比例、门槛30、最多7.50、仅真实客户项目与SKU；老板分页/普通员工与全店收款10/13.20/23.20，不因筛选改账','PASS actual owner percentage template'),
 'identity_inbox_paths_ui':('CU08 CU12 CU36','03f §3 与 02/10d；同一User当前门店截止时点、已有同AppID换绑确认','原顾客、未绑定的新微信、另一家本店任职的收件人','真实批量确认只动旧31条；过程中新增1条、另一店及其他用户保持未读。取消丢204重试不换绑；一次合法换绑保留全部原宠物与原预约，旧完整会话401且无充值或收款','PASS real original-account rebind and scoped inbox'),
 'stock_paths_ui':('ST66 ST70 ST71 ST72 ST73','04 商品、M3.1-A/B；原单预占、原库存单据与本店兜底分类','普通有效门店员工、已绑定本人顾客','有库存原商品不删，误建无引用零库存仅删特定一笔；改分类/上下架不改原记录，6库存的预占3→2→0，原订单显式取消，不收款；新SKU随入库2件成本3.60','PASS real stock admin'),
 'commerce_paths_ui':('CU28 CU29 CU31 CU33 CU34 CU46','03d、03e、03c §8，本人本店商品原单/历史与持券投影','本人顾客、隔离其他顾客、原店经办','非虚构回执：实际加购和直接提单后分别丢一次成功回执，原请求重读不重算；22笔历史、20张可用+1张历史券，原库存/收款不变','PASS real commerce paths'),
 'admission_ui':('ST46','03j、04 寄养逐宠实际入住及预约拒收','本店员工、顾客','逐宠检查并接收，差异日价及秒值实际保存；仅明确拒收的宠物留痕，整笔预约取消，不代收款','PASS actual two-pet admission'),
 'interrupt_ui':('ST43 ST44','04 §4.3/4.4、03d，原服务中止与实际整单应收分开','本店普通员工、独立顾客','实际整单可只中止未收费；真实38元仅明确原单保存一次；未产生完成通知/收款，多宠余宠不终止','PASS real interruption without remark'),
 'walkin_ui':('ST32','04 §3.7、§4.3/4.4；会员现场开单→逐宠检查→原预约匹配','有效普通员工、同店本人顾客','两只宠物分别选项目/实际价和六项检查；慢匹配期间改备注旧单不发，重新明确确认仅一单两服务/零收款','PASS actual two-pet member walk-in'),
 'workbench_hub_ui':('ST01 ST03 ST04 ST06 ST09 ST10 ST13','04 §3.0.3、10d，真实任职/站内通知及原单范围','有效普通员工、老板、已移出但保留原顾客身份的人员','工作台原待办与两只实际在住；本人改称呼仅1次；原预约先核对再读通知，重开未重复；真实移出和旧凭证拒绝','PASS actual employee hub'),
 'store_switch_ui':('CU03 CU04 CU05 CU06','03g §11、03a、10b；当前有效门店与本人业务范围','顾客本人、两家真实隔离门店','选店/取消、乙店无公开项目但保留既有原单/其他预约类型、失效偏好及失效深链显式重选；资金和关联未迁移','PASS real two-store choices'),
 'booking_entry_ui':('CU07 CU08 CU14','03a、03g、03i、10a §13.3；正式微信登录／独立绑定','未绑微信、授权后的本人、另一名有宠顾客','独立绑定、拒绝、每次退出旧会话失效；本机动态效果不串号；双宠双项目、422及单次保存独立回读','PASS independent WeChat-only login'),
 'pet_history_ui':('CU42','03b §7：宠物维度历史与订单维度原单；本人本店','顾客本人，两只同名宠物、独立空档案','同单不同宠物、继续加载、实际寄养、选择后仅对目标结果登记已看，原金额和数量不动','PASS per-pet saved order'),
 'current_ui':('CU02 CU19','03 §5.1、03i §3.2–3.3、03b §7；现行本人当前结果版本只读字段','同店本人顾客、有效工作人员','首页3张、全部4项；未读结果首次显式查看后1/0→1/1，旧订单重进不重复写/不付款','PASS real customer home 3 → 4'),
 'refund_ui':('ST23 ST62 ST63 ST64','03c/03d、04 §4、M3.2-D，仅已许可本地开发门禁','有效普通员工、本店本人顾客','关闭一草稿不动款；原批实退8分现金6/微信记账2，充值退20收回2，原票据/目录/钱包重新读取','PASS isolated existing refund gate only'),
 'member_assets_ui':('ST20 ST21 ST22 ST24 ST25','03c §8、04 §3.0.14/.15、M3.2-A/B；本店子账','有效员工、已绑定顾客','现金充值一次、单笔流水；赠券二张只收回一张、余额不动，原收款历史与服务端门禁','PASS recorded exactly one offline'),
 'directory_ui':('ST14 ST15 ST16 ST17 ST18 ST19','04/10d、02、本店顾客/宠物 M2.1；门店与个人资料分离','有效普通员工、其他店员工、普通顾客','同名及晚回执、创建一客两宠、会员原客户带入，与个人及资金行数独立核验','PASS real staff/customer directory'),
 'customer_stay_ui':('CU24 CU25 CU27','03d、03e、04 §5 与 M3.2-E2','已绑定顾客、门店经办','双宠独立日价与可见照护、分批离店、加餐需求仅归属于当前宠物且不造喂食','PASS customer cold home, exact siblings'),
 'coupon_ui':('ST99 ST100','03c §8、04 §3.0.15 与 M3.2-B','老板、普通员工、已领券顾客','模板实际保存、丢失/错额回执、本人已领实例快照与禁用后的权限','PASS template mismatch after real commit'),
 'report_ui':('ST85 ST86 ST87 ST98','04 §3.0.10、§3.0.4.2；M3.2-E1 原单归属','有效普通员工、另一员工、老板','明确转出本人一单，收款、分账、库存不变；两人及本店独立合计；接收员工停在本人业绩页时被老板真实移出，原本店入口与旧经营凭证立刻401、不回显旧数据，顾客身份与历史原账保留。','PASS own original/paid/due/waived separately'),
 'switch_ui':('CU35','02、现行单 AppID 会话契约；授权员工/老板显式切换','门店老板、普通员工、普通顾客','真正的慢回执、一次切换与旧令牌拒绝、跨用户冷启动；业务行数不变','PASS real slow receipt'),
 'stock_ui':('ST66 ST67 ST69 ST70 ST71 ST72 ST73 ST74','04、M3.1-A/B；商品与库存的原单/流水约束','普通员工、顾客','原单预占、实收、实退与可再售、匿名柜台、独立 SQL 可用库存','PASS actual staff category + single SKU'),
 'shop':('CU30 CU31 CU32 CU33 CU34','03e、04、M3.1-B；本人本店购买需求','已登录顾客','只明确提交一次，商品与本人购物车及未收款原单独立回读','PASS SQL exactly one store/customer product request'),
 'boarding_ui':('ST45 ST47 ST48 ST49 ST50 ST51 ST52 ST53','04 §5；03b、03j','门店老板、独立顾客','分批离店和应收、更正、异常结果原行；顾客可见范围','PASS separately read notification'),
 'pet_ui':('CU36 CU37 CU38 CU39','03b、03a；原预约回填','顾客','旧宠版本、新宠新增与显式修改；生日在原字段持久化','PASS separate explicit edit'),
 'onboarding_ui':('ST11 ST12','02、04；现行单 AppID 邀请契约','无任职顾客、有效员工、新老板','任职、门店、角色及原顾客身份','PASS independently reauthenticated both'),
 'wallet_inbox_ui':('CU12 CU13 CU44 CU45 CU46 ST08','03c、03f、03i、04','顾客、门店老板','钱包原单／分账与 read_at 主体；列表不记已读','PASS both genuine isolated mailbox'),
 'appointment_ui':('CU15 CU16 CU17 CU18 ST26 ST27 ST28','03a、04 §3.7','顾客、门店老板','双向改期六阶段、单次明确取消、无消费单','PASS one real booking through'),
 'arrival_ui':('ST02 ST29 ST30 ST31','03a §6/11、04 §3.7','顾客、门店老板','到点不自动失约，明确到店开单不自动开工、收款','PASS real near-term booking'),
 'cash_ui':('CU28 CU29 ST55 ST56 ST57 ST58 ST59 ST60 ST61','03d、04 §4/财务；原单与离店批次范围','顾客、有效普通员工','原价80、复核67.25、挂单/沟通/解挂零收款，再明确登记现金；两端真实读取与SQL','PASS independent customer and regular employee'),
 'owner_ui':('ST05 ST88 ST89 ST91 ST92 ST93 ST94 ST95 ST96 ST97 ST101','02、03a、04、10d；单 AppID 身份；权益码默认关闭','老板、普通员工、独立顾客','真实任职停用、复职、移出与令牌；12小时入职邀请；权益码门禁、营业日历和历史价格','PASS separate benefit-code gate'),
 'service_ui':('CU01 CU20 ST33 ST34 ST35 ST36 ST37 ST38 ST39 ST40 ST41 ST42','03d、04 §4','有效普通店员、独立顾客、老板','逐宠检查、开工、护理、完成、更正、重新处理；同单兄弟与未收款','PASS true staff check-to-start'),
}
W=(320,375,430)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def filedata(p):
 b=p.read_bytes()
 if b[:8]!=b'\x89PNG\r\n\x1a\n' or b[12:16]!=b'IHDR':raise ValueError(f'Invalid PNG: {p.name}')
 width,height=struct.unpack('>II',b[16:24]);return {'width':width,'height':height,'sha256':hashlib.sha256(b).hexdigest()}
def main():
 a=argparse.ArgumentParser();a.add_argument('run',type=Path);a.add_argument('reference',type=Path);a.add_argument('output',type=Path);a.add_argument('--checkout',type=Path,required=True,help='immutable, clean checkout that actually ran the tests');a.add_argument('--log',type=Path,required=True);a.add_argument('--sha',required=True);args=a.parse_args()
 root=Path(__file__).resolve().parents[1];hashed=args.sha
 if not re.fullmatch(r'[a-f0-9]{40}',hashed):raise ValueError('full immutable Git SHA required')
 known=subprocess.check_output(['git','rev-parse','--verify',hashed+'^{commit}'],cwd=root,text=True).strip();assert known==hashed
 assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=args.checkout,text=True).strip()==hashed
 assert not subprocess.check_output(['git','status','--porcelain'],cwd=args.checkout,text=True).strip(),'test checkout must still match its recorded source'
 with (root/'docs/execution/complete-ui/faithful-visual-ledger.csv').open(encoding='utf-8-sig') as f:legacy=list(csv.DictReader(f))
 assert len(legacy)==185 and len({r['样本ID'] for r in legacy})==185
 if (args.run/'source-commit.txt').exists():assert (args.run/'source-commit.txt').read_text().strip()==hashed
 def source_csv(name):
  data=subprocess.check_output(['git','show',hashed+':docs/execution/complete-ui/'+name+'.csv'],cwd=root).decode('utf-8-sig')
  return list(csv.DictReader(data.splitlines()))
 cross={r['样本ID']:r for r in source_csv('sample-crosswalk')};assert set(cross)=={r['样本ID'] for r in legacy}
 vue=source_csv('vue-route-diff');old_vue=[r for r in vue if r['原合成候选 Vue（catalog.vue）'].startswith('apps/')];assert len(vue)==29 and len(old_vue)==28 and len({r['现行完整路径'] for r in old_vue})==25 and len({r['现行完整路径'] for r in vue})==26
 for entry in vue:
  path=entry['现行完整路径'];entry['本次精确候选 git blob']=subprocess.check_output(['git','rev-parse',hashed+':'+path],cwd=root,text=True).strip()
 ops=source_csv('ops-diff');assert len(ops)==149
 identity=source_csv('single-appid-states');anchors=source_csv('anchor-diff');assert len(identity)==21 and len(anchors)==86
 complete=args.log.read_text();assert 'Traceback (most recent call last)' not in complete and 'AssertionError' not in complete
 out=args.output;out.mkdir(parents=True,exist_ok=True)
 if any(out.iterdir()):raise ValueError('Choose a fresh output directory to avoid mixing previous evidence.')
 # Newer test browsers annotate only live app-native elements at compile time.
 # The published bundle is unchanged; reverify each touched source bytes against this exact commit.
 controls=source_csv('controls');assert len(controls)==583
 target_rows={r['候选源控件']:r for r in controls if r.get('候选源控件')};assert not target_rows or len(target_rows)==583
 verified_files={};touches=defaultdict(Counter);touch_routes=defaultdict(set);touch_phases=defaultdict(set);source_events=0;trusted=Counter();trust_seen=False;layouts_seen=False;placed=defaultdict(set);visible_hit=defaultdict(set);enabled_placements=defaultdict(set)
 proof=defaultdict(list);steps=[];receipts=[];suites=[]
 for key,(allow,rule,role,effects,passed) in SUITES.items():
  d=args.run/key
  if not d.exists():continue
  assert passed in complete,key+' final independent persistence assertion missing'
  evidence=out/'runs'/key;evidence.mkdir(parents=True)
  allowed=allow.split();names={f.name[:-len('-320.png')] for f in d.glob('*-320.png')};assert names and all(n.split('-')[0] in allowed for n in names)
  traces=sorted(d.glob('control-trace-*.json'));assert traces,key+' no trace'
  for t in traces:
   data=json.loads(t.read_text());assert data['scenarioPassed'] is True
   # Deliberately use only the gateway's already sanitized method/path/status. No query string, headers, body, credentials or phone input.
   network=data['traffic'];assert all(len(r)==3 and r[0] in {'GET','POST','PUT','PATCH','DELETE'} and re.fullmatch(r'/api/v1/[A-Za-z0-9_./-]+',r[1]) and isinstance(r[2],int) for r in network)
   if data.get('sourceBindings') is not None:
    known={};assert target_rows
    for binding in data['sourceBindings']:
     ref=binding['ref'];file=binding['file'];assert re.fullmatch(r'[0-9a-f]{64}-[1-9][0-9]*',ref) and ref not in known
     assert (file.startswith('apps/miniapp/src/') and file.endswith('.vue') or file in {'apps/shared/login.html','apps/shared/message-center.html'}) and '..' not in file.split('/')
     if file not in verified_files:verified_files[file]=hashlib.sha256(subprocess.check_output(['git','show',hashed+':'+file],cwd=root)).hexdigest()
     assert binding['fileSHA']==verified_files[file], 'source blob mismatch: '+file
     row=target_rows.get(ref)
     if row:assert row['现有文件']==file and int(row['改后行'])==binding['line'] and row['控件']==binding['tag']
     known[ref]=binding
    if 'layouts' in data:
     layouts_seen=True
     for frame in data['layouts']:
      assert frame['name'] in names and frame['width'] in W and len(frame['items'])==len({r['ref'] for r in frame['items']})
      label=key+'/'+frame['name']+'@'+str(frame['width'])
      for r in frame['items']:
       ref=r['ref'];assert ref in known and isinstance(r['enabled'],bool) and isinstance(r['visibleHit'],bool)
       placed[ref].add(label)
       if r['enabled']:enabled_placements[ref].add(label)
       if r['visibleHit']:assert r['enabled'];visible_hit[ref].add(label)
    for event in data['domEvents']:
     ref=event.get('source')
     if not ref:continue
     assert ref in known and event['event'] in {'click','input','change','getphonenumber','confirm','submit','error'} and event['event'] in known[ref]['eligibleEvents'];source_events+=1
     if 'hostEventTrusted' in event:
      trust_seen=True;assert event['targetVisible'] is True and event['enabled'] is True
      if event['hostEventTrusted']:trusted[ref]+=1
     touches[ref][event['event']]+=1;touch_routes[ref].add(event['route']);touch_phases[ref].add(key+'/'+data['scenario'])
   actions=data['actions'];action_fields={'step','label','firstHttpIndex','throughHttpIndex','eventDelivered'};assert all(set(s) in (action_fields,action_fields|{'inputMode'}) and s.get('inputMode') in (None,'chromium-pointer','source-dom-click') for s in actions)
   receipts.append({'suite':key,'phase':data['scenario'],'actions':len(actions),'lowLevelEvents':len(data['domEvents']),'requests':len(network),'validation':effects,'rule':rule,'role':role,'source':hashed})
   for step in actions:steps.append({'suite':key,'phase':data['scenario'],'step':step['step'],'label':step['label'],'inputMode':step.get('inputMode','legacy host event'),'eventDelivered':step['eventDelivered'],'rule':rule,'role':role,'networkDuringClick':network[step['firstHttpIndex']:step['throughHttpIndex']], 'meaning':('观察到控件点击事件' if step['eventDelivered'] else '操作已派发，但没有相符的点击回执')+'；事务结果见该场景独立持久化断言；非微信真机'})
   shutil.copyfile(t,evidence/t.name)
  for name in sorted(names):
   can=name.split('-')[0];frames=[]
   for w in W:
    p=d/f'{name}-{w}.png';facts=filedata(p);assert facts['width']==w
    dest=evidence/p.name;shutil.copyfile(p,dest);frames.append({'width':w,'path':dest.relative_to(out).as_posix(),**facts})
   proof[can].append({'state':name,'suite':key,'frames':frames,'note':'宿主确认框，非微信系统截图' if 'dialog-adapter' in name else '权益码默认关闭；无生成、分享或入职调用' if can=='ST101' else '门禁外观：没有真实上传下载' if can=='ST39' else '真实 Vue + 临时 API；视觉证据不等于逐控件验收'})
  suites.append(key)
 if (args.run/'passed-suites.txt').exists():assert set(suites)==set((args.run/'passed-suites.txt').read_text().splitlines())
 rows=[]
 for r in legacy:
  code=r['样本ID'];refs=[]
  for w in W:
   p=args.reference/str(w)/(code+'.png')
   if not p.is_file():continue
   facts=filedata(p);dest=out/'reference'/str(w)/p.name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest);refs.append({'viewport':w,'path':dest.relative_to(out).as_posix(),**facts})
  native={'stage':r['真实微信回执阶段'],'width':r['原生逻辑宽度'],'legacyPath':r['原生截图相对路径'],'recordedSHA256':r['原生截图 SHA256'],'scope':'历史 Windows 原生工具记录，仅转录旧清单；未在此候选重新执行'} if r['真实微信回执阶段'] else None
  states=proof.get(code,[])
  rows.append({'id':code,'name':r['原稿页面／状态'],'role':r['端'],'classification':r['原分类'],'rule':r['正式依据'],'ops':r['对应操作'],'vueAtOriginalCatalogue':cross[code]['原 catalog.vue 文件'],'vueAtUnified':cross[code]['基线单端对应文件'],'methodPath':cross[code]['现方法/契约路径'],'scopeAtMapping':cross[code]['差异/门禁'],'originalFrames':refs,'legacyNative':native,'cloudFrames':states,
   'verdict':'本 SHA 有三宽浏览器回执，非原生验收' if states else '此 SHA 本轮无对应浏览器回执；不计通过','originalScope':r['未完成或范围说明']})
 totals={'samples':len(rows),'originalMobileThreeWidths':sum(len(r['originalFrames'])==3 for r in rows),'testedSampleIDs':sum(bool(r['cloudFrames']) for r in rows),'states':sum(map(len,proof.values())),'executedPNG':sum(len(f['frames']) for f in sum(proof.values(),[])),'legacyNativeIDs':sum(bool(r['legacyNative']) for r in rows),'recordedActionSteps':len(steps),'suites':suites,'sourceSHA':hashed}
 if target_rows:
  cols=['原控件编号','文件','原行','候选行','原作用','控件类型','候选源键','该原控件收到宿主事件次数','事件类型与次数','对应实际阶段','实际路由','其中浏览器可信事件次数','证据边界']
  with (out/'原583控件实际触达台账.csv').open('w',encoding='utf-8-sig',newline='') as ledger:
   writer=csv.writer(ledger);writer.writerow(cols)
   for r in controls:
    ref=r['候选源控件'];count=sum(touches[ref].values())
    writer.writerow([r['编号'],r['现有文件'],r['原行'],r['改后行'],r['原始功能'],r['控件'],ref,count,json.dumps(touches[ref],ensure_ascii=False),'; '.join(sorted(touch_phases[ref])),'; '.join(sorted(touch_routes[ref])),trusted[ref] if trust_seen else '旧批次未测此维度','该源控件实际接收事件；不是所有数据/权限分支或原生通过' if count else '这批没有该源控件的直接宿主事件；组件间事件也不冒充按钮点击'])
  totals['originalControlOccurrences']=len(controls);totals['originalOccurrencesWithBrowserEvents']=sum(bool(touches[ref]) for ref in target_rows);totals['verifiedSourceDOMEvents']=source_events
  if trust_seen:totals['originalOccurrencesWithBrowserTrustedEvents']=sum(trusted[ref]>0 for ref in target_rows);totals['browserTrustedSourceEvents']=sum(trusted.values())
 if layouts_seen:
  with (out/'原583控件画面可见性（非点击）.csv').open('w',encoding='utf-8-sig',newline='') as f:
   w=csv.writer(f);w.writerow(['原编号','原功能','已有布局场景数','布局中启用场景数','截图视窗中有可选命中点的场景数','有命中点的画面（状态与宽）','直接事件数','证据边界'])
   for ref,r in target_rows.items():
    w.writerow([r['编号'],r['原始功能'],len(placed[ref]),len(enabled_placements[ref]),len(visible_hit[ref]),'; '.join(sorted(visible_hit[ref])),sum(touches[ref].values()),'看到并非点过；视窗未命中也不是功能永不可达。'])
  totals['originalLaidOutInFrames']=sum(bool(placed[ref]) for ref in target_rows);totals['originalHitTestableInFrames']=sum(bool(visible_hit[ref]) for ref in target_rows)
 for name,data in [('原稿映射与候选差量',{'sourceSHA':hashed,'vue28OriginalPlusOneNewEntry':vue,'operations149':ops,'singleAppID21':identity,'anchors86':anchors}),('覆盖索引',{'totals':totals,'samples':rows}),('逐步操作记录',steps),('事务核对场景',receipts)]:
  (out/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
 (out/'核对说明.md').write_text(f"""# 原稿与实跑按编号索引
代码 {hashed}；原始185条。源截图指用户原稿，不是应用已实现。请双击 index.html 离线查看，也可直接看 PNG 和 JSON。
- 本次三宽浏览器的原编号：{totals['testedSampleIDs']}。画面子状态 {totals['states']}，PNG {totals['executedPNG']}，逻辑宽度320/375/430。没有在此候选实际执行的原编号一律不标通过。
- 旧 Windows 工具记录 {totals['legacyNativeIDs']} 个编号在索引独立标示为旧证据；不是当前候选真机验收。平台 Web M7、媒体、提案与退役锚点不因为原稿存在而开通。
- JSON 单列原始映射、逐步交互和场景末独立 API/SQL断言。网络窗口是每次显式按钮点击时观测到的请求，不用于推断后台事务，不含输入值。原生控件适配时的细粒度事件分类在 runs 各标记 trace 中，不等于原583个AST控件逐项实测。
""")
 if target_rows:
  with (out/'核对说明.md').open('a') as note:note.write(f"\n原583项源控件中，有 {totals['originalOccurrencesWithBrowserEvents']} 项接收了至少一个经候选源码与精确提交校验的真实宿主 DOM 事件。逐项请看原583控件实际触达台账.csv；没触达均明确记录。不把前端事件当作业务持久化、每个身份或真机通过。\n")
 # Static HTML, no JS, requests or third-party assets; use plain links rather than auto-loading all images on a phone.
 e=html.escape
 fmt=lambda frame,label:f'<a href="{e(frame["path"],quote=True)}">{e(label)}</a>'
 widthlinks=lambda group:' · '.join(fmt(f,str(f.get('viewport',f['width']))) for f in group)
 markup=[]
 for r in rows:
  mid=next((f for f in r['originalFrames'] if f['viewport']==375),None)
  def panel(g):
   app=next(f for f in g['frames'] if f['width']==375)
   comparison=('<details><summary>375px 原稿 / 实跑并排</summary><div class="pair"><figure><figcaption>用户原稿</figcaption><img loading="lazy" alt="原稿 '+e(r['id'])+'" src="'+e(mid['path'],quote=True)+'"></figure><figure><figcaption>实际 Vue；非微信原生</figcaption><img loading="lazy" alt="实际 '+e(g['state'])+'" src="'+e(app['path'],quote=True)+'"></figure></div></details>') if mid else ''
   return '<li>'+e(g['state'])+'：'+widthlinks(g['frames'])+'<small>'+e(g['note'])+'</small>'+comparison+'</li>'
  states=''.join(panel(g) for g in r['cloudFrames'])
  markup.append('<details><summary>'+e(r['id']+' '+r['name'])+(' <b>云端三宽</b>' if states else '')+'</summary><p>'+e(r['classification']+' · '+r['rule'])+'</p><p>原稿 '+(widthlinks(r['originalFrames']) or '见设计包')+'</p><ul>'+(states or '<li>当前候选未实测此编号</li>')+'</ul><small>'+e(r['originalScope'])+'</small></details>')
 (out/'index.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NewPet 原稿与实跑索引</title><style>body{max-width:800px;margin:24px auto;padding:0 16px;background:#f7f3ed;color:#32291f;font:16px/1.55 -apple-system,sans-serif}details{padding:10px 14px;background:white;border:1px solid #e7ded2;border-radius:10px;margin:5px 0}summary,a{cursor:pointer}a{color:#754019}small{display:block;color:#64594f}b{font-size:12px;color:#765022}code{overflow-wrap:anywhere}.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;align-items:start}.pair figure{margin:6px 0;min-width:0}.pair figcaption{font-weight:600;margin-bottom:5px}.pair img{display:block;width:100%;height:auto;border:1px solid #e7ded2;border-radius:7px}@media(max-width:520px){body{margin:10px auto;padding:0 7px}details{padding:7px}.pair{gap:5px}.pair figcaption{font-size:12px}}</style><h1>NewPet 原稿与实跑索引</h1><p>候选 <code>'+e(hashed)+'</code><br>185 个原编号；本次有三宽云浏览器回执 '+str(totals['testedSampleIDs'])+' 个。原稿不代表软件已开通；浏览器截图不是微信真机。</p>'+''.join(markup)+'</html>')
 print(json.dumps(totals,ensure_ascii=False))
if __name__=='__main__':main()
