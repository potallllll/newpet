// Template-event regression only. Real cash posting and recovery are covered by the C2 HTTP/DB suite.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),Module=require('node:module')
const {parse,compileScript,compileTemplate}=require('@vue/compiler-sfc'),{build}=require('esbuild')
const {createRenderer,ref,nextTick}=require('vue')
module.exports=async function templateEvents(){
  const file=path.resolve(__dirname,'../apps/miniapp/src/workbench/pages/index/LocalSupplement.vue')
  const d=parse(fs.readFileSync(file,'utf8'),{filename:file}).descriptor
  const sc=compileScript(d,{id:'c2-events',genDefaultAs:'__sfc__'})
  const tpl=compileTemplate({id:'c2-events',filename:file,source:d.template.content,
    compilerOptions:{bindingMetadata:sc.bindings,isCustomElement:t=>['view','text','picker'].includes(t)}})
  assert.deepEqual(tpl.errors,[])
  const result=await build({stdin:{contents:sc.content+'\n'+tpl.code.replace('export function render(','function render(')+'\n__sfc__.render=render;export default __sfc__',
    loader:'ts',resolveDir:path.dirname(file)},bundle:true,write:false,format:'cjs',platform:'node',external:['vue']})
  const mod=new Module(file,module);mod.paths=Module._nodeModulePaths(path.dirname(file));mod._compile(result.outputFiles[0].text,file+'.cjs')
  const mk=(type,text='')=>({type,text,tagName:type.toUpperCase(),props:{},nodes:[],parent:null,addEventListener(){},removeEventListener(){}})
  const host=createRenderer({createElement:t=>mk(t),createText:t=>mk('#text',t),createComment:t=>mk('#comment',t),
    setText:(n,t)=>{n.text=t},setElementText:(n,t)=>{n.text=t;n.nodes=[]},patchProp:(n,k,old,v)=>{n.props[k]=v},
    insert(n,p,anchor){if(n.parent){const i=n.parent.nodes.indexOf(n);if(i!==-1)n.parent.nodes.splice(i,1)}n.parent=p;let i=p.nodes.indexOf(anchor);p.nodes.splice(i<0?p.nodes.length:i,0,n)},
    remove(n){const i=n.parent?.nodes.indexOf(n)??-1;if(i>=0)n.parent.nodes.splice(i,1);n.parent=null},parentNode:n=>n.parent,nextSibling:n=>n.parent?.nodes[n.parent.nodes.indexOf(n)+1]||null})
  const work=Object.fromEntries(['visible','canStart','busy','pending','receipt','form','amount','fact','voucher','day','time','reason','error','notice'].map(k=>[k,ref(['visible','canStart'].includes(k)?true:null)]))
  const observed=[];work.begin=()=>{observed.push('begin');work.form.value=true};work.submit=()=>{observed.push('submit');work.form.value=false;work.pending.value={}};work.verify=()=>{observed.push('verify');work.pending.value=null}
  const tree=mk('root'),app=host.createApp(mod.exports.default,{work}),errors=[];app.config.errorHandler=e=>errors.push(String(e))
  const button=(n,label)=>n.type==='button'&&n.text===label?n:n.nodes.map(c=>button(c,label)).find(Boolean)
  try{
    app.mount(tree)
    for(const [label,expected] of [['登记本地现金补记','begin'],['确认登记已收现金','submit'],['核实原现金补记','verify']]){
      const el=button(tree,label);assert.ok(el&&typeof el.props.onClick==='function',label)
      await el.props.onClick();await nextTick();assert.deepEqual(errors,[]);assert.equal(observed.at(-1),expected)
    }
  }finally{app.unmount()}
  assert.deepEqual(observed,['begin','submit','verify'])
  console.log('PASS C2 real SFC: three rendered buttons dispatch their respective callbacks (wiring, not business evidence)')
}
if(require.main===module)module.exports().catch(e=>{console.error(e.message);process.exitCode=1})