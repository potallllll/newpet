// The miniapp bridge provides detail.value, unlike a DOM Event's target.value.
// Missing or ill-typed switches must never enable a feature or mark an issue handled.
export function switchValue(event:unknown,previous:boolean){
  const value=(event as {detail?:{value?:unknown}}|undefined)?.detail?.value
  return typeof value==='boolean'?value:previous
}
export function numberInput(event:unknown){
  const value=(event as {detail?:{value?:unknown}}|undefined)?.detail?.value
  return typeof value==='string'||typeof value==='number'?value:''
}
