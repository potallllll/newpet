// Single source for the unchanged, previously checked AST/role fingerprints and
// internal test-browser provenance. No probe is put in an application source or WeChat build.
'use strict'
const crypto=require('node:crypto'),{parse}=require('@vue/compiler-dom'),{parse:parseSfc}=require('@vue/compiler-sfc')
const sha=s=>crypto.createHash('sha256').update(s).digest('hex'),clean=s=>String(s||'').replace(/\s+/g,' ').trim()
function scan(file,doc) {
 let body=doc,lineOffset=0,offset=0
 if(file.endsWith('.vue')){
  const d=parseSfc(doc,{filename:file}).descriptor;if(!d.template||d.template.src)return []
  body=d.template.content;lineOffset=d.template.loc.start.line-1;offset=d.template.loc.start.offset
 }
 const found=[],ordinals=new Map(),ast=parse(body,{comments:false})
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
    const occurrence=(ordinals.get(id)||0)+1;ordinals.set(id,occurrence)
    found.push({id,occurrence,offset:offset+n.loc.start.offset,tag:n.tag,file,line:n.loc.start.line+lineOffset,name:clean(label(n)).slice(0,140)||props.placeholder||props['bind:placeholder']||props['model:']||n.tag,ctx,behavior})
   }
   descend(n.children,ctx)
  }
 }
 descend(ast.children);return found
}

const native=new Set(['button','view','input','textarea','picker','checkbox','checkbox-group','radio','radio-group','switch','slider','form','image'])
function nativeEvents(c){
 const e=new Set(c.behavior.filter(([k])=>k.startsWith('on:')).map(([k])=>k.split(':')[1].toLowerCase()))
 if(c.behavior.some(([k])=>k.startsWith('model:')))for(const t of ['input','change'])e.add(t)
 if(['checkbox','radio','switch','slider'].includes(c.tag))e.add('change')
 return [...e].sort()
}
function instrument(file,doc,registry){
 const fileSHA=sha(doc),entries=scan(file,doc).filter(c=>native.has(c.tag))
 for(const c of [...entries].reverse()){
   const ref=c.id+'-'+c.occurrence
   if(doc.slice(c.offset,c.offset+1+c.tag.length)!=='<'+c.tag)throw Error('Unverified source offset in '+file+':'+c.line)
   const at=c.offset+1+c.tag.length;doc=doc.slice(0,at)+' data-newpet-qa="'+ref+'"'+doc.slice(at)
   const binding={ref,file,line:c.line,tag:c.tag,fileSHA,eligibleEvents:nativeEvents(c)}
   if(registry.has(ref)&&JSON.stringify(registry.get(ref))!==JSON.stringify(binding))throw Error('Conflicting source provenance')
   registry.set(ref,binding)
 }
 return doc
}
module.exports={scan,instrument}
