// UI-only baseline: original handlers, native control contracts and ancestor guards
// must survive this visual integration. This is a structural proof, not an E2E receipt.
'use strict'
const fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process'),crypto=require('node:crypto'),assert=require('node:assert/strict')
const {parse}=require('@vue/compiler-dom'),{parse:parseSfc}=require('@vue/compiler-sfc')
const ROOT=path.resolve(__dirname,'..'), SRC='apps/miniapp/src', ORIG='1cad5a4631c63a876a7d50f3c71df3ef851c03c8'
const dist=path.resolve(process.env.UNI_OUTPUT_DIR||path.join(ROOT,'apps/miniapp/dist/build/mp-weixin'))
const baseline=path.join(__dirname,'fixtures/design/role-control-digest.json')
const sha=s=>crypto.createHash('sha256').update(s).digest('hex'), clean=s=>String(s||'').replace(/\s+/g,' ').trim()
const files=fs.readdirSync(path.join(ROOT,SRC),{recursive:true}).filter(f=>f.endsWith('.vue')).map(f=>SRC+'/'+f.replaceAll('\\','/')).concat(['apps/shared/login.html','apps/shared/message-center.html']).sort()
const {scan}=require('./fidelity-control-source.cjs')
const read=(file,old=false)=>old?cp.execFileSync('git',['show',ORIG+':'+file],{cwd:ROOT,encoding:'utf8'}):fs.readFileSync(path.join(ROOT,file),'utf8')
const rows=old=>files.flatMap(f=>scan(f,read(f,old)))
const key=xs=>({count:xs.length,sha256:sha(xs.map(x=>x.id).sort().join('\n'))})
// Compare existing controls in their reviewed R64 shape after checking the exact R65 structural delta:
 // 2 auth event handlers; 12 stricter enrollment controls; 4 new input/submit/official-proof controls.
const raw=rows(false),r65=JSON.parse(read('tests/fixtures/design/r65-mobile-entry-delta.json'))
assert.equal(r65.base,'fc6a405c0cdc24847bdb99db4f7e1bab8fe43749')
const replacements=new Map(),add=new Set(r65.added.map(a=>a.id))
// R67 keeps both R65 manual-entry controls, but binds native input and the prompt epoch.
for(const [before,after] of [
 ['e9fa619e63be294ebbaa72e46824e9a7bc09962e263bb7903d9c1d8599b3585a','b6328ddd1753dffd4965c1bb2e2d84f2b68f1bc28cf0fb20bcc8411e29cde80f'],
 ['cff576fb1f96c670b64e909154067bf2cb6fec835e0f3157c71e61ee541e6088','a6101a04747729e7b7642588319eaa5db06dce6ecfbb75a21f9aaf94411cfb59']
]){assert.ok(add.delete(before));add.add(after)}
// R66 adds exactly one explicitly authorized nearby-location button and one manual fallback.
for(const id of ['1450803fe18199ab10f59ab39a8620bc15bcaa08dc578308e4d21e46d378e6b1','8884b62de1a30aa8130a974bb41399a5852b562a4a6070b08a96c69917db60b7'])add.add(id)
// R70 adds exactly the photo next-step button; this structural check is not a persistence receipt.
add.add('8c778b580f075d5b89c14077fbaa456a9bf2c1fae586b96aee857a0e92e22e3e')
// R69 restores exactly the 12 original onboarding controls; only the two auth event adapters stay mapped.
const keepAuth=new Set(['88b58214289e56adc0e6ffcadf399ef3db445dbecf2a688872c03bb9076598e2','de5a7f0324f610421e362e58bb0f155e912474daa0ebebf907945430e07e2fcd'])
for(const file of new Set(r65.mapped.map(x=>x.file))){
 const prior=scan(file,cp.execFileSync('git',['show',r65.base+':'+file],{cwd:ROOT,encoding:'utf8'}))
 for(const m of r65.mapped.filter(x=>x.file===file)){
  const prev=prior.find(x=>x.id===m.before),now=raw.find(x=>x.id===(keepAuth.has(m.after)?m.after:m.before))
  assert.ok(prev&&now&&prev.tag===now.tag&&prev.file===now.file)
  if(now.id!==prev.id)replacements.set(now.id,prev)
 }
}
const addedIds=raw.filter(c=>add.has(c.id)).map(c=>c.id)
assert.deepEqual([replacements.size,raw.filter(c=>replacements.has(c.id)).length,add.size,addedIds.length,new Set(addedIds).size],[2,2,7,7,7])
const curr=raw.filter(c=>!add.has(c.id)).map(c=>{
 const p=replacements.get(c.id);return p?{...p,line:c.line,occurrence:c.occurrence,currentControlId:c.id,actualGates:c.ctx,actualBehavior:c.behavior}:c
})
// The original 583 are still checked byte-for-byte. Only these two approved
// UI-only controls are additional: neither issues an appointment or bypasses auth.
const additions=new Map([
 ['98df61876e322da4c0939c9d2eaff7c7d4ff314a85750f33abc2faa854a3d30e','重新加载宠物'],
 ['9c1837e457129496fe9f58a90894f04de5c87eefa7a45e1494f4d089ef1953a7','添加宠物后继续预约']
])
const approved=JSON.parse(read('tests/fixtures/design/fidelity-control-delta.json'))
assert.equal(approved.baseline,'63e8002abcb342230c9115ec1d900822651df51b')
const approvedMap=new Map(approved.mapped.map(a=>[a.updated,a])),extraMap=new Map(approved.extra.map(a=>[a.id,a]))
const extra=curr.filter(c=>extraMap.has(c.id)),mapped=curr.filter(c=>approvedMap.has(c.id))
assert.deepEqual([extra.length,new Set(extra.map(c=>c.id)).size,mapped.length],[196,196,26])
for(const c of extra){const a=extraMap.get(c.id);assert.deepEqual([c.file,c.tag,c.ctx,c.behavior],[a.file,a.tag,a.gates,a.behavior])}
const pair=(v,w)=>JSON.stringify(v)===JSON.stringify(w)
// Exactly two signed 255-character free-text reasons change native presentation; all guards and bindings stay identical.
const multilineReasons=new Map([["b1f3778e7cb3f352e4ffe57f1955bbde7fd256154b856466c51303ef1cc742f3", "9f14016ccbdc014df8a51685125303dbf1b695909f1e9a1291ba192a6b404ef0"], ["b716a301cfe0f2263e3d8919f3d49ab09e2a651112f31f2744c57a122570b8de", "9b6e821310b826a1acf98ef6f04348e3b4c51f33ab55788c2785cbc0774a0a00"]])
for(const c of mapped){
 const a=approvedMap.get(c.id);let originalTag=c.tag
 if(a.originalTag){assert.equal(a.originalTag,'input');assert.equal(c.tag,'textarea');assert.equal(multilineReasons.get(a.original),c.id);assert.deepEqual(c.ctx,a.originalGates);assert.deepEqual(c.behavior,a.originalBehavior);assert.ok(c.behavior.some(v=>pair(v,['maxlength','255'])));originalTag=a.originalTag}
 const oldKey=sha(JSON.stringify([a.file,originalTag,a.originalGates,a.originalBehavior]))
 assert.equal(oldKey,a.original);assert.equal(a.file,c.file)
 // Preserve every antecedent incl audience, staff role, key and loop. Require
 // all original direct event/native bindings, except key may live on its exact
 // original keyed resource wrapper. Additional predicates cannot grant access.
 for(const v of a.originalGates.flat(1))assert.ok(c.ctx.flat(1).some(w=>pair(v,w)),c.file+' original ancestor '+v)
 for(const v of a.originalBehavior)assert.ok(c.behavior.some(w=>pair(v,w)) ||
   // This one original held-row click still calls the same (order_id, settlement_id) after a scoped return check.
   a.original==='e52fa87c546fabf87c89dbebc6080a709b6900b7ca1b6786d852752bf6383872' && c.id==='33f0087fcf8308b063b47a9ae03ffe5fdf3a153341dc7dad49dcac26fc58ceee' && pair(v,['on:click','cashier.open(row.order_id,row.settlement_id)']) && c.behavior.some(w=>pair(w,['on:click','openHeldOriginal(row)'])) ||
   // This exact employee ID field is an identifier, not a JS Number. Keep its original model/input event.
   a.original==='de8c5c4cb2d866995491229a5f82398626a463ecb2ac2b1103e9c797540073dc' && c.id==='cce9af90b7fc2558297d7b47c0ff8d82f0741c960d0f39b2df6d01e5a2d33989' && pair(v,['type','number']) && c.behavior.some(w=>pair(w,['type','text'])) && c.behavior.some(w=>pair(w,['maxlength','20'])) ||
   // Only these two exact busy→busy-or-missing-confirmation strengthenings are allowed.
   a.original==='de81bb89fc358edfa3cc2e820c426003b13c703f42d2eb47c5edb95d36647bf0' && pair(v,['bind:disabled','busy']) && c.behavior.some(w=>pair(w,['bind:disabled','busy || !quote'])) ||
   a.original==='c024228aabd474e31936499f31785619cd06a70a93c4f3b89cc3fdc18ecbf876' && pair(v,['bind:disabled','serviceBusy']) && c.behavior.some(w=>pair(w,['bind:disabled','serviceBusy || !arrivalAttested'])) ||
   v[0]==='bind:key' && c.ctx.some(g=>g.some(w=>pair(v,w))),c.file+' original control '+v)
}
const reportSource=read('apps/miniapp/src/workbench/pages/index/StaffPerformance.vue')
assert.match(reportSource,/<input[^>]*v-model="historical" type="text" inputmode="numeric" maxlength="20"/)
assert.ok(reportSource.includes("!/^[1-9]\\d{0,19}$/.test(selected)"),'historical staff ID still needs a complete strict positive-ID check')
const added=curr.filter(c=>additions.has(c.id)),retained=curr.filter(c=>!additions.has(c.id)&&!extraMap.has(c.id)).map(c=>{
 const a=approvedMap.get(c.id);return a?{...c,currentControlId:c.currentControlId||c.id,id:a.original}:c
})
assert.equal(new Set(added.map(c=>c.id)).size,2);assert.equal(added.length,2)
for(const c of added){assert.equal(c.name,additions.get(c.id));assert.equal(c.tag,'button')}

if(process.argv.includes('--audit-original')){
 const old=rows(true),oldBy=new Map(),originalOrdinal=new Map(old.map((r,i)=>[r,i+1]))
 for(const r of old){if(!oldBy.has(r.id))oldBy.set(r.id,[]);oldBy.get(r.id).push(r)}
 const misses=retained.filter(c=>!oldBy.has(c.id))
 if(misses.length)console.error('Unmatched candidate control(s):',misses.slice(0,4))
 assert.deepEqual(key(retained),key(old),'events, native semantics, or gating changed')
 const outdir=path.join(ROOT,'docs/execution/complete-ui');fs.mkdirSync(outdir,{recursive:true})
 const csv=s=>'"'+String(s??'').replaceAll('"','""')+'"'
 fs.writeFileSync(path.join(outdir,'controls.csv'),'\uFEFF'+[['编号','现有文件','原行','改后行','控件','原始功能','条件链（含身份/上下文）','事件及原生参数','双版本映射证据','原绑定指纹','候选源控件','候选同指纹序号','原同指纹序号'],...retained.map(c=>{const m=oldBy.get(c.id).shift(); return ['UI-'+String(originalOrdinal.get(m)).padStart(3,'0'),c.file,m.line,c.line,c.tag,m.name,JSON.stringify(c.actualGates||c.ctx),JSON.stringify(c.actualBehavior||c.behavior),c.actualGates?'R65 精确配对：仅新增自报操作或收紧经营门禁，保留原控件与原事件':approved.mapped.some(a=>a.original===c.id)?'AST 已校验原事件及每项原门禁；显式逐项核准的结构迁移之一，非真机全覆盖':'AST 原始绑定/上层守卫相同；不代表该控件已在真机逐项点验',m.id,(c.currentControlId||c.id)+'-'+c.occurrence,c.occurrence,m.occurrence]}).sort((a,b)=>a[0].localeCompare(b[0]))].map(row=>row.map(csv).join(',')).join('\n')+'\n')
 fs.writeFileSync(path.join(outdir,'booking-controls-added.csv'),'\uFEFF'+[['新增ID','文件','行','名称','完整父级/自身条件链','原生属性与事件','精确结构SHA256'],...added.map((c,i)=>['BOOK-PET-'+String(i+1).padStart(2,'0'),c.file,c.line,c.name,JSON.stringify(c.ctx),JSON.stringify(c.behavior),c.id])].map(row=>row.map(csv).join(',')).join('\n')+'\n')
 fs.mkdirSync(path.dirname(baseline),{recursive:true});fs.writeFileSync(baseline,JSON.stringify({baseline:ORIG,...key(old),byFile:Object.fromEntries(files.map(f=>[f,key(old.filter(x=>x.file===f))]))},null,2)+'\n')
} else{
 const want=JSON.parse(fs.readFileSync(baseline,'utf8'))
 assert.equal(want.baseline,ORIG)
 assert.deepEqual(key(retained),{count:want.count,sha256:want.sha256},'control inventory or guards diverged from the accepted UI scope')
}
const theme=fs.readFileSync(path.join(ROOT,'apps/shared/newpet-theme.css'),'utf8'),expected=JSON.parse(read('apps/shared/design/newpet.tokens.json'))
assert.equal(Object.keys(expected).length,75)
for(const [k,v] of Object.entries(expected))assert.ok(theme.includes('--np-'+k.replaceAll('.','-')+': '+v+';'),k)
const contrast=JSON.parse(read('apps/shared/design/contrast.json'))
const lum=hex=>{const c=hex.slice(1).match(/../g).map(s=>parseInt(s,16)/255).map(v=>v<=0.04045?v/12.92:((v+0.055)/1.055)**2.4);return .2126*c[0]+.7152*c[1]+.0722*c[2]}
assert.equal(contrast.length,21)
for(const pair of contrast){const a=lum(pair.foreground),b=lum(pair.background),ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);assert.ok(ratio>=pair.minimum&&Math.abs(ratio-pair.contrast)<.002,'contrast '+pair.ink+'/'+pair.fill)}
const icons=fs.readdirSync(path.join(ROOT,'apps/shared/design/icons')).filter(n=>n.endsWith('.svg'))
assert.equal(icons.length,57)
for(const f of icons){
 const bytes=fs.readFileSync(path.join(ROOT,'apps/shared/design/icons',f));assert.ok(theme.includes(bytes.toString('base64')),f)
}
const css=fs.readFileSync(path.join(dist,'app.wxss'),'utf8')
assert.ok(css.includes('--np-color-canvas')&&css.includes('.np-merch-row')&&css.includes('.np-field')&&css.includes('.np-feedback'))
assert.equal((css.match(/data:image\/svg\+xml;base64,/g)||[]).length,57)
assert.ok(!/https?:\/\/(?!www\.w3\.org\/)/.test(css),'external visual dependencies')
const config=JSON.parse(fs.readFileSync(path.join(dist,'app.json'),'utf8'))
assert.equal(config.window.navigationBarTextStyle,'black')
assert.equal(config.window.navigationBarBackgroundColor,'#F7F3ED')
const nativePage=id=>fs.readFileSync(path.join(dist,id+'.wxml'),'utf8')
assert.match(nativePage('pages/index/index'),/np-store-pick/);assert.match(nativePage('pages/index/index'),/np-nav-icon/);assert.match(nativePage('workbench/pages/index/index'),/fd-work-head/);assert.match(nativePage('workbench/pages/index/index'),/fd-queue-card/);assert.match(nativePage('pages/index/index'),/fd-service-card/)
assert.match(nativePage('components/K2Login'),/open-type="getPhoneNumber"/)
console.log('PASS design: '+retained.length+' original control occurrences plus '+added.length+' explicit booking-pet additions and '+extra.length+' registered faithful navigation/actions, '+files.length+' registered template sources, 75 original tokens, 57 embedded original icon sources, compiled native shells, no external visual dependencies.')
