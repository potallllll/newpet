// Distinct local fixture and unmodified production traffic budgets.
const {guarded,productLoginTargets}=require('./verify_single_appid_ui.cjs')
guarded('product identity targets cancellation',()=>productLoginTargets('cancellation'))
