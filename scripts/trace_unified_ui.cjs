// Inventory source-level interaction points, NOT a claim of successful runtime execution.
const fs=require('node:fs'), path=require('node:path'), cp=require('node:child_process')
const {parse:parseSfc}=require('@vue/compiler-sfc'),{parse}=require('@vue/compiler-dom')
const ROOT=path.resolve(__dirname,'..'),BASE='7cd5b5b7b3d26ec6577c55974e2193e16dac1c1c'
const git=(...args)=>cp.execFileSync('git',args,{cwd:ROOT,encoding:'utf8',maxBuffer:16e6})
const read=(file,old)=>old?git('show',BASE+':'+file):fs.readFileSync(path.join(ROOT,file),'utf8')
const yn=file=>/\.vue$/.test(file)
const old=git('ls-tree','-r','--name-only',BASE,'apps').trim().split('\n').filter(yn)
const current=fs.readdirSync(path.join(ROOT,'apps/miniapp/src'),{recursive:true}).map(f=>'apps/miniapp/src/'+f.replaceAll('\\','/')).filter(yn)
function points(file,old){
 const s=read(file,old), t=parseSfc(s).descriptor.template
 if(!t)return []
 const base=t.src?path.posix.normalize(path.posix.join(path.posix.dirname(file),t.src)):file
 const template=t.src?read(base,old):t.content
 const ast=parse(template),out=[]
 function visit(n){
   if(n.type===1){
     const props=n.props.map(p=>[p.type===7?p.name:p.name,p.arg?.content??'',p.exp?.content??p.value?.content??''])
     const hooks=props.filter(([name])=>['on','model','open-type','url'].includes(name)).map(e=>e.join(':'))
     if(hooks.length||['button','picker','input','textarea','switch','navigator'].includes(n.tag)){
       const label=(n.children||[]).filter(n=>[2,5].includes(n.type)).map(x=>x.content?.content??x.content??'').join(' ').trim()
       const identifier=props.find(([k])=>k==='placeholder')?.[2]||''
       out.push({tag:n.tag,label:label||identifier,hooks:hooks.join(';'),src:file,line:n.loc.start.line+(t.src?0:t.loc.start.line-1),tpl:base,col:n.loc.start.column})
     }
   }
   for(const c of n.children||[])visit(c)
 }
 visit(ast);return out
}
const newMap=new Map(current.map(f=>[f,points(f,false)]))
const canon=x=>x.replaceAll('manage.','team.').replaceAll(' ','')
const csv=v=>'"'+String(v).replaceAll('"','""')+'"'
const rows=[],uncertain=[]
for(const f of old){
 const role=f.includes('staff-miniapp')?'门店':'顾客'
 let target=f.replace('apps/staff-miniapp/src/','apps/miniapp/src/workbench/').replace('apps/customer-miniapp/src/','apps/miniapp/src/')
 if(target.includes('/workbench/components/')&&!newMap.has(target))target=target.replace('/workbench/components/','/components/')
 if(!newMap.has(target)&&f.endsWith('App.vue'))target='apps/miniapp/src/App.vue'
 // One original SFC occurrence must never silently consume the same target twice.
 const consumed=new Set()
 for(const a of points(f,true)){
   const orig=newMap.get(target)||[]
   const fallback=(role==='门店'&&f.endsWith('/pages/index/index.vue'))?[
        ...newMap.get('apps/miniapp/src/workbench/pages/entry/index.vue'),...newMap.get('apps/miniapp/src/pages/index/index.vue')]:[]
   const candidates=[...orig,...fallback].filter(b=>!consumed.has(b))
   let match=candidates.find(b=>a.tag===b.tag&&a.label===b.label&&canon(a.hooks)===canon(b.hooks))
   let status='源事件及文案对应'
   if(!match && a.hooks) {match=candidates.find(b=>a.tag===b.tag&&canon(a.hooks)===canon(b.hooks));status='同事件，文案或上下文调整'}
   if(!match && a.label) {match=candidates.find(b=>a.tag===b.tag&&a.label===b.label);status='同文案，处理入口调整'}
   if(!match){uncertain.push([f,a.line,a.tag,a.label,a.hooks]);status='需人工核对'}
   if(match)consumed.add(match)
   rows.push([role,f,a.tpl,a.line,a.tag,a.label,a.hooks,match?.src??target,match?.tpl??'',match?.line??'',status,a.col,match?.col??''])
 }
}
const out=path.join(ROOT,'docs/execution/unified-ui-controls.csv')
fs.writeFileSync(out,[['业务上下文','原 SFC','原模板','原行','控件','文字或占位','事件/绑定','新 SFC','新模板','新行','映射依据','原列','新列'],...rows].map(r=>r.map(csv).join(',')).join('\n')+'\n','utf8')
console.log(JSON.stringify({base:BASE,oldVue:old.length,currentVue:current.length,controls:rows.length,manual:uncertain},null,2))
