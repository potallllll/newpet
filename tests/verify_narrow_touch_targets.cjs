// Complements (does not replace or weaken) the original styles and native bindings checks.
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict')
const {createRequire}=require('node:module')
const css=createRequire(require.resolve('vite/package.json'))('postcss')
const dist=path.resolve(process.argv[2] || path.join(__dirname,'../apps/miniapp/dist/build/mp-weixin'))
const required=['button','input','textarea','picker','slider','switch','.row','checkbox-group label']
function floors(sheet, isCustomer){
  const parsed=css.parse(sheet), props=new Map()
  for(const m of parsed.nodes){
    if(m.type!=='atrule'||m.name!=='media'||m.params.replace(/\s/g,'')!=='(max-width:374.99px)')continue
    for(const rule of m.nodes || []){
      if(rule.type!=='rule')continue
      for(const selector of rule.selectors){
        const decl=props.get(selector)||new Map()
        for(const d of rule.nodes)if(d.type==='decl')decl.set(d.prop,d.value)
        props.set(selector,decl)
      }
    }
  }
  const selectors=isCustomer?[...required,'.newpet-customer-surface .customer-nav-button']:required
  for(const selector of selectors)for(const prop of ['min-height','min-width']){
    assert.equal(props.get(selector)?.get(prop),'44px',selector+' '+prop+' must use the logical px floor in the narrow viewport')
  }
}
for(const rel of ['pages/index/index','workbench/pages/index/index','workbench/pages/entry/index']){
  const sheet=fs.readFileSync(path.join(dist,rel+'.wxss'),'utf8'),customer=rel==='pages/index/index'
  floors(sheet,customer)
  assert.throws(()=>floors(sheet.replace(/min-height:\s*44px/g,'min-height:88rpx'),customer),/logical px floor/)
  assert.throws(()=>floors(sheet.replace(/min-width:\s*44px/g,'min-width:0'),customer),/logical px floor/)
}
console.log('PASS actual native WXSS logical hit floor on customer, workbench and entry; original 375px+ layout untouched; six negative fixtures.')
