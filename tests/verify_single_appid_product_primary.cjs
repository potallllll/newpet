// Independent local fixture: product identity restoration and denied workbench targets.
const {guarded,productLoginTargets,deniedWorkbenchTargets}=require('./verify_single_appid_ui.cjs')
guarded('product identity targets primary',async()=>{
  await productLoginTargets('primary')
  await deniedWorkbenchTargets()
})
