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
function scan(file,doc) {
 let body=doc,lineOffset=0
 if(file.endsWith('.vue')){
  const d=parseSfc(doc,{filename:file}).descriptor;if(!d.template||d.template.src)return []
  body=d.template.content;lineOffset=d.template.loc.start.line-1
 }
 const found=[],ast=parse(body,{comments:false})
 const value=p=>clean(p.type===7?p.exp?.content:p.value?.content)
 const dKey=p=>p.type===7?[p.name,p.arg?.content||'',...(p.modifiers||[]).map(x=>x.content||x)].join(':'):p.name
 const shape=(p)=>p.type===7&&['if','else-if','else','show','for'].includes(p.name)||p.type===7&&p.name==='bind'&&p.arg?.content==='key'
 const pick=(p)=>p.type===7&&(p.name==='on'||p.name==='model'||p.name==='bind'&&!['aria-label','aria-current','class','style'].includes(p.arg?.content))||p.type===6&&['id','name','open-type','form-type','type','maxlength','range-key','mode','value','checked','disabled','multiple','min','max','step'].includes(p.name)
 function label(n){return n.type===2?clean(n.content):n.type===5?'{{'+clean(n.content.content)+'}}':(n.children||[]).map(label).filter(Boolean).join(' ')}
 function descend(nodes,parents=[]){
  let previous=[]
  for(const n of nodes){
   if(n.type!==1)continue
   const all=n.props.map(p=>[dKey(p),value(p)]), props=Object.fromEntries(all)
   const gate=n.props.filter(shape).map(p=>[dKey(p),value(p)]).sort()
   if('if:' in props)previous=[props['if:']]
   else if('else-if:' in props||'else:' in props){if(previous.length)gate.push(['else-of',previous.join('|')]);if('else-if:' in props)previous.push(props['else-if:']);else previous=[]}
   else previous=[]
   const ctx=gate.length?[...parents,gate]:parents
   if(['button','picker','input','textarea','switch','slider','checkbox','checkbox-group','radio','radio-group','form'].includes(n.tag)||n.props.some(p=>p.type===7&&p.name==='on')){
    const behavior=n.props.filter(pick).map(p=>[dKey(p),value(p)]).sort()
    const id=sha(JSON.stringify([file,n.tag,ctx,behavior]))
    found.push({id,tag:n.tag,file,line:n.loc.start.line+lineOffset,name:clean(label(n)).slice(0,140)||props.placeholder||props['bind:placeholder']||props['model:']||n.tag,ctx,behavior})
   }
   descend(n.children,ctx)
  }
 }
 descend(ast.children);return found
}
const read=(file,old=false)=>old?cp.execFileSync('git',['show',ORIG+':'+file],{cwd:ROOT,encoding:'utf8'}):fs.readFileSync(path.join(ROOT,file),'utf8')
const rows=old=>files.flatMap(f=>scan(f,read(f,old)))
const key=xs=>({count:xs.length,sha256:sha(xs.map(x=>x.id).sort().join('\n'))})
const curr=rows(false)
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
assert.deepEqual([extra.length,new Set(extra.map(c=>c.id)).size,mapped.length],[149,149,21])
for(const c of extra){const a=extraMap.get(c.id);assert.deepEqual([c.file,c.tag,c.ctx,c.behavior],[a.file,a.tag,a.gates,a.behavior])}
const pair=(v,w)=>JSON.stringify(v)===JSON.stringify(w)
for(const c of mapped){
 const a=approvedMap.get(c.id),oldKey=sha(JSON.stringify([a.file,c.tag,a.originalGates,a.originalBehavior]))
 assert.equal(oldKey,a.original);assert.equal(a.file,c.file)
 // Preserve every antecedent incl audience, staff role, key and loop. Require
 // all original direct event/native bindings, except key may live on its exact
 // original keyed resource wrapper. Additional predicates cannot grant access.
 for(const v of a.originalGates.flat(1))assert.ok(c.ctx.flat(1).some(w=>pair(v,w)),c.file+' original ancestor '+v)
 for(const v of a.originalBehavior)assert.ok(c.behavior.some(w=>pair(v,w)) ||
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
 const a=approvedMap.get(c.id);return a?{...c,id:a.original}:c
})
assert.equal(new Set(added.map(c=>c.id)).size,2);assert.equal(added.length,2)
for(const c of added){assert.equal(c.name,additions.get(c.id));assert.equal(c.tag,'button')}

if(process.argv.includes('--audit-original')){
 const old=rows(true),oldBy=new Map()
 for(const r of old){if(!oldBy.has(r.id))oldBy.set(r.id,[]);oldBy.get(r.id).push(r)}
 const misses=retained.filter(c=>!oldBy.has(c.id))
 if(misses.length)console.error('Unmatched candidate control(s):',misses.slice(0,4))
 assert.deepEqual(key(retained),key(old),'events, native semantics, or gating changed')
 const outdir=path.join(ROOT,'docs/execution/complete-ui');fs.mkdirSync(outdir,{recursive:true})
 const csv=s=>'"'+String(s??'').replaceAll('"','""')+'"'
 fs.writeFileSync(path.join(outdir,'controls.csv'),'\uFEFF'+[['编号','现有文件','原行','改后行','控件','原始功能','条件链（含身份/上下文）','事件及原生参数','双版本映射证据'],...retained.map((c,i)=>{const m=oldBy.get(c.id).shift(); return ['UI-'+String(i+1).padStart(3,'0'),c.file,m.line,c.line,c.tag,m.name,JSON.stringify(c.ctx),JSON.stringify(c.behavior),approved.mapped.some(a=>a.original===c.id)?'AST 已校验原事件及每项原门禁；显式逐项核准的结构迁移之一，非真机全覆盖':'AST 原始绑定/上层守卫相同；不代表该控件已在真机逐项点验']})].map(row=>row.map(csv).join(',')).join('\n')+'\n')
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
